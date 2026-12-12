"""The trace run: its states, its one stop mechanism and its ending (task T023; plan.md
"Events, endings and limits"; data-model.md "Trace" and section 6).

Model turns are written by hand and played by the replay adapter; the toolbox is the fake one
and the clock is moved by hand. Abandoning what is in flight is measured in real time by the
helper of T017.
"""

import asyncio
import time
from pathlib import Path
from typing import Any

import pytest

from tests.replay.abandon import abandon
from tests.replay.adapter import USAGE, Timed, ask, to_last_phase, turn
from tests.replay.kit import (
    COLUMNS,
    FOUND,
    HEIGHT,
    ROWS,
    WIDTH,
    RunKit,
    build_run,
    picture_size,
    play_run,
    settle,
    until,
)
from tracer.adapters.base import ModelRequest, ModelTurn, UserEntry
from tracer.agent.actions import ToolRequest
from tracer.contract.models import (
    Cancelled,
    Capped,
    Completed,
    Counts,
    Failed,
    ModelRef,
    PhaseStarted,
    WallPlaced,
)
from tracer.fixed import STOP_DEADLINE_SECONDS, VIEW_MARGIN_PX
from tracer.maps.proposal import GridMeasurement
from tracer.toolbox import ToolSucceeded
from tracer.trace.calls import CANCELLED, CAPPED, COMPLETED, READER_WENT_AWAY, failed
from tracer.trace.cost import contract_amount, price
from tracer.trace.reasons import Cause
from tracer.trace.run import StreamAlreadyOpened, TraceRun, _raised_at  # pyright: ignore[reportPrivateUsage]

ENDINGS = {"completed", "cancelled", "failed", "capped"}


def crop(note: str = "Looking at the top-left cell.", x: float = 0.0) -> ToolRequest:
    region = {"x": x, "y": 0.0, "width": 1.0, "height": 1.0}
    return ask("crop_region", note=note, region=region)


def fin() -> ToolRequest:
    return ask("finish", note="The map is traced.")


def wall(item_id: str = "w1") -> ToolRequest:
    item = {"id": item_id, "a": {"x": 0.0, "y": 0.0}, "b": {"x": 1.0, "y": 0.0}}
    return ask("commit_walls", note="Placing a wall.", walls=[item])


def always(*requests: ToolRequest) -> Any:
    def script(request: ModelRequest) -> ModelTurn:
        return turn(*requests)

    return script


SLOW = Timed(10_000.0, turn(fin()))
"""A model call that is still in flight whenever a test stops the trace."""


async def opened_and_in_flight(kit: RunKit) -> None:
    """Open the run and wait until its model call is in flight."""
    kit.run.open()
    await until(lambda: kit.adapter.in_flight == 1)


async def stopped(kit: RunKit) -> float:
    """Wait for the run to have ended; the real time that took."""
    began = time.perf_counter()
    await asyncio.wait_for(kit.run.wait(), 10.0)
    return time.perf_counter() - began


def assert_one_ending(kit: RunKit, ending: str) -> None:
    """Exactly one ending event, the last event, of this kind; nothing can follow it."""
    assert [kind for kind in kit.types if kind in ENDINGS] == [ending]
    assert kit.types[-1] == ending
    assert kit.run.events.closed
    assert kit.run.state == ending
    assert kit.run.running is False


# --- the states -------------------------------------------------------------------------------


async def test_a_trace_does_no_work_until_its_stream_is_opened(tmp_path: Path) -> None:
    """FR-020: nothing is spent on a trace nobody is watching."""
    kit = build_run(tmp_path, [turn(fin())], measurement=None)

    await settle()
    kit.clock.advance(10_000.0)
    await settle()

    assert kit.run.state == "started" and kit.run.running is False
    assert kit.run.stream_opened is False
    assert kit.adapter.requests == [] and kit.toolbox.calls == []
    assert kit.events == () and kit.records == []
    assert kit.clock.sleepers == 0


