"""Starting a trace of the team through the service (orchestrated trace, T033; spec FR-002,
FR-042 to FR-044, FR-054, FR-057; the workspace contract's CR-014).

The service runs under Uvicorn in the test's own event loop with the scripted team behind
the replay adapter, the fake toolbox and a clock moved by hand.
"""

import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from tests.replay.adapter import ReplayAdapter, Script, turn
from tests.replay.clock import HandClock
from tests.replay.kit import settle
from tests.replay.scripted import ScriptedModel, ScriptedTeam
from tests.replay.service import (
    API,
    FAKE_KEY,
    Service,
    environ_with_keys,
    image_bytes,
    iter_sse,
    replay_entries,
    settings_for,
)
from tests.replay.toolbox import FakeToolbox
from tracer.adapters.base import ModelRequest, ModelTurn
from tracer.api.app import create_app, session_of
from tracer.config import Settings
from tracer.store import Store
from tracer.trace.calls import CANCELLED
from tracer.trace.run import TraceRun

MODEL = "claude-haiku"
OTHER_PROVIDERS_MODEL = "openai-luna"


@dataclass
class Served:
    app: FastAPI
    http: httpx.AsyncClient
    adapter: ReplayAdapter
    toolbox: FakeToolbox
    clock: HandClock
    settings: Settings

    @property
    def run(self) -> TraceRun:
        run = session_of(self.app).trace
        assert isinstance(run, TraceRun)
        return run


def with_role_model(settings: Settings, role: str, model_id: str) -> Settings:
    """The settings with one role given a model of its own, as the configuration can."""
    team = settings.team
    if role == "orchestrator":
        return replace(
            settings, team=replace(team, orchestrator=replace(team.orchestrator, model=model_id))
        )
    changed = replace(team.role(role), model=model_id)  # type: ignore[arg-type]  # a role
    return replace(settings, team=replace(team, **{role: changed}))  # type: ignore[arg-type]


@asynccontextmanager
async def serve(
    tmp_path: Path,
    script: Script | None = None,
    *,
    agent: str = "team",
    without_key: tuple[str, ...] = (),
    role_models: dict[str, str] | None = None,
    team: dict[str, Any] | None = None,
    limits: dict[str, Any] | None = None,
    loaded: dict[str, Any] | None = None,
    **changes: object,
) -> AsyncGenerator[Served]:
    """``loaded`` changes settings of ``[tracer]`` after the file is loaded, for values the
    checks at start refuse beside the committed ones (a feed of a dozen lines)."""
    clock = HandClock()
    entries, adapter = replay_entries(ScriptedTeam() if script is None else script, clock)
    settings = settings_for(tmp_path, entries, prompts_dir=None, agent=agent, **changes)
    settings = replace(settings, **(loaded or {}))
    for role, model_id in (role_models or {}).items():
        settings = with_role_model(settings, role, model_id)
    if team:
        settings = replace(settings, team=replace(settings.team, **team))
    if limits:
        unsegmented = replace(settings.team.unsegmented, **limits)
        settings = replace(settings, team=replace(settings.team, unsegmented=unsegmented))
    store = Store(tmp_path / "store")
    toolbox = FakeToolbox(store, clock)
    app = create_app(
        settings, environ_with_keys(*without_key), entries, toolbox, clock, store=store
    )
    async with Service(app) as service, service.client() as http:
        try:
            yield Served(app, http, adapter, toolbox, clock, settings)
        finally:
            run = session_of(app).trace
            if isinstance(run, TraceRun) and run.running:
                run.stop(CANCELLED)
                await run.wait()


async def a_map(http: httpx.AsyncClient) -> str:
    response = await http.post(
        f"{API}/maps", params={"filename": "hall.png"}, content=image_bytes(400, 300)
    )
    assert response.status_code == 201, response.text
    map_id: str = response.json()["map_id"]
    grid = await http.put(f"{API}/maps/{map_id}/grid", json={"columns": 4, "crop_consent": False})
    assert grid.status_code == 200, grid.text
    return map_id


async def start(
    http: httpx.AsyncClient, map_id: str, model_id: str = MODEL, **stated: Any
) -> httpx.Response:
    body = {"map_id": map_id, "model_id": model_id, "changeable_geometry": True} | stated
    return await http.post(f"{API}/traces", json={k: v for k, v in body.items() if v != "absent"})


