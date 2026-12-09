"""combine_areas: core.geometry.combine_areas and tools.combine_areas.run.

Written from the spec (FR-033 to FR-038, FR-049, FR-068, user story 6 scenarios 3 to 5, the
"Duplicate identifiers" edge case), data-model.md ("Provenance", "Identifier rules",
"Defaults and limits", "Rules by tool", "Flow") and the catalogue entry.

How the requirements are read here:

- An item "appears in more than one area" (FR-035) when an item of the same kind from another
  area lies along it within the tolerance and it lies along that item: both ends of each are
  within the tolerance of the other, or, for lights, the two positions are. A piece of a
  wall or door, both ends of which are on it, is that wall or door too. The smallest
  identifier survives; when the other copy reaches further, the survivor runs between the
  ends furthest apart. Items of one area are never each other's copies.
- A wall "continues across a shared border" (FR-034) when ``merge_segments`` would make its
  pieces one wall, bridging a gap of at most the tolerance. Corners that straddle a border are
  closed as ``join_endpoints`` closes them, because the flow in data-model.md runs no other
  tool between combining and export.
- Doors are never bridged: two doors that touch are a double door. A door cut by two
  overlapping areas is one door again only when its pieces overlap.
"""

import inspect
import itertools
from pathlib import Path

import pytest
from pydantic import ValidationError

from tests.unit.geometry.conftest import Point, door, files_in, light, load_request, wall
from toolbox import config
from toolbox.core import geometry as core
from toolbox.core.errors import DuplicateId
from toolbox.models import (
    AreaGeometry,
    CombineAreasInput,
    CombineAreasOutput,
    Derivation,
    Door,
    GeometrySet,
    GridPoint,
    GridRect,
    Light,
    Removal,
    Wall,
)
from toolbox.tools import combine_areas

WEST = GridRect(x=0, y=0, width=5, height=10)
EAST = GridRect(x=5, y=0, width=5, height=10)
"""Two adjacent areas sharing the border x = 5."""
LEFT = GridRect(x=0, y=0, width=6, height=10)
RIGHT = GridRect(x=4, y=0, width=6, height=10)
"""Two areas overlapping between x = 4 and x = 6."""

type Item = Wall | Door | Light


def area(rect: GridRect, *items: Item) -> AreaGeometry:
    return AreaGeometry(
        area=rect,
        geometry=GeometrySet(
            walls=[i for i in items if isinstance(i, Wall)],
            doors=[i for i in items if isinstance(i, Door)],
            lights=[i for i in items if isinstance(i, Light)],
        ),
    )


def combined(*areas: AreaGeometry, tolerance: float | None = None) -> CombineAreasOutput:
    if tolerance is None:
        return core.combine_areas(list(areas))
    return core.combine_areas(list(areas), tolerance=tolerance)


def point(p: GridPoint) -> Point:
    return (p.x, p.y)


def span(item: Wall | Door) -> tuple[Point, Point]:
    return (point(item.a), point(item.b))


def derivation(result: CombineAreasOutput, item_id: str) -> Derivation:
    (found,) = [d for d in result.provenance.derived if d.id == item_id]
    return found


def removal(result: CombineAreasOutput, item_id: str) -> Removal:
    (found,) = [r for r in result.provenance.removed if r.id == item_id]
    return found


def output_ids(result: CombineAreasOutput) -> list[str]:
    geometry = result.geometry
    return [i.id for i in [*geometry.walls, *geometry.doors, *geometry.lights]]


def mixed() -> list[AreaGeometry]:
    """Three areas in a row, overlapping, with a wall through all three, a copied wall, door
    and light, a corner and items of their own."""
    return [
        area(
            GridRect(x=0, y=0, width=6, height=10),
            wall("a:long", (1, 2), (6, 2)),
            wall("a:own", (1, 4), (1, 9)),
            wall("a:copy", (4.5, 5), (5.5, 7)),
            door("a:door", (4.5, 8), (5.5, 8), "open"),
            light("a:lamp", (5, 9)),
        ),
        area(
            GridRect(x=4, y=0, width=6, height=10),
            wall("b:long", (4, 2), (10, 2)),
            wall("b:copy", (4.5, 5), (5.5, 7)),
            door("b:door", (4.5, 8), (5.5, 8), "open"),
            light("b:lamp", (5, 9)),
            light("b:own", (7, 6)),
            wall("b:corner", (9, 3), (9, 2)),
        ),
        area(
            GridRect(x=8, y=0, width=6, height=10),
            wall("c:long", (8, 2), (13, 2)),
            wall("c:corner", (9, 3), (9, 2)),
            door("c:own", (12, 4), (12, 5)),
        ),
    ]


