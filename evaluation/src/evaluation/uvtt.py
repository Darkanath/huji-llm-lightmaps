"""The Universal VTT reader: a reference, and an export of a trace.

Both are read by one parser (format 0.3, toolbox/contracts/uvtt.schema.json): `resolution`,
the `line_of_sight` polylines, each cut into its straight pieces, `portals[].bounds`,
`lights[].position` and `image`; of an export also `lightmap_tracer.grid.confirmed`.
Nothing else is read: a portal's `closed` and `freestanding`, and a light source's range,
colour and intensity, are not scored (spec FR-004, FR-005).

A reference at fault stops the command with `ReferenceFault`, naming the file and the fault
(spec FR-002; data-model.md section 2, "Refused"; research R10). An export at fault is a
trace that cannot be read, listed and passed over (data-model.md section 3).
"""

import base64
import binascii
import hashlib
import io
import itertools
import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from PIL import Image, UnidentifiedImageError

from evaluation.config import MapSettings, Settings
from evaluation.geometry import Piece, Point, length
from evaluation.items import Grid, Items, Light, NotScored, Portal, Wall
from evaluation.walls import non_overlapping, total_length


class ReferenceFault(Exception):
    """A reference cannot be used. One line per faulty file: `<path>: <fault>`."""


@dataclass(frozen=True, slots=True)
class ReferenceCounts:
    """What a reference was read as (spec FR-003)."""

    polylines: int
    pieces: int
    """Every straight piece, those of no length included."""
    pieces_of_no_length: int
    wall_length: float
    """The total wall length in cells, length drawn twice counted once (research R4)."""
    portals: int
    lights: int


@dataclass(frozen=True, slots=True)
class Reference:
    """The owner's lightmap of one map (data-model.md, section 2)."""

    map: str
    file: str
    sha256: str
    """Of the file's bytes."""
    grid: Grid
    items: Items
    image: bytes
    """The embedded image, decoded."""
    image_sha256: str
    counts: ReferenceCounts


@dataclass(frozen=True, slots=True)
class Export:
    """A trace as its Universal VTT export holds it (data-model.md, section 3)."""

    export_file: str
    map: str | None
    """None when the export is of no map of the configuration (research R8)."""
    grid: Grid
    items: Items
    grid_unconfirmed: bool | None
    """True when the tracer says the grid was not confirmed; None when it does not say."""


class _Fault(Exception):
    """What is wrong with a document, without the file's name."""


@dataclass(frozen=True, slots=True)
class _Document:
    columns: float
    rows: float
    cell_size_px: int
    origin: Point
    polylines: list[list[Point]]
    portals: list[Piece]
    lights: list[Point]
    image: bytes
    grid_unconfirmed: bool | None


# --- Reading ---------------------------------------------------------------------------


def read_references(settings: Settings) -> tuple[Reference, ...]:
    """Every map's reference, in the order of the maps; every faulty one named at once."""
    found: list[Reference] = []
    faults: list[str] = []
    for map_settings in settings.maps:
        try:
            found.append(
                read_reference(
                    settings.references_dir,
                    map_settings,
                    settings.scoring.overlap_tolerance_cells,
                )
            )
        except ReferenceFault as fault:
            faults.append(str(fault))
    if faults:
        raise ReferenceFault("\n".join(faults))
    return tuple(found)


def read_reference(folder: Path, map_settings: MapSettings, overlap_tolerance: float) -> Reference:
    """The reference of one map, from `folder`, checked against the map's grid.

    `overlap_tolerance` is the setting `overlap_tolerance_cells`, for its wall length.
    """
    path = folder / map_settings.reference
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ReferenceFault(f"{path}: cannot be read: {exc}") from exc
    try:
        document = _parse(raw)
        _check_grid(document, map_settings)
    except _Fault as fault:
        raise ReferenceFault(f"{path}: {fault}") from fault
    walls = tuple(Wall(piece, None) for piece in _pieces(document.polylines))
    return Reference(
        map=map_settings.name,
        file=path.name,
        sha256=hashlib.sha256(raw).hexdigest(),
        grid=_grid(document),
        items=_items(document),
        image=document.image,
        image_sha256=hashlib.sha256(document.image).hexdigest(),
        counts=ReferenceCounts(
            polylines=len(document.polylines),
            pieces=len(walls),
            pieces_of_no_length=sum(1 for w in walls if length(w.piece) == 0),
            wall_length=total_length(non_overlapping([w.piece for w in walls], overlap_tolerance)),
            portals=len(document.portals),
            lights=len(document.lights),
        ),
    )


def read_export(
    path: Path, settings: Settings, references: Sequence[Reference]
) -> Export | NotScored:
    """An export: the map whose very image it embeds, else the map of its file name."""
    try:
        document = _parse(path.read_bytes())
    except OSError as exc:
        return NotScored(path.name, path.name, "cannot be read", str(exc))
    except _Fault as fault:
        return NotScored(path.name, path.name, "cannot be read", str(fault))
    digest = hashlib.sha256(document.image).hexdigest()
    by_image = next((r.map for r in references if r.image_sha256 == digest), None)
    by_name = settings.map_for_image(path.stem)
    return Export(
        export_file=path.name,
        map=by_image if by_image is not None else (by_name.name if by_name else None),
        grid=_grid(document),
        items=_items(document),
        grid_unconfirmed=document.grid_unconfirmed,
    )


def _whole(value: float) -> float:
    """25.0 as 25, so a grid reads as it is meant; any other number as it is."""
    return int(value) if value.is_integer() else value


def _grid(document: _Document) -> Grid:
    return Grid(
        columns=_whole(document.columns),
        rows=_whole(document.rows),
        cell_size_px=document.cell_size_px,
        origin=document.origin,
    )


