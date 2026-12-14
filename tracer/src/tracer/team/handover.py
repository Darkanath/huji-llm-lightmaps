"""What each conversation of the team is handed at its start (orchestrated trace, task T031;
the team's actions contract, "What each conversation is handed at its start"; spec FR-038;
research R8, R9).

- **Brief**: the whole map, as the single agent's first view; the map's size.
- **Walls**: the tile with the grid, and the candidate lines with the walls inside the tile,
  drawn; the brief, the tile's range, the candidates, the walls inside the tile.
- **Portals**: the tile with every wall inside it, and every portal already placed inside
  it, drawn; the brief, the range, the walls, the portals inside the tile.
- **Light sources**: the tile with the grid and, when light sources are already placed
  inside it, the tile with them drawn; the brief, the range, the light sources inside the
  tile.

On a map of several tiles a role is handed what earlier tiles placed inside its tile, of its
own kind: drawn in, listed, and marked as of an earlier tile, with the sentence that these
are placed and are not to be placed again (spec FR-019 for walls, FR-021a for portals and
light sources).
- **Reviewer**: the tile with every item inside it drawn; the brief, the range, which edges
  of the tile are edges of the map (spec FR-020a), every item; in a later round, what was
  sent back.
- **A role after a send-back**: the tile as it now is, with every item drawn; what the role
  is handed, and what it is to fix.
- **Final check**: the whole map with every item drawn; the brief, every item, the tiles
  that failed.

A hand-over is prepared by the backend through the toolbox before the conversation's first
model call. Its toolbox calls are the backend's own: each is kept with ``handed_over`` set and
the actor it was made for, none has a line in the feed, and none creates or changes an item.
The pictures are numbered with the whole map's cells (``tracer.team.pictures``), and every
position in the text is in cells of the whole map.

A candidate line is a hint the tool found, labelled ``c1``, ``c2``, ... in the order the tool
gave them; nothing here decides that one is a wall. An item is "inside" a tile when any part
of it lies within the tile's rectangle.

**A picture with items drawn** (``_Prepared.drawn``) is the same for every seat: the walls
role's candidates, the portals role's walls, the reviewer's tile, the final check's whole
map. The toolbox draws at the map's own size or larger, never smaller, and refuses a picture
beyond its largest (``[toolbox].max_output_image_px``). A tile or a map within that bound is
one call. A larger one is asked for in overlapping parts, each within the bound, which the
backend joins (``tracer.team.pictures``) before it adds the cell numbers and reduces the
picture for the model. Each part is a call of the backend's own, kept as handed over.

When that fails (the toolbox refuses a part as too large all the same, or the parts cannot
be joined), the conversation is handed the plain tile with the grid and told that the places
of the items are in its lists, and one line in the feed says so.

The toolbox failing to answer ends the trace as it does anywhere; a tool refusing a call the
backend wrote itself, for any other cause, ends it as an internal error.
"""

import asyncio
import io
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, NoReturn, cast

from PIL import Image

from tracer.adapters.base import Picture, UserEntry
from tracer.agent import actions as single
from tracer.agent.summaries import cells_range_text, summarise_outcome
from tracer.agent.toolbox_actions import ToolboxCall, call_for
from tracer.fixed import JOIN_OVERLAP_PX, VIEW_MARGIN_PX
from tracer.maps.images import CellRange, numbered_view
from tracer.team import pictures
from tracer.team.actions import configured_tools, seat_of
from tracer.team.actor import Actor
from tracer.team.checks import Bounds
from tracer.team.parts import Team
from tracer.team.state import Brief
from tracer.team.tiles import Tile
from tracer.toolbox import (
    ToolboxError,
    ToolboxTimedOut,
    ToolboxUnreachable,
    ToolFailed,
    ToolSucceeded,
)
from tracer.trace.calls import ToolboxAction as KeptToolboxAction
from tracer.trace.calls import ToolboxOutcome, failed
from tracer.trace.committed import Point
from tracer.trace.events import ItemKind
from tracer.trace.items import Item
from tracer.trace.reasons import Cause

