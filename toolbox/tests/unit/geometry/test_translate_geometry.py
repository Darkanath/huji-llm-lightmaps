"""translate_geometry: core.geometry.translate_geometry and tools.translate_geometry.run.

Written from the spec (FR-032, FR-036, FR-068, user story 6 scenario 2, the "Duplicate
identifiers" edge case), data-model.md ("Coordinate systems", "Identifier rules", "Defaults
and limits", "Rules by tool": ``map_to_area`` then ``area_to_map`` returns the input exactly),
research.md R10 (geometry is listed by identifier, floats are rounded at the output) and the
catalogue entry.

How exactness and rounding are reconciled here: every output position is rounded to 6
decimals, so a position with more decimals cannot come back exactly. A position at that
precision, which is every position any tool returns, comes back exactly from either round
trip, with no trace of floating-point error.
"""

import inspect
import math
from pathlib import Path

import pytest
from pydantic import ValidationError

from tests.unit.geometry.conftest import Point, door, files_in, light, load_request, wall
from toolbox.core import geometry as core
from toolbox.core.errors import InvalidInput
from toolbox.models import (
    Door,
    GeometrySet,
    GridPoint,
    Light,
    TranslateGeometryInput,
    TranslateGeometryOutput,
    Wall,
)
from toolbox.tools import translate_geometry


def geometry(*items: Wall | Door | Light) -> GeometrySet:
    return GeometrySet(
        walls=[i for i in items if isinstance(i, Wall)],
        doors=[i for i in items if isinstance(i, Door)],
        lights=[i for i in items if isinstance(i, Light)],
    )


def to_area(given: GeometrySet, origin: Point) -> GeometrySet:
    return core.translate_geometry(given, GridPoint(x=origin[0], y=origin[1]), "map_to_area")


def to_map(given: GeometrySet, origin: Point) -> GeometrySet:
    return core.translate_geometry(given, GridPoint(x=origin[0], y=origin[1]), "area_to_map")


def point(p: GridPoint) -> Point:
    return (p.x, p.y)


def sample() -> GeometrySet:
    return geometry(
        wall("w1", (12, 7), (18, 7)),
        wall("w2", (18, 7), (18, 11.5)),
        door("d1", (12, 9), (12, 10), state="open"),
        light("l1", (15, 9)),
    )


# ------------------------------------------------------------------- both directions


def test_map_to_area_measures_from_the_area_top_left_corner() -> None:
    result = to_area(sample(), (10, 5))
    assert [(point(w.a), point(w.b)) for w in result.walls] == [
        ((2, 2), (8, 2)),
        ((8, 2), (8, 6.5)),
    ]
    assert [(point(d.a), point(d.b)) for d in result.doors] == [((2, 4), (2, 5))]
    assert [point(lamp.position) for lamp in result.lights] == [(5, 4)]


def test_area_to_map_adds_the_area_origin() -> None:
    area = geometry(wall("w1", (0, 0), (3, 0)), light("l1", (1.5, 2)))
    result = to_map(area, (20, 30))
    assert [(point(w.a), point(w.b)) for w in result.walls] == [((20, 30), (23, 30))]
    assert [point(lamp.position) for lamp in result.lights] == [(21.5, 32)]


def test_an_origin_with_fractions_and_a_negative_result_are_fine() -> None:
    # Geometry left of or above the area keeps its place relative to the area.
    result = to_area(geometry(wall("w1", (1, 2), (4.25, 2))), (2.5, 3.75))
    assert [(point(w.a), point(w.b)) for w in result.walls] == [((-1.5, -1.75), (1.75, -1.75))]


def test_a_zero_origin_changes_no_position() -> None:
    assert to_area(sample(), (0, 0)) == sample()
    assert to_map(sample(), (0, 0)) == sample()


# ------------------------------------------------------------- exact round trip (data-model)


def test_map_to_area_then_area_to_map_returns_the_input_exactly() -> None:
    # Scenario 2. In plain floating point (0.1 - 17.333333) + 17.333333 is
    # 0.10000000000000142, so the door's first end would not come back.
    given = geometry(
        wall("w1", (0.1, 0.7), (123.456789, 0.3)),
        door("d1", (0.3, 0.1), (0.6, 0.2)),
        light("l1", (999.999999, -0.000001)),
    )
    origin = (0.3, 17.333333)
    assert to_map(to_area(given, origin), origin) == given


