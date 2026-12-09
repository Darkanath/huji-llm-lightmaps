"""merge_segments: core.geometry.merge_segments and tools.merge_segments.run.

Written from the spec (FR-028, FR-036, FR-037, FR-038, FR-049, FR-068, user story 5 scenarios
6, 7, 12 and 14, the "Door meets wall" and "Duplicate identifiers" edge cases), data-model.md
("Provenance", "Identifier rules", "Defaults and limits", "Rules by tool"), research.md R10
(geometry is listed by identifier) and the catalogue entry.

How provenance is read here: a wall merged away is a source of the wall that survives, and is
also listed in ``removed`` with reason ``merged_into`` and the survivor's identifier.
"""

import inspect
import math
from pathlib import Path

import pytest
from pydantic import ValidationError

from tests.unit.geometry.conftest import load_request
from toolbox import config
from toolbox.core import geometry as core
from toolbox.models import (
    Derivation,
    Door,
    GeometrySet,
    GridPoint,
    Light,
    MergeSegmentsInput,
    MergeSegmentsOutput,
    Removal,
    Wall,
)
from toolbox.tools import merge_segments

type Pair = tuple[float, float]


def wall(item_id: str, a: Pair, b: Pair) -> Wall:
    return Wall(id=item_id, a=GridPoint(x=a[0], y=a[1]), b=GridPoint(x=b[0], y=b[1]))


def door(item_id: str, a: Pair, b: Pair, state: str = "closed") -> Door:
    return Door.model_validate(
        {"id": item_id, "a": {"x": a[0], "y": a[1]}, "b": {"x": b[0], "y": b[1]}, "state": state}
    )


def light(item_id: str, at: Pair) -> Light:
    return Light(id=item_id, position=GridPoint(x=at[0], y=at[1]), range=6)


def merged(*walls: Wall, **tolerances: float) -> MergeSegmentsOutput:
    return core.merge_segments(GeometrySet(walls=list(walls)), **tolerances)


def ends(item: Wall | Door) -> set[Pair]:
    return {(item.a.x, item.a.y), (item.b.x, item.b.y)}


# ----------------------------------------------------------------- what merges (FR-028)


def test_two_overlapping_collinear_walls_become_one_covering_both() -> None:
    # Scenario 6.
    result = merged(wall("w1", (0, 0), (3, 0)), wall("w2", (2, 0), (5, 0)))
    (only,) = result.geometry.walls
    assert ends(only) == {(0, 0), (5, 0)}


def test_two_collinear_walls_whose_ends_nearly_touch_become_one() -> None:
    # Scenario 6: a gap of 0.08 cell is inside the default 0.10.
    result = merged(wall("w1", (0, 0), (2, 0)), wall("w2", (2.08, 0), (4, 0)))
    (only,) = result.geometry.walls
    assert ends(only) == {(0, 0), (4, 0)}


def test_walls_that_touch_end_to_end_become_one() -> None:
    result = merged(wall("w1", (1, 1), (1, 3)), wall("w2", (1, 3), (1, 7)))
    (only,) = result.geometry.walls
    assert ends(only) == {(1, 1), (1, 7)}


def test_a_wall_lying_inside_another_is_absorbed() -> None:
    result = merged(wall("w1", (0, 0), (10, 0)), wall("w2", (3, 0), (4, 0)))
    (only,) = result.geometry.walls
    assert ends(only) == {(0, 0), (10, 0)}


def test_diagonal_pieces_of_one_line_become_one() -> None:
    result = merged(wall("w1", (0, 0), (2, 2)), wall("w2", (2.05, 2.05), (5, 5)))
    (only,) = result.geometry.walls
    assert ends(only) == {(0, 0), (5, 5)}


def test_walls_drawn_in_opposite_directions_still_merge() -> None:
    result = merged(wall("w1", (0, 0), (3, 0)), wall("w2", (5, 0), (2, 0)))
    (only,) = result.geometry.walls
    assert ends(only) == {(0, 0), (5, 0)}


def test_a_piece_that_bridges_two_others_brings_all_three_together() -> None:
    result = merged(
        wall("w1", (0, 0), (2, 0)), wall("w3", (4, 0), (6, 0)), wall("w2", (1.95, 0), (4.05, 0))
    )
    (only,) = result.geometry.walls
    assert ends(only) == {(0, 0), (6, 0)}
    assert only.id == "w1"


def test_the_merged_wall_uses_ends_the_caller_supplied() -> None:
    # Nothing is invented: both ends of the result are ends of input walls.
    first, second = wall("w1", (0.123456789, 1), (2, 1.01)), wall("w2", (2.05, 1.01), (4, 1.02))
    (only,) = merged(first, second).geometry.walls
    assert ends(only) <= ends(first) | ends(second)