HAND_OVER_STEP: Final = 0
"""The step a hand-over's calls are kept at: before the conversation's first, which is 1."""

_KIND: Final[Mapping[ItemKind, str]] = {
    "wall": "wall",
    "portal": "portal",
    "light": "light source",
}


# --- which items lie inside a tile ------------------------------------------------------------


def _crosses(a: Point, b: Point, bounds: Bounds) -> bool:
    """Whether any part of the segment lies within the rectangle, edges included."""
    low, high = 0.0, 1.0
    for start, delta, least, most in (
        (a[0], b[0] - a[0], bounds.x, bounds.x + bounds.width),
        (a[1], b[1] - a[1], bounds.y, bounds.y + bounds.height),
    ):
        if delta == 0:
            if not least <= start <= most:
                return False
            continue
        first, second = (least - start) / delta, (most - start) / delta
        low, high = max(low, min(first, second)), min(high, max(first, second))
        if low > high:
            return False
    return True


def inside(item: Item, bounds: Bounds) -> bool:
    """Whether any part of an item lies within a rectangle of cells."""
    if item.kind == "light":
        return bounds.holds(item.position)
    return _crosses(item.a, item.b, bounds)


@dataclass(frozen=True, slots=True)
class _Shown:
    """The items a hand-over's picture draws, as the toolbox's translation reads them."""

    walls: Sequence[Item] = ()
    portals: Sequence[Item] = ()
    lights: Sequence[Item] = ()

    def item_with_id(self, item_id: str) -> object | None:
        del item_id
        return None  # A candidate's label is reserved: it is never an item's identifier.

    @property
    def any(self) -> bool:
        return bool(self.walls or self.portals or self.lights)


def _of(items: Sequence[Item], kind: ItemKind) -> list[Item]:
    return [item for item in items if item.kind == kind]


TOO_LARGE_TO_DRAW: Final = "output_too_large"
"""The toolbox's code for a picture beyond its largest: a refusal of a hand-over's drawing
that the hand-over has an answer to."""

NOT_DRAWN: Final = "The items could not be drawn over it; their places are listed here."
"""Said to the model with a tile's plain picture given in place of one with the items drawn."""

CANDIDATES_NOT_DRAWN: Final = (
    "The candidates could not be drawn over the tile; read their places from the list."
)
"""Said to the walls role when the picture of its candidates could not be made."""

SAID_IN_THE_FEED: Final = (
    "the picture with the items drawn could not be made; the plain picture and the lists "
    "were handed over instead."
)
"""The feed's line, after who was handed over to, when a picture with items could not be
made."""

# --- the backend's own toolbox calls ----------------------------------------------------------


