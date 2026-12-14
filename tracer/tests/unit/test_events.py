"""The event queue (T012): seq, validation, the endings, the reader, committed items."""

import asyncio
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest
from jsonschema import Draft202012Validator
from pydantic import BaseModel, ValidationError

from tests.replay.clock import HandClock
from tracer.contract.models import (
    Cancelled,
    Capped,
    Completed,
    Counts,
    Failed,
    ItemsAccepted,
    ItemsChanged,
    ItemsRemoved,
    LightPlaced,
    ModelRef,
    Money,
    PhaseStarted,
    PortalPlaced,
    Reasoning,
    ToolCall,
    WallOpened,
    WallPlaced,
)
from tracer.trace.committed import CommittedItems, Item, LightSource, Portal, Wall
from tracer.trace.events import END, QUIET, EventQueue, ItemKind, ItemState, QueueClosedError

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


# --- contract 1.1.0: items that change (orchestrated trace, T028) -----------------------------

SCHEMA = Draft202012Validator(
    json.loads(
        (
            Path(__file__).resolve().parents[3]
            / "contracts/workspace/v1/schemas/events.schema.json"
        ).read_text(encoding="utf-8")
    )
)


def as_sent(event: object) -> dict[str, Any]:
    """The event as the stream writes it, checked against the contract's schema of 1.1.0."""
    assert isinstance(event, BaseModel)
    document: dict[str, Any] = json.loads(event.model_dump_json(exclude_none=True))
    cast(Any, SCHEMA).validate(document)
    return document


def test_a_placed_event_of_the_single_agent_carries_no_state() -> None:
    queue = EventQueue("t")

    sent = [
        as_sent(queue.emit_wall_placed("w", (0.0, 0.0), (1.0, 0.0))),
        as_sent(queue.emit_portal_placed("p", (0.0, 0.0), (1.0, 0.0))),
        as_sent(queue.emit_light_placed("l", (0.5, 0.5))),
    ]

    assert all("state" not in event for event in sent)


@pytest.mark.parametrize("state", ["provisional", "accepted"])
def test_an_item_of_each_kind_is_placed_with_its_state(state: ItemState) -> None:
    queue = EventQueue("t")

    wall = as_sent(queue.emit_placed("wall", "w", ((0.5, 0.25), (1.0, 0.0)), state))
    portal = as_sent(queue.emit_placed("portal", "p", ((2.0, 2.0), (3.0, 2.0)), state))
    light = as_sent(queue.emit_placed("light", "l", ((0.5, 0.5),), state))

    assert wall == {
        "type": "wall_placed",
        "trace_id": "t",
        "seq": 1,
        "id": "w",
        "a": {"x": 0.5, "y": 0.25},
        "b": {"x": 1.0, "y": 0.0},
        "state": state,
    }
    assert (portal["type"], portal["seq"], portal["state"]) == ("portal_placed", 2, state)
    assert light == {
        "type": "light_placed",
        "trace_id": "t",
        "seq": 3,
        "id": "l",
        "position": {"x": 0.5, "y": 0.5},
        "state": state,
    }


@pytest.mark.parametrize(
    ("kind", "points"),
    [
        ("wall", ((0.0, 0.0),)),
        ("portal", ((0.0, 0.0), (1.0, 0.0), (2.0, 0.0))),
        ("light", ((0.0, 0.0), (1.0, 0.0))),
        ("light", ()),
    ],
)
def test_an_item_with_the_wrong_number_of_points_is_refused_and_nothing_is_emitted(
    kind: ItemKind, points: tuple[tuple[float, float], ...]
) -> None:
    queue = EventQueue("t")

    with pytest.raises(ValueError, match="point"):
        queue.emit_placed(kind, "x", points, "provisional")

    assert queue.events == () and queue.last_seq == 0


def test_items_changed_is_one_event_for_the_whole_batch_with_who_and_why() -> None:
    queue = EventQueue("t")

    event = queue.emit_items_changed(
        [("w", ((0.0, 0.0), (2.5, 0.0))), ("l", ((1.0, 1.5),))], "Reviewer, tile 2", "Too long."
    )

    assert isinstance(event, ItemsChanged)
    assert as_sent(event) == {
        "type": "items_changed",
        "trace_id": "t",
        "seq": 1,
        "items": [
            {"id": "w", "a": {"x": 0.0, "y": 0.0}, "b": {"x": 2.5, "y": 0.0}},
            {"id": "l", "position": {"x": 1.0, "y": 1.5}},
        ],
        "by": "Reviewer, tile 2",
        "reason": "Too long.",
    }
    assert len(queue.events) == 1


