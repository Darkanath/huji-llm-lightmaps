"""Who may touch what (orchestrated trace, task T022; spec FR-026; the team's actions
contract, "Who may touch what").

- **The walls, portals or light-sources role, on its tile**: places items of its kind; changes
  or removes provisional items it placed on this tile, in its own turn and again after a
  send-back.
- **The portals role, in addition**: opens a provisional wall of this tile.
- **The reviewer, on its tile**: changes or removes any provisional item of this tile; opens
  a provisional wall of this tile.
- **The orchestrator, in the final check, on the whole map**: places, changes or removes any
  item, accepted or provisional; opens any wall.

Anything else is refused, with a reason for the model. "Of this tile" means placed by a role
working on this tile: an item of an earlier tile that lies in the overlap is not of this tile.

Pure functions: an actor, what it means to do, and the item as it is on the map. ``None``
means allowed; otherwise the text is why not.
"""

from typing import Final, Literal

from tracer.team.actor import Actor
from tracer.trace.events import ItemKind
from tracer.trace.items import Item

type Touch = Literal["change", "remove", "open"]

KIND_OF_ROLE: Final[dict[str, ItemKind]] = {"walls": "wall", "portals": "portal", "lights": "light"}
"""The kind of item each placing role places."""

_KIND_WORD: Final[dict[ItemKind, str]] = {
    "wall": "wall",
    "portal": "portal",
    "light": "light source",
}
_KINDS_WORD: Final[dict[ItemKind, str]] = {
    "wall": "walls",
    "portal": "portals",
    "light": "light sources",
}
_DOING: Final[dict[Touch, str]] = {"change": "changed", "remove": "removed", "open": "opened"}


def may_place(actor: Actor, kind: ItemKind) -> str | None:
    """Whether the actor may place an item of this kind."""
    if actor.part == "final_check":
        return None
    own = KIND_OF_ROLE.get(actor.agent)
    if actor.part == "tile" and own == kind:
        return None
    if own is not None:
        return f"This role places only {_KINDS_WORD[own]}, not {_KINDS_WORD[kind]}."
    return "Nothing is placed here."


def may_touch(actor: Actor, touch: Touch, item: Item) -> str | None:
    """Whether the actor may change, remove or open this item of the map."""
    described = f"The {_KIND_WORD[item.kind]} {item.id!r}"
    if touch == "open" and item.kind != "wall":
        return f"{described} is not a wall: only a wall can be opened."
    if actor.part == "final_check":
        return None
    if actor.part == "brief":
        return f"{described} cannot be {_DOING[touch]} here."
    if item.state == "accepted":
        return f"{described} is accepted and can no longer be {_DOING[touch]}."
    if item.tile != actor.tile:
        of = "was placed in the final check" if item.tile is None else f"is of tile {item.tile}"
        return (
            f"{described} {of}, not of this tile: only items placed on this tile can be "
            f"{_DOING[touch]} here."
        )
    if touch == "open" and actor.agent not in ("portals", "reviewer"):
        return "This role cannot open a wall: it can change or remove the walls it placed."
    if touch != "open" and actor.agent != "reviewer" and item.placed_by != actor.agent:
        return (
            f"{described} is one this role did not place: it can be {_DOING[touch]} only by "
            "the role that placed it or by the reviewer."
        )
    return None
