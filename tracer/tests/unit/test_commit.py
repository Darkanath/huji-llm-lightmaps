"""The committed items and the checks of a commit (task T013; data-model.md section 5).

A commit is accepted whole or refused whole (FR-027): every refusal leaves the store as it was.
"""

import ast
import math
from pathlib import Path

import pytest

from tracer.agent.commit import (
    Accepted,
    DrawnDrafts,
    Refused,
    commit_lights,
    commit_portals,
    commit_walls,
)
from tracer.trace.committed import CommittedItems, LightSource, Portal, Wall

COLUMNS = 10
ROWS = 8
LIMIT = 5
SRC = Path(__file__).resolve().parents[2] / "src" / "tracer"


def wall(item_id: str = "w1", a: tuple[float, float] = (0, 0), b: tuple[float, float] = (3, 0)):
    return Wall(item_id, a, b)


def walls(store: CommittedItems, batch: list[Wall], limit: int = LIMIT):
    return commit_walls(store, batch, COLUMNS, ROWS, limit)


def refused(result: Accepted | Refused) -> Refused:
    assert isinstance(result, Refused)
    return result


def test_accepted_batch_is_stored_in_order_and_counted() -> None:
    store = CommittedItems()
    result = walls(store, [wall("w1"), wall("w2", (1, 1), (1, 4))])
    assert isinstance(result, Accepted)
    assert result.count == 2
    assert (result.totals.walls, result.totals.portals, result.totals.lights) == (2, 0, 0)
    assert result.totals.total == 2
    assert [w.id for w in store.walls] == ["w1", "w2"]


def test_totals_count_each_kind_across_commits() -> None:
    store = CommittedItems()
    walls(store, [wall("w1")])
    commit_portals(store, [Portal("p1", (1, 1), (2, 1))], COLUMNS, ROWS, LIMIT)
    result = commit_lights(store, [LightSource("l1", (4.5, 2.5))], COLUMNS, ROWS, LIMIT)
    assert isinstance(result, Accepted)
    assert (result.totals.walls, result.totals.portals, result.totals.lights) == (1, 1, 1)
    assert result.totals.total == 3
    assert [type(i) for i in store.items] == [Wall, Portal, LightSource]


def test_coordinates_are_kept_exactly_as_given() -> None:
    store = CommittedItems()
    walls(store, [wall("w1", (0.1234567, 2.5), (9.999999, 7.0000001))])
    assert store.walls[0].a == (0.1234567, 2.5)
    assert store.walls[0].b == (9.999999, 7.0000001)


def test_points_on_the_edges_of_the_map_are_accepted() -> None:
    store = CommittedItems()
    result = walls(store, [wall("w1", (0, 0), (COLUMNS, ROWS))])
    assert isinstance(result, Accepted)


def test_on_commit_is_called_once_with_the_whole_batch() -> None:
    seen: list[tuple[object, ...]] = []
    store = CommittedItems(on_commit=lambda items: seen.append(tuple(items)))
    batch = [wall("w1"), wall("w2", (1, 1), (2, 2))]
    walls(store, batch)
    assert seen == [tuple(batch)]


def test_on_commit_is_not_called_for_a_refusal() -> None:
    seen: list[object] = []
    store = CommittedItems(on_commit=seen.append)
    walls(store, [wall("bad id")])
    assert seen == []


@pytest.mark.parametrize("bad", ["", "has space", "a/b", "x" * 65, "w1\n", "é"])
def test_malformed_id_is_refused_naming_the_item_and_the_pattern(bad: str) -> None:
    store = CommittedItems()
    result = refused(walls(store, [wall("ok"), wall(bad, (1, 1), (2, 2))]))
    assert result.index == 1
    assert result.item_id == bad
    assert "1 to 64" in result.reason
    assert "letters, digits" in result.reason
    assert "Nothing was committed" in result.reason
    assert not result.limit_reached
    assert store.count == 0


