"""The agent's graph: the configured phases in order, each a loop of ``call_model`` and ``act``
(task T022; plan.md "The agent"; data-model.md sections 3, 5 and 7).

```text
START → enter_phase → call_model → act ─┬─→ call_model     (more to do in this phase)
                                        ├─→ enter_phase    (the model ended the phase)
                                        └─→ END            (the model said it is finished)
```

- ``enter_phase`` reports the phase to the screen and appends the phase's prompt as a message.
- ``call_model`` counts a step, checks the step limit and makes the step's one model call
  (``tracer.agent.step.call_model``: retried as the settings say, with the pause on the
  injected clock; the call kept and its cost added; the provider's reasoning shown when
  that setting is on; the cap checked).
- ``act`` checks the answer's shape. An answer that fails is not acted on in any part: what
  was wrong is appended and the model is asked again, up to ``output_corrections`` times in a
  row. A usable answer's actions are carried out in order, each result appended, the feed
  lines emitted and the committed items placed. A toolbox action is carried out by
  ``tracer.agent.step.toolbox_action``.

The model call and the toolbox action are in ``tracer.agent.step`` because a conversation of
the team makes them too (research R6 of the orchestrated trace); the phases, the commits and
``finish`` are this graph's own.

**How a phase ends.** ``end_phase`` moves to the next phase once the step's actions are
carried out; in the last phase it is refused with a hint to finish. ``finish`` is accepted in
the last phase only (FR-031): in an earlier one it is refused with a hint to end the phase
first, and the rest of the answer is carried out as if it were not there. That holds beside
the ``end_phase`` that leads to the last phase too: the last phase is entered first. A phase
is reported only by ``enter_phase``, so a completed trace has entered every phase (FR-035).
Whatever follows an accepted ``finish`` in the same step is not carried out. Phases describe
and do not restrict otherwise: the system prompt and the list of actions are the same in
every request of a trace.

**How the graph is left early.** A node that finds the trace must end (a limit, the cap, a
provider or the toolbox failing, output that stays unusable) calls ``Agent.halt`` with the
ending, which does not return: the trace decides its ending there and the graph is left by
``Halted``. A stop from outside (a cancel, the reader going away, the limit on total time)
cancels the task that runs the graph, which abandons a model call, a pause or a toolbox call
in flight; the node notes the abandoned call and lets the cancellation pass.

Nothing here knows which provider is in use, and nothing here builds or keeps a draft.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Final, NoReturn, cast

from langgraph.graph import (  # pyright: ignore[reportMissingTypeStubs]
    END,
    START,
    StateGraph,
)

from tracer.adapters.base import (
    Entry,
    ModelAdapter,
    ToolResultEntry,
    UserEntry,
)
from tracer.agent import commit as commits
from tracer.agent.actions import (
    Action,
    CommitLights,
    CommitPortals,
    CommitWalls,
    EndPhase,
    Finish,
    OverlayGeometry,
    RequestedAction,
    Usable,
    offered_tools,
    parse_answer,
)
from tracer.agent.state import AgentState, initial_state
from tracer.agent.step import (
    EventFeed,
    FeedSink,
    call_model,
    correction,
    toolbox_action,
    why_unusable,
)
from tracer.agent.summaries import (
    shorten,
    summarise_not_carried_out,
    summarise_outcome,
    summarise_request,
)
from tracer.agent.toolbox_actions import Supplied
from tracer.clock import Clock
from tracer.config import ModelSettings, Settings
from tracer.store import Store
from tracer.toolbox import Toolbox
from tracer.trace.calls import Calls, Commit, CommitKind, Ending, failed
from tracer.trace.committed import CommittedItems, LightSource, Portal, Wall
from tracer.trace.cost import CostMeter
from tracer.trace.events import EventQueue
from tracer.trace.reasons import Cause


class Halted(Exception):
    """Raised by ``Agent.halt`` to leave the graph once the trace's ending is decided."""


