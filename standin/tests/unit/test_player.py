"""The scenario player (plan.md, "Stand-in"): a scenario's timed list as paced events of the
contract. The clock is the test's own, so a trace of any duration is played in no time."""

import asyncio
import math
from collections.abc import Callable
from pathlib import Path

import pytest

from standin import config
from standin.contract import models as contract
from standin.player import Event, play
from standin.scenarios import (
    Cost,
    Position,
    ProposalUnavailable,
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
    TimedEvent,
    load_folder,
)
from standin.session import Trace

SCENARIO_FOLDER = Path(__file__).resolve().parents[2] / "scenarios"
MODEL = config.Model(id="a-model", name="A model", description="Quick")
DURATION = 30.0
GRIDS = [(40, 30), (1, 1), (7, 60), (60, 3), (13, 17)]
"""Columns and rows: the worked example, the smallest grid, and three that share nothing."""

ENDINGS = (contract.Completed, contract.Failed, contract.Capped, contract.Cancelled)
ITEMS = (contract.WallPlaced, contract.PortalPlaced, contract.LightPlaced)


class FakeClock:
    """A clock that moves only when the player sleeps, and can act at a time of its own."""

    def __init__(self, start: float = 1000.0) -> None:
        self.time = start
        self.slept = list[float]()
        self._actions = list[tuple[float, Callable[[], None]]]()

    def now(self) -> float:
        return self.time

    async def sleep(self, seconds: float) -> None:
        assert seconds > 0, "the player sleeps only when there is something to wait for"
        self.slept.append(seconds)
        # Always forwards, however small the step: a sum of floats can leave the time as it was.
        self.time = max(self.time + seconds, math.nextafter(self.time, math.inf))
        due = [action for at, action in self._actions if at <= self.time]
        self._actions = [(at, action) for at, action in self._actions if at > self.time]
        for action in due:
            action()

    def at(self, time: float, action: Callable[[], None]) -> None:
        """Do ``action`` once, in the first sleep that reaches ``time``."""
        self._actions.append((time, action))


def timed(at: float, event: ScriptedEvent) -> TimedEvent:
    return TimedEvent(at=at, event=event)


def position(u: float, v: float, snap: int = 1) -> Position:
    return Position(u=u, v=v, snap=snap)


def scenario_of(*events: TimedEvent, cost: Cost | None = None) -> Scenario:
    return Scenario(
        name="written-here",
        description="A scenario of this test.",
        providers_without_key=(),
        upload_reject=None,
        proposal=ProposalUnavailable(available=False, reason="none"),
        events=events,
        cost=Cost(amount=0.42, currency="USD") if cost is None else cost,
    )


def success() -> Scenario:
    """The committed sample trace (FR-081)."""
    return load_folder(SCENARIO_FOLDER, ["anthropic", "openai", "google"])["success"]


SHORT = scenario_of(
    timed(0, ScriptedPhase(type="phase_started", name="First", position=1, total=2)),
    timed(0.1, ScriptedReasoning(type="reasoning", text="Looking.")),
    timed(
        0.2,
        ScriptedToolCall(
            type="tool_call",
            tool="look",
            request_summary="everything",
            outcome="failed",
            outcome_summary="nothing seen",
        ),
    ),
    timed(0.3, ScriptedPhase(type="phase_started", name="Second", position=2, total=2)),
    timed(
        0.4,
        ScriptedWall(type="wall_placed", id="w1", a=position(0, 0), b=position(1, 0)),
    ),
    timed(
        0.5,
        ScriptedWall(type="wall_placed", id="w2", a=position(1, 0), b=position(1, 1)),
    ),
    timed(
        0.6,
        ScriptedPortal(type="portal_placed", id="p1", a=position(0.5, 0), b=position(0.5, 1, 2)),
    ),
    timed(0.9, ScriptedLight(type="light_placed", id="l1", position=position(0.25, 0.75, 4))),
    timed(1, ScriptedCompleted(type="completed")),
)
"""Every kind of event once or twice, with gaps of different lengths."""


def running_trace() -> Trace:
    trace = Trace("trace-1", MODEL)
    trace.open_stream()
    return trace


