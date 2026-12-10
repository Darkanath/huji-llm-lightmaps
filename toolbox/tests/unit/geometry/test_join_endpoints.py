"""join_endpoints: core.geometry.join_endpoints and tools.join_endpoints.run.

Written from the spec (FR-029, FR-030, FR-036, FR-037, FR-038, FR-049, FR-057, FR-068, SC-007,
user story 5 scenarios 8 to 12 and 14, the "Chained endpoints", "Segments that vanish" and
"Duplicate identifiers" edge cases), data-model.md ("Provenance", "Defaults and limits",
"Rules by tool"), research.md R10 (computed values are rounded to 6 decimals of a cell;
geometry is listed by identifier) and the catalogue entry.

SC-007 is read literally: it covers the two ends of one item too, so a wall or door shorter
than the tolerance collapses and is removed as zero length.
"""

import inspect
import math
from pathlib import Path

import pytest
from pydantic import ValidationError

from tests.unit.geometry.conftest import door, ends, files_in, light, load_request, wall
from toolbox import config
from toolbox.core import geometry as core
from toolbox.models import (
    Derivation,
    Door,
    GeometrySet,
    GridPoint,
    JoinEndpointsInput,
    JoinEndpointsOutput,
    Removal,
    Wall,
)
from toolbox.tools import join_endpoints

type Pair = tuple[float, float]

ROUNDING = 10.0**-config.ROUND_CELLS_DECIMALS


def joined(*items: Wall | Door, tolerance: float | None = None) -> JoinEndpointsOutput:
    geometry = GeometrySet(
        walls=[item for item in items if isinstance(item, Wall)],
        doors=[item for item in items if isinstance(item, Door)],
    )
    if tolerance is None:
        return core.join_endpoints(geometry)
    return core.join_endpoints(geometry, tolerance)


def item(result: JoinEndpointsOutput, item_id: str) -> Wall | Door:
    found = [x for x in (*result.geometry.walls, *result.geometry.doors) if x.id == item_id]
    assert len(found) == 1
    return found[0]


def pair(point: GridPoint) -> Pair:
    return (point.x, point.y)


def near(point: GridPoint, expected: Pair) -> bool:
    return math.hypot(point.x - expected[0], point.y - expected[1]) <= ROUNDING


