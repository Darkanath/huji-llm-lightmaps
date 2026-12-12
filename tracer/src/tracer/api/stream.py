"""A trace's event stream as server-sent events (task T024; the contract's "The event
stream"; FR-040, FR-041, FR-048; research R15).

Each event is one server-sent event: ``event:`` holds its type, ``id:`` its ``seq`` and
``data:`` the whole event as JSON on one line. The response ends after the ending event.

**Comment lines.** While the trace runs and no event has been sent for
``quiet_stream_seconds``, a comment line is sent, so that a long model call is never shown as
a lost connection. The interval is measured on the injected clock by the event queue.

The framework has a keep-alive of its own (research R15, settled here): for a path operation
that yields its events and is declared with ``response_class=EventSourceResponse``, FastAPI
0.167 inserts ``: ping`` after every 15 seconds without an item. That interval is a private
constant, not a setting, and runs on real time. This service does not use it: the route
returns the response itself, built here from bytes, so the only comment lines on the stream
are the ones the configuration asks for.

**The reader going away.** ``EventStream`` calls ``closed`` when the response is over, however
it ended: the stream ran to its ending event, the reader closed the connection, or sending
failed. The route gives a ``closed`` that stops the trace, which changes nothing for a trace
that has ended. Uvicorn states ASGI spec 2.3, for which Starlette watches the connection and
cancels the stream as soon as the reader is gone, not at the next line sent.
"""

from collections.abc import AsyncIterator, Callable

from fastapi.sse import EventSourceResponse, format_sse_event
from pydantic import BaseModel
from starlette.types import Receive, Scope, Send

from tracer.clock import Clock
from tracer.trace.events import END, QUIET, EventQueue

KEEP_ALIVE_COMMENT = "keep-alive"
"""The text of a comment line. A reader ignores it; it is there to be seen in a capture."""

HEADERS = {"cache-control": "no-cache", "x-accel-buffering": "no"}
"""What the contract asks of the stream's response besides its type: no copy is kept, and a
proxy passes each event on as it is sent."""


async def sse_lines(
    events: EventQueue, quiet_stream_seconds: float, clock: Clock
) -> AsyncIterator[bytes]:
    """The trace's events from the first to the ending one, each as one server-sent event,
    with a comment line whenever ``quiet_stream_seconds`` pass without an event."""
    while True:
        item = await events.next_event(quiet_stream_seconds, clock)
        if isinstance(item, BaseModel):
            yield format_sse_event(
                data_str=item.model_dump_json(exclude_none=True),
                event=item.type,
                id=str(item.seq),
            )
        elif item is END:
            return
        else:
            assert item is QUIET
            yield format_sse_event(comment=KEEP_ALIVE_COMMENT)


class EventStream(EventSourceResponse):
    """The stream's response. ``closed`` is called once when it is over, however it ended."""

    def __init__(self, lines: AsyncIterator[bytes], closed: Callable[[], None]) -> None:
        super().__init__(lines, headers=HEADERS)
        self._closed = closed

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            self._closed()
