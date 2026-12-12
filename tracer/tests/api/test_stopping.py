"""Cancel and a dropped stream (task T036; FR-043, FR-048, FR-080; SC-005, SC-006).

Each test replays the recorded Anthropic trace of T035 altered at the point of the stop: a
model call or a toolbox call made to last 60 seconds on the injected clock, which the trace
is then stopped during. The service runs under Uvicorn in the test's own event loop, so the
stream, the cancel and the dropped connection are real; the toolbox is the fake one and the
clock is moved by hand.

**Within 2 seconds on the injected clock.** After the stop the test moves the clock on a
tenth of a second at a time until the trace has ended, and requires less than
``STOP_DEADLINE_SECONDS`` to have passed on it: a stop that waited for the call to finish
would need the call's 60 seconds. Real time is held to the same limit.

**Nothing starts after the ending (SC-006).** After every ending the clock is moved far past
anything still waiting, and the model calls and toolbox calls are counted again.

The real Anthropic adapter passes the abandon helper against its local fake server in
``tests/agent/test_anthropic_adapter.py``
(``test_a_call_in_flight_is_abandoned_at_once_and_leaves_nothing_running``).
"""

import asyncio
import json
import time
from pathlib import Path
from typing import Any

import pytest

from tests.replay.clock import HandClock
from tests.replay.kit import settle, until
from tests.replay.recorded import (
    ANTHROPIC,
    Replayed,
    Stream,
    committed_before,
    first_step_calling,
    replayed,
    slow_once,
)
from tests.replay.recorder import load
from tests.replay.service import API
from tests.replay.toolbox import FakeToolbox
from tracer.api.app import session_of
from tracer.fixed import STOP_DEADLINE_SECONDS
from tracer.trace.calls import CANCELLED, READER_WENT_AWAY

RECORDING = load(ANTHROPIC)
RUNS = 20
CALL_SECONDS = 60.0
"""How long the call the trace is stopped during would last on the injected clock."""
HEADER = "lightmaps-export-completeness"
TOOLS = ("crop_region", "detect_segments", "overlay_geometry")
"""The toolbox tools the recorded trace calls."""


def hand(served: Replayed) -> HandClock:
    assert isinstance(served.clock, HandClock)
    return served.clock


def fake(served: Replayed) -> FakeToolbox:
    assert isinstance(served.toolbox, FakeToolbox)
    return served.toolbox


async def ended(served: Replayed, stream: Stream) -> tuple[list[dict[str, Any]], float, float]:
    """Read the stream to its end, moving the clock on a tenth of a second at a time: the
    events, and the time that passed on the injected clock and in real time."""
    clock = hand(served)
    clock_from, real_from = clock.now(), time.perf_counter()
    rest = asyncio.ensure_future(stream.rest())
    while not rest.done():
        await settle()
        if rest.done():
            break
        assert clock.now() - clock_from < CALL_SECONDS, "the stop waited for the call to end"
        clock.advance(0.1)
        await asyncio.sleep(0.001)
    return await rest, clock.now() - clock_from, time.perf_counter() - real_from


async def nothing_starts_after(served: Replayed) -> None:
    """SC-006: with the clock moved far on, no model call and no toolbox call was added."""
    model_calls, toolbox_calls = len(served.adapter.requests), len(fake(served).calls)
    hand(served).advance(10_000.0)
    await settle()
    assert len(served.adapter.requests) == model_calls
    assert len(fake(served).calls) == toolbox_calls
    assert served.adapter.in_flight == 0 and fake(served).in_flight == 0


# --- the recording itself, over the fake toolbox ----------------------------------------------


async def test_the_recording_unaltered_completes_over_the_fake_toolbox(tmp_path: Path) -> None:
    """What every test below alters: left alone it is the whole trace."""
    async with replayed(tmp_path, None, RECORDING) as served:
        events = await served.trace(await served.map())

        assert events[-1]["type"] == "completed"
        assert events[-1]["counts"] == RECORDING.counts
        assert len(served.adapter.requests) == len(RECORDING.turns)


# --- cancel (FR-043; SC-005) ------------------------------------------------------------------


@pytest.mark.parametrize("run", range(RUNS))
async def test_a_cancel_during_a_model_call_of_60_seconds_ends_within_two_seconds(
    tmp_path: Path, run: int
) -> None:
    """20 of 20: the call stopped during is a different step of the recording each run."""
    step = run % len(RECORDING.turns)
    script = slow_once(RECORDING, step, CALL_SECONDS)
    async with replayed(tmp_path, None, RECORDING, script=script) as served:
        started = await served.start(await served.map())
        async with Stream(served.http, started["events_url"]) as stream:
            await until(lambda: served.adapter.in_flight == 1)

            response = await served.http.post(f"{API}/traces/{started['trace_id']}/cancel")
            events, on_clock, in_real_time = await ended(served, stream)

        assert response.status_code == 202
        assert on_clock < STOP_DEADLINE_SECONDS and in_real_time < STOP_DEADLINE_SECONDS
        assert [e["type"] for e in events if e["type"] == "cancelled"] == ["cancelled"]
        assert events[-1]["type"] == "cancelled"
        assert events[-1]["counts"] == committed_before(RECORDING, step)
        assert served.run.ending == CANCELLED
        assert served.adapter.abandoned == 1
        assert len(served.adapter.requests) == step + 1
        await nothing_starts_after(served)


