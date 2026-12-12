"""snap_points: core.grid.snap_points and tools.snap_points.run.

Written from the spec (FR-022, FR-023, FR-024, FR-068, user story 1 scenarios 5 and 6, the
"Snap tie" edge case), data-model.md "Rules by tool" (the tie order) and "Defaults and
limits" (the tolerance), and the catalogue entry.

The targets, in cells (owner's decision of 2026-12-09: an edge target is the midpoint of a
cell side):

- intersection: ``(n, m)``
- edge: ``(n + 0.5, m)`` and ``(n, m + 0.5)``
- centre: ``(n + 0.5, m + 0.5)``

for whole numbers ``n`` and ``m``. A target exactly at the tolerance is within it.
"""

import inspect
import math
from pathlib import Path

import pytest
from pydantic import ValidationError

from tests.unit.grid.conftest import load_request
from toolbox import config
from toolbox.core import grid as core
from toolbox.models import GridPoint, SnapPointsInput, SnapPointsOutput, SnapResult, SnapTarget
from toolbox.tools import snap_points

type Pair = tuple[float, float]


def snap_one(
    x: float,
    y: float,
    targets: list[SnapTarget] | None = None,
    tolerance: float | None = None,
) -> SnapResult:
    """Snap one point, leaving out of the call whatever is None, so its default is used."""
    points = [GridPoint(x=x, y=y)]
    if targets is None:
        if tolerance is None:
            result = core.snap_points(points)
        else:
            result = core.snap_points(points, tolerance=tolerance)
    elif tolerance is None:
        result = core.snap_points(points, targets=targets)
    else:
        result = core.snap_points(points, targets=targets, tolerance=tolerance)
    assert result.unit == "grid"
    assert len(result.results) == 1
    return result.results[0]


def where(result: SnapResult) -> Pair:
    return (result.point.x, result.point.y)


# ------------------------------------------------------------------------ target kinds


def test_a_point_near_a_corner_snaps_to_the_intersection() -> None:
    result = snap_one(2.1, 3.05)
    assert result.snapped is True
    assert result.target == "intersection"
    assert where(result) == (2.0, 3.0)
    assert result.distance == round(math.hypot(0.1, 0.05), 6)


def test_a_point_near_the_middle_of_a_cell_side_snaps_to_the_edge() -> None:
    across = snap_one(2.45, 3.1)
    assert (across.target, where(across)) == ("edge", (2.5, 3.0))
    down = snap_one(2.1, 3.4)
    assert (down.target, where(down)) == ("edge", (2.0, 3.5))


def test_a_point_near_the_middle_of_a_cell_snaps_to_the_centre() -> None:
    result = snap_one(2.4, 3.6)
    assert (result.snapped, result.target, where(result)) == (True, "centre", (2.5, 3.5))
    assert result.distance == round(math.hypot(0.1, 0.1), 6)


def test_negative_positions_snap_like_any_other() -> None:
    assert where(snap_one(-1.9, -0.1)) == (-2.0, 0.0)
    assert where(snap_one(-0.55, -0.45)) == (-0.5, -0.5)


def test_a_point_already_on_a_target_stays_there_at_distance_zero() -> None:
    for x, y, kind in [
        (4, 7, "intersection"),
        (4.5, 7, "edge"),
        (4, 7.5, "edge"),
        (4.5, 7.5, "centre"),
    ]:
        result = snap_one(x, y)
        assert (result.snapped, result.target, where(result)) == (True, kind, (x, y))
        assert result.distance == 0.0


# --------------------------------------------------------------- restricting the targets


def test_only_the_permitted_targets_are_used() -> None:
    # Nearest target of any kind is the edge (2.5, 3); the nearest intersection, (2, 3),
    # is 0.461 away and the nearest centre, (2.5, 3.5), 0.403 away.
    assert snap_one(2.45, 3.1).target == "edge"
    assert snap_one(2.45, 3.1, ["intersection"]).snapped is False
    assert snap_one(2.45, 3.1, ["centre"]).snapped is False
    wider = snap_one(2.45, 3.1, ["intersection"], tolerance=0.5)
    assert (wider.target, where(wider)) == ("intersection", (2.0, 3.0))
    centre = snap_one(2.45, 3.1, ["centre", "intersection"], tolerance=0.5)
    assert (centre.target, where(centre)) == ("centre", (2.5, 3.5))


def test_the_order_and_repetition_of_targets_do_not_matter() -> None:
    point = (0.3, 0.2)
    expected = snap_one(*point, ["intersection", "edge"])
    assert snap_one(*point, ["edge", "intersection"]) == expected
    assert snap_one(*point, ["edge", "intersection", "edge"]) == expected