async def test_the_trace_runs_from_the_opening_of_its_stream_to_its_ending(
    tmp_path: Path,
) -> None:
    kit = build_run(tmp_path, [SLOW], model_call_timeout_seconds=20_000)

    await opened_and_in_flight(kit)

    assert kit.run.state == "running" and kit.run.running is True
    assert kit.run.stream_opened is True
    assert kit.run.ending is None
    kit.clock.advance(10_000.0)  # past the limit on total time, which ends it
    await stopped(kit)
    assert kit.run.running is False


async def test_a_stream_is_opened_once(tmp_path: Path) -> None:
    """FR-048: a trace cannot be joined again, also after it ended."""
    kit = build_run(tmp_path, [*to_last_phase(4), turn(fin())])
    await play_run(kit)

    with pytest.raises(StreamAlreadyOpened):
        kit.run.open()

    assert len(kit.adapter.requests) == len(kit.settings.phases)
    assert_one_ending(kit, "completed")


# --- completed --------------------------------------------------------------------------------


async def test_a_finished_trace_ends_as_completed_with_what_the_contract_asks(
    tmp_path: Path,
) -> None:
    script = [Timed(3.0, turn(wall("w1"), wall("w2"))), *to_last_phase(4), Timed(4.5, turn(fin()))]
    kit = build_run(tmp_path, script)

    await play_run(kit, tick=0.5)

    assert_one_ending(kit, "completed")
    (event,) = kit.of(Completed)
    assert event.counts == Counts(walls=2, portals=0, lights=0)
    assert event.elapsed_seconds == 7.5 == kit.run.elapsed_seconds
    assert event.cost == contract_amount(6 * price(USAGE, kit.settings.models[0].prices), "USD")
    assert event.model == ModelRef(id=kit.settings.models[0].id, name="The model's name")
    assert event.seq == len(kit.events) == kit.run.events.last_seq
    assert kit.run.ending == COMPLETED
    assert len(kit.of(PhaseStarted)) == len(kit.settings.phases) == kit.run.phases_reached
    assert kit.run.steps == 6
    assert (kit.run.started_at, kit.run.ended_at) == (0.0, 7.5)
    assert kit.run.started_wall is not None and kit.run.started_wall.tzinfo is not None


async def test_the_record_is_written_once_after_the_ending_event(tmp_path: Path) -> None:
    seen: list[tuple[str, bool]] = []
    kit = build_run(
        tmp_path,
        [*to_last_phase(4), turn(fin())],
        record=lambda r: seen.append((r.state, r.events.closed)),
    )

    await play_run(kit)

    assert seen == [("completed", True)]


async def test_a_record_that_cannot_be_written_changes_nothing_else(tmp_path: Path) -> None:
    def fails(run: TraceRun) -> None:
        raise OSError("no space left on device")

    kit = build_run(tmp_path, [*to_last_phase(4), turn(fin())], record=fails)

    await play_run(kit)

    assert_one_ending(kit, "completed")


# --- the first view and the measurement -------------------------------------------------------


async def test_the_model_is_first_shown_the_whole_map_with_numbered_edges(tmp_path: Path) -> None:
    kit = build_run(tmp_path, [turn(fin())])

    await play_run(kit)

    first = kit.adapter.requests[0].conversation[0]
    assert isinstance(first, UserEntry)
    assert f"{COLUMNS} columns by {ROWS} rows" in first.text
    (picture,) = first.images
    assert picture.media_type == "image/png"
    assert picture_size(picture) == (WIDTH + 2 * VIEW_MARGIN_PX, HEIGHT + 2 * VIEW_MARGIN_PX)
    assert kit.adapter.requests[0].system == "You trace maps.\n"


async def test_the_grid_is_measured_when_the_trace_starts_if_it_was_not_before(
    tmp_path: Path,
) -> None:
    """For the record: where the measured grid starts (FR-083). No model is asked."""
    kit = build_run(tmp_path, [*to_last_phase(4), turn(fin())], measurement=None)

    await play_run(kit)

    first = kit.toolbox.calls[0]
    assert first.tool == "propose_grids"
    assert first.arguments == {"image_id": kit.run.map.original_image_id}
    assert kit.run.measurement is not None and kit.run.measurement.status == "found"
    assert kit.measured == [kit.run.measurement]
    assert_one_ending(kit, "completed")


