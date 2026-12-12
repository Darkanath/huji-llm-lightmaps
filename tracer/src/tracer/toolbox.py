"""The client of the toolbox's MCP server (task T018; research R6; tool contract 0.1.0).

``Toolbox`` is the interface the rest of the service is given: ``call`` a tool by name with
its arguments, and ``aclose``. ``ToolboxClient`` is the real one, over streamable HTTP. A test
that needs no real toolbox puts another object behind the same interface.

**What a call gives.** A tool answers with its output or with its own error, and both are
ordinary results: ``ToolSucceeded`` holds the output object, ``ToolFailed`` the five fields of
the toolbox's error body (``code``, ``field``, ``message``, ``accepted``, ``remedy``). A tool's
own error never ends a trace: the model is told and goes on. Three things are exceptions, each
its own class, because each means the toolbox could not be used at all:

* ``ToolboxUnreachable``: no exchange took place (nothing listens, the connection broke, the
  address is not an MCP server).
* ``ToolboxTimedOut``: the call, the opening of the session included, took longer than the
  configured timeout.
* ``InvalidToolboxReply``: an answer came, but it is not the tool contract's (an error without
  the five-field body, a name that is no tool, a result without an output object).

**One session.** The client holds one MCP session, opened by the first call and used by every
later one, one call at a time. The session's context managers belong to one task, which the
client owns, because they must be left by the task that entered them while calls come from
several (a request handler, the trace's task).

**The timeout** is the ``toolbox_call_timeout_seconds`` of the settings, measured on the
injected clock (research R14).

**Abandoning a call.** Cancelling the task that awaits ``call`` raises the cancellation at
once (research R6). The session is closed with it, which closes the connection, so the toolbox
sees the caller go and nothing of the call keeps running here. The same is done after a timeout
and after a broken connection. The next call opens a new session, so a toolbox that was
restarted is found again without anything being restarted here.
"""

import asyncio
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol, cast

from mcp import ClientSession, MCPError
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CONNECTION_CLOSED, CallToolResult, TextContent

from tracer.clock import Clock


@dataclass(frozen=True, slots=True)
class ToolSucceeded:
    """A tool's output object, in the toolbox's terms, as its output schema describes it."""

    output: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class ToolFailed:
    """A tool's own error: the five fields of the toolbox's error body."""

    code: str
    field: str | None
    message: str
    accepted: str | None
    remedy: str | None


type ToolOutcome = ToolSucceeded | ToolFailed
"""What a call returns: both are answers of the tool."""


class ToolboxError(Exception):
    """The toolbox could not be used. Its text names the tool and never holds arguments."""


class ToolboxUnreachable(ToolboxError):
    """No exchange with the toolbox took place."""


class ToolboxTimedOut(ToolboxError):
    """The call took longer than the configured timeout."""


class InvalidToolboxReply(ToolboxError):
    """The toolbox answered, but not as the tool contract says."""


class Toolbox(Protocol):
    """The toolbox as the service uses it."""

    async def call(self, tool: str, arguments: Mapping[str, object]) -> ToolOutcome:
        """Call one tool and return its output or its own error.

        Raises ``ToolboxUnreachable``, ``ToolboxTimedOut`` or ``InvalidToolboxReply``.
        Cancelling the task that awaits this abandons the call.
        """
        ...

    async def aclose(self) -> None:
        """Close the session. No call is made afterwards."""
        ...


def _text_field(body: Mapping[str, object], name: str) -> str | None:
    value = body.get(name)
    if value is not None and not isinstance(value, str):
        raise ValueError(name)
    return value


def _tool_error(tool: str, result: CallToolResult) -> ToolFailed:
    """The five-field body of a tool error, or ``InvalidToolboxReply`` when it is not one."""
    texts = [block.text for block in result.content if isinstance(block, TextContent)]
    try:
        body: object = json.loads(texts[0])
        if not isinstance(body, dict):
            raise ValueError("body")
        fields = cast(Mapping[str, object], body)
        code, message = fields.get("code"), fields.get("message")
        if not isinstance(code, str) or not isinstance(message, str):
            raise ValueError("code, message")
        return ToolFailed(
            code=code,
            field=_text_field(fields, "field"),
            message=message,
            accepted=_text_field(fields, "accepted"),
            remedy=_text_field(fields, "remedy"),
        )
    except (IndexError, ValueError):
        raise InvalidToolboxReply(
            f"{tool}: the toolbox reported an error without its five-field body"
        ) from None


