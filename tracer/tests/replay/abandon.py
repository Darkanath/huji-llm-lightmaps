"""Abandoning a call in flight, measured (FR-043; research R3, R6). Test code only.

One helper for every kind of call that must be abandonable: a model call through an adapter
and a toolbox call through the client. It starts the call as a task, waits until the call is
really in flight, cancels the task, and reports how long the cancellation took in real time and
which tasks the call left behind.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

IN_FLIGHT_WAIT_SECONDS = 5.0
"""How long, in real time, a call may take to get in flight before the helper gives up."""


@dataclass(frozen=True)
class Abandoned:
    """What cancelling the call's task did."""

    seconds: float
    """Real time from the cancel to the task having ended."""
    left_running: set[asyncio.Task[object]]
    """Tasks that did not exist before the call and are still running after it."""


async def abandon(
    start: Callable[[], Awaitable[object]],
    in_flight: Callable[[], bool],
    *,
    before: set[asyncio.Task[object]] | None = None,
) -> Abandoned:
    """Start the call, wait until ``in_flight()``, cancel it, and require ``CancelledError``.

    ``before`` is the set of tasks to compare with; by default those running when this is
    called. A call that ends in any other way than by the cancellation fails the test.
    """
    existing = asyncio.all_tasks() if before is None else before

    async def run() -> object:
        return await start()

    task = asyncio.ensure_future(run())
    waited_from = time.perf_counter()
    while not in_flight():
        if task.done():
            raise AssertionError(f"the call ended before it was in flight: {task!r}")
        if time.perf_counter() - waited_from > IN_FLIGHT_WAIT_SECONDS:
            task.cancel()
            raise AssertionError("the call was never in flight")
        await asyncio.sleep(0.001)

    cancelled_at = time.perf_counter()
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    else:
        raise AssertionError("the call returned although its task was cancelled")
    seconds = time.perf_counter() - cancelled_at

    current = asyncio.current_task()
    left = {
        other
        for other in asyncio.all_tasks()
        if other not in existing and other is not current and not other.done()
    }
    return Abandoned(seconds, left)
