"""The toolbox client (task T018; research R6): one MCP session, typed errors, a timeout on the
injected clock, and a call that can be abandoned.

The server here is a stub built with the ``mcp`` package (``tests/replay/mcp_stub.py``), on the
loopback address: it can hang, break and be stopped, which the real toolbox cannot be asked to
do. The real toolbox is called in ``tests/contract/test_store_layout.py``.
"""

import asyncio
from collections.abc import AsyncIterator, Iterator

import pytest

from tests.replay.abandon import abandon
from tests.replay.clock import HandClock
from tests.replay.mcp_stub import ERROR_BODY, McpStub, SilentServer, free_port
from tracer.fixed import STOP_DEADLINE_SECONDS
from tracer.toolbox import (
    InvalidToolboxReply,
    Toolbox,
    ToolboxClient,
    ToolboxError,
    ToolboxTimedOut,
    ToolboxUnreachable,
    ToolFailed,
    ToolSucceeded,
)

TIMEOUT = 30.0


@pytest.fixture(scope="module")
def shared_stub() -> Iterator[McpStub]:
    stub = McpStub()
    stub.start()
    yield stub
    stub.stop()


@pytest.fixture
def stub(shared_stub: McpStub) -> McpStub:
    shared_stub.events.clear()
    return shared_stub


@pytest.fixture
def clock() -> HandClock:
    return HandClock()


@pytest.fixture
async def client(stub: McpStub, clock: HandClock) -> AsyncIterator[ToolboxClient]:
    toolbox = ToolboxClient(stub.url, TIMEOUT, clock)
    yield toolbox
    await toolbox.aclose()


def others() -> set[asyncio.Task[object]]:
    return {task for task in asyncio.all_tasks() if task is not asyncio.current_task()}


# --- results and a tool's own error -----------------------------------------------------------


async def test_a_call_returns_the_tools_output(client: ToolboxClient) -> None:
    held: Toolbox = client

    outcome = await held.call("echo", {"value": 7, "label": "seven"})

    assert outcome == ToolSucceeded({"value": 7, "label": "seven"})


async def test_a_tools_own_error_is_typed_from_the_five_field_json(client: ToolboxClient) -> None:
    outcome = await client.call("refuse", {})

    assert outcome == ToolFailed(
        code="region_out_of_bounds",
        field="region",
        message=ERROR_BODY["message"] or "",
        accepted=ERROR_BODY["accepted"],
        remedy=ERROR_BODY["remedy"],
    )


async def test_a_tools_own_error_does_not_end_the_session(client: ToolboxClient) -> None:
    await client.call("refuse", {})

    assert await client.call("echo", {"value": 1}) == ToolSucceeded({"value": 1, "label": ""})
    assert client.sessions_opened == 1


async def test_every_call_goes_through_one_session(client: ToolboxClient) -> None:
    for value in range(5):
        await client.call("echo", {"value": value})

    assert client.sessions_opened == 1


async def test_no_session_is_opened_before_the_first_call(stub: McpStub, clock: HandClock) -> None:
    toolbox = ToolboxClient(stub.url, TIMEOUT, clock)

    assert toolbox.sessions_opened == 0
    await toolbox.aclose()
    assert others() == set()


# --- a reply that is not the tool contract ------------------------------------------------------


@pytest.mark.parametrize("tool", ["boom", "no_such_tool", "text_only", "half_an_error"])
async def test_a_reply_that_is_not_the_tool_contract_is_its_own_error(
    client: ToolboxClient, tool: str
) -> None:
    """An error without the five-field body, a name that is no tool, a result with no output."""
    with pytest.raises(InvalidToolboxReply) as raised:
        await client.call(tool, {})

    assert not isinstance(raised.value, ToolboxUnreachable | ToolboxTimedOut)
    assert isinstance(raised.value, ToolboxError)
    assert tool in str(raised.value)


# --- unreachable ------------------------------------------------------------------------------


async def test_a_toolbox_that_is_not_there_is_unreachable(clock: HandClock) -> None:
    toolbox = ToolboxClient(f"http://127.0.0.1:{free_port()}/mcp", TIMEOUT, clock)

    with pytest.raises(ToolboxUnreachable) as raised:
        await toolbox.call("echo", {"value": 1})

    assert not isinstance(raised.value, ToolboxTimedOut)
    assert clock.now() == 0.0, "unreachable is known at once, not after the timeout"
    assert others() == set()
    await toolbox.aclose()


async def test_an_address_that_is_not_an_mcp_server_is_unreachable(
    stub: McpStub, clock: HandClock
) -> None:
    toolbox = ToolboxClient(stub.url.replace("/mcp", "/elsewhere"), TIMEOUT, clock)

    with pytest.raises(ToolboxUnreachable):
        await toolbox.call("echo", {"value": 1})

    assert others() == set()
    await toolbox.aclose()