def test_area_to_map_then_map_to_area_returns_the_input_exactly() -> None:
    given = geometry(wall("w1", (0.1, 0.2), (0.7, 0.3)), light("l1", (0.000001, 4.4)))
    origin = (1e-6, 3.3)
    assert to_area(to_map(given, origin), origin) == given


def test_positions_carry_no_floating_point_error() -> None:
    result = to_map(geometry(light("l1", (0.1, 0.7))), (0.2, 0.1))
    assert point(result.lights[0].position) == (0.3, 0.8)


def test_output_positions_are_rounded_to_six_decimals() -> None:
    result = to_area(geometry(wall("w1", (1.1234567, 2), (3, 2.0000004))), (1, 0))
    (moved,) = result.walls
    assert (point(moved.a), point(moved.b)) == ((0.123457, 2), (2, 2))


def test_a_position_with_more_decimals_comes_back_rounded_to_six() -> None:
    given = geometry(light("l1", (1.1234567, 2.98765432)))
    back = to_map(to_area(given, (0.5, 0.5)), (0.5, 0.5))
    assert point(back.lights[0].position) == (1.123457, 2.987654)


def test_an_item_shorter_than_the_output_precision_is_refused() -> None:
    # Its two ends would round to one point, and a wall must have length: the caller is told
    # which item, rather than receiving an internal error.
    with pytest.raises(InvalidInput) as error:
        to_area(geometry(wall("w1", (1, 1), (1.0000001, 1))), (0.5, 0.5))
    assert "w1" in error.value.message
    assert error.value.field == "geometry"


@pytest.mark.parametrize(
    ("given", "origin", "field"),
    [
        (geometry(wall("w1", (math.inf, 1), (2, 1))), (0.5, 0.5), "geometry"),
        (geometry(light("l1", (1, math.nan))), (0.5, 0.5), "geometry"),
        (sample(), (math.nan, 0), "area_origin"),
        (sample(), (0, -math.inf), "area_origin"),
    ],
)
def test_a_coordinate_that_is_not_a_finite_number_is_refused(
    given: GeometrySet, origin: Point, field: str
) -> None:
    # The models accept infinity and NaN; translation reports them as invalid input rather
    # than failing with an internal error.
    with pytest.raises(InvalidInput) as error:
        to_area(given, origin)
    assert error.value.field == field


# -------------------------------------------------------- identifiers and kinds (FR-068)


def test_identifiers_kinds_and_other_fields_are_unchanged() -> None:
    lamp = light("l1", (15, 9)).model_copy(update={"color": "#ffaa00", "intensity": 0.5})
    given = geometry(
        wall("w1", (12, 7), (18, 7)), door("d1", (12, 9), (12, 10), state="open"), lamp
    )
    for direction in ("map_to_area", "area_to_map"):
        result = core.translate_geometry(given, GridPoint(x=3, y=4), direction)
        assert [w.id for w in result.walls] == ["w1"]
        assert [(d.id, d.state) for d in result.doors] == [("d1", "open")]
        (moved,) = result.lights
        assert (moved.id, moved.range, moved.color, moved.intensity) == (
            "l1",
            lamp.range,
            "#ffaa00",
            0.5,
        )


def test_every_item_keeps_its_direction() -> None:
    (moved,) = to_area(geometry(wall("w1", (9, 1), (2, 6))), (1, 1)).walls
    assert (point(moved.a), point(moved.b)) == ((8, 0), (1, 5))


def test_geometry_is_listed_by_identifier() -> None:
    given = geometry(
        wall("w9", (1, 1), (2, 1)), wall("w10", (1, 2), (2, 2)), wall("a", (1, 3), (2, 3))
    )
    assert [w.id for w in to_area(given, (1, 1)).walls] == ["a", "w10", "w9"]


def test_the_result_does_not_depend_on_input_order() -> None:
    given = sample()
    reordered = GeometrySet(
        walls=list(reversed(given.walls)), doors=given.doors, lights=given.lights
    )
    assert to_area(reordered, (3, 2)) == to_area(given, (3, 2))