def problem(response: httpx.Response, status: int, kind: str) -> dict[str, Any]:
    assert response.status_code == status, response.text
    body: dict[str, Any] = response.json()
    assert body["kind"] == kind, body
    return body


async def traced(
    served: Served, model_id: str = MODEL, *, tick: float = 0.01, **stated: Any
) -> list[dict[str, Any]]:
    """Start a trace and read its stream to the end, moving the clock on a little at a time:
    the work in threads (the pictures) takes real time, and none on the hand clock.
    ``stated`` is added to the start, as ``segment=True``."""
    response = await start(served.http, await a_map(served.http), model_id, **stated)
    assert response.status_code == 201, response.text
    events: list[dict[str, Any]] = []

    async def read() -> None:
        async with served.http.stream("GET", response.json()["events_url"]) as stream:
            async for event in iter_sse(stream):
                if event.comment is None:
                    events.append(event.data)

    reading = asyncio.ensure_future(read())
    loop = asyncio.get_running_loop()
    give_up = loop.time() + 60.0
    while not reading.done():
        await settle(20)
        served.clock.advance(tick)
        await asyncio.sleep(0.001)
        assert loop.time() < give_up, "the trace did not end"
    await reading
    return events


# --- the settings -----------------------------------------------------------------------------


@pytest.mark.parametrize(("agent", "offers"), [("team", True), ("single", False)])
async def test_the_settings_say_whether_segmentation_is_offered(
    tmp_path: Path, agent: str, offers: bool
) -> None:
    script: Script = ScriptedTeam() if agent == "team" else ScriptedModel()
    async with serve(tmp_path, script, agent=agent) as served:
        settings = (await served.http.get(f"{API}/settings")).json()

    assert settings["offers_segmentation"] is offers


# --- a screen that is too old -----------------------------------------------------------------


@pytest.mark.parametrize("stated", [False, "absent"])
async def test_the_team_refuses_a_screen_that_does_not_apply_changes_before_a_trace_exists(
    tmp_path: Path, stated: Any
) -> None:
    async with serve(tmp_path) as served:
        map_id = await a_map(served.http)

        refusal = await start(served.http, map_id, changeable_geometry=stated)

        body = problem(refusal, 409, "screen_too_old")
        assert "reload" in body["message"]
        assert session_of(served.app).trace is None
        assert served.adapter.requests == [] and served.toolbox.calls == []
        # Nothing runs, so the same screen can still confirm another grid.
        again = await served.http.put(
            f"{API}/maps/{map_id}/grid", json={"columns": 4, "crop_consent": False}
        )
        assert again.status_code == 200


@pytest.mark.parametrize("stated", [False, "absent"])
async def test_the_single_agent_only_places_and_takes_a_screen_of_1_0(
    tmp_path: Path, stated: Any
) -> None:
    async with serve(tmp_path, ScriptedModel(), agent="single") as served:
        response = await start(served.http, await a_map(served.http), changeable_geometry=stated)

        assert response.status_code == 201, response.text


@pytest.mark.parametrize("agent", ["team", "single"])
@pytest.mark.parametrize(
    "stated",
    [
        {"segment": None},
        {"changeable_geometry": None},
        {"segment": "yes"},
        {"changeable_geometry": 1},
    ],
)
async def test_a_statement_that_is_neither_true_nor_false_is_an_invalid_request(
    tmp_path: Path, agent: str, stated: dict[str, Any]
) -> None:
    """Null too: absent means false, null means nothing."""
    script: Script = ScriptedTeam() if agent == "team" else ScriptedModel()
    async with serve(tmp_path, script, agent=agent) as served:
        refusal = await start(served.http, await a_map(served.http), **stated)

        problem(refusal, 422, "invalid_request")
        assert session_of(served.app).trace is None


@pytest.mark.parametrize("segment", [True, False])
async def test_the_segment_choice_is_accepted(tmp_path: Path, segment: bool) -> None:
    async with serve(tmp_path) as served:
        response = await start(served.http, await a_map(served.http), segment=segment)

        assert response.status_code == 201, response.text


# --- a provider's key -------------------------------------------------------------------------