class _Prepared:
    """A hand-over being prepared: its pictures in order, and the sentence of each."""

    def __init__(self, team: Team, actor: Actor) -> None:
        self.team = team
        self.actor = actor
        self.pictures: list[Picture] = []
        self.said: list[str] = []

    async def call(
        self, call: ToolboxCall, asked: str, *, may_refuse: str | None = None
    ) -> Mapping[str, object] | None:
        """One call of the backend's own: kept as handed over, with no line in the feed. Its
        output; or none when the tool refused with the code ``may_refuse``, which the caller
        has an answer to. Any other refusal ends the trace."""
        team = self.team
        started = team.clock.now()

        def keep(outcome: ToolboxOutcome, summary: str, error_code: str | None = None) -> None:
            team.calls.add(
                KeptToolboxAction(
                    step=HAND_OVER_STEP,
                    tool=call.tool,
                    request_summary=asked,
                    outcome=outcome,
                    outcome_summary=summary,
                    started=started,
                    duration_seconds=team.clock.now() - started,
                    error_code=error_code,
                    actor=self.actor,
                    handed_over=True,
                )
            )

        def end(outcome: ToolboxOutcome, summary: str, cause: Cause, code: str | None) -> NoReturn:
            keep(outcome, summary, code)
            team.halt(failed(cause))

        try:
            outcome = await team.toolbox.call(call.tool, call.arguments)
        except (ToolboxUnreachable, ToolboxTimedOut):
            end("unreachable", "The toolbox could not be reached.", Cause.TOOLBOX_UNREACHABLE, None)
        except ToolboxError:
            end("failed", "The toolbox's answer could not be used.", Cause.UNEXPECTED, None)
        except asyncio.CancelledError:
            keep("abandoned", "Abandoned: the trace was stopped.")
            raise
        if isinstance(outcome, ToolFailed):
            said = summarise_outcome(call.tool, False, {"message": outcome.message})
            if outcome.code == may_refuse:
                keep("failed", said, outcome.code)
                return None
            end("failed", said, Cause.UNEXPECTED, outcome.code)
        assert isinstance(outcome, ToolSucceeded)
        keep("succeeded", summarise_outcome(call.tool, True, outcome.output))
        return outcome.output

    async def _stored(self, output: Mapping[str, object]) -> bytes:
        """The picture a tool stored, from its answer."""
        image_id = output.get("image_id")
        if not isinstance(image_id, str):
            self.team.halt(failed(Cause.UNEXPECTED))
        return await asyncio.to_thread(self.team.store.read_image, image_id)

    async def picture(
        self, call: ToolboxCall, asked: str, what: str, *, grid: bool, may_refuse: str | None = None
    ) -> bool:
        """A picture the toolbox draws in one call, numbered, with the sentence that says
        what it is and which cells it shows. False when the tool refused with ``may_refuse``:
        no picture."""
        team = self.team
        output = await self.call(call, asked, may_refuse=may_refuse)
        if output is None:
            return False
        cell = team.supplied.cell_size_px
        data = await self._stored(output)
        numbered = await asyncio.to_thread(
            pictures.numbered,
            data,
            output.get("region"),
            cell,
            grid=grid,
            max_px=team.settings.model_image_max_px,
        )
        shown = pictures.shown_range(output.get("region"), cell)
        covers = cells_range_text(
            (shown.x * cell, shown.y * cell, shown.columns * cell, shown.rows * cell), cell
        )
        team.saw(self.actor, shown, numbered)
        self.pictures.append(Picture("image/png", numbered))
        self.said.append(f"Picture {len(self.pictures)}: {what} {covers}")
        return True

    async def _in_parts(self, call: ToolboxCall, tile: Tile | None, asked: str, what: str) -> bool:
        """A picture beyond the toolbox's largest: ``call`` made once for each of the parts
        the picture is cut into, the parts joined here, the cell numbers added after joining.
        False when a part is refused as too large all the same or the parts cannot be joined:
        no picture."""
        team = self.team
        cell = team.supplied.cell_size_px
        x, y, columns, rows = _extent(team, tile)
        region = {
            "x_px": x * cell,
            "y_px": y * cell,
            "width_px": columns * cell,
            "height_px": rows * cell,
        }
        largest = team.settings.toolbox_max_output_image_px
        try:
            across = pictures.spans(region["width_px"], largest=largest, overlap=JOIN_OVERLAP_PX)
            down = pictures.spans(region["height_px"], largest=largest, overlap=JOIN_OVERLAP_PX)
        except pictures.NotJoined:
            return False
        places = [(left, top, width, height) for top, height in down for left, width in across]
        parts: list[tuple[pictures.PartPlace, bytes]] = []
        for number, place in enumerate(places, start=1):
            left, top, width, height = place
            arguments = call.arguments | {
                "region": {
                    "x_px": region["x_px"] + left,
                    "y_px": region["y_px"] + top,
                    "width_px": width,
                    "height_px": height,
                }
            }
            output = await self.call(
                ToolboxCall(call.tool, arguments),
                f"{asked[:-1]}, part {number} of {len(places)}.",
                may_refuse=TOO_LARGE_TO_DRAW,
            )
            if output is None:
                return False
            parts.append((place, await self._stored(output)))
        try:
            numbered = await asyncio.to_thread(
                pictures.joined_and_numbered,
                parts,
                region,
                cell,
                max_px=team.settings.model_image_max_px,
            )
        except pictures.NotJoined:
            return False
        covers = cells_range_text(
            (region["x_px"], region["y_px"], region["width_px"], region["height_px"]), cell
        )
        team.saw(self.actor, CellRange(x, y, columns, rows), numbered)
        self.pictures.append(Picture("image/png", numbered))
        self.said.append(f"Picture {len(self.pictures)}: {what} {covers}")
        return True

    def _beyond_the_toolboxs_largest(self, tile: Tile | None) -> bool:
        """Whether the tile, or the whole map, at the map's own size is beyond the largest
        picture the toolbox returns."""
        columns, rows = _extent(self.team, tile)[2:]
        longer = max(columns, rows) * self.team.supplied.cell_size_px
        return longer > self.team.settings.toolbox_max_output_image_px

    def _too_large(self, tile: Tile | None) -> bool:
        """Whether the tile, or the whole map, is larger than the largest picture a model is
        given: the toolbox enlarges and never reduces, so the backend reduces it."""
        cell = self.team.supplied.cell_size_px
        columns, rows = _extent(self.team, tile)[2:]
        room = self.team.settings.model_image_max_px - 2 * VIEW_MARGIN_PX
        return max(columns, rows) * cell > room

    async def _reduced(self, tile: Tile | None, what: str) -> None:
        """The tile, or the whole map, cut from the stored map and reduced here, with the
        grid, as the first view of the map is (research R8). The toolbox is not asked."""
        team = self.team
        cell = team.supplied.cell_size_px
        x, y, columns, rows = _extent(team, tile)
        region = {
            "x_px": x * cell,
            "y_px": y * cell,
            "width_px": columns * cell,
            "height_px": rows * cell,
        }
        data = await asyncio.to_thread(team.store.read_image, team.supplied.working_image_id)
        numbered = await asyncio.to_thread(
            pictures.cut_and_numbered,
            data,
            region,
            cell,
            max_px=team.settings.model_image_max_px,
        )
        covers = cells_range_text((x * cell, y * cell, columns * cell, rows * cell), cell)
        team.saw(self.actor, CellRange(x, y, columns, rows), numbered)
        self.pictures.append(Picture("image/png", numbered))
        self.said.append(f"Picture {len(self.pictures)}: {what} {covers}")

    def call_for(
        self, action: single.CropRegion | single.OverlayGeometry, shown: _Shown
    ) -> ToolboxCall:
        call = call_for(action, self.team.supplied, shown)
        assert isinstance(call, ToolboxCall), "no draft of a hand-over is named like an item"
        return call

    async def plain(self, tile: Tile | None, what: str, *, more: str = "") -> None:
        """The tile, or the whole map, with the grid: cut and enlarged by the toolbox, or,
        when it is larger than the largest picture a model is given, reduced here. ``more``
        is said after what the picture is."""
        name = "the whole map" if tile is None else "the tile"
        if self._too_large(tile):
            await self._reduced(tile, f"{name}, reduced, with the grid.{more}")
            return
        x, y, columns, rows = _extent(self.team, tile)
        action = single.CropRegion(
            note="A hand-over.",
            region=single.Region(x=float(x), y=float(y), width=float(columns), height=float(rows)),
            scale=None if tile is None else _scale(tile),
        )
        said = f"{what}{more}" if tile is not None else f"{name} with the grid.{more}"
        await self.picture(self.call_for(action, _Shown()), "Hand-over: the tile.", said, grid=True)

    async def drawn(
        self,
        tile: Tile | None,
        shown: _Shown,
        what: str,
        *,
        drafts: Sequence[single.Segment] = (),
        or_plain: bool = True,
    ) -> bool:
        """The tile, or the whole map, with ``shown`` and ``drafts`` drawn and labelled: the
        one way every picture with items is made, whoever it is for.

        Within the toolbox's largest picture it is one call. Beyond it the picture is asked
        for in parts and joined here (``_in_parts``). When the picture cannot be made, one
        line in the feed says so, and with ``or_plain`` the tile is given with the grid alone
        and the model is told to read the places from the lists of the hand-over, which hold
        every item. False when nothing was drawn."""
        asked = "Hand-over: the items drawn."
        if self._beyond_the_toolboxs_largest(tile):
            action = single.OverlayGeometry(
                note="A hand-over.", walls=list(drafts), include_committed=True
            )
            was_drawn = await self._in_parts(self.call_for(action, shown), tile, asked, what)
        else:
            action = single.OverlayGeometry(
                note="A hand-over.",
                walls=list(drafts),
                include_committed=True,
                region=None if tile is None else _region(tile),
                scale=None if tile is None else _scale(tile),
            )
            was_drawn = await self.picture(
                self.call_for(action, shown), asked, what, grid=False, may_refuse=TOO_LARGE_TO_DRAW
            )
        if not was_drawn:
            self.team.say(f"{self.team.by(self.actor)}: {SAID_IN_THE_FEED}")
            if or_plain:
                await self.plain(tile, "the tile with the grid.", more=f" {NOT_DRAWN}")
        return was_drawn

    def entry(self, *paragraphs: str) -> UserEntry:
        text = "\n\n".join(part for part in (*paragraphs, *self.said) if part)
        return UserEntry(text=text, images=tuple(self.pictures))


