"""The coverage calculation of the detection gate (scripts/measure_candidates.py, research R6).

Coverage is the share of reference wall length lying within a distance of some candidate
whose direction is within an angle of the wall's. Every case here is made by hand and has an
answer that follows from that definition alone.
"""

import itertools
import math

import pytest
from scripts import measure_candidates as measure

WALL = (0.0, 0.0, 10.0, 0.0)


def share(
    walls: list[measure.Segment], candidates: list[measure.Segment], **limits: float
) -> float:
    result = measure.coverage(walls, candidates, **limits).share
    assert result is not None
    return result


def test_the_gate_measures_what_research_r6_states() -> None:
    assert measure.MAX_DISTANCE == 0.15
    assert measure.REGION_CELLS == 8
    assert measure.CANDIDATE_LIMIT == 60
    assert measure.TARGET == 0.80
    assert 0 < measure.MAX_ANGLE_DEG < 45


def test_a_candidate_on_the_wall_covers_it_all() -> None:
    result = measure.coverage([WALL], [WALL])
    assert result.total == pytest.approx(10.0)
    assert result.covered == pytest.approx(10.0)
    assert result.share == pytest.approx(1.0)


def test_no_candidates_cover_nothing() -> None:
    result = measure.coverage([WALL], [])
    assert (result.covered, result.total, result.share) == (0.0, 10.0, 0.0)


def test_no_walls_is_nothing_to_measure() -> None:
    result = measure.coverage([], [WALL])
    assert (result.covered, result.total) == (0.0, 0.0)
    assert result.share is None


def test_a_candidate_along_half_the_wall_covers_half_and_the_distance_beyond() -> None:
    # Points up to 0.15 past the candidate's end are still within 0.15 of it.
    assert share([WALL], [(0.0, 0.0, 5.0, 0.0)]) == pytest.approx(0.515)
    assert share([WALL], [(0.0, 0.0, 5.0, 0.0)], max_distance=0.5) == pytest.approx(0.55)


def test_a_candidate_longer_than_the_wall_covers_no_more_than_the_wall() -> None:
    assert share([WALL], [(-5.0, 0.0, 15.0, 0.0)]) == pytest.approx(1.0)


@pytest.mark.parametrize(("offset", "expected"), [(0.0, 1.0), (0.1, 1.0), (0.149, 1.0), (0.2, 0.0)])
def test_a_parallel_candidate_covers_when_within_the_distance(
    offset: float, expected: float
) -> None:
    assert share([WALL], [(0.0, offset, 10.0, offset)]) == pytest.approx(expected)
    assert share([WALL], [(0.0, -offset, 10.0, -offset)]) == pytest.approx(expected)


def test_a_short_parallel_candidate_covers_what_lies_within_the_distance_of_it() -> None:
    # Offset 0.09, from x = 2 to x = 8. Past each end the reach along the wall is
    # sqrt(0.15^2 - 0.09^2) = 0.12.
    assert share([WALL], [(2.0, 0.09, 8.0, 0.09)]) == pytest.approx(0.624)


def test_a_candidate_across_the_wall_covers_nothing() -> None:
    # Within the distance where they cross, but not a candidate for this wall.
    assert share([WALL], [(5.0, -3.0, 5.0, 3.0)]) == 0.0
    assert share([WALL], [(2.0, -3.0, 8.0, 3.0)]) == 0.0


def crossing(degrees: float) -> measure.Segment:
    """A long candidate through the middle of WALL, at an angle to it."""
    dx, dy = 20 * math.cos(math.radians(degrees)), 20 * math.sin(math.radians(degrees))
    return (5.0 - dx, -dy, 5.0 + dx, dy)


def test_a_candidate_at_a_small_angle_covers_where_it_is_within_the_distance() -> None:
    # At 10 degrees the candidate is within 0.15 of the wall for 0.15 / sin(10 deg) either
    # side of the crossing.
    reach = 0.15 / math.sin(math.radians(10))
    assert share([WALL], [crossing(10)]) == pytest.approx(2 * reach / 10)
    assert share([WALL], [crossing(-10)]) == pytest.approx(2 * reach / 10)


def test_the_angle_limit_is_applied_and_settable() -> None:
    assert measure.MAX_ANGLE_DEG == 15.0
    assert share([WALL], [crossing(14)]) > 0
    assert share([WALL], [crossing(16)]) == 0.0
    reach = 0.15 / math.sin(math.radians(20))
    assert share([WALL], [crossing(20)]) == 0.0
    assert share([WALL], [crossing(20)], max_angle_deg=25) == pytest.approx(2 * reach / 10)


