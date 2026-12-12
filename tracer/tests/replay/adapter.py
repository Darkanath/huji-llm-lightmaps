"""The replay adapter: turns played in place of a provider (task T017; FR-084). Test code only.

It stands behind ``tracer.adapters.base.ModelAdapter``. A script is a list of replies played in
order, or a function of the request (``tests.replay.scripted.ScriptedModel``). A reply is a
turn, a ``ProviderFailure`` to raise, or either of them ``Timed``: the call then lasts that long
on the injected clock, and a call that would last longer than the request's timeout fails at
the timeout as a provider's does. No real time passes and nothing leaves the process.

``requests`` keeps every request the adapter was given, for tests that assert what the agent
sent and that no call started after an ending (SC-006).
"""

import itertools
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from tracer.adapters.base import ModelRequest, ModelTurn, ProviderFailure, Stop
from tracer.agent.actions import ToolRequest
from tracer.clock import Clock
from tracer.trace.cost import Usage

USAGE = Usage(input_tokens=1000, cached_input_tokens=0, cache_write_tokens=0, output_tokens=100)
"""What a hand-written turn used, when the test does not say."""


@dataclass(frozen=True)
class Timed:
    """A reply that takes ``seconds`` on the clock before it is given."""

    seconds: float
    reply: ModelTurn | ProviderFailure


type Reply = ModelTurn | ProviderFailure | Timed
type Script = Sequence[Reply] | Callable[[ModelRequest], Reply]


class ScriptExhausted(AssertionError):
    """The agent made more calls than the test scripted."""


_ids = itertools.count(1)


def ask(name: str, request_id: str | None = None, **arguments: Any) -> ToolRequest:
    """One tool request as a model would make it; the id is made up when not given."""
    return ToolRequest(request_id or f"call-{next(_ids)}", name, arguments)


def turn(
    *requests: ToolRequest,
    text: str = "",
    reasoning: str | None = None,
    stop: Stop | None = None,
    usage: Usage = USAGE,
    continuation: Mapping[str, Any] | None = None,
) -> ModelTurn:
    """A hand-written turn. ``stop`` is ``actions`` with requests and ``end`` without, unless
    given; the continuation names the requests, as a provider's items would."""
    return ModelTurn(
        tool_requests=tuple(requests),
        text=text,
        reasoning=reasoning,
        stop=stop or ("actions" if requests else "end"),
        usage=usage,
        continuation=continuation
        if continuation is not None
        else {"replayed": [request.id for request in requests]},
    )


def to_last_phase(count: int = 4) -> list[ModelTurn]:
    """``count`` answers that each end the phase they are in and do nothing else: what stands
    between a script's work and its ``finish``, which is accepted only in the last phase. Four
    lead from the first of the committed configuration's five phases to the last."""
    return [turn(ask("end_phase", note="This phase is done.")) for _ in range(count)]


class ReplayAdapter:
    """Plays a script through the adapter interface, on the injected clock."""

    def __init__(self, script: Script, clock: Clock) -> None:
        self._script = script
        self._clock = clock
        self._next = 0
        self.requests: list[ModelRequest] = []
        """Every request given to ``call``, in order, abandoned calls included."""
        self.in_flight = 0
        """How many calls are waiting on the clock now."""
        self.abandoned = 0
        """How many calls were cancelled while they waited."""
        self.closed = False

    def _reply(self, request: ModelRequest) -> Reply:
        if callable(self._script):
            return self._script(request)
        if self._next >= len(self._script):
            raise ScriptExhausted(
                f"call {self._next + 1} was made, but the script holds {len(self._script)} replies"
            )
        reply = self._script[self._next]
        self._next += 1
        return reply

    async def call(self, request: ModelRequest) -> ModelTurn:
        """Give the next reply of the script, after its time on the clock."""
        if self.closed:
            raise RuntimeError("the adapter is closed")
        self.requests.append(request)
        reply = self._reply(request)
        if isinstance(reply, Timed):
            timed_out = reply.seconds > request.timeout_seconds
            self.in_flight += 1
            try:
                await self._clock.sleep(min(reply.seconds, request.timeout_seconds))
            except BaseException:
                self.abandoned += 1
                raise
            finally:
                self.in_flight -= 1
            if timed_out:
                raise ProviderFailure("unavailable", timed_out=True)
            reply = reply.reply
        if isinstance(reply, ProviderFailure):
            raise reply
        return reply

    async def aclose(self) -> None:
        """Take no further call."""
        self.closed = True
