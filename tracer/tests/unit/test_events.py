"""The event queue (T012): seq, validation, the endings, the reader, committed items."""

import asyncio

import pytest
from pydantic import ValidationError

from tests.replay.clock import HandClock
from tracer.contract.models import (
    Cancelled,
    Capped,
    Completed,
    Counts,
    Failed,
    LightPlaced,
    ModelRef,
    Money,
    PhaseStarted,
    PortalPlaced,
    Reasoning,
    ToolCall,
    WallPlaced,
)
from tracer.trace.committed import CommittedItems, Item, LightSource, Portal, Wall
from tracer.trace.events import END, QUIET, EventQueue, QueueClosedError

COUNTS = Counts(walls=1, portals=2, lights=3)
COST = Money(amount=0.5, currency="USD")


async def settle() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


def ending(queue: EventQueue, kind: str) -> None:
    match kind:
        case "completed":
            queue.emit_completed(COUNTS, 1.5, COST, ModelRef(id="m", name="M"))
        case "failed":
            queue.emit_failed("provider_error", "It failed.", COUNTS)
        case "capped":
            queue.emit_capped("Too long.", COUNTS, 2.0, COST)
        case _:
            queue.emit_cancelled(COUNTS)


ENDINGS = ["completed", "failed", "capped", "cancelled"]


def test_seq_starts_at_one_and_rises_by_one_across_mixed_events() -> None:
    queue = EventQueue("t1")
    queue.emit_phase_started("look", 1, 2)
    queue.emit_reasoning("hmm")
    queue.emit_tool_call("place", "a wall", "succeeded", "ok")
    queue.emit_wall_placed("w1", (0, 0), (1, 1))
    assert [e.seq for e in queue.events] == [1, 2, 3, 4]
    assert [type(e) for e in queue.events] == [PhaseStarted, Reasoning, ToolCall, WallPlaced]


def test_every_event_carries_the_trace_id() -> None:
    queue = EventQueue("trace-9")
    queue.emit_reasoning("x")
    queue.emit_light_placed("l1", (1, 2))
    assert {e.trace_id for e in queue.events} == {"trace-9"}


def test_phase_and_tool_fields_use_the_contract_names() -> None:
    queue = EventQueue("t")
    phase = queue.emit_phase_started("look", 2, 3)
    tool = queue.emit_tool_call("place", "req", "failed", "out")
    assert (phase.name, phase.position, phase.total) == ("look", 2, 3)
    assert (tool.tool, tool.request_summary, tool.outcome, tool.outcome_summary) == (
        "place",
        "req",
        "failed",
        "out",
    )


def test_an_invalid_event_raises_appends_nothing_and_keeps_seq() -> None:
    queue = EventQueue("t")
    queue.emit_reasoning("first")
    with pytest.raises(ValidationError):
        queue.emit("wall_placed", id="w", a=(0.0, 0.0, 1.0), b=(1.0, 1.0))
    with pytest.raises(ValidationError):
        queue.emit("tool_call", tool="t", request_summary="r", outcome="maybe", outcome_summary="o")
    assert len(queue.events) == 1
    assert queue.emit_reasoning("second").seq == 2


def test_an_unknown_event_type_raises() -> None:
    queue = EventQueue("t")
    with pytest.raises(ValidationError):
        queue.emit("mystery")
    assert queue.events == ()


def test_a_negative_count_is_refused_by_the_contract_model() -> None:
    queue = EventQueue("t")
    with pytest.raises(ValidationError):
        queue.emit("cancelled", counts={"walls": -1, "portals": 0, "lights": 0})
    assert not queue.closed


def test_ending_events_carry_what_the_schema_demands() -> None:
    queue = EventQueue("t")
    done = queue.emit_completed(COUNTS, 1.5, COST, ModelRef(id="m", name="M"))
    assert isinstance(done, Completed)
    assert (done.counts, done.elapsed_seconds, done.cost, done.model.id) == (COUNTS, 1.5, COST, "m")
    q2 = EventQueue("t")
    failed = q2.emit_failed("provider_error", "It failed.", COUNTS, 3.0, COST)
    assert isinstance(failed, Failed)
    assert (failed.reason_kind, failed.reason, failed.elapsed_seconds) == (
        "provider_error",
        "It failed.",
        3.0,
    )
    q3 = EventQueue("t")
    capped = q3.emit_capped("Too long.", COUNTS, 2.0, COST)
    assert isinstance(capped, Capped)
    assert (capped.reason, capped.cost) == ("Too long.", COST)
    q4 = EventQueue("t")
    cancelled = q4.emit_cancelled(COUNTS)
    assert isinstance(cancelled, Cancelled)
    assert cancelled.elapsed_seconds is None
    assert cancelled.cost is None


@pytest.mark.parametrize("kind", ENDINGS)
def test_after_each_ending_the_queue_is_closed_and_refuses_any_event(kind: str) -> None:
    queue = EventQueue("t")
    ending(queue, kind)
    assert queue.closed
    with pytest.raises(QueueClosedError):
        queue.emit_reasoning("late")
    assert len(queue.events) == 1