def played(
    scenario: Scenario,
    *,
    trace: Trace | None = None,
    clock: FakeClock | None = None,
    columns: int = 40,
    rows: int = 30,
    duration_seconds: float = DURATION,
) -> tuple[list[Event], list[float]]:
    """Every event the player gives, and the clock's time when each was given."""
    trace = running_trace() if trace is None else trace
    clock = FakeClock() if clock is None else clock
    started = clock.now()

    async def collect() -> tuple[list[Event], list[float]]:
        events = list[Event]()
        times = list[float]()
        async for event in play(
            scenario,
            trace,
            columns=columns,
            rows=rows,
            duration_seconds=duration_seconds,
            clock=clock,
        ):
            events.append(event)
            times.append(clock.now() - started)
        return events, times

    return asyncio.run(collect())


# Order and pacing


@pytest.mark.parametrize("scenario", [SHORT, success()], ids=["short", "success"])
def test_events_come_in_file_order(scenario: Scenario) -> None:
    events, _ = played(scenario)

    assert [event.type for event in events] == [timed.event.type for timed in scenario.events]


@pytest.mark.parametrize("duration", [30.0, 0.2, 600.0])
def test_each_event_comes_at_its_fraction_of_the_duration(duration: float) -> None:
    _, times = played(SHORT, duration_seconds=duration)

    expected = [timed.at * duration for timed in SHORT.events]
    assert times == pytest.approx(expected, abs=duration * 1e-9)  # pyright: ignore[reportUnknownMemberType]


def test_events_at_the_same_time_come_together_without_a_wait() -> None:
    scenario = scenario_of(
        timed(0.5, ScriptedReasoning(type="reasoning", text="One.")),
        timed(0.5, ScriptedReasoning(type="reasoning", text="Two.")),
        timed(0.5, ScriptedCompleted(type="completed")),
    )

    events, times = played(scenario)

    assert len(events) == 3
    assert times[0] == times[1] == times[2]


def test_the_player_never_waits_long_without_looking_for_a_cancel() -> None:
    clock = FakeClock()

    played(SHORT, clock=clock, duration_seconds=600.0)

    assert max(clock.slept) <= 0.1


# What the player fills in


def test_the_trace_id_and_a_seq_from_1_rising_by_1_are_filled_in() -> None:
    trace = running_trace()

    events, _ = played(success(), trace=trace)

    assert {event.trace_id for event in events} == {trace.trace_id}
    assert [event.seq for event in events] == list(range(1, len(events) + 1))


def test_every_event_is_an_event_of_the_contract() -> None:
    events, _ = played(success())

    for event in events:
        again = contract.TraceEvent.model_validate(event.model_dump()).root
        assert again == event


def test_the_text_of_an_event_is_the_files() -> None:
    events, _ = played(SHORT)

    phase, reasoning, tool_call = events[0], events[1], events[2]
    assert isinstance(phase, contract.PhaseStarted)
    assert (phase.name, phase.position, phase.total) == ("First", 1, 2)
    assert isinstance(reasoning, contract.Reasoning)
    assert reasoning.text == "Looking."
    assert isinstance(tool_call, contract.ToolCall)
    assert (tool_call.tool, tool_call.request_summary) == ("look", "everything")
    assert (tool_call.outcome, tool_call.outcome_summary) == ("failed", "nothing seen")


# Positions


@pytest.mark.parametrize(("columns", "rows"), GRIDS)
def test_positions_are_scaled_to_the_confirmed_grid_with_the_snap(columns: int, rows: int) -> None:
    events, _ = played(SHORT, columns=columns, rows=rows)

    by_id = {event.id: event for event in events if isinstance(event, ITEMS)}
    wall, portal, light = by_id["w2"], by_id["p1"], by_id["l1"]
    assert isinstance(wall, contract.WallPlaced)
    assert (wall.a.x, wall.a.y, wall.b.x, wall.b.y) == (columns, 0, columns, rows)
    assert isinstance(portal, contract.PortalPlaced)
    assert (portal.a.x, portal.a.y) == (round(0.5 * columns), 0)
    assert (portal.b.x, portal.b.y) == (round(0.5 * columns * 2) / 2, rows)
    assert isinstance(light, contract.LightPlaced)
    assert light.position.x == round(0.25 * columns * 4) / 4
    assert light.position.y == round(0.75 * rows * 4) / 4