async def test_a_measurement_already_made_is_not_made_again(tmp_path: Path) -> None:
    kit = build_run(tmp_path, [turn(fin())], measurement=FOUND)

    await play_run(kit)

    assert kit.toolbox.calls == [] and kit.measured == []
    assert kit.run.measurement == FOUND


async def test_a_grid_that_cannot_be_measured_does_not_stop_the_trace(tmp_path: Path) -> None:
    kit = build_run(
        tmp_path, [*to_last_phase(4), turn(fin())], measurement=GridMeasurement("unavailable")
    )
    kit.toolbox.answer_next("propose_grids", ToolSucceeded({"found": False, "proposals": []}))

    await play_run(kit)

    assert kit.run.measurement == GridMeasurement("not_found")
    assert_one_ending(kit, "completed")


# --- the one stop mechanism -------------------------------------------------------------------


async def test_a_cancel_abandons_the_model_call_and_ends_the_trace_as_cancelled(
    tmp_path: Path,
) -> None:
    """FR-043: within two seconds, whatever the agent is doing."""
    kit = build_run(tmp_path, [Timed(2.0, turn(wall())), SLOW])
    kit.run.open()
    await until(lambda: kit.adapter.in_flight == 1)
    kit.clock.advance(2.0)
    await until(lambda: len(kit.adapter.requests) == 2 and kit.adapter.in_flight == 1)

    kit.run.stop(CANCELLED)
    seconds = await stopped(kit)

    assert seconds < STOP_DEADLINE_SECONDS
    assert_one_ending(kit, "cancelled")
    (event,) = kit.of(Cancelled)
    assert event.counts == Counts(walls=1, portals=0, lights=0)  # what was committed is kept
    assert event.elapsed_seconds == 2.0
    assert event.cost == contract_amount(price(USAGE, kit.settings.models[0].prices), "USD")
    assert kit.adapter.abandoned == 1 and kit.adapter.in_flight == 0
    assert kit.run.calls.model[-1].outcome == "abandoned"
    assert kit.run.ending == CANCELLED
    assert kit.run.committed.count == 1
    assert len(kit.records) == 1


async def test_no_call_starts_after_a_stop(tmp_path: Path) -> None:
    """SC-006."""
    kit = build_run(tmp_path, always(crop()))
    kit.toolbox.delay_next("crop_region", 50.0)
    kit.run.open()
    await until(lambda: kit.toolbox.in_flight == 1)

    kit.run.stop(CANCELLED)
    await stopped(kit)
    kit.clock.advance(10_000.0)
    await settle()

    assert kit.toolbox.abandoned == 1
    assert len(kit.adapter.requests) == 1 and len(kit.toolbox.calls) == 1
    assert kit.run.calls.toolbox[-1].outcome == "abandoned"
    assert_one_ending(kit, "cancelled")
    assert kit.clock.sleepers == 0  # the limit on total time waits no longer


async def test_the_first_stop_wins_and_later_ones_change_nothing(tmp_path: Path) -> None:
    kit = build_run(tmp_path, [SLOW])
    await opened_and_in_flight(kit)

    kit.run.stop(CANCELLED)
    kit.run.stop(failed(Cause.UNEXPECTED))
    kit.run.stop(CAPPED)
    await stopped(kit)
    before = kit.events
    kit.run.stop(failed(Cause.STEP_LIMIT))
    await settle()

    assert kit.run.ending == CANCELLED
    assert_one_ending(kit, "cancelled")
    assert kit.events == before
    assert len(kit.records) == 1


async def test_a_stop_after_the_trace_completed_changes_nothing(tmp_path: Path) -> None:
    kit = build_run(tmp_path, [*to_last_phase(4), turn(fin())])
    await play_run(kit)

    kit.run.stop(CANCELLED)
    await settle()

    assert kit.run.ending == COMPLETED
    assert_one_ending(kit, "completed")
    assert len(kit.records) == 1


