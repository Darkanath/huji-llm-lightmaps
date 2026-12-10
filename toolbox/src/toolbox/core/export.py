"""Export tools' pure functions: validate a Universal VTT document, and assemble one.

Nothing here reads or writes a file. The Universal VTT schema arrives as a parsed value
(plan.md "Layers"), and documents and images arrive and leave as bytes; the tool modules load
and store them.

Problem codes reported by ``validate_uvtt`` (stable; ``Problem.code``):

- ``document.not_json``: the bytes are not a JSON text.
- ``document.not_uvtt``: JSON, but not an object holding any Universal VTT field.
- ``schema.<keyword>``: a schema keyword failed, e.g. ``schema.required``. For a missing
  member the path names the member itself.
- ``image.unreadable``: the embedded image does not decode as PNG, JPEG or WebP.
- ``resolution.map_size_mismatch``: ``map_size * pixels_per_grid`` is more than
  ``config.EXPORT_MAP_SIZE_TOLERANCE_PX`` from the image's size, on that axis.
- ``geometry.outside_map``: a point lies outside ``[map_origin, map_origin + map_size]`` by
  more than the output precision (see ``inside_map``).
- ``lightmap_tracer.invalid``: the toolbox's own record is not in the shape it writes.

The first two are reported alone: something that is not a document has no parts to judge. A
check that depends on a part the schema rejected is not run, so a damaged part is reported
once, by the schema.
"""

import base64
import binascii
import io
import json
import math
import warnings
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal, cast

import jsonschema
from PIL import Image, UnidentifiedImageError

from toolbox import config
from toolbox.core import coords
from toolbox.core.errors import (
    DuplicateId,
    GeometryOutOfBounds,
    GridNotExportable,
    GridUnconfirmed,
    ImageUnreadable,
    InternalError,
    InvalidInput,
)
from toolbox.models import (
    AssembleUvttOutput,
    Door,
    GeometrySet,
    Grid,
    GridPoint,
    Light,
    Problem,
    ValidateUvttOutput,
)

type Json = Any
type Path = tuple[str | int, ...]

_UVTT_FIELDS: Final = frozenset(
    {
        "format",
        "resolution",
        "line_of_sight",
        "objects_line_of_sight",
        "portals",
        "environment",
        "lights",
        "image",
    }
)
"""Top-level fields of the format. An object with none of them is not a document."""
_IMAGE_FORMATS: Final = frozenset({"PNG", "JPEG", "WEBP"})
_SOURCES: Final = ("given", "detected", "estimated")


# ------------------------------------------------------------------------- validate_uvtt


def validate_uvtt(data: bytes, schema: Mapping[str, Any]) -> ValidateUvttOutput:
    """Every problem in a document, by JSON Pointer and code, and its grid record (FR-043 to
    FR-045, FR-064). An invalid document is a normal answer, never an error."""
    doc = _parse(data)
    if isinstance(doc, Problem):
        return ValidateUvttOutput(valid=False, problems=[doc], grid_unconfirmed=None)

    problems = _schema_problems(doc, schema)
    rejected = [problem.path for problem in problems]
    width_height = None
    if not _under(rejected, ("image",)):
        width_height, problem = _image_size(doc["image"])
        if problem is not None:
            problems.append(problem)
    if not _under(rejected, ("resolution",)):
        resolution = doc["resolution"]
        if width_height is not None:
            problems.extend(_map_size_problems(resolution, width_height))
        problems.extend(_outside_map_problems(doc, resolution))
    record_problems, grid_unconfirmed = _read_record(doc)
    problems.extend(record_problems)

    problems.sort(key=lambda p: (p.path, p.code, p.message))
    return ValidateUvttOutput(
        valid=not problems, problems=problems, grid_unconfirmed=grid_unconfirmed
    )


