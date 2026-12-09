"""assemble_uvtt properties (SC-009, FR-041, FR-052, FR-056, FR-059, FR-063, FR-065, FR-067).

Written from the requirements, not from the implementation:

- Every document assembled from valid input passes ``validate_uvtt`` (SC-009).
- It holds exactly the walls, doors and lights supplied, one entry each, in order, at the
  supplied positions to output precision, with nothing added or dropped (FR-065, FR-067).
- The embedded image is the original byte for byte (FR-041).
- The grid's source and confirmation, and the confidence, reach the result and the document
  exactly as supplied (FR-052, FR-063).
- A cell size more than 0.01 pixel from a whole number is refused, confirmed or not, and
  never rounded (FR-059).
- An unconfirmed grid is refused unless the override is set, whatever its source, and the
  refusal never mentions the override (FR-056).

"Valid input": a grid whose cell size is within 0.01 pixel of a whole number, an origin
anywhere, and geometry anywhere on the map, edges included. The map spans the image: from
the image's top-left corner, ``(-ox / s, -oy / s)`` cells, for ``width / pixels_per_grid``
by ``height / pixels_per_grid`` cells (research.md R9, data-model.md "Coordinate systems").
Positions are drawn as fractions of the map's span, so the edges themselves come up.
"""

import base64
import functools
import json
import math
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tests.support import synth
from toolbox.core import export as core
from toolbox.core.errors import GridNotExportable, GridUnconfirmed
from toolbox.models import Door, GeometrySet, Grid, GridPoint, Light, PixelPoint, Wall

type Schema = dict[str, Any]
type Span = tuple[float, float, float, float]
"""left, top, width, height of the map, in cells."""

SIZES = ((300, 200), (97, 131), (1, 1), (640, 40))
"""Image sizes, in pixels: ordinary, odd, a single pixel, and a long strip."""
SOURCES = ("given", "detected", "estimated")
fractions = st.floats(0, 1, allow_nan=False, allow_infinity=False)


@functools.cache
def image_bytes(size: tuple[int, int]) -> bytes:
    width, height = size
    return synth.encode_png(synth.blank(width, height))


# ------------------------------------------------------------------------ strategies


@st.composite
def exportable_grids(draw: st.DrawFn, confirmed: bool | None = None) -> Grid:
    """A grid whose cell size is within 0.01 pixel of a whole number, origin anywhere."""
    whole = draw(st.integers(1, 400))
    offset = draw(st.sampled_from([0.0, 0.01, -0.01]) | st.floats(-0.01, 0.01))
    origins = st.floats(-5000, 5000, allow_nan=False, allow_infinity=False)
    return Grid(
        cell_size_px=whole + offset,
        origin_px=PixelPoint(x_px=draw(origins), y_px=draw(origins)),
        source=draw(st.sampled_from(SOURCES)),
        confirmed=draw(st.booleans()) if confirmed is None else confirmed,
    )


def span_of(grid: Grid, size: tuple[int, int]) -> Span:
    pixels_per_grid = round(grid.cell_size_px)
    return (
        -grid.origin_px.x_px / grid.cell_size_px,
        -grid.origin_px.y_px / grid.cell_size_px,
        size[0] / pixels_per_grid,
        size[1] / pixels_per_grid,
    )


@st.composite
def points_on(draw: st.DrawFn, span: Span) -> GridPoint:
    left, top, width, height = span
    return GridPoint(x=left + draw(fractions) * width, y=top + draw(fractions) * height)


@st.composite
def ends_on(draw: st.DrawFn, span: Span) -> tuple[GridPoint, GridPoint]:
    a = draw(points_on(span))
    b = draw(points_on(span).filter(lambda p: p != a))
    return a, b


@st.composite
def geometry_on(draw: st.DrawFn, span: Span) -> GeometrySet:
    """Walls, doors and lights anywhere on the map, edges included."""
    count = draw(st.integers(0, 12))
    kinds = draw(
        st.lists(st.sampled_from(["wall", "door", "light"]), min_size=count, max_size=count)
    )
    walls: list[Wall] = []
    doors: list[Door] = []
    lights: list[Light] = []
    for i, kind in enumerate(kinds):
        if kind == "light":
            lights.append(
                Light(
                    id=f"l{i}",
                    position=draw(points_on(span)),
                    range=draw(st.floats(1e-9, 100, allow_nan=False)),
                    color="#" + draw(st.from_regex(r"[0-9a-fA-F]{6}", fullmatch=True)),
                    intensity=draw(st.floats(1e-9, 10, allow_nan=False)),
                )
            )
        elif kind == "wall":
            a, b = draw(ends_on(span))
            walls.append(Wall(id=f"w{i}", a=a, b=b))
        else:
            a, b = draw(ends_on(span))
            doors.append(
                Door(id=f"d{i}", a=a, b=b, state=draw(st.sampled_from(["open", "closed"])))
            )
    return GeometrySet(walls=walls, doors=doors, lights=lights)


@st.composite
def valid_requests(
    draw: st.DrawFn,
) -> tuple[bytes, Grid, GeometrySet, float | None, bool]:
    size = draw(st.sampled_from(SIZES))
    grid = draw(exportable_grids())
    geometry = draw(geometry_on(span_of(grid, size)))
    confidence = draw(st.none() | st.floats(0, 1))
    allow = True if not grid.confirmed else draw(st.booleans())
    return image_bytes(size), grid, geometry, confidence, allow


def rounded(point: GridPoint) -> dict[str, float]:
    return {"x": round(point.x, 6) + 0.0, "y": round(point.y, 6) + 0.0}


