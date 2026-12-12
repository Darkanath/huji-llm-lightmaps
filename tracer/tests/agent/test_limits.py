"""The limits of a trace (task T037; FR-044, FR-046, FR-047, FR-080; SC-006; data-model.md
section 6).

Each test replays the recorded Anthropic trace of T035 with one setting of ``[tracer]`` made
small enough for the recorded trace to reach it, or with one reply altered at the point of
the failure. The service runs over the fake toolbox on a clock moved by hand.

* ``budget_cap``: the trace ends as capped after the call that reached the cap; that call's
  answer is not acted on.
* ``step_limit``, ``max_committed_items``, ``max_trace_seconds``: the trace ends as failed
  with the fixed sentence of its cause.
* ``max_actions_per_step``: the actions beyond it are answered as not carried out, and the
  trace goes on.
* The pause between two tries of a model call is waited on the injected clock and is
  abandoned by a stop.

After every ending: no model call and no toolbox call starts (SC-006).
"""

from decimal import Decimal
from pathlib import Path

import pytest

from tests.replay.adapter import Timed
from tests.replay.kit import settle, until
from tests.replay.recorded import (
    ANTHROPIC,
    Replayed,
    Stream,
    committed_before,
    fake,
    first_at,
    first_step_calling,
    hand,
    model_toolbox_calls,
    nothing_starts_after,
    read_to_end,
    replayed,
    slow_once,
    toolbox_requests_before,
)
from tests.replay.recorder import load
from tests.replay.service import API
from tracer.adapters.base import ProviderFailure, ToolResultEntry
from tracer.fixed import STOP_DEADLINE_SECONDS
from tracer.trace.cost import price

RECORDING = load(ANTHROPIC)
TURNS = RECORDING.turns
NOTHING = {"walls": 0, "portals": 0, "lights": 0}


def step_reaching(served: Replayed, cap: Decimal) -> int:
    """The step (from 0) whose call takes the recorded trace's cost to the cap."""
    prices = next(m.prices for m in served.settings.models if m.id == RECORDING.model_id)
    total = Decimal(0)
    for step, turn in enumerate(TURNS):
        total += price(turn.usage, prices)
        if total >= cap:
            return step
    raise AssertionError(f"the recorded trace never reaches {cap}")


# --- the budget cap (FR-044) ------------------------------------------------------------------


@pytest.mark.parametrize("cap", ["0.05", "0.30", "0.50"])
async def test_the_cap_ends_the_trace_as_capped_after_the_call_that_reached_it(
    tmp_path: Path, cap: str
) -> None:
    async with replayed(tmp_path, None, RECORDING, budget_cap=cap) as served:
        step = step_reaching(served, Decimal(cap))
        events = await served.trace(await served.map())
        ending = events[-1]

        assert ending["type"] == "capped"
        assert ending["reason"] == f"The trace reached its budget of {cap} USD."
        assert "reason_kind" not in ending
        assert ending["cost"]["amount"] >= float(cap)
        assert [e["type"] for e in events if e["type"] in ("capped", "failed", "completed")] == [
            "capped"
        ]
        # The call that reached the cap was made, and no call after it.
        assert len(served.adapter.requests) == step + 1
        # Its answer is not acted on: nothing it asked for was called or committed.
        assert ending["counts"] == committed_before(RECORDING, step)
        assert model_toolbox_calls(served) == toolbox_requests_before(RECORDING, step)
        await nothing_starts_after(served)


async def test_a_cap_the_trace_stays_under_changes_nothing(tmp_path: Path) -> None:
    async with replayed(tmp_path, None, RECORDING, budget_cap="100.00") as served:
        events = await served.trace(await served.map())

        assert events[-1]["type"] == "completed"
        assert events[-1]["counts"] == RECORDING.counts


# --- the step limit (FR-046) ------------------------------------------------------------------


@pytest.mark.parametrize("limit", [1, 5, len(TURNS) - 1])
async def test_the_step_limit_ends_the_trace_as_failed_with_its_sentence(
    tmp_path: Path, limit: int
) -> None:
    async with replayed(tmp_path, None, RECORDING, step_limit=limit) as served:
        events = await served.trace(await served.map())
        ending = events[-1]

        assert ending["type"] == "failed"
        assert ending["reason_kind"] == "invalid_model_output"
        assert ending["reason"] == f"The trace took more than the {limit} steps allowed."
        # Every allowed step was made and acted on, and none beyond.
        assert len(served.adapter.requests) == limit
        assert ending["counts"] == committed_before(RECORDING, limit)
        assert model_toolbox_calls(served) == toolbox_requests_before(RECORDING, limit)
        await nothing_starts_after(served)


