"""A model per role and candidate lines left out (orchestrated trace, T049; research R13;
data-model.md section 1, ``[tracer.team.roles.<agent>].model`` and
``[tracer.team].hand_over_candidates``; spec FR-037, FR-042, FR-043, User Story 5).

The service runs under Uvicorn in the test's own event loop, the fake toolbox and a clock
moved by hand, with **one replay adapter per provider**: a call is seen to go to the adapter
of the provider of the model it was made with, which one adapter shared by every provider
cannot show. Each adapter plays the stateless scripted team.
"""

import asyncio
import json
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from tests.api.test_team_start import MODEL, a_map, problem, start, with_role_model
from tests.contract.test_team_record import of, the, valid
from tests.replay.adapter import ReplayAdapter, Script, ask, turn
from tests.replay.clock import HandClock
from tests.replay.kit import settle
from tests.replay.scripted import ScriptedTeam
from tests.replay.service import Service, environ_with_keys, iter_sse, settings_for
from tests.replay.toolbox import FakeToolbox
from tracer.adapters.base import (
    AssistantEntry,
    ModelRequest,
    ModelTurn,
    ProviderFailure,
    UserEntry,
)
from tracer.adapters.registry import AdapterEntry, effort_levels
from tracer.api.app import create_app, session_of
from tracer.config import ModelSettings, Settings, TeamSettings
from tracer.store import Store
from tracer.trace.calls import CANCELLED
from tracer.trace.cost import price
from tracer.trace.record import record_lines
from tracer.trace.run import TraceRun

type Line = dict[str, Any]

PROVIDERS = ("anthropic", "openai", "google")

SEAT_OF_ACTION = (
    ("write_brief", "brief"),
    ("end_check", "final_check"),
    ("accept_tile", "reviewer"),
    ("place_walls", "walls"),
    ("place_portals", "portals"),
    ("place_lights", "lights"),
)
AGENT_OF_SEAT = {
    "brief": "orchestrator",
    "final_check": "orchestrator",
    "reviewer": "reviewer",
    "walls": "walls",
    "portals": "portals",
    "lights": "lights",
}


def seat_of(request: ModelRequest) -> str:
    offered = {tool.name for tool in request.tools}
    return next(seat for action, seat in SEAT_OF_ACTION if action in offered)


def handed_over(request: ModelRequest) -> str:
    """The texts the backend gave the conversation before its first answer."""
    texts: list[str] = []
    for entry in request.conversation:
        if isinstance(entry, AssistantEntry):
            break
        if isinstance(entry, UserEntry):
            texts.append(entry.text)
    return "\n".join(texts)


@dataclass
class Served:
    app: FastAPI
    http: httpx.AsyncClient
    adapters: dict[str, ReplayAdapter]
    toolbox: FakeToolbox
    clock: HandClock
    settings: Settings

    @property
    def run(self) -> TraceRun:
        run = session_of(self.app).trace
        assert isinstance(run, TraceRun)
        return run

    def requests(self, provider: str) -> list[ModelRequest]:
        return self.adapters[provider].requests

    @property
    def every_request(self) -> list[tuple[str, ModelRequest]]:
        return [(p, r) for p in PROVIDERS for r in self.adapters[p].requests]