def _pieces(polylines: list[list[Point]]) -> list[Piece]:
    return [Piece(a, b) for line in polylines for a, b in itertools.pairwise(line)]


def _items(document: _Document) -> Items:
    return Items(
        walls=tuple(Wall(piece, None) for piece in _pieces(document.polylines)),
        portals=tuple(Portal(piece, None) for piece in document.portals),
        lights=tuple(Light(position, None) for position in document.lights),
    )


def _check_grid(document: _Document, map_settings: MapSettings) -> None:
    """Research R10: the map's size in cells, and an image of exactly those cells."""
    columns, rows = map_settings.columns, map_settings.rows
    if (document.columns, document.rows) != (columns, rows):
        raise _Fault(
            f"map_size is {_whole(document.columns)} by {_whole(document.rows)} cells, "
            f"but the map {map_settings.name} is {columns} by {rows}"
        )
    width, height = _image_size(document.image)
    cell = document.cell_size_px
    if (width, height) != (columns * cell, rows * cell):
        raise _Fault(
            f"the image is {width} by {height} pixels, but {columns} by {rows} cells of "
            f"{cell} pixels are {columns * cell} by {rows * cell}"
        )


def _image_size(image: bytes) -> tuple[int, int]:
    try:
        with Image.open(io.BytesIO(image)) as picture:
            return picture.size
    except (UnidentifiedImageError, OSError) as exc:
        raise _Fault("image is not a picture") from exc


# --- The parser ------------------------------------------------------------------------


def _parse(raw: bytes) -> _Document:
    try:
        loaded: object = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise _Fault(f"not JSON: {exc}") from exc
    document = _object(loaded)
    if document is None:
        raise _Fault("not a Universal VTT document: not an object")

    resolution = _object(document.get("resolution"))
    if resolution is None:
        raise _Fault("resolution is missing or not an object")
    size = _object(resolution.get("map_size"))
    columns = _number(size.get("x")) if size is not None else None
    rows = _number(size.get("y")) if size is not None else None
    if columns is None or rows is None or columns <= 0 or rows <= 0:
        raise _Fault("resolution.map_size is missing or not a size")
    origin = _point(resolution.get("map_origin"))
    if origin is None:
        raise _Fault("resolution.map_origin is missing or not a point")
    cell = resolution.get("pixels_per_grid")
    if not isinstance(cell, int) or isinstance(cell, bool) or cell < 1:
        raise _Fault(f"resolution.pixels_per_grid must be a whole number above 0, got {cell!r}")

    return _Document(
        columns=columns,
        rows=rows,
        cell_size_px=cell,
        origin=origin,
        polylines=_polylines(document.get("line_of_sight")),
        portals=_portals(document.get("portals")),
        lights=_lights(document.get("lights")),
        image=_image(document.get("image")),
        grid_unconfirmed=_unconfirmed(document.get("lightmap_tracer")),
    )


def _object(value: object) -> dict[str, object] | None:
    return cast(dict[str, object], value) if isinstance(value, dict) else None


def _list(value: object, name: str) -> list[object]:
    if not isinstance(value, list):
        raise _Fault(f"{name} is missing or not a list")
    return cast(list[object], value)


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if math.isfinite(value) else None


def _point(value: object) -> Point | None:
    point = _object(value)
    if point is None:
        return None
    x, y = _number(point.get("x")), _number(point.get("y"))
    return None if x is None or y is None else Point(x, y)


def _polylines(value: object) -> list[list[Point]]:
    polylines: list[list[Point]] = []
    for i, line in enumerate(_list(value, "line_of_sight")):
        if not isinstance(line, list) or len(cast(list[object], line)) < 2:
            raise _Fault(f"line_of_sight[{i}] must be two points or more")
        points: list[Point] = []
        for j, raw in enumerate(cast(list[object], line)):
            point = _point(raw)
            if point is None:
                raise _Fault(f"line_of_sight[{i}][{j}] is not a point")
            points.append(point)
        polylines.append(points)
    return polylines


def _portals(value: object) -> list[Piece]:
    portals: list[Piece] = []
    for i, raw in enumerate(_list(value, "portals")):
        portal = _object(raw)
        if portal is None:
            raise _Fault(f"portals[{i}] is not an object")
        bounds = portal.get("bounds")
        ends = [_point(b) for b in cast(list[object], bounds)] if isinstance(bounds, list) else []
        a, b = (ends[0], ends[1]) if len(ends) == 2 else (None, None)
        if a is None or b is None:
            raise _Fault(f"portals[{i}].bounds must be two points")
        portals.append(Piece(a, b))
    return portals


def _lights(value: object) -> list[Point]:
    lights: list[Point] = []
    for i, raw in enumerate(_list(value, "lights")):
        light = _object(raw)
        if light is None:
            raise _Fault(f"lights[{i}] is not an object")
        position = _point(light.get("position"))
        if position is None:
            raise _Fault(f"lights[{i}].position is missing or not a point")
        lights.append(position)
    return lights


def _image(value: object) -> bytes:
    if not isinstance(value, str) or not value:
        raise _Fault("image is missing or not text")
    try:
        return base64.b64decode(value, validate=True)
    except binascii.Error as exc:
        raise _Fault("image is not base64") from exc


def _unconfirmed(value: object) -> bool | None:
    """`lightmap_tracer.grid.confirmed` turned round; None when it is not said."""
    tracer = _object(value)
    grid = _object(tracer.get("grid")) if tracer is not None else None
    confirmed = grid.get("confirmed") if grid is not None else None
    return (not confirmed) if isinstance(confirmed, bool) else None
