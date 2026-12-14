"""The checks of a placement and of a change (orchestrated trace, task T023; the team's
actions contract, "Checks"; spec FR-030).

A placement or change is refused whole when an identifier is malformed, repeated, reserved or
in use by another item; when a point lies outside the working image; when a wall's or
portal's two ends are the same point; or, for a role on a tile, when a point lies outside the
tile. The first fault found refuses the batch, and names the item and the cause for the
model. Nothing is repaired: a point is never moved, an identifier never changed.

Pure functions. Whether the actor may touch an item at all is ``tracer.team.permissions``;
an opening is ``tracer.team.opening``.
"""

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

from tracer.fixed import CANDIDATE_ID_PATTERN, ITEM_ID_PATTERN
from tracer.trace.events import ItemKind, Points
from tracer.trace.items import NewItem

_WORD: Final[dict[ItemKind, str]] = {"wall": "wall", "portal": "portal", "light": "light source"}


@dataclass(frozen=True, slots=True)
class Bounds:
    """A rectangle in cells of the whole map: the working image, or a tile. Its edges are
    inside it."""

    x: float
    y: float
    width: float
    height: float

    def holds(self, point: tuple[float, float]) -> bool:
        return (
            self.x <= point[0] <= self.x + self.width and self.y <= point[1] <= self.y + self.height
        )


@dataclass(frozen=True, slots=True)
class Refusal:
    """Why a batch was refused. ``index`` (from 0) and ``item_id`` name the item at fault;
    both are None when the batch as a whole is."""

    cause: str
    """What was wrong, as a sentence that begins with the item."""
    index: int | None = None
    item_id: str | None = None

    def text(self, done: str) -> str:
        """The refusal as the model reads it; ``done`` is what did not happen ("placed")."""
        return f"{self.cause} Nothing was {done}."


def _plain(number: float) -> str:
    return str(int(number)) if float(number).is_integer() else str(number)


def _described(kind: ItemKind, index: int, item_id: str) -> str:
    return f"The {_WORD[kind]} {item_id!r} (item {index + 1})"


def _identifier(
    kind: ItemKind, index: int, item_id: str, seen: set[str], in_use: Callable[[str], bool]
) -> Refusal | None:
    described = _described(kind, index, item_id)

    def refuse(cause: str) -> Refusal:
        return Refusal(f"{described} {cause}", index, item_id)

    if ITEM_ID_PATTERN.fullmatch(item_id) is None:
        return refuse(
            "has an identifier that is not accepted: use 1 to 64 letters, digits, "
            "underscores, dots, colons or hyphens (no spaces)."
        )
    if CANDIDATE_ID_PATTERN.fullmatch(item_id) is not None:
        return refuse(
            "has an identifier that is reserved for candidate lines (c and digits): give it "
            "another, for example one that begins with the tile's number."
        )
    if item_id in seen:
        return refuse("is named more than once in this action: give each item its own.")
    if in_use(item_id):
        return refuse(
            "uses an identifier that was already used in this trace: an identifier is never "
            "used again, also after its item was removed."
        )
    return None


def _points(
    kind: ItemKind, index: int, item_id: str, points: Points, image: Bounds, tile: Bounds | None
) -> Refusal | None:
    described = _described(kind, index, item_id)

    def refuse(cause: str) -> Refusal:
        return Refusal(f"{described} {cause}", index, item_id)

    for x, y in points:
        if not (math.isfinite(x) and math.isfinite(y)):
            return refuse("has a coordinate that is not a finite number.")
        if not image.holds((x, y)):
            return refuse(
                f"has the point ({x}, {y}) outside the map: x must be between "
                f"{_plain(image.x)} and {_plain(image.x + image.width)} and y between "
                f"{_plain(image.y)} and {_plain(image.y + image.height)}, in grid cells from "
                "the top-left corner."
            )
        if tile is not None and not tile.holds((x, y)):
            return refuse(
                f"has the point ({x}, {y}) outside this tile, which covers x from "
                f"{_plain(tile.x)} to {_plain(tile.x + tile.width)} and y from "
                f"{_plain(tile.y)} to {_plain(tile.y + tile.height)}: what lies beyond it "
                "belongs to another tile."
            )
    if kind != "light" and points[0] == points[1]:
        return refuse(
            f"has both ends at the same point ({points[0][0]}, {points[0][1]}): a "
            f"{_WORD[kind]} needs two different points."
        )
    return None


def check_new_identifier(
    kind: ItemKind, item_id: str, in_use: Callable[[str], bool]
) -> Refusal | None:
    """The fault of the identifier of one new item, or None: malformed, reserved or in use."""
    return _identifier(kind, 0, item_id, set(), in_use)


def check_placement(
    batch: Sequence[NewItem],
    *,
    in_use: Callable[[str], bool],
    image: Bounds,
    tile: Bounds | None,
) -> Refusal | None:
    """The first fault of a placement, or None. ``in_use`` says whether an identifier was
    ever used in the trace; ``tile`` is the tile of a role working on one, and None for the
    final check, which places anywhere on the image."""
    if not batch:
        return Refusal("The action names no item: give at least one.")
    seen = set[str]()
    for index, item in enumerate(batch):
        fault = _identifier(item.kind, index, item.id, seen, in_use) or _points(
            item.kind, index, item.id, item.points, image, tile
        )
        if fault is not None:
            return fault
        seen.add(item.id)
    return None


def check_change(
    batch: Sequence[tuple[str, Points]],
    *,
    kind_of: Callable[[str], ItemKind | None],
    image: Bounds,
    tile: Bounds | None,
) -> Refusal | None:
    """The first fault of a change, or None. ``kind_of`` gives the kind of the item on the
    map with an identifier, or None when there is no such item."""
    if not batch:
        return Refusal("The action names no item: give at least one.")
    seen = set[str]()
    for index, (item_id, points) in enumerate(batch):
        kind = kind_of(item_id)
        if kind is None:
            return Refusal(
                f"There is no item {item_id!r} on the map (item {index + 1}).", index, item_id
            )
        described = _described(kind, index, item_id)
        if item_id in seen:
            return Refusal(f"{described} is named more than once in this action.", index, item_id)
        seen.add(item_id)
        wanted = 1 if kind == "light" else 2
        if len(points) != wanted:
            needs = "a position" if kind == "light" else "two ends, a and b"
            return Refusal(f"{described} is a {_WORD[kind]}: it needs {needs}.", index, item_id)
        fault = _points(kind, index, item_id, points, image, tile)
        if fault is not None:
            return fault
    return None