@asynccontextmanager
async def serve(
    tmp_path: Path,
    scripts: dict[str, Script] | None = None,
    *,
    role_models: dict[str, str] | None = None,
    team: Callable[[TeamSettings], TeamSettings] | None = None,
    without_key: tuple[str, ...] = (),
) -> AsyncGenerator[Served]:
    """The service with an adapter of its own for each provider, each playing its script:
    the scripted team unless ``scripts`` names another."""
    clock = HandClock()
    adapters = {
        provider: ReplayAdapter((scripts or {}).get(provider, ScriptedTeam()), clock)
        for provider in PROVIDERS
    }
    levels = effort_levels()
    entries = {
        name: AdapterEntry(efforts=levels[name], build=lambda key, a=adapters[name]: a)
        for name in PROVIDERS
    }
    settings = settings_for(tmp_path, entries, agent="team")
    for role, model_id in (role_models or {}).items():
        settings = with_role_model(settings, role, model_id)
    if team is not None:
        settings = replace(settings, team=team(settings.team))
    store = Store(tmp_path / "store")
    toolbox = FakeToolbox(store, clock)
    app = create_app(
        settings, environ_with_keys(*without_key), entries, toolbox, clock, store=store
    )
    async with Service(app) as service, service.client() as http:
        try:
            yield Served(app, http, adapters, toolbox, clock, settings)
        finally:
            run = session_of(app).trace
            if isinstance(run, TraceRun) and run.running:
                run.stop(CANCELLED)
                await run.wait()


async def traced(served: Served, *, tick: float = 0.01) -> list[dict[str, Any]]:
    response = await start(served.http, await a_map(served.http))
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


def recorded(served: Served) -> list[Line]:
    lines = valid(record_lines(served.run))
    (file,) = served.settings.records_dir.glob("*.jsonl")
    on_disk = [json.loads(text) for text in file.read_text(encoding="utf-8").splitlines()]
    assert on_disk == json.loads(json.dumps(lines))
    return lines


def model_of(settings: Settings, model_id: str) -> ModelSettings:
    model = settings.model(model_id)
    assert model is not None
    return model


# --- a model per role -------------------------------------------------------------------------

ROLE_MODELS = [
    pytest.param("reviewer", "openai-terra", id="reviewer-on-openai"),
    pytest.param("walls", "gemini-hydrogen", id="walls-on-google"),
    pytest.param("orchestrator", "openai-luna", id="orchestrator-on-openai"),
    pytest.param("reviewer", "claude-opus", id="reviewer-on-another-anthropic-model"),
]


@pytest.mark.parametrize(("role", "model_id"), ROLE_MODELS)
async def test_a_role_with_its_own_model_is_called_through_that_models_adapter(
    tmp_path: Path, role: str, model_id: str
) -> None:
    async with serve(tmp_path, role_models={role: model_id}) as served:
        events = await traced(served)
        own, users = model_of(served.settings, model_id), model_of(served.settings, MODEL)

    assert events[-1]["type"] == "completed"
    for provider, request in served.every_request:
        agent = AGENT_OF_SEAT[seat_of(request)]
        expected = own if agent == role else users
        assert provider == expected.provider_id, (agent, provider)
        assert request.provider_model == expected.provider_model, agent
        assert request.effort == expected.effort, agent
    called = {AGENT_OF_SEAT[seat_of(request)] for _, request in served.every_request}
    assert role in called and called - {role}, "both models were called"
    # The ending names the model the user picked (research R13).
    assert events[-1]["model"]["id"] == MODEL


@pytest.mark.parametrize(("role", "model_id"), ROLE_MODELS)
async def test_each_call_is_priced_at_the_prices_of_the_model_it_was_made_with(
    tmp_path: Path, role: str, model_id: str
) -> None:
    async with serve(tmp_path, role_models={role: model_id}) as served:
        await traced(served)
        run = served.run
        own, users = model_of(served.settings, model_id), model_of(served.settings, MODEL)

    assert own.prices != users.prices, "the test needs two models of different prices"
    for call in run.calls.model:
        assert call.actor is not None
        prices = own.prices if call.actor.agent == role else users.prices
        assert call.cost == price(call.usage, prices), call.actor
    assert {call.cost for call in run.calls.model if call.actor and call.actor.agent == role}
    assert run.cost.total == sum(call.cost for call in run.calls.model)