# ------------------------------------------------- one set in map coordinates (FR-033)


def test_items_of_every_area_are_returned_in_one_set() -> None:
    first, second = wall("a:w", (1, 1), (4, 1)), wall("b:w", (6, 8), (9, 8))
    opening, lamp = door("a:d", (2, 3), (2, 4), "open"), light("b:l", (7, 5))
    result = combined(area(WEST, first, opening), area(EAST, second, lamp))
    assert result.geometry == GeometrySet(walls=[first, second], doors=[opening], lights=[lamp])
    assert all(d.change == "unchanged" for d in result.provenance.derived)
    assert result.provenance.removed == []


def test_a_single_area_is_returned_as_given() -> None:
    walls, lamp = [wall("w1", (1, 1), (4, 1)), wall("w2", (4, 1), (4, 6))], light("l1", (2, 3))
    result = combined(area(WEST, *walls, lamp))
    assert result.geometry == GeometrySet(walls=walls, lights=[lamp])
    assert result.provenance.removed == []


def test_areas_with_no_geometry_give_an_empty_result() -> None:
    result = combined(area(WEST), area(EAST))
    assert result.geometry == GeometrySet()
    assert result.provenance.derived == []
    assert result.provenance.removed == []


def test_geometry_is_listed_by_identifier() -> None:
    result = combined(*mixed())
    for listed in (result.geometry.walls, result.geometry.doors, result.geometry.lights):
        assert [i.id for i in listed] == sorted(i.id for i in listed)
    assert [d.id for d in result.provenance.derived] == sorted(
        d.id for d in result.provenance.derived
    )
    assert [r.id for r in result.provenance.removed] == sorted(
        r.id for r in result.provenance.removed
    )


# ------------------------------------- walls continuing across a shared border (FR-034)


def test_a_wall_continuing_across_a_shared_border_becomes_one_wall() -> None:
    # Scenario 3.
    result = combined(
        area(WEST, wall("a:w", (1, 2), (5, 2))), area(EAST, wall("b:w", (5, 2), (9, 2)))
    )
    (only,) = result.geometry.walls
    assert only.id == "a:w"
    assert span(only) == ((1, 2), (9, 2))
    assert result.geometry.doors == []


def test_a_diagonal_wall_continuing_across_a_border_becomes_one_wall() -> None:
    result = combined(
        area(WEST, wall("a:w", (1, 1), (5, 3))), area(EAST, wall("b:w", (5, 3), (9, 5)))
    )
    (only,) = result.geometry.walls
    assert span(only) == ((1, 1), (9, 5))


def test_a_wall_cut_by_two_overlapping_areas_becomes_one_wall() -> None:
    result = combined(
        area(LEFT, wall("a:w", (1, 2), (6, 2))), area(RIGHT, wall("b:w", (4, 2), (9, 2)))
    )
    (only,) = result.geometry.walls
    assert only.id == "a:w"
    assert span(only) == ((1, 2), (9, 2))


def test_a_wall_through_three_areas_becomes_one_wall() -> None:
    result = combined(
        area(GridRect(x=0, y=0, width=4, height=4), wall("a:w", (1, 2), (4, 2))),
        area(GridRect(x=4, y=0, width=4, height=4), wall("b:w", (4, 2), (8, 2))),
        area(GridRect(x=8, y=0, width=4, height=4), wall("c:w", (8, 2), (11, 2))),
    )
    (only,) = result.geometry.walls
    assert only.id == "a:w"
    assert span(only) == ((1, 2), (11, 2))