@pytest.mark.parametrize(("columns", "rows"), GRIDS)
def test_every_position_of_the_sample_trace_lies_inside_the_grid(columns: int, rows: int) -> None:
    """FR-081: within the confirmed grid of whatever map was loaded."""
    events, _ = played(success(), columns=columns, rows=rows)

    points = list[contract.Point]()
    for event in events:
        if isinstance(event, contract.WallPlaced | contract.PortalPlaced):
            points += [event.a, event.b]
        elif isinstance(event, contract.LightPlaced):
            points.append(event.position)
    assert points, "the sample trace places something"
    for point in points:
        assert 0 <= point.x <= columns, point
        assert 0 <= point.y <= rows, point


# The ending


def counted(events: list[Event]) -> contract.Counts:
    return contract.Counts(
        walls=sum(isinstance(event, contract.WallPlaced) for event in events),
        portals=sum(isinstance(event, contract.PortalPlaced) for event in events),
        lights=sum(isinstance(event, contract.LightPlaced) for event in events),
    )


def test_completed_carries_the_counts_the_time_the_cost_and_the_model() -> None:
    trace = running_trace()

    events, times = played(SHORT, trace=trace)

    ending = events[-1]
    assert isinstance(ending, contract.Completed)
    assert ending.counts == counted(events) == contract.Counts(walls=2, portals=1, lights=1)
    assert ending.elapsed_seconds == pytest.approx(times[-1])  # pyright: ignore[reportUnknownMemberType]
    assert ending.elapsed_seconds == pytest.approx(DURATION)  # pyright: ignore[reportUnknownMemberType]
    assert ending.cost == contract.Money(amount=0.42, currency="USD")
    assert ending.model == contract.ModelRef(id=MODEL.id, name=MODEL.name)
    assert [type(event) in ENDINGS for event in events] == [False] * (len(events) - 1) + [True]


def test_the_sample_trace_ends_with_counts_equal_to_what_it_placed() -> None:
    trace = running_trace()

    events, _ = played(success(), trace=trace)

    ending = events[-1]
    assert isinstance(ending, contract.Completed)
    assert ending.counts == counted(events)
    assert min(ending.counts.walls, ending.counts.portals, ending.counts.lights) >= 1
    assert (trace.walls, trace.portals, trace.lights) == (
        ending.counts.walls,
        ending.counts.portals,
        ending.counts.lights,
    )


def test_failed_carries_the_files_reason_and_what_was_placed() -> None:
    scenario = Scenario(
        name="fails",
        description="Fails partway.",
        providers_without_key=(),
        upload_reject=None,
        proposal=ProposalUnavailable(available=False, reason="none"),
        events=(
            timed(
                0.1, ScriptedWall(type="wall_placed", id="w1", a=position(0, 0), b=position(1, 1))
            ),
            timed(
                0.5,
                ScriptedFailed(type="failed", reason_kind="provider_error", reason="It stopped."),
            ),
        ),
        cost=None,
    )
    trace = running_trace()

    events, _ = played(scenario, trace=trace)

    ending = events[-1]
    assert isinstance(ending, contract.Failed)
    assert (ending.reason_kind, ending.reason) == ("provider_error", "It stopped.")
    assert ending.counts == contract.Counts(walls=1, portals=0, lights=0)
    assert ending.elapsed_seconds == pytest.approx(DURATION * 0.5)  # pyright: ignore[reportUnknownMemberType]
    assert ending.cost is None
    assert trace.ending == "failed"


def test_capped_carries_the_files_reason_and_the_cost() -> None:
    scenario = scenario_of(
        timed(0.2, ScriptedLight(type="light_placed", id="l1", position=position(0.5, 0.5))),
        timed(0.4, ScriptedCapped(type="capped", reason="The budget is spent.")),
        cost=Cost(amount=5, currency="EUR"),
    )
    trace = running_trace()

    events, _ = played(scenario, trace=trace)

    ending = events[-1]
    assert isinstance(ending, contract.Capped)
    assert ending.reason == "The budget is spent."
    assert ending.counts == contract.Counts(walls=0, portals=0, lights=1)
    assert ending.cost == contract.Money(amount=5, currency="EUR")
    assert trace.ending == "capped"


