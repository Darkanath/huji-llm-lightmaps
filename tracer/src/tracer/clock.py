"""The clock everything that waits is given (T007; research R14).

The quiet-stream interval, the call timeouts and the limit on total time all wait through a
``Clock``, so a test passes one it advances by hand (``tests/replay/clock.py``) and a stop
within 2 seconds, a 120-second model call and a 4-minute limit take milliseconds. Times are
seconds on a monotonic scale whose zero means nothing: only differences do.
"""

import asyncio
import time
from typing import Protocol


class Clock(Protocol):
    """What the tracer needs of time."""

    def now(self) -> float:
        """The current time, in seconds, never going back."""
        ...

    async def sleep(self, seconds: float) -> None:
        """Return after ``seconds``; at once when it is zero or negative."""
        ...

    def deadline(self, seconds: float) -> float:
        """The time ``seconds`` from now, to give to ``wait_until`` or compare with ``now``."""
        ...

    async def wait_until(self, deadline: float) -> None:
        """Return when ``now()`` reaches ``deadline``; at once when it already has."""
        ...


class RealClock:
    """The clock of the running service: monotonic time and ``asyncio.sleep``."""

    def now(self) -> float:
        """Monotonic seconds."""
        return time.monotonic()

    async def sleep(self, seconds: float) -> None:
        """Wait ``seconds`` (``asyncio.sleep`` already returns at once when not positive)."""
        await asyncio.sleep(max(seconds, 0.0))

    def deadline(self, seconds: float) -> float:
        """Now plus ``seconds``."""
        return self.now() + seconds

    async def wait_until(self, deadline: float) -> None:
        """Wait until the deadline."""
        await self.sleep(deadline - self.now())