def test_the_joined_wall_points_the_way_the_surviving_piece_did() -> None:
    result = combined(
        area(WEST, wall("a:w", (5, 2), (1, 2))), area(EAST, wall("b:w", (5, 2), (9, 2)))
    )
    assert span(result.geometry.walls[0]) == ((9, 2), (1, 2))


def test_pieces_that_nearly_meet_at_the_border_become_one_wall() -> None:
    result = combined(
        area(WEST, wall("a:w", (1, 2), (4.97, 2))), area(EAST, wall("b:w", (5.03, 2), (9, 2)))
    )
    (only,) = result.geometry.walls
    assert span(only) == ((1, 2), (9, 2))


def test_walls_on_one_line_with_a_doorway_between_them_stay_two() -> None:
    first, second = wall("a:w", (1, 2), (4.5, 2)), wall("b:w", (5.5, 2), (9, 2))
    result = combined(area(WEST, first), area(EAST, second))
    assert result.geometry.walls == [first, second]


def test_walls_meeting_at_a_corner_on_the_border_stay_two() -> None:
    first, second = wall("a:w", (1, 2), (5, 2)), wall("b:w", (5, 2), (5, 8))
    result = combined(area(WEST, first), area(EAST, second))
    assert result.geometry.walls == [first, second]
    assert all(d.change == "unchanged" for d in result.provenance.derived)


def test_a_corner_left_open_at_the_border_is_closed() -> None:
    # Two areas traced separately: the corner's two walls stop just short of each other.
    result = combined(
        area(WEST, wall("a:w", (1, 2), (4.96, 2))), area(EAST, wall("b:w", (5, 2.03), (5, 8)))
    )
    first, second = result.geometry.walls
    assert point(first.b) == point(second.a) == (5, 2)
    assert point(first.a) == (1, 2)
    assert point(second.b) == (5, 8)
    assert derivation(result, "a:w").change == "moved"
    assert derivation(result, "b:w").change == "moved"


# ------------------------------------------ items present in two areas (FR-035)


def test_a_wall_present_in_two_overlapping_areas_is_kept_once() -> None:
    # Scenario 4.
    result = combined(
        area(LEFT, wall("a:w", (4.5, 1), (5.5, 4))), area(RIGHT, wall("b:w", (4.5, 1), (5.5, 4)))
    )
    assert result.geometry.walls == [wall("a:w", (4.5, 1), (5.5, 4))]
    assert removal(result, "b:w") == Removal(id="b:w", kind="wall", reason="duplicate", into="a:w")
    assert derivation(result, "a:w") == Derivation(
        id="a:w", kind="wall", sources=["a:w"], change="unchanged"
    )


def test_a_door_present_in_two_overlapping_areas_is_kept_once() -> None:
    result = combined(
        area(LEFT, door("b:d", (5, 3), (5, 4), "open")),
        area(RIGHT, door("a:d", (5, 3), (5, 4), "closed")),
    )
    assert result.geometry.doors == [door("a:d", (5, 3), (5, 4), "closed")]
    assert result.geometry.walls == []
    assert removal(result, "b:d") == Removal(id="b:d", kind="door", reason="duplicate", into="a:d")


def test_a_light_present_in_two_overlapping_areas_is_kept_once() -> None:
    result = combined(area(LEFT, light("a:l", (5, 5))), area(RIGHT, light("b:l", (5, 5))))
    assert result.geometry.lights == [light("a:l", (5, 5))]
    assert removal(result, "b:l") == Removal(id="b:l", kind="light", reason="duplicate", into="a:l")


def test_copies_within_the_tolerance_are_one_item_and_the_survivor_is_as_given() -> None:
    kept_wall, kept_door, kept_light = (
        wall("a:w", (4.5, 1), (5.5, 4)),
        door("a:d", (5, 6), (5, 7)),
        light("a:l", (5, 9)),
    )
    result = combined(
        area(LEFT, kept_wall, kept_door, kept_light),
        area(
            RIGHT,
            wall("b:w", (4.53, 1.04), (5.46, 3.97)),
            door("b:d", (5.05, 6.02), (4.96, 7.05)),
            light("b:l", (5.06, 8.95)),
        ),
    )
    assert result.geometry == GeometrySet(walls=[kept_wall], doors=[kept_door], lights=[kept_light])
    assert sorted(r.id for r in result.provenance.removed) == ["b:d", "b:l", "b:w"]
    assert all(r.reason == "duplicate" for r in result.provenance.removed)