def _region(tile: Tile) -> single.Region:
    return single.Region(
        x=float(tile.x), y=float(tile.y), width=float(tile.width), height=float(tile.height)
    )


def _scale(tile: Tile) -> float | None:
    return None if tile.scale == 1 else tile.scale


def _extent(team: Team, tile: Tile | None) -> tuple[int, int, int, int]:
    """Where the tile, or the whole map, lies: x, y, columns and rows, in cells."""
    if tile is None:
        return 0, 0, team.columns, team.rows
    return tile.x, tile.y, tile.width, tile.height


# --- the texts --------------------------------------------------------------------------------


def _at(point: Point) -> str:
    return f"({point[0]}, {point[1]})"


def _where(item: Item) -> str:
    return _at(item.position) if item.kind == "light" else f"{_at(item.a)} to {_at(item.b)}"


def _listed(title: str, lines: Sequence[str], none: str) -> str:
    return "\n".join((title, *lines)) if lines else none


def _brief(brief: Brief | None) -> str:
    if brief is None:
        return ""
    return "\n".join(
        (
            "The brief of this map, written from the whole map:",
            f"- Style: {brief.style}",
            f"- Walls: {brief.walls}",
            f"- Portals: {brief.portals}",
            f"- Light sources: {brief.lights}",
            f"- Leave out: {brief.leave_out}",
        )
    )


