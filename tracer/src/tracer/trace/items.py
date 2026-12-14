"""The items on the map of a trace of the team (orchestrated trace, task T021; its
data-model.md section 3; research R7).

Where the single agent's ``CommittedItems`` only grows, an item here has a state and can
still be changed, removed, opened (a wall) and accepted. ``MapItems`` has five operations
that change it, and nothing else does:

| Operation | Event |
|-----------|-------|
| ``place`` | one placed event per item, ``state: provisional`` |
| ``change`` | one ``items_changed`` |
| ``remove`` | one ``items_removed`` |
| ``open_wall`` | one ``wall_opened`` |
| ``accept`` | one ``items_accepted``; none when no item is named |

Each changes the store whole or not at all, appends one history entry per item and emits its
event. Each is called by an action handler of the team **after** the checks and the
permission of the team's actions contract; a test scans the source for any other caller.
The store does not judge what a model asked for. It guards against being given something
that was not checked (``ValueError``, a fault of the caller), and it holds the one limit that
is about the map itself: the most items on it (``MostItemsReached``).

A point is an ``(x, y)`` tuple of floats in grid cells of the whole map, kept exactly as the
model gave it or as the cut of an opening computed it. The export and the counts read the
store through ``walls``, ``portals`` and ``lights``, as they read the committed items.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Literal

from tracer.team.actor import Actor
from tracer.trace.committed import Point
from tracer.trace.events import EventQueue, ItemKind, ItemState, Points

type HistoryKind = Literal["placed", "changed", "removed", "opened", "cut", "accepted"]
"""What happened to an item. ``opened`` is the wall that left; ``cut`` begins the history of a
piece it left behind."""


class MostItemsReached(Exception):
    """The operation would put more items on the map than a trace may hold. Nothing changed."""


@dataclass(frozen=True, slots=True)
class Doer:
    """Who carries out an operation: the actor, the step of its conversation, and the text
    the user reads (the ``by`` of the contract's events)."""

    actor: Actor
    step: int
    by: str


@dataclass(frozen=True, slots=True)
class HistoryEntry:
    """One thing that happened to an item."""

    what: HistoryKind
    step: int
    agent: str
    tile: int | None
    round: int | None
    reason: str | None
    """The model's reason; none where the action carries none (a placement, an acceptance)."""


type OperationKind = Literal["placed", "changed", "removed", "opened", "accepted"]


@dataclass(frozen=True, slots=True)
class Operation:
    """One of the five operations as it was carried out: for the trace record."""

    what: OperationKind
    doer: Doer
    reason: str | None
    """The model's reason; none for a placement and an acceptance."""
    items: tuple["Item", ...]
    """The items as the operation left them: placed, as changed, accepted; as they were when
    removed; for an opened wall its pieces and then its portal."""
    before: tuple["Item", ...] = ()
    """The items as they were before a change; the wall that was opened."""


@dataclass(frozen=True, slots=True)
class NewItem:
    """An item to place: two points for a wall or a portal, one for a light source."""

    id: str
    kind: ItemKind
    points: Points


@dataclass(frozen=True, slots=True)
class Piece:
    """A piece an opening leaves of a wall, or the portal put in the opening."""

    id: str
    a: Point
    b: Point


@dataclass(frozen=True, slots=True)
class Item:
    """An item on the map, or one that left it."""

    id: str
    """Unique in the trace; never reused, also after a removal."""
    kind: ItemKind
    points: Points
    state: ItemState
    tile: int | None
    """The tile whose role placed it; none when the final check did. A piece keeps its
    wall's."""
    placed_by: str
    """The agent that placed it. A piece keeps its wall's."""
    history: tuple[HistoryEntry, ...]

    @property
    def a(self) -> Point:
        """The first end of a wall or a portal."""
        return self._end(0)

    @property
    def b(self) -> Point:
        """The second end of a wall or a portal."""
        return self._end(1)

    @property
    def position(self) -> Point:
        """Where a light source is."""
        if self.kind != "light":
            raise AttributeError(f"the {self.kind} {self.id!r} has two ends, not a position")
        return self.points[0]

    def _end(self, index: int) -> Point:
        if self.kind == "light":
            raise AttributeError(f"the light source {self.id!r} has a position, not two ends")
        return self.points[index]


def _points_of(kind: ItemKind) -> int:
    return 1 if kind == "light" else 2


def _named_once(ids: Sequence[str]) -> None:
    seen = set[str]()
    for item_id in ids:
        if item_id in seen:
            raise ValueError(f"the item {item_id!r} is named twice")
        seen.add(item_id)


class MapItems:
    """The items on the map, in the order placed, and every identifier a trace has used."""

    def __init__(self, events: EventQueue, *, max_items: int) -> None:
        self._events = events
        self._max_items = max_items
        self._items: list[Item] = []
        self._gone: list[Item] = []
        self._used: set[str] = set()
        self._peak = 0
        self._done: list[Operation] = []

    # --- reading ------------------------------------------------------------------------------

    @property
    def items(self) -> tuple[Item, ...]:
        """Every item on the map, of every kind and state, in the order placed. The pieces of
        an opened wall and its portal stand where the wall stood."""
        return tuple(self._items)

    @property
    def walls(self) -> tuple[Item, ...]:
        return tuple(item for item in self._items if item.kind == "wall")

    @property
    def portals(self) -> tuple[Item, ...]:
        return tuple(item for item in self._items if item.kind == "portal")

    @property
    def lights(self) -> tuple[Item, ...]:
        return tuple(item for item in self._items if item.kind == "light")

    @property
    def provisional(self) -> tuple[Item, ...]:
        """The items that can still change."""
        return tuple(item for item in self._items if item.state == "provisional")

    def provisional_of_tile(self, tile: int) -> tuple[Item, ...]:
        """The provisional items placed by a role working on this tile."""
        return tuple(item for item in self.provisional if item.tile == tile)

    @property
    def gone(self) -> tuple[Item, ...]:
        """The items that left the map (removed, or a wall that was opened), in that order,
        each with its whole history: for the record."""
        return tuple(self._gone)

    @property
    def count(self) -> int:
        """How many items are on the map."""
        return len(self._items)

    @property
    def peak(self) -> int:
        """The most items that were on the map at once."""
        return self._peak

    @property
    def operations(self) -> tuple[Operation, ...]:
        """Every operation that changed the map, in the order done: for the record."""
        return tuple(self._done)

    def item_with_id(self, item_id: str) -> Item | None:
        """The item on the map with this identifier, or None."""
        return next((item for item in self._items if item.id == item_id), None)

    def id_used(self, item_id: str) -> bool:
        """Whether an item of this trace has, or ever had, this identifier."""
        return item_id in self._used

    # --- the five operations ------------------------------------------------------------------

    def place(self, batch: Sequence[NewItem], doer: Doer) -> None:
        """Put the items on the map, provisional, of the doer's tile."""
        if not batch:
            raise ValueError("an empty placement")
        _named_once([new.id for new in batch])
        for new in batch:
            self._free(new.id)
            if len(new.points) != _points_of(new.kind):
                raise ValueError(
                    f"the {new.kind} {new.id!r} is given {len(new.points)} point(s), "
                    f"not {_points_of(new.kind)}"
                )
        self._room_for(len(batch))
        entry = self._entry("placed", doer, None)
        placed = [
            Item(
                new.id,
                new.kind,
                new.points,
                "provisional",
                doer.actor.tile,
                doer.actor.agent,
                (entry,),
            )
            for new in batch
        ]
        self._items.extend(placed)
        self._used.update(item.id for item in placed)
        self._count()
        self._done.append(Operation("placed", doer, None, tuple(placed)))
        for item in placed:
            self._events.emit_placed(item.kind, item.id, item.points, item.state)

    def change(self, batch: Sequence[tuple[str, Points]], reason: str, doer: Doer) -> None:
        """Move the named items to the given points. Kind, state and origin stay."""
        if not batch:
            raise ValueError("an empty change")
        _named_once([item_id for item_id, _ in batch])
        held = [self._held(item_id) for item_id, _ in batch]
        for item, (_, points) in zip(held, batch, strict=True):
            if len(points) != _points_of(item.kind):
                raise ValueError(
                    f"the {item.kind} {item.id!r} is given {len(points)} point(s), "
                    f"not {_points_of(item.kind)}"
                )
        entry = self._entry("changed", doer, reason)
        moved = [
            replace(item, points=points, history=(*item.history, entry))
            for item, (_, points) in zip(held, batch, strict=True)
        ]
        for item, now in zip(held, moved, strict=True):
            self._replace(item, now)
        self._done.append(Operation("changed", doer, reason, tuple(moved), tuple(held)))
        self._events.emit_items_changed(batch, doer.by, reason)

    def remove(self, ids: Sequence[str], reason: str, doer: Doer) -> None:
        """Take the named items off the map. Their identifiers stay used."""
        if not ids:
            raise ValueError("an empty removal")
        _named_once(ids)
        held = [self._held(item_id) for item_id in ids]
        entry = self._entry("removed", doer, reason)
        for item in held:
            self._items.remove(item)
            self._gone.append(replace(item, history=(*item.history, entry)))
        self._done.append(Operation("removed", doer, reason, tuple(held)))
        self._events.emit_items_removed(ids, doer.by, reason)

    def open_wall(
        self, wall_id: str, pieces: Sequence[Piece], portal: Piece, reason: str, doer: Doer
    ) -> None:
        """Replace a wall by the pieces an opening leaves of it and the portal in the opening,
        which stand where the wall stood. The pieces keep the wall's state, tile and origin;
        the portal is provisional and the doer's."""
        wall = self._held(wall_id)
        if wall.kind != "wall":
            raise ValueError(f"the {wall.kind} {wall_id!r} is not a wall")
        if len(pieces) > 2:
            raise ValueError(f"an opening leaves at most two pieces, not {len(pieces)} pieces")
        new_ids = [*(piece.id for piece in pieces), portal.id]
        _named_once(new_ids)
        for item_id in new_ids:
            self._free(item_id)
        self._room_for(len(new_ids) - 1)
        cut = self._entry("cut", doer, reason)
        arriving = [
            Item(
                piece.id, "wall", (piece.a, piece.b), wall.state, wall.tile, wall.placed_by, (cut,)
            )
            for piece in pieces
        ]
        arriving.append(
            Item(
                portal.id,
                "portal",
                (portal.a, portal.b),
                "provisional",
                doer.actor.tile,
                doer.actor.agent,
                (self._entry("placed", doer, reason),),
            )
        )
        place = self._items.index(wall)
        self._items[place : place + 1] = arriving
        self._gone.append(
            replace(wall, history=(*wall.history, self._entry("opened", doer, reason)))
        )
        self._used.update(new_ids)
        self._count()
        self._done.append(Operation("opened", doer, reason, tuple(arriving), (wall,)))
        self._events.emit_wall_opened(
            wall_id,
            [(piece.id, piece.a, piece.b, wall.state) for piece in pieces],
            (portal.id, portal.a, portal.b, "provisional"),
            doer.by,
            reason,
        )

    def accept(self, ids: Iterable[str], doer: Doer) -> None:
        """Make the named provisional items accepted. With no item named, nothing happens."""
        named = list(ids)
        if not named:
            return
        _named_once(named)
        held = [self._held(item_id) for item_id in named]
        for item in held:
            if item.state == "accepted":
                raise ValueError(f"the item {item.id!r} is already accepted")
        entry = self._entry("accepted", doer, None)
        taken = [replace(item, state="accepted", history=(*item.history, entry)) for item in held]
        for item, now in zip(held, taken, strict=True):
            self._replace(item, now)
        self._done.append(Operation("accepted", doer, None, tuple(taken)))
        self._events.emit_items_accepted(named)

    # --- inside -------------------------------------------------------------------------------

    @staticmethod
    def _entry(what: HistoryKind, doer: Doer, reason: str | None) -> HistoryEntry:
        actor = doer.actor
        return HistoryEntry(what, doer.step, actor.agent, actor.tile, actor.round, reason)

    def _held(self, item_id: str) -> Item:
        item = self.item_with_id(item_id)
        if item is None:
            raise ValueError(f"no item {item_id!r} is on the map")
        return item

    def _free(self, item_id: str) -> None:
        if item_id in self._used:
            raise ValueError(f"the identifier {item_id!r} was already used in this trace")

    def _room_for(self, more: int) -> None:
        if len(self._items) + more > self._max_items:
            raise MostItemsReached

    def _replace(self, old: Item, new: Item) -> None:
        self._items[self._items.index(old)] = new

    def _count(self) -> None:
        self._peak = max(self._peak, len(self._items))