def test_id_repeated_in_the_batch_is_refused() -> None:
    store = CommittedItems()
    result = refused(walls(store, [wall("w1"), wall("w1", (1, 1), (2, 2))]))
    assert result.index == 1
    assert result.item_id == "w1"
    assert "twice in this batch" in result.reason
    assert store.count == 0


def test_id_used_before_by_the_same_kind_is_refused() -> None:
    store = CommittedItems()
    walls(store, [wall("w1")])
    result = refused(walls(store, [wall("w1", (1, 1), (2, 2))]))
    assert "already used" in result.reason
    assert "w1" in result.reason
    assert store.count == 1


def test_id_used_before_by_another_kind_is_refused() -> None:
    store = CommittedItems()
    walls(store, [wall("x1")])
    result = refused(commit_lights(store, [LightSource("x1", (1, 1))], COLUMNS, ROWS, LIMIT))
    assert "already used" in result.reason
    assert "a wall" in result.reason
    assert store.count == 1
    assert not store.lights


@pytest.mark.parametrize("point", [(-0.1, 1), (COLUMNS + 0.1, 1), (1, -1), (1, ROWS + 0.5)])
def test_point_outside_the_map_is_refused_with_the_bounds(point: tuple[float, float]) -> None:
    store = CommittedItems()
    result = refused(walls(store, [wall("w1", (1, 1), point)]))
    assert result.index == 0
    assert result.item_id == "w1"
    assert f"0 and {COLUMNS}" in result.reason
    assert f"0 and {ROWS}" in result.reason
    assert "cells" in result.reason
    assert store.count == 0


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_point_that_is_not_a_finite_number_is_refused(bad: float) -> None:
    store = CommittedItems()
    result = refused(walls(store, [wall("w1", (bad, 1), (2, 2))]))
    assert "finite" in result.reason
    assert store.count == 0


def test_light_outside_the_map_is_refused() -> None:
    store = CommittedItems()
    result = refused(commit_lights(store, [LightSource("l1", (11, 1))], COLUMNS, ROWS, LIMIT))
    assert result.item_id == "l1"
    assert "light source" in result.reason
    assert store.count == 0


def test_wall_with_both_ends_the_same_point_is_refused() -> None:
    store = CommittedItems()
    result = refused(walls(store, [wall("w1", (2, 2), (2, 2))]))
    assert "same point" in result.reason
    assert "wall" in result.reason
    assert store.count == 0


def test_portal_with_both_ends_the_same_point_is_refused_and_never_says_door() -> None:
    store = CommittedItems()
    result = refused(commit_portals(store, [Portal("p1", (2, 2), (2, 2))], COLUMNS, ROWS, LIMIT))
    assert "portal" in result.reason
    assert "door" not in result.reason.lower()
    assert store.count == 0


def test_a_light_has_no_two_ends_so_one_point_is_fine() -> None:
    store = CommittedItems()
    assert isinstance(
        commit_lights(store, [LightSource("l1", (2, 2))], COLUMNS, ROWS, LIMIT), Accepted
    )


def test_empty_batch_is_refused_with_a_reason() -> None:
    store = CommittedItems()
    result = refused(walls(store, []))
    assert "no walls" in result.reason
    assert result.index is None
    assert result.item_id is None
    assert not result.limit_reached


def test_one_bad_item_refuses_the_whole_batch_and_nothing_is_added() -> None:
    store = CommittedItems()
    walls(store, [wall("w0")])
    before = store.items
    result = walls(store, [wall("w1"), wall("w2", (1, 1), (1, 1)), wall("w3")])
    assert isinstance(result, Refused)
    assert result.index == 1
    assert store.items == before
    assert store.count == 1
    # The ids of the refused batch are free again.
    assert isinstance(walls(store, [wall("w1"), wall("w2", (1, 1), (1, 2))]), Accepted)


def test_batch_reaching_the_limit_exactly_is_accepted() -> None:
    store = CommittedItems()
    walls(store, [wall("w1"), wall("w2", (1, 1), (2, 2))])
    result = walls(store, [wall("w3"), wall("w4", (1, 1), (2, 2)), wall("w5", (3, 3), (4, 4))])
    assert isinstance(result, Accepted)
    assert result.totals.total == LIMIT