def _range(tile: Tile) -> str:
    return (
        f"This tile covers columns {tile.x} to {tile.x + tile.width} and rows {tile.y} to "
        f"{tile.y + tile.height} of the map. Every position is in cells of the whole map."
    )


def _size(team: Team) -> str:
    return f"The map is {team.columns} columns by {team.rows} rows."


CONTINUE_AT_THE_END: Final = (
    "Where a wall of an earlier tile goes on in this tile, start your wall exactly at its "
    "end. Do not place again what an earlier tile placed."
)


LIGHTS_NOT_DRAWN: Final = (
    "The light sources already placed could not be drawn over the tile; read their places "
    "from the list."
)
"""Said to the light-sources role when the picture of the light sources could not be made."""


def _of_earlier(item: Item, tile: Tile) -> str:
    """Said after an item that a role of an earlier tile placed; nothing after any other."""
    earlier = item.tile is not None and item.tile < tile.number
    return ", of an earlier tile" if earlier else ""


_NOT_AT_AN_EDGE: Final[Mapping[str, str]] = {
    "portals": "do not place a door, window or gate that reaches {it}",
    "reviewer": (
        "do not open a wall at a door, window or gate that reaches {it}, nor send it back "
        "to be placed"
    ),
}
"""What the portals role and the reviewer are told not to do at an edge of their tile that
is not an edge of the map (spec FR-020a)."""