@pytest.mark.parametrize("kind", ENDINGS)
@pytest.mark.parametrize("second", ENDINGS)
def test_a_second_ending_is_refused(kind: str, second: str) -> None:
    queue = EventQueue("t")
    ending(queue, kind)
    with pytest.raises(QueueClosedError):
        ending(queue, second)
    assert len(queue.events) == 1


def test_an_event_that_is_not_an_ending_leaves_the_queue_open() -> None:
    queue = EventQueue("t")
    queue.emit_reasoning("x")
    assert not queue.closed


def test_committed_items_translate_with_exact_coordinates_and_ids() -> None:
    queue = EventQueue("t")
    items: tuple[Item, ...] = (
        Wall("w1", (1.5, 2.25), (3.0, 4.0)),
        Portal("p1", (0.5, 0.5), (0.5, 2.5)),
        LightSource("l1", (7.125, 8.0)),
    )
    queue.emit_committed(items)
    wall, portal, light = queue.events
    assert isinstance(wall, WallPlaced)
    assert (wall.id, wall.a.x, wall.a.y, wall.b.x, wall.b.y) == ("w1", 1.5, 2.25, 3.0, 4.0)
    assert isinstance(portal, PortalPlaced)
    assert (portal.id, portal.a.x, portal.a.y, portal.b.x, portal.b.y) == ("p1", 0.5, 0.5, 0.5, 2.5)
    assert isinstance(light, LightPlaced)
    assert (light.id, light.position.x, light.position.y) == ("l1", 7.125, 8.0)
    assert {e.trace_id for e in queue.events} == {"t"}


def test_a_batch_keeps_its_order_and_consecutive_seqs() -> None:
    queue = EventQueue("t")
    queue.emit_reasoning("before")
    queue.emit_committed(
        (LightSource("l1", (1, 1)), Wall("w1", (0, 0), (1, 0)), Wall("w2", (0, 0), (0, 1)))
    )
    assert [(e.seq, e.id) for e in queue.events if isinstance(e, WallPlaced | LightPlaced)] == [
        (2, "l1"),
        (3, "w1"),
        (4, "w2"),
    ]


def test_an_unknown_item_type_is_refused_and_nothing_of_its_batch_is_emitted() -> None:
    queue = EventQueue("t")
    bad: tuple[object, ...] = (Wall("w1", (0, 0), (1, 1)), "not an item")
    with pytest.raises(TypeError):
        queue.emit_committed(bad)
    assert queue.events == ()


def test_it_serves_as_the_on_commit_hook_of_committed_items() -> None:
    queue = EventQueue("t")
    store = CommittedItems(on_commit=queue.emit_committed)
    store.add_accepted([Wall("w1", (0, 0), (1, 1)), LightSource("l1", (2, 2))])
    assert [type(e) for e in queue.events] == [WallPlaced, LightPlaced]


async def test_two_tasks_emitting_get_unique_consecutive_seqs() -> None:
    queue = EventQueue("t")

    async def worker(name: str) -> None:
        for i in range(20):
            queue.emit_reasoning(f"{name}{i}")
            await asyncio.sleep(0)

    await asyncio.gather(worker("a"), worker("b"))
    assert [e.seq for e in queue.events] == list(range(1, 41))


async def test_the_reader_gets_at_once_an_event_emitted_before_it_started() -> None:
    queue = EventQueue("t")
    queue.emit_reasoning("one")
    queue.emit_reasoning("two")
    clock = HandClock()
    first = await queue.next_event(15.0, clock)
    second = await queue.next_event(15.0, clock)
    assert (first, second) == (queue.events[0], queue.events[1])
    assert clock.sleepers == 0


async def test_the_reader_is_told_quiet_when_the_interval_passes_with_no_event() -> None:
    queue = EventQueue("t")
    clock = HandClock()
    task = asyncio.create_task(queue.next_event(15.0, clock))
    await settle()
    assert not task.done()
    clock.advance(14.0)
    await settle()
    assert not task.done()
    clock.advance(1.0)
    assert await task is QUIET
    assert clock.sleepers == 0


async def test_the_reader_wakes_when_an_event_is_emitted_while_it_waits() -> None:
    queue = EventQueue("t")
    clock = HandClock()
    task = asyncio.create_task(queue.next_event(15.0, clock))
    await settle()
    event = queue.emit_reasoning("now")
    assert await task is event
    assert clock.sleepers == 0


async def test_after_the_ending_is_read_the_reader_is_told_the_stream_is_over() -> None:
    queue = EventQueue("t")
    clock = HandClock()
    queue.emit_reasoning("x")
    ending(queue, "completed")
    first = await queue.next_event(15.0, clock)
    assert isinstance(first, Reasoning)
    assert first.seq == 1
    assert isinstance(await queue.next_event(15.0, clock), Completed)
    assert await queue.next_event(15.0, clock) is END


async def test_a_waiting_reader_is_told_the_stream_is_over_when_the_ending_is_emitted() -> None:
    queue = EventQueue("t")
    clock = HandClock()
    task = asyncio.create_task(queue.next_event(15.0, clock))
    await settle()
    ending(queue, "cancelled")
    assert isinstance(await task, Cancelled)
    assert await queue.next_event(15.0, clock) is END
