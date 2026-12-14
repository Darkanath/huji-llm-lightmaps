"""The team's graph: the brief, each tile worked on by the four roles, the final check
(orchestrated trace, task T032; research R6; its data-model.md section 4).

```text
START → brief → next_tile ─┬→ role ⟲ ──→ review ─┬→ next_tile        (accepted, or failed)
                           │                     └→ role             (sent back: round + 1)
                           └→ final_check → END                       (no tile left)
```

Each node holds one conversation (``tracer.team.conversation``): it tells the screen the
phase, prepares what the conversation is handed (``tracer.team.handover``), runs it, and
routes on what it came to.

- ``brief``: the orchestrator reads the whole map and writes the brief.
- ``next_tile``: the next tile, in round 1, with the walls, portals and light-sources roles
  to work.
- ``role``: the first role still to work. It routes to itself while roles remain.
- ``review``: the reviewer. Accepted: the next tile. Sent back: the named roles work again,
  in the usual order, in the next round; the last round cannot send back.
- ``final_check``: the orchestrator over the whole map; ``end_check`` ends the trace.

**A conversation that fails** (its steps ran out, or its output stayed unusable): for a role
or the reviewer the tile fails alone. The feed says so in a line that is never left out, the
roles after it still work, the reviewer still reviews, and the tile is recorded as failed
whatever the reviewer does; when it is the reviewer that fails, the tile's items stay
provisional (spec FR-052). The line is one of the fixed sentences of
``tracer.trace.reasons``. For the brief or the final check the trace ends as failed (spec
FR-053).

**The feed's parts**: the brief, each tile and the final check each have an allowance; when
a part ends, one line says how many lines it left out, when any were (research R12).

Nothing here changes the map: only a conversation's action handlers do.
"""

from typing import Any, Final, cast

from langgraph.graph import (  # pyright: ignore[reportMissingTypeStubs]
    END,
    START,
    StateGraph,
)

from tracer.config import RoleName
from tracer.fixed import TEAM_ROLE_ORDER
from tracer.team.actor import Actor
from tracer.team.conversation import Ran, run_conversation
from tracer.team.handover import hand_over
from tracer.team.parts import INTERRUPTED, Failure, FailureCause, HeldConversation, Team
from tracer.team.state import Brief, TeamState, beginning
from tracer.trace.calls import failed
from tracer.trace.reasons import Cause, tile_failed

PLACING_ROLES: Final[tuple[RoleName, ...]] = cast(
    tuple[RoleName, ...], tuple(role for role in TEAM_ROLE_ORDER if role != "reviewer")
)
"""The roles that place, in the order they work on a tile; the reviewer follows them."""

_CAUSES: Final[dict[str, Cause]] = {
    "out_of_steps": Cause.STEP_LIMIT,
    "unusable_output": Cause.OUTPUT_UNUSABLE,
}


