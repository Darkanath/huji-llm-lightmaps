"""One model call and one toolbox action, as any conversation with a model makes them
(research R6 of the orchestrated trace; moved here from ``tracer.agent.graph`` by task T019 of
that feature, with no change of behaviour).

- ``call_model`` makes one call to the adapter, retried as the settings say with the pause on
  the injected clock, keeps every attempt among the calls and adds the cost, shows the
  provider's reasoning when that setting is on, and checks the cap.
- ``toolbox_action`` carries out one toolbox action: the call, its result for the model with
  any picture, its kept call and its line in the feed.
- ``correction`` is what is appended after an answer that is not acted on. The check that
  finds an answer unusable is ``tracer.agent.answer.parse_answer``.

What differs from one conversation to the next comes from the parts (``StepParts``): the
model and its adapter, the cap, who is calling (kept with every call), where a feed line goes
(``FeedSink``: as it is, with a prefix, or nowhere) and what holds the items on the map.

Both end the trace through ``halt``, which does not return, when it must end (a provider or
the toolbox failing, a refusal, the cap), and both note a call abandoned by a cancellation
and let the cancellation pass.

Neither knows what the caller's graph is: which step this is, which phase, what the model is
told and offered are given by the caller, and what the answer leads to is the caller's.
Nothing here knows which provider is in use.
"""

import asyncio
import io
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Literal, NoReturn, Protocol, cast

from PIL import Image

from tracer.adapters.base import (
    Entry,
    MediaType,
    ModelAdapter,
    ModelRequest,
    ModelTurn,
    Picture,
    ProviderFailure,
    ToolDefinition,
    ToolResultEntry,
    UserEntry,
)
from tracer.adapters.retry import call_with_retries
from tracer.agent.answer import Unusable
from tracer.agent.summaries import shorten, summarise_request
from tracer.agent.toolbox_actions import (
    PlacedItems,
    Supplied,
    ToolboxAction,
    call_for,
    result_for,
)
from tracer.clock import Clock
from tracer.config import ModelSettings, Settings
from tracer.maps.images import reduce_for_model
from tracer.store import Store
from tracer.team.actor import Actor
from tracer.toolbox import (
    Toolbox,
    ToolboxError,
    ToolboxTimedOut,
    ToolboxUnreachable,
    ToolFailed,
    ToolOutcome,
    ToolSucceeded,
)
from tracer.trace.calls import (
    CAPPED,
    NO_PHASE,
    Calls,
    Ending,
    ModelCall,
    ModelCallOutcome,
    ToolboxOutcome,
    failed,
)
from tracer.trace.calls import ToolboxAction as KeptToolboxAction
from tracer.trace.cost import CostMeter, Usage
from tracer.trace.events import EventQueue
from tracer.trace.reasons import Cause


class FeedSink(Protocol):
    """Where the feed lines of a model call and a toolbox action go. The one that sends them
    decides how: as they are, with who is speaking in front, or not at all."""

    def reasoning(self, text: str) -> None:
        """A piece of the model's reasoning, already shortened."""
        ...

    def tool_call(
        self,
        tool: str,
        request_summary: str,
        outcome: Literal["succeeded", "failed"],
        outcome_summary: str,
    ) -> None:
        """A toolbox action and what came of it."""
        ...


@dataclass(frozen=True, slots=True)
class EventFeed:
    """The feed of the single agent: every line straight to the trace's events, as it is."""

    events: EventQueue

    def reasoning(self, text: str) -> None:
        self.events.emit_reasoning(text)

    def tool_call(
        self,
        tool: str,
        request_summary: str,
        outcome: Literal["succeeded", "failed"],
        outcome_summary: str,
    ) -> None:
        self.events.emit_tool_call(tool, request_summary, outcome, outcome_summary)


