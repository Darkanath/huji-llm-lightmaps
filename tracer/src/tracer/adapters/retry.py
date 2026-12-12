"""A model call with its retries (FR-044; plan.md, "Failures"; data-model.md section 1).

An adapter makes one call and never retries (``tracer.adapters.base``): how often a call is
made again is counted here, in one place, for every provider.

Only a failure whose kind is *unavailable* is retried (a timeout, a lost connection, a rate
limit, a server error): the same call may succeed if made again. A call that was *rejected* or
*refused* would fail the same way and is not made again.

Before each retry the configured pause (``provider_retry_pause_seconds``) is waited on the
injected clock. A provider's own advice on how long to wait is not carried. Cancelling the task
that awaits this abandons the pause exactly as it abandons a call in flight: the cancellation
is raised at once, nothing keeps running and no further call is made (FR-043).
"""

import math
from collections.abc import Callable

from tracer.adapters.base import ModelAdapter, ModelRequest, ModelTurn, ProviderFailure
from tracer.clock import Clock


async def call_with_retries(
    adapter: ModelAdapter,
    request: ModelRequest,
    *,
    retries: int,
    pause_seconds: float,
    clock: Clock,
    failed: Callable[[ProviderFailure], object] | None = None,
) -> ModelTurn:
    """Make the call, and again up to ``retries`` times while the provider is unavailable.

    ``failed`` is told of every call that failed, the last one included, at the moment it
    failed and before any pause, so that each can be recorded (FR-067). The last failure is
    then raised: when the retries are used up, or at once when it is not one to retry.
    """
    if retries < 0:
        raise ValueError(f"retries must be 0 or more, not {retries}")
    if not (math.isfinite(pause_seconds) and pause_seconds > 0):
        raise ValueError(f"pause_seconds must be above 0, not {pause_seconds}")
    retried = 0
    while True:
        try:
            return await adapter.call(request)
        except ProviderFailure as failure:
            if failed is not None:
                failed(failure)
            if not failure.retryable or retried == retries:
                raise
        retried += 1
        await clock.sleep(pause_seconds)
