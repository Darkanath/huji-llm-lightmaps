"""clip_geometry: core.geometry.clip_geometry and tools.clip_geometry.run.

Written from the spec (FR-031, FR-036, FR-037, FR-068, user story 6 scenarios 1 and 5, the
"Segments that vanish" and "Duplicate identifiers" edge cases), data-model.md ("Provenance",
"Identifier rules", "Defaults and limits", "Rules by tool"), research.md R10 (geometry is
listed by identifier, floats are rounded at the output) and the catalogue entry.

How the rectangle is read here: it is closed, so a point on its edge is inside. A wall or
door with no point inside is removed as ``outside_area``. One that meets the rectangle only
at a point, or whose part inside is shorter than the output precision, is left with no
length and is removed as ``zero_length`` (spec "Segments that vanish").
"""

import inspect
from pathlib import Path

import pytest
from pydantic import ValidationError

from tests.unit.geometry.conftest import Point, door, ends, files_in, light, load_request, wall
from toolbox.core import geometry as core
from toolbox.models import (
    ClipGeometryInput,
    ClipGeometryOutput,
    Derivation,
    Door,
    GeometrySet,
    GridPoint,
    GridRect,
    Light,
    Removal,
    Wall,
)
from toolbox.tools import clip_geometry

AREA = GridRect(x=0, y=0, width=10, height=10)


def clipped(*items: Wall | Door | Light, area: GridRect = AREA) -> ClipGeometryOutput:
    return core.clip_geometry(
        GeometrySet(
            walls=[i for i in items if isinstance(i, Wall)],
            doors=[i for i in items if isinstance(i, Door)],
            lights=[i for i in items if isinstance(i, Light)],
        ),
        area,
    )


def point(p: GridPoint) -> Point:
    return (p.x, p.y)


def derivation(result: ClipGeometryOutput, item_id: str) -> Derivation:
    (found,) = [d for d in result.provenance.derived if d.id == item_id]
    return found


def removal(result: ClipGeometryOutput, item_id: str) -> Removal:
    (found,) = [r for r in result.provenance.removed if r.id == item_id]
    return found


def inside(p: GridPoint, area: GridRect) -> bool:
    # Against the area's edges at output precision, which is what the tool clips to (decided
    # by the project owner on 2026-12-10): 0.2 + 0.7 is 0.8999999999999999 in floating point.
    right, bottom = round(area.x + area.width, 6), round(area.y + area.height, 6)
    return round(area.x, 6) <= p.x <= right and round(area.y, 6) <= p.y <= bottom


# ---------------------------------------------------------------- what is kept (FR-031)


def test_items_inside_are_kept_exactly_as_given() -> None:
    # Scenario 1.
    w = wall("w1", (1.123456789, 2), (8, 2))
    d = door("d1", (3, 3), (3, 4), state="open")
    lamp = light("l1", (5, 5))
    result = clipped(w, d, lamp)
    assert result.geometry.walls == [w]
    assert result.geometry.doors == [d]
    assert result.geometry.lights == [lamp]
    assert [d.change for d in result.provenance.derived] == ["unchanged"] * 3
    assert result.provenance.removed == []


def test_items_on_the_edge_of_the_area_are_inside() -> None:
    along_edge = wall("w1", (0, 0), (10, 0))
    corner_to_corner = wall("w2", (0, 10), (10, 0))
    end_on_edge = door("d1", (10, 4), (9, 4))
    lamp_on_corner = light("l1", (10, 10))
    result = clipped(along_edge, corner_to_corner, end_on_edge, lamp_on_corner)
    assert result.geometry.walls == [along_edge, corner_to_corner]
    assert result.geometry.doors == [end_on_edge]
    assert result.geometry.lights == [lamp_on_corner]
    assert result.provenance.removed == []


def test_a_light_inside_whose_range_reaches_outside_is_kept_unchanged() -> None:
    lamp = light("l1", (9, 9))
    assert lamp.range > 1
    assert clipped(lamp).geometry.lights == [lamp]


# --------------------------------------------------------- what is cut (FR-031, FR-037)


