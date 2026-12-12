"""The agent's state: everything the graph routes on (task T022; data-model.md section 3).

What is not state for routing (the event queue, the committed items, the cost, the calls kept
for the record) is not here: the nodes reach it through ``tracer.agent.graph.Agent``.
"""

import operator
from typing import Annotated, TypedDict

from tracer.adapters.base import Entry, ModelTurn, UserEntry


class AgentState(TypedDict):
    """The graph's state."""

    phase_index: int
    """The current phase, from 0; -1 before the first phase is entered. Set by ``enter_phase``."""
    phases_reported: int
    """How many phases have been reported to the screen. ``enter_phase`` and ``finish``."""
    step_count: int
    """How many times the model has been called, a correction included. ``call_model``."""
    corrections_used: int
    """Corrections asked for in a row; back to 0 after a usable answer. ``act``."""
    conversation: Annotated[list[Entry], operator.add]
    """Every entry so far. Append-only: a node returns the entries it adds."""
    pending: ModelTurn | None
    """The last answer, awaiting action. ``call_model`` sets it, ``act`` clears it."""
    phase_ended: bool
    """The model ended the phase in the step just acted on. ``act`` sets, ``enter_phase``
    clears."""
    finished: bool
    """The model declared the pass finished. ``act``."""


def initial_state(first_view: UserEntry) -> AgentState:
    """The state a trace begins with: the first view of the map, and nothing done."""
    return AgentState(
        phase_index=-1,
        phases_reported=0,
        step_count=0,
        corrections_used=0,
        conversation=[first_view],
        pending=None,
        phase_ended=False,
        finished=False,
    )