# -------------------------------------------------------- what does not merge (FR-028)


def assert_untouched(result: MergeSegmentsOutput, *walls: Wall) -> None:
    assert result.geometry.walls == sorted(walls, key=lambda w: w.id)
    assert all(d.change == "unchanged" for d in result.provenance.derived)
    assert result.provenance.removed == []


def test_close_walls_at_an_angle_are_untouched() -> None:
    # Scenario 7: they touch, but 10 degrees apart is not one line.
    first, second = wall("w1", (0, 0), (3, 0)), wall("w2", (3, 0), (6, 0.53))
    assert_untouched(merged(first, second), first, second)


def test_parallel_walls_side_by_side_are_untouched() -> None:
    # Scenario 7: the two faces of a thick wall, 0.2 cell apart.
    first, second = wall("w1", (0, 0), (5, 0)), wall("w2", (0, 0.2), (5, 0.2))
    assert_untouched(merged(first, second), first, second)


def test_collinear_walls_with_a_wide_gap_are_untouched() -> None:
    first, second = wall("w1", (0, 0), (2, 0)), wall("w2", (2.12, 0), (4, 0))
    assert_untouched(merged(first, second), first, second)


def test_walls_meeting_at_a_corner_are_untouched() -> None:
    first, second = wall("w1", (0, 0), (3, 0)), wall("w2", (3, 0), (3, 3))
    assert_untouched(merged(first, second), first, second)


def test_a_lone_wall_is_returned_exactly_as_given() -> None:
    only = wall("w1", (0.1234567891, 2), (3, 4.000000001))
    assert_untouched(merged(only), only)


def test_an_empty_set_gives_an_empty_result() -> None:
    result = core.merge_segments(GeometrySet())
    assert result.geometry == GeometrySet()
    assert result.provenance.derived == []
    assert result.provenance.removed == []


def test_the_pieces_of_a_curve_are_not_flattened_into_one_wall() -> None:
    # A chain following a curve: each piece turns 1.5 degrees from the one before, inside the
    # 2 degree tolerance pair by pair, but the whole turns 30 degrees and is no single line.
    points: list[Pair] = [(0.0, 0.0)]
    for step in range(20):
        heading = math.radians(1.5 * step)
        x, y = points[-1]
        points.append((x + math.cos(heading), y + math.sin(heading)))
    chain = [wall(f"w{i:02d}", points[i], points[i + 1]) for i in range(20)]
    result = merged(*chain)
    assert len(result.geometry.walls) > 1
    # No piece ends up further from the result than the sideways tolerance allows a wall to be.
    for piece in chain:
        for end in (piece.a, piece.b):
            assert (
                min(distance_to(w, (end.x, end.y)) for w in result.geometry.walls)
                <= 2 * config.MERGE_OFFSET_TOLERANCE
            )


def distance_to(item: Wall, p: Pair) -> float:
    dx, dy = item.b.x - item.a.x, item.b.y - item.a.y
    t = ((p[0] - item.a.x) * dx + (p[1] - item.a.y) * dy) / (dx * dx + dy * dy)
    t = min(1.0, max(0.0, t))
    return math.hypot(p[0] - item.a.x - t * dx, p[1] - item.a.y - t * dy)


# --------------------------------------------------------- the three tolerances (FR-038)


def test_defaults_are_the_configured_fractions_of_a_cell() -> None:
    # data-model.md "Defaults and limits"; FR-049: fractions of a cell, the angle in degrees.
    assert config.MERGE_GAP_TOLERANCE == 0.10
    assert config.MERGE_OFFSET_TOLERANCE == 0.05
    assert config.MERGE_ANGLE_TOLERANCE_DEG == 2.0
    parameters = inspect.signature(core.merge_segments).parameters
    assert parameters["gap_tolerance"].default == config.MERGE_GAP_TOLERANCE
    assert parameters["offset_tolerance"].default == config.MERGE_OFFSET_TOLERANCE
    assert parameters["angle_tolerance_deg"].default == config.MERGE_ANGLE_TOLERANCE_DEG
    fields = MergeSegmentsInput.model_fields
    assert fields["gap_tolerance"].default == config.MERGE_GAP_TOLERANCE
    assert fields["offset_tolerance"].default == config.MERGE_OFFSET_TOLERANCE
    assert fields["angle_tolerance_deg"].default == config.MERGE_ANGLE_TOLERANCE_DEG


