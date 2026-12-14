"""The actions offered to each agent of the team (orchestrated trace, task T029; the team's
actions contract).

Every shape is strict (no coercion, no extra field) and carries a required ``note``, as the
single agent's are; positions are in grid cells of the whole map, also on a tile.

**Toolbox actions.** The six tools of the contract, each under the tracer's own description
for the team. Their fields are the single agent's, except that ``overlay_geometry``'s
``include_committed`` is ``include_placed``. Each is carried out as the single agent's action
of the same name (``for_toolbox``), so one translation serves both.

**The backend's own actions.** ``place_*`` in place of ``commit_*``; ``change_items``,
``remove_items`` and ``open_wall``, each with a required ``reason``; ``write_brief``; and the
four that end a turn.

**Who is offered what.** The toolbox actions of an agent are a setting
(``[tracer.team.roles.<agent>].tools``); the backend's own are fixed here, the table of the
contract. An action outside an agent's list is not offered to it, and asking for it is
unusable output.

Nothing here touches the map: a shape is what the model said.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Annotated, Final, Literal

from pydantic import Field, StringConstraints

from tracer.agent import actions as single
from tracer.agent import answer
from tracer.agent.actions import (
    ActionShape,
    ItemId,
    Light,
    Point,
    PositiveCells,
    Region,
    Segment,
    Shape,
    ToolDefinition,
    tool_definitions,
)
from tracer.agent.answer import Reason, ToolRequest, Unusable, Usable
from tracer.agent.toolbox_actions import ToolboxAction
from tracer.config import TeamSettings
from tracer.team.actor import Actor

Text = Annotated[str, StringConstraints(pattern=r"\S")]
"""A text that says something: not empty, not only blanks."""
ReasonText = Annotated[
    Text,
    Field(description="One short sentence saying why. The user reads it in the feed."),
]

# --- toolbox actions --------------------------------------------------------------------------


class CropRegion(single.CropRegion):
    description = (
        "Show an enlarged part of the map as a picture. Give the region in grid cells of the "
        "whole map; it may reach beyond your tile. The picture has the whole map's cell "
        "numbers along its edges, and the answer states which columns and rows it covers."
    )

    def for_toolbox(self) -> ToolboxAction:
        return _as(single.CropRegion, self)


class OverlayGeometry(ActionShape):
    name: Literal["overlay_geometry"] = "overlay_geometry"
    description = (
        "Show the map with walls, portals and light sources drawn and labelled, as a picture: "
        "to check drafts before placing them, or, with include_placed, to see every item "
        "that is on the map inside the region. The picture has the whole map's cell numbers "
        "along its edges, and the answer states which columns and rows it covers."
    )
    walls: list[Segment] = Field(default_factory=list[Segment])
    portals: list[Segment] = Field(default_factory=list[Segment])
    lights: list[Light] = Field(default_factory=list[Light])
    include_placed: bool = Field(
        default=False, description="Draw every item on the map inside the region too."
    )
    region: Region | None = None
    scale: PositiveCells | None = Field(default=None, description="How much to enlarge it.")

    def for_toolbox(self) -> single.OverlayGeometry:
        return single.OverlayGeometry(
            note=self.note,
            walls=self.walls,
            portals=self.portals,
            lights=self.lights,
            include_committed=self.include_placed,
            region=self.region,
            scale=self.scale,
        )


class DetectSegments(single.DetectSegments):
    description = (
        "Find candidate line segments and chains in the map, strongest first. These are hints "
        "only: nothing is a wall or a portal until you place it."
    )

    def for_toolbox(self) -> ToolboxAction:
        return _as(single.DetectSegments, self)


class SnapPoints(single.SnapPoints):
    description = (
        "Move each point to the nearest grid intersection, cell edge or cell centre within the "
        "tolerance, in cells. Use it only for an end that plainly lies on a grid line or in "
        "the middle of a cell; never for a diagonal, curved or otherwise off-grid wall. The "
        "answer says where each point went, what it snapped to and how far it moved."
    )

    def for_toolbox(self) -> ToolboxAction:
        return _as(single.SnapPoints, self)


class MergeSegments(single.MergeSegments):
    description = (
        "Merge draft walls and portals that lie along one line into longer ones. The answer "
        "gives the merged items and which inputs each came from. Nothing is placed."
    )

    def for_toolbox(self) -> ToolboxAction:
        return _as(single.MergeSegments, self)


class JoinEndpoints(single.JoinEndpoints):
    description = (
        "Move the ends of draft walls and portals that lie close together onto one point. The "
        "answer gives the adjusted items, which moved and which were removed. Nothing is "
        "placed."
    )

    def for_toolbox(self) -> ToolboxAction:
        return _as(single.JoinEndpoints, self)


def _as[S: ActionShape](shape: type[S], action: ActionShape) -> S:
    """The single agent's action with the same fields."""
    return shape(**{field: getattr(action, field) for field in shape.model_fields})


