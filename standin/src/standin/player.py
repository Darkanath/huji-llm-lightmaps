"""The scenario player: a scenario's timed list as paced events of the contract.

``play`` is an asynchronous generator. It spreads the scenario's events over the configured
duration, each at its fraction ``at`` of it, and fills in what the file leaves out: the
trace's id, ``seq`` from 1 rising by 1, positions scaled from ``u``, ``v`` and ``snap`` to
the confirmed columns and rows (FR-081), and on the ending event the counts of what was
sent, the elapsed time, the scenario's cost and the model the trace was started with.

It tells the trace of each item it places and of how it ends, so the session can answer
for the trace without having read its stream.

Stopping, in two ways (plan.md, "Stand-in"):

- A cancel sets a flag on the trace. The player looks at it before every event and at
  least every ``CANCEL_CHECK_SECONDS`` while it waits; it then gives ``cancelled`` and
  ends. An ending event already given is the trace's one outcome (CR-003).
- When the reader of the stream goes away the server closes or cancels the generator. The
  trace is then ended as ``dropped`` and nothing is sent (CR-010, FR-094). No timer.

The clock is passed in, so a test plays a trace of any duration in no time.
"""

import asyncio
import time
from collections.abc import AsyncGenerator
from typing import Final, Protocol, assert_never

from standin.contract import models as contract
from standin.scenarios import (
    Cost,
    Position,
    Scenario,
    ScriptedCapped,
    ScriptedCompleted,
    ScriptedEvent,
    ScriptedFailed,
    ScriptedLight,
    ScriptedPhase,
    ScriptedPortal,
    ScriptedReasoning,
    ScriptedToolCall,
    ScriptedWall,
)
from standin.session import Trace

type Event = (
    contract.PhaseStarted
    | contract.Reasoning
    | contract.ToolCall
    | contract.WallPlaced
    | contract.PortalPlaced
    | contract.LightPlaced
    | contract.Completed
    | contract.Failed
    | contract.Capped
    | contract.Cancelled
)
"""One event of the contract's stream, as its generated model."""

CANCEL_CHECK_SECONDS: Final = 0.05
"""The longest the player waits without looking for a cancel. Not a limit of the product:
it only bounds how soon after a cancel the stream ends, well inside the 2 seconds of SC-008."""


class Clock(Protocol):
    """The time the player paces by."""

    def now(self) -> float:
        """Seconds, from any fixed moment, that never go backwards."""
        ...

    async def sleep(self, seconds: float) -> None: ...


class RealClock:
    """The clock of the running service."""

    def now(self) -> float:
        return time.monotonic()

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)


async def play(
    scenario: Scenario,
    trace: Trace,
    *,
    columns: int,
    rows: int,
    duration_seconds: float,
    clock: Clock,
) -> AsyncGenerator[Event]:
    """The events of ``scenario`` for the running ``trace`` on a grid of this size.

    ``trace`` is running: its stream has been opened. The last event given is an ending
    event, unless the generator is closed first.
    """
    started = clock.now()
    seq = 0
    try:
        for timed in scenario.events:
            due = started + timed.at * duration_seconds
            while not trace.cancel_requested and (remaining := due - clock.now()) > 0:
                await clock.sleep(min(remaining, CANCEL_CHECK_SECONDS))
            seq += 1
            if trace.cancel_requested:
                counts = _counts(trace)
                trace.end("cancelled")
                yield contract.Cancelled(
                    type="cancelled",
                    trace_id=trace.trace_id,
                    seq=seq,
                    counts=counts,
                    elapsed_seconds=clock.now() - started,
                    cost=None,
                )
                return
            yield _filled(
                timed.event,
                trace,
                seq=seq,
                columns=columns,
                rows=rows,
                elapsed_seconds=clock.now() - started,
                cost=scenario.cost,
            )
    finally:
        # Closed or cancelled before an ending event: the reader went away (CR-010).
        if trace.state == "running":
            trace.end("dropped")


def _counts(trace: Trace) -> contract.Counts:
    return contract.Counts(walls=trace.walls, portals=trace.portals, lights=trace.lights)


def _point(position: Position, columns: int, rows: int) -> contract.Point:
    x, y = position.in_grid(columns, rows)
    return contract.Point(x=x, y=y)


def _money(cost: Cost | None) -> contract.Money | None:
    return None if cost is None else contract.Money(amount=cost.amount, currency=cost.currency)


def _filled(
    event: ScriptedEvent,
    trace: Trace,
    *,
    seq: int,
    columns: int,
    rows: int,
    elapsed_seconds: float,
    cost: Cost | None,
) -> Event:
    """The event of the contract for an event of the file. The trace is told of an item
    before the event that places it is given, and of an ending before the ending event."""
    trace_id = trace.trace_id
    match event:
        case ScriptedPhase():
            return contract.PhaseStarted(
                type=event.type,
                trace_id=trace_id,
                seq=seq,
                name=event.name,
                position=event.position,
                total=event.total,
            )
        case ScriptedReasoning():
            return contract.Reasoning(type=event.type, trace_id=trace_id, seq=seq, text=event.text)
        case ScriptedToolCall():
            return contract.ToolCall(
                type=event.type,
                trace_id=trace_id,
                seq=seq,
                tool=event.tool,
                request_summary=event.request_summary,
                outcome=event.outcome,
                outcome_summary=event.outcome_summary,
            )
        case ScriptedWall():
            trace.place("wall")
            return contract.WallPlaced(
                type=event.type,
                trace_id=trace_id,
                seq=seq,
                id=event.id,
                a=_point(event.a, columns, rows),
                b=_point(event.b, columns, rows),
            )
        case ScriptedPortal():
            trace.place("portal")
            return contract.PortalPlaced(
                type=event.type,
                trace_id=trace_id,
                seq=seq,
                id=event.id,
                a=_point(event.a, columns, rows),
                b=_point(event.b, columns, rows),
            )
        case ScriptedLight():
            trace.place("light")
            return contract.LightPlaced(
                type=event.type,
                trace_id=trace_id,
                seq=seq,
                id=event.id,
                position=_point(event.position, columns, rows),
            )
        case ScriptedCompleted():
            money = _money(cost)
            assert money is not None, "a scenario that completes has a cost: checked at startup"
            trace.end("completed")
            return contract.Completed(
                type=event.type,
                trace_id=trace_id,
                seq=seq,
                counts=_counts(trace),
                elapsed_seconds=elapsed_seconds,
                cost=money,
                model=contract.ModelRef(id=trace.model.id, name=trace.model.name),
            )
        case ScriptedFailed():
            trace.end("failed")
            return contract.Failed(
                type=event.type,
                trace_id=trace_id,
                seq=seq,
                reason_kind=event.reason_kind,
                reason=event.reason,
                counts=_counts(trace),
                elapsed_seconds=elapsed_seconds,
                cost=_money(cost),
            )
        case ScriptedCapped():
            money = _money(cost)
            assert money is not None, "a scenario that is capped has a cost: checked at startup"
            trace.end("capped")
            return contract.Capped(
                type=event.type,
                trace_id=trace_id,
                seq=seq,
                reason=event.reason,
                counts=_counts(trace),
                elapsed_seconds=elapsed_seconds,
                cost=money,
            )
        case _:
            assert_never(event)