async def test_the_users_model_on_a_provider_without_a_key_is_refused(tmp_path: Path) -> None:
    async with serve(tmp_path, without_key=("anthropic",)) as served:
        refusal = await start(served.http, await a_map(served.http))

        body = problem(refusal, 409, "provider_key_missing")
        assert "Anthropic Claude" in body["message"]
        assert session_of(served.app).trace is None


async def test_a_role_on_a_provider_without_a_key_is_refused_naming_the_role_and_the_provider(
    tmp_path: Path,
) -> None:
    """The user's model has its key; the reviewer was given a model of its own in the
    configuration, which the screen cannot show (spec FR-043)."""
    async with serve(
        tmp_path, without_key=("openai",), role_models={"reviewer": OTHER_PROVIDERS_MODEL}
    ) as served:
        refusal = await start(served.http, await a_map(served.http))

        body = problem(refusal, 409, "provider_key_missing")
        assert "Reviewer" in body["message"] and "OpenAI" in body["message"]
        assert FAKE_KEY not in json.dumps(body) and "OPENAI_API_KEY" not in json.dumps(body)
        assert session_of(served.app).trace is None
        assert served.adapter.requests == []


async def test_every_role_without_a_key_is_named(tmp_path: Path) -> None:
    async with serve(
        tmp_path,
        without_key=("openai", "google"),
        role_models={"walls": OTHER_PROVIDERS_MODEL, "orchestrator": "gemini-hydrogen"},
    ) as served:
        body = problem(
            await start(served.http, await a_map(served.http)), 409, "provider_key_missing"
        )

    for name in ("Walls", "OpenAI", "Orchestrator", "Google Gemini"):
        assert name in body["message"], name


async def test_a_role_with_its_own_model_whose_provider_has_a_key_starts(tmp_path: Path) -> None:
    async with serve(tmp_path, role_models={"reviewer": OTHER_PROVIDERS_MODEL}) as served:
        response = await start(served.http, await a_map(served.http))

        assert response.status_code == 201, response.text


async def test_the_single_agent_asks_only_for_the_users_models_key(tmp_path: Path) -> None:
    async with serve(
        tmp_path,
        ScriptedModel(),
        agent="single",
        without_key=("openai",),
        role_models={"reviewer": OTHER_PROVIDERS_MODEL},
    ) as served:
        response = await start(served.http, await a_map(served.http))

        assert response.status_code == 201, response.text


# --- the trace --------------------------------------------------------------------------------


async def test_with_the_team_configured_a_started_trace_is_the_teams(tmp_path: Path) -> None:
    async with serve(tmp_path) as served:
        events = await traced(served)
        run = served.run

    types = [event["type"] for event in events]
    assert types[0] == "phase_started" and types[-1] == "completed"
    phases = [
        (e["name"], e["position"], e["total"]) for e in events if e["type"] == "phase_started"
    ]
    assert phases == [
        ("Reading the map", 1, 3),
        ("Walls", 2, 3),
        ("Portals", 2, 3),
        ("Light sources", 2, 3),
        ("Reviewer", 2, 3),
        ("Checking the whole map", 3, 3),
    ]
    assert {
        kind: types.count(kind)
        for kind in ("items_changed", "items_removed", "wall_opened", "items_accepted")
    } == {
        "items_changed": 1,
        "items_removed": 1,
        "wall_opened": 1,
        "items_accepted": 1,
    }
    # What the contract's suite asks of a sample trace, less its rule that every phase has a
    # position of its own, which the team does not follow (research R3).
    assert len(phases) >= 3 and {total for _, _, total in phases} == {3}
    positions = [position for _, position, _ in phases]
    assert positions == sorted(positions) and set(positions) == {1, 2, 3}
    assert "reasoning" in types
    assert {e["outcome"] for e in events if e["type"] == "tool_call"} == {"succeeded", "failed"}
    assert {"wall_placed", "portal_placed", "light_placed"} <= set(types)
    ending = events[-1]
    # wall-1, wall-2, the two pieces of wall-3, the two portals and the light source.
    assert ending["counts"] == {"walls": 4, "portals": 2, "lights": 1}
    assert ending["model"]["id"] == MODEL
    assert run.state == "completed"
    assert [item.id for item in run.items.items] == [
        "wall-1",
        "wall-2",
        "wall-3.1",
        "wall-3.2",
        "portal-1",
        "portal-2",
        "light-1",
    ]
    assert {item.state for item in run.items.items} == {"accepted"}
    assert run.steps == len(served.adapter.requests)
    assert run.phases_reached == 6