def test_a_repeated_call_gives_identical_output() -> None:
    assert (
        to_area(sample(), (3, 2)).model_dump_json() == to_area(sample(), (3, 2)).model_dump_json()
    )


def test_an_empty_set_gives_an_empty_result() -> None:
    assert to_area(GeometrySet(), (3, 2)) == GeometrySet()


def test_no_grid_and_no_tolerance_is_taken() -> None:
    assert list(inspect.signature(core.translate_geometry).parameters) == [
        "geometry",
        "area_origin",
        "direction",
    ]


# ------------------------------------------------------------------------ input errors


def test_a_repeated_identifier_is_refused_as_duplicate_id() -> None:
    request = load_request("translate_geometry")
    request["geometry"]["doors"] = [
        {"id": request["geometry"]["walls"][0]["id"], "a": {"x": 0, "y": 0}, "b": {"x": 1, "y": 0}}
    ]
    with pytest.raises(ValidationError) as error:
        TranslateGeometryInput.model_validate(request)
    assert [e["type"] for e in error.value.errors()] == ["duplicate_id"]


@pytest.mark.parametrize(
    "change",
    [
        {"direction": "area_to_area"},
        {"direction": None},
        {"area_origin": {"x_px": 0, "y_px": 0}},
        {"area_origin": {"x": 1}},
        {"unit": "px"},
        {"tolerance": 0.1},
    ],
)
def test_invalid_input_is_refused(change: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        TranslateGeometryInput.model_validate({**load_request("translate_geometry"), **change})


@pytest.mark.parametrize("field", ["direction", "area_origin", "geometry"])
def test_a_missing_field_is_refused(field: str) -> None:
    request = load_request("translate_geometry")
    del request[field]
    with pytest.raises(ValidationError):
        TranslateGeometryInput.model_validate(request)


# ----------------------------------------------------------------------- the tool module


def test_run_translates_with_the_core_function(store_root: Path) -> None:
    request = TranslateGeometryInput(
        geometry=sample(), area_origin=GridPoint(x=10, y=5), direction="map_to_area"
    )
    result = translate_geometry.run(request, store_root)
    assert result == TranslateGeometryOutput(
        geometry=core.translate_geometry(request.geometry, request.area_origin, "map_to_area")
    )
    assert point(result.geometry.lights[0].position) == (5, 4)


def test_run_round_trips_exactly(store_root: Path) -> None:
    request = TranslateGeometryInput.model_validate(load_request("translate_geometry"))
    there = translate_geometry.run(request, store_root)
    back = translate_geometry.run(
        request.model_copy(
            update={
                "geometry": there.geometry,
                "direction": "map_to_area" if request.direction == "area_to_map" else "area_to_map",
            }
        ),
        store_root,
    )
    assert back.geometry == request.geometry


def test_run_stores_nothing_and_repeats_exactly(store_root: Path) -> None:
    request = TranslateGeometryInput.model_validate(load_request("translate_geometry"))
    before = files_in(store_root)
    first = translate_geometry.run(request, store_root)
    second = translate_geometry.run(request, store_root)
    assert first.model_dump_json() == second.model_dump_json()
    assert files_in(store_root) == before
    assert translate_geometry.WRITES_TO_STORE is False


def test_example_request_runs(store_root: Path) -> None:
    request = TranslateGeometryInput.model_validate(load_request("translate_geometry"))
    result = translate_geometry.run(request, store_root)
    assert result.geometry != request.geometry
    assert [w.id for w in result.geometry.walls] == sorted(w.id for w in request.geometry.walls)


def test_the_description_is_the_catalogue_entry() -> None:
    assert translate_geometry.DESCRIPTION == (
        "Shift geometry between an area's own coordinates, measured from the area's top-left "
        "corner, and whole-map coordinates. Use it when you worked on a crop and need map "
        "coordinates, or the reverse. Returns the shifted geometry with the same identifiers."
    )
    assert translate_geometry.INPUT is TranslateGeometryInput
    assert translate_geometry.OUTPUT is TranslateGeometryOutput