async def test_a_toolbox_that_goes_away_is_unreachable_and_is_found_again_when_back(
    clock: HandClock,
) -> None:
    """The export is built on request, so a restart of the toolbox must cost nothing (plan)."""
    stub = McpStub()
    stub.start()
    toolbox = ToolboxClient(stub.url, TIMEOUT, clock)
    try:
        assert isinstance(await toolbox.call("echo", {"value": 1}), ToolSucceeded)

        stub.stop()
        with pytest.raises(ToolboxUnreachable):
            await toolbox.call("echo", {"value": 2})
        assert others() == set(), "the broken session is closed"

        stub.start()
        assert isinstance(await toolbox.call("echo", {"value": 3}), ToolSucceeded)
        assert toolbox.sessions_opened == 2
    finally:
        await toolbox.aclose()
        stub.stop()


# --- timed out --------------------------------------------------------------------------------


async def test_a_call_longer_than_the_timeout_is_timed_out(
    client: ToolboxClient, stub: McpStub, clock: HandClock
) -> None:
    call = asyncio.ensure_future(client.call("hang", {}))
    await stub.saw("hang started")

    clock.advance(TIMEOUT - 0.5)
    await asyncio.sleep(0.01)
    assert not call.done(), "the timeout is the one the client was given"

    clock.advance(0.5)
    with pytest.raises(ToolboxTimedOut) as raised:
        await call

    assert not isinstance(raised.value, ToolboxUnreachable)
    await stub.saw("hang ended")
    assert others() == set(), "nothing of the timed-out call is left"


async def test_the_session_is_opened_again_after_a_timeout(
    client: ToolboxClient, stub: McpStub, clock: HandClock
) -> None:
    call = asyncio.ensure_future(client.call("hang", {}))
    await stub.saw("hang started")
    clock.advance(TIMEOUT)
    with pytest.raises(ToolboxTimedOut):
        await call

    assert await client.call("echo", {"value": 9}) == ToolSucceeded({"value": 9, "label": ""})
    assert client.sessions_opened == 2


async def test_a_toolbox_that_accepts_and_never_answers_is_timed_out(clock: HandClock) -> None:
    silent = SilentServer()
    toolbox = ToolboxClient(silent.url, TIMEOUT, clock)
    try:
        call = asyncio.ensure_future(toolbox.call("echo", {"value": 1}))
        while clock.sleepers == 0:
            await asyncio.sleep(0.001)
        await asyncio.sleep(0.05)
        assert not call.done()

        clock.advance(TIMEOUT)

        with pytest.raises(ToolboxTimedOut):
            await call
        assert others() == set()
    finally:
        await toolbox.aclose()
        silent.close()


# --- abandoning a call (FR-043; research R6) ----------------------------------------------------


async def test_cancelling_the_task_that_awaits_a_call_returns_at_once_and_leaves_nothing(
    client: ToolboxClient, stub: McpStub, clock: HandClock
) -> None:
    abandoned = await abandon(
        lambda: client.call("hang", {}), lambda: "hang started" in stub.events
    )

    assert abandoned.seconds < STOP_DEADLINE_SECONDS
    assert abandoned.left_running == set()
    assert clock.sleepers == 0
    assert clock.now() == 0.0
    await stub.saw("hang ended")  # the connection was closed: the server stopped the tool


async def test_the_client_still_answers_after_an_abandoned_call(
    client: ToolboxClient, stub: McpStub
) -> None:
    await abandon(lambda: client.call("hang", {}), lambda: "hang started" in stub.events)

    assert await client.call("echo", {"value": 2}) == ToolSucceeded({"value": 2, "label": ""})


async def test_a_call_is_abandoned_while_the_session_is_still_being_opened(
    clock: HandClock,
) -> None:
    silent = SilentServer()
    toolbox = ToolboxClient(silent.url, TIMEOUT, clock)
    try:
        abandoned = await abandon(
            lambda: toolbox.call("echo", {"value": 1}), lambda: clock.sleepers == 1
        )

        assert abandoned.seconds < STOP_DEADLINE_SECONDS
        assert abandoned.left_running == set()
        assert clock.sleepers == 0
    finally:
        await toolbox.aclose()
        silent.close()


async def test_a_second_call_waits_for_the_first_and_is_not_hurt_by_its_abandonment(
    client: ToolboxClient, stub: McpStub
) -> None:
    """One call at a time on the one session: abandoning a call closes only its own."""
    first = asyncio.ensure_future(client.call("hang", {}))
    await stub.saw("hang started")
    second = asyncio.ensure_future(client.call("echo", {"value": 5}))
    await asyncio.sleep(0.05)
    assert "echo 5" not in stub.events

    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first

    assert await second == ToolSucceeded({"value": 5, "label": ""})


# --- closing ----------------------------------------------------------------------------------


async def test_closing_ends_the_session_and_leaves_nothing_running(
    stub: McpStub, clock: HandClock
) -> None:
    toolbox = ToolboxClient(stub.url, TIMEOUT, clock)
    await toolbox.call("echo", {"value": 1})
    assert others() != set(), "the session is held open between calls"

    await toolbox.aclose()
    await toolbox.aclose()

    assert others() == set()
    with pytest.raises(RuntimeError, match="closed"):
        await toolbox.call("echo", {"value": 2})


def test_a_timeout_that_is_not_above_zero_is_refused(clock: HandClock) -> None:
    with pytest.raises(ValueError, match="call_timeout_seconds"):
        ToolboxClient("http://127.0.0.1:1/mcp", 0.0, clock)