# ------------------------------------------------------------------------- tolerance


def test_the_default_tolerance_is_the_configured_one() -> None:
    assert config.SNAP_TOLERANCE == 0.25
    default = inspect.signature(core.snap_points).parameters["tolerance"].default
    assert default == config.SNAP_TOLERANCE
    assert SnapPointsInput.model_fields["tolerance"].default == config.SNAP_TOLERANCE


def test_the_default_targets_are_all_three_kinds() -> None:
    default = inspect.signature(core.snap_points).parameters["targets"].default
    assert sorted(default) == ["centre", "edge", "intersection"]
    assert sorted(SnapPointsInput(points=[GridPoint(x=0, y=0)]).targets) == sorted(default)


def test_a_target_at_the_tolerance_is_within_it() -> None:
    assert snap_one(0.25, 0.0, ["intersection"]).snapped is True
    assert snap_one(0.2500001, 0.0, ["intersection"]).snapped is False
    assert snap_one(0.4, 0.0, ["intersection"], tolerance=0.4).snapped is True
    assert snap_one(0.4, 0.0, ["intersection"], tolerance=0.39).snapped is False


# ----------------------------------------------------------------- nothing in range


def test_nothing_in_range_returns_the_point_unchanged_and_not_snapped() -> None:
    # (0.25, 0.25) is 0.354 from the nearest target of every kind.
    choices: list[list[SnapTarget] | None] = [None, ["intersection"], ["edge"], ["centre"]]
    for targets in choices:
        result = snap_one(0.25, 0.25, targets)
        assert result == SnapResult(
            snapped=False, point=GridPoint(x=0.25, y=0.25), target=None, distance=0.0
        )


def test_an_unsnapped_point_is_not_even_rounded() -> None:
    result = snap_one(0.123456789123, 0.3, ["intersection"], tolerance=0.1)
    assert result.snapped is False
    assert where(result) == (0.123456789123, 0.3)


def test_nothing_in_range_is_an_answer_and_not_an_error() -> None:
    points = [GridPoint(x=0.25, y=0.25), GridPoint(x=1.05, y=1.0)]
    result = core.snap_points(points)
    assert [r.snapped for r in result.results] == [False, True]


# ------------------------------------------------------------------------- tie order


def test_a_tie_between_an_intersection_and_an_edge_goes_to_the_intersection() -> None:
    # (0, 0) and (0.5, 0) are both 0.25 away.
    result = snap_one(0.25, 0.0)
    assert (result.target, where(result)) == ("intersection", (0.0, 0.0))


def test_a_tie_between_an_edge_and_a_centre_goes_to_the_edge() -> None:
    # (0.5, 0) and (0.5, 0.5) are both 0.25 away.
    result = snap_one(0.5, 0.25)
    assert (result.target, where(result)) == ("edge", (0.5, 0.0))


def test_a_tie_between_an_intersection_and_a_centre_goes_to_the_intersection() -> None:
    result = snap_one(0.25, 0.25, ["centre", "intersection"], tolerance=0.5)
    assert (result.target, where(result)) == ("intersection", (0.0, 0.0))


def test_a_tie_between_targets_of_one_kind_goes_to_the_smaller_x_then_the_smaller_y() -> None:
    assert where(snap_one(0.5, 0.0, ["intersection"], tolerance=0.5)) == (0.0, 0.0)
    assert where(snap_one(0.0, 0.5, ["intersection"], tolerance=0.5)) == (0.0, 0.0)
    assert where(snap_one(-0.5, 3.0, ["intersection"], tolerance=0.5)) == (-1.0, 3.0)
    assert where(snap_one(0.5, 0.5, ["intersection"], tolerance=1.0)) == (0.0, 0.0)
    # Edges (0.5, 0) and (0, 0.5) are both 0.354 from (0.25, 0.25).
    assert where(snap_one(0.25, 0.25, ["edge"], tolerance=0.5)) == (0.0, 0.5)
    assert where(snap_one(0.0, 0.0, ["centre"], tolerance=1.0)) == (-0.5, -0.5)


def test_a_tie_is_broken_the_same_way_on_every_run() -> None:
    first = snap_one(0.25, 0.0)
    assert all(snap_one(0.25, 0.0) == first for _ in range(5))


# -------------------------------------------------------------- idempotence, reporting


