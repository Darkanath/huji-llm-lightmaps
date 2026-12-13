"""Who is acting (orchestrated trace; data-model.md section 7).

Every event, feed line, kept call and history entry of the team carries an actor. Nothing
here knows a provider, a model or a prompt.
"""

from dataclasses import dataclass
from typing import Literal

type AgentName = Literal["orchestrator", "walls", "portals", "lights", "reviewer"]
type Part = Literal["brief", "tile", "final_check"]


@dataclass(frozen=True, slots=True)
class Actor:
    """An agent of the team at one place of a trace."""

    agent: AgentName
    part: Part
    tile: int | None = None
    """The tile's number, from 1; none for the brief and the final check."""
    round: int | None = None
    """The round of review, from 1; none for the brief and the final check."""