def _parse(data: bytes) -> dict[str, Json] | Problem:
    """The document as a JSON object, or the one problem that says it is not a document."""

    def refuse_constant(name: str) -> None:
        raise ValueError(f"{name} is not a JSON value")

    try:
        doc = json.loads(data.decode("utf-8"), parse_constant=refuse_constant)
    except (UnicodeDecodeError, ValueError):
        return Problem(
            path="",
            code="document.not_json",
            message="the file is not JSON text, so it is not a Universal VTT document",
        )
    obj = _object(doc)
    if obj is None or not _UVTT_FIELDS.intersection(obj):
        return Problem(
            path="",
            code="document.not_uvtt",
            message="the file is JSON but not a Universal VTT document: it is not an object "
            f"holding any of the fields {', '.join(sorted(_UVTT_FIELDS))}",
        )
    return obj


def _schema_problems(doc: dict[str, Json], schema: Mapping[str, Any]) -> list[Problem]:
    validator = jsonschema.Draft202012Validator(schema)
    problems: list[Problem] = []
    errors: Iterator[jsonschema.ValidationError] = validator.iter_errors(doc)  # pyright: ignore[reportUnknownMemberType]
    for error in errors:
        path: Path = tuple(error.absolute_path)
        if error.validator == "required":
            for name in _missing(error):
                problems.append(
                    Problem(
                        path=pointer((*path, name)),
                        code="schema.required",
                        message=f"the required member '{name}' is missing",
                    )
                )
            continue
        problems.append(
            Problem(path=pointer(path), code=f"schema.{error.validator}", message=error.message)
        )
    return problems


def _missing(error: jsonschema.ValidationError) -> list[str]:
    """The member a ``required`` error is about. jsonschema reports one error per missing
    member and names it only in the message."""
    names = _array(cast(Json, error.validator_value)) or []
    instance = _object(cast(Json, error.instance)) or {}
    missing = [str(n) for n in names if n not in instance]
    named = [n for n in missing if error.message == f"{n!r} is a required property"]
    return named or missing


def pointer(path: Path) -> str:
    """A JSON Pointer (RFC 6901) to a place in the document."""
    return "".join("/" + str(step).replace("~", "~0").replace("/", "~1") for step in path)


def _under(paths: Sequence[str], prefix: Path) -> bool:
    """Whether any problem path is at ``prefix`` or inside it."""
    base = pointer(prefix)
    return any(path == base or path.startswith(base + "/") for path in paths)


# ----------------------------------------------------------------------------- image


def _image_size(encoded: str) -> tuple[tuple[int, int] | None, Problem | None]:
    """The embedded image's width and height, after checking it decodes in full."""
    try:
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        return None, _unreadable("the image field is not valid base64")
    try:
        return image_size(data), None
    except ValueError as error:
        return None, _unreadable(str(error))