def test_items_removed_is_one_event_for_the_whole_batch_with_who_and_why() -> None:
    queue = EventQueue("t")

    event = queue.emit_items_removed(["w1", "l2"], "Walls", "A table, not a wall.")

    assert isinstance(event, ItemsRemoved)
    assert as_sent(event) == {
        "type": "items_removed",
        "trace_id": "t",
        "seq": 1,
        "ids": ["w1", "l2"],
        "by": "Walls",
        "reason": "A table, not a wall.",
    }


def test_wall_opened_is_one_event_with_the_pieces_the_portal_and_their_states() -> None:
    queue = EventQueue("t")

    event = queue.emit_wall_opened(
        "w",
        [("w.1", (0.0, 0.0), (1.0, 0.0), "accepted"), ("w.2", (2.0, 0.0), (4.0, 0.0), "accepted")],
        ("door", (1.0, 0.0), (2.0, 0.0), "provisional"),
        "Portals",
        "A door.",
    )

    assert isinstance(event, WallOpened)
    assert as_sent(event) == {
        "type": "wall_opened",
        "trace_id": "t",
        "seq": 1,
        "wall_id": "w",
        "pieces": [
            {
                "id": "w.1",
                "a": {"x": 0.0, "y": 0.0},
                "b": {"x": 1.0, "y": 0.0},
                "state": "accepted",
            },
            {
                "id": "w.2",
                "a": {"x": 2.0, "y": 0.0},
                "b": {"x": 4.0, "y": 0.0},
                "state": "accepted",
            },
        ],
        "portal": {
            "id": "door",
            "a": {"x": 1.0, "y": 0.0},
            "b": {"x": 2.0, "y": 0.0},
            "state": "provisional",
        },
        "by": "Portals",
        "reason": "A door.",
    }


def test_a_wall_opened_over_its_whole_length_has_no_piece() -> None:
    queue = EventQueue("t")

    event = queue.emit_wall_opened(
        "w", [], ("door", (0.0, 0.0), (2.0, 0.0), "provisional"), "Portals", "All of it."
    )

    assert as_sent(event)["pieces"] == []


def test_items_accepted_names_the_items_and_nobody() -> None:
    queue = EventQueue("t")

    event = queue.emit_items_accepted(["a", "b"])

    assert isinstance(event, ItemsAccepted)
    assert as_sent(event) == {
        "type": "items_accepted",
        "trace_id": "t",
        "seq": 1,
        "ids": ["a", "b"],
    }


def _too_many_pieces(queue: EventQueue) -> object:
    piece = ("p", (0.0, 0.0), (1.0, 0.0), "accepted")
    door = ("d", (1.0, 0.0), (2.0, 0.0), "provisional")
    return queue.emit_wall_opened("w", [piece, piece, piece], door, "By", "Why.")


def _nothing_changed(queue: EventQueue) -> object:
    return queue.emit_items_changed([], "By", "Why.")


def _nothing_removed(queue: EventQueue) -> object:
    return queue.emit_items_removed([], "By", "Why.")


def _nothing_accepted(queue: EventQueue) -> object:
    return queue.emit_items_accepted([])


def _changed_to_nowhere(queue: EventQueue) -> object:
    return queue.emit_items_changed([("x", ())], "By", "Why.")


@pytest.mark.parametrize(
    "emit",
    [_nothing_changed, _nothing_removed, _nothing_accepted, _too_many_pieces, _changed_to_nowhere],
)
def test_an_event_the_contract_refuses_is_not_emitted(emit: Callable[[EventQueue], object]) -> None:
    queue = EventQueue("t")

    with pytest.raises((ValidationError, ValueError)):
        emit(queue)

    assert queue.events == () and queue.last_seq == 0


def test_none_of_the_four_events_ends_a_trace() -> None:
    queue = EventQueue("t")
    queue.emit_items_changed([("l", ((1.0, 1.0),))], "By", "Why.")
    queue.emit_items_removed(["l"], "By", "Why.")
    queue.emit_wall_opened("w", [], ("d", (0.0, 0.0), (1.0, 0.0), "provisional"), "By", "Why.")
    queue.emit_items_accepted(["d"])

    assert not queue.closed
    assert [event.seq for event in queue.events] == [1, 2, 3, 4]