class _Session:
    """One MCP session and the task that holds it open."""

    def __init__(self, url: str) -> None:
        self._url = url
        self._ready: asyncio.Future[ClientSession] = asyncio.get_running_loop().create_future()
        self._owner = asyncio.ensure_future(self._hold())

    async def _hold(self) -> None:
        """Enter the transport and the session, say so, and stay until cancelled."""
        try:
            # Nothing is sent when the session is left: a toolbox that hangs must not hold it.
            async with (
                streamable_http_client(self._url, terminate_on_close=False) as (read, write),
                ClientSession(read, write) as session,
            ):
                await session.initialize()
                self._ready.set_result(session)
                await asyncio.Event().wait()
        except BaseException as error:
            if not self._ready.done():
                self._ready.set_exception(ToolboxUnreachable(type(error).__name__))
                self._ready.exception()  # looked at here, so it is never reported as unretrieved
            raise

    async def opened(self) -> ClientSession:
        """The session, once the server answered ``initialize``; ``ToolboxUnreachable`` if not."""
        return await asyncio.shield(self._ready)

    @property
    def broken(self) -> bool:
        """True when the task that holds the session has ended."""
        return self._owner.done()

    async def close(self) -> None:
        """Leave the session and wait until its task has ended. Safe to call twice."""
        self._owner.cancel()
        await asyncio.gather(self._owner, return_exceptions=True)


class ToolboxClient:
    """The toolbox over MCP: one session, one call at a time, a timeout on the clock."""

    def __init__(self, url: str, call_timeout_seconds: float, clock: Clock) -> None:
        if not (math.isfinite(call_timeout_seconds) and call_timeout_seconds > 0):
            raise ValueError(f"call_timeout_seconds must be above 0, not {call_timeout_seconds}")
        self._url = url
        self._timeout = call_timeout_seconds
        self._clock = clock
        self._session: _Session | None = None
        self._one_at_a_time = asyncio.Lock()
        self._closed = False
        self.sessions_opened = 0
        """How many sessions were opened so far: 1 for as long as nothing went wrong."""

    async def call(self, tool: str, arguments: Mapping[str, object]) -> ToolOutcome:
        """Call one tool within the timeout; see the module docstring for what comes back."""
        if self._closed:
            raise RuntimeError("the toolbox client is closed")
        deadline = self._clock.deadline(self._timeout)
        attempt = asyncio.ensure_future(self._attempt(tool, arguments))
        timer = asyncio.ensure_future(self._clock.wait_until(deadline))
        try:
            await asyncio.wait({attempt, timer}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            # Reached on a result, on the timeout and on the caller's cancellation alike: both
            # tasks are told to stop before anything is awaited, then seen to have ended.
            timer.cancel()
            finished = attempt.done()
            attempt.cancel()
            await asyncio.gather(attempt, timer, return_exceptions=True)
        if not finished:
            raise ToolboxTimedOut(f"{tool}: no answer within {self._timeout:g} seconds")
        return attempt.result()

    async def _attempt(self, tool: str, arguments: Mapping[str, object]) -> ToolOutcome:
        """One call on the session, opening it first when there is none. Runs as its own task,
        so that the timeout and the caller's cancellation end it wherever it is."""
        async with self._one_at_a_time:
            session = self._session
            if session is not None and session.broken:
                await session.close()
                session = None
            if session is None:
                session = self._session = _Session(self._url)
                self.sessions_opened += 1
            keep = False
            try:
                opened = await session.opened()
                result = await opened.call_tool(tool, dict(arguments))
                keep = True
            except ToolboxUnreachable:
                raise ToolboxUnreachable(f"{tool}: the toolbox could not be reached") from None
            except MCPError as error:
                if session.broken or error.code == CONNECTION_CLOSED:
                    raise ToolboxUnreachable(f"{tool}: the connection was lost") from None
                keep = True
                raise InvalidToolboxReply(f"{tool}: the toolbox refused the call") from None
            except Exception:
                raise ToolboxUnreachable(f"{tool}: the call could not be made") from None
            finally:
                if not keep:
                    # A failure, the timeout or the caller's cancellation: the session goes with
                    # the call, and with it the connection and every task of the call.
                    self._session = None
                    await session.close()
            return _outcome(tool, result)

    async def aclose(self) -> None:
        """Close the session, if one is open. No call is made afterwards."""
        self._closed = True
        session, self._session = self._session, None
        if session is not None:
            await session.close()


def _outcome(tool: str, result: Any) -> ToolOutcome:
    if not isinstance(result, CallToolResult):
        raise InvalidToolboxReply(f"{tool}: the toolbox answered with something that is no result")
    if result.is_error:
        return _tool_error(tool, result)
    if result.structured_content is None:
        raise InvalidToolboxReply(f"{tool}: the result holds no output object")
    return ToolSucceeded(result.structured_content)