class _Nodes:
    """The five nodes of one trace's graph."""

    def __init__(self, team: Team) -> None:
        self.team = team

    async def _hold(
        self, actor: Actor, brief: Brief | None, sent_back: dict[str, str] | None = None
    ) -> Ran:
        """One conversation: the phase, what it is handed, and the conversation itself."""
        team = self.team
        team.enter(actor)
        started = team.clock.now()
        try:
            first = await hand_over(team, actor, brief=brief, sent_back=sent_back)
            ran = await run_conversation(
                team, actor, system=team.system_prompt(actor), hand_over=first
            )
        except BaseException:
            # The trace ends here, whatever ends it: keep what the conversation got to.
            steps = len({call.step for call in team.calls.model if call.actor == actor})
            team.conversations.append(
                HeldConversation(actor, started, team.clock.now(), steps, INTERRUPTED)
            )
            raise
        team.conversations.append(
            HeldConversation(
                actor, started, team.clock.now(), ran.steps, ran.outcome, dict(ran.fixes)
            )
        )
        return ran

    def _fail_tile(self, actor: Actor, ran: Ran) -> None:
        """A conversation of a tile failed: record it and say so, in a line never left out."""
        team = self.team
        assert actor.tile is not None and actor.round is not None
        progress = team.progress[actor.tile]
        progress.outcome = "failed"
        cause = cast(FailureCause, ran.outcome)
        progress.failed_by.append(Failure(actor.agent, actor.round, cause))
        team.say(
            tile_failed(
                cause,
                team.by(actor),
                tile=None if len(team.tiles) == 1 else actor.tile,
                steps=team.steps_of(actor) if cause == "out_of_steps" else None,
            )
        )

    # --- the nodes ----------------------------------------------------------------------------

    async def brief(self, state: TeamState) -> dict[str, Any]:
        del state
        team = self.team
        ran = await self._hold(Actor("orchestrator", "brief"), None)
        if ran.brief is None:
            team.halt(failed(_CAUSES[ran.outcome]))
        team.brief = ran.brief
        team.end_part()
        return {"brief": ran.brief}

    async def next_tile(self, state: TeamState) -> dict[str, Any]:
        index = state["tile_index"] + 1
        if index < len(self.team.tiles):
            self.team.progress[index + 1].rounds = 1
        return {"tile_index": index, "round": 1, "to_work": list(PLACING_ROLES), "fixes": {}}

    async def role(self, state: TeamState) -> dict[str, Any]:
        role, *rest = state["to_work"]
        actor = Actor(role, "tile", tile=state["tile_index"] + 1, round=state["round"])
        ran = await self._hold(actor, state["brief"], state["fixes"] or None)
        if ran.outcome != "done":
            self._fail_tile(actor, ran)
        return {"to_work": rest}

    async def review(self, state: TeamState) -> dict[str, Any]:
        team = self.team
        number = state["tile_index"] + 1
        actor = Actor("reviewer", "tile", tile=number, round=state["round"])
        ran = await self._hold(actor, state["brief"], state["fixes"] or None)
        progress = team.progress[number]
        if ran.outcome == "sent_back":
            progress.rounds += 1
            again = [role for role in PLACING_ROLES if role in ran.fixes]
            return {"round": state["round"] + 1, "to_work": again, "fixes": dict(ran.fixes)}
        if ran.outcome != "accepted":
            self._fail_tile(actor, ran)
        elif progress.outcome == "pending":
            progress.outcome = "accepted"
        team.end_part()
        return {"to_work": [], "fixes": {}}

    async def final_check(self, state: TeamState) -> dict[str, Any]:
        team = self.team
        ran = await self._hold(Actor("orchestrator", "final_check"), state["brief"])
        if ran.outcome != "check_ended":
            team.halt(failed(_CAUSES[ran.outcome]))
        team.end_part()
        return {"final_check_done": True}


def _after_next_tile(team: Team) -> Any:
    def route(state: TeamState) -> str:
        return "role" if state["tile_index"] < len(team.tiles) else "final_check"

    return route


def _after_role(state: TeamState) -> str:
    return "role" if state["to_work"] else "review"


def _after_review(state: TeamState) -> str:
    return "role" if state["to_work"] else "next_tile"


def recursion_limit(team: Team) -> int:
    """The most steps of the graph a trace can take: the brief, for each tile its start and,
    in each round, three roles and the review, then the step that finds no tile left, the
    final check, and one to spare."""
    rounds = team.settings.team.review_rounds
    return 1 + len(team.tiles) * (1 + rounds * (len(PLACING_ROLES) + 1)) + 3


async def run_team(team: Team) -> TeamState:
    """Run one trace of the team from the brief to ``end_check``.

    Returns the final state when the final check ended. Leaves by the trace's ``halt`` when
    a node or a conversation ended the trace, and by ``CancelledError`` when its task is
    cancelled.
    """
    nodes = _Nodes(team)
    builder = StateGraph(TeamState)
    builder.add_node("brief", nodes.brief)  # pyright: ignore[reportUnknownMemberType]
    builder.add_node("next_tile", nodes.next_tile)  # pyright: ignore[reportUnknownMemberType]
    builder.add_node("role", nodes.role)  # pyright: ignore[reportUnknownMemberType]
    builder.add_node("review", nodes.review)  # pyright: ignore[reportUnknownMemberType]
    builder.add_node("final_check", nodes.final_check)  # pyright: ignore[reportUnknownMemberType]
    builder.add_edge(START, "brief")
    builder.add_edge("brief", "next_tile")
    builder.add_conditional_edges("next_tile", _after_next_tile(team), ["role", "final_check"])
    builder.add_conditional_edges("role", _after_role, ["role", "review"])
    builder.add_conditional_edges("review", _after_review, ["role", "next_tile"])
    builder.add_edge("final_check", END)
    graph = builder.compile()  # pyright: ignore[reportUnknownMemberType]
    final = await graph.ainvoke(  # pyright: ignore[reportUnknownMemberType]
        beginning(), config={"recursion_limit": recursion_limit(team)}
    )
    return cast(TeamState, final)