def test_a_copy_drawn_the_other_way_round_is_still_a_copy() -> None:
    result = combined(
        area(LEFT, wall("a:w", (4.5, 1), (5.5, 4))), area(RIGHT, wall("b:w", (5.5, 4), (4.5, 1)))
    )
    assert result.geometry.walls == [wall("a:w", (4.5, 1), (5.5, 4))]


def test_the_smallest_identifier_survives_whichever_area_holds_it() -> None:
    result = combined(
        area(LEFT, wall("z", (4.5, 1), (5.5, 4)), light("l9", (5, 5))),
        area(RIGHT, wall("m", (4.5, 1), (5.5, 4)), light("l10", (5, 5))),
    )
    # Compared as text, so "l10" comes before "l9".
    assert output_ids(result) == ["m", "l10"]
    assert removal(result, "z").into == "m"
    assert removal(result, "l9").into == "l10"


def test_an_item_present_in_three_areas_is_kept_once() -> None:
    rect = GridRect(x=0, y=0, width=10, height=10)
    result = combined(
        area(rect, light("c:l", (5, 5)), wall("c:w", (2, 2), (4, 6))),
        area(rect, light("a:l", (5, 5)), wall("a:w", (2, 2), (4, 6))),
        area(rect, light("b:l", (5, 5)), wall("b:w", (2, 2), (4, 6))),
    )
    assert output_ids(result) == ["a:w", "a:l"]
    assert {r.id: r.into for r in result.provenance.removed} == {
        "b:l": "a:l",
        "c:l": "a:l",
        "b:w": "a:w",
        "c:w": "a:w",
    }


def test_a_copy_of_a_wall_almost_too_short_to_exist_is_still_reported_as_a_duplicate() -> None:
    # Found by Hypothesis: the wall is so short that its direction cannot be computed.
    result = combined(
        area(LEFT, wall("a:w", (0, 0), (0, -2.225073858507e-311))),
        area(RIGHT, wall("b:w", (0, 0), (0, -2.225073858507e-311))),
        tolerance=0.01,
    )
    assert removal(result, "b:w") == Removal(id="b:w", kind="wall", reason="duplicate", into="a:w")
    # Shorter than the tolerance, so joining leaves it with no length, as it would on its own.
    assert removal(result, "a:w").reason == "zero_length"
    assert result.geometry.walls == []


def test_items_of_a_kind_within_the_tolerance_in_different_areas_become_one() -> None:
    # The documented limit (data-model.md "Rules by tool"): one area holds five lights within
    # the tolerance of each other, another holds one of them. Nothing tells which of the
    # five that one is, so all five are taken for it.
    crowd = [light(f"b:{n}", (5, 5)) for n in range(4)] + [light("b:4", (5.02, 5))]
    result = combined(area(RIGHT, *crowd), area(LEFT, light("a:0", (5.02, 5))))
    assert result.geometry.lights == [light("a:0", (5.02, 5))]
    assert {r.id: (r.reason, r.into) for r in result.provenance.removed} == {
        f"b:{n}": ("duplicate", "a:0") for n in range(5)
    }
    # Held by one area alone, the five stay five.
    assert combined(area(RIGHT, *crowd)).geometry.lights == crowd


def test_items_further_apart_than_the_tolerance_are_both_kept() -> None:
    result = combined(
        area(
            LEFT, wall("a:w", (4.5, 1), (5.5, 1)), light("a:l", (5, 5)), door("a:d", (5, 7), (5, 8))
        ),
        area(
            RIGHT,
            wall("b:w", (4.5, 1.3), (5.5, 1.3)),
            light("b:l", (5.3, 5)),
            door("b:d", (5.3, 7), (5.3, 8)),
        ),
    )
    assert output_ids(result) == ["a:w", "b:w", "a:d", "b:d", "a:l", "b:l"]
    assert result.provenance.removed == []


