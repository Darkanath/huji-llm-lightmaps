"""The checks of a commit and the three commit actions (task T013; FR-026 to FR-030).

A commit is accepted whole or refused whole: one bad item refuses the batch and nothing is
added. Every refusal carries a reason the model can act on, naming the item and what is
accepted (data-model.md section 5; contracts/model-actions.md "The backend's own actions").
The only call of ``CommittedItems.add_accepted`` in the service is here.
"""

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass

from tracer.fixed import ITEM_ID_PATTERN
from tracer.trace.committed import (
    CommittedItems,
    Item,
    LightSource,
    Point,
    Portal,
    Wall,
    kind_name,
)


@dataclass(frozen=True, slots=True)
class Totals:
    """How many items are committed so far, per kind and together."""

    walls: int
    portals: int
    lights: int

    @property
    def total(self) -> int:
        """All kinds together."""
        return self.walls + self.portals + self.lights


@dataclass(frozen=True, slots=True)
class Accepted:
    """The batch was committed: how many items, and the totals so far."""

    count: int
    totals: Totals


@dataclass(frozen=True, slots=True)
class Refused:
    """The batch was refused and nothing was committed.

    ``reason`` is written for the model. ``index`` (from 0) and ``item_id`` name the offending
    item; both are None when the batch as a whole is at fault (empty, or past the limit).
    ``limit_reached`` is set when ``max_committed_items`` would be exceeded: the trace then ends
    as failed (the ending is not decided here).
    """

    reason: str
    index: int | None = None
    item_id: str | None = None
    limit_reached: bool = False


def _plural(kind: str) -> str:
    return kind + "s"


def _describe(kind: str, index: int, item_id: str) -> str:
    return f"{kind} number {index + 1} (id {item_id!r})"


def _refuse(kind: str, index: int, item: Item, problem: str) -> Refused:
    text = (
        f"The {_describe(kind, index, item.id)} {problem} "
        "Nothing was committed: fix it and send the whole batch again."
    )
    return Refused(text, index, item.id)


def _points(item: Item) -> tuple[Point, ...]:
    if isinstance(item, LightSource):
        return (item.position,)
    return (item.a, item.b)


def check_batch(
    store: CommittedItems,
    batch: Sequence[Item],
    columns: int,
    rows: int,
    max_committed_items: int,
    id_pattern: re.Pattern[str] = ITEM_ID_PATTERN,
) -> Refused | None:
    """Return why the batch is refused, or None when it can be committed whole.

    Checks run item by item, in the order of the batch: identifier (malformed, repeated in the
    batch, used before by an item of any kind), points (finite and inside the map), then two
    different ends for a wall or portal. The limit comes last, so a mistake the model can
    fix is reported before the limit ends the trace. An empty batch is refused.
    """
    if not batch:
        return Refused(
            "The batch has no items. Send at least one, for example one wall with an id, "
            "point a and point b. Nothing was committed."
        )
    seen: set[str] = set()
    for index, item in enumerate(batch):
        kind = kind_name(item)
        if id_pattern.fullmatch(item.id) is None:
            return _refuse(
                kind,
                index,
                item,
                "has an identifier that is not accepted: use 1 to 64 letters, digits, "
                "underscores, dots, colons or hyphens (no spaces).",
            )
        if item.id in seen:
            return _refuse(
                kind,
                index,
                item,
                "uses an identifier that appears twice in this batch: give each item its own.",
            )
        seen.add(item.id)
        earlier = store.item_with_id(item.id)
        if earlier is not None:
            return _refuse(
                kind,
                index,
                item,
                f"uses an identifier that is already used in this trace by a "
                f"{kind_name(earlier)}: give each item its own, across walls, portals and "
                "light sources.",
            )
        for x, y in _points(item):
            if not (math.isfinite(x) and math.isfinite(y)):
                return _refuse(kind, index, item, "has a coordinate that is not a finite number.")
            if not (0 <= x <= columns and 0 <= y <= rows):
                return _refuse(
                    kind,
                    index,
                    item,
                    f"has the point ({x}, {y}) outside the map: x must be between 0 and "
                    f"{columns} and y between 0 and {rows}, in grid cells from the top-left "
                    "corner.",
                )
        if not isinstance(item, LightSource) and item.a == item.b:
            return _refuse(
                kind,
                index,
                item,
                f"has both ends at the same point ({item.a[0]}, {item.a[1]}): a {kind} needs "
                "two different points.",
            )
    if store.count + len(batch) > max_committed_items:
        return Refused(
            f"Committing these {len(batch)} items would take the trace past the "
            f"{max_committed_items} items allowed ({store.count} are committed). Nothing was "
            "committed.",
            limit_reached=True,
        )
    return None


def _commit(
    store: CommittedItems,
    batch: Sequence[Item],
    columns: int,
    rows: int,
    max_committed_items: int,
    id_pattern: re.Pattern[str],
    kind: str,
) -> Accepted | Refused:
    refusal = check_batch(store, batch, columns, rows, max_committed_items, id_pattern)
    if refusal is not None:
        if not batch:
            return Refused(
                f"The batch has no {_plural(kind)}. Send at least one, with an id and its "
                "points. Nothing was committed."
            )
        return refusal
    store.add_accepted(batch)
    return Accepted(
        len(batch),
        Totals(len(store.walls), len(store.portals), len(store.lights)),
    )


def commit_walls(
    store: CommittedItems,
    batch: Sequence[Wall],
    columns: int,
    rows: int,
    max_committed_items: int,
    id_pattern: re.Pattern[str] = ITEM_ID_PATTERN,
) -> Accepted | Refused:
    """Commit a batch of walls whole, or refuse it whole."""
    return _commit(store, batch, columns, rows, max_committed_items, id_pattern, "wall")


def commit_portals(
    store: CommittedItems,
    batch: Sequence[Portal],
    columns: int,
    rows: int,
    max_committed_items: int,
    id_pattern: re.Pattern[str] = ITEM_ID_PATTERN,
) -> Accepted | Refused:
    """Commit a batch of portals whole, or refuse it whole."""
    return _commit(store, batch, columns, rows, max_committed_items, id_pattern, "portal")


def commit_lights(
    store: CommittedItems,
    batch: Sequence[LightSource],
    columns: int,
    rows: int,
    max_committed_items: int,
    id_pattern: re.Pattern[str] = ITEM_ID_PATTERN,
) -> Accepted | Refused:
    """Commit a batch of light sources whole, or refuse it whole."""
    return _commit(store, batch, columns, rows, max_committed_items, id_pattern, "light source")