async def test_with_the_single_agent_configured_a_started_trace_is_the_single_agents(
    tmp_path: Path,
) -> None:
    async with serve(tmp_path, ScriptedModel(), agent="single") as served:
        events = await traced(served)
        run = served.run

    types = [event["type"] for event in events]
    assert types[-1] == "completed"
    assert not {"items_changed", "items_removed", "wall_opened", "items_accepted"} & set(types)
    first = next(e["name"] for e in events if e["type"] == "phase_started")
    assert first == served.settings.phases[0].name
    assert run.items.count == 0 and run.committed.count > 0


async def test_the_export_of_a_team_trace_holds_the_items_on_the_map(tmp_path: Path) -> None:
    async with serve(tmp_path) as served:
        await traced(served)
        map_id = served.run.map.map_id

        export = await served.http.get(f"{API}/maps/{map_id}/export")

    assert export.status_code == 200, export.text
    assemble = next(c for c in served.toolbox.calls if c.tool == "assemble_uvtt")
    geometry = assemble.arguments["geometry"]
    assert [w["id"] for w in geometry["walls"]] == ["wall-1", "wall-2", "wall-3.1", "wall-3.2"]
    assert [d["id"] for d in geometry["doors"]] == ["portal-1", "portal-2"]
    assert [light["id"] for light in geometry["lights"]] == ["light-1"]


async def test_each_role_is_called_with_its_model_and_the_ending_names_the_users(
    tmp_path: Path,
) -> None:
    async with serve(tmp_path, role_models={"reviewer": "openai-terra"}) as served:
        events = await traced(served)
        run = served.run

    asked = {request.provider_model for request in served.adapter.requests}
    assert asked == {"claude-haiku-5-5", "gpt-6.1-terra"}
    by_reviewer = [r for r in served.adapter.requests if "accept_tile" in {t.name for t in r.tools}]
    assert {request.provider_model for request in by_reviewer} == {"gpt-6.1-terra"}
    assert events[-1]["model"]["id"] == MODEL
    # The cost is the sum over the calls, each priced by the model that was called.
    assert run.cost.total == sum(call.cost for call in run.calls.model)
    assert len({call.cost for call in run.calls.model}) == 2


# --- the limits of the team -------------------------------------------------------------------


async def test_the_cap_of_an_unsegmented_team_trace_is_the_teams_not_the_single_agents(
    tmp_path: Path,
) -> None:
    async with serve(
        tmp_path, limits={"budget_cap": __import__("decimal").Decimal("0.000001")}
    ) as served:
        events = await traced(served)

    assert events[-1]["type"] == "capped"
    assert "0.000001" in events[-1]["reason"]
    assert len(served.adapter.requests) == 1


async def test_the_time_limit_of_an_unsegmented_team_trace_is_the_teams(tmp_path: Path) -> None:
    from tests.replay.adapter import Timed

    def slow(request: ModelRequest) -> Timed | ModelTurn:
        return Timed(50.0, turn(text="Late."))

    async with serve(
        tmp_path, slow, limits={"max_trace_seconds": 7.0}, model_call_timeout_seconds=60.0
    ) as served:
        events = await traced(served, tick=0.25)

    assert events[-1]["type"] == "failed"
    assert "7 seconds" in events[-1]["reason"]
    assert events[-1]["elapsed_seconds"] == pytest.approx(7.0, abs=1.0)


async def test_a_final_check_out_of_steps_ends_the_trace_naming_its_own_limit(
    tmp_path: Path,
) -> None:
    team = ScriptedTeam()

    def never_ends(request: ModelRequest) -> ModelTurn:
        if "end_check" in {tool.name for tool in request.tools}:
            return turn(text="Still looking.")
        return team(request)

    async with serve(
        tmp_path, never_ends, team={"final_check_steps": 2}, output_corrections=5
    ) as served:
        events = await traced(served)
        run = served.run

    assert events[-1]["type"] == "failed"
    assert events[-1]["reason"] == "The trace took more than the 2 steps allowed."
    # Everything on the map is kept, provisional or not (spec FR-051).
    assert events[-1]["counts"] == {"walls": 4, "portals": 2, "lights": 1}
    assert run.state == "failed"