def off_line(point: GridPoint, a: Pair, b: Pair) -> float:
    """Distance from a point to the line through ``a`` and ``b``."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    return abs(dx * (point.y - a[1]) - dy * (point.x - a[0])) / math.hypot(dx, dy)


def all_ends(result: JoinEndpointsOutput) -> list[Pair]:
    return [pair(p) for x in (*result.geometry.walls, *result.geometry.doors) for p in (x.a, x.b)]


def assert_no_near_misses(result: JoinEndpointsOutput, tolerance: float) -> None:
    # SC-007.
    points = all_ends(result)
    for i, p in enumerate(points):
        for q in points[i + 1 :]:
            assert p == q or math.hypot(p[0] - q[0], p[1] - q[1]) >= tolerance


# ----------------------------------------------------------------- two ends (FR-029, FR-057)


def test_two_ends_within_the_tolerance_end_at_exactly_the_same_position() -> None:
    # Scenario 8.
    result = joined(wall("w1", (0, 0), (2.97, 0.02)), wall("w2", (3.02, -0.03), (5, 4)))
    assert item(result, "w1").b == item(result, "w2").a
    assert item(result, "w1").a == GridPoint(x=0, y=0)
    assert item(result, "w2").b == GridPoint(x=5, y=4)


def test_a_corner_closes_where_the_lines_cross_and_each_wall_keeps_its_direction() -> None:
    # Scenario 9: a horizontal and a vertical wall that stop just short of the corner.
    result = joined(wall("w1", (0, 0), (2.95, 0)), wall("w2", (3, 0.04), (3, 3)))
    horizontal, vertical = item(result, "w1"), item(result, "w2")
    assert horizontal.b == GridPoint(x=3, y=0)
    assert vertical.a == GridPoint(x=3, y=0)
    assert horizontal.a.y == horizontal.b.y  # still exactly horizontal
    assert vertical.a.x == vertical.b.x  # still exactly vertical
    assert horizontal.a == GridPoint(x=0, y=0)
    assert vertical.b == GridPoint(x=3, y=3)


def test_a_corner_that_overshoots_is_pulled_back_to_the_crossing() -> None:
    result = joined(wall("w1", (0, 0), (3.05, 0)), wall("w2", (3, -0.04), (3, 3)))
    assert item(result, "w1").b == GridPoint(x=3, y=0)
    assert item(result, "w2").a == GridPoint(x=3, y=0)


def test_axis_aligned_walls_with_long_decimals_stay_exactly_axis_aligned() -> None:
    result = joined(
        wall("w1", (0, 0.123456789), (2.95, 0.123456789)),
        wall("w2", (3.000000123, 0.16), (3.000000123, 3)),
    )
    horizontal, vertical = item(result, "w1"), item(result, "w2")
    assert horizontal.b == vertical.a
    assert horizontal.a.y == horizontal.b.y
    assert vertical.a.x == vertical.b.x


def test_a_diagonal_wall_keeps_its_direction_when_it_meets_another() -> None:
    # The lines y = x and y = 2 cross at (2, 2), within the tolerance of both ends.
    result = joined(wall("w1", (0, 0), (1.96, 1.96)), wall("w2", (2.04, 2), (5, 2)))
    diagonal, level = item(result, "w1"), item(result, "w2")
    assert diagonal.b == level.a
    assert near(diagonal.b, (2, 2))
    assert off_line(diagonal.b, (0, 0), (1.96, 1.96)) <= ROUNDING
    assert level.a.y == 2


def test_two_diagonal_walls_meet_where_their_lines_cross() -> None:
    # y = x and y = 4 - x cross at (2, 2).
    result = joined(wall("w1", (0, 0), (1.97, 1.97)), wall("w2", (2.02, 1.98), (4, 0)))
    first, second = item(result, "w1"), item(result, "w2")
    assert first.b == second.a
    assert near(first.b, (2, 2))
    assert off_line(first.b, (0, 0), (1.97, 1.97)) <= ROUNDING
    assert off_line(second.a, (2.02, 1.98), (4, 0)) <= ROUNDING


def test_parallel_walls_meet_at_the_midpoint() -> None:
    # Scenario 10.
    result = joined(wall("w1", (0, 0), (3, 0)), wall("w2", (3.06, 0.04), (6, 0.04)))
    assert item(result, "w1").b == item(result, "w2").a
    assert near(item(result, "w1").b, (3.03, 0.02))


def test_collinear_walls_with_a_small_gap_meet_at_the_midpoint() -> None:
    result = joined(wall("w1", (0, 1), (3, 1)), wall("w2", (3.08, 1), (6, 1)))
    assert item(result, "w1").b == item(result, "w2").a
    assert near(item(result, "w1").b, (3.04, 1))


def test_a_crossing_further_than_the_tolerance_gives_the_midpoint_instead() -> None:
    # The second wall's line meets y = 0 at about x = 2.94, which is 0.12 from its own end:
    # outside the tolerance, so FR-057 asks for the midpoint between the two ends.
    result = joined(wall("w1", (0, 0), (3, 0)), wall("w2", (3.06, 0.02), (6, 0.5)))
    assert item(result, "w1").b == item(result, "w2").a
    assert near(item(result, "w1").b, (3.03, 0.01))


def test_ends_further_apart_than_the_tolerance_are_left_alone() -> None:
    first, second = wall("w1", (0, 0), (3, 0)), wall("w2", (3.15, 0), (3.15, 3))
    result = joined(first, second)
    assert result.geometry.walls == [first, second]
    assert all(d.change == "unchanged" for d in result.provenance.derived)
    assert result.provenance.removed == []


def test_an_exact_corner_is_left_exactly_as_given() -> None:
    first, second = wall("w1", (0.1234567891, 0), (3, 0)), wall("w2", (3, 0), (3, 3.000000001))
    result = joined(first, second)
    assert result.geometry.walls == [first, second]
    assert all(d.change == "unchanged" for d in result.provenance.derived)


def test_computed_positions_are_rounded_to_six_decimals() -> None:
    # research.md R10. Three ends averaging to a third.
    result = joined(
        wall("w1", (0, 0), (3, 0)), wall("w2", (3, 0.1), (3, 3)), wall("w3", (3.1, 0), (6, 0))
    )
    shared = item(result, "w1").b
    assert shared == GridPoint(x=3.033333, y=0.033333)


# ---------------------------------------------------- three or more ends, chains (FR-057)


def test_three_ends_meet_at_their_average() -> None:
    result = joined(
        wall("w1", (0, 0), (3, 0)),
        wall("w2", (3.06, 0), (6, 0)),
        wall("w3", (3.03, 0.06), (3.03, 3)),
    )
    shared = item(result, "w1").b
    assert shared == item(result, "w2").a == item(result, "w3").a
    assert near(shared, (3.03, 0.02))


def test_four_ends_meet_at_their_average() -> None:
    result = joined(
        wall("w1", (0, 0), (2.96, 0)),
        wall("w2", (3.04, 0), (6, 0)),
        wall("w3", (3, 0.04), (3, 3)),
        wall("w4", (3, -0.04), (3, -3)),
    )
    shared = item(result, "w1").b
    assert shared == item(result, "w2").a == item(result, "w3").a == item(result, "w4").a
    assert near(shared, (3, 0))


def chain() -> list[Wall]:
    # "Chained endpoints": A is within tolerance of B, B of C, but A is 0.16 from C.
    return [
        wall("a", (0, 0), (3, 0)),
        wall("b", (3.08, 0), (3.08, 3)),
        wall("c", (3.16, 0), (6, 0)),
    ]


def test_chained_ends_all_join_at_their_average() -> None:
    result = joined(*chain())
    shared = item(result, "a").b
    assert shared == item(result, "b").a == item(result, "c").a
    assert near(shared, (3.08, 0))


@pytest.mark.parametrize(
    "order", [(0, 1, 2), (0, 2, 1), (1, 0, 2), (1, 2, 0), (2, 0, 1), (2, 1, 0)]
)
def test_a_chain_joins_the_same_way_whichever_end_comes_first(order: tuple[int, ...]) -> None:
    walls = chain()
    assert joined(*(walls[i] for i in order)) == joined(*walls)


def test_a_longer_chain_joins_into_one_point() -> None:
    # Five ends, each 0.09 from the next, 0.36 from first to last.
    walls = [wall(f"w{i}", (i * 0.09, 0), (i * 0.09, 5 + i)) for i in range(5)]
    result = joined(*walls)
    assert len({pair(w.a) for w in result.geometry.walls}) == 1
    assert near(result.geometry.walls[0].a, (0.18, 0))
    assert_no_near_misses(result, config.JOIN_TOLERANCE)


# --------------------------------------------------- an end against another wall (FR-030)


def test_an_end_just_short_of_the_middle_of_a_wall_moves_onto_it() -> None:
    # Scenario 11.
    through, stub = wall("w1", (0, 0), (6, 0)), wall("w2", (3, 0.07), (3, 3))
    result = joined(through, stub)
    assert item(result, "w2").a == GridPoint(x=3, y=0)
    assert item(result, "w2").b == GridPoint(x=3, y=3)
    assert item(result, "w1") == through
    assert result.provenance.derived == [
        Derivation(id="w1", kind="wall", sources=["w1"], change="unchanged"),
        Derivation(id="w2", kind="wall", sources=["w2"], change="moved"),
    ]


def test_an_end_that_overshoots_a_wall_is_pulled_back_onto_it() -> None:
    result = joined(wall("w1", (0, 0), (6, 0)), wall("w2", (3, -0.06), (3, 3)))
    assert item(result, "w2").a == GridPoint(x=3, y=0)


def test_an_end_moves_onto_a_diagonal_wall() -> None:
    # The wall y = x; an end 0.05 from it at (3.035355, 2.964645) moves to (3, 3).
    result = joined(wall("w1", (0, 0), (6, 6)), wall("w2", (3.035355, 2.964645), (6, 0)))
    moved = item(result, "w2").a
    assert near(moved, (3, 3))
    assert off_line(moved, (0, 0), (6, 6)) <= ROUNDING


def test_each_end_moves_onto_a_wall_however_close_the_end_before_it_was() -> None:
    # Both ends of w2 lie within the tolerance of w1, the first much closer than the second.
    # How far the first had to move must not limit how far the search looks for the second.
    result = joined(wall("w1", (0, 0), (10, 0)), wall("w2", (2, 0.02), (8, 0.07)))
    assert item(result, "w2").a == GridPoint(x=2, y=0)
    assert item(result, "w2").b == GridPoint(x=8, y=0)


def test_an_end_already_on_a_wall_stays_where_it_is() -> None:
    through, stub = wall("w1", (0, 0), (6, 0)), wall("w2", (3, 0), (3, 3))
    result = joined(through, stub)
    assert result.geometry.walls == [through, stub]
    assert all(d.change == "unchanged" for d in result.provenance.derived)


def test_an_end_further_from_a_wall_than_the_tolerance_is_left_alone() -> None:
    through, stub = wall("w1", (0, 0), (6, 0)), wall("w2", (3, 0.15), (3, 3))
    assert joined(through, stub).geometry.walls == [through, stub]


def test_a_wall_end_moves_onto_a_door_and_a_door_end_onto_a_wall() -> None:
    result = joined(door("d1", (2, 0), (4, 0)), wall("w1", (3, 0.05), (3, 3)))
    assert item(result, "w1").a == GridPoint(x=3, y=0)
    result = joined(wall("w1", (0, 0), (6, 0)), door("d1", (3, 0.05), (3, 1)))
    assert item(result, "d1").a == GridPoint(x=3, y=0)


# ------------------------------------------------------------ doors and lights (FR-036)


def test_a_door_end_and_a_wall_end_join() -> None:
    result = joined(wall("w1", (0, 0), (2.96, 0)), door("d1", (3, 0), (4, 0), "open"))
    assert item(result, "w1").b == item(result, "d1").a
    assert near(item(result, "w1").b, (2.98, 0))
    moved = item(result, "d1")
    assert isinstance(moved, Door)
    assert moved.state == "open"
    assert isinstance(item(result, "w1"), Wall)


def test_two_door_ends_join() -> None:
    result = joined(door("d1", (0, 0), (1, 0)), door("d2", (1.05, 0.03), (1.05, 1)))
    assert item(result, "d1").b == item(result, "d2").a == GridPoint(x=1.05, y=0)


def test_lights_pass_through_unchanged() -> None:
    lamp = light("l1", (2.97, 0.01))
    geometry = GeometrySet(
        walls=[wall("w1", (0, 0), (2.95, 0)), wall("w2", (3, 0.04), (3, 3))], lights=[lamp]
    )
    result = core.join_endpoints(geometry)
    assert result.geometry.lights == [lamp]
    assert Derivation(id="l1", kind="light", sources=["l1"], change="unchanged") in (
        result.provenance.derived
    )


def test_every_output_item_carries_an_input_identifier_of_the_same_kind() -> None:
    geometry = GeometrySet(
        walls=[wall("w1", (0, 0), (2.95, 0)), wall("w2", (3, 0.04), (3, 3))],
        doors=[door("d1", (3, 3.05), (3, 4))],
        lights=[light("l1", (1, 1))],
    )
    result = core.join_endpoints(geometry)
    assert [w.id for w in result.geometry.walls] == ["w1", "w2"]
    assert [d.id for d in result.geometry.doors] == ["d1"]
    assert [x.id for x in result.geometry.lights] == ["l1"]


# ------------------------------------------------------------ segments that vanish


def test_a_wall_shorter_than_the_tolerance_is_removed_and_reported() -> None:
    # Its two ends are within the tolerance of each other, so they join, and nothing is left.
    sliver, other = wall("w1", (1, 1), (1.05, 1)), wall("w2", (5, 5), (8, 5))
    result = joined(sliver, other)
    assert result.geometry.walls == [other]
    assert result.provenance.removed == [
        Removal(id="w1", kind="wall", reason="zero_length", into=None)
    ]
    assert result.provenance.derived == [
        Derivation(id="w2", kind="wall", sources=["w2"], change="unchanged")
    ]


def test_a_sliver_between_two_walls_vanishes_and_the_walls_meet() -> None:
    result = joined(
        wall("w1", (0, 0), (3, 0)), wall("w2", (3, 0), (3.06, 0)), wall("w3", (3.06, 0), (6, 0))
    )
    assert [w.id for w in result.geometry.walls] == ["w1", "w3"]
    assert item(result, "w1").b == item(result, "w3").a
    assert near(item(result, "w1").b, (3.03, 0))
    assert [(r.id, r.kind, r.reason, r.into) for r in result.provenance.removed] == [
        ("w2", "wall", "zero_length", None)
    ]


def test_a_door_that_vanishes_is_reported_as_a_door() -> None:
    result = joined(door("d1", (1, 1), (1, 1.04)))
    assert result.geometry.doors == []
    assert result.provenance.removed == [
        Removal(id="d1", kind="door", reason="zero_length", into=None)
    ]


# ----------------------------------------------------------------- the tolerance (FR-038)


def test_the_default_is_the_configured_fraction_of_a_cell() -> None:
    assert config.JOIN_TOLERANCE == 0.10
    assert (
        inspect.signature(core.join_endpoints).parameters["tolerance"].default
        == config.JOIN_TOLERANCE
    )
    assert JoinEndpointsInput.model_fields["tolerance"].default == config.JOIN_TOLERANCE


def test_the_tolerance_decides_which_ends_join() -> None:
    first, second = wall("w1", (0, 0), (3, 0)), wall("w2", (3.15, 0), (3.15, 3))
    assert joined(first, second).geometry.walls == [first, second]
    wide = joined(first, second, tolerance=0.2)
    assert item(wide, "w1").b == item(wide, "w2").a == GridPoint(x=3.15, y=0)
    close_first, close_second = wall("w1", (0, 0), (2.95, 0)), wall("w2", (3, 0.04), (3, 3))
    assert joined(close_first, close_second, tolerance=0.02).geometry.walls == [
        close_first,
        close_second,
    ]


def test_no_grid_is_needed() -> None:
    # Scenario 14.
    assert "grid" not in inspect.signature(core.join_endpoints).parameters
    assert "grid" not in JoinEndpointsInput.model_fields


# -------------------------------------------------------------------- the whole result


def room_with_gaps() -> GeometrySet:
    """A room whose corners all miss, a partition that stops short of one side, and a door."""
    return GeometrySet(
        walls=[
            wall("north", (0.03, 0), (5.96, 0)),
            wall("east", (6, 0.05), (6, 3.97)),
            wall("south", (6.02, 4), (0.04, 4)),
            wall("west", (0, 3.95), (0, 0.06)),
            wall("partition", (3, 0.06), (3, 2.5)),
        ],
        doors=[door("door", (3, 2.56), (3, 3.5))],
        lights=[light("lamp", (1.5, 2))],
    )


def test_a_room_with_gaps_is_closed() -> None:
    result = core.join_endpoints(room_with_gaps())
    by_id = {w.id: w for w in result.geometry.walls}
    assert ends(by_id["north"]) == {(0, 0), (6, 0)}
    assert ends(by_id["east"]) == {(6, 0), (6, 4)}
    assert ends(by_id["south"]) == {(6, 4), (0, 4)}
    assert ends(by_id["west"]) == {(0, 4), (0, 0)}
    assert by_id["partition"].a == GridPoint(x=3, y=0)
    assert by_id["partition"].b == result.geometry.doors[0].a == GridPoint(x=3, y=2.53)
    assert result.provenance.removed == []
    assert all(
        d.change == ("unchanged" if d.kind == "light" else "moved")
        for d in result.provenance.derived
    )
    assert_no_near_misses(result, config.JOIN_TOLERANCE)


def test_no_two_ends_are_closer_than_the_tolerance_without_coinciding() -> None:
    # SC-007, on a set where the first joins bring new ends within reach of each other.
    result = joined(
        wall("w1", (0, 0), (3, 0)),
        wall("w2", (3.09, 0), (3.09, 3)),
        wall("w3", (3.18, 0), (6, 0)),
        wall("w4", (3.24, 0.06), (5, 5)),
        wall("w5", (3.1, -0.09), (3.1, -4)),
    )
    assert_no_near_misses(result, config.JOIN_TOLERANCE)


def test_the_result_does_not_depend_on_input_order() -> None:
    geometry = room_with_gaps()
    reversed_geometry = GeometrySet(
        walls=geometry.walls[::-1], doors=geometry.doors, lights=geometry.lights
    )
    assert core.join_endpoints(reversed_geometry) == core.join_endpoints(geometry)


def test_geometry_is_listed_by_identifier() -> None:
    result = core.join_endpoints(room_with_gaps())
    assert [w.id for w in result.geometry.walls] == ["east", "north", "partition", "south", "west"]
    assert [d.id for d in result.provenance.derived] == sorted(
        ["north", "east", "south", "west", "partition", "door", "lamp"]
    )


def test_a_repeated_call_gives_identical_output() -> None:
    first = core.join_endpoints(room_with_gaps())
    second = core.join_endpoints(room_with_gaps())
    assert first.model_dump_json() == second.model_dump_json()


def test_joining_a_joined_set_changes_nothing() -> None:
    once = core.join_endpoints(room_with_gaps())
    twice = core.join_endpoints(once.geometry)
    assert twice.geometry == once.geometry
    assert all(d.change == "unchanged" for d in twice.provenance.derived)


def test_an_empty_set_gives_an_empty_result() -> None:
    result = core.join_endpoints(GeometrySet())
    assert result.geometry == GeometrySet()
    assert result.provenance.derived == []
    assert result.provenance.removed == []


def test_provenance_accounts_for_every_input_identifier() -> None:
    # Scenario 12.
    geometry = GeometrySet(
        walls=[
            wall("w1", (0, 0), (2.95, 0)),
            wall("w2", (3, 0.04), (3, 3)),
            wall("w3", (8, 8), (8.03, 8)),
            wall("w4", (10, 0), (12, 0)),
        ],
        doors=[door("d1", (3, 3.04), (3, 4))],
        lights=[light("l1", (1, 1))],
    )
    result = core.join_endpoints(geometry)
    assert [(d.id, d.kind, d.sources, d.change) for d in result.provenance.derived] == [
        ("d1", "door", ["d1"], "moved"),
        ("l1", "light", ["l1"], "unchanged"),
        ("w1", "wall", ["w1"], "moved"),
        ("w2", "wall", ["w2"], "moved"),
        ("w4", "wall", ["w4"], "unchanged"),
    ]
    assert [(r.id, r.reason) for r in result.provenance.removed] == [("w3", "zero_length")]


# ------------------------------------------------------------------ found by Hypothesis
#
# Cases Hypothesis found while join_endpoints was being written, kept as examples.


def test_an_end_resting_on_one_segment_is_not_dragged_towards_a_second() -> None:
    # A short wall lying along a door, and a wall leaving the same corner at 3.4 degrees. The
    # short wall's far end is on the door and 0.0036 cell from the other wall. The only point
    # on both is the corner, 0.06 away, further than the tolerance of 0.05: the end stays.
    short, slanted = wall("w0", (0, 0), (0, 0.06)), wall("w2", (0, 0), (0.06, 1))
    along = door("d1", (0, 0), (0, 1), "open")
    result = core.join_endpoints(GeometrySet(walls=[short, slanted], doors=[along]), 0.05)
    assert result.geometry.walls == [short, slanted]
    assert result.geometry.doors == [along]
    assert result.provenance.removed == []


def test_an_end_resting_on_a_wall_inside_a_narrow_corner_stays() -> None:
    walls = [
        wall("w0", (0, 0.06), (0, 0)),
        wall("w1", (0, 0), (0, 1)),
        wall("w2", (0, 0), (0.06, 0.04)),
    ]
    result = joined(*walls, tolerance=0.05)
    assert result.geometry.walls == walls
    assert result.provenance.removed == []


@pytest.mark.parametrize(("first", "second"), [("a", "b"), ("b", "a")])
def test_two_walls_are_not_made_to_chase_each_other(first: str, second: str) -> None:
    # One wall ends on the other, which runs 0.2 cell past the junction at an acute angle, so
    # its free end is 0.08 cell from the first wall. Moving that end onto the first wall
    # would lift the first off the second, and so on until both had moved much further than
    # the tolerance. Both stay, whichever identifier comes first.
    ending = wall(first, (0, 3), (-7, 0))
    overshooting = wall(second, (-6.8, 0), (-12, 0))
    result = joined(ending, overshooting)
    assert result.geometry.walls == sorted([ending, overshooting], key=lambda w: w.id)
    assert all(d.change == "unchanged" for d in result.provenance.derived)


def test_the_acute_overshoot_as_hypothesis_found_it() -> None:
    long_wall, overshooting = wall("2", (0, 77), (-177.5, 0)), wall("3", (-175.5, 0), (-184, 0))
    result = joined(wall("0", (0, 0), (0, 1)), long_wall, overshooting, tolerance=1.0)
    assert result.geometry.walls == [long_wall, overshooting]
    assert [(r.id, r.reason) for r in result.provenance.removed] == [("0", "zero_length")]


def test_overlapping_walls_on_one_line_settle_at_once() -> None:
    # A sliver at a corner pulls the corner 0.023 cell off a wall that overlaps one of the
    # corner's walls. The corner goes back onto it in one move and nothing else shifts.
    result = joined(
        wall("0", (0, 0), (0, 1)),
        wall("00", (0, 0), (0, 0.09375)),
        wall("01", (0, 0), (-4, 0)),
        wall("02", (-0.5, 0), (1, 0)),
    )
    assert result.geometry.walls == [
        wall("0", (0, 0), (0, 1)),
        wall("01", (0, 0), (-4, 0)),
        wall("02", (-0.5, 0), (1, 0)),
    ]
    assert [(r.id, r.reason) for r in result.provenance.removed] == [("00", "zero_length")]


def test_an_item_that_vanishes_part_way_through_does_not_stop_the_rest() -> None:
    # With a tolerance of a whole cell most of this set collapses; one wall loses its length
    # while other ends are still being placed.
    result = joined(
        wall("w0", (3, 0), (4, 1)),
        wall("w1", (0, 0), (0, 1)),
        wall("w2", (3.98, 0), (0, 1)),
        wall("w3", (4, 1), (0, 0)),
        tolerance=1.0,
    )
    assert [(r.id, r.reason) for r in result.provenance.removed] == [
        ("w0", "zero_length"),
        ("w1", "zero_length"),
    ]
    assert [w.id for w in result.geometry.walls] == ["w2", "w3"]
    assert_no_near_misses(result, 1.0)


def test_a_wall_too_short_to_measure_by_squaring_is_removed() -> None:
    other = wall("0", (0, 0), (0, 1))
    result = joined(other, wall("00", (0, 0), (0, 2.4360507506514115e-172)))
    assert result.geometry.walls == [other]
    assert [(r.id, r.reason) for r in result.provenance.removed] == [("00", "zero_length")]


# ------------------------------------------------------------------------ input errors


def test_a_repeated_identifier_is_refused_as_duplicate_id() -> None:
    request = load_request("join_endpoints")
    request["geometry"]["lights"] = [
        {"id": request["geometry"]["walls"][0]["id"], "position": {"x": 0, "y": 0}, "range": 3}
    ]
    with pytest.raises(ValidationError) as error:
        JoinEndpointsInput.model_validate(request)
    assert [e["type"] for e in error.value.errors()] == ["duplicate_id"]


@pytest.mark.parametrize(
    "change",
    [
        {"tolerance": 0},
        {"tolerance": -0.1},
        {"tolerance": 2.5},
        {"tolerance_px": 5},
        {"gap_tolerance": 0.1},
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
    # No pixel tolerance and no grid are accepted: the tool works in cells only (FR-049).
    with pytest.raises(ValidationError):
        JoinEndpointsInput.model_validate({**load_request("join_endpoints"), **change})


def test_geometry_in_pixels_is_refused() -> None:
    request = load_request("join_endpoints")
    request["geometry"]["unit"] = "px"
    with pytest.raises(ValidationError):
        JoinEndpointsInput.model_validate(request)


# ----------------------------------------------------------------------- the tool module


def test_run_joins_with_the_core_function(store_root: Path) -> None:
    request = JoinEndpointsInput(
        geometry=GeometrySet(walls=[wall("w1", (0, 0), (3, 0)), wall("w2", (3.15, 0), (3.15, 3))]),
        tolerance=0.2,
    )
    result = join_endpoints.run(request, store_root)
    assert result == core.join_endpoints(request.geometry, 0.2)
    assert result.geometry.walls[0].b == result.geometry.walls[1].a


def test_run_uses_the_default_tolerance(store_root: Path) -> None:
    geometry = load_request("join_endpoints")["geometry"]
    request = JoinEndpointsInput.model_validate({"geometry": geometry})
    assert join_endpoints.run(request, store_root) == core.join_endpoints(request.geometry)


def test_run_stores_nothing_and_repeats_exactly(store_root: Path) -> None:
    request = JoinEndpointsInput.model_validate(load_request("join_endpoints"))
    before = files_in(store_root)
    first = join_endpoints.run(request, store_root)
    second = join_endpoints.run(request, store_root)
    assert first.model_dump_json() == second.model_dump_json()
    assert files_in(store_root) == before
    assert join_endpoints.WRITES_TO_STORE is False


def test_example_request_runs(store_root: Path) -> None:
    request = JoinEndpointsInput.model_validate(load_request("join_endpoints"))
    result = join_endpoints.run(request, store_root)
    assert any(d.change == "moved" for d in result.provenance.derived)
    assert_no_near_misses(result, request.tolerance)


def test_the_description_is_the_catalogue_entry() -> None:
    assert join_endpoints.DESCRIPTION.startswith("Make separate walls and doors meet")
    # FR-055: the tolerance is a fraction of a cell, and an explicit value is an override.
    assert (
        "is a fraction of a grid cell, default 0.10; an explicit value is a deliberate "
        "override, never a substitute for a grid" in join_endpoints.DESCRIPTION
    )
    assert join_endpoints.DESCRIPTION.endswith("any removed because no length was left.")
    assert join_endpoints.INPUT is JoinEndpointsInput
    assert join_endpoints.OUTPUT is JoinEndpointsOutput
