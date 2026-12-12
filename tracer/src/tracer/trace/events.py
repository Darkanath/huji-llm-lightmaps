"""The event queue of one trace (task T012).

Defined by plan.md ("Events, endings and limits": one queue per trace), data-model.md section 2
(``events``) and section 5 ("Committed item"), and the workspace contract's event stream
(``seq`` starts at 1 and rises by 1; exactly one ending event, nothing after it; CR-003).

``EventQueue.emit`` is the only place that creates an event and the only place that assigns
``seq``: it builds the event, validates it against the generated contract model, and only then
appends it and consumes the number. An invalid event raises and leaves the queue unchanged.
After an ending event (completed, failed, capped, cancelled) the queue is closed.

The queue keeps every event, so one emitted before the reader starts is not lost. The reader
(the stream route) calls ``next_event``: it gets an event, ``QUIET`` when the interval passed
without one (the route then sends a comment line), or ``END`` once the ending was delivered.
The queue has one reader. The route itself is not here.
"""

import asyncio
from collections.abc import Iterable
from typing import Any, Final, Literal

from tracer.clock import Clock
from tracer.contract.models import (
    Cancelled,
    Capped,
    Completed,
    Counts,
    Failed,
    LightPlaced,
    ModelRef,
    Money,
    PhaseStarted,
    PortalPlaced,
    Reasoning,
    ToolCall,
    TraceEvent,
    WallPlaced,
)
from tracer.trace.committed import LightSource, Point, Portal, Wall

type Event = (
    PhaseStarted
    | Reasoning
    | ToolCall
    | WallPlaced
    | PortalPlaced
    | LightPlaced
    | Completed
    | Failed
    | Capped
    | Cancelled
)
"""One event of the stream, as the generated contract model."""

ENDING_TYPES: Final = frozenset({"completed", "failed", "capped", "cancelled"})
"""The event types that end a trace; exactly one is emitted (CR-003)."""


class QueueClosedError(Exception):
    """An event was emitted after the ending event."""


class _Marker:
    def __init__(self, name: str) -> None:
        self._name = name

    def __repr__(self) -> str:
        return self._name


QUIET: Final = _Marker("QUIET")
"""``next_event`` result: the interval passed with no event."""

END: Final = _Marker("END")
"""``next_event`` result: the ending event was already delivered; the stream is over."""


def _xy(point: Point) -> dict[str, float]:
    return {"x": point[0], "y": point[1]}