@pytest.mark.parametrize("run", range(RUNS))
async def test_a_cancel_during_a_toolbox_call_ends_within_two_seconds(
    tmp_path: Path, run: int
) -> None:
    """20 of 20: the toolbox call stopped during is of a different tool from run to run."""
    tool = TOOLS[run % len(TOOLS)]
    step = first_step_calling(RECORDING, tool)
    async with replayed(tmp_path, None, RECORDING) as served:
        map_id = await served.map()
        fake(served).delay_next(tool, CALL_SECONDS)
        started = await served.start(map_id)
        async with Stream(served.http, started["events_url"]) as stream:
            await until(lambda: fake(served).in_flight == 1)

            response = await served.http.post(f"{API}/traces/{started['trace_id']}/cancel")
            events, on_clock, in_real_time = await ended(served, stream)

        assert response.status_code == 202
        assert on_clock < STOP_DEADLINE_SECONDS and in_real_time < STOP_DEADLINE_SECONDS
        assert [e["type"] for e in events if e["type"] == "cancelled"] == ["cancelled"]
        assert events[-1]["type"] == "cancelled"
        assert events[-1]["counts"] == committed_before(RECORDING, step)
        assert fake(served).abandoned == 1
        assert fake(served).calls[-1].tool == tool
        assert len(served.adapter.requests) == step + 1
        await nothing_starts_after(served)


async def test_a_cancel_before_the_stream_is_opened_does_no_work(tmp_path: Path) -> None:
    async with replayed(tmp_path, None, RECORDING) as served:
        started = await served.start(await served.map())
        toolbox_calls = len(fake(served).calls)

        response = await served.http.post(f"{API}/traces/{started['trace_id']}/cancel")
        async with Stream(served.http, started["events_url"]) as stream:
            events = await stream.rest()

        assert response.status_code == 202
        assert [e["type"] for e in events] == ["cancelled"]
        assert events[0]["counts"] == {"walls": 0, "portals": 0, "lights": 0}
        assert served.adapter.requests == []
        assert len(fake(served).calls) == toolbox_calls
        await nothing_starts_after(served)


async def test_a_new_trace_can_start_after_a_cancel_and_runs_to_its_end(tmp_path: Path) -> None:
    step = first_step_calling(RECORDING, "commit_portals")  # the walls are committed by then
    script = slow_once(RECORDING, step, CALL_SECONDS)
    async with replayed(tmp_path, None, RECORDING, script=script) as served:
        map_id = await served.map()
        started = await served.start(map_id)
        async with Stream(served.http, started["events_url"]) as stream:
            await until(lambda: served.adapter.in_flight == 1)
            await served.http.post(f"{API}/traces/{started['trace_id']}/cancel")
            first, _, _ = await ended(served, stream)
        assert first[-1]["type"] == "cancelled"
        assert first[-1]["counts"]["walls"] == RECORDING.counts["walls"]

        second = await served.trace(map_id)

        assert second[-1]["type"] == "completed"
        assert second[-1]["counts"] == RECORDING.counts
        assert all(event["trace_id"] != started["trace_id"] for event in second)
        export = await served.http.get(f"{API}/maps/{map_id}/export")
        assert export.status_code == 200 and export.headers[HEADER] == "complete"


# --- the reader goes away (FR-048) ------------------------------------------------------------


async def test_the_reader_going_away_stops_the_trace_and_is_noted_in_the_record(
    tmp_path: Path,
) -> None:
    step = first_step_calling(RECORDING, "commit_portals")
    script = slow_once(RECORDING, step, CALL_SECONDS)
    async with replayed(tmp_path, None, RECORDING, script=script) as served:
        started = await served.start(await served.map())
        async with Stream(served.http, started["events_url"]) as stream:
            await stream.next()
            await until(lambda: served.adapter.in_flight == 1)
        run = served.run
        clock_from, real_from = hand(served).now(), time.perf_counter()

        await asyncio.wait_for(run.wait(), STOP_DEADLINE_SECONDS)

        assert time.perf_counter() - real_from < STOP_DEADLINE_SECONDS
        assert hand(served).now() - clock_from < STOP_DEADLINE_SECONDS
        assert run.state == "cancelled" and run.ending == READER_WENT_AWAY
        assert served.adapter.abandoned == 1
        assert len(served.adapter.requests) == step + 1
        await nothing_starts_after(served)

        # The record says the trace was cancelled because its reader went away, and holds
        # what was committed until then.
        (record,) = Path(served.settings.records_dir).glob("*.jsonl")
        lines = [json.loads(line) for line in record.read_text(encoding="utf-8").splitlines()]
        summary = lines[-1]
        assert summary["type"] == "summary"
        assert (summary["ending"], summary["reader_went_away"]) == ("cancelled", True)
        assert summary["counts"] == committed_before(RECORDING, step)
        assert len(summary["geometry"]["walls"]) == RECORDING.counts["walls"]

        # The map can be traced again.
        assert session_of(served.app).trace_running is False


async def test_a_cancel_is_not_noted_as_the_reader_going_away(tmp_path: Path) -> None:
    script = slow_once(RECORDING, 0, CALL_SECONDS)
    async with replayed(tmp_path, None, RECORDING, script=script) as served:
        started = await served.start(await served.map())
        async with Stream(served.http, started["events_url"]) as stream:
            await until(lambda: served.adapter.in_flight == 1)
            await served.http.post(f"{API}/traces/{started['trace_id']}/cancel")
            await ended(served, stream)
        await served.run.wait()

        (record,) = Path(served.settings.records_dir).glob("*.jsonl")
        summary = json.loads(record.read_text(encoding="utf-8").splitlines()[-1])
        assert (summary["ending"], summary["reader_went_away"]) == ("cancelled", False)
