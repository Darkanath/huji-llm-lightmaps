"""The committed items of one trace: walls, portals and light sources (task T013).

Defined by data-model.md section 5 ("Committed item") and plan.md ("Drafts never reach the
screen or the export"). The screen and the export see an item only if it is here, and the one
method that puts items here, ``CommittedItems.add_accepted``, is called only by
``agent/commit.py`` after the checks of FR-027. In the finished service it is the ``on_commit``
hook, given when the store is made, that turns the batch into events on the queue.

A point is an ``(x, y)`` tuple of floats, in grid cells from the top-left corner of the working
image (x to the right, y down). Coordinates are kept exactly as the model gave them.
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol

type Point = tuple[float, float]
"""A position in grid cells: ``(x, y)``."""


@dataclass(frozen=True, slots=True)
class Wall:
    """A wall between two points; becomes the contract's ``wall_placed``."""

    id: str
    a: Point
    b: Point


@dataclass(frozen=True, slots=True)
class Portal:
    """A portal between two points; becomes the contract's ``portal_placed``."""

    id: str
    a: Point
    b: Point


@dataclass(frozen=True, slots=True)
class LightSource:
    """A light source at one point; becomes the contract's ``light_placed``."""

    id: str
    position: Point


type Item = Wall | Portal | LightSource

KIND_NAMES: dict[type, str] = {Wall: "wall", Portal: "portal", LightSource: "light source"}
"""The word for each kind in the texts the model reads ("portal", never "door")."""


def kind_name(item: Item) -> str:
    """The word for the item's kind."""
    return KIND_NAMES[type(item)]


class _Ends(Protocol):
    @property
    def id(self) -> str: ...
    @property
    def a(self) -> Point: ...
    @property
    def b(self) -> Point: ...


class _Position(Protocol):
    @property
    def id(self) -> str: ...
    @property
    def position(self) -> Point: ...


class ItemsOnTheMap(Protocol):
    """What the export and the counts read of whatever holds the items on the map: the single
    agent's ``CommittedItems`` or the team's ``tracer.trace.items.MapItems``."""

    @property
    def count(self) -> int: ...
    @property
    def walls(self) -> Sequence[_Ends]: ...
    @property
    def portals(self) -> Sequence[_Ends]: ...
    @property
    def lights(self) -> Sequence[_Position]: ...
    def item_with_id(self, item_id: str) -> object | None: ...


class CommittedItems:
    """The items committed so far, in commit order, and the identifiers they use."""

    def __init__(self, on_commit: Callable[[tuple[Item, ...]], None] | None = None) -> None:
        self._items: list[Item] = []
        self._ids: dict[str, Item] = {}
        self._on_commit = on_commit

    @property
    def items(self) -> tuple[Item, ...]:
        """Every item, of every kind, in commit order."""
        return tuple(self._items)

    @property
    def walls(self) -> tuple[Wall, ...]:
        """The walls, in commit order."""
        return tuple(i for i in self._items if isinstance(i, Wall))

    @property
    def portals(self) -> tuple[Portal, ...]:
        """The portals, in commit order."""
        return tuple(i for i in self._items if isinstance(i, Portal))

    @property
    def lights(self) -> tuple[LightSource, ...]:
        """The light sources, in commit order."""
        return tuple(i for i in self._items if isinstance(i, LightSource))

    @property
    def count(self) -> int:
        """How many items of every kind."""
        return len(self._items)

    def item_with_id(self, item_id: str) -> Item | None:
        """The item that uses this identifier, whatever its kind, or None."""
        return self._ids.get(item_id)

    def add_accepted(self, batch: Iterable[Item]) -> None:
        """Append a batch the checks of ``agent/commit.py`` accepted, whole.

        Only ``agent/commit.py`` calls this (a test scans the source for it). It does not check:
        a batch that was not checked must not come here. It then calls ``on_commit`` once
        with the whole batch.
        """
        added = tuple(batch)
        for item in added:
            self._items.append(item)
            self._ids[item.id] = item
        if self._on_commit is not None and added:
            self._on_commit(added)