def test_close_items_of_one_area_are_not_copies_of_each_other() -> None:
    lamps = [light("l1", (5, 5)), light("l2", (5.05, 5))]
    result = combined(area(LEFT, *lamps), area(RIGHT))
    assert result.geometry.lights == lamps


def test_a_piece_of_a_wall_that_another_area_holds_whole_is_kept_once() -> None:
    whole = wall("a:w", (1, 2), (5.5, 2))
    result = combined(area(LEFT, whole), area(RIGHT, wall("b:w", (4, 2), (5.5, 2))))
    assert result.geometry.walls == [whole]
    assert "b:w" in [r.id for r in result.provenance.removed]


def test_the_smallest_identifier_survives_even_when_it_is_the_shorter_piece() -> None:
    result = combined(
        area(LEFT, wall("b:w", (1, 2), (5.5, 2))), area(RIGHT, wall("a:w", (4, 2), (5.5, 2)))
    )
    (only,) = result.geometry.walls
    assert only.id == "a:w"
    assert span(only) == ((1, 2), (5.5, 2))
    assert removal(result, "b:w").into == "a:w"
    assert derivation(result, "a:w").sources == ["a:w", "b:w"]
    assert derivation(result, "a:w").change == "merged"


def test_a_wall_cut_short_within_the_tolerance_does_not_stand_in_for_the_whole_wall() -> None:
    # Found by Hypothesis in the area pipeline: both walls lie along each other within the
    # tolerance, and the shorter has the smaller identifier.
    result = combined(
        area(GridRect(x=0, y=0.05, width=1, height=5), wall("a:w", (0, 0.05), (0, 3))),
        area(GridRect(x=0, y=0, width=1, height=5), wall("b:w", (0, 0), (0, 3))),
    )
    (only,) = result.geometry.walls
    assert only.id == "a:w"
    assert span(only) == ((0, 0), (0, 3))
    assert removal(result, "b:w").into == "a:w"
    assert derivation(result, "a:w").sources == ["a:w", "b:w"]


def test_two_pieces_each_cut_short_within_the_tolerance_give_the_whole_wall() -> None:
    result = combined(
        area(GridRect(x=0, y=0.05, width=1, height=6), wall("a:w", (0, 0.05), (0, 5))),
        area(GridRect(x=0, y=-1, width=1, height=5.96), wall("b:w", (0, 0), (0, 4.96))),
    )
    (only,) = result.geometry.walls
    assert span(only) == ((0, 0), (0, 5))


def test_a_short_wall_leaving_a_long_one_at_a_shallow_angle_is_not_a_copy_of_it() -> None:
    # Found by Hypothesis in the area pipeline: the short wall is within the tolerance of
    # the long one over its whole length, yet it is another wall. Its free end is then
    # brought onto the long wall, as joining does, but neither wall is removed or merged.
    short, long = wall("a:w", (0.5, 0), (0.75, 0.083333)), wall("b:w", (1, 0), (0.25, 0))
    result = combined(
        area(GridRect(x=-0.25, y=-0.25, width=1, height=12.5), short),
        area(GridRect(x=0.25, y=-0.25, width=12, height=12.5), long),
    )
    assert [w.id for w in result.geometry.walls] == ["a:w", "b:w"]
    assert result.geometry.walls[1] == long
    assert result.provenance.removed == []
    assert derivation(result, "a:w").sources == ["a:w"]
    assert derivation(result, "b:w") == Derivation(
        id="b:w", kind="wall", sources=["b:w"], change="unchanged"
    )


def test_a_tiny_piece_lying_on_a_wall_of_another_area_is_not_left_over() -> None:
    # What clipping leaves when a wall only just enters an area: too short for its
    # direction to mean anything.
    whole = wall("a:w", (1, 1), (9, 5))
    result = combined(
        area(GridRect(x=0, y=0, width=10, height=10), whole),
        area(
            GridRect(x=5, y=0, width=5, height=3.000002), wall("b:w", (5, 3), (5.000003, 3.000002))
        ),
    )
    assert result.geometry.walls == [whole]


# ------------------------------------------------------- the tolerance (FR-038, FR-049)