def test_a_wall_crossing_one_edge_is_cut_at_it_and_keeps_its_identifier() -> None:
    result = clipped(wall("w1", (5, 4), (15, 4)))
    (cut,) = result.geometry.walls
    assert cut.id == "w1"
    assert (point(cut.a), point(cut.b)) == ((5, 4), (10, 4))
    assert derivation(result, "w1") == Derivation(
        id="w1", kind="wall", sources=["w1"], change="cut"
    )
    assert result.provenance.removed == []


def test_a_wall_entering_from_outside_keeps_its_direction() -> None:
    (cut,) = clipped(wall("w1", (-3, 7), (2, 7))).geometry.walls
    assert (point(cut.a), point(cut.b)) == ((0, 7), (2, 7))


def test_a_wall_passing_right_through_is_cut_at_both_edges() -> None:
    (cut,) = clipped(wall("w1", (4, 15), (4, -5))).geometry.walls
    assert (point(cut.a), point(cut.b)) == ((4, 10), (4, 0))


def test_a_diagonal_wall_is_cut_on_its_own_line_exactly_at_the_edge() -> None:
    # The line y = x / 3 + 1 leaves through x = 10 at y = 13 / 3.
    (cut,) = clipped(wall("w1", (-3, 0), (12, 5))).geometry.walls
    assert point(cut.a) == (0, 1)
    assert point(cut.b) == (10, round(13 / 3, 6))


def test_the_end_inside_a_cut_wall_is_kept_exactly_as_given() -> None:
    (cut,) = clipped(wall("w1", (1.123456789, 2.987654321), (21, 3))).geometry.walls
    assert point(cut.a) == (1.123456789, 2.987654321)
    assert cut.b.x == 10


def test_computed_positions_are_rounded_to_six_decimals() -> None:
    (cut,) = clipped(wall("w1", (-1, 0), (2, 1))).geometry.walls
    assert point(cut.a) == (0, round(1 / 3, 6))


def test_a_door_crossing_the_edge_is_cut_and_keeps_its_identifier_and_state() -> None:
    result = clipped(door("d1", (9.5, 5), (10.5, 5), state="open"))
    (cut,) = result.geometry.doors
    assert (cut.id, cut.state) == ("d1", "open")
    assert (point(cut.a), point(cut.b)) == ((9.5, 5), (10, 5))
    assert derivation(result, "d1").change == "cut"
    assert result.geometry.walls == []


def test_a_rectangle_anywhere_on_the_map_cuts_at_its_own_edges() -> None:
    area = GridRect(x=12.5, y=-3.25, width=4, height=2.5)
    (cut,) = clipped(wall("w1", (10, -2), (20, -2)), area=area).geometry.walls
    assert (point(cut.a), point(cut.b)) == ((12.5, -2), (16.5, -2))


def test_every_cut_end_lies_inside_the_area() -> None:
    area = GridRect(x=0.1, y=0.2, width=0.3, height=0.7)
    walls = [
        wall("w1", (0, 0), (1, 1)),
        wall("w2", (0.05, 0.9), (0.45, 0.1)),
        wall("w3", (-1, 0.55), (1, 0.55)),
        wall("w4", (0.3, -2), (0.31, 2)),
    ]
    result = clipped(*walls, area=area)
    assert len(result.geometry.walls) == 4
    for cut in result.geometry.walls:
        assert inside(cut.a, area), cut
        assert inside(cut.b, area), cut


# ------------------------------------------------------------ what is removed (FR-031)


def test_walls_and_doors_wholly_outside_are_removed() -> None:
    result = clipped(wall("w1", (11, 0), (20, 0)), door("d1", (-5, -5), (-4, -5)))
    assert result.geometry.walls == []
    assert result.geometry.doors == []
    assert removal(result, "w1") == Removal(id="w1", kind="wall", reason="outside_area")
    assert removal(result, "d1") == Removal(id="d1", kind="door", reason="outside_area")
    assert result.provenance.derived == []


def test_a_wall_passing_close_to_a_corner_without_touching_is_removed() -> None:
    # Its bounding box overlaps the area, but the line misses the corner (10, 10).
    result = clipped(wall("w1", (9, 12), (12, 9.5)))
    assert result.geometry.walls == []
    assert removal(result, "w1").reason == "outside_area"


