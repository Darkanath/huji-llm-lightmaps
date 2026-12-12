"""The committed items and the checks of a commit (task T013; data-model.md section 5).

A commit is accepted whole or refused whole (FR-027): every refusal leaves the store as it was.
"""

import ast
import math
from pathlib import Path

import pytest

from tracer.agent.commit import (
    Accepted,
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