def test_the_gap_tolerance_decides_how_wide_a_gap_is_bridged() -> None:
    first, second = wall("w1", (0, 0), (2, 0)), wall("w2", (2.3, 0), (4, 0))
    assert len(merged(first, second).geometry.walls) == 2
    assert len(merged(first, second, gap_tolerance=0.5).geometry.walls) == 1
    touching = wall("w3", (2.08, 0), (4, 0))
    assert len(merged(first, touching).geometry.walls) == 1
    assert len(merged(first, touching, gap_tolerance=0.05).geometry.walls) == 2


def test_the_offset_tolerance_decides_how_far_sideways_is_one_line() -> None:
    first = wall("w1", (0, 0), (2, 0))
    near, far = wall("w2", (2, 0.03), (4, 0.03)), wall("w2", (2, 0.08), (4, 0.08))
    assert len(merged(first, near).geometry.walls) == 1
    assert len(merged(first, far).geometry.walls) == 2
    assert len(merged(first, far, offset_tolerance=0.1).geometry.walls) == 1
    assert len(merged(first, near, offset_tolerance=0.01).geometry.walls) == 2


def test_the_angle_tolerance_decides_how_far_apart_two_directions_may_be() -> None:
    # A short piece turned 5 degrees at the end of a long wall; its far end is 0.035 cell off
    # the long wall's line, inside the offset tolerance, so only the angle keeps them apart.
    first, second = wall("w1", (0, 0), (4, 0)), wall("w2", (4, 0), (4.3985, 0.0349))
    assert len(merged(first, second).geometry.walls) == 2
    assert len(merged(first, second, angle_tolerance_deg=6).geometry.walls) == 1
    # One degree is inside the default two.
    slight = wall("w2", (4, 0), (4.3999, 0.007))
    assert len(merged(first, slight).geometry.walls) == 1
    assert len(merged(first, slight, angle_tolerance_deg=0.5).geometry.walls) == 2


def test_no_grid_is_needed() -> None:
    # Scenario 14: walls in cells and no tolerance; the defaults apply and no grid is taken.
    assert "grid" not in inspect.signature(core.merge_segments).parameters
    assert "grid" not in MergeSegmentsInput.model_fields
    result = core.merge_segments(
        GeometrySet(walls=[wall("w1", (0, 0), (2, 0)), wall("w2", (2.08, 0), (4, 0))])
    )
    assert len(result.geometry.walls) == 1


# ------------------------------------------------------ doors and lights (FR-036, FR-068)


def test_a_door_is_never_merged_into_a_wall() -> None:
    # "Door meets wall": collinear and touching, and still two walls and a door.
    left, right = wall("w1", (0, 0), (2, 0)), wall("w2", (3, 0), (5, 0))
    between = door("d1", (2, 0), (3, 0))
    result = core.merge_segments(GeometrySet(walls=[left, right], doors=[between]))
    assert result.geometry.walls == [left, right]
    assert result.geometry.doors == [between]
    assert result.provenance.removed == []


def test_a_door_lying_along_a_wall_is_left_alone() -> None:
    long_wall, overlapping = wall("w1", (0, 0), (6, 0)), door("d1", (2, 0), (3, 0), "open")
    result = core.merge_segments(GeometrySet(walls=[long_wall], doors=[overlapping]))
    assert result.geometry.walls == [long_wall]
    assert result.geometry.doors == [overlapping]


def test_two_collinear_touching_doors_are_not_merged() -> None:
    # Only walls merge with walls (data-model.md "Rules by tool").
    first, second = door("d1", (0, 0), (1, 0)), door("d2", (1, 0), (2, 0))
    result = core.merge_segments(GeometrySet(doors=[first, second]))
    assert result.geometry.doors == [first, second]
    assert result.provenance.removed == []


def test_doors_and_lights_pass_through_unchanged() -> None:
    geometry = GeometrySet(
        walls=[wall("w1", (0, 0), (2, 0)), wall("w2", (2, 0), (4, 0))],
        doors=[door("d1", (4, 0), (5, 0), "open")],
        lights=[light("l1", (2, 2))],
    )
    result = core.merge_segments(geometry)
    assert result.geometry.doors == geometry.doors
    assert result.geometry.lights == geometry.lights
    assert Derivation(id="d1", kind="door", sources=["d1"], change="unchanged") in (
        result.provenance.derived
    )
    assert Derivation(id="l1", kind="light", sources=["l1"], change="unchanged") in (
        result.provenance.derived
    )