def test_batch_past_the_limit_is_refused_whole_and_flags_the_limit() -> None:
    store = CommittedItems()
    walls(store, [wall("w1"), wall("w2", (1, 1), (2, 2))])
    batch = [wall(f"n{i}", (0, 0), (1, i + 1)) for i in range(4)]
    result = refused(walls(store, batch))
    assert result.limit_reached
    assert result.index is None
    assert str(LIMIT) in result.reason
    assert store.count == 2


def test_limit_counts_every_kind() -> None:
    store = CommittedItems()
    commit_lights(store, [LightSource(f"l{i}", (1, 1)) for i in range(LIMIT)], COLUMNS, ROWS, LIMIT)
    result = refused(walls(store, [wall("w1")]))
    assert result.limit_reached


def test_a_bad_item_is_reported_before_the_limit() -> None:
    store = CommittedItems()
    batch = [wall(f"n{i}", (0, 0), (1, i + 1)) for i in range(LIMIT)]
    batch.append(wall("bad id"))
    result = refused(walls(store, batch))
    assert not result.limit_reached
    assert result.item_id == "bad id"


def test_the_adding_method_has_exactly_one_caller_in_src() -> None:
    callers: list[str] = []
    for path in sorted(SRC.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == CommittedItems.add_accepted.__name__
            ):
                callers.append(path.relative_to(SRC).as_posix())
    assert callers == ["agent/commit.py"]


# --- looking before committing (owner's decision, 2026-12-12) ---------------------------------
#
# A commit of walls or portals is refused unless, since the last commit, the model has drawn
# the items being committed over the map as drafts, in an earlier answer than the commit.


def portal(item_id: str = "p1", a: tuple[float, float] = (1, 0), b: tuple[float, float] = (2, 0)):
    return Portal(item_id, a, b)


def looked_walls(
    store: CommittedItems, batch: list[Wall], drawn: DrawnDrafts, step: int
) -> Accepted | Refused:
    return commit_walls(store, batch, COLUMNS, ROWS, LIMIT, drawn=drawn, step=step)


def test_walls_drawn_in_an_earlier_answer_are_committed() -> None:
    store, drawn = CommittedItems(), DrawnDrafts()
    drawn.drew(2, [wall("draft-a"), wall("draft-b", (3, 0), (3, 2))], [])

    result = looked_walls(store, [wall("w1"), wall("w2", (3, 0), (3, 2))], drawn, step=3)

    assert isinstance(result, Accepted)
    assert [item.id for item in store.walls] == ["w1", "w2"]


def test_walls_never_drawn_are_refused_and_told_to_draw_and_look_first() -> None:
    store, drawn = CommittedItems(), DrawnDrafts()
    drawn.drew(2, [wall("w1")], [])

    result = refused(looked_walls(store, [wall("w1"), wall("w2", (3, 0), (3, 2))], drawn, step=3))

    assert (result.index, result.item_id) == (1, "w2")
    assert "overlay_geometry" in result.reason
    assert "look" in result.reason
    assert "Nothing was committed" in result.reason
    assert not result.limit_reached
    assert store.count == 0


def test_drafts_drawn_in_the_same_answer_as_the_commit_were_not_looked_at() -> None:
    store, drawn = CommittedItems(), DrawnDrafts()
    drawn.drew(3, [wall("w1")], [])

    result = refused(looked_walls(store, [wall("w1")], drawn, step=3))

    assert result.item_id == "w1"
    assert "later answer" in result.reason
    assert store.count == 0


def test_a_wall_drawn_from_its_other_end_is_the_same_wall() -> None:
    store, drawn = CommittedItems(), DrawnDrafts()
    drawn.drew(1, [wall("draft", (3, 0), (0, 0))], [])

    assert isinstance(looked_walls(store, [wall("w1", (0, 0), (3, 0))], drawn, step=2), Accepted)