@dataclass(slots=True)
class Agent:
    """What the nodes work with besides the state: the trace's parts and its settings."""

    settings: Settings
    model: ModelSettings
    """The model the user chose."""
    adapter: ModelAdapter
    toolbox: Toolbox
    store: Store
    clock: Clock
    events: EventQueue
    committed: CommittedItems
    cost: CostMeter
    calls: Calls
    supplied: Supplied
    """The working image and the confirmed grid, given to every toolbox call (FR-024)."""
    columns: int
    rows: int
    system_prompt: str
    phase_prompts: tuple[str, ...]
    """One for each configured phase, in order."""
    halt: Callable[[Ending], NoReturn]
    """Decide the trace's ending and leave the graph. It raises ``Halted``."""
    drawn: commits.DrawnDrafts = field(default_factory=commits.DrawnDrafts)
    """The drafts drawn over the map since the last commit: a commit of walls or portals is
    refused unless its items were drawn and looked at first (``tracer.agent.commit``)."""

    # What the shared step asks of any conversation (``tracer.agent.step.StepParts``), as the
    # single agent has it.

    @property
    def budget_cap(self) -> Decimal:
        """The single agent's cap: ``[tracer].budget_cap``."""
        return self.settings.budget_cap

    @property
    def actor(self) -> None:
        """The single agent's calls are kept without an actor."""
        return None

    @property
    def feed(self) -> FeedSink:
        """Every feed line goes to the trace's events as it is."""
        return EventFeed(self.events)


# --- the prompts ------------------------------------------------------------------------------

_PLACEHOLDER: Final = re.compile(r"\{([a-z_]+)\}")


def _plain(number: float) -> str:
    return str(int(number)) if float(number).is_integer() else str(number)