def test_the_default_is_the_configured_fraction_of_a_cell() -> None:
    assert config.DUPLICATE_TOLERANCE == 0.10
    assert (
        inspect.signature(core.combine_areas).parameters["tolerance"].default
        == config.DUPLICATE_TOLERANCE
    )
    assert CombineAreasInput.model_fields["tolerance"].default == config.DUPLICATE_TOLERANCE


def test_the_tolerance_decides_what_counts_as_the_same_item() -> None:
    areas = [area(LEFT, light("a:l", (5, 5))), area(RIGHT, light("b:l", (5.15, 5)))]
    assert len(combined(*areas).geometry.lights) == 2
    assert len(combined(*areas, tolerance=0.2).geometry.lights) == 1
    near = [area(LEFT, light("a:l", (5, 5))), area(RIGHT, light("b:l", (5.05, 5)))]
    assert len(combined(*near).geometry.lights) == 1
    assert len(combined(*near, tolerance=0.02).geometry.lights) == 2


def test_the_tolerance_decides_how_wide_a_gap_at_the_border_is_bridged() -> None:
    areas = [
        area(WEST, wall("a:w", (1, 2), (4.9, 2))),
        area(EAST, wall("b:w", (5.1, 2), (9, 2))),
    ]
    assert len(combined(*areas).geometry.walls) == 2
    assert len(combined(*areas, tolerance=0.25).geometry.walls) == 1


def test_no_grid_is_needed() -> None:
    assert list(inspect.signature(core.combine_areas).parameters) == ["areas", "tolerance"]
    assert "grid" not in CombineAreasInput.model_fields


# --------------------------------------------------------- kinds never mix (FR-036)


def test_a_door_lying_where_another_area_has_a_wall_is_not_its_copy() -> None:
    barrier, opening = wall("a:x", (5, 3), (5, 4)), door("b:x", (5, 3), (5, 4))
    result = combined(area(LEFT, barrier), area(RIGHT, opening))
    assert result.geometry.walls == [barrier]
    assert result.geometry.doors == [opening]
    assert result.provenance.removed == []


def test_a_light_at_the_end_of_a_wall_is_untouched() -> None:
    barrier, lamp = wall("a:x", (5, 3), (5, 4)), light("b:x", (5, 3))
    result = combined(area(LEFT, barrier), area(RIGHT, lamp))
    assert result.geometry == GeometrySet(walls=[barrier], lights=[lamp])


def test_a_door_continuing_a_wall_across_the_border_is_not_joined_to_it() -> None:
    barrier, opening = wall("a:w", (1, 2), (5, 2)), door("b:d", (5, 2), (6, 2))
    result = combined(area(WEST, barrier), area(EAST, opening))
    assert result.geometry.walls == [barrier]
    assert result.geometry.doors == [opening]


def test_walls_either_side_of_a_door_are_not_joined_through_it() -> None:
    items = (
        wall("a:w", (1, 2), (4.5, 2)),
        door("a:d", (4.5, 2), (5.5, 2)),
        wall("b:w", (5.5, 2), (9, 2)),
    )
    result = combined(area(LEFT, items[0], items[1]), area(RIGHT, items[2]))
    assert result.geometry.walls == [items[0], items[2]]
    assert result.geometry.doors == [items[1]]


def test_two_doors_that_touch_at_the_border_stay_two_doors() -> None:
    # A double door whose leaves meet on the border.
    first, second = door("a:d", (4, 2), (5, 2)), door("b:d", (5, 2), (6, 2))
    result = combined(area(WEST, first), area(EAST, second))
    assert result.geometry.doors == [first, second]


def test_a_door_cut_by_two_overlapping_areas_is_one_door_again() -> None:
    result = combined(
        area(GridRect(x=0, y=0, width=5.5, height=10), door("a:d", (4, 2), (5.5, 2), "open")),
        area(GridRect(x=4.5, y=0, width=5.5, height=10), door("b:d", (4.5, 2), (6, 2), "open")),
    )
    assert result.geometry.doors == [door("a:d", (4, 2), (6, 2), "open")]
    assert result.geometry.walls == []
    assert derivation(result, "a:d") == Derivation(
        id="a:d", kind="door", sources=["a:d", "b:d"], change="merged"
    )


