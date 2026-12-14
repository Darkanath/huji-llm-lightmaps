"""Who is acting, and the texts the user reads about it (orchestrated trace, task T025; its
data-model.md section 7; research R3).

Every event, feed line, kept call and history entry of the team carries an actor. The user is
shown the actor as text composed here from the configuration: the role's configured name,
then ", tile N" when the map has more than one tile. That text is the ``by`` of the contract's
events and the prefix of a note and of a tool call's request summary. The phase the user reads
is composed here too, from the texts of ``[tracer.team.phases]``.

Nothing here knows a provider, a model or a prompt, and no name of a role is written here.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from tracer.config import TeamPhases

type AgentName = Literal["orchestrator", "walls", "portals", "lights", "reviewer"]
type Part = Literal["brief", "tile", "final_check"]


@dataclass(frozen=True, slots=True)
class Actor:
    """An agent of the team at one place of a trace: the orchestrator in the brief or in the
    final check, or one of the four roles on a tile in a round of review."""

    agent: AgentName
    part: Part
    tile: int | None = None
    """The tile's number, from 1; none for the brief and the final check."""
    round: int | None = None
    """The round of review, from 1; none for the brief and the final check."""

    def __post_init__(self) -> None:
        on_tile = self.part == "tile"
        sound = (
            (self.agent != "orchestrator" and self.tile is not None and self.round is not None)
            and (self.tile >= 1 and self.round >= 1)
            if on_tile
            else (self.agent == "orchestrator" and self.tile is None and self.round is None)
        )
        if not sound:
            raise ValueError(
                f"no such actor: {self.agent} in {self.part}, tile {self.tile}, round {self.round}"
            )


def _on_a_tile_that_exists(actor: Actor, tiles: int) -> None:
    if actor.tile is not None and actor.tile > tiles:
        raise ValueError(f"the actor is on tile {actor.tile} of {tiles}")


def by_text(actor: Actor, names: Mapping[str, str], tiles: int) -> str:
    """Who the user is told acted: the configured name of the actor's agent and, when the map
    has more than one tile and the actor is on one, the tile. ``names`` gives each agent's
    configured name; ``tiles`` is how many tiles the map was cut into."""
    _on_a_tile_that_exists(actor, tiles)
    name = names[actor.agent]
    return name if actor.tile is None or tiles == 1 else f"{name}, tile {actor.tile}"


def phase_of(
    actor: Actor, phases: TeamPhases, names: Mapping[str, str], tiles: int
) -> tuple[str, int, int]:
    """The phase the user is shown while this actor works: its name, its position and the
    total. Positions are the brief, each tile and the final check, so the total is known when
    the trace starts; the phase is sent again at the tile's position each time the role at
    work changes (research R3). A role in a later round of review is shown as working again.
    """
    _on_a_tile_that_exists(actor, tiles)
    total = tiles + 2
    if actor.part == "brief":
        return phases.brief, 1, total
    if actor.part == "final_check" or actor.tile is None or actor.round is None:
        return phases.final_check, total, total
    role = names[actor.agent]
    if tiles == 1:
        name = _filled(phases.tile_alone, role=role)
    else:
        name = _filled(phases.tile, tile=str(actor.tile), tiles=str(tiles), role=role)
    if actor.round > 1:
        name = _filled(phases.again, phase=name)
    return name, actor.tile + 1, total


def _filled(text: str, **values: str) -> str:
    """The text with each ``{place}`` replaced once, in one pass: a value that itself holds
    braces is shown as written."""
    parts: list[str] = []
    rest = text
    while rest:
        found = min(
            ((rest.find(f"{{{name}}}"), name) for name in values if f"{{{name}}}" in rest),
            default=None,
        )
        if found is None:
            parts.append(rest)
            break
        at, name = found
        parts.extend((rest[:at], values[name]))
        rest = rest[at + len(name) + 2 :]
    return "".join(parts)