class StepParts(Protocol):
    """What a model call and a toolbox action work with: the trace's parts, its settings, and
    what differs from one conversation to the next. ``tracer.agent.graph.Agent`` is one; a
    conversation of the team gives its own."""

    @property
    def settings(self) -> Settings: ...
    @property
    def model(self) -> ModelSettings:
        """The model that is called."""
        ...

    @property
    def adapter(self) -> ModelAdapter:
        """The adapter of that model's provider."""
        ...

    @property
    def budget_cap(self) -> Decimal:
        """The most the trace may cost."""
        ...

    @property
    def actor(self) -> Actor | None:
        """Who is calling, kept with every call; none for the single agent."""
        ...

    @property
    def feed(self) -> FeedSink: ...
    @property
    def toolbox(self) -> Toolbox: ...
    @property
    def store(self) -> Store: ...
    @property
    def clock(self) -> Clock: ...
    @property
    def committed(self) -> PlacedItems:
        """What holds the items on the map: read for the items a preview draws with its
        drafts, and asked whether an identifier is in use."""
        ...

    @property
    def cost(self) -> CostMeter: ...
    @property
    def calls(self) -> Calls: ...
    @property
    def supplied(self) -> Supplied:
        """The working image and the confirmed grid, given to every toolbox call (FR-024)."""
        ...

    @property
    def halt(self) -> Callable[[Ending], NoReturn]:
        """Decide the trace's ending and leave the graph."""
        ...


# --- what is said to the model after an answer that is not acted on ---------------------------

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


def correction(
    turn: ModelTurn, unusable: Unusable | None, *, no_action: str = _NO_ACTION
) -> list[Entry]:
    """What is appended after an answer that is not acted on: every request answered as not
    carried out, with what was wrong where something was; or, with no request, a message.
    ``no_action`` is that message, for a conversation that does not end with ``finish``."""
    if not turn.tool_requests:
        return [UserEntry(text=no_action)]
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


def why_unusable(turn: ModelTurn, unusable: Unusable | None) -> str:
    """Why an answer was not acted on, for the trace record: in the backend's own words,
    with none of the model's. ``unusable`` is what the check of the answer found; none when
    the answer did not end by asking for its actions, so that it was not checked."""
    if not turn.tool_requests:
        return "the answer asked for no action"
    if unusable is None:
        if turn.stop == "truncated":
            return "the answer was cut off at the most output tokens"
        return "the answer did not end by asking for its actions"
    return "; ".join(f"action {reason.position}: {reason.problem}" for reason in unusable.reasons)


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


# --- one model call ---------------------------------------------------------------------------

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


async def call_model(
    parts: StepParts,
    *,
    step: int,
    phase: int | None,
    system: str,
    tools: tuple[ToolDefinition, ...],
    conversation: tuple[Entry, ...],
) -> ModelTurn:
    """Make the one model call of step ``step``, in phase ``phase`` (from 1; none for a
    conversation that has no phases, kept as ``NO_PHASE``), and return its answer. Does not
    return when the trace ends here: a provider failing after its retries,
    a refusal, or the cap reached, in which case the answer is not acted on."""
    settings = parts.settings
    request = ModelRequest(
        provider_model=parts.model.provider_model,
        system=system,
        tools=tools,
        conversation=conversation,
        effort=parts.model.effort,
        reasoning=settings.provider_reasoning,
        max_output_tokens=settings.max_output_tokens,
        timeout_seconds=settings.model_call_timeout_seconds,
    )
    attempts = _Attempts(parts.adapter, parts.clock)

    def keep(
        outcome: ModelCallOutcome, usage: Usage = _NO_USAGE, cost: Decimal = Decimal(0)
    ) -> None:
        parts.calls.add(
            ModelCall(
                step=step,
                phase=NO_PHASE if phase is None else phase,
                attempt=attempts.count,
                started=attempts.started,
                duration_seconds=parts.clock.now() - attempts.started,
                outcome=outcome,
                usage=usage,
                cost=cost,
                actor=parts.actor,
            )
        )

    try:
        turn = await call_with_retries(
            attempts,
            request,
            retries=settings.provider_retries,
            pause_seconds=settings.provider_retry_pause_seconds,
            clock=parts.clock,
            failed=lambda failure: keep(failure.kind),
        )
    except ProviderFailure as failure:
        parts.halt(failed(_cause(failure)))
    except asyncio.CancelledError:
        if attempts.abandoned:
            keep("abandoned")
        raise
    cost = parts.cost.add(turn.usage, parts.model.prices)
    if turn.stop == "refused":
        keep("refused", turn.usage, cost)
        parts.halt(failed(Cause.REFUSAL))
    keep("answered", turn.usage, cost)
    if settings.provider_reasoning and turn.reasoning and turn.reasoning.strip():
        parts.feed.reasoning(shorten(turn.reasoning, settings.max_reasoning_chars))
    if parts.cost.reached(parts.budget_cap):
        # No further model call is made, and the answer of this one is not acted on.
        parts.halt(CAPPED)
    return turn


