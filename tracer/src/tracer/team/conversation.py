"""One conversation of the team: a loop of one model call and the actions of its answer
(orchestrated trace, task T030; research R6; its data-model.md section 5; the team's actions
contract).

```text
START → call_model ─┬→ act ─┬→ call_model     (the conversation goes on)
                    │       └→ END            (an action ended it, or its output stayed unusable)
                    └→ END                    (its steps ran out)
```

- ``call_model`` counts a step, checks the conversation's step limit and makes the step's one
  model call through the shared step (``tracer.agent.step.call_model``), with the model of
  the conversation's agent and the actor kept with the call.
- ``act`` checks the answer against what this actor is offered. An answer that fails is not
  acted on in any part and is corrected, up to ``output_corrections`` times in a row. A
  usable answer's actions are carried out in order.

**The handlers are the one door to the map.** ``place_*``, ``change_items``, ``remove_items``,
``open_wall``, ``accept_tile`` and ``end_check`` are the only callers of the five operations
of ``tracer.trace.items.MapItems``, and each calls its operation only after the permission
(``tracer.team.permissions``) and the checks (``tracer.team.checks``, ``tracer.team.opening``)
have passed. An action that fails either is refused whole: the model is told the item and
the cause, the map is as it was, and nothing is repaired (spec FR-026, FR-029, FR-030).

**An ending that skipped something** is answered once with what it skipped, and the
conversation goes on (spec FR-019a; ``_skipped``). The backend measures and reports
(``tracer.team.looked``); it changes nothing on the map, and the next ending is accepted.

**How it ends.** ``done``, ``write_brief``, ``accept_tile``, ``send_back`` and ``end_check``
end the conversation; what follows one of them in the same answer is not carried out. A
conversation whose steps run out or whose output stays unusable ends too, and says so in its
outcome: what that means (a failed tile, or the end of the trace) is the team graph's to
decide. The trace itself is ended from here only as the shared step ends it (a provider or
the toolbox failing, a refusal, the cap) and when the map holds the most items it may.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final, cast

from langgraph.graph import (  # pyright: ignore[reportMissingTypeStubs]
    END,
    START,
    StateGraph,
)

from tracer.adapters.base import Entry, ToolResultEntry, UserEntry
from tracer.agent import actions as single
from tracer.agent.answer import RequestedAction, Usable
from tracer.agent.step import call_model, correction, toolbox_action, why_unusable
from tracer.agent.summaries import shorten, summarise_outcome, summarise_request
from tracer.agent.toolbox_actions import ToolboxAction
from tracer.config import RoleName
from tracer.fixed import (
    LARGEST_ENLARGEMENT,
    SKIPPED_LISTED,
    TEAM_ROLE_ORDER,
    TOUCHING_CELLS,
    VIEW_MARGIN_PX,
)
from tracer.team import pictures
from tracer.team.actions import (
    AcceptTile,
    ChangeItems,
    Done,
    EndCheck,
    OpenWall,
    PlaceLights,
    PlacePortals,
    PlaceWalls,
    RemoveItems,
    Seat,
    SendBack,
    TeamAction,
    WriteBrief,
    offered_actions,
    offered_tools,
    parse_team_answer,
    seat_of,
    shortened,
)
from tracer.team.actor import Actor
from tracer.team.checks import Refusal, check_change, check_new_identifier, check_placement
from tracer.team.handover import inside
from tracer.team.looked import (
    Double,
    Line,
    areas,
    close_scale,
    close_side,
    doubles,
    near_misses,
    not_seen,
    unconnected_ends,
)
from tracer.team.opening import Opening, open_wall, piece_ids
from tracer.team.parts import ConversationParts, PushedBack, Team
from tracer.team.permissions import may_place, may_touch
from tracer.team.state import Brief, Conversation, Outcome, opening
from tracer.trace.calls import ToolboxAction as KeptToolboxAction
from tracer.trace.calls import failed
from tracer.trace.events import ItemKind, Points
from tracer.trace.items import Item, MostItemsReached, NewItem, Piece
from tracer.trace.reasons import Cause


@dataclass(frozen=True, slots=True)
class Ran:
    """What a conversation came to."""

    outcome: Outcome
    steps: int
    """How many times its model was called."""
    brief: Brief | None = None
    """The brief, when the conversation wrote it."""
    fixes: Mapping[str, str] = field(default_factory=dict[str, str])
    """What the reviewer sent back, by role, in the order the roles work."""


# --- what is said to the model ----------------------------------------------------------------

_AFTER_ENDING: Final = "Not carried out: an earlier action of this answer ended your turn."
_ENDINGS: Final[Mapping[Seat, str]] = {
    "brief": "When you have read the map, use write_brief.",
    "walls": "When your work on this tile is done, use done.",
    "portals": "When your work on this tile is done, use done.",
    "lights": "When your work on this tile is done, use done.",
    "reviewer": "When your review is done, use accept_tile or send_back.",
    "final_check": "When the whole map is checked, use end_check.",
}
_LAST_ROUND: Final = (
    "Not carried out: this is the last round of review, so the tile cannot be sent back. "
    "Change or remove what is wrong yourself, then use accept_tile."
)
_ENDED: Final[Mapping[str, str]] = {
    "done": "Your turn on this tile is ended.",
    "brief_written": "The brief is kept.",
    "accepted": "The tile is accepted.",
    "sent_back": "The tile is sent back.",
    "check_ended": "The check is ended.",
}
_MOST_ITEMS: Final = "The map holds the most items a trace may place."

_KIND_WORDS: Final[Mapping[ItemKind, tuple[str, str]]] = {
    "wall": ("wall", "walls"),
    "portal": ("portal", "portals"),
    "light": ("light source", "light sources"),
}

type _Ending = Done | WriteBrief | AcceptTile | SendBack | EndCheck
type _Placement = PlaceWalls | PlacePortals | PlaceLights
type _OnTheMap = _Placement | ChangeItems | RemoveItems | OpenWall


@dataclass(frozen=True, slots=True)
class _Skipped:
    """One thing an ending skipped, as measured (spec FR-019a)."""

    kept: Mapping[str, object]
    """The fields of ``PushedBack`` it fills: the short list, and how many more."""
    said: str
    """For the feed."""
    told: str
    """The sentences for the model, without the last full stop."""


def _count(count: int, singular: str, plural: str | None = None) -> str:
    return f"{count} {singular if count == 1 else (plural or singular + 's')}"


def _xy(point: single.Point) -> tuple[float, float]:
    return (point.x, point.y)


def _at(point: tuple[float, float]) -> str:
    return f"({point[0]}, {point[1]})"


def _points(item: single.Segment | single.Light) -> Points:
    if isinstance(item, single.Light):
        return (_xy(item.position),)
    return (_xy(item.a), _xy(item.b))


def _batch(action: _Placement) -> tuple[ItemKind, list[NewItem]]:
    if isinstance(action, PlaceWalls):
        return "wall", [NewItem(w.id, "wall", _points(w)) for w in action.walls]
    if isinstance(action, PlacePortals):
        return "portal", [NewItem(p.id, "portal", _points(p)) for p in action.portals]
    return "light", [NewItem(s.id, "light", _points(s)) for s in action.lights]


def _asked(action: _OnTheMap | SendBack) -> str:
    """One plain sentence saying what the model asked for, for the feed."""
    if isinstance(action, PlaceWalls | PlacePortals | PlaceLights):
        kind, batch = _batch(action)
        return f"Place {_count(len(batch), *_KIND_WORDS[kind])}."
    if isinstance(action, ChangeItems):
        return f"Change {_count(len(action.items), 'item')}."
    if isinstance(action, RemoveItems):
        return f"Remove {_count(len(action.ids), 'item')}."
    if isinstance(action, OpenWall):
        return f"Open the wall {action.wall_id!r} for the portal {action.portal_id!r}."
    return "Send the tile back."


def _asked_of_toolbox(action: ToolboxAction) -> str:
    """The single agent's sentence for a toolbox action, in the team's words."""
    return summarise_request(action).replace("the committed items", "the items on the map")


# --- the nodes --------------------------------------------------------------------------------


class _Nodes:
    """The two nodes of one conversation's graph."""

    def __init__(self, team: Team, actor: Actor, system: str) -> None:
        self.team = team
        self.actor = actor
        self.system = system
        self.parts = ConversationParts(team, actor)
        self.seat: Seat = seat_of(actor)
        self.tile = team.tile_of(actor)
        self.offered = offered_actions(actor, team.settings.team)
        self.tools = offered_tools(actor, team.settings.team)
        self.limit = team.steps_of(actor)
        self.brief: Brief | None = None
        self.fixes: dict[str, str] = {}

    # --- call_model ---------------------------------------------------------------------------

    async def call_model(self, state: Conversation) -> dict[str, Any]:
        step = state["step_count"] + 1
        if step > self.limit:
            return {"ended": "out_of_steps"}
        turn = await call_model(
            self.parts,
            step=step,
            phase=self.team.position(self.actor),
            system=self.system,
            tools=self.tools,
            conversation=tuple(state["conversation"]),
        )
        return {"step_count": step, "pending": turn, "conversation": [turn.entry()]}

    # --- act ----------------------------------------------------------------------------------

    async def act(self, state: Conversation) -> dict[str, Any]:
        team, settings = self.team, self.team.settings
        turn = state["pending"]
        assert turn is not None, "act follows call_model"
        parsed = (
            parse_team_answer(
                turn.tool_requests,
                settings.max_actions_per_step,
                self.offered,
                max_brief_chars=settings.team.max_brief_chars,
            )
            if turn.stop == "actions"
            else None
        )
        if not isinstance(parsed, Usable):
            team.calls.last_answer_was_unusable(why_unusable(turn, parsed))
            if state["corrections_used"] >= settings.output_corrections:
                return {"ended": "unusable_output", "pending": None}
            no_action = (
                "Your answer could not be used: it asks for no action. Every answer must ask "
                f"for at least one action. {_ENDINGS[self.seat]}"
            )
            return {
                "conversation": correction(turn, parsed, no_action=no_action),
                "corrections_used": state["corrections_used"] + 1,
                "pending": None,
            }

        step = state["step_count"]
        entries: list[Entry] = []
        noted = False
        ended: Outcome | None = None
        told = state["told_skipped"]
        for requested in parsed.actions:
            action = requested.action
            if ended is not None:
                entries.append(self._not_carried_out(requested, _AFTER_ENDING))
                continue
            if not noted:
                # The step's note line: the note of its first action.
                noted = True
                team.note(self.actor, shorten(action.note, settings.max_note_chars))
            if isinstance(action, Done | WriteBrief | AcceptTile | SendBack | EndCheck):
                # Answered once with what it skipped, unless nothing could follow the answer.
                skipped = None if told or step >= self.limit else self._skipped(action)
                if skipped is not None:
                    told = True
                    entries.append(ToolResultEntry(requested.id, skipped))
                    continue
                ended, entry = self._end(step, requested.id, action)
                entries.append(entry)
            elif isinstance(
                action,
                PlaceWalls | PlacePortals | PlaceLights | ChangeItems | RemoveItems | OpenWall,
            ):
                entries.append(self._on_the_map(step, requested.id, action))
            else:
                entries.append(await self._toolbox(step, requested.id, action.for_toolbox()))
        most = settings.max_actions_per_step
        beyond = (
            f"Not carried out: at most {_count(most, 'action')} {'is' if most == 1 else 'are'} "
            "carried out in one step."
        )
        entries.extend(self._not_carried_out(requested, beyond) for requested in parsed.beyond)
        return {
            "conversation": entries,
            "corrections_used": 0,
            "pending": None,
            "ended": ended,
            "told_skipped": told,
        }

    def _not_carried_out(
        self, requested: RequestedAction[TeamAction], said: str
    ) -> ToolResultEntry:
        action = requested.action
        if isinstance(action, Done | WriteBrief | AcceptTile | EndCheck):
            return ToolResultEntry(requested.id, said, failed=True)
        if isinstance(
            action,
            PlaceWalls
            | PlacePortals
            | PlaceLights
            | ChangeItems
            | RemoveItems
            | OpenWall
            | SendBack,
        ):
            asked = _asked(action)
        else:
            asked = _asked_of_toolbox(action.for_toolbox())
        self.team.tool_line(self.actor, action.name, asked, "failed", said)
        return ToolResultEntry(requested.id, said, failed=True)

    # --- a toolbox action ---------------------------------------------------------------------

    async def _toolbox(self, step: int, request_id: str, action: ToolboxAction) -> ToolResultEntry:
        team = self.team
        asked = _asked_of_toolbox(action)
        clash = self._clash(action)
        if clash is not None:
            # Refused here, in the team's words, before the single agent's translation does.
            now = team.clock.now()
            said = summarise_outcome(action.name, False, {"message": clash})
            team.calls.add(
                KeptToolboxAction(
                    step=step,
                    tool=action.name,
                    request_summary=asked,
                    outcome="failed",
                    outcome_summary=said,
                    started=now,
                    duration_seconds=0.0,
                    error_code="duplicate_id",
                    actor=self.actor,
                )
            )
            team.tool_line(self.actor, action.name, asked, "failed", said)
            return ToolResultEntry(request_id, clash, failed=True)
        return await toolbox_action(
            self.parts,
            step=step,
            request_id=request_id,
            action=action,
            summary=asked,
            dress=self._numbered,
        )

    def _clash(self, action: ToolboxAction) -> str | None:
        """A draft named like an item on the map, when both are to be drawn."""
        if not isinstance(action, single.OverlayGeometry) or not action.include_committed:
            return None
        drafts: Sequence[single.Segment | single.Light] = (
            *action.walls,
            *action.portals,
            *action.lights,
        )
        for draft in drafts:
            if self.team.items.item_with_id(draft.id) is not None:
                return (
                    f"The item {draft.id!r} is already on the map, and the items on the map "
                    "are drawn too. Give each draft an identifier that no item on the map "
                    "has, or leave include_placed out."
                )
        return None

    def _numbered(self, action: ToolboxAction, output: Mapping[str, object], data: bytes) -> bytes:
        """The picture of a toolbox action with the whole map's cell numbers in a margin: the
        grid drawn over a plain picture, ticks only on one with geometry drawn on it."""
        cell = self.team.supplied.cell_size_px
        numbered = pictures.numbered(
            data,
            output.get("region"),
            cell,
            grid=not isinstance(action, single.OverlayGeometry),
            max_px=self.team.settings.model_image_max_px,
        )
        self.team.saw(self.actor, pictures.shown_range(output.get("region"), cell), numbered)
        return numbered

    # --- the actions that change the map ------------------------------------------------------

    def _on_the_map(self, step: int, request_id: str, action: _OnTheMap) -> ToolResultEntry:
        """Carry out a placement, a change, a removal or an opening, or refuse it whole."""
        team = self.team
        try:
            if isinstance(action, ChangeItems):
                refusal, done = self._change(step, action), "changed"
            elif isinstance(action, RemoveItems):
                refusal, done = self._remove(step, action), "removed"
            elif isinstance(action, OpenWall):
                refusal, done = self._open(step, action), "changed"
            else:
                refusal, done = self._place(step, action), "placed"
        except MostItemsReached:
            said = summarise_outcome(action.name, False, {"message": _MOST_ITEMS})
            team.tool_line(self.actor, action.name, _asked(action), "failed", said)
            team.halt(failed(Cause.MOST_COMMITTED_ITEMS))
        if isinstance(refusal, str):
            return ToolResultEntry(request_id, refusal)
        text = refusal.text(done)
        said = summarise_outcome(action.name, False, {"message": text})
        team.tool_line(self.actor, action.name, _asked(action), "failed", said)
        return ToolResultEntry(request_id, text, failed=True)

    def _place(self, step: int, action: _Placement) -> Refusal | str:
        team, items = self.team, self.team.items
        kind, batch = _batch(action)
        not_allowed = may_place(self.actor, kind)
        if not_allowed is not None:
            return Refusal(not_allowed)
        fault = check_placement(
            batch,
            in_use=items.id_used,
            image=team.image,
            tile=None if self.tile is None else self.tile.bounds,
        )
        if fault is not None:
            return fault
        items.place(batch, team.doer(self.actor, step))
        return (
            f"Placed {_count(len(batch), *_KIND_WORDS[kind])}. On the map now: "
            f"{_count(len(items.walls), 'wall')}, {_count(len(items.portals), 'portal')}, "
            f"{_count(len(items.lights), 'light source')}."
        )

    def _change(self, step: int, action: ChangeItems) -> Refusal | str:
        team, items = self.team, self.team.items
        batch = [(item.id, _points(item)) for item in action.items]
        for index, (item_id, _) in enumerate(batch):
            held = items.item_with_id(item_id)
            if held is None:
                continue  # Said by the check below, with the item's place in the list.
            not_allowed = may_touch(self.actor, "change", held)
            if not_allowed is not None:
                return Refusal(not_allowed, index, item_id)

        def kind_of(item_id: str) -> ItemKind | None:
            held = items.item_with_id(item_id)
            return None if held is None else held.kind

        fault = check_change(
            batch,
            kind_of=kind_of,
            image=team.image,
            tile=None if self.tile is None else self.tile.bounds,
        )
        if fault is not None:
            return fault
        reason = shortened(action.reason, team.settings.team.max_reason_chars)
        team.count_kept_line()
        items.change(batch, reason, team.doer(self.actor, step))
        return f"Changed {_count(len(batch), 'item')}."

    def _remove(self, step: int, action: RemoveItems) -> Refusal | str:
        team, items = self.team, self.team.items
        if not action.ids:
            return Refusal("The action names no item: give at least one.")
        seen = set[str]()
        for index, item_id in enumerate(action.ids):
            held = items.item_with_id(item_id)
            if held is None:
                return Refusal(f"There is no item {item_id!r} on the map.", index, item_id)
            if item_id in seen:
                return Refusal(
                    f"The item {item_id!r} is named more than once in this action.",
                    index,
                    item_id,
                )
            seen.add(item_id)
            not_allowed = may_touch(self.actor, "remove", held)
            if not_allowed is not None:
                return Refusal(not_allowed, index, item_id)
        reason = shortened(action.reason, team.settings.team.max_reason_chars)
        team.count_kept_line()
        items.remove(action.ids, reason, team.doer(self.actor, step))
        return f"Removed {_count(len(action.ids), 'item')}."

    def _open(self, step: int, action: OpenWall) -> Refusal | str:
        team, items = self.team, self.team.items
        wall = items.item_with_id(action.wall_id)
        if wall is None:
            return Refusal(f"There is no item {action.wall_id!r} on the map.")
        not_allowed = may_touch(self.actor, "open", wall)
        if not_allowed is not None:
            return Refusal(not_allowed)
        named = check_new_identifier("portal", action.portal_id, items.id_used)
        if named is not None:
            return named
        cut = open_wall(
            wall.a,
            wall.b,
            _xy(action.a),
            _xy(action.b),
            team.settings.team.opening_tolerance_cells,
        )
        if not isinstance(cut, Opening):
            return Refusal(cut.cause)
        names = piece_ids(
            wall.id,
            len(cut.pieces),
            lambda name: items.id_used(name) or name == action.portal_id,
        )
        if names is None:
            return Refusal(
                f"The pieces of the wall {wall.id!r} would get names longer than an "
                "identifier may be."
            )
        pieces = [Piece(name, a, b) for name, (a, b) in zip(names, cut.pieces, strict=True)]
        portal = Piece(action.portal_id, *cut.portal)
        reason = shortened(action.reason, team.settings.team.max_reason_chars)
        team.count_kept_line()
        try:
            items.open_wall(wall.id, pieces, portal, reason, team.doer(self.actor, step))
        except MostItemsReached:
            team.budget.droppable()  # The line counted above was not sent after all.
            raise
        left = " and ".join(
            f"the wall {piece.id!r} from {_at(piece.a)} to {_at(piece.b)}" for piece in pieces
        )
        became = f"It is now {left}" if pieces else "Nothing is left of the wall"
        return (
            f"Opened the wall {wall.id!r}. {became}; the portal {portal.id!r} runs from "
            f"{_at(portal.a)} to {_at(portal.b)}."
        )

    # --- an ending that skipped something -----------------------------------------------------

    def _skipped(self, action: _Ending) -> str | None:
        """What the model is told when it ends its turn having skipped something, or none
        when it skipped nothing (spec FR-019a). Measured and reported only: nothing on the
        map changes, and what to do is the model's to decide.

        Who is answered with what (the team's actions contract): the walls role with its
        near misses and the unconnected ends of earlier tiles; the portals role with the
        areas not seen closely; the reviewer with those and the doubles inside its tile;
        the final check with the doubles and the near misses of the whole map, and with the
        areas only on a map of one tile, since on any other every tile had its reviewer."""
        team = self.team
        found: list[_Skipped | None]
        if self.seat == "walls":
            found = [self._near_misses(own=True), self._unconnected()]
        elif isinstance(action, Done) and self.seat != "lights":
            found = [self._not_seen()]
        elif isinstance(action, AcceptTile):
            found = [self._not_seen(), self._doubles()]
        elif isinstance(action, EndCheck):
            closeness = self._not_seen() if len(team.tiles) == 1 else None
            found = [closeness, self._doubles(), self._near_misses(own=False)]
        else:
            return None
        skipped = [part for part in found if part is not None]
        if not skipped:
            return None
        kept: dict[str, Any] = {}
        for part in skipped:
            kept.update(part.kept)
        team.pushed_back[self.actor] = PushedBack(**kept)
        team.note(
            self.actor, f"{', and '.join(part.said for part in skipped)}; said before it ended."
        )
        ending = action.name
        return (
            "Not ended yet. "
            + ". ".join(part.told for part in skipped)
            + f", or use {ending} again: the next {ending} ends your turn whatever you did."
        )

    def _not_seen(self) -> "_Skipped | None":
        """The areas of the tile, or of the whole map, that hold or touch an item and that
        this conversation was not shown closely: none larger than one picture shows closely
        at the scale the answer states, those with the most items first."""
        team, settings = self.team, self.team.settings
        items = [item.points for item in team.items.items]
        cells = not_seen(
            items,
            team.looks.get(self.actor, ()),
            team.image if self.tile is None else self.tile.bounds,
        )
        if not cells:
            return None
        closeness = settings.team.close_look_px_per_cell
        cell = team.supplied.cell_size_px
        scale = close_scale(cell, closeness, largest=LARGEST_ENLARGEMENT)
        side = close_side(
            cell,
            scale,
            closeness,
            room_px=settings.model_image_max_px - 2 * VIEW_MARGIN_PX,
            largest_px=settings.toolbox_max_output_image_px,
        )
        found = areas(cells, items, side=side)
        listed, more = found[:SKIPPED_LISTED], len(found) - min(len(found), SKIPPED_LISTED)
        where = "the map" if self.tile is None else "the tile"
        ranges = "; ".join(area.text for area in listed)
        and_more = f"; and {_count(more, 'more area')}" if more else ""
        hold = "holds" if len(found) == 1 else "hold"
        most_first = "" if len(found) == 1 else ", those with the most items first"
        told = (
            f"{_count(len(found), 'area')} of {where} {hold} items that you were not shown "
            f"closely{most_first}: {ranges}{and_more}. Look at each with crop_region or "
            f"overlay_geometry at scale {scale:g} or more: one picture at that scale shows "
            f"up to {side} by {side} cells closely, and no area listed is larger"
        )
        was = "was" if len(found) == 1 else "were"
        said = f"{_count(len(found), 'area')} with items {was} not shown closely"
        return _Skipped({"areas": tuple(listed), "more_areas": more}, said, told)

    def _doubles(self) -> "_Skipped | None":
        """The walls, and the portals, that overlap along their length, and the portals
        that lie along a wall that was not opened: among the items inside the reviewer's
        tile, or on the whole map for the final check. Both items of each are named."""
        team = self.team

        def lines(items: Sequence[Item]) -> list[Line]:
            return [
                (item.id, item.a, item.b)
                for item in items
                if self.tile is None or inside(item, self.tile.bounds)
            ]

        found = doubles(
            lines(team.items.walls),
            lines(team.items.portals),
            within=team.settings.team.near_miss_cells,
        )
        if not found:
            return None
        listed, more = found[:SKIPPED_LISTED], max(0, len(found) - SKIPPED_LISTED)

        def pair(double: Double) -> str:
            stretch = f"for {round(double.length, 2)} cells from {_at(double.a)} to {_at(double.b)}"
            if double.kind == "portal_on_wall":
                return (
                    f"portal {double.first!r} on wall {double.second!r}, which is not opened "
                    f"there, {stretch}"
                )
            kind = "wall" if double.kind == "walls" else "portal"
            return f"{kind} {double.first!r} and {kind} {double.second!r} {stretch}"

        said: list[str] = []
        told: list[str] = []
        for in_pieces in (False, True):
            every = [d for d in found if (d.kind == "portals_end_to_end") == in_pieces]
            shown = [d for d in listed if (d.kind == "portals_end_to_end") == in_pieces]
            if not every:
                continue
            left = len(every) - len(shown)
            and_more = f"; and {_count(left, 'more pair')}" if left else ""
            one = len(every) == 1
            if in_pieces:
                said.append(
                    f"{_count(len(every), 'pair')} of portals {'touches' if one else 'touch'} "
                    "end to end"
                )
                pairs = "; ".join(
                    f"portal {d.first!r} and portal {d.second!r} at {_at(d.a)}" for d in shown
                )
                told.append(
                    f"{said[-1]} on one line: {pairs}{and_more}. Such a pair is one door in "
                    "two pieces: make it one portal, unless the map draws two leaves"
                )
            else:
                said.append(
                    f"{_count(len(every), 'pair')} of items {'lies' if one else 'lie'} on top "
                    "of one another"
                )
                told.append(
                    f"{said[-1]}: {'; '.join(pair(d) for d in shown)}{and_more}. Nothing was "
                    "removed: decide for each pair what is right, and remove or change an "
                    "item or open the wall"
                )
        return _Skipped(
            {"doubles": tuple(listed), "more_doubles": more}, ", and ".join(said), ". ".join(told)
        )

    def _lines(self) -> tuple[list[Line], list[Line]]:
        """Every wall and every portal on the map, as the measuring reads them."""
        items = self.team.items
        return (
            [(wall.id, wall.a, wall.b) for wall in items.walls],
            [(portal.id, portal.a, portal.b) for portal in items.portals],
        )

    def _near_misses(self, *, own: bool) -> "_Skipped | None":
        """The ends of walls that lie close to another wall without touching it (spec
        FR-019a): with ``own`` those of the walls this role placed on its tile, which the
        walls role is told at its first ``done``; without, those of every wall on the map,
        which the final check is told."""
        team = self.team
        every, portals = self._lines()
        asked = every
        if own:
            tile = self.tile
            assert tile is not None, "the walls role works on a tile"
            asked = [
                (wall.id, wall.a, wall.b)
                for wall in team.items.walls
                if wall.tile == tile.number and wall.placed_by == self.actor.agent
            ]
        near = near_misses(
            asked,
            every,
            portals,
            within=team.settings.team.near_miss_cells,
            touching=TOUCHING_CELLS,
        )
        if not near:
            return None
        listed, more = near[:SKIPPED_LISTED], max(0, len(near) - SKIPPED_LISTED)
        ends = "; ".join(
            f"{miss.wall!r} at {_at(miss.end)}, {round(miss.distance, 2)} cells from {miss.near!r}"
            for miss in listed
        )
        and_more = f"; and {_count(more, 'more end')}" if more else ""
        lie = "lies" if len(near) == 1 else "lie"
        whose = "your walls" if own else ("a wall" if len(near) == 1 else "walls")
        told = (
            f"{_count(len(near), 'end')} of {whose} {lie} close to another wall without "
            f"touching it: {ends}{and_more}. join_endpoints closes them: use it on these "
            "walls and change them with its result"
        )
        meet = "meets" if len(near) == 1 else "meet"
        said = f"{_count(len(near), 'end')} of walls nearly {meet} another wall"
        return _Skipped({"near_misses": tuple(listed), "more_near_misses": more}, said, told)

    def _unconnected(self) -> "_Skipped | None":
        """The ends of earlier tiles' walls inside the walls role's tile that have nothing
        connected to them (spec FR-019): told with the near misses, in the one answer."""
        tile = self.tile
        assert tile is not None, "the walls role works on a tile"
        every, portals = self._lines()
        earlier_portals = [
            (portal.id, portal.a, portal.b)
            for portal in self.team.items.portals
            if portal.tile is not None and portal.tile < tile.number
        ]
        open_ends = unconnected_ends(
            [
                (wall.id, wall.a, wall.b)
                for wall in self.team.items.walls
                if wall.tile is not None and wall.tile < tile.number
            ],
            every,
            portals,
            within=tile.bounds,
            touching=TOUCHING_CELLS,
            earlier_portals=earlier_portals,
        )
        if not open_ends:
            return None
        listed = open_ends[:SKIPPED_LISTED]
        more = max(0, len(open_ends) - SKIPPED_LISTED)
        and_more = f"; and {_count(more, 'more end')}" if more else ""
        one = len(open_ends) == 1
        kinds = {end.kind for end in open_ends}
        if kinds == {"wall"}:
            # Walls alone, as before portals' ends were counted (spec FR-019).
            ends = "; ".join(f"{end.wall!r} at {_at(end.end)}" for end in listed)
            told = (
                (
                    "1 end of a wall of an earlier tile lies inside this tile with nothing "
                    "connected to it"
                    if one
                    else f"{len(open_ends)} ends of walls of earlier tiles lie inside this "
                    "tile with nothing connected to them"
                )
                + f": {ends}{and_more}. Where such a wall goes on in this tile, start your "
                "wall exactly at its end"
            )
            said = (
                "1 end of an earlier tile's wall has nothing connected"
                if one
                else f"{len(open_ends)} ends of earlier tiles' walls have nothing connected"
            )
        else:
            whose = "portals" if kinds == {"portal"} else "walls and portals"
            ends = "; ".join(f"{end.kind} {end.wall!r} at {_at(end.end)}" for end in listed)
            told = (
                (
                    "1 end of a portal of an earlier tile lies inside this tile with nothing "
                    "connected to it"
                    if one
                    else f"{len(open_ends)} ends of {whose} of earlier tiles lie inside "
                    "this tile with nothing connected to them"
                )
                + f": {ends}{and_more}. Where a wall goes on from such an end in this tile, "
                "start your wall exactly at it"
            )
            said = (
                "1 end of an earlier tile's portal has nothing connected"
                if one
                else f"{len(open_ends)} ends of earlier tiles' {whose} have nothing connected"
            )
        return _Skipped({"unconnected": tuple(listed), "more_unconnected": more}, said, told)

    # --- the actions that end the conversation ------------------------------------------------

    def _end(
        self, step: int, request_id: str, action: _Ending
    ) -> tuple[Outcome | None, ToolResultEntry]:
        team, items = self.team, self.team.items
        outcome: Outcome
        if isinstance(action, Done):
            outcome = "done"
        elif isinstance(action, WriteBrief):
            self.brief = Brief(*action.texts)
            outcome = "brief_written"
        elif isinstance(action, AcceptTile):
            assert self.tile is not None, "a reviewer works on a tile"
            own = items.provisional_of_tile(self.tile.number)
            items.accept([item.id for item in own], team.doer(self.actor, step))
            outcome = "accepted"
        elif isinstance(action, SendBack):
            assert self.actor.round is not None, "a reviewer works in a round"
            if self.actor.round >= team.settings.team.review_rounds:
                said = summarise_outcome(action.name, False, {"message": _LAST_ROUND})
                team.tool_line(self.actor, action.name, _asked(action), "failed", said)
                return None, ToolResultEntry(request_id, _LAST_ROUND, failed=True)
            for role in TEAM_ROLE_ORDER:
                what = " ".join(fix.what.strip() for fix in action.fixes if fix.role == role)
                if what:
                    self.fixes[role] = what
            outcome = "sent_back"
        else:
            items.accept([item.id for item in items.provisional], team.doer(self.actor, step))
            outcome = "check_ended"
        return outcome, ToolResultEntry(request_id, _ENDED[outcome])


