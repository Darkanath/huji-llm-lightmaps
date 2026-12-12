"""A provider call that was unavailable is made again after a short pause (FR-044; plan.md,
"Failures"; the owner's decision of 2026-12-12).

The pause is the setting ``provider_retry_pause_seconds``, waited on the injected clock. A
provider's own advice on how long to wait is not carried. A stop abandons the pause as it
abandons a call: cancelling the awaiting task returns at once and leaves nothing running.
"""

import asyncio

import pytest

from tests.replay.abandon import abandon
from tests.replay.adapter import ReplayAdapter, Timed, ask, turn
from tests.replay.clock import HandClock
from tracer.adapters.base import ModelRequest, ProviderFailure, UserEntry
from tracer.adapters.retry import call_with_retries
from tracer.agent.actions import offered_tools
from tracer.fixed import STOP_DEADLINE_SECONDS

PAUSE = 5.0
TIMEOUT = 120.0
FINISH = turn(ask("finish", note="Done."))


def request() -> ModelRequest:
    return ModelRequest(
        provider_model="model-1",
        system="You trace maps.",
        tools=offered_tools(),
        conversation=(UserEntry("Trace this map."),),
        effort="low",
        reasoning=False,
        max_output_tokens=16000,
        timeout_seconds=TIMEOUT,
    )


def unavailable() -> ProviderFailure:
    return ProviderFailure("unavailable")


@pytest.fixture
def clock() -> HandClock:
    return HandClock()


async def settle() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


async def test_a_call_that_succeeds_is_made_once_without_a_pause(clock: HandClock) -> None:
    adapter = ReplayAdapter([FINISH], clock)

    answer = await call_with_retries(
        adapter, request(), retries=2, pause_seconds=PAUSE, clock=clock
    )

    assert answer is FINISH
    assert len(adapter.requests) == 1
    assert clock.now() == 0.0


async def test_an_unavailable_call_is_made_again_only_after_the_pause(clock: HandClock) -> None:
    adapter = ReplayAdapter([unavailable(), FINISH], clock)
    call = asyncio.ensure_future(
        call_with_retries(adapter, request(), retries=2, pause_seconds=PAUSE, clock=clock)
    )
    await settle()
    assert len(adapter.requests) == 1 and clock.sleepers == 1

    clock.advance(PAUSE - 0.1)
    await settle()
    assert len(adapter.requests) == 1, "not before the pause is over"

    clock.advance(0.1)

    assert await call is FINISH
    assert len(adapter.requests) == 2
    assert adapter.requests[0] is adapter.requests[1], "the same request is made again"
    assert clock.now() == PAUSE


async def test_the_pause_is_waited_before_every_retry(clock: HandClock) -> None:
    adapter = ReplayAdapter([unavailable(), unavailable(), FINISH], clock)
    call = asyncio.ensure_future(
        call_with_retries(adapter, request(), retries=2, pause_seconds=PAUSE, clock=clock)
    )
    for _ in range(2):
        await settle()
        clock.advance(PAUSE)

    assert await call is FINISH
    assert clock.now() == 2 * PAUSE


async def test_when_the_retries_are_used_up_the_last_failure_is_raised_without_a_pause(
    clock: HandClock,
) -> None:
    last = ProviderFailure("unavailable", timed_out=True)
    adapter = ReplayAdapter([unavailable(), unavailable(), last, FINISH], clock)
    call = asyncio.ensure_future(
        call_with_retries(adapter, request(), retries=2, pause_seconds=PAUSE, clock=clock)
    )
    for _ in range(2):
        await settle()
        clock.advance(PAUSE)

    with pytest.raises(ProviderFailure) as raised:
        await call

    assert raised.value is last
    assert len(adapter.requests) == 3, "one call and two retries"
    assert clock.now() == 2 * PAUSE and clock.sleepers == 0


async def test_with_no_retries_the_first_failure_is_raised(clock: HandClock) -> None:
    adapter = ReplayAdapter([unavailable(), FINISH], clock)

    with pytest.raises(ProviderFailure):
        await call_with_retries(adapter, request(), retries=0, pause_seconds=PAUSE, clock=clock)

    assert len(adapter.requests) == 1 and clock.now() == 0.0