def test_lights_outside_are_removed() -> None:
    near = light("l1", (10.000001, 5))
    far = light("l2", (-40, 3))
    kept = light("l3", (2, 2))
    result = clipped(near, far, kept)
    assert result.geometry.lights == [kept]
    assert [(r.id, r.kind, r.reason) for r in result.provenance.removed] == [
        ("l1", "light", "outside_area"),
        ("l2", "light", "outside_area"),
    ]


def test_a_wall_that_meets_the_area_only_at_a_corner_has_no_length_left() -> None:
    # Spec "Segments that vanish": removed, and the result says so.
    result = clipped(wall("w1", (-2, 8), (2, 12)), wall("w2", (10, 10), (12, 13)))
    assert result.geometry.walls == []
    assert [(r.id, r.reason) for r in result.provenance.removed] == [
        ("w1", "zero_length"),
        ("w2", "zero_length"),
    ]


def test_a_wall_ending_on_the_edge_from_outside_has_no_length_left() -> None:
    result = clipped(door("d1", (10, 3), (14, 3)))
    assert result.geometry.doors == []
    assert removal(result, "d1") == Removal(id="d1", kind="door", reason="zero_length")


def test_a_piece_shorter_than_the_output_precision_is_removed_as_zero_length() -> None:
    # The line x + y = 1e-7 cuts the corner (0, 0): both cut ends round to (0, 0).
    result = clipped(wall("w1", (-1, 1.0000001), (1.0000001, -1)))
    assert result.geometry.walls == []
    assert removal(result, "w1").reason == "zero_length"


# ------------------------------------------------- provenance and authorship (FR-037, 068)


def mixed() -> list[Wall | Door | Light]:
    return [
        wall("w1", (1, 1), (4, 1)),
        wall("w2", (8, 8), (14, 8)),
        wall("w3", (20, 20), (30, 20)),
        wall("w4", (-1, 9), (1, 11)),
        door("d1", (2, 9), (2, 12), state="open"),
        door("d2", (12, 1), (12, 2)),
        light("l1", (5, 5)),
        light("l2", (15, 5)),
    ]


def test_provenance_lists_what_was_cut_and_removed() -> None:
    # Scenario 5.
    result = clipped(*mixed())
    assert [(d.id, d.kind, d.sources, d.change) for d in result.provenance.derived] == [
        ("d1", "door", ["d1"], "cut"),
        ("l1", "light", ["l1"], "unchanged"),
        ("w1", "wall", ["w1"], "unchanged"),
        ("w2", "wall", ["w2"], "cut"),
    ]
    assert [(r.id, r.kind, r.reason, r.into) for r in result.provenance.removed] == [
        ("d2", "door", "outside_area", None),
        ("l2", "light", "outside_area", None),
        ("w3", "wall", "outside_area", None),
        ("w4", "wall", "zero_length", None),
    ]


def test_provenance_accounts_for_every_input_identifier_exactly_once() -> None:
    result = clipped(*mixed())
    derived = [s for d in result.provenance.derived for s in d.sources]
    removed = [r.id for r in result.provenance.removed]
    assert sorted(derived + removed) == sorted(i.id for i in mixed())


def test_every_output_item_carries_an_input_identifier_of_the_same_kind() -> None:
    items = mixed()
    result = clipped(*items)
    kinds = {i.id: type(i) for i in items}
    output = [*result.geometry.walls, *result.geometry.doors, *result.geometry.lights]
    assert output
    for item in output:
        assert kinds[item.id] is type(item)
    assert [d.id for d in result.provenance.derived] == sorted(i.id for i in output)


def test_a_cut_wall_lies_along_the_original() -> None:
    original = wall("w1", (-2, -1), (13, 11))
    (cut,) = clipped(original).geometry.walls
    # y = 0.8 x + 0.6: it enters through x = 0 and leaves through x = 10.
    assert ends(cut) == {(0, 0.6), (10, 8.6)}


# ------------------------------------------------------------------ order and repetition


def test_geometry_is_listed_by_identifier() -> None:
    result = clipped(
        wall("w9", (1, 1), (2, 1)), wall("w10", (1, 2), (2, 2)), wall("a", (1, 3), (2, 3))
    )
    assert [w.id for w in result.geometry.walls] == ["a", "w10", "w9"]


def test_the_result_does_not_depend_on_input_order() -> None:
    items = mixed()
    assert clipped(*items) == clipped(*reversed(items))


