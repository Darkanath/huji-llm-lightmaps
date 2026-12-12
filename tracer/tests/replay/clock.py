"""A clock a test advances by hand (T007; research R14). Test code only.

Nothing waits for real time: ``sleep`` and ``wait_until`` register a sleeper, and
``advance`` wakes every sleeper whose time has come, earliest first.
"""

import asyncio
import itertools

from tracer.clock import Clock as Clock  # the protocol this class stands in for


class HandClock:
    """Starts at 0 and moves only when ``advance`` is called."""

    def __init__(self) -> None:
        self._now = 0.0
        self._order = itertools.count()
        self._sleepers: list[tuple[float, int, asyncio.Future[None]]] = []

    @property
    def sleepers(self) -> int:
        """How many sleepers are waiting now."""
        return len(self._sleepers)

    def now(self) -> float:
        """The hand-set time."""
        return self._now

    def deadline(self, seconds: float) -> float:
        """Now plus ``seconds``."""
        return self._now + seconds

    async def sleep(self, seconds: float) -> None:
        """Wait until the clock has been advanced by ``seconds``."""
        await self.wait_until(self._now + seconds)

    async def wait_until(self, deadline: float) -> None:
        """Wait until the clock reaches ``deadline``; a cancelled waiter is removed."""
        if deadline <= self._now:
            return
        future: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        entry = (deadline, next(self._order), future)
        self._sleepers.append(entry)
        try:
            await future
        finally:
            if entry in self._sleepers:
                self._sleepers.remove(entry)

    def advance(self, seconds: float) -> None:
        """Move time forward and wake, in order of time, every sleeper now due."""
        if seconds < 0:
            raise ValueError(f"cannot advance the clock by a negative time ({seconds})")
        self._now += seconds
        due = sorted(entry for entry in self._sleepers if entry[0] <= self._now)
        for entry in due:
            self._sleepers.remove(entry)
            if not entry[2].done():
                entry[2].set_result(None)