def _map_edges(team: Team, tile: Tile, seat: str) -> str:
    """Said to the portals role and the reviewer: which edges of its tile are edges of the
    map, and that an opening reaching any other edge is the neighbouring tile's to place
    (spec FR-020a)."""
    at_edge = {
        "left": tile.x == 0,
        "top": tile.y == 0,
        "right": tile.x + tile.width == team.columns,
        "bottom": tile.y + tile.height == team.rows,
    }

    def named(names: list[str]) -> str:
        return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"

    on = [name for name, edge in at_edge.items() if edge]
    off = [name for name, edge in at_edge.items() if not edge]
    left_to = "the neighbouring tile shows it whole and places it."
    if not off:
        return "Every edge of this tile is an edge of the map."
    if not on:
        not_here = _NOT_AT_AN_EDGE[seat].format(it="an edge")
        return f"No edge of this tile is an edge of the map: {not_here}; {left_to}"
    are = "edge of this tile is an edge" if len(on) == 1 else "edges of this tile are edges"
    its = f"Its {named(off)} edge is" if len(off) == 1 else f"Its {named(off)} edges are"
    not_here = _NOT_AT_AN_EDGE[seat].format(it="it" if len(off) == 1 else "one of them")
    return f"The {named(on)} {are} of the map. {its} not: {not_here}; {left_to}"


def _already_placed(things: str, *, drawn: bool) -> str:
    """Said to the portals or the light-sources role of a later tile about what earlier
    tiles placed inside its tile (spec FR-021a)."""
    in_the_picture = " and are drawn in the picture" if drawn else ""
    return (
        f"The {things} of an earlier tile are already placed{in_the_picture}. Do not place "
        "them again."
    )


def _whose(item: Item, tile: Tile) -> str:
    return "this tile's" if item.tile == tile.number else "not this tile's"


# --- candidates -------------------------------------------------------------------------------


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError("a candidate's end is not a number")
    return float(value)


def _candidates(output: Mapping[str, object]) -> tuple[list[single.Segment], list[str]]:
    """The candidates as drafts labelled ``c1``.. in the tool's order, and a line for each."""
    drafts: list[single.Segment] = []
    lines: list[str] = []
    chains: dict[str, int] = {}
    found = output.get("candidates")
    for candidate in cast(list[Any], found) if isinstance(found, list) else []:
        a, b = candidate["a"], candidate["b"]
        label = f"c{len(drafts) + 1}"
        draft = single.Segment(
            id=label,
            a=single.Point(x=_number(a["x"]), y=_number(a["y"])),
            b=single.Point(x=_number(b["x"]), y=_number(b["y"])),
        )
        drafts.append(draft)
        chain = candidate.get("chain_id")
        of_chain = ""
        if isinstance(chain, str):
            of_chain = f", chain {chains.setdefault(chain, len(chains) + 1)}"
        lines.append(
            f"- {label}: {_at((draft.a.x, draft.a.y))} to {_at((draft.b.x, draft.b.y))}{of_chain}"
        )
    return drafts, lines