def test_clipping_twice_equals_clipping_once() -> None:
    once = clipped(*mixed())
    twice = core.clip_geometry(once.geometry, AREA)
    assert twice.geometry == once.geometry
    assert all(d.change == "unchanged" for d in twice.provenance.derived)
    assert twice.provenance.removed == []


def test_a_repeated_call_gives_identical_output() -> None:
    assert clipped(*mixed()).model_dump_json() == clipped(*mixed()).model_dump_json()


def test_an_empty_set_gives_an_empty_result() -> None:
    result = clipped()
    assert result.geometry == GeometrySet()
    assert result.provenance.derived == []
    assert result.provenance.removed == []


def test_no_grid_and_no_tolerance_is_taken() -> None:
    # Clipping works in cells only and has no tolerance in data-model.md "Defaults and limits".
    assert list(inspect.signature(core.clip_geometry).parameters) == ["geometry", "area"]


# ------------------------------------------------------------------------ input errors


def test_a_repeated_identifier_is_refused_as_duplicate_id() -> None:
    request = load_request("clip_geometry")
    request["geometry"]["lights"] = [
        {"id": request["geometry"]["walls"][0]["id"], "position": {"x": 1, "y": 1}, "range": 3}
    ]
    with pytest.raises(ValidationError) as error:
        ClipGeometryInput.model_validate(request)
    assert [e["type"] for e in error.value.errors()] == ["duplicate_id"]


@pytest.mark.parametrize(
    "change",
    [
        {"area": {"x": 0, "y": 0, "width": 0, "height": 5}},
        {"area": {"x": 0, "y": 0, "width": 5, "height": -1}},
        {"area": {"x": 0, "y": 0, "width": 5}},
        {"area": {"x_px": 0, "y_px": 0, "width_px": 5, "height_px": 5}},
        {"unit": "px"},
        {"tolerance": 0.1},
        {
            "grid": {
                "cell_size_px": 70,
                "origin_px": {"x_px": 0, "y_px": 0},
                "source": "given",
                "confirmed": True,
            }
        },
    ],
)
def test_invalid_input_is_refused(change: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ClipGeometryInput.model_validate({**load_request("clip_geometry"), **change})


def test_a_missing_area_is_refused() -> None:
    request = load_request("clip_geometry")
    del request["area"]
    with pytest.raises(ValidationError):
        ClipGeometryInput.model_validate(request)


# ----------------------------------------------------------------------- the tool module


def test_run_clips_with_the_core_function(store_root: Path) -> None:
    request = ClipGeometryInput(
        geometry=GeometrySet(walls=[wall("w1", (5, 4), (15, 4))]),
        area=GridRect(x=2, y=2, width=6, height=6),
    )
    result = clip_geometry.run(request, store_root)
    assert result == core.clip_geometry(request.geometry, request.area)
    assert point(result.geometry.walls[0].b) == (8, 4)


def test_run_stores_nothing_and_repeats_exactly(store_root: Path) -> None:
    request = ClipGeometryInput.model_validate(load_request("clip_geometry"))
    before = files_in(store_root)
    first = clip_geometry.run(request, store_root)
    second = clip_geometry.run(request, store_root)
    assert first.model_dump_json() == second.model_dump_json()
    assert files_in(store_root) == before
    assert clip_geometry.WRITES_TO_STORE is False


def test_example_request_runs(store_root: Path) -> None:
    request = ClipGeometryInput.model_validate(load_request("clip_geometry"))
    result = clip_geometry.run(request, store_root)
    changes = {d.change for d in result.provenance.derived}
    assert {"cut", "unchanged"} <= changes
    assert any(r.reason == "outside_area" for r in result.provenance.removed)
    assert any(r.kind == "light" for r in result.provenance.removed)


def test_the_description_is_the_catalogue_entry() -> None:
    assert clip_geometry.DESCRIPTION == (
        "Keep only the geometry inside a rectangle, cutting walls and doors that cross its edge "
        "and dropping lights outside it. Use it to limit geometry to the area you are "
        "responsible for. Returns the clipped geometry and which items were cut or removed."
    )
    assert clip_geometry.INPUT is ClipGeometryInput
    assert clip_geometry.OUTPUT is ClipGeometryOutput