async def test_a_step_limit_of_exactly_the_traces_steps_lets_it_complete(tmp_path: Path) -> None:
    async with replayed(tmp_path, None, RECORDING, step_limit=len(TURNS)) as served:
        events = await served.trace(await served.map())

        assert events[-1]["type"] == "completed"


# --- the most committed items (FR-046) --------------------------------------------------------


async def test_the_most_committed_items_ends_the_trace_as_failed_with_its_sentence(
    tmp_path: Path,
) -> None:
    """The walls fit; the portals would take the trace past the limit: that commit is
    refused whole and the trace ends."""
    walls, portals = RECORDING.counts["walls"], RECORDING.counts["portals"]
    limit = walls + portals - 1
    step = first_step_calling(RECORDING, "commit_portals")
    async with replayed(tmp_path, None, RECORDING, max_committed_items=limit) as served:
        events = await served.trace(await served.map())
        ending = events[-1]

        assert ending["type"] == "failed"
        assert ending["reason_kind"] == "invalid_model_output"
        assert ending["reason"] == f"The trace placed the most items allowed, {limit}."
        assert ending["counts"] == {"walls": walls, "portals": 0, "lights": 0}
        assert [e["type"] for e in events if e["type"] == "portal_placed"] == []
        assert len(served.adapter.requests) == step + 1
        await nothing_starts_after(served)


async def test_reaching_the_most_committed_items_exactly_is_accepted(tmp_path: Path) -> None:
    limit = sum(RECORDING.counts.values())
    async with replayed(tmp_path, None, RECORDING, max_committed_items=limit) as served:
        events = await served.trace(await served.map())

        assert events[-1]["type"] == "completed"
        assert events[-1]["counts"] == RECORDING.counts


# --- the total time (FR-047) ------------------------------------------------------------------


@pytest.mark.parametrize("step", [0, first_step_calling(RECORDING, "commit_portals")])
async def test_the_total_time_ends_the_trace_as_failed_with_its_sentence(
    tmp_path: Path, step: int
) -> None:
    """A model call that would last 60 seconds, in a trace allowed 30."""
    script = slow_once(RECORDING, step, 60.0)
    async with replayed(tmp_path, None, RECORDING, script=script, max_trace_seconds=30) as served:
        started = await served.start(await served.map())
        async with Stream(served.http, started["events_url"]) as stream:
            await until(lambda: served.adapter.in_flight == 1)
            events, on_clock, _ = await read_to_end(served, stream, tick=0.5)
        ending = events[-1]

        assert ending["type"] == "failed"
        assert ending["reason_kind"] == "invalid_model_output"
        assert ending["reason"] == "The trace took longer than the 30 seconds allowed."
        assert 30.0 <= on_clock < 30.0 + STOP_DEADLINE_SECONDS
        assert ending["elapsed_seconds"] == pytest.approx(30.0, abs=STOP_DEADLINE_SECONDS)
        assert ending["counts"] == committed_before(RECORDING, step)
        assert served.adapter.abandoned == 1
        assert len(served.adapter.requests) == step + 1
        await nothing_starts_after(served)


async def test_the_total_time_ends_a_trace_waiting_on_the_toolbox(tmp_path: Path) -> None:
    async with replayed(tmp_path, None, RECORDING, max_trace_seconds=30) as served:
        map_id = await served.map()
        fake(served).delay_next("detect_segments", 60.0)
        started = await served.start(map_id)
        async with Stream(served.http, started["events_url"]) as stream:
            await until(lambda: fake(served).in_flight == 1)
            events, on_clock, _ = await read_to_end(served, stream, tick=0.5)

        assert events[-1]["type"] == "failed"
        assert events[-1]["reason"] == "The trace took longer than the 30 seconds allowed."
        assert on_clock < 30.0 + STOP_DEADLINE_SECONDS
        assert fake(served).abandoned == 1
        await nothing_starts_after(served)


# --- the most actions in one step (FR-025) ----------------------------------------------------