async def _walls_candidates(prepared: _Prepared, tile: Tile, walls: Sequence[Item]) -> list[str]:
    """The walls role's candidates: the call, the picture with the walls inside the tile, and
    the paragraphs that list them."""
    team = prepared.team
    settings = team.settings.team
    drafts: list[single.Segment] = []
    paragraphs: list[str] = []
    if settings.hand_over_candidates:
        cell = team.supplied.cell_size_px
        output = await prepared.call(
            ToolboxCall(
                "detect_segments",
                {
                    "image_id": team.supplied.working_image_id,
                    "grid": team.supplied.grid,
                    "region": {
                        "x_px": tile.x * cell,
                        "y_px": tile.y * cell,
                        "width_px": tile.width * cell,
                        "height_px": tile.height * cell,
                    },
                    "max_candidates": settings.max_candidates_handed_over,
                },
            ),
            "Hand-over: the candidate lines of the tile.",
        )
        assert output is not None, "no refusal of this call is answered"
        drafts, lines = _candidates(output)
        paragraphs.append(
            _listed(
                "Candidate lines the toolbox found in this tile, strongest first. They are "
                "hints only: nothing is a wall until you place it. Candidates of one chain "
                "follow one curve.",
                lines,
                "The toolbox found no candidate line in this tile.",
            )
        )
        if output.get("truncated") is True:
            paragraphs.append(
                f"The list was cut short: {output.get('total_found')} were found and the "
                f"{len(drafts)} strongest are given."
            )
    elif "detect_segments" in configured_tools("walls", settings):
        paragraphs.append(
            "Candidate lines are not handed over in this trace; detect_segments finds them "
            "when you want them."
        )
    if drafts or walls:
        what = (
            "the tile with the candidate lines (c1, c2, ...) and the walls already placed, "
            "drawn and labelled."
            if drafts
            else "the tile with the walls already placed, drawn and labelled."
        )
        # The tile itself is in the picture before this one, so nothing is given in its place.
        if not await prepared.drawn(tile, _Shown(walls=walls), what, drafts=drafts, or_plain=False):
            paragraphs.append(CANDIDATES_NOT_DRAWN)
    return paragraphs


# --- the hand-overs ---------------------------------------------------------------------------


async def _first_view(team: Team) -> UserEntry:
    """The whole map with its grid and numbered edges, as the single agent's first view."""
    data = await asyncio.to_thread(team.store.read_image, team.supplied.working_image_id)

    def view() -> tuple[bytes, str]:
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            made = numbered_view(
                image,
                team.columns,
                team.rows,
                team.supplied.cell_size_px,
                team.settings.model_image_max_px,
            )
        out = io.BytesIO()
        made.image.save(out, format="PNG")
        return out.getvalue(), made.text

    picture, text = await asyncio.to_thread(view)
    return UserEntry(text=text, images=(Picture("image/png", picture),))


async def _final_check(team: Team, actor: Actor, brief: Brief | None) -> UserEntry:
    items = team.items.items
    listed = _listed(
        "Every item on the map:",
        [f"- {_KIND[item.kind]} {item.id}: {_where(item)}, {item.state}" for item in items],
        "No item is on the map.",
    )
    failed_tiles = _listed(
        "Tiles that failed (a conversation there stopped early; look at them closely):",
        [
            f"- tile {tile.number}: columns {tile.x} to {tile.x + tile.width}, rows {tile.y} "
            f"to {tile.y + tile.height}"
            for tile in team.tiles
            if team.progress[tile.number].outcome == "failed"
        ],
        "No tile failed.",
    )
    if not items:
        view = await _first_view(team)
        text = "\n\n".join((_brief(brief), view.text, listed, failed_tiles))
        return UserEntry(text=text, images=view.images)
    prepared = _Prepared(team, actor)
    shown = _Shown(_of(items, "wall"), _of(items, "portal"), _of(items, "light"))
    await prepared.drawn(None, shown, "the whole map with every item drawn and labelled.")
    return prepared.entry(_brief(brief), _size(team), listed, failed_tiles)