def image_size(data: bytes) -> tuple[int, int]:
    """Width and height of PNG, JPEG or WebP bytes that decode in full. ``ValueError``
    otherwise, saying why."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                if image.format not in _IMAGE_FORMATS:
                    raise ValueError(
                        f"the image is {image.format or 'of an unknown type'}; "
                        "a PNG, JPEG or WebP image is accepted"
                    )
                image.load()
                return image.size
    except Image.DecompressionBombError as error:
        raise ValueError("the image declares a size too large to open") from error
    except (UnidentifiedImageError, OSError, SyntaxError) as error:
        raise ValueError("the image does not decode as PNG, JPEG or WebP") from error


def _unreadable(message: str) -> Problem:
    return Problem(path="/image", code="image.unreadable", message=message)


# ------------------------------------------------------------ map size and geometry


def _map_size_problems(resolution: dict[str, Json], width_height: tuple[int, int]) -> list[Problem]:
    pixels_per_grid = resolution["pixels_per_grid"]
    size = resolution["map_size"]
    problems: list[Problem] = []
    for axis, image_px, word in (("x", width_height[0], "width"), ("y", width_height[1], "height")):
        stated = size[axis] * pixels_per_grid
        if abs(stated - image_px) > config.EXPORT_MAP_SIZE_TOLERANCE_PX:
            problems.append(
                Problem(
                    path=pointer(("resolution", "map_size", axis)),
                    code="resolution.map_size_mismatch",
                    message=f"map_size.{axis} {size[axis]} cells at {pixels_per_grid} pixels "
                    f"per cell is {_number(stated)} pixels, but the image's {word} is "
                    f"{image_px} pixels; they may differ by at most "
                    f"{_number(config.EXPORT_MAP_SIZE_TOLERANCE_PX)} pixel",
                )
            )
    return problems


def _outside_map_problems(doc: dict[str, Json], resolution: dict[str, Json]) -> list[Problem]:
    origin, size = resolution["map_origin"], resolution["map_size"]
    left, top = origin["x"], origin["y"]
    right, bottom = left + size["x"], top + size["y"]
    problems: list[Problem] = []
    for path, point in _points(doc):
        if not inside_map(point["x"], point["y"], (left, top, right, bottom)):
            problems.append(
                Problem(
                    path=pointer(path),
                    code="geometry.outside_map",
                    message=f"the point ({_number(point['x'])}, {_number(point['y'])}) lies "
                    f"outside the map, which spans x {_number(left)} to {_number(right)} and "
                    f"y {_number(top)} to {_number(bottom)} cells",
                )
            )
    return problems


_EDGE_SLACK: Final = 10.0**-config.ROUND_CELLS_DECIMALS
"""One step of output precision, in cells."""


def inside_map(x: float, y: float, bounds: tuple[float, float, float, float]) -> bool:
    """Whether a point lies inside the map ``(left, top, right, bottom)``, edges included,
    give or take one step of output precision.

    The far edges are ``map_origin + map_size``, two values each rounded to 6 decimals, so
    they can fall up to one millionth of a cell short of where the image ends; a position on
    that edge, rounded on its own, can then lie one millionth beyond it. The step is the
    whole of the slack, and the difference is rounded to the same precision, so that
    floating-point noise in the subtraction does not decide. ``assemble_uvtt`` and
    ``validate_uvtt`` both use this test, so they cannot disagree.
    """
    left, top, right, bottom = bounds

    def beyond(low: float, value: float, high: float) -> bool:
        decimals = config.ROUND_CELLS_DECIMALS
        return round(low - value, decimals) > _EDGE_SLACK or (
            round(value - high, decimals) > _EDGE_SLACK
        )

    # NaN fails every comparison, so test for "inside" and not for "beyond" alone.
    finite = math.isfinite(x) and math.isfinite(y)
    return finite and not (beyond(left, x, right) or beyond(top, y, bottom))


def _points(doc: Mapping[str, Json]) -> Iterator[tuple[Path, dict[str, float]]]:
    """Every well-formed point of the document's geometry, with its path. Parts the schema
    rejected are skipped: they are already reported."""
    for field in ("line_of_sight", "objects_line_of_sight"):
        for i, line in _items(doc.get(field)):
            for j, point in _items(line):
                if (found := _point(point)) is not None:
                    yield (field, i, j), found
    for i, portal in _items(doc.get("portals")):
        portal = _object(portal) or {}
        if (found := _point(portal.get("position"))) is not None:
            yield ("portals", i, "position"), found
        for j, point in _items(portal.get("bounds")):
            if (found := _point(point)) is not None:
                yield ("portals", i, "bounds", j), found
    for i, lamp in _items(doc.get("lights")):
        if (found := _point((_object(lamp) or {}).get("position"))) is not None:
            yield ("lights", i, "position"), found


def _object(value: Json) -> dict[str, Json] | None:
    return cast(dict[str, Json], value) if isinstance(value, dict) else None


def _array(value: Json) -> list[Json] | None:
    return cast(list[Json], value) if isinstance(value, list) else None


def _items(value: Json) -> list[tuple[int, Json]]:
    return list(enumerate(_array(value) or []))


def _point(value: Json) -> dict[str, float] | None:
    """The value as a point with numeric ``x`` and ``y``, or None."""
    obj = _object(value)
    if obj is None or not all(_is_number(obj.get(axis)) for axis in ("x", "y")):
        return None
    return cast(dict[str, float], obj)


def _is_number(value: Json) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _number(value: float) -> str:
    """A number as a person would write it: 25, not 25.0."""
    return f"{value:g}" if math.isfinite(value) else str(value)


# --------------------------------------------------------------- the toolbox's record


def _read_record(doc: dict[str, Json]) -> tuple[list[Problem], bool | None]:
    """The ``lightmap_tracer`` record (data-model.md ``Grid``): any problems with it, and
    ``grid_unconfirmed`` read from it; null when there is no usable record."""
    if "lightmap_tracer" not in doc:
        return [], None
    record = _object(doc["lightmap_tracer"])
    if record is None:
        return [_record_problem(("lightmap_tracer",), "must be an object holding 'grid'")], None
    grid = _object(record.get("grid"))
    if grid is None:
        return [
            _record_problem(
                ("lightmap_tracer", "grid"),
                "must be an object holding 'source', 'confirmed' and 'confidence'",
            )
        ], None
    problems: list[Problem] = []
    if grid.get("source") not in _SOURCES:
        problems.append(
            _record_problem(("lightmap_tracer", "grid", "source"), f"must be one of {_SOURCES}")
        )
    confirmed = grid.get("confirmed")
    if not isinstance(confirmed, bool):
        problems.append(
            _record_problem(("lightmap_tracer", "grid", "confirmed"), "must be true or false")
        )
    confidence = grid.get("confidence")
    if confidence is not None and not (_is_number(confidence) and 0 <= confidence <= 1):
        problems.append(
            _record_problem(
                ("lightmap_tracer", "grid", "confidence"), "must be null or a number from 0 to 1"
            )
        )
    if problems or not isinstance(confirmed, bool):
        return problems, None
    return [], not confirmed


def _record_problem(path: Path, rule: str) -> Problem:
    return Problem(
        path=pointer(path),
        code="lightmap_tracer.invalid",
        message=f"the toolbox's grid record is damaged: {pointer(path)} {rule}",
    )


# ------------------------------------------------------------------------- assemble_uvtt
#
# research.md R9 "How the toolbox writes a document". The checks run in this order, and
# nothing is built until all pass:
#
#   1. the cell size is within 0.01 pixel of a whole number (FR-059); first, because its
#      remedy already ends in the user confirming the rounded grid
#   2. the grid is confirmed, or the caller explicitly allows an unconfirmed one (FR-056)
#   3. identifiers are unique; the image decodes
#   4. every position lies inside the map
#
# The document is then validated against the schema it was handed, and returned only if it
# passes (FR-042): the caller stores it, so an invalid document is never stored.

FORMAT_VERSION: Final = 0.3
_AMBIENT_LIGHT: Final = "ffffffff"
"""White, fully opaque: colours are eight hexadecimal digits, alpha first, with no '#'."""
_OPAQUE: Final = "ff"

type GridSource = Literal["given", "detected", "estimated"]


@dataclass(frozen=True)
class AssembledDocument:
    """A document that passed validation, as bytes, with the summary the tool returns."""

    data: bytes
    map_size_cells: GridPoint
    pixels_per_grid: int
    walls: int
    doors: int
    lights: int
    grid_unconfirmed: bool
    grid_source: GridSource
    grid_confidence: float | None

    def output(self, document_id: str) -> AssembleUvttOutput:
        """The tool's result, once the document is stored under ``document_id``."""
        return AssembleUvttOutput(
            document_id=document_id,
            map_size_cells=self.map_size_cells,
            pixels_per_grid=self.pixels_per_grid,
            walls=self.walls,
            doors=self.doors,
            lights=self.lights,
            grid_unconfirmed=self.grid_unconfirmed,
            grid_source=self.grid_source,
            grid_confidence=self.grid_confidence,
        )