# --- the backend's own actions ----------------------------------------------------------------


class WriteBrief(ActionShape):
    name: Literal["write_brief"] = "write_brief"
    description = (
        "Write the brief every later agent is given, in five short texts, and end. The five "
        "texts together may be at most {max_brief_chars} characters; a longer brief is "
        "refused. Write 'none' where there is nothing to say."
    )
    """``{max_brief_chars}`` is filled in from the setting by ``offered_tools``."""
    style: Text = Field(description="How the map is drawn.")
    walls: Text = Field(description="How walls look on this map.")
    portals: Text = Field(description="How doors, windows and other openings look.")
    lights: Text = Field(description="How light sources look.")
    leave_out: Text = Field(description="What looks like a wall or a light but is not one.")

    @property
    def texts(self) -> tuple[str, str, str, str, str]:
        return (self.style, self.walls, self.portals, self.lights, self.leave_out)


class PlaceWalls(ActionShape):
    name: Literal["place_walls"] = "place_walls"
    description = (
        "Place walls on the map. They are shown at once and can still be changed or removed. "
        "The whole list is placed, or refused with the item at fault and the cause."
    )
    walls: list[Segment]


class PlacePortals(ActionShape):
    name: Literal["place_portals"] = "place_portals"
    description = (
        "Place portals (openings that can be passed or seen through) where no wall is "
        "placed. For an opening in a placed wall use open_wall, where it is offered. The "
        "whole list is placed, or refused with the item at fault and the cause."
    )
    portals: list[Segment]


class PlaceLights(ActionShape):
    name: Literal["place_lights"] = "place_lights"
    description = (
        "Place light sources on the map. They are shown at once and can still be changed or "
        "removed. The whole list is placed, or refused with the item at fault and the cause."
    )
    lights: list[Light]


class ChangeItems(ActionShape):
    name: Literal["change_items"] = "change_items"
    description = (
        "Move items that are on the map: give a wall or a portal its two new ends, a light "
        "source its new position. All are changed, or none, with the item at fault and the "
        "cause."
    )
    items: list[Segment | Light]
    reason: ReasonText


class RemoveItems(ActionShape):
    name: Literal["remove_items"] = "remove_items"
    description = (
        "Take items off the map. All are removed, or none, with the item at fault and the "
        "cause. An identifier that was used is never used again."
    )
    ids: list[ItemId]
    reason: ReasonText


class OpenWall(ActionShape):
    name: Literal["open_wall"] = "open_wall"
    description = (
        "Put a portal into a placed wall: name the wall and the two ends of the opening, "
        "which lie on the wall. The wall is cut there and the portal fills the cut exactly. "
        "The answer names the pieces left of the wall and gives every new end."
    )
    wall_id: ItemId
    a: Point = Field(description="One end of the opening, on the wall.")
    b: Point = Field(description="The other end of the opening, on the wall.")
    portal_id: ItemId
    reason: ReasonText


class Done(ActionShape):
    name: Literal["done"] = "done"
    description = "Say your work on this tile is done. Your turn ends."


class AcceptTile(ActionShape):
    name: Literal["accept_tile"] = "accept_tile"
    description = (
        "Accept the tile: every item placed on it becomes final and the review ends. Remove "
        "or correct what is wrong first."
    )


class Fix(Shape):
    """What one role is asked to fix."""

    role: Literal["walls", "portals", "lights"]
    what: Text = Field(description="What is wrong and where, in cells.")


class SendBack(ActionShape):
    name: Literal["send_back"] = "send_back"
    description = (
        "Send the tile back: each role named works again on what you describe, then you "
        "review again. For what you can correct yourself, correct it instead."
    )
    fixes: list[Fix] = Field(min_length=1)


class EndCheck(ActionShape):
    name: Literal["end_check"] = "end_check"
    description = (
        "Say the whole map is checked. Every item on it becomes final and the trace ends as "
        "completed."
    )


type TeamAction = (
    CropRegion
    | OverlayGeometry
    | DetectSegments
    | SnapPoints
    | MergeSegments
    | JoinEndpoints
    | WriteBrief
    | PlaceWalls
    | PlacePortals
    | PlaceLights
    | ChangeItems
    | RemoveItems
    | OpenWall
    | Done
    | AcceptTile
    | SendBack
    | EndCheck
)
"""Every action an agent of the team may ask for."""

type TeamToolboxAction = (
    CropRegion | OverlayGeometry | DetectSegments | SnapPoints | MergeSegments | JoinEndpoints
)