# What the session is told


def test_the_trace_is_told_of_each_item_and_of_the_ending() -> None:
    trace = running_trace()

    played(SHORT, trace=trace)

    assert (trace.walls, trace.portals, trace.lights) == (2, 1, 1)
    assert trace.state == "ended"
    assert trace.ending == "completed"
    assert trace.complete


# Stopping


def test_a_cancel_between_events_yields_cancelled_next_and_nothing_after() -> None:
    trace = running_trace()
    clock = FakeClock()
    started = clock.now()
    # Between the second wall, at 0.5, and the portal, at 0.6.
    clock.at(started + DURATION * 0.55, trace.request_cancel)

    events, times = played(SHORT, trace=trace, clock=clock)

    assert [event.type for event in events] == [
        "phase_started",
        "reasoning",
        "tool_call",
        "phase_started",
        "wall_placed",
        "wall_placed",
        "cancelled",
    ]
    ending = events[-1]
    assert isinstance(ending, contract.Cancelled)
    assert ending.seq == 7
    assert ending.trace_id == trace.trace_id
    assert ending.counts == contract.Counts(walls=2, portals=0, lights=0)
    assert ending.elapsed_seconds == pytest.approx(times[-1])  # pyright: ignore[reportUnknownMemberType]
    assert ending.cost is None
    # At once: not at the time of the event that was next.
    assert DURATION * 0.55 <= times[-1] < DURATION * 0.55 + 0.2
    assert trace.ending == "cancelled"
    assert (trace.walls, trace.portals, trace.lights) == (2, 0, 0)


def test_a_cancel_asked_before_the_stream_was_read_yields_cancelled_alone() -> None:
    trace = Trace("trace-1", MODEL)
    trace.request_cancel()
    trace.open_stream()

    events, times = played(SHORT, trace=trace)

    assert [event.type for event in events] == ["cancelled"]
    assert events[0].seq == 1
    assert times == [0]


def test_a_cancel_at_the_last_moment_does_not_follow_the_ending() -> None:
    """One outcome per trace (CR-003): a cancel after the ending changes nothing."""
    trace = running_trace()
    clock = FakeClock()

    async def play_then_cancel() -> list[Event]:
        events = list[Event]()
        async for event in play(
            SHORT, trace, columns=4, rows=3, duration_seconds=DURATION, clock=clock
        ):
            events.append(event)
            if isinstance(event, contract.Completed):
                trace.request_cancel()
        return events

    events = asyncio.run(play_then_cancel())

    assert [type(event) in ENDINGS for event in events].count(True) == 1
    assert trace.ending == "completed"


def test_a_reader_that_goes_away_stops_the_trace_and_nothing_is_sent() -> None:
    """CR-010: closing the generator is how the server says the reader has gone."""
    trace = running_trace()
    clock = FakeClock()

    async def read_three() -> list[Event]:
        events = list[Event]()
        stream = play(SHORT, trace, columns=4, rows=3, duration_seconds=DURATION, clock=clock)
        async for event in stream:
            events.append(event)
            if len(events) == 5:
                break
        await stream.aclose()
        return events

    events = asyncio.run(read_three())

    assert [type(event) in ENDINGS for event in events] == [False] * 5
    assert trace.state == "ended"
    assert trace.ending == "dropped"
    assert (trace.walls, trace.portals, trace.lights) == (1, 0, 0)
    assert not trace.complete


def test_a_reader_cancelled_while_the_player_waits_stops_the_trace() -> None:
    """What the server does when the connection closes: the task is cancelled mid-wait."""
    trace = running_trace()

    class RealWaits(FakeClock):
        async def sleep(self, seconds: float) -> None:
            await asyncio.sleep(3600)

    async def read_until_cancelled() -> None:
        async def read() -> None:
            async for _ in play(
                SHORT, trace, columns=4, rows=3, duration_seconds=DURATION, clock=RealWaits()
            ):
                pass

        task = asyncio.create_task(read())
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(read_until_cancelled())

    assert trace.ending == "dropped"