async def test_a_cancel_before_the_stream_is_opened_is_reported_when_it_is(
    tmp_path: Path,
) -> None:
    """The contract: nothing was done and nothing is spent."""
    kit = build_run(tmp_path, [turn(fin())], measurement=None)

    kit.run.stop(CANCELLED)
    await settle()
    assert kit.run.state == "started" and kit.events == ()
    kit.run.open()
    await stopped(kit)

    assert kit.types == ["cancelled"]
    assert_one_ending(kit, "cancelled")
    assert kit.of(Cancelled)[0].counts == Counts(walls=0, portals=0, lights=0)
    assert kit.adapter.requests == [] and kit.toolbox.calls == []
    assert kit.clock.sleepers == 0
    assert kit.records == []  # a trace that never began leaves no record


async def test_the_reader_going_away_stops_the_trace_as_a_cancel_does(tmp_path: Path) -> None:
    """FR-048. The stream route calls stop when it is itself cancelled; the helper of T017
    plays that reader and measures how long the trace takes to end."""
    kit = build_run(tmp_path, [SLOW])

    async def reader() -> None:
        kit.run.open()
        try:
            await kit.run.wait()
        except asyncio.CancelledError:
            kit.run.stop(READER_WENT_AWAY)
            await kit.run.wait()
            raise

    result = await abandon(reader, lambda: kit.adapter.in_flight == 1)

    assert result.seconds < STOP_DEADLINE_SECONDS
    assert result.left_running == set()
    assert kit.adapter.abandoned == 1
    assert_one_ending(kit, "cancelled")
    assert kit.run.ending == READER_WENT_AWAY
    assert len(kit.records) == 1  # no event can be sent, and the record is written


async def test_a_toolbox_call_in_flight_is_abandoned_by_a_stop(tmp_path: Path) -> None:
    kit = build_run(tmp_path, always(crop()))
    kit.toolbox.delay_next("crop_region", 10_000.0)

    async def reader() -> None:
        kit.run.open()
        try:
            await kit.run.wait()
        except asyncio.CancelledError:
            kit.run.stop(CANCELLED)
            await kit.run.wait()
            raise

    result = await abandon(reader, lambda: kit.toolbox.in_flight == 1)

    assert result.seconds < STOP_DEADLINE_SECONDS
    assert result.left_running == set()
    assert kit.toolbox.abandoned == 1
    assert_one_ending(kit, "cancelled")


# --- failed and capped ------------------------------------------------------------------------


async def test_the_limit_on_total_time_ends_the_trace_as_failed(tmp_path: Path) -> None:
    """FR-086: measured from the moment the agent starts, on the injected clock."""
    # The model call may take longer than the whole trace here, so that it is the limit on
    # total time that ends it and not the call's own timeout.
    kit = build_run(tmp_path, [SLOW], max_trace_seconds=600, model_call_timeout_seconds=20_000)
    kit.clock.advance(500.0)  # before the stream is opened: not the trace's time
    await opened_and_in_flight(kit)

    kit.clock.advance(599.0)
    await settle()
    assert kit.run.running is True
    kit.clock.advance(1.0)
    seconds = await stopped(kit)

    assert seconds < STOP_DEADLINE_SECONDS
    assert_one_ending(kit, "failed")
    (event,) = kit.of(Failed)
    assert event.reason_kind == "invalid_model_output"
    assert event.reason == "The trace took longer than the 600 seconds allowed."
    assert event.elapsed_seconds == 600.0
    assert kit.adapter.abandoned == 1
    assert kit.run.ending == failed(Cause.TOTAL_TIME_LIMIT)
    assert len(kit.adapter.requests) == 1