def assemble_uvtt(
    image: bytes,
    grid: Grid,
    geometry: GeometrySet,
    schema: Mapping[str, Any],
    *,
    grid_confidence: float | None = None,
    allow_unconfirmed_grid: bool = False,
    checked_size: tuple[int, int] | None = None,
) -> AssembledDocument:
    """Build a Universal VTT document from the original image's bytes, the grid and the
    agent's geometry (FR-039 to FR-042). The image is embedded unchanged; every wall, door and
    light supplied appears once, and nothing else does (FR-065, FR-067).

    ``checked_size`` is the image's width and height when the caller has already decoded it in
    full, as the image store does; the image is then not decoded again before the document is
    built. The finished document is still validated in full, its image included."""
    pixels_per_grid = _pixels_per_grid(grid)
    if not grid.confirmed and not allow_unconfirmed_grid:
        raise _unconfirmed(grid)
    _require_unique_identifiers(geometry)
    _require_finite_lights(geometry)
    try:
        width, height = checked_size or image_size(image)
    except ValueError as error:
        raise ImageUnreadable(
            str(error), field="image_id", accepted="a PNG, JPEG or WebP image"
        ) from error

    # The map is the image: from its top-left corner in cells, (-ox / s, -oy / s), for as
    # many of the format's cells as fit, so that map_size * pixels_per_grid is the image.
    left, top = coords.round_cells_pair(coords.image_origin_cells(grid))
    size_x = coords.round_cells(width / pixels_per_grid)
    size_y = coords.round_cells(height / pixels_per_grid)
    _require_inside(geometry, (left, top, left + size_x, top + size_y))

    doc: dict[str, Json] = {
        "format": FORMAT_VERSION,
        "resolution": {
            "map_origin": _xy(left, top),
            "map_size": _xy(size_x, size_y),
            "pixels_per_grid": pixels_per_grid,
        },
        "line_of_sight": [[_at(w.a), _at(w.b)] for w in geometry.walls],
        "objects_line_of_sight": [],
        "portals": [_portal(d) for d in geometry.doors],
        "environment": {"baked_lighting": True, "ambient_light": _AMBIENT_LIGHT},
        "lights": [_light(lamp) for lamp in geometry.lights],
        "image": base64.b64encode(image).decode("ascii"),
        "lightmap_tracer": {
            "grid": {
                "source": grid.source,
                "confirmed": grid.confirmed,
                "confidence": grid_confidence,
            }
        },
    }
    data = json.dumps(doc, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()

    report = validate_uvtt(data, schema)
    if not report.valid:
        found = "; ".join(f"{p.path or '/'} {p.code}: {p.message}" for p in report.problems)
        raise InternalError.from_exception(
            RuntimeError(f"the assembled document failed validation: {found}")
        )
    return AssembledDocument(
        data=data,
        map_size_cells=GridPoint(x=size_x, y=size_y),
        pixels_per_grid=pixels_per_grid,
        walls=len(geometry.walls),
        doors=len(geometry.doors),
        lights=len(geometry.lights),
        grid_unconfirmed=not grid.confirmed,
        grid_source=grid.source,
        grid_confidence=grid_confidence,
    )


def _pixels_per_grid(grid: Grid) -> int:
    """The whole number of pixels the cell size is within 0.01 pixel of. Any other cell size
    is refused, never rounded (FR-059, research.md R9)."""
    size = grid.cell_size_px
    whole = round(size)
    # Rounded so that 49.99, which is 0.01 from 50 but 0.010000000000005116 in floating
    # point, is within the limit as written.
    distance = round(abs(size - whole), 9)
    if distance <= config.EXPORT_CELL_SIZE_TOLERANCE_PX and whole >= 1:
        return whole
    limit = _number(config.EXPORT_CELL_SIZE_TOLERANCE_PX)
    raise GridNotExportable(
        f"the cell size is {_number(size)} pixels, {_number(distance)} pixel from the nearest "
        f"whole number, {max(whole, 1)}. A Universal VTT file holds a whole number of pixels "
        "per cell and the image is embedded unchanged, so this grid cannot be written exactly",
        field="grid.cell_size_px",
        accepted=f"a cell size within {limit} pixel of a whole number of at least 1",
    )


def _unconfirmed(grid: Grid) -> GridUnconfirmed:
    origin = grid.origin_px
    return GridUnconfirmed(
        f"the grid ({_number(grid.cell_size_px)} pixel cells, origin "
        f"({_number(origin.x_px)}, {_number(origin.y_px)}) pixels, source {grid.source}) has "
        "not been confirmed by the user, and a document is built only from a confirmed grid",
        field="grid.confirmed",
        accepted="a grid the user has confirmed",
    )


def _require_unique_identifiers(geometry: GeometrySet) -> None:
    """The model refuses a repeated identifier; a set built without validation still must
    not reach a document."""
    seen: set[str] = set()
    for item in (*geometry.walls, *geometry.doors, *geometry.lights):
        if item.id in seen:
            raise DuplicateId(
                f"identifier '{item.id}' is used by more than one wall, door or light",
                field="geometry",
                accepted="identifiers unique across walls, doors and lights",
            )
        seen.add(item.id)


def _require_finite_lights(geometry: GeometrySet) -> None:
    for lamp in geometry.lights:
        if not (math.isfinite(lamp.range) and math.isfinite(lamp.intensity)):
            raise InvalidInput(
                f"light '{lamp.id}' has range {lamp.range} and intensity {lamp.intensity}; "
                "both must be finite numbers",
                field="geometry.lights",
                accepted="a finite range in cells and a finite intensity",
            )


def _require_inside(geometry: GeometrySet, bounds: tuple[float, float, float, float]) -> None:
    """Every position, as it will be written, lies inside the map: the same test
    ``validate_uvtt`` applies to the document."""
    left, top, right, bottom = bounds

    def inside(point: GridPoint) -> bool:
        x, y = coords.round_cells(point.x), coords.round_cells(point.y)
        return inside_map(x, y, (left, top, right, bottom))

    outside = (
        [f"wall '{w.id}'" for w in geometry.walls if not (inside(w.a) and inside(w.b))]
        + [f"door '{d.id}'" for d in geometry.doors if not (inside(d.a) and inside(d.b))]
        + [f"light '{lamp.id}'" for lamp in geometry.lights if not inside(lamp.position)]
    )
    if outside:
        extent = (
            f"x {_number(left)} to {_number(right)} and y {_number(top)} to {_number(bottom)} cells"
        )
        raise GeometryOutOfBounds(
            f"{', '.join(outside)} {'lies' if len(outside) == 1 else 'lie'} outside the map, "
            f"which spans {extent}",
            field="geometry",
            accepted=f"positions within {extent}, edges included",
        )


def _xy(x: float, y: float) -> dict[str, float]:
    return {"x": x, "y": y}


def _at(point: GridPoint) -> dict[str, float]:
    return _xy(coords.round_cells(point.x), coords.round_cells(point.y))


def _portal(door: Door) -> dict[str, Json]:
    a, b = door.a, door.b
    return {
        "position": _xy(coords.round_cells((a.x + b.x) / 2), coords.round_cells((a.y + b.y) / 2)),
        "bounds": [_at(a), _at(b)],
        "rotation": coords.round_cells(math.atan2(b.y - a.y, b.x - a.x)),
        "closed": door.state == "closed",
        "freestanding": False,
    }


def _light(lamp: Light) -> dict[str, Json]:
    return {
        "position": _at(lamp.position),
        "range": lamp.range,
        "intensity": lamp.intensity,
        "color": _OPAQUE + lamp.color.removeprefix("#").lower(),
        "shadows": True,
    }