def test_every_output_item_carries_an_input_identifier_of_the_same_kind() -> None:
    # FR-068.
    areas = mixed()
    result = combined(*areas)
    given_kind = {
        item.id: type(item)
        for held in areas
        for item in [*held.geometry.walls, *held.geometry.doors, *held.geometry.lights]
    }
    for item in [*result.geometry.walls, *result.geometry.doors, *result.geometry.lights]:
        assert given_kind[item.id] is type(item)
    for entry in result.provenance.derived:
        assert given_kind[entry.id].__name__.lower() == entry.kind


# ------------------------------------------------------------- provenance (FR-037)


def test_provenance_lists_merges_and_removals() -> None:
    # Scenario 5.
    result = combined(*mixed())
    assert output_ids(result) == [
        "a:copy",
        "a:long",
        "a:own",
        "b:corner",
        "a:door",
        "c:own",
        "a:lamp",
        "b:own",
    ]
    assert span(result.geometry.walls[1]) == ((1, 2), (13, 2))
    assert derivation(result, "a:long") == Derivation(
        id="a:long", kind="wall", sources=["a:long", "b:long", "c:long"], change="merged"
    )
    assert derivation(result, "a:own").change == "unchanged"
    assert {r.id: (r.kind, r.reason, r.into) for r in result.provenance.removed} == {
        "b:long": ("wall", "merged_into", "a:long"),
        "c:long": ("wall", "merged_into", "a:long"),
        "b:copy": ("wall", "duplicate", "a:copy"),
        "c:corner": ("wall", "duplicate", "b:corner"),
        "b:door": ("door", "duplicate", "a:door"),
        "b:lamp": ("light", "duplicate", "a:lamp"),
    }


def test_provenance_accounts_for_every_input_identifier() -> None:
    areas = mixed()
    result = combined(*areas)
    given_ids = sorted(
        item.id
        for held in areas
        for item in [*held.geometry.walls, *held.geometry.doors, *held.geometry.lights]
    )
    removed = [r.id for r in result.provenance.removed]
    assert sorted(output_ids(result) + removed) == given_ids
    assert sorted(d.id for d in result.provenance.derived) == sorted(output_ids(result))
    for entry in result.provenance.derived:
        assert entry.id == min(entry.sources)
        assert set(entry.sources) <= set(given_ids)


# ------------------------------------------------------------------------ stability


def test_any_order_of_areas_gives_the_same_output() -> None:
    areas = mixed()
    expected = combined(*areas).model_dump_json()
    for order in itertools.permutations(areas):
        assert combined(*order).model_dump_json() == expected


def test_the_order_of_items_within_an_area_does_not_matter() -> None:
    areas = mixed()
    turned = [
        AreaGeometry(
            area=held.area,
            geometry=GeometrySet(
                walls=held.geometry.walls[::-1],
                doors=held.geometry.doors[::-1],
                lights=held.geometry.lights[::-1],
            ),
        )
        for held in areas
    ]
    assert combined(*turned) == combined(*areas)


def test_a_repeated_call_gives_identical_output() -> None:
    assert combined(*mixed()).model_dump_json() == combined(*mixed()).model_dump_json()


def test_combining_the_result_again_changes_nothing() -> None:
    once = combined(*mixed())
    again = combined(
        AreaGeometry(area=GridRect(x=0, y=0, width=14, height=10), geometry=once.geometry)
    )
    assert again.geometry == once.geometry
    assert again.provenance.removed == []
    assert all(d.change == "unchanged" for d in again.provenance.derived)


# ------------------------------------------------------------------------ input errors


def test_an_identifier_repeated_across_areas_is_refused_as_duplicate_id() -> None:
    with pytest.raises(DuplicateId) as error:
        combined(area(WEST, wall("w1", (1, 2), (4, 2))), area(EAST, wall("w1", (6, 2), (9, 2))))
    body = error.value.body()
    assert body.code == "duplicate_id"
    assert body.field == "areas"
    assert "w1" in body.message


def test_an_identifier_shared_by_items_of_different_kinds_is_refused_too() -> None:
    with pytest.raises(DuplicateId):
        combined(area(WEST, wall("x", (1, 2), (4, 2))), area(EAST, light("x", (7, 7))))