# ------------------------------------------------------------------------ properties


@settings(max_examples=300, deadline=None)
@given(valid_requests())
def test_every_assembled_document_validates(
    uvtt_schema: Schema, case: tuple[bytes, Grid, GeometrySet, float | None, bool]
) -> None:
    image, grid, geometry, confidence, allow = case
    result = core.assemble_uvtt(
        image, grid, geometry, uvtt_schema, grid_confidence=confidence, allow_unconfirmed_grid=allow
    )
    report = core.validate_uvtt(result.data, uvtt_schema)
    assert report.problems == []
    assert report.valid is True
    assert report.grid_unconfirmed is (not grid.confirmed)


@settings(max_examples=200, deadline=None)
@given(valid_requests())
def test_the_document_holds_exactly_what_was_supplied(
    uvtt_schema: Schema, case: tuple[bytes, Grid, GeometrySet, float | None, bool]
) -> None:
    image, grid, geometry, confidence, allow = case
    result = core.assemble_uvtt(
        image, grid, geometry, uvtt_schema, grid_confidence=confidence, allow_unconfirmed_grid=allow
    )
    doc = json.loads(result.data)
    assert doc["line_of_sight"] == [[rounded(w.a), rounded(w.b)] for w in geometry.walls]
    assert [p["bounds"] for p in doc["portals"]] == [
        [rounded(d.a), rounded(d.b)] for d in geometry.doors
    ]
    assert [p["closed"] for p in doc["portals"]] == [d.state == "closed" for d in geometry.doors]
    assert [
        (lamp["position"], lamp["range"], lamp["intensity"], lamp["color"])
        for lamp in doc["lights"]
    ] == [
        (rounded(lamp.position), lamp.range, lamp.intensity, "ff" + lamp.color[1:].lower())
        for lamp in geometry.lights
    ]
    assert doc["objects_line_of_sight"] == []
    assert (result.walls, result.doors, result.lights) == (
        len(geometry.walls),
        len(geometry.doors),
        len(geometry.lights),
    )
    assert base64.b64decode(doc["image"], validate=True) == image
    assert doc["lightmap_tracer"] == {
        "grid": {"source": grid.source, "confirmed": grid.confirmed, "confidence": confidence}
    }
    assert (result.grid_source, result.grid_unconfirmed, result.grid_confidence) == (
        grid.source,
        not grid.confirmed,
        confidence,
    )
    assert doc["resolution"]["pixels_per_grid"] == round(grid.cell_size_px)


@settings(max_examples=200, deadline=None)
@given(
    whole=st.integers(0, 400),
    away=st.floats(0.0101, 0.5) | st.floats(-0.5, -0.0101),
    confirmed=st.booleans(),
    allow=st.booleans(),
)
def test_a_cell_size_away_from_whole_is_always_refused(
    uvtt_schema: Schema, whole: int, away: float, confirmed: bool, allow: bool
) -> None:
    cell_size = whole + away
    if cell_size <= 0:
        cell_size = abs(away)
    grid = Grid(
        cell_size_px=cell_size,
        origin_px=PixelPoint(x_px=0, y_px=0),
        source="given",
        confirmed=confirmed,
    )
    with pytest.raises(GridNotExportable):
        core.assemble_uvtt(
            image_bytes(SIZES[0]), grid, GeometrySet(), uvtt_schema, allow_unconfirmed_grid=allow
        )


@settings(max_examples=100, deadline=None)
@given(grid=exportable_grids(confirmed=False), confidence=st.none() | st.floats(0, 1))
def test_an_unconfirmed_grid_is_refused_without_naming_the_override(
    uvtt_schema: Schema, grid: Grid, confidence: float | None
) -> None:
    with pytest.raises(GridUnconfirmed) as caught:
        core.assemble_uvtt(
            image_bytes(SIZES[0]), grid, GeometrySet(), uvtt_schema, grid_confidence=confidence
        )
    assert "allow_unconfirmed_grid" not in caught.value.body().model_dump_json()


@settings(max_examples=100, deadline=None)
@given(valid_requests())
def test_assembly_is_repeatable(
    uvtt_schema: Schema, case: tuple[bytes, Grid, GeometrySet, float | None, bool]
) -> None:
    image, grid, geometry, confidence, allow = case

    def once() -> core.AssembledDocument:
        return core.assemble_uvtt(
            image,
            grid,
            geometry,
            uvtt_schema,
            grid_confidence=confidence,
            allow_unconfirmed_grid=allow,
        )

    assert once() == once()


@settings(max_examples=100, deadline=None)
@given(grid=exportable_grids(confirmed=True), data=st.data())
def test_the_map_is_the_image_in_cells(
    uvtt_schema: Schema, grid: Grid, data: st.DataObject
) -> None:
    size = data.draw(st.sampled_from(SIZES))
    result = core.assemble_uvtt(image_bytes(size), grid, GeometrySet(), uvtt_schema)
    resolution = json.loads(result.data)["resolution"]
    pixels_per_grid = round(grid.cell_size_px)
    assert math.isclose(resolution["map_size"]["x"] * pixels_per_grid, size[0], abs_tol=1e-3)
    assert math.isclose(resolution["map_size"]["y"] * pixels_per_grid, size[1], abs_tol=1e-3)
    assert resolution["map_origin"] == {
        "x": round(-grid.origin_px.x_px / grid.cell_size_px, 6) + 0.0,
        "y": round(-grid.origin_px.y_px / grid.cell_size_px, 6) + 0.0,
    }