@pytest.mark.parametrize(
    "failure",
    [
        ProviderFailure("rejected"),
        ProviderFailure("rejected", key_not_accepted=True),
        ProviderFailure("refused"),
    ],
    ids=["rejected", "key not accepted", "refused"],
)
async def test_a_failure_that_would_repeat_is_not_retried(
    clock: HandClock, failure: ProviderFailure
) -> None:
    adapter = ReplayAdapter([failure, FINISH], clock)

    with pytest.raises(ProviderFailure) as raised:
        await call_with_retries(adapter, request(), retries=2, pause_seconds=PAUSE, clock=clock)

    assert raised.value is failure
    assert len(adapter.requests) == 1 and clock.now() == 0.0


async def test_every_failed_call_is_reported_so_that_it_can_be_recorded(clock: HandClock) -> None:
    """FR-067: a call that was retried is recorded too; the caller is told of each as it fails."""
    first, second = unavailable(), ProviderFailure("unavailable", timed_out=True)
    adapter = ReplayAdapter([first, second, FINISH], clock)
    seen: list[tuple[ProviderFailure, float]] = []
    call = asyncio.ensure_future(
        call_with_retries(
            adapter,
            request(),
            retries=2,
            pause_seconds=PAUSE,
            clock=clock,
            failed=lambda failure: seen.append((failure, clock.now())),
        )
    )
    for _ in range(2):
        await settle()
        clock.advance(PAUSE)
    await call

    assert seen == [(first, 0.0), (second, PAUSE)], "told when it failed, before the pause"


async def test_the_last_failure_is_reported_too(clock: HandClock) -> None:
    adapter = ReplayAdapter([ProviderFailure("refused")], clock)
    seen: list[ProviderFailure] = []

    with pytest.raises(ProviderFailure):
        await call_with_retries(
            adapter, request(), retries=2, pause_seconds=PAUSE, clock=clock, failed=seen.append
        )

    assert [failure.kind for failure in seen] == ["refused"]


async def test_a_timed_out_call_is_retried_after_the_timeout_and_the_pause(
    clock: HandClock,
) -> None:
    adapter = ReplayAdapter([Timed(500.0, FINISH), FINISH], clock)
    call = asyncio.ensure_future(
        call_with_retries(adapter, request(), retries=1, pause_seconds=PAUSE, clock=clock)
    )
    await settle()
    clock.advance(TIMEOUT)
    await settle()
    assert len(adapter.requests) == 1 and clock.sleepers == 1
    clock.advance(PAUSE)

    assert await call is FINISH
    assert clock.now() == TIMEOUT + PAUSE


# --- a stop during the pause ----------------------------------------------------------------


async def test_the_pause_is_abandoned_like_a_call(clock: HandClock) -> None:
    adapter = ReplayAdapter([unavailable(), FINISH], clock)

    abandoned = await abandon(
        lambda: call_with_retries(adapter, request(), retries=2, pause_seconds=PAUSE, clock=clock),
        lambda: len(adapter.requests) == 1 and clock.sleepers == 1,
    )

    assert abandoned.seconds < STOP_DEADLINE_SECONDS
    assert abandoned.left_running == set()
    assert clock.sleepers == 0
    assert len(adapter.requests) == 1, "no call is made after the stop"
    assert clock.now() == 0.0


async def test_a_call_in_flight_during_a_retry_is_abandoned(clock: HandClock) -> None:
    adapter = ReplayAdapter([unavailable(), Timed(60.0, FINISH)], clock)
    task = asyncio.ensure_future(
        call_with_retries(adapter, request(), retries=2, pause_seconds=PAUSE, clock=clock)
    )
    await settle()
    clock.advance(PAUSE)
    await settle()
    assert adapter.in_flight == 1

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert (adapter.in_flight, adapter.abandoned, clock.sleepers) == (0, 1, 0)


# --- faults of the caller ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("retries", "pause"), [(-1, PAUSE), (2, 0.0), (2, -1.0), (2, float("inf"))]
)
async def test_a_setting_out_of_range_is_a_fault_of_the_caller(
    clock: HandClock, retries: int, pause: float
) -> None:
    adapter = ReplayAdapter([FINISH], clock)

    with pytest.raises(ValueError, match=r"retries|pause_seconds"):
        await call_with_retries(
            adapter, request(), retries=retries, pause_seconds=pause, clock=clock
        )

    assert adapter.requests == []