def test_an_identifier_repeated_within_one_area_is_refused_as_duplicate_id() -> None:
    request = load_request("combine_areas")
    walls = request["areas"][0]["geometry"]["walls"]
    walls.append({**walls[0], "a": {"x": 0.5, "y": 0.5}})
    with pytest.raises(ValidationError) as error:
        CombineAreasInput.model_validate(request)
    assert [e["type"] for e in error.value.errors()] == ["duplicate_id"]


@pytest.mark.parametrize(
    "change",
    [
        {"areas": []},
        {"unit": "px"},
        {"tolerance": 0},
        {"tolerance": -0.1},
        {"tolerance_px": 3},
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
        CombineAreasInput.model_validate({**load_request("combine_areas"), **change})


def test_an_area_without_its_rectangle_is_refused() -> None:
    request = load_request("combine_areas")
    del request["areas"][0]["area"]
    with pytest.raises(ValidationError):
        CombineAreasInput.model_validate(request)


# ----------------------------------------------------------------------- the tool module


def test_run_combines_with_the_core_function(store_root: Path) -> None:
    request = CombineAreasInput(
        areas=[
            area(WEST, wall("a:w", (1, 2), (4.85, 2))),
            area(EAST, wall("b:w", (5, 2), (9, 2))),
        ],
        tolerance=0.2,
    )
    result = combine_areas.run(request, store_root)
    assert result == core.combine_areas(request.areas, tolerance=0.2)
    assert [span(w) for w in result.geometry.walls] == [((1, 2), (9, 2))]


def test_run_uses_the_default_tolerance(store_root: Path) -> None:
    request = CombineAreasInput(
        areas=[
            area(WEST, wall("a:w", (1, 2), (4.85, 2))),
            area(EAST, wall("b:w", (5, 2), (9, 2))),
        ]
    )
    assert request.tolerance == config.DUPLICATE_TOLERANCE
    assert len(combine_areas.run(request, store_root).geometry.walls) == 2


def test_run_refuses_an_identifier_repeated_across_areas(store_root: Path) -> None:
    request = CombineAreasInput(
        areas=[area(WEST, light("x", (1, 1))), area(EAST, light("x", (7, 7)))]
    )
    with pytest.raises(DuplicateId):
        combine_areas.run(request, store_root)


def test_run_stores_nothing_and_repeats_exactly(store_root: Path) -> None:
    request = CombineAreasInput.model_validate(load_request("combine_areas"))
    before = files_in(store_root)
    first = combine_areas.run(request, store_root)
    second = combine_areas.run(request, store_root)
    assert first.model_dump_json() == second.model_dump_json()
    assert files_in(store_root) == before
    assert combine_areas.WRITES_TO_STORE is False


def test_example_request_runs(store_root: Path) -> None:
    request = CombineAreasInput.model_validate(load_request("combine_areas"))
    result = combine_areas.run(request, store_root)
    assert "merged" in {d.change for d in result.provenance.derived}
    reasons = {r.reason for r in result.provenance.removed}
    assert {"merged_into", "duplicate"} <= reasons
    given_count = sum(
        len(held.geometry.walls) + len(held.geometry.doors) + len(held.geometry.lights)
        for held in request.areas
    )
    assert len(output_ids(result)) == given_count - len(result.provenance.removed)


def test_the_description_is_the_catalogue_entry() -> None:
    assert combine_areas.DESCRIPTION == (
        "Merge the geometry of several areas into one set for the whole map. Walls that "
        "continue across a shared border become single walls, and items found twice where "
        "areas overlap are kept once. Endpoints are then joined as `join_endpoints` joins "
        "them, so the result can report moved ends and items removed because no length "
        "was left. Known limit: two items of the same kind that lie within the tolerance "
        "of each other in different areas are taken for one item and only one is kept, "
        "even when the map has two. Use it once, after every area has been traced and "
        "translated to map coordinates. Identifiers must be unique across all areas, for "
        "example by prefixing them with the area's name. Returns the combined geometry "
        "and which items were merged, moved or removed."
    )
    assert combine_areas.INPUT is CombineAreasInput
    assert combine_areas.OUTPUT is CombineAreasOutput
