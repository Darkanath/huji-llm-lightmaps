"""snap_points: idempotence, per-point reporting and nearness, for any points and targets.

Targets in cells: intersections ``(n, m)``, edge midpoints ``(n + 0.5, m)`` and
``(n, m + 0.5)``, centres ``(n + 0.5, m + 0.5)`` (owner's decision of 2026-12-09).
"""

import math

from hypothesis import given
from hypothesis import strategies as st

from tests.conftest import grid_points
from toolbox.core import grid as core
from toolbox.models import GridPoint, SnapTarget

KINDS: tuple[SnapTarget, ...] = ("intersection", "edge", "centre")
OFFSETS: dict[SnapTarget, tuple[tuple[float, float], ...]] = {
    "intersection": ((0.0, 0.0),),
    "edge": ((0.5, 0.0), (0.0, 0.5)),
    "centre": ((0.5, 0.5),),
}

point_lists = st.lists(grid_points(), min_size=1, max_size=20)
target_lists = st.lists(st.sampled_from(KINDS), min_size=1, max_size=4)
tolerances = st.floats(min_value=0.01, max_value=2.0, allow_nan=False)


def nearest_distance(point: GridPoint, kinds: list[SnapTarget]) -> float:
    """By brute force: the distance to the nearest permitted target."""
    best = math.inf
    for kind in set(kinds):
        for ox, oy in OFFSETS[kind]:
            for dx in range(-2, 3):
                for dy in range(-2, 3):
                    x = math.floor(point.x) + ox + dx
                    y = math.floor(point.y) + oy + dy
                    best = min(best, math.hypot(point.x - x, point.y - y))
    return best


@given(point_lists, target_lists, tolerances)
def test_snapping_twice_equals_snapping_once(
    points: list[GridPoint], targets: list[SnapTarget], tolerance: float
) -> None:
    once = core.snap_points(points, targets, tolerance)
    twice = core.snap_points([r.point for r in once.results], targets, tolerance)
    assert [r.point for r in twice.results] == [r.point for r in once.results]
    assert [r.target for r in twice.results] == [r.target for r in once.results]


@given(point_lists, target_lists, tolerances)
def test_every_point_is_reported_and_none_is_added(
    points: list[GridPoint], targets: list[SnapTarget], tolerance: float
) -> None:
    results = core.snap_points(points, targets, tolerance).results
    assert len(results) == len(points)
    for point, result in zip(points, results, strict=True):
        if result.snapped:
            assert result.target in targets
            moved = math.hypot(result.point.x - point.x, result.point.y - point.y)
            assert abs(result.distance - moved) <= 1e-6
            assert moved <= tolerance + 1e-9
        else:
            assert result.point == point
            assert result.target is None
            assert result.distance == 0.0


@given(point_lists, target_lists, tolerances)
def test_a_point_snaps_exactly_when_a_permitted_target_is_in_range_and_to_the_nearest(
    points: list[GridPoint], targets: list[SnapTarget], tolerance: float
) -> None:
    results = core.snap_points(points, targets, tolerance).results
    for point, result in zip(points, results, strict=True):
        nearest = nearest_distance(point, targets)
        if abs(nearest - tolerance) <= 1e-9:
            continue  # on the boundary, where float rounding decides
        assert result.snapped == (nearest < tolerance)
        if result.snapped:
            moved = math.hypot(result.point.x - point.x, result.point.y - point.y)
            assert abs(moved - nearest) <= 1e-9


@given(point_lists, target_lists, tolerances)
def test_the_result_does_not_depend_on_the_order_of_the_targets(
    points: list[GridPoint], targets: list[SnapTarget], tolerance: float
) -> None:
    forward = core.snap_points(points, targets, tolerance)
    assert core.snap_points(points, list(reversed(targets)), tolerance) == forward