# --- the graph --------------------------------------------------------------------------------


def _after_call(state: Conversation) -> str:
    return END if state["ended"] is not None else "act"


def _after_act(state: Conversation) -> str:
    return END if state["ended"] is not None else "call_model"


async def run_conversation(team: Team, actor: Actor, *, system: str, hand_over: UserEntry) -> Ran:
    """Hold one conversation from what it is handed to its end, and say what it came to.

    Leaves by the trace's ``halt`` when the trace must end here, and by ``CancelledError``
    when its task is cancelled.
    """
    nodes = _Nodes(team, actor, system)
    builder = StateGraph(Conversation)
    builder.add_node("call_model", nodes.call_model)  # pyright: ignore[reportUnknownMemberType]
    builder.add_node("act", nodes.act)  # pyright: ignore[reportUnknownMemberType]
    builder.add_edge(START, "call_model")
    builder.add_conditional_edges("call_model", _after_call, ["act", END])
    builder.add_conditional_edges("act", _after_act, ["call_model", END])
    graph = builder.compile()  # pyright: ignore[reportUnknownMemberType]
    final = cast(
        Conversation,
        await graph.ainvoke(  # pyright: ignore[reportUnknownMemberType]
            opening(hand_over), config={"recursion_limit": 2 * nodes.limit + 3}
        ),
    )
    outcome = final["ended"]
    assert outcome is not None, "the graph ends only with an outcome"
    return Ran(outcome, final["step_count"], nodes.brief, nodes.fixes)


ROLES: Final[tuple[RoleName, ...]] = cast(tuple[RoleName, ...], TEAM_ROLE_ORDER)
"""The four roles of a tile, in the order they work."""
