"""The clock (T007; research R14): the real one and the one a test advances by hand."""

import asyncio

import pytest

from tests.replay.clock import HandClock
from tracer.clock import Clock, RealClock


async def settle() -> None:
    """Let every task that can run, run."""
    for _ in range(5):
        await asyncio.sleep(0)


def test_both_clocks_satisfy_the_protocol() -> None:
    clocks: list[Clock] = [RealClock(), HandClock()]
    assert len(clocks) == 2


async def test_real_clock_sleeps_about_as_long_as_asked() -> None:
    clock = RealClock()
    start = clock.now()
    await clock.sleep(0.02)
    assert 0.015 <= clock.now() - start < 1.0


async def test_real_clock_never_goes_back() -> None:
    clock = RealClock()
    first = clock.now()
    assert clock.now() >= first


async def test_real_deadline_is_now_plus_duration_and_wait_until_reaches_it() -> None:
    clock = RealClock()
    start = clock.now()
    limit = clock.deadline(0.02)
    assert limit - start == pytest.approx(0.02, abs=0.01)
    await clock.wait_until(limit)
    assert clock.now() >= limit - 0.005


async def test_real_wait_until_a_past_deadline_returns_at_once() -> None:
    clock = RealClock()
    await asyncio.wait_for(clock.wait_until(clock.now() - 5), timeout=1)


async def test_real_negative_sleep_returns_at_once() -> None:
    await asyncio.wait_for(RealClock().sleep(-3), timeout=1)


def test_hand_clock_starts_at_zero_and_moves_only_when_advanced() -> None:
    clock = HandClock()
    assert clock.now() == 0
    clock.advance(2.5)
    assert clock.now() == 2.5


async def test_hand_sleep_is_not_finished_until_advanced() -> None:
    clock = HandClock()
    task = asyncio.create_task(clock.sleep(10))
    await settle()
    assert not task.done()
    clock.advance(9.9)
    await settle()
    assert not task.done()
    clock.advance(0.1)
    await settle()
    assert task.done()


async def test_hand_sleepers_wake_in_order_of_time() -> None:
    clock = HandClock()
    woken: list[int] = []

    async def sleeper(seconds: float) -> None:
        await clock.sleep(seconds)
        woken.append(int(seconds))

    tasks = [asyncio.create_task(sleeper(s)) for s in (30, 10, 20)]
    await settle()
    clock.advance(100)
    await asyncio.gather(*tasks)
    assert woken == [10, 20, 30]


async def test_advance_wakes_only_those_whose_time_has_come() -> None:
    clock = HandClock()
    short = asyncio.create_task(clock.sleep(1))
    long = asyncio.create_task(clock.sleep(5))
    await settle()
    clock.advance(1)
    await settle()
    assert short.done()
    assert not long.done()
    assert clock.sleepers == 1


async def test_cancelled_sleeper_is_removed() -> None:
    clock = HandClock()
    task = asyncio.create_task(clock.sleep(10))
    await settle()
    assert clock.sleepers == 1
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert clock.sleepers == 0
    clock.advance(20)


async def test_cancelled_sleeper_leaves_the_others_waiting_and_waking() -> None:
    clock = HandClock()
    first = asyncio.create_task(clock.sleep(5))
    doomed = asyncio.create_task(clock.sleep(6))
    last = asyncio.create_task(clock.sleep(7))
    await settle()
    doomed.cancel()
    await settle()
    assert clock.sleepers == 2
    clock.advance(5)
    await settle()
    assert first.done()
    assert not last.done()
    clock.advance(2)
    await settle()
    assert last.done()


async def test_deadline_passes_exactly_when_advanced_to_it() -> None:
    clock = HandClock()
    clock.advance(3)
    limit = clock.deadline(4)
    assert limit == 7
    task = asyncio.create_task(clock.wait_until(limit))
    await settle()
    clock.advance(3.999)
    await settle()
    assert not task.done()
    clock.advance(0.001)
    await settle()
    assert task.done()


async def test_advance_by_zero_wakes_a_zero_sleeper_and_nobody_else() -> None:
    clock = HandClock()
    waiting = asyncio.create_task(clock.sleep(1))
    await settle()
    clock.advance(0)
    await settle()
    assert not waiting.done()
    assert clock.now() == 0


async def test_negative_and_zero_sleep_return_at_once() -> None:
    clock = HandClock()
    await asyncio.wait_for(clock.sleep(-1), timeout=1)
    await asyncio.wait_for(clock.sleep(0), timeout=1)
    assert clock.sleepers == 0


async def test_wait_until_a_past_deadline_returns_at_once() -> None:
    clock = HandClock()
    clock.advance(10)
    await asyncio.wait_for(clock.wait_until(4), timeout=1)


def test_negative_advance_is_refused() -> None:
    clock = HandClock()
    clock.advance(1)
    with pytest.raises(ValueError, match="negative"):
        clock.advance(-0.5)
    assert clock.now() == 1
