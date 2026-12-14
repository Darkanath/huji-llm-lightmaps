"""The single agent selected in the configuration (orchestrated trace, T048; spec FR-002,
User Story 5; data-model.md sections 1 and 10).

With ``agent = "single"`` under ``[tracer]`` the service is Feature 3's: the settings offer no
segmentation, a screen that does not state that it applies changes is served, the trace is the
single agent's in its phases and limits, nothing of the orchestrated trace is on the stream,
and the record is the single agent's, version 1.0.0.

The service runs under Uvicorn in the test's own event loop with the scripted single agent
behind the replay adapter, the fake toolbox and a clock moved by hand.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from tests.api.test_team_start import (
    MODEL,
    OTHER_PROVIDERS_MODEL,
    a_map,
    problem,
    serve,
    start,
    traced,
)
from tests.contract.test_team_record import of, the, valid
from tests.replay.scripted import ScriptedModel
from tests.replay.service import API, FAKE_KEY, iter_sse
from tracer.api.app import session_of
from tracer.trace.record import RECORD_VERSION, record_lines

FEATURE_3_EVENTS = {
    "phase_started",
    "reasoning",
    "tool_call",
    "wall_placed",
    "portal_placed",
    "light_placed",
    "completed",
    "cancelled",
    "failed",
    "capped",
}
"""Every event a trace of the single-pass contract can send."""

TEAM_ACTIONS = {
    "write_brief",
    "place_walls",
    "place_portals",
    "place_lights",
    "change_items",
    "remove_items",
    "open_wall",
    "done",
    "accept_tile",
    "send_back",
    "end_check",
}
"""What the team is offered and the single agent never is."""

FEATURE_3_LINES = {"trace", "model_call", "toolbox_call", "commit", "summary"}

type Line = dict[str, Any]


def single(tmp_path: Path, **changes: Any) -> Any:
    return serve(tmp_path, ScriptedModel(), agent="single", **changes)


def written(records_dir: Path) -> list[Line]:
    (file,) = records_dir.glob("*.jsonl")
    return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]


# --- the settings -----------------------------------------------------------------------------


async def test_the_settings_offer_no_segmentation(tmp_path: Path) -> None:
    async with single(tmp_path) as served:
        settings = (await served.http.get(f"{API}/settings")).json()

    assert settings["offers_segmentation"] is False
    assert settings["simulated"] is False


# --- the start --------------------------------------------------------------------------------


@pytest.mark.parametrize("stated", [False, "absent"])
async def test_a_start_without_changeable_geometry_is_served(tmp_path: Path, stated: Any) -> None:
    async with single(tmp_path) as served:
        response = await start(served.http, await a_map(served.http), changeable_geometry=stated)

        assert response.status_code == 201, response.text
        assert session_of(served.app).trace is not None


async def test_a_start_that_asks_for_tiles_is_served_and_the_map_is_not_cut(
    tmp_path: Path,
) -> None:
    """The screen shows no switch, so an older or a hand-made request is the only way to
    ask; the single agent has no tiles to cut."""
    async with single(tmp_path) as served:
        await traced(served, segment=True)
        run = served.run

    assert run.state == "completed"
    assert run.tiles == () and run.team is None
    assert run.budget_cap == served.settings.budget_cap
    assert run.max_trace_seconds == served.settings.max_trace_seconds


async def test_an_unknown_model_is_still_refused(tmp_path: Path) -> None:
    async with single(tmp_path) as served:
        refusal = await start(served.http, await a_map(served.http), "no-such-model")

        problem(refusal, 422, "model_unknown")
        assert session_of(served.app).trace is None


async def test_the_users_model_without_its_providers_key_is_still_refused(tmp_path: Path) -> None:
    async with single(tmp_path, without_key=("anthropic",)) as served:
        refusal = await start(served.http, await a_map(served.http))

        body = problem(refusal, 409, "provider_key_missing")
        assert "Anthropic Claude" in body["message"]
        assert FAKE_KEY not in json.dumps(body)
        assert session_of(served.app).trace is None
        assert served.adapter.requests == []


async def test_a_role_model_without_its_key_does_not_refuse_the_single_agent_and_is_not_used(
    tmp_path: Path,
) -> None:
    async with single(
        tmp_path, without_key=("openai",), role_models={"reviewer": OTHER_PROVIDERS_MODEL}
    ) as served:
        await traced(served)

    assert served.run.state == "completed"
    assert {request.provider_model for request in served.adapter.requests} == {
        served.run.model.provider_model
    }


# --- the trace --------------------------------------------------------------------------------


async def test_the_trace_is_the_single_agents_in_its_phases_and_actions(tmp_path: Path) -> None:
    async with single(tmp_path) as served:
        events = await traced(served)
        run = served.run

    phases = [
        (e["name"], e["position"], e["total"]) for e in events if e["type"] == "phase_started"
    ]
    configured = served.settings.phases
    assert phases == [
        (phase.name, position, len(configured))
        for position, phase in enumerate(configured, start=1)
    ]
    offered = {tool.name for request in served.adapter.requests for tool in request.tools}
    assert "commit_walls" in offered and "finish" in offered
    assert not offered & TEAM_ACTIONS
    assert run.team is None and run.items.count == 0 and run.committed.count > 0
    assert events[-1]["type"] == "completed"
    assert events[-1]["model"]["id"] == MODEL


async def test_nothing_of_the_orchestrated_trace_is_on_the_stream(tmp_path: Path) -> None:
    async with single(tmp_path) as served:
        events = await traced(served)

    assert {event["type"] for event in events} <= FEATURE_3_EVENTS
    placed = [e for e in events if e["type"] in ("wall_placed", "portal_placed", "light_placed")]
    assert placed, "the scripted single agent commits items"
    for event in placed:
        assert "state" not in event, event
        assert not any("state" in item for item in event.get("items", ())), event
    assert not any("by" in event for event in events)


async def test_a_cancelled_single_trace_sends_nothing_new_either(tmp_path: Path) -> None:
    """The ending that does not complete is Feature 3's too."""
    async with single(tmp_path) as served:
        response = await start(served.http, await a_map(served.http))
        trace_id = response.json()["trace_id"]
        cancel = await served.http.post(f"{API}/traces/{trace_id}/cancel")
        assert cancel.status_code == 202

        async with served.http.stream("GET", response.json()["events_url"]) as stream:
            events = [e.data async for e in iter_sse(stream) if e.comment is None]

    assert [event["type"] for event in events] == ["cancelled"]


