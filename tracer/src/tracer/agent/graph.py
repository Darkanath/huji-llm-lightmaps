"""The agent's graph: the configured phases in order, each a loop of ``call_model`` and ``act``
(task T022; plan.md "The agent"; data-model.md sections 3, 5 and 7).

```text
START → enter_phase → call_model → act ─┬─→ call_model     (more to do in this phase)
                                        ├─→ enter_phase    (the model ended the phase)
                                        └─→ END            (the model said it is finished)
```

- ``enter_phase`` reports the phase to the screen and appends the phase's prompt as a message.
- ``call_model`` counts a step, checks the step limit, calls the adapter (retried as the
  settings say, with the pause on the injected clock), keeps the call and adds its cost,
  shows the provider's reasoning when that setting is on, and checks the cap.
- ``act`` checks the answer's shape. An answer that fails is not acted on in any part: what
  was wrong is appended and the model is asked again, up to ``output_corrections`` times in a
  row. A usable answer's actions are carried out in order, each result appended, the feed
  lines emitted and the committed items placed.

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

import asyncio
import io
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Final, Literal, NoReturn, cast

from langgraph.graph import (  # pyright: ignore[reportMissingTypeStubs]
    END,
    START,
    StateGraph,
)
from PIL import Image

from tracer.adapters.base import (
    Entry,
    MediaType,
    ModelAdapter,
    ModelRequest,
    ModelTurn,
    Picture,
    ProviderFailure,
    ToolResultEntry,
    UserEntry,
)
from tracer.adapters.retry import call_with_retries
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
    Unusable,
    Usable,
    offered_tools,
    parse_answer,
)
from tracer.agent.state import AgentState, initial_state
from tracer.agent.summaries import (
    shorten,
    summarise_not_carried_out,
    summarise_outcome,
    summarise_request,
)
from tracer.agent.toolbox_actions import Supplied, ToolboxAction, call_for, result_for
from tracer.clock import Clock
from tracer.config import ModelSettings, Settings
from tracer.maps.images import reduce_for_model
from tracer.store import Store
from tracer.toolbox import (
    Toolbox,
    ToolboxError,
    ToolboxTimedOut,
    ToolboxUnreachable,
    ToolFailed,
    ToolOutcome,
)
from tracer.trace.calls import (
    CAPPED,
    Calls,
    Commit,
    CommitKind,
    Ending,
    ModelCall,
    ModelCallOutcome,
    ToolboxOutcome,
    failed,
)
from tracer.trace.calls import ToolboxAction as KeptToolboxAction
from tracer.trace.committed import CommittedItems, LightSource, Portal, Wall
from tracer.trace.cost import CostMeter, Usage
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

_NO_ACTION: Final = (
    "Your answer could not be used: it asks for no action. Every answer must ask for at least "
    "one action. When the whole map is done, use finish."
)
_NOT_CARRIED_OUT: Final = (
    "Not carried out: another action of this answer could not be used, so none of the answer "
    "was carried out. Ask again."
)
_CUT_OFF: Final = (
    "Not carried out: the answer was cut off before it was complete, so none of it was "
    "carried out. Ask again, with fewer actions in one answer."
)
_DID_NOT_STOP: Final = (
    "Not carried out: the answer did not end by asking for its actions, so none of it was "
    "carried out. Ask again."
)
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


def _correction(turn: ModelTurn, unusable: Unusable | None) -> list[Entry]:
    """What is appended after an answer that is not acted on: every request answered as not
    carried out, with what was wrong where something was; or, with no request, a message."""
    if not turn.tool_requests:
        return [UserEntry(text=_NO_ACTION)]
    if unusable is None:
        said = _CUT_OFF if turn.stop == "truncated" else _DID_NOT_STOP
        return [ToolResultEntry(request.id, said, failed=True) for request in turn.tool_requests]
    problems = {reason.position: reason.problem for reason in unusable.reasons}
    entries: list[Entry] = []
    for position, request in enumerate(turn.tool_requests, start=1):
        problem = problems.get(position)
        text = _NOT_CARRIED_OUT if problem is None else f"Not carried out. {problem}. Ask again."
        entries.append(ToolResultEntry(request.id, text, failed=True))
    return entries


# --- pictures ---------------------------------------------------------------------------------

_MEDIA_TYPES: Final[frozenset[str]] = frozenset({"image/png", "image/jpeg", "image/webp"})


def _picture(data: bytes, max_px: int) -> Picture:
    """A stored picture as the model is shown it: as stored when it is within ``max_px`` on
    both sides, reduced to that otherwise (research R8)."""
    with Image.open(io.BytesIO(data)) as image:
        image.load()
        media_type = Image.MIME.get(image.format or "", "")
        if max(image.size) <= max_px and media_type in _MEDIA_TYPES:
            return Picture(cast(MediaType, media_type), data)
        reduced = reduce_for_model(image, max_px)
    out = io.BytesIO()
    reduced.save(out, format="PNG")
    return Picture("image/png", out.getvalue())


# --- the nodes --------------------------------------------------------------------------------

_NO_USAGE: Final = Usage(
    input_tokens=0, cached_input_tokens=0, cache_write_tokens=0, output_tokens=0
)


class _Attempts:
    """The adapter, with each call counted and its start noted, for the calls kept."""

    def __init__(self, adapter: ModelAdapter, clock: Clock) -> None:
        self._adapter = adapter
        self._clock = clock
        self.count = 0
        self.started = clock.now()
        self.abandoned = False
        """A call was cancelled while it waited for its answer."""

    async def call(self, request: ModelRequest) -> ModelTurn:
        self.count += 1
        self.started = self._clock.now()
        try:
            return await self._adapter.call(request)
        except asyncio.CancelledError:
            self.abandoned = True
            raise

    async def aclose(self) -> None:
        await self._adapter.aclose()


def _cause(failure: ProviderFailure) -> Cause:
    if failure.kind == "refused":
        return Cause.REFUSAL
    if failure.key_not_accepted:
        return Cause.KEY_NOT_ACCEPTED
    if failure.timed_out:
        return Cause.TIMEOUT_AFTER_RETRIES
    return Cause.PROVIDER_ERROR_AFTER_RETRIES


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
        agent, settings = self.agent, self.agent.settings
        step = state["step_count"] + 1
        if step > settings.step_limit:
            agent.halt(failed(Cause.STEP_LIMIT))
        phase = state["phase_index"] + 1
        request = ModelRequest(
            provider_model=agent.model.provider_model,
            system=agent.system_prompt,
            tools=self.tools,
            conversation=tuple(state["conversation"]),
            effort=agent.model.effort,
            reasoning=settings.provider_reasoning,
            max_output_tokens=settings.max_output_tokens,
            timeout_seconds=settings.model_call_timeout_seconds,
        )
        attempts = _Attempts(agent.adapter, agent.clock)

        def keep(
            outcome: ModelCallOutcome, usage: Usage = _NO_USAGE, cost: Decimal = Decimal(0)
        ) -> None:
            agent.calls.add(
                ModelCall(
                    step=step,
                    phase=phase,
                    attempt=attempts.count,
                    started=attempts.started,
                    duration_seconds=agent.clock.now() - attempts.started,
                    outcome=outcome,
                    usage=usage,
                    cost=cost,
                )
            )

        try:
            turn = await call_with_retries(
                attempts,
                request,
                retries=settings.provider_retries,
                pause_seconds=settings.provider_retry_pause_seconds,
                clock=agent.clock,
                failed=lambda failure: keep(failure.kind),
            )
        except ProviderFailure as failure:
            agent.halt(failed(_cause(failure)))
        except asyncio.CancelledError:
            if attempts.abandoned:
                keep("abandoned")
            raise
        cost = agent.cost.add(turn.usage, agent.model.prices)
        if turn.stop == "refused":
            keep("refused", turn.usage, cost)
            agent.halt(failed(Cause.REFUSAL))
        keep("answered", turn.usage, cost)
        if settings.provider_reasoning and turn.reasoning and turn.reasoning.strip():
            agent.events.emit_reasoning(shorten(turn.reasoning, settings.max_reasoning_chars))
        if agent.cost.reached(settings.budget_cap):
            # No further model call is made, and the answer of this one is not acted on.
            agent.halt(CAPPED)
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
            agent.calls.last_answer_was_unusable()
            if state["corrections_used"] >= settings.output_corrections:
                agent.halt(failed(Cause.OUTPUT_UNUSABLE))
            return {
                "conversation": _correction(turn, parsed),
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

        def not_carried_out(requested: RequestedAction, said: str) -> None:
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
                entries.append(await self._toolbox_action(step, requested.id, action))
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

    async def _toolbox_action(
        self, step: int, request_id: str, action: ToolboxAction
    ) -> ToolResultEntry:
        """Carry out one toolbox action: the call, its result for the model with any picture,
        its line in the feed."""
        agent = self.agent
        started = agent.clock.now()
        request_summary = summarise_request(action)

        def keep(outcome: ToolboxOutcome, summary: str, error_code: str | None = None) -> None:
            agent.calls.add(
                KeptToolboxAction(
                    step=step,
                    tool=action.name,
                    request_summary=request_summary,
                    outcome=outcome,
                    outcome_summary=summary,
                    started=started,
                    duration_seconds=agent.clock.now() - started,
                    error_code=error_code,
                )
            )

        call = call_for(action, agent.supplied, agent.committed)
        outcome: ToolOutcome
        if isinstance(call, ToolFailed):
            outcome = call  # Refused here, before the toolbox is called.
        else:
            try:
                outcome = await agent.toolbox.call(call.tool, call.arguments)
            except (ToolboxUnreachable, ToolboxTimedOut):
                keep("unreachable", "The toolbox could not be reached.")
                agent.halt(failed(Cause.TOOLBOX_UNREACHABLE))
            except ToolboxError:
                keep("failed", "The toolbox's answer could not be used.")
                agent.halt(failed(Cause.UNEXPECTED))
            except asyncio.CancelledError:
                keep("abandoned", "Abandoned: the trace was stopped.")
                raise
        result = result_for(action, outcome, agent.supplied)
        images: tuple[Picture, ...] = ()
        if result.image_id is not None:
            data = await asyncio.to_thread(agent.store.read_image, result.image_id)
            max_px = agent.settings.model_image_max_px
            images = (await asyncio.to_thread(_picture, data, max_px),)
        if isinstance(action, OverlayGeometry) and result.succeeded:
            # The picture goes back to the model with this answer's results: from its next
            # answer on, these drafts have been looked at.
            agent.drawn.drew(
                step,
                [Wall(w.id, (w.a.x, w.a.y), (w.b.x, w.b.y)) for w in action.walls],
                [Portal(p.id, (p.a.x, p.a.y), (p.b.x, p.b.y)) for p in action.portals],
            )
        said: Literal["succeeded", "failed"] = "succeeded" if result.succeeded else "failed"
        keep(said, result.summary, outcome.code if isinstance(outcome, ToolFailed) else None)
        agent.events.emit_tool_call(action.name, request_summary, said, result.summary)
        return ToolResultEntry(request_id, result.text, images, failed=not result.succeeded)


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
