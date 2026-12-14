"""What the team's graphs work with besides their states (orchestrated trace; research R6,
R12, R13; its data-model.md sections 2, 6 and 7).

``Team`` holds one trace's parts: the settings, the limits of this trace, each agent's model,
the toolbox, the store, the clock, the events, the items on the map, the cost, the kept
calls, the tiles, the prompts and the feed budget. ``ConversationParts`` is what the shared
step (``tracer.agent.step``) is given for one conversation: the same parts, with the model
and adapter of the conversation's agent, the team's cap, the actor, and a feed that says who
speaks and stays within the budget.

**The feed.** Every line of a trace of the team goes through here:

- a note, a provider's reasoning line and a tool call are *droppable*: sent with who speaks
  in front while the part of the trace has room, counted as left out after that;
- a change, a removal and an opened wall are events of their own that the screen shows as
  lines; ``Team.count_kept_line`` counts each against the part, and they are always sent;
- a failed tile and the count of lines left out are said by ``Team.say``, always sent.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Final, Literal, NoReturn

from tracer.adapters.base import ModelAdapter
from tracer.agent.toolbox_actions import Supplied
from tracer.clock import Clock
from tracer.config import ModelSettings, Settings, TeamLimits
from tracer.maps.images import CellRange
from tracer.store import Store
from tracer.team.actions import Seat, seat_of
from tracer.team.actor import Actor, AgentName, by_text, phase_of
from tracer.team.checks import Bounds
from tracer.team.feed import FeedBudget
from tracer.team.looked import Area, Double, NearMiss, Unconnected, pixels_per_cell
from tracer.team.state import Brief
from tracer.team.tiles import Tile
from tracer.toolbox import Toolbox
from tracer.trace.calls import Calls, Ending
from tracer.trace.cost import CostMeter
from tracer.trace.events import EventQueue
from tracer.trace.items import Doer, MapItems
from tracer.trace.reasons import TileFailure

AGENTS: Final[tuple[AgentName, ...]] = ("orchestrator", "walls", "portals", "lights", "reviewer")
"""The five agents of the team."""

# --- the prompts ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TeamPrompts:
    """The system prompt of each seat, with the limits of the configuration put in, and the
    text a placing role is given after a send-back."""

    brief: str
    walls: str
    portals: str
    lights: str
    reviewer: str
    final_check: str
    again: str

    def of(self, seat: Seat) -> str:
        """The system prompt of a seat."""
        prompts: dict[Seat, str] = {
            "brief": self.brief,
            "walls": self.walls,
            "portals": self.portals,
            "lights": self.lights,
            "reviewer": self.reviewer,
            "final_check": self.final_check,
        }
        return prompts[seat]


_PLACEHOLDER: Final = re.compile(r"\{([a-z_]+)\}")


def read_team_prompts(settings: Settings) -> TeamPrompts:
    """The seven prompts of the team, read from their files.

    A prompt states the limits of the configuration, so that the model can pace itself
    (the team's actions contract, "Limits the model is told"): ``{steps}`` is replaced by the
    steps of that conversation, ``{max_actions_per_step}`` by the most actions in one
    step and ``{max_brief_chars}`` by the most characters of a brief. Any other ``{name}`` is
    a ``ValueError`` that names the file: a misspelt place would otherwise reach the model
    as it stands.
    """
    team = settings.team

    def read(path: Path, steps: int) -> str:
        values = {
            "steps": str(steps),
            "max_actions_per_step": str(settings.max_actions_per_step),
            "max_brief_chars": str(team.max_brief_chars),
        }

        def fill(match: re.Match[str]) -> str:
            name = match.group(1)
            if name not in values:
                raise ValueError(
                    f"{path}: {{{name}}} is not a limit the prompt can state; the limits "
                    f"are {', '.join(values)}"
                )
            return values[name]

        return _PLACEHOLDER.sub(fill, path.read_text(encoding="utf-8"))

    role, check = team.steps_per_conversation, team.final_check_steps
    return TeamPrompts(
        brief=read(team.orchestrator.prompt_brief_path, role),
        walls=read(team.walls.prompt_path, role),
        portals=read(team.portals.prompt_path, role),
        lights=read(team.lights.prompt_path, role),
        reviewer=read(team.reviewer.prompt_path, role),
        final_check=read(team.orchestrator.prompt_final_check_path, check),
        again=read(team.orchestrator.prompt_again_path, role),
    )


# --- a tile's progress ------------------------------------------------------------------------

type FailureCause = TileFailure


@dataclass(frozen=True, slots=True)
class Failure:
    """A conversation of a tile that failed."""

    role: str
    round: int
    cause: FailureCause


@dataclass(slots=True)
class TileProgress:
    """What became of a tile (data-model.md section 2)."""

    outcome: Literal["pending", "accepted", "failed"] = "pending"
    failed_by: list[Failure] = field(default_factory=list[Failure])
    rounds: int = 0
    """Rounds of review that started."""


# --- a conversation, as it is kept ------------------------------------------------------------

INTERRUPTED: Final = "interrupted"
"""The outcome kept of a conversation that the trace's ending cut short: a stop, a limit of
the trace, a failure of a provider or of the toolbox."""


@dataclass(frozen=True, slots=True)
class HeldConversation:
    """One conversation of the trace, for the record: who held it, from when to when on the
    trace's clock (its hand-over included), how many times its model was called, and what
    it came to."""

    actor: Actor
    started: float
    ended: float
    steps: int
    outcome: str
    """An outcome of ``tracer.team.conversation``, or ``INTERRUPTED``."""
    sent_back: Mapping[str, str] = field(default_factory=dict[str, str])
    """What a reviewer sent back, by role."""


# --- what an ending skipped -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PushedBack:
    """What a conversation's first ending was answered with (spec FR-019a): for the record.
    Each list is the short one the model was given, with how many more there were."""

    areas: tuple[Area, ...] = ()
    """The areas with items that the conversation was not shown closely."""
    more_areas: int = 0
    near_misses: tuple[NearMiss, ...] = ()
    """The ends of walls that nearly meet another wall: of the walls role's own walls, or,
    for the final check, of any wall on the map."""
    more_near_misses: int = 0
    unconnected: tuple[Unconnected, ...] = ()
    """The ends of earlier tiles' walls inside the walls role's tile with nothing connected
    (spec FR-019)."""
    more_unconnected: int = 0
    doubles: tuple[Double, ...] = ()
    """The items that overlap along their length, told to a reviewer or the final check."""
    more_doubles: int = 0


# --- the team ---------------------------------------------------------------------------------


@dataclass(slots=True)
class Team:
    """One trace of the team: its parts, its settings and what it has come to."""

    settings: Settings
    limits: TeamLimits
    """The cap and the time limit of this trace: the unsegmented pair for a map of one tile;
    otherwise the segmented fixed part and one part per tile (research R11)."""
    models: dict[AgentName, ModelSettings]
    """The model of each agent: the one the user picked, unless its role has its own."""
    adapter_for: Callable[[Actor], ModelAdapter]
    """The adapter of an actor's model."""
    toolbox: Toolbox
    store: Store
    clock: Clock
    events: EventQueue
    items: MapItems
    cost: CostMeter
    calls: Calls
    supplied: Supplied
    """The working image and the confirmed grid, given to every toolbox call."""
    columns: int
    rows: int
    tiles: tuple[Tile, ...]
    prompts: TeamPrompts
    halt: Callable[[Ending], NoReturn]
    """Decide the trace's ending and leave the graphs."""
    budget: FeedBudget = field(init=False)
    progress: dict[int, TileProgress] = field(init=False)
    """What became of each tile, by its number."""
    brief: Brief | None = None
    """The brief, once written: for the record."""
    conversations: list[HeldConversation] = field(default_factory=list[HeldConversation])
    """Every conversation begun, in order: for the record."""
    looks: dict[Actor, list[CellRange]] = field(default_factory=dict[Actor, list[CellRange]])
    """What each conversation was shown closely: the range of cells of every picture it was
    given, hand-over included, at ``close_look_px_per_cell`` or more (spec FR-019a)."""
    pushed_back: dict[Actor, PushedBack] = field(default_factory=dict[Actor, PushedBack])
    """What the first ending of a conversation was answered with, when it was."""

    def __post_init__(self) -> None:
        team = self.settings.team
        self.budget = FeedBudget(
            max_lines=self.settings.max_feed_lines,
            brief_share=team.feed_share_brief,
            final_share=team.feed_share_final_check,
            tiles=len(self.tiles),
        )
        self.progress = {tile.number: TileProgress() for tile in self.tiles}

    # --- who and where ------------------------------------------------------------------------

    @property
    def names(self) -> Mapping[str, str]:
        """The configured name of each agent."""
        team = self.settings.team
        return {
            "orchestrator": team.orchestrator.name,
            "walls": team.walls.name,
            "portals": team.portals.name,
            "lights": team.lights.name,
            "reviewer": team.reviewer.name,
        }

    def by(self, actor: Actor) -> str:
        """Who the user is told acted."""
        return by_text(actor, self.names, len(self.tiles))

    def doer(self, actor: Actor, step: int) -> Doer:
        """The actor as the items on the map note it."""
        return Doer(actor, step, self.by(actor))

    def tile_of(self, actor: Actor) -> Tile | None:
        """The tile an actor works on; none for the brief and the final check."""
        return None if actor.tile is None else self.tiles[actor.tile - 1]

    @property
    def image(self) -> Bounds:
        """The working image, in cells."""
        return Bounds(0, 0, self.columns, self.rows)

    def steps_of(self, actor: Actor) -> int:
        """The most model calls of this actor's conversation."""
        team = self.settings.team
        return (
            team.final_check_steps if actor.part == "final_check" else team.steps_per_conversation
        )

    def saw(self, actor: Actor, shown: CellRange, png: bytes) -> None:
        """``actor``'s conversation is given the numbered picture ``png``, which shows
        ``shown``: keep the range when the picture shows its cells closely."""
        if pixels_per_cell(png, shown) >= self.settings.team.close_look_px_per_cell:
            self.looks.setdefault(actor, []).append(shown)

    def system_prompt(self, actor: Actor) -> str:
        return self.prompts.of(seat_of(actor))

    # --- phases and the feed ------------------------------------------------------------------

    def enter(self, actor: Actor) -> None:
        """Tell the screen which phase the trace is in now (research R3)."""
        name, position, total = phase_of(
            actor, self.settings.team.phases, self.names, len(self.tiles)
        )
        self.events.emit_phase_started(name, position, total)

    def position(self, actor: Actor) -> int:
        """The position of the phase this actor works in, kept with its model calls."""
        return phase_of(actor, self.settings.team.phases, self.names, len(self.tiles))[1]

    def note(self, actor: Actor, text: str) -> None:
        """A note or a reasoning line of ``actor``: sent while the part has room."""
        if self.budget.droppable():
            self.events.emit_reasoning(f"{self.by(actor)}: {text}")

    def tool_line(
        self,
        actor: Actor,
        tool: str,
        request_summary: str,
        outcome: Literal["succeeded", "failed"],
        outcome_summary: str,
    ) -> None:
        """The line of an action of ``actor``: sent while the part has room."""
        if self.budget.droppable():
            self.events.emit_tool_call(
                tool, f"{self.by(actor)}: {request_summary}", outcome, outcome_summary
            )

    def count_kept_line(self) -> None:
        """A change, a removal or an opened wall is about to be sent: count its line."""
        self.budget.kept()

    def say(self, text: str) -> None:
        """A line that is never left out: a failed tile."""
        self.budget.kept()
        self.events.emit_reasoning(text)

    def end_part(self) -> None:
        """The brief, a tile or the final check is over: say how many lines were left out,
        when any were, and pass on what the part did not use."""
        left_out = self.budget.end_part()
        if left_out:
            lines = "line was" if left_out == 1 else "lines were"
            self.events.emit_reasoning(
                f"{left_out} more {lines} left out of this feed here; the trace record has "
                "them all."
            )


# --- one conversation's parts -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TeamFeed:
    """The feed of one conversation: who speaks in front, within the part's allowance."""

    team: Team
    actor: Actor

    def reasoning(self, text: str) -> None:
        self.team.note(self.actor, text)

    def tool_call(
        self,
        tool: str,
        request_summary: str,
        outcome: Literal["succeeded", "failed"],
        outcome_summary: str,
    ) -> None:
        self.team.tool_line(self.actor, tool, request_summary, outcome, outcome_summary)


@dataclass(frozen=True, slots=True)
class ConversationParts:
    """What the shared step is given for one conversation of the team
    (``tracer.agent.step.StepParts``)."""

    team: Team
    actor: Actor

    @property
    def settings(self) -> Settings:
        return self.team.settings

    @property
    def model(self) -> ModelSettings:
        return self.team.models[self.actor.agent]

    @property
    def adapter(self) -> ModelAdapter:
        return self.team.adapter_for(self.actor)

    @property
    def budget_cap(self) -> Decimal:
        return self.team.limits.budget_cap

    @property
    def feed(self) -> TeamFeed:
        return TeamFeed(self.team, self.actor)

    @property
    def toolbox(self) -> Toolbox:
        return self.team.toolbox

    @property
    def store(self) -> Store:
        return self.team.store

    @property
    def clock(self) -> Clock:
        return self.team.clock

    @property
    def committed(self) -> MapItems:
        return self.team.items

    @property
    def cost(self) -> CostMeter:
        return self.team.cost

    @property
    def calls(self) -> Calls:
        return self.team.calls

    @property
    def supplied(self) -> Supplied:
        return self.team.supplied

    @property
    def halt(self) -> Callable[[Ending], NoReturn]:
        return self.team.halt