def test_direction_does_not_matter() -> None:
    forward = (0.0, 0.05, 5.0, 0.05)
    backward = (5.0, 0.05, 0.0, 0.05)
    assert share([WALL], [forward]) == share([WALL], [backward])
    assert share([(10.0, 0.0, 0.0, 0.0)], [forward]) == pytest.approx(share([WALL], [forward]))


def test_length_covered_twice_counts_once() -> None:
    assert share([WALL], [(0.0, 0.0, 6.0, 0.0), (4.0, 0.0, 10.0, 0.0)]) == pytest.approx(1.0)
    assert share([WALL], [WALL, WALL, (2.0, 0.05, 7.0, 0.05)]) == pytest.approx(1.0)


def test_separate_candidates_add_up() -> None:
    assert share([WALL], [(0.0, 0.0, 3.0, 0.0), (7.0, 0.0, 10.0, 0.0)]) == pytest.approx(0.63)


def test_walls_count_by_their_length() -> None:
    long_wall = (0.0, 5.0, 30.0, 5.0)
    result = measure.coverage([WALL, long_wall], [WALL])
    assert result.total == pytest.approx(40.0)
    assert result.share == pytest.approx(0.25)


def test_a_diagonal_wall_is_measured_along_its_own_length() -> None:
    wall = (0.0, 0.0, 3.0, 4.0)
    result = measure.coverage([wall], [(0.0, 0.0, 1.5, 2.0)])
    assert result.total == pytest.approx(5.0)
    assert result.covered == pytest.approx(2.65)


def test_points_without_length_are_ignored() -> None:
    result = measure.coverage([WALL, (3.0, 3.0, 3.0, 3.0)], [(4.0, 0.0, 4.0, 0.0), WALL])
    assert result.total == pytest.approx(10.0)
    assert result.share == pytest.approx(1.0)
    assert share([WALL], [(4.0, 0.0, 4.0, 0.0)]) == 0.0


# ----------------------------------------------------------------------------- regions


def test_regions_are_eight_cells_and_cover_the_map() -> None:
    # 25 cells need four regions of 8; their overlap is spread evenly, on whole cells.
    assert measure.region_origins(25) == [0, 6, 11, 17]
    for origins in (measure.region_origins(25), measure.region_origins(43)):
        assert origins[0] == 0
        assert all(b - a <= 8 for a, b in itertools.pairwise(origins))
    assert measure.region_origins(43)[-1] == 35
    assert measure.region_origins(24) == [0, 8, 16]
    assert measure.region_origins(16) == [0, 8]
    assert measure.region_origins(8) == [0]
    assert measure.region_origins(30, size=10) == [0, 10, 20]


def test_a_map_smaller_than_a_region_is_one_region() -> None:
    assert measure.region_origins(5) == [0]


def test_walls_are_cut_to_the_region() -> None:
    region = (8.0, 8.0, 8.0, 8.0)
    inside = (9.0, 9.0, 12.0, 13.0)
    crossing_ = (6.0, 10.0, 12.0, 10.0)
    outside = (0.0, 0.0, 5.0, 5.0)
    through = (0.0, 12.0, 25.0, 12.0)
    assert measure.clip_to_region([inside, crossing_, outside, through], region) == [
        pytest.approx(inside),
        pytest.approx((8.0, 10.0, 12.0, 10.0)),
        pytest.approx((8.0, 12.0, 16.0, 12.0)),
    ]


def test_a_wall_cut_on_the_diagonal_keeps_its_line() -> None:
    (cut,) = measure.clip_to_region([(0.0, 0.0, 10.0, 10.0)], (2.0, 0.0, 4.0, 20.0))
    assert cut == pytest.approx((2.0, 2.0, 6.0, 6.0))


# --------------------------------------------------------------------------- reference


def test_reference_walls_are_the_pieces_of_the_line_of_sight_polylines() -> None:
    document = {
        "resolution": {"map_origin": {"x": 0, "y": 0}, "pixels_per_grid": 70},
        "line_of_sight": [
            [{"x": 1, "y": 1}, {"x": 4, "y": 1}, {"x": 4, "y": 3}],
            [{"x": 0, "y": 5}, {"x": 2, "y": 5}],
        ],
        "portals": [{"bounds": [{"x": 9, "y": 9}, {"x": 10, "y": 9}]}],
    }
    assert measure.reference_walls(document) == [
        (1.0, 1.0, 4.0, 1.0),
        (4.0, 1.0, 4.0, 3.0),
        (0.0, 5.0, 2.0, 5.0),
    ]


def test_reference_walls_are_measured_from_the_map_origin() -> None:
    document = {
        "resolution": {"map_origin": {"x": 2, "y": -1}, "pixels_per_grid": 70},
        "line_of_sight": [[{"x": 3, "y": 1}, {"x": 6, "y": 1}]],
    }
    assert measure.reference_walls(document) == [(1.0, 2.0, 4.0, 2.0)]