async def hand_over(
    team: Team,
    actor: Actor,
    *,
    brief: Brief | None,
    sent_back: Mapping[str, str] | None = None,
) -> UserEntry:
    """What ``actor``'s conversation starts with. ``brief`` is none only for the brief's own
    conversation. ``sent_back`` is what the reviewer sent back in the round before, by role:
    a placing role named in it is handed the tile as it now is and what it is to fix, and
    the reviewer is reminded of it."""
    seat = seat_of(actor)
    if seat == "brief":
        return await _first_view(team)
    if seat == "final_check":
        return await _final_check(team, actor, brief)
    tile = team.tile_of(actor)
    assert tile is not None, "a role works on a tile"
    prepared = _Prepared(team, actor)
    here = [item for item in team.items.items if inside(item, tile.bounds)]
    walls, portals, lights = _of(here, "wall"), _of(here, "portal"), _of(here, "light")
    everything = _Shown(walls, portals, lights)
    again = seat != "reviewer" and sent_back is not None
    paragraphs = [_brief(brief), _range(tile)]

    was_drawn = False
    if again or seat == "reviewer":
        if everything.any:
            what = "the tile as it now is, with every item inside it drawn and labelled."
            was_drawn = await prepared.drawn(tile, everything, what)
        else:
            await prepared.plain(tile, "the tile with the grid.")

    if seat == "walls":
        if not again:
            await prepared.plain(tile, "the tile, enlarged, with the grid.")
        paragraphs.extend(await _walls_candidates(prepared, tile, walls))
        paragraphs.append(
            _listed(
                "Walls already placed inside this tile:",
                [f"- {item.id}: {_where(item)}{_of_earlier(item, tile)}" for item in walls],
                "No wall is placed inside this tile yet.",
            )
        )
        if any(_of_earlier(item, tile) for item in walls):
            # Spec FR-019: a wall that continues across a seam starts at the end it continues.
            paragraphs.append(CONTINUE_AT_THE_END)
    elif seat == "portals":
        paragraphs.append(_map_edges(team, tile, seat))
        if not again:
            if walls and portals:
                what = (
                    "the tile with every wall inside it, and the portals already placed, "
                    "drawn and labelled."
                )
            elif walls:
                what = "the tile with every wall inside it drawn and labelled."
            else:
                what = "the tile with the portals already placed, drawn and labelled."
            if walls or portals:
                shown = _Shown(walls=walls, portals=portals)
                was_drawn = await prepared.drawn(tile, shown, what)
            else:
                await prepared.plain(tile, "the tile with the grid.")
        paragraphs.append(
            _listed(
                "Walls inside this tile:",
                [f"- {w.id}: {_where(w)}, {w.state}, {_whose(w, tile)}" for w in walls],
                "No wall is placed inside this tile.",
            )
        )
        paragraphs.append(
            _listed(
                "Portals already placed inside this tile:",
                [f"- {item.id}: {_where(item)}{_of_earlier(item, tile)}" for item in portals],
                "No portal is placed inside this tile yet.",
            )
        )
        if any(_of_earlier(item, tile) for item in portals):
            paragraphs.append(_already_placed("portals", drawn=was_drawn))
    elif seat == "lights":
        if not again:
            await prepared.plain(tile, "the tile, enlarged, with the grid.")
            if lights:
                # The tile itself is the picture before this one, so nothing is given in its
                # place when this one cannot be made.
                what = "the tile with the light sources already placed, drawn and labelled."
                was_drawn = await prepared.drawn(tile, _Shown(lights=lights), what, or_plain=False)
                if not was_drawn:
                    paragraphs.append(LIGHTS_NOT_DRAWN)
        paragraphs.append(
            _listed(
                "Light sources already placed inside this tile:",
                [f"- {item.id}: {_where(item)}{_of_earlier(item, tile)}" for item in lights],
                "No light source is placed inside this tile yet.",
            )
        )
        if any(_of_earlier(item, tile) for item in lights):
            paragraphs.append(_already_placed("light sources", drawn=was_drawn))
    else:
        paragraphs.append(_map_edges(team, tile, seat))
        paragraphs.append(
            _listed(
                "Items inside this tile:",
                [
                    f"- {_KIND[item.kind]} {item.id}: {_where(item)}, {item.state}, "
                    f"{_whose(item, tile)}"
                    for item in here
                ],
                "No item is placed inside this tile.",
            )
        )
        if sent_back:
            names = team.names
            paragraphs.append(
                _listed(
                    "In the round before, this was sent back:",
                    [f"- {names[role]}: {what}" for role, what in sent_back.items()],
                    "",
                )
            )

    closing: list[str] = []
    if again and sent_back is not None:
        closing.append(team.prompts.again.strip())
        fix = sent_back.get(actor.agent)
        if fix:
            closing.append(f"The reviewer asks you to fix: {fix}")
    entry = prepared.entry(*paragraphs)
    text = "\n\n".join((entry.text, *closing))
    return UserEntry(text=text, images=entry.images)