class EventQueue:
    """The events of one trace, in order, from ``seq`` 1."""

    def __init__(self, trace_id: str) -> None:
        self._trace_id = trace_id
        self._events: list[Event] = []
        self._next_seq = 1
        self._closed = False
        self._read = 0
        self._wake = asyncio.Event()

    @property
    def trace_id(self) -> str:
        """The trace these events belong to."""
        return self._trace_id

    @property
    def events(self) -> tuple[Event, ...]:
        """Every event emitted so far, read or not."""
        return tuple(self._events)

    @property
    def closed(self) -> bool:
        """True once an ending event was emitted."""
        return self._closed

    @property
    def last_seq(self) -> int:
        """``seq`` of the last event, 0 when there is none."""
        return self._next_seq - 1

    def emit(self, event_type: str, **fields: Any) -> Event:  # contract fields vary by type
        """Create, validate and append one event; the only place that does.

        Raises ``QueueClosedError`` after an ending, and pydantic's ``ValidationError`` when the
        contract model refuses the event; then nothing is appended and ``seq`` is not consumed.
        """
        if self._closed:
            raise QueueClosedError(f"the trace {self._trace_id} has ended; no event may follow")
        data = {"type": event_type, "trace_id": self._trace_id, "seq": self._next_seq, **fields}
        event: Event = TraceEvent.model_validate(data).root
        self._next_seq += 1
        self._events.append(event)
        if event_type in ENDING_TYPES:
            self._closed = True
        self._wake.set()
        return event

    def emit_phase_started(self, name: str, position: int, total: int) -> PhaseStarted:
        """A phase began."""
        event = self.emit("phase_started", name=name, position=position, total=total)
        assert isinstance(event, PhaseStarted)
        return event

    def emit_reasoning(self, text: str) -> Reasoning:
        """A piece of the model's reasoning."""
        event = self.emit("reasoning", text=text)
        assert isinstance(event, Reasoning)
        return event

    def emit_tool_call(
        self,
        tool: str,
        request_summary: str,
        outcome: Literal["succeeded", "failed"],
        outcome_summary: str,
    ) -> ToolCall:
        """A tool call and what came of it."""
        event = self.emit(
            "tool_call",
            tool=tool,
            request_summary=request_summary,
            outcome=outcome,
            outcome_summary=outcome_summary,
        )
        assert isinstance(event, ToolCall)
        return event

    def emit_wall_placed(self, item_id: str, a: Point, b: Point) -> WallPlaced:
        """A wall was committed."""
        event = self.emit("wall_placed", id=item_id, a=_xy(a), b=_xy(b))
        assert isinstance(event, WallPlaced)
        return event

    def emit_portal_placed(self, item_id: str, a: Point, b: Point) -> PortalPlaced:
        """A portal was committed."""
        event = self.emit("portal_placed", id=item_id, a=_xy(a), b=_xy(b))
        assert isinstance(event, PortalPlaced)
        return event

    def emit_light_placed(self, item_id: str, position: Point) -> LightPlaced:
        """A light source was committed."""
        event = self.emit("light_placed", id=item_id, position=_xy(position))
        assert isinstance(event, LightPlaced)
        return event

    def emit_completed(
        self, counts: Counts, elapsed_seconds: float, cost: Money, model: ModelRef
    ) -> Completed:
        """The trace finished; an ending."""
        event = self.emit(
            "completed",
            counts=counts.model_dump(),
            elapsed_seconds=elapsed_seconds,
            cost=cost.model_dump(),
            model=model.model_dump(exclude_none=True),
        )
        assert isinstance(event, Completed)
        return event

    def emit_failed(
        self,
        reason_kind: str,
        reason: str,
        counts: Counts,
        elapsed_seconds: float | None = None,
        cost: Money | None = None,
    ) -> Failed:
        """The trace failed; an ending."""
        event = self.emit(
            "failed",
            reason_kind=reason_kind,
            reason=reason,
            **self._tail(counts, elapsed_seconds, cost),
        )
        assert isinstance(event, Failed)
        return event

    def emit_capped(
        self, reason: str, counts: Counts, elapsed_seconds: float, cost: Money
    ) -> Capped:
        """A limit stopped the trace; an ending."""
        event = self.emit("capped", reason=reason, **self._tail(counts, elapsed_seconds, cost))
        assert isinstance(event, Capped)
        return event

    def emit_cancelled(
        self,
        counts: Counts,
        elapsed_seconds: float | None = None,
        cost: Money | None = None,
    ) -> Cancelled:
        """The user cancelled the trace; an ending."""
        event = self.emit("cancelled", **self._tail(counts, elapsed_seconds, cost))
        assert isinstance(event, Cancelled)
        return event

    @staticmethod
    def _tail(counts: Counts, elapsed_seconds: float | None, cost: Money | None) -> dict[str, Any]:
        tail: dict[str, Any] = {"counts": counts.model_dump()}
        if elapsed_seconds is not None:
            tail["elapsed_seconds"] = elapsed_seconds
        if cost is not None:
            tail["cost"] = cost.model_dump()
        return tail

    def emit_committed(self, items: Iterable[object]) -> None:
        """Turn committed items into placed events, in order (the ``on_commit`` hook).

        A batch with an object that is not a wall, a portal or a light source is refused with
        ``TypeError`` before any of it is emitted.
        """
        batch = tuple(items)
        for item in batch:
            if not isinstance(item, Wall | Portal | LightSource):
                raise TypeError(f"not a committed item: {type(item).__name__}")
        for item in batch:
            if isinstance(item, Wall):
                self.emit_wall_placed(item.id, item.a, item.b)
            elif isinstance(item, Portal):
                self.emit_portal_placed(item.id, item.a, item.b)
            elif isinstance(item, LightSource):
                self.emit_light_placed(item.id, item.position)

    async def next_event(self, wait_seconds: float, clock: Clock) -> Event | _Marker:
        """The next unread event; wait up to ``wait_seconds`` for one.

        Returns ``QUIET`` when the time passed with no event, and ``END`` once the closing
        event has been delivered.
        """
        deadline = clock.deadline(wait_seconds)
        while True:
            if self._read < len(self._events):
                event = self._events[self._read]
                self._read += 1
                return event
            if self._closed:
                return END
            if clock.now() >= deadline:
                return QUIET
            self._wake.clear()
            woken = asyncio.ensure_future(self._wake.wait())
            timed_out = asyncio.ensure_future(clock.wait_until(deadline))
            try:
                await asyncio.wait({woken, timed_out}, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in (woken, timed_out):
                    task.cancel()
                await asyncio.gather(woken, timed_out, return_exceptions=True)