def test_a_wall_that_was_moved_after_it_was_drawn_was_not_drawn() -> None:
    store, drawn = CommittedItems(), DrawnDrafts()
    drawn.drew(1, [wall("w1", (0, 0), (3, 0))], [])

    assert refused(looked_walls(store, [wall("w1", (0, 0), (3.1, 0))], drawn, step=2))


def test_a_draft_wall_does_not_stand_for_a_portal_nor_a_draft_portal_for_a_wall() -> None:
    store, drawn = CommittedItems(), DrawnDrafts()
    drawn.drew(1, [wall("w1", (1, 0), (2, 0))], [portal("p1", (4, 0), (5, 0))])

    as_portal = commit_portals(
        store, [portal("p2", (1, 0), (2, 0))], COLUMNS, ROWS, LIMIT, drawn=drawn, step=2
    )
    as_wall = looked_walls(store, [wall("w2", (4, 0), (5, 0))], drawn, step=2)

    assert refused(as_portal).item_id == "p2"
    assert refused(as_wall).item_id == "w2"


def test_portals_drawn_in_an_earlier_answer_are_committed() -> None:
    store, drawn = CommittedItems(), DrawnDrafts()
    drawn.drew(1, [], [portal("p1")])

    result = commit_portals(store, [portal("p1")], COLUMNS, ROWS, LIMIT, drawn=drawn, step=2)

    assert isinstance(result, Accepted)


def test_what_was_drawn_before_the_last_commit_no_longer_counts() -> None:
    store, drawn = CommittedItems(), DrawnDrafts()
    drawn.drew(1, [wall("w1"), wall("w2", (3, 0), (3, 2))], [])
    assert isinstance(looked_walls(store, [wall("w1")], drawn, step=2), Accepted)

    result = refused(looked_walls(store, [wall("w2", (3, 0), (3, 2))], drawn, step=3))

    assert result.item_id == "w2"
    assert [item.id for item in store.walls] == ["w1"]


def test_a_commit_of_light_sources_is_a_commit_too_and_needs_no_drawing() -> None:
    store, drawn = CommittedItems(), DrawnDrafts()
    drawn.drew(1, [wall("w1")], [])

    lights = commit_lights(
        store, [LightSource("l1", (1, 1))], COLUMNS, ROWS, LIMIT, drawn=drawn, step=2
    )

    assert isinstance(lights, Accepted)
    assert refused(looked_walls(store, [wall("w1")], drawn, step=3)).item_id == "w1"


def test_a_refused_commit_leaves_what_was_drawn_as_it_was() -> None:
    store, drawn = CommittedItems(), DrawnDrafts()
    drawn.drew(1, [wall("w1"), wall("w2", (3, 0), (3, 2))], [])
    refused(looked_walls(store, [wall("w1"), wall("w3", (5, 5), (6, 5))], drawn, step=2))

    result = looked_walls(store, [wall("w1"), wall("w2", (3, 0), (3, 2))], drawn, step=3)

    assert isinstance(result, Accepted)


def test_an_empty_batch_is_refused_as_empty_before_anything_else() -> None:
    result = refused(looked_walls(CommittedItems(), [], DrawnDrafts(), step=2))

    assert "no walls" in result.reason


def test_a_wall_not_drawn_is_reported_before_a_fault_of_an_item() -> None:
    """Drawing shows the faults too, so the model is sent to draw first."""
    store, drawn = CommittedItems(), DrawnDrafts()

    result = refused(looked_walls(store, [wall("w1", (0, 0), (99, 0))], drawn, step=2))

    assert "overlay_geometry" in result.reason


def test_a_drawn_wall_with_a_fault_is_still_refused_for_the_fault() -> None:
    store, drawn = CommittedItems(), DrawnDrafts()
    drawn.drew(1, [wall("w1", (0, 0), (99, 0))], [])

    result = refused(looked_walls(store, [wall("w1", (0, 0), (99, 0))], drawn, step=2))

    assert "outside the map" in result.reason


def test_without_a_record_of_what_was_drawn_the_rule_is_not_applied() -> None:
    """The checks of a batch alone, as the earlier tests of this file use them."""
    assert isinstance(walls(CommittedItems(), [wall("w1")]), Accepted)