TOOLBOX_ACTIONS: Final[Mapping[str, type[ActionShape]]] = {
    "crop_region": CropRegion,
    "overlay_geometry": OverlayGeometry,
    "detect_segments": DetectSegments,
    "snap_points": SnapPoints,
    "merge_segments": MergeSegments,
    "join_endpoints": JoinEndpoints,
}
"""The six toolbox actions of the team, by name."""

BACKEND_ACTIONS: Final[Mapping[str, type[ActionShape]]] = {
    "write_brief": WriteBrief,
    "place_walls": PlaceWalls,
    "place_portals": PlacePortals,
    "place_lights": PlaceLights,
    "change_items": ChangeItems,
    "remove_items": RemoveItems,
    "open_wall": OpenWall,
    "done": Done,
    "accept_tile": AcceptTile,
    "send_back": SendBack,
    "end_check": EndCheck,
}
"""The backend's own actions, by name, in the order of the contract's table."""

type Seat = Literal["brief", "walls", "portals", "lights", "reviewer", "final_check"]
"""A row of the contract's tables: an agent, the orchestrator counted twice."""

_OWN: Final[Mapping[Seat, tuple[str, ...]]] = {
    "brief": ("write_brief",),
    "walls": ("place_walls", "change_items", "remove_items", "done"),
    "portals": ("place_portals", "change_items", "remove_items", "open_wall", "done"),
    "lights": ("place_lights", "change_items", "remove_items", "done"),
    "reviewer": ("change_items", "remove_items", "open_wall", "accept_tile", "send_back"),
    "final_check": (
        "place_walls",
        "place_portals",
        "place_lights",
        "change_items",
        "remove_items",
        "open_wall",
        "end_check",
    ),
}
"""The column "Offered to" of the contract's table of the backend's own actions."""


def seat_of(actor: Actor) -> Seat:
    """The row of the contract's tables this actor reads."""
    if actor.agent == "orchestrator":
        return "brief" if actor.part == "brief" else "final_check"
    return actor.agent


def configured_tools(seat: Seat, team: TeamSettings) -> tuple[str, ...]:
    """The toolbox actions the configuration offers this seat, in the order listed there."""
    if seat == "brief":
        return team.orchestrator.tools_brief
    if seat == "final_check":
        return team.orchestrator.tools_final_check
    return team.role(seat).tools


def offered_actions(actor: Actor, team: TeamSettings) -> Mapping[str, type[ActionShape]]:
    """The shape of each action this actor may ask for, by name, in the order listed to the
    model: its configured toolbox actions, then the backend's own."""
    seat = seat_of(actor)
    tools = {name: TOOLBOX_ACTIONS[name] for name in configured_tools(seat, team)}
    return tools | {name: BACKEND_ACTIONS[name] for name in _OWN[seat]}


def offered_tools(actor: Actor, team: TeamSettings) -> tuple[ToolDefinition, ...]:
    """The tool definitions given to the provider for this actor's conversation. The brief's
    action states the most characters of a brief, from the setting."""
    return tuple(
        replace(
            definition,
            description=definition.description.replace(
                "{max_brief_chars}", str(team.max_brief_chars)
            ),
        )
        if definition.name == "write_brief"
        else definition
        for definition in tool_definitions(offered_actions(actor, team))
    )


# --- the check of an answer -------------------------------------------------------------------


def parse_team_answer(
    tool_requests: Sequence[ToolRequest],
    max_actions_per_step: int,
    offered: Mapping[str, type[ActionShape]],
    *,
    max_brief_chars: int,
) -> Usable[TeamAction] | Unusable:
    """Check an answer of a conversation of the team against what it is offered
    (``tracer.agent.answer.parse_answer``). A brief whose five texts together are longer than
    ``max_brief_chars`` makes the answer unusable too."""
    checked = answer.parse_answer(tool_requests, max_actions_per_step, offered)
    if isinstance(checked, Unusable):
        return checked
    too_long = tuple(
        Reason(
            position,
            requested.id,
            f"write_brief: the five texts together are {sum(map(len, requested.action.texts))} "
            f"characters; at most {max_brief_chars} are accepted",
        )
        for position, requested in enumerate((*checked.actions, *checked.beyond), start=1)
        if isinstance(requested.action, WriteBrief)
        and sum(map(len, requested.action.texts)) > max_brief_chars
    )
    if too_long:
        return Unusable(too_long)
    return checked  # type: ignore[return-value]  # every offered shape is a TeamAction


_BLANKS: Final = re.compile(r"\s+")
CUT_MARK: Final = "…"
"""What ends a reason that was cut."""


def shortened(reason: str, max_chars: int) -> str:
    """The reason as the user reads it: on one line, and cut to ``max_chars`` when longer,
    visibly."""
    text = _BLANKS.sub(" ", reason).strip()
    if len(text) <= max_chars:
        return text
    return text[: max_chars - len(CUT_MARK)].rstrip() + CUT_MARK