def test_snapping_twice_equals_snapping_once() -> None:
    points = [
        GridPoint(x=x, y=y)
        for x, y in [(2.1, 3.05), (2.45, 3.1), (0.25, 0.25), (-0.55, -0.45), (7.24, 0.0)]
    ]
    once = core.snap_points(points)
    twice = core.snap_points([r.point for r in once.results])
    assert [r.point for r in twice.results] == [r.point for r in once.results]
    for first, second in zip(once.results, twice.results, strict=True):
        if first.snapped:
            assert (second.snapped, second.target, second.distance) == (True, first.target, 0.0)
        else:
            assert second == first


def test_one_result_per_point_in_input_order_and_nothing_added() -> None:
    # FR-068: the tool acts only on the points supplied and reports each one.
    points = [GridPoint(x=x, y=y) for x, y in [(3.9, 1.0), (0.25, 0.25), (3.9, 1.0), (1.4, 1.6)]]
    results = core.snap_points(points).results
    assert len(results) == len(points)
    assert [where(r) for r in results] == [(4.0, 1.0), (0.25, 0.25), (4.0, 1.0), (1.5, 1.5)]
    assert results[0] == results[2]


def test_each_result_reports_how_far_the_point_moved() -> None:
    points = [GridPoint(x=x, y=y) for x, y in [(3.9, 1.03), (1.4, 1.6), (0.25, 0.25)]]
    for point, result in zip(points, core.snap_points(points).results, strict=True):
        moved = math.hypot(result.point.x - point.x, result.point.y - point.y)
        assert result.distance == round(moved, config.ROUND_CELLS_DECIMALS)
        assert (result.target is None) == (not result.snapped)


def test_a_repeated_call_gives_identical_output() -> None:
    points = [GridPoint(x=0.25, y=0.0), GridPoint(x=12.3, y=-4.77)]
    first = core.snap_points(points)
    assert first.model_dump_json() == core.snap_points(points).model_dump_json()


# ----------------------------------------------------------------------- invalid input


@pytest.mark.parametrize(
    "change",
    [
        {"unit": "px"},
        {"points": []},
        {"points": [[1.0, 2.0]]},
        {"targets": []},
        {"targets": ["corner"]},
        {"tolerance": 0},
        {"tolerance": -0.1},
        {"tolerance": 2.5},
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
    # invalid_input, the only error the catalogue lists for this tool beyond internal_error.
    # No pixel tolerance and no grid are accepted: the tool works in cells only.
    with pytest.raises(ValidationError):
        SnapPointsInput.model_validate({**load_request("snap_points"), **change})


# ----------------------------------------------------------------------- the tool module


def files_in(root: Path) -> list[str]:
    return sorted(str(path.relative_to(root)) for path in root.rglob("*") if path.is_file())


def test_run_snaps_with_the_core_function(store_root: Path) -> None:
    request = SnapPointsInput(
        points=[GridPoint(x=2.45, y=3.1), GridPoint(x=0.25, y=0.25)],
        targets=["intersection"],
        tolerance=0.5,
    )
    result = snap_points.run(request, store_root)
    assert result == core.snap_points(request.points, ["intersection"], 0.5)
    assert [r.snapped for r in result.results] == [True, True]


def test_run_uses_the_default_tolerance_and_targets(store_root: Path) -> None:
    request = SnapPointsInput.model_validate({"points": [{"x": 0.25, "y": 0.0}]})
    assert snap_points.run(request, store_root) == core.snap_points(request.points)


def test_run_stores_nothing_and_repeats_exactly(store_root: Path) -> None:
    request = SnapPointsInput.model_validate(load_request("snap_points"))
    before = files_in(store_root)
    first = snap_points.run(request, store_root)
    second = snap_points.run(request, store_root)
    assert first.model_dump_json() == second.model_dump_json()
    assert files_in(store_root) == before
    assert snap_points.WRITES_TO_STORE is False


def test_example_request_runs(store_root: Path) -> None:
    request = SnapPointsInput.model_validate(load_request("snap_points"))
    result = snap_points.run(request, store_root)
    assert len(result.results) == len(request.points)
    assert any(r.snapped for r in result.results)
    assert any(not r.snapped for r in result.results)


def test_tool_module_describes_itself() -> None:
    assert snap_points.INPUT is SnapPointsInput
    assert snap_points.OUTPUT is SnapPointsOutput
    assert snap_points.WRITES_TO_STORE is False
    assert snap_points.DESCRIPTION.startswith(
        "Move points onto the nearest grid intersection, cell edge or cell centre"
    )
    assert "returned unchanged with `snapped: false`" in snap_points.DESCRIPTION
    assert "The tolerance is a fraction of a grid cell, default 0.25" in snap_points.DESCRIPTION