@pytest.mark.parametrize(("role", "model_id"), ROLE_MODELS)
async def test_the_record_names_each_roles_model_and_each_calls(
    tmp_path: Path, role: str, model_id: str
) -> None:
    async with serve(tmp_path, role_models={role: model_id}) as served:
        await traced(served)
        lines = recorded(served)
        own, users = model_of(served.settings, model_id), model_of(served.settings, MODEL)

    header = the(lines, "trace")
    assert header["model"]["id"] == MODEL
    for agent, stated in header["roles"].items():
        expected = own if agent == role else users
        assert stated["model"]["id"] == expected.id, agent
        assert stated["model"]["provider"] == expected.provider_id, agent
        assert stated["model"]["gen_ai.request.model"] == expected.provider_model, agent
        assert stated["effort"] == expected.effort, agent
        assert stated["prices"]["output"] == str(expected.prices.output), agent
    assert set(header["roles"]) == {"orchestrator", "walls", "portals", "lights", "reviewer"}
    for line in of(lines, "model_call"):
        expected = own if line["actor"]["agent"] == role else users
        assert line["gen_ai.request.model"] == expected.provider_model, line["actor"]


async def test_every_role_on_the_users_model_names_it_for_each(tmp_path: Path) -> None:
    async with serve(tmp_path) as served:
        await traced(served)
        lines = recorded(served)

    roles = the(lines, "trace")["roles"]
    assert {stated["model"]["id"] for stated in roles.values()} == {MODEL}
    assert served.requests("openai") == served.requests("google") == []


async def test_a_role_whose_provider_has_no_key_is_refused_before_any_adapter_is_called(
    tmp_path: Path,
) -> None:
    async with serve(
        tmp_path, role_models={"walls": "gemini-hydrogen"}, without_key=("google",)
    ) as served:
        refusal = await start(served.http, await a_map(served.http))

        body = problem(refusal, 409, "provider_key_missing")
        assert "Walls" in body["message"] and "Google Gemini" in body["message"]
        assert session_of(served.app).trace is None
    assert served.every_request == []
    assert served.toolbox.calls == []


async def test_a_roles_provider_that_rejects_the_call_ends_the_trace_on_that_provider(
    tmp_path: Path,
) -> None:
    """The reviewer's provider does not accept its key: the trace fails at the reviewer's
    first call, and the call is recorded against the reviewer's model."""
    rejected = ProviderFailure("rejected", key_not_accepted=True)
    async with serve(
        tmp_path,
        {"openai": [rejected]},
        role_models={"reviewer": "openai-terra"},
    ) as served:
        events = await traced(served)
        lines = recorded(served)
        terra = model_of(served.settings, "openai-terra")

    assert events[-1]["type"] == "failed"
    (asked,) = served.requests("openai")
    assert seat_of(asked) == "reviewer"
    # No call of any role after the failure.
    reviewers = [r for r in served.requests("anthropic") if seat_of(r) == "reviewer"]
    assert reviewers == []
    assert "final_check" not in {seat_of(r) for r in served.requests("anthropic")}
    failed_call = of(lines, "model_call")[-1]
    assert failed_call["actor"]["agent"] == "reviewer"
    assert failed_call["outcome"] == "rejected"
    assert failed_call["gen_ai.request.model"] == terra.provider_model
    assert failed_call["cost"]["amount"] == "0.000000"


# --- candidate lines --------------------------------------------------------------------------


def candidates(on: bool) -> Callable[[TeamSettings], TeamSettings]:
    return lambda team: replace(team, hand_over_candidates=on)


def walls_ask_for_candidates(request: ModelRequest) -> ModelTurn:
    """The scripted team, with the walls role asking the toolbox for candidate lines in its
    first step."""
    first = not any(isinstance(entry, AssistantEntry) for entry in request.conversation)
    if seat_of(request) == "walls" and first:
        return turn(ask("detect_segments", note="Looking for lines myself.", min_length=0.5))
    return ScriptedTeam()(request)


def walls_first_request(served: Served) -> ModelRequest:
    return next(r for _, r in served.every_request if seat_of(r) == "walls")