# --- one toolbox action -----------------------------------------------------------------------


type Dress = Callable[[ToolboxAction, Mapping[str, object], bytes], bytes]
"""Given the action, the tool's output and the picture it stored, the picture the model is to
be shown: a conversation of the team adds the whole map's cell numbers to it."""


async def toolbox_action(
    parts: StepParts,
    *,
    step: int,
    request_id: str,
    action: ToolboxAction,
    summary: str | None = None,
    dress: Dress | None = None,
) -> ToolResultEntry:
    """Carry out one toolbox action: the call, its result for the model with any picture,
    its line in the feed. The entry is failed when the action did not succeed.

    ``summary`` is what the feed and the kept call say was asked for, when the caller words
    it itself. ``dress`` is applied to the picture before the model is shown it."""
    started = parts.clock.now()
    request_summary = summarise_request(action) if summary is None else summary

    def keep(outcome: ToolboxOutcome, summary: str, error_code: str | None = None) -> None:
        parts.calls.add(
            KeptToolboxAction(
                step=step,
                tool=action.name,
                request_summary=request_summary,
                outcome=outcome,
                outcome_summary=summary,
                started=started,
                duration_seconds=parts.clock.now() - started,
                error_code=error_code,
                actor=parts.actor,
            )
        )

    call = call_for(action, parts.supplied, parts.committed)
    outcome: ToolOutcome
    if isinstance(call, ToolFailed):
        outcome = call  # Refused here, before the toolbox is called.
    else:
        try:
            outcome = await parts.toolbox.call(call.tool, call.arguments)
        except (ToolboxUnreachable, ToolboxTimedOut):
            keep("unreachable", "The toolbox could not be reached.")
            parts.halt(failed(Cause.TOOLBOX_UNREACHABLE))
        except ToolboxError:
            keep("failed", "The toolbox's answer could not be used.")
            parts.halt(failed(Cause.UNEXPECTED))
        except asyncio.CancelledError:
            keep("abandoned", "Abandoned: the trace was stopped.")
            raise
    result = result_for(action, outcome, parts.supplied)
    images: tuple[Picture, ...] = ()
    if result.image_id is not None:
        data = await asyncio.to_thread(parts.store.read_image, result.image_id)
        if dress is not None and isinstance(outcome, ToolSucceeded):
            data = await asyncio.to_thread(dress, action, outcome.output, data)
        max_px = parts.settings.model_image_max_px
        images = (await asyncio.to_thread(_picture, data, max_px),)
    said: Literal["succeeded", "failed"] = "succeeded" if result.succeeded else "failed"
    keep(said, result.summary, outcome.code if isinstance(outcome, ToolFailed) else None)
    parts.feed.tool_call(action.name, request_summary, said, result.summary)
    return ToolResultEntry(request_id, result.text, images, failed=not result.succeeded)