def test_every_output_item_carries_an_input_identifier_of_the_same_kind() -> None:
    geometry = GeometrySet(
        walls=[wall("w2", (0, 0), (2, 0)), wall("w1", (2, 0), (4, 0)), wall("w3", (0, 5), (1, 9))],
        doors=[door("d1", (4, 0), (5, 0))],
        lights=[light("l1", (2, 2))],
    )
    result = core.merge_segments(geometry)
    assert {w.id for w in result.geometry.walls} <= {w.id for w in geometry.walls}
    assert {d.id for d in result.geometry.doors} == {d.id for d in geometry.doors}
    assert {x.id for x in result.geometry.lights} == {x.id for x in geometry.lights}


# ------------------------------------------------------------- identifiers and order


def test_the_merged_wall_takes_the_smallest_source_identifier() -> None:
    result = merged(wall("w7", (0, 0), (2, 0)), wall("w3", (2, 0), (4, 0)))
    assert [w.id for w in result.geometry.walls] == ["w3"]


def test_smallest_means_compared_as_text() -> None:
    # data-model.md "Identifier rules": "w10" sorts before "w9".
    result = merged(wall("w9", (0, 0), (2, 0)), wall("w10", (2, 0), (4, 0)))
    assert [w.id for w in result.geometry.walls] == ["w10"]


def test_the_smallest_of_three_survives_whichever_pieces_meet_first() -> None:
    result = merged(wall("b", (0, 0), (2, 0)), wall("c", (2, 0), (4, 0)), wall("a", (4, 0), (6, 0)))
    (only,) = result.geometry.walls
    assert only.id == "a"
    assert ends(only) == {(0, 0), (6, 0)}


def test_the_result_does_not_depend_on_input_order() -> None:
    walls = [
        wall("w4", (0, 0), (2, 0)),
        wall("w2", (2.05, 0), (4, 0)),
        wall("w3", (3, 0), (7, 0)),
        wall("w1", (0, 3), (0, 6)),
        wall("w5", (7, 0), (7, 4)),
    ]
    forward = core.merge_segments(GeometrySet(walls=walls))
    backward = core.merge_segments(GeometrySet(walls=walls[::-1]))
    assert forward == backward
    assert [w.id for w in forward.geometry.walls] == ["w1", "w2", "w5"]


def test_geometry_is_listed_by_identifier() -> None:
    # research.md R10.
    geometry = GeometrySet(
        walls=[wall("w2", (0, 0), (1, 5)), wall("w1", (3, 0), (9, 1))],
        doors=[door("d2", (0, 8), (1, 8)), door("d1", (5, 8), (6, 8))],
        lights=[light("l2", (1, 1)), light("l1", (2, 2))],
    )
    result = core.merge_segments(geometry)
    assert [w.id for w in result.geometry.walls] == ["w1", "w2"]
    assert [d.id for d in result.geometry.doors] == ["d1", "d2"]
    assert [x.id for x in result.geometry.lights] == ["l1", "l2"]


def test_merging_twice_equals_merging_once() -> None:
    once = merged(
        wall("w1", (0, 0), (2, 0)),
        wall("w2", (2.05, 0.02), (4, 0.03)),
        wall("w3", (4.1, 0.03), (6, 0.05)),
        wall("w4", (6, 0), (6, 3)),
    )
    twice = core.merge_segments(once.geometry)
    assert twice.geometry == once.geometry
    assert all(d.change == "unchanged" for d in twice.provenance.derived)
    assert twice.provenance.removed == []


def test_a_repeated_call_gives_identical_output() -> None:
    geometry = GeometrySet(
        walls=[wall("w1", (0, 0), (2, 0)), wall("w2", (2.05, 0.01), (4, 0.02))],
        doors=[door("d1", (4, 0), (5, 0))],
    )
    first = core.merge_segments(geometry)
    second = core.merge_segments(geometry)
    assert first.model_dump_json() == second.model_dump_json()


# ------------------------------------------------------------------ provenance (FR-037)


def test_provenance_says_which_walls_each_wall_came_from() -> None:
    # Scenario 12.
    result = merged(
        wall("w2", (0, 0), (2, 0)), wall("w1", (2, 0), (4, 0)), wall("w3", (0, 5), (0, 9))
    )
    assert result.provenance.derived == [
        Derivation(id="w1", kind="wall", sources=["w1", "w2"], change="merged"),
        Derivation(id="w3", kind="wall", sources=["w3"], change="unchanged"),
    ]
    assert result.provenance.removed == [
        Removal(id="w2", kind="wall", reason="merged_into", into="w1")
    ]


