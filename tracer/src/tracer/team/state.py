"""The states the team's two graphs route on (orchestrated trace; its data-model.md sections
4 and 5).

Everything that is not routing (the events, the items on the map, the cost, the kept calls,
the feed budget) is not here: the nodes reach it through ``tracer.team.parts.Team``.
"""

import operator
from dataclasses import dataclass
from typing import Annotated, Literal, TypedDict

from tracer.adapters.base import Entry, ModelTurn, UserEntry
from tracer.config import RoleName

type Ended = Literal["done", "brief_written", "accepted", "sent_back", "check_ended"]
"""How a conversation ended by an action of its model."""
type Outcome = Ended | Literal["out_of_steps", "unusable_output"]
"""What a conversation gives the team graph: one of the endings, or one of the two ways it
can fail. For a role or a reviewer a failure fails the tile; for the brief or the final check
it ends the trace as failed (spec FR-052, FR-053)."""


@dataclass(frozen=True, slots=True)
class Brief:
    """What the orchestrator read off the whole map, given to every later conversation."""

    style: str
    walls: str
    portals: str
    lights: str
    leave_out: str


class Conversation(TypedDict):
    """The state of one conversation: the single agent's, without its phases."""

    step_count: int
    """Model calls so far, corrections included."""
    corrections_used: int
    """Corrections asked for in a row; back to 0 after a usable answer."""
    conversation: Annotated[list[Entry], operator.add]
    """Every entry so far, append-only. Starts with the hand-over."""
    pending: ModelTurn | None
    """The last answer, awaiting action."""
    ended: Outcome | None
    """None while the conversation goes on; then how it ended, or how it failed."""
    told_skipped: bool
    """The first ending was answered with what the conversation skipped (spec FR-019,
    FR-019a); the next ending is accepted."""


def opening(hand_over: UserEntry) -> Conversation:
    """The state a conversation begins with: what it is handed, and nothing done."""
    return Conversation(
        step_count=0,
        corrections_used=0,
        conversation=[hand_over],
        pending=None,
        ended=None,
        told_skipped=False,
    )


class TeamState(TypedDict):
    """The state of the team graph: where the trace is."""

    tile_index: int
    """The current tile, from 0; -1 during the brief."""
    round: int
    """The round of review of the current tile, from 1."""
    to_work: list[RoleName]
    """The roles still to work in this round, in order."""
    fixes: dict[str, str]
    """What the reviewer sent back, by role; empty in round 1."""
    brief: Brief | None
    """Set by the ``brief`` node, read by every later node."""
    final_check_done: bool
    """The orchestrator ended its check."""


def beginning() -> TeamState:
    """The state a trace of the team begins with."""
    return TeamState(
        tile_index=-1, round=1, to_work=[], fixes={}, brief=None, final_check_done=False
    )