# --- the record -------------------------------------------------------------------------------


async def test_the_record_is_the_single_agents_version_1_0_0(tmp_path: Path) -> None:
    async with single(tmp_path) as served:
        await traced(served)
        lines = record_lines(served.run)
        on_disk = written(served.settings.records_dir)

    assert on_disk == json.loads(json.dumps(lines))
    valid(lines)
    assert RECORD_VERSION == "1.0.0"
    header = the(lines, "trace")
    assert header["record_version"] == "1.0.0"
    assert {line["type"] for line in lines} <= FEATURE_3_LINES
    assert of(lines, "commit"), "the single agent's commits are recorded"
    for key in ("agent", "roles", "tiles", "segment_requested", "candidates_handed_over"):
        assert key not in header, key
    assert "team" not in header["settings"]
    assert header["settings"]["step_limit"] == served.settings.step_limit
    assert header["settings"]["phases"] == [phase.name for phase in served.settings.phases]
    for line in of(lines, "model_call") + of(lines, "toolbox_call"):
        assert "actor" not in line and "handed_over" not in line, line
    summary = the(lines, "summary")
    for key in ("toolbox_calls", "failed_tiles", "feed_lines_left_out", "export_partial_because"):
        assert key not in summary, key
    assert summary["phases_total"] == len(served.settings.phases)


async def test_the_record_of_a_single_trace_that_asked_for_tiles_says_nothing_of_them(
    tmp_path: Path,
) -> None:
    async with single(tmp_path) as served:
        await traced(served, segment=True)
        lines = record_lines(served.run)

    assert the(lines, "trace")["record_version"] == "1.0.0"
    assert "segment_requested" not in the(lines, "trace")
