"""The checks of a commit and the three commit actions (task T013; FR-026 to FR-030).

A commit is accepted whole or refused whole: one bad item refuses the batch and nothing is
added. Every refusal carries a reason the model can act on, naming the item and what is
accepted (data-model.md section 5; contracts/model-actions.md "The backend's own actions").
The only call of ``CommittedItems.add_accepted`` in the service is here.

**Looking before committing** (owner's decision, 2026-12-12, after the first real traces
committed walls straight from the first picture). A commit of walls or portals is refused
unless every item of it was drawn over the map as a draft, with ``overlay_geometry``, since
the last commit and in an earlier answer than the commit: only then has the model been shown
the picture. The model still decides everything; it only has to look first. ``DrawnDrafts``
keeps what was drawn; light sources are not held to the rule.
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


type _Ends = tuple[str, frozenset[Point]]
"""What a drawn draft is known by: its kind and its two ends, in either order."""


def _ends(item: Wall | Portal) -> _Ends:
    return (kind_name(item), frozenset((item.a, item.b)))


class DrawnDrafts:
    """The walls and portals drawn over the map as drafts since the last commit.

    A draft is known by its kind and its two ends, in either order, exactly as given: its
    identifier may change between the drawing and the commit, its place may not.
    """

    def __init__(self) -> None:
        self._drawn: dict[_Ends, int] = {}

    def drew(self, step: int, walls: Sequence[Wall], portals: Sequence[Portal]) -> None:
        """Note the drafts of a drawing that succeeded, made in the answer of ``step``."""
        for item in (*walls, *portals):
            self._drawn.setdefault(_ends(item), step)

    def seen_before(self, step: int, item: Wall | Portal) -> bool:
        """True when the item was drawn in an earlier answer than that of ``step``."""
        drawn_at = self._drawn.get(_ends(item))
        return drawn_at is not None and drawn_at < step

    def committed(self) -> None:
        """A commit was accepted: what was drawn before it no longer counts."""
        self._drawn.clear()


def _not_looked_at(batch: Sequence[Item], drawn: DrawnDrafts, step: int) -> "Refused | None":
    """The refusal for the first wall or portal of the batch that was not drawn and looked at."""
    for index, item in enumerate(batch):
        if isinstance(item, LightSource) or drawn.seen_before(step, item):
            continue
        kind = kind_name(item)
        return Refused(
            f"The {_describe(kind, index, item.id)} has not been drawn over the map since "
            "your last commit. Before committing, draw the items you mean to commit as "
            "drafts with overlay_geometry and look at the picture you get back: does each "
            "one lie where the map shows it? Then commit them in a later answer, with the "
            "same points you drew. Nothing was committed.",
            index,
            item.id,
        )
    return None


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
    drawn: DrawnDrafts | None,
    step: int,
) -> Accepted | Refused:
    if not batch:
        return Refused(
            f"The batch has no {_plural(kind)}. Send at least one, with an id and its "
            "points. Nothing was committed."
        )
    if drawn is not None:
        # Before the checks of the items: drawing a draft shows its faults too.
        unseen = _not_looked_at(batch, drawn, step)
        if unseen is not None:
            return unseen
    refusal = check_batch(store, batch, columns, rows, max_committed_items, id_pattern)
    if refusal is not None:
        return refusal
    store.add_accepted(batch)
    if drawn is not None:
        drawn.committed()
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
    *,
    drawn: DrawnDrafts | None = None,
    step: int = 0,
) -> Accepted | Refused:
    """Commit a batch of walls whole, or refuse it whole.

    ``drawn`` is what the model has drawn since its last commit and ``step`` the number of
    the answer that asks for this commit (module docstring); without ``drawn`` only the
    batch itself is checked."""
    return _commit(
        store, batch, columns, rows, max_committed_items, id_pattern, "wall", drawn, step
    )


def commit_portals(
    store: CommittedItems,
    batch: Sequence[Portal],
    columns: int,
    rows: int,
    max_committed_items: int,
    id_pattern: re.Pattern[str] = ITEM_ID_PATTERN,
    *,
    drawn: DrawnDrafts | None = None,
    step: int = 0,
) -> Accepted | Refused:
    """Commit a batch of portals whole, or refuse it whole.

    ``drawn`` is what the model has drawn since its last commit and ``step`` the number of
    the answer that asks for this commit (module docstring); without ``drawn`` only the
    batch itself is checked."""
    return _commit(
        store, batch, columns, rows, max_committed_items, id_pattern, "portal", drawn, step
    )


def commit_lights(
    store: CommittedItems,
    batch: Sequence[LightSource],
    columns: int,
    rows: int,
    max_committed_items: int,
    id_pattern: re.Pattern[str] = ITEM_ID_PATTERN,
    *,
    drawn: DrawnDrafts | None = None,
    step: int = 0,
) -> Accepted | Refused:
    """Commit a batch of light sources whole, or refuse it whole.

    ``drawn`` is what the model has drawn since its last commit and ``step`` the number of
    the answer that asks for this commit (module docstring); without ``drawn`` only the
    batch itself is checked."""
    return _commit(
        store, batch, columns, rows, max_committed_items, id_pattern, "light source", drawn, step
    )