def test_provenance_accounts_for_every_input_identifier() -> None:
    geometry = GeometrySet(
        walls=[
            wall("w1", (0, 0), (2, 0)),
            wall("w2", (2, 0), (4, 0)),
            wall("w3", (4, 0), (6, 0)),
            wall("w4", (0, 5), (0, 9)),
        ],
        doors=[door("d1", (6, 0), (7, 0))],
        lights=[light("l1", (1, 1))],
    )
    result = core.merge_segments(geometry)
    sources = [s for d in result.provenance.derived for s in d.sources]
    assert sorted(sources) == ["d1", "l1", "w1", "w2", "w3", "w4"]
    assert [(r.id, r.reason, r.into) for r in result.provenance.removed] == [
        ("w2", "merged_into", "w1"),
        ("w3", "merged_into", "w1"),
    ]
    assert [d.id for d in result.provenance.derived] == ["d1", "l1", "w1", "w4"]


# ------------------------------------------------------------------------ input errors


def test_a_repeated_identifier_is_refused_as_duplicate_id() -> None:
    request = load_request("merge_segments")
    request["geometry"]["doors"] = [
        {"id": request["geometry"]["walls"][0]["id"], "a": {"x": 0, "y": 0}, "b": {"x": 1, "y": 0}}
    ]
    with pytest.raises(ValidationError) as error:
        MergeSegmentsInput.model_validate(request)
    assert [e["type"] for e in error.value.errors()] == ["duplicate_id"]


@pytest.mark.parametrize(
    "change",
    [
        {"gap_tolerance": 0},
        {"gap_tolerance": -0.1},
        {"gap_tolerance": 2.5},
        {"offset_tolerance": 0},
        {"offset_tolerance": 2.5},
        {"angle_tolerance_deg": 0},
        {"angle_tolerance_deg": 16},
        {"gap_tolerance_px": 5},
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
    # No pixel tolerance and no grid are accepted: the tool works in cells only (FR-049).
    with pytest.raises(ValidationError):
        MergeSegmentsInput.model_validate({**load_request("merge_segments"), **change})


def test_geometry_in_pixels_is_refused() -> None:
    request = load_request("merge_segments")
    request["geometry"]["unit"] = "px"
    with pytest.raises(ValidationError):
        MergeSegmentsInput.model_validate(request)


# ----------------------------------------------------------------------- the tool module


def files_in(root: Path) -> list[str]:
    return sorted(str(path.relative_to(root)) for path in root.rglob("*") if path.is_file())


def test_run_merges_with_the_core_function(store_root: Path) -> None:
    request = MergeSegmentsInput(
        geometry=GeometrySet(
            walls=[wall("w1", (0, 0), (2, 0)), wall("w2", (2.3, 0.08), (4, 0.08))]
        ),
        gap_tolerance=0.5,
        offset_tolerance=0.1,
        angle_tolerance_deg=5,
    )
    result = merge_segments.run(request, store_root)
    assert result == core.merge_segments(
        request.geometry, gap_tolerance=0.5, offset_tolerance=0.1, angle_tolerance_deg=5
    )
    assert [w.id for w in result.geometry.walls] == ["w1"]


def test_run_uses_the_default_tolerances(store_root: Path) -> None:
    request = MergeSegmentsInput.model_validate(
        {"geometry": load_request("merge_segments")["geometry"]}
    )
    assert merge_segments.run(request, store_root) == core.merge_segments(request.geometry)


def test_run_stores_nothing_and_repeats_exactly(store_root: Path) -> None:
    request = MergeSegmentsInput.model_validate(load_request("merge_segments"))
    before = files_in(store_root)
    first = merge_segments.run(request, store_root)
    second = merge_segments.run(request, store_root)
    assert first.model_dump_json() == second.model_dump_json()
    assert files_in(store_root) == before
    assert merge_segments.WRITES_TO_STORE is False


def test_example_request_runs(store_root: Path) -> None:
    request = MergeSegmentsInput.model_validate(load_request("merge_segments"))
    result = merge_segments.run(request, store_root)
    assert len(result.geometry.walls) < len(request.geometry.walls)
    assert result.geometry.doors == sorted(request.geometry.doors, key=lambda d: d.id)
    assert any(d.change == "merged" for d in result.provenance.derived)
    assert any(r.reason == "merged_into" for r in result.provenance.removed)


def test_the_description_is_the_catalogue_entry() -> None:
    assert merge_segments.DESCRIPTION == (
        "Combine walls that lie on the same line and overlap or nearly touch into single walls. "
        "Use it after choosing candidates, because one real wall is often detected as several "
        "pieces. Doors and lights pass through unchanged, and a door is never merged into a "
        "wall. Returns the cleaned geometry and, for every item, which input items it came from."
    )
    assert merge_segments.INPUT is MergeSegmentsInput
    assert merge_segments.OUTPUT is MergeSegmentsOutput