async def test_with_candidates_off_the_walls_role_is_handed_none_and_told_it_may_ask(
    tmp_path: Path,
) -> None:
    async with serve(tmp_path, team=candidates(False)) as served:
        events = await traced(served)
        run = served.run
        lines = recorded(served)

    assert events[-1]["type"] == "completed"
    handed = [call for call in run.calls.toolbox if call.handed_over]
    assert handed, "the hand-over still crops the tile"
    assert "detect_segments" not in {call.tool for call in handed}
    assert "detect_segments" not in {call.tool for call in served.toolbox.calls}
    walls = walls_first_request(served)
    text = handed_over(walls)
    assert "Candidate lines are not handed over" in text and "detect_segments" in text
    assert "c1" not in text
    assert "detect_segments" in {tool.name for tool in walls.tools}
    header = the(lines, "trace")
    assert header["candidates_handed_over"] is False
    assert header["settings"]["team"]["hand_over_candidates"] is False
    summary = the(lines, "summary")
    assert "detect_segments" not in summary["toolbox_calls"]["handed_over"]["by_tool"]


async def test_with_candidates_off_the_walls_role_can_still_ask_for_them(tmp_path: Path) -> None:
    async with serve(
        tmp_path,
        {"anthropic": walls_ask_for_candidates},
        team=candidates(False),
    ) as served:
        events = await traced(served)
        run = served.run
        lines = recorded(served)

    assert events[-1]["type"] == "completed"
    (detect,) = [call for call in run.calls.toolbox if call.tool == "detect_segments"]
    assert detect.handed_over is False
    assert detect.actor is not None and detect.actor.agent == "walls"
    assert detect.outcome == "succeeded"
    asked = [e for e in events if e["type"] == "tool_call" and e["tool"] == "detect_segments"]
    assert [e["outcome"] for e in asked] == ["succeeded"]
    summary = the(lines, "summary")
    assert summary["toolbox_calls"]["asked_for"]["by_tool"]["detect_segments"] == 1
    assert summary["toolbox_calls"]["asked_for"]["by_agent"]["walls"] >= 1


async def test_with_candidates_on_the_walls_role_is_handed_them(tmp_path: Path) -> None:
    """The contrast: the same trace with the setting on hands the candidates over."""
    async with serve(tmp_path, team=candidates(True)) as served:
        await traced(served)
        run = served.run
        lines = recorded(served)

    (detect,) = [call for call in run.calls.toolbox if call.tool == "detect_segments"]
    assert detect.handed_over is True
    assert detect.actor is not None and detect.actor.agent == "walls"
    text = handed_over(walls_first_request(served))
    assert "c1" in text and "Candidate lines are not handed over" not in text
    assert the(lines, "trace")["candidates_handed_over"] is True
    summary = the(lines, "summary")
    assert summary["toolbox_calls"]["handed_over"]["by_tool"]["detect_segments"] == 1


async def test_with_candidates_off_and_detect_segments_not_offered_nothing_promises_it(
    tmp_path: Path,
) -> None:
    """A configuration that takes the tool from the walls role: the hand-over does not tell
    the role of a tool it does not have."""

    def without_detect(team: TeamSettings) -> TeamSettings:
        tools = tuple(tool for tool in team.walls.tools if tool != "detect_segments")
        return replace(team, hand_over_candidates=False, walls=replace(team.walls, tools=tools))

    async with serve(tmp_path, team=without_detect) as served:
        events = await traced(served)

    assert events[-1]["type"] == "completed"
    walls = walls_first_request(served)
    assert "detect_segments" not in {tool.name for tool in walls.tools}
    assert "detect_segments" not in handed_over(walls)
    assert "detect_segments" not in {call.tool for call in served.toolbox.calls}


async def test_the_other_roles_are_handed_no_candidates_whatever_the_setting(
    tmp_path: Path,
) -> None:
    async with serve(tmp_path, team=candidates(True)) as served:
        await traced(served)

    for _, request in served.every_request:
        if seat_of(request) != "walls" and not any(
            isinstance(entry, AssistantEntry) for entry in request.conversation
        ):
            assert "Candidate lines the toolbox found" not in handed_over(request), seat_of(request)