def read_prompts(settings: Settings) -> tuple[str, tuple[str, ...]]:
    """The system prompt and each phase's prompt, read from their files.

    The system prompt states the limits of the configuration, so that the model can pace
    itself: ``{step_limit}``, ``{max_actions_per_step}``, ``{max_trace_seconds}`` and
    ``{max_committed_items}`` are replaced by the settings. Any other ``{name}`` in it is a
    ``ValueError``: a misspelt place would otherwise reach the model as it stands. A phase's
    prompt is given as written.
    """
    values = {
        "step_limit": _plain(settings.step_limit),
        "max_actions_per_step": _plain(settings.max_actions_per_step),
        "max_trace_seconds": _plain(settings.max_trace_seconds),
        "max_committed_items": _plain(settings.max_committed_items),
    }

    def fill(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in values:
            raise ValueError(
                f"{settings.system_prompt_path}: {{{name}}} is not a limit the prompt can "
                f"state; the limits are {', '.join(values)}"
            )
        return values[name]

    system = _PLACEHOLDER.sub(fill, settings.system_prompt_path.read_text(encoding="utf-8"))
    phases = tuple(phase.prompt_path.read_text(encoding="utf-8") for phase in settings.phases)
    return system, phases


# --- what is said to the model that no toolbox action says ------------------------------------

_AFTER_FINISH: Final = "Not carried out: the trace was finished by an earlier action of this step."
_PHASE_ENDED: Final = "This phase is ended. What the next phase is for follows."
_PHASE_ALREADY_ENDED: Final = (
    "Not carried out: this phase was already ended by an earlier action of this step."
)
_LAST_PHASE: Final = (
    "Not carried out: this is the last phase, so there is no next one. When the whole map is "
    "done, use finish."
)
_NOT_THE_LAST_PHASE: Final = (
    "Not carried out: finish is accepted only in the last phase, and this is not the last "
    "phase. End this phase with end_phase first; what the next phase is for will follow."
)
_FINISHED: Final = "The trace is finished."


# --- the nodes --------------------------------------------------------------------------------


def _plural(count: int, singular: str) -> str:
    return f"{count} {singular}" if count == 1 else f"{count} {singular}s"


class _Nodes:
    """The three nodes of one trace's graph."""

    def __init__(self, agent: Agent) -> None:
        self.agent = agent
        self.tools = offered_tools()

    # --- enter_phase --------------------------------------------------------------------------

    async def enter_phase(self, state: AgentState) -> dict[str, Any]:
        agent = self.agent
        index = state["phase_index"] + 1
        phases = agent.settings.phases
        agent.events.emit_phase_started(phases[index].name, index + 1, len(phases))
        return {
            "phase_index": index,
            "phase_ended": False,
            "conversation": [UserEntry(text=agent.phase_prompts[index])],
        }

    # --- call_model ---------------------------------------------------------------------------

    async def call_model(self, state: AgentState) -> dict[str, Any]:
        agent = self.agent
        step = state["step_count"] + 1
        if step > agent.settings.step_limit:
            agent.halt(failed(Cause.STEP_LIMIT))
        turn = await call_model(
            agent,
            step=step,
            phase=state["phase_index"] + 1,
            system=agent.system_prompt,
            tools=self.tools,
            conversation=tuple(state["conversation"]),
        )
        return {"step_count": step, "pending": turn, "conversation": [turn.entry()]}

    # --- act ----------------------------------------------------------------------------------

    async def act(self, state: AgentState) -> dict[str, Any]:
        agent, settings = self.agent, self.agent.settings
        turn = state["pending"]
        assert turn is not None, "act follows call_model"
        parsed = (
            parse_answer(turn.tool_requests, settings.max_actions_per_step)
            if turn.stop == "actions"
            else None
        )
        if not isinstance(parsed, Usable):
            agent.calls.last_answer_was_unusable(why_unusable(turn, parsed))
            if state["corrections_used"] >= settings.output_corrections:
                agent.halt(failed(Cause.OUTPUT_UNUSABLE))
            return {
                "conversation": correction(turn, parsed),
                "corrections_used": state["corrections_used"] + 1,
                "pending": None,
            }

        step = state["step_count"]
        last_phase = state["phase_index"] == len(settings.phases) - 1
        entries: list[Entry] = []
        noted = False
        phase_ended = False
        finished = False

        def note(action: Action) -> None:
            # The step's note line: the first note among its toolbox actions and commits.
            nonlocal noted
            if not noted:
                noted = True
                agent.events.emit_reasoning(shorten(action.note, settings.max_note_chars))

        def not_carried_out(requested: RequestedAction[Action], said: str) -> None:
            action = requested.action
            entries.append(ToolResultEntry(requested.id, said, failed=True))
            if not isinstance(action, EndPhase | Finish):
                agent.events.emit_tool_call(action.name, summarise_request(action), "failed", said)

        for requested in parsed.actions:
            action = requested.action
            if finished:
                not_carried_out(requested, _AFTER_FINISH)
            elif isinstance(action, Finish):
                if last_phase:
                    finished = True
                    entries.append(ToolResultEntry(requested.id, _FINISHED))
                else:
                    entries.append(ToolResultEntry(requested.id, _NOT_THE_LAST_PHASE, failed=True))
            elif isinstance(action, EndPhase):
                if last_phase:
                    entries.append(ToolResultEntry(requested.id, _LAST_PHASE, failed=True))
                elif phase_ended:
                    entries.append(ToolResultEntry(requested.id, _PHASE_ALREADY_ENDED, failed=True))
                else:
                    phase_ended = True
                    entries.append(ToolResultEntry(requested.id, _PHASE_ENDED))
            elif isinstance(action, CommitWalls | CommitPortals | CommitLights):
                note(action)
                entries.append(self._commit(step, requested.id, action))
            else:
                note(action)
                entry = await toolbox_action(
                    agent, step=step, request_id=requested.id, action=action
                )
                if isinstance(action, OverlayGeometry) and not entry.failed:
                    # The picture goes back to the model with this answer's results: from
                    # its next answer on, these drafts have been looked at.
                    agent.drawn.drew(
                        step,
                        [Wall(w.id, (w.a.x, w.a.y), (w.b.x, w.b.y)) for w in action.walls],
                        [Portal(p.id, (p.a.x, p.a.y), (p.b.x, p.b.y)) for p in action.portals],
                    )
                entries.append(entry)
        for requested in parsed.beyond:
            said = summarise_not_carried_out(requested.action, settings.max_actions_per_step)
            not_carried_out(requested, said)

        return {
            "conversation": entries,
            "corrections_used": 0,
            "pending": None,
            "phase_ended": phase_ended,
            "finished": finished,
        }

    def _commit(
        self, step: int, request_id: str, action: CommitWalls | CommitPortals | CommitLights
    ) -> ToolResultEntry:
        """Commit a batch whole or refuse it whole. Only an accepted item reaches the screen,
        and it does so through the committed items' own hook, not from here."""
        agent, settings = self.agent, self.agent.settings
        limits = (agent.columns, agent.rows, settings.max_committed_items)
        looked: dict[str, Any] = {"drawn": agent.drawn, "step": step}
        kind: CommitKind
        if isinstance(action, CommitWalls):
            kind, singular = "walls", "wall"
            walls = [Wall(w.id, (w.a.x, w.a.y), (w.b.x, w.b.y)) for w in action.walls]
            ids = tuple(item.id for item in walls)
            result = commits.commit_walls(agent.committed, walls, *limits, **looked)
        elif isinstance(action, CommitPortals):
            kind, singular = "portals", "portal"
            portals = [Portal(p.id, (p.a.x, p.a.y), (p.b.x, p.b.y)) for p in action.portals]
            ids = tuple(item.id for item in portals)
            result = commits.commit_portals(agent.committed, portals, *limits, **looked)
        else:
            kind, singular = "lights", "light source"
            lights = [LightSource(s.id, (s.position.x, s.position.y)) for s in action.lights]
            ids = tuple(item.id for item in lights)
            result = commits.commit_lights(agent.committed, lights, *limits, **looked)

        if isinstance(result, commits.Accepted):
            agent.calls.add(Commit(step, kind, accepted=True, item_ids=ids))
            totals = result.totals
            text = (
                f"Committed {_plural(result.count, singular)}. On the map so far: "
                f"{_plural(totals.walls, 'wall')}, {_plural(totals.portals, 'portal')}, "
                f"{_plural(totals.lights, 'light source')}."
            )
            return ToolResultEntry(request_id, text)
        agent.calls.add(Commit(step, kind, accepted=False, refusal=result.reason))
        agent.events.emit_tool_call(
            action.name,
            summarise_request(action),
            "failed",
            summarise_outcome(action.name, False, {"message": result.reason}),
        )
        if result.limit_reached:
            agent.halt(failed(Cause.MOST_COMMITTED_ITEMS))
        return ToolResultEntry(request_id, result.reason, failed=True)


# --- the graph --------------------------------------------------------------------------------


def _after_act(state: AgentState) -> str:
    if state["finished"]:
        return END
    return "enter_phase" if state["phase_ended"] else "call_model"


def recursion_limit(settings: Settings) -> int:
    """The most steps of the graph a trace can take: two for each step of the model, one for
    each phase, the call that finds the step limit reached, and one to spare. The step limit
    always ends a trace first."""
    return 2 * settings.step_limit + len(settings.phases) + 2


async def run_graph(agent: Agent, first_view: UserEntry) -> AgentState:
    """Run one trace's graph from the first view of the map to ``finish``.

    Returns the final state when the model finished. Leaves by ``Halted`` when a node ended
    the trace through ``agent.halt``, and by ``CancelledError`` when its task is cancelled.
    """
    nodes = _Nodes(agent)
    builder = StateGraph(AgentState)
    builder.add_node("enter_phase", nodes.enter_phase)  # pyright: ignore[reportUnknownMemberType]
    builder.add_node("call_model", nodes.call_model)  # pyright: ignore[reportUnknownMemberType]
    builder.add_node("act", nodes.act)  # pyright: ignore[reportUnknownMemberType]
    builder.add_edge(START, "enter_phase")
    builder.add_edge("enter_phase", "call_model")
    builder.add_edge("call_model", "act")
    builder.add_conditional_edges("act", _after_act, ["call_model", "enter_phase", END])
    graph = builder.compile()  # pyright: ignore[reportUnknownMemberType]
    final = await graph.ainvoke(  # pyright: ignore[reportUnknownMemberType]
        initial_state(first_view), config={"recursion_limit": recursion_limit(agent.settings)}
    )
    return cast(AgentState, final)