async def test_a_limit_reached_in_the_graph_ends_the_trace_as_failed_with_its_reason(
    tmp_path: Path,
) -> None:
    kit = build_run(tmp_path, always(wall("w1")), step_limit=3)

    await play_run(kit)

    assert_one_ending(kit, "failed")
    (event,) = kit.of(Failed)
    assert event.reason_kind == "invalid_model_output"
    assert event.reason == "The trace took more than the 3 steps allowed."
    assert event.counts == Counts(walls=1, portals=0, lights=0)
    assert event.cost is not None and event.elapsed_seconds is not None
    assert [e.id for e in kit.of(WallPlaced)] == ["w1"]
    assert kit.run.ending == failed(Cause.STEP_LIMIT)
    assert kit.run.steps == 3
    assert len(kit.records) == 1


async def test_the_most_committed_items_is_stated_in_the_reason(tmp_path: Path) -> None:
    kit = build_run(tmp_path, [turn(wall("w1")), turn(wall("w2"))], max_committed_items=1)

    await play_run(kit)

    assert kit.of(Failed)[0].reason == "The trace placed the most items allowed, 1."


async def test_the_cap_ends_the_trace_as_capped_with_the_budget_in_the_reason(
    tmp_path: Path,
) -> None:
    kit = build_run(tmp_path, always(crop()), budget_cap="0.0001")

    await play_run(kit)

    assert_one_ending(kit, "capped")
    (event,) = kit.of(Capped)
    assert event.reason == "The trace reached its budget of 0.0001 USD."
    assert event.cost == contract_amount(price(USAGE, kit.settings.models[0].prices), "USD")
    assert kit.run.ending == CAPPED
    assert len(kit.adapter.requests) == 1


async def test_an_unexpected_error_ends_the_trace_as_failed_and_says_nothing_of_it(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    def script(request: ModelRequest) -> ModelTurn:
        raise RuntimeError("the secret detail of the error")

    kit = build_run(tmp_path, script)

    await play_run(kit)

    assert_one_ending(kit, "failed")
    (event,) = kit.of(Failed)
    assert event.reason_kind == "internal_error"
    assert event.reason == "The trace stopped because of an internal error."
    assert "secret detail" not in event.model_dump_json()
    assert kit.run.ending == failed(Cause.UNEXPECTED)
    assert any("RuntimeError" in record.getMessage() for record in caplog.records)
    # Nor in the log: an error nobody foresaw may quote anything, a key included (FR-045).
    assert "secret detail" not in caplog.text
    assert len(kit.records) == 1


async def test_a_picture_missing_from_the_store_is_an_internal_error(tmp_path: Path) -> None:
    kit = build_run(tmp_path, [turn(crop()), turn(fin())])
    region = {"x_px": 0, "y_px": 0, "width_px": 100, "height_px": 100}
    missing = {"image_id": "img-0123456789abcdef", "width_px": 100, "height_px": 100}
    kit.toolbox.answer_next("crop_region", ToolSucceeded({**missing, "region": region, "scale": 1}))

    await play_run(kit)

    assert_one_ending(kit, "failed")
    assert kit.of(Failed)[0].reason_kind == "internal_error"


async def test_what_was_committed_is_kept_whatever_the_ending(tmp_path: Path) -> None:
    """FR-049."""
    kit = build_run(tmp_path, [turn(wall("w1")), turn(text="No action.")], output_corrections=0)

    await play_run(kit)

    assert_one_ending(kit, "failed")
    assert kit.of(Failed)[0].reason == "The model's output could not be used."
    assert [item.id for item in kit.run.committed.items] == ["w1"]


def test_where_an_error_was_raised_is_its_frames_without_its_message() -> None:
    def raises() -> None:
        raise RuntimeError("the secret detail of the error")

    with pytest.raises(RuntimeError) as caught:
        raises()
    where = _raised_at(caught.value)

    assert "secret detail" not in where
    assert where.endswith("in raises") and "test_run.py:" in where
    assert " > " in where  # this test's own frame, then the function's


def test_an_error_that_was_never_raised_has_no_place() -> None:
    assert _raised_at(RuntimeError("never raised")) == "an unknown place"