async def test_actions_beyond_the_most_per_step_are_answered_as_not_carried_out(
    tmp_path: Path,
) -> None:
    """The first recorded answer asks for four looks. With two allowed, two are carried out,
    the other two are answered as not carried out, and the trace goes on."""
    asked = TURNS[0].tool_requests
    assert [request.name for request in asked] == ["crop_region"] * 4
    async with replayed(tmp_path, None, RECORDING, max_actions_per_step=2) as served:
        events = await served.trace(await served.map())

        second = served.adapter.requests[1]
        results = {
            entry.request_id: entry
            for entry in second.conversation
            if isinstance(entry, ToolResultEntry)
        }
        said = "Not carried out: at most 2 actions are carried out in one step."
        assert [results[request.id].failed for request in asked] == [False, False, True, True]
        assert [results[request.id].text for request in asked[2:]] == [said, said]
        first_step = [e for e in events if e["type"] == "tool_call"][:4]
        assert [(e["tool"], e["outcome"]) for e in first_step] == [
            ("crop_region", "succeeded"),
            ("crop_region", "succeeded"),
            ("crop_region", "failed"),
            ("crop_region", "failed"),
        ]
        assert [e["outcome_summary"] for e in first_step[2:]] == [said, said]
        # The toolbox was called for the first two only, and the trace is not ended by it.
        expected = sum(
            sum(request.name == "crop_region" for request in turn.tool_requests[:2])
            for turn in TURNS
        )
        assert sum(call.tool == "crop_region" for call in fake(served).calls) == expected
        assert events[-1]["type"] == "completed"
        assert len(served.adapter.requests) == len(TURNS)
        await nothing_starts_after(served)


async def test_with_the_committed_limit_of_actions_the_recorded_trace_is_whole(
    tmp_path: Path,
) -> None:
    """The recorded trace never asks for more than the committed limit in one answer."""
    async with replayed(tmp_path, None, RECORDING) as served:
        assert max(len(turn.tool_requests) for turn in TURNS) <= (
            served.settings.max_actions_per_step
        )


# --- the pause between two tries of a model call (FR-042) -------------------------------------


async def test_the_pause_between_tries_is_waited_on_the_injected_clock(tmp_path: Path) -> None:
    step = 3
    script = first_at(RECORDING, step, [ProviderFailure("unavailable")])
    async with replayed(tmp_path, None, RECORDING, script=script) as served:
        pause = served.settings.provider_retry_pause_seconds
        started = await served.start(await served.map())
        async with Stream(served.http, started["events_url"]) as stream:
            await until(lambda: len(served.adapter.requests) == step + 1)
            await settle()

            # The call failed; nothing is tried again while the clock stands still.
            assert len(served.adapter.requests) == step + 1
            hand(served).advance(pause - 0.01)
            await settle()
            assert len(served.adapter.requests) == step + 1

            hand(served).advance(0.01)
            events, _, _ = await read_to_end(served, stream)

        assert events[-1]["type"] == "completed"
        assert events[-1]["counts"] == RECORDING.counts
        assert len(served.adapter.requests) == len(TURNS) + 1
        assert served.adapter.requests[step].conversation == (
            served.adapter.requests[step + 1].conversation
        )


async def test_a_stop_abandons_the_pause_between_tries(tmp_path: Path) -> None:
    step = 3
    script = first_at(RECORDING, step, [ProviderFailure("unavailable")])
    async with replayed(tmp_path, None, RECORDING, script=script) as served:
        started = await served.start(await served.map())
        async with Stream(served.http, started["events_url"]) as stream:
            await until(lambda: len(served.adapter.requests) == step + 1)
            await settle()

            response = await served.http.post(f"{API}/traces/{started['trace_id']}/cancel")
            events, on_clock, in_real_time = await read_to_end(
                served, stream, at_most=served.settings.provider_retry_pause_seconds
            )

        assert response.status_code == 202
        assert events[-1]["type"] == "cancelled"
        assert on_clock < STOP_DEADLINE_SECONDS and in_real_time < STOP_DEADLINE_SECONDS
        assert events[-1]["counts"] == committed_before(RECORDING, step)
        # The call is not tried again, however long one waits.
        assert len(served.adapter.requests) == step + 1
        await nothing_starts_after(served)


async def test_the_total_time_abandons_the_pause_between_tries(tmp_path: Path) -> None:
    """A call that keeps failing, each try lasting 20 seconds, in a trace allowed 30: the
    limit falls in a pause or a try, and the trace ends there."""
    failing = Timed(20.0, ProviderFailure("unavailable"))
    script = first_at(RECORDING, 0, [failing, failing, failing])
    async with replayed(tmp_path, None, RECORDING, script=script, max_trace_seconds=30) as served:
        started = await served.start(await served.map())
        async with Stream(served.http, started["events_url"]) as stream:
            await until(lambda: served.adapter.in_flight == 1)
            events, on_clock, _ = await read_to_end(served, stream, tick=0.5)

        assert events[-1]["type"] == "failed"
        assert events[-1]["reason"] == "The trace took longer than the 30 seconds allowed."
        assert 30.0 <= on_clock < 30.0 + STOP_DEADLINE_SECONDS
        # One try of 20 seconds, the pause, and the second try under way: no third.
        assert len(served.adapter.requests) == 2
        assert events[-1]["counts"] == NOTHING
        await nothing_starts_after(served)
