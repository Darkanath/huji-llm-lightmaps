"""Starting a trace, its event stream and cancelling (task T024; FR-019, FR-020, FR-040,
FR-041, FR-043, FR-048; the contract's requests 5 to 7).

The service runs under Uvicorn on a loopback port in the test's own event loop, so the stream,
a cancel and a dropped connection are real, while the model's turns are written by hand, the
toolbox is the fake one and the clock is moved by hand.
"""

import asyncio
import json
import time
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from tests.replay.adapter import ReplayAdapter, Script, Timed, ask, to_last_phase, turn
from tests.replay.clock import HandClock
from tests.replay.kit import settle, until
from tests.replay.scripted import ScriptedModel
from tests.replay.service import (
    API,
    FAKE_KEY,
    Service,
    Sse,
    environ_with_keys,
    image_bytes,
    iter_sse,
    raw_configuration,
    replay_entries,
    settings_for,
)
from tests.replay.toolbox import FakeToolbox
from tracer.agent.actions import ToolRequest
from tracer.api.app import create_app, session_of
from tracer.config import Settings
from tracer.fixed import STOP_DEADLINE_SECONDS
from tracer.store import Store
from tracer.trace.calls import CANCELLED, READER_WENT_AWAY
from tracer.trace.run import TraceRun

ENDINGS = {"completed", "cancelled", "failed", "capped"}
MODEL = "claude-haiku"


def fin() -> ToolRequest:
    return ask("finish", note="The map is traced.")


SLOW = Timed(10_000.0, turn(fin()))
"""A model call still in flight whenever a test acts."""


@dataclass
class Served:
    """A running service and what stands behind it."""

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


@asynccontextmanager
async def serve(
    tmp_path: Path, script: Script, environ: dict[str, str] | None = None, **changes: object
) -> AsyncGenerator[Served]:
    clock = HandClock()
    entries, adapter = replay_entries(script, clock)
    settings = settings_for(tmp_path, entries, prompts_dir=None, **changes)
    store = Store(tmp_path / "store")
    toolbox = FakeToolbox(store, clock)
    app = create_app(
        settings,
        environ_with_keys() if environ is None else environ,
        entries,
        toolbox,
        clock,
        store=store,
    )
    async with Service(app) as service, service.client() as http:
        served = Served(app, http, adapter, toolbox, clock, settings)
        try:
            yield served
        finally:
            run = session_of(app).trace
            if isinstance(run, TraceRun) and run.running:
                run.stop(CANCELLED)
                await run.wait()


async def a_map(http: httpx.AsyncClient, confirm: bool = True) -> str:
    response = await http.post(
        f"{API}/maps", params={"filename": "hall.png"}, content=image_bytes(400, 300)
    )
    assert response.status_code == 201, response.text
    map_id: str = response.json()["map_id"]
    if confirm:
        grid = await http.put(
            f"{API}/maps/{map_id}/grid", json={"columns": 4, "crop_consent": False}
        )
        assert grid.status_code == 200, grid.text
    return map_id


async def start(http: httpx.AsyncClient, map_id: str, model_id: str = MODEL) -> httpx.Response:
    return await http.post(f"{API}/traces", json={"map_id": map_id, "model_id": model_id})


async def started(http: httpx.AsyncClient) -> str:
    response = await start(http, await a_map(http))
    assert response.status_code == 201, response.text
    trace_id: str = response.json()["trace_id"]
    return trace_id


def events_of(trace_id: str) -> str:
    return f"{API}/traces/{trace_id}/events"


def problem(response: httpx.Response, status: int, kind: str) -> dict[str, Any]:
    assert response.status_code == status, response.text
    body: dict[str, Any] = response.json()
    assert body["kind"] == kind, body
    return body


class Reader:
    """One opening of a trace's stream."""

    def __init__(self, http: httpx.AsyncClient, trace_id: str) -> None:
        self._context = http.stream("GET", events_of(trace_id))
        self.response: httpx.Response
        self._items: AsyncIterator[Sse]

    async def __aenter__(self) -> "Reader":
        self.response = await self._context.__aenter__()
        self._items = iter_sse(self.response)
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._context.__aexit__(None, None, None)

    async def next(self, seconds: float = 5.0) -> Sse:
        """The next event or comment line; fails when none comes in ``seconds`` of real time."""
        return await asyncio.wait_for(anext(self._items), seconds)

    async def rest(self, seconds: float = 10.0) -> list[Sse]:
        """Everything up to the end of the stream."""

        async def collect() -> list[Sse]:
            return [item async for item in self._items]

        return await asyncio.wait_for(collect(), seconds)


async def whole_stream(http: httpx.AsyncClient, trace_id: str) -> tuple[httpx.Response, list[Sse]]:
    async with Reader(http, trace_id) as reader:
        return reader.response, await reader.rest()


# --- start a trace ----------------------------------------------------------------------------


async def test_a_start_gives_the_trace_and_where_its_events_are_and_does_no_work(
    tmp_path: Path,
) -> None:
    """FR-020: the agent does not begin before the stream is opened."""
    async with serve(tmp_path, ScriptedModel()) as served:
        response = await start(served.http, await a_map(served.http))

        assert response.status_code == 201
        body = response.json()
        assert body == {"trace_id": body["trace_id"], "events_url": events_of(body["trace_id"])}
        await settle()
        served.clock.advance(1_000.0)
        await settle()
        assert served.adapter.requests == [] and served.toolbox.calls == []
        assert served.run.state == "started"
        assert session_of(served.app).trace_running is False


async def test_a_start_is_refused_as_the_contract_says(tmp_path: Path) -> None:
    """FR-019."""
    async with serve(tmp_path, ScriptedModel(), environ_with_keys("openai")) as served:
        http = served.http
        problem(await start(http, "no-such-map"), 404, "map_not_found")
        unconfirmed = await a_map(http, confirm=False)
        problem(await start(http, unconfirmed), 409, "grid_not_confirmed")
        map_id = await a_map(http)
        problem(await start(http, map_id, "no-such-model"), 422, "model_unknown")
        no_key = problem(await start(http, map_id, "openai-luna"), 409, "provider_key_missing")
        assert "OpenAI" in no_key["message"]
        for body in ({"map_id": map_id}, {"map_id": map_id, "model_id": 5}, {"map_id": ""}):
            problem(await http.post(f"{API}/traces", json=body), 422, "invalid_request")

        assert session_of(served.app).trace is None
        assert (await start(http, map_id)).status_code == 201


async def test_every_model_whose_provider_has_a_key_starts_a_trace(tmp_path: Path) -> None:
    async with serve(tmp_path, ScriptedModel()) as served:
        map_id = await a_map(served.http)
        for provider in raw_configuration()["workspace"]["providers"]:
            for model in provider["models"]:
                response = await start(served.http, map_id, model["id"])
                assert response.status_code == 201, model["id"]
                assert served.run.model.id == model["id"]


async def test_a_start_while_a_trace_is_running_is_refused_and_so_are_a_map_and_a_grid(
    tmp_path: Path,
) -> None:
    async with serve(tmp_path, [SLOW]) as served:
        http = served.http
        map_id = await a_map(http)
        trace_id = (await start(http, map_id)).json()["trace_id"]
        async with Reader(http, trace_id) as reader:
            await reader.next()

            problem(await start(http, map_id), 409, "trace_running")
            again = await http.post(
                f"{API}/maps", params={"filename": "b.png"}, content=image_bytes(40, 30)
            )
            problem(again, 409, "trace_running")
            grid = await http.put(
                f"{API}/maps/{map_id}/grid", json={"columns": 2, "crop_consent": True}
            )
            problem(grid, 409, "trace_running")

            held = session_of(served.app)
            assert held.grid is not None and held.grid.grid.columns == 4
            assert served.run.trace_id == trace_id and served.run.running


async def test_a_trace_whose_stream_was_never_opened_is_replaced_by_the_next_start(
    tmp_path: Path,
) -> None:
    async with serve(tmp_path, ScriptedModel()) as served:
        map_id = await a_map(served.http)
        first = (await start(served.http, map_id)).json()["trace_id"]

        second = (await start(served.http, map_id)).json()["trace_id"]

        assert second != first
        problem(await served.http.get(events_of(first)), 404, "trace_not_found")
        problem(await served.http.post(f"{API}/traces/{first}/cancel"), 404, "trace_not_found")
        assert served.adapter.requests == []


# --- the stream -------------------------------------------------------------------------------


async def test_the_stream_is_the_trace_from_its_first_event_to_its_one_ending(
    tmp_path: Path,
) -> None:
    """FR-040: numbered from 1, rising by 1, one ending event and nothing after it."""
    async with serve(tmp_path, ScriptedModel()) as served:
        trace_id = await started(served.http)

        response, items = await whole_stream(served.http, trace_id)

        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        assert response.headers["cache-control"] == "no-cache"
        assert response.headers["x-accel-buffering"] == "no"
        assert all(item.comment is None for item in items)
        assert [int(item.id) for item in items] == list(range(1, len(items) + 1))
        for item in items:
            assert item.data["type"] == item.event
            assert item.data["seq"] == int(item.id)
            assert item.data["trace_id"] == trace_id
        assert [item.event for item in items if item.event in ENDINGS] == ["completed"]
        assert items[-1].event == "completed"
        kinds = {item.event for item in items}
        assert {"phase_started", "reasoning", "tool_call", "wall_placed"} <= kinds
        assert "portal_placed" in kinds and "light_placed" in kinds
        assert [e.model_dump(mode="json", exclude_none=True) for e in served.run.events.events] == [
            item.data for item in items
        ]
        assert served.run.state == "completed"
        assert FAKE_KEY not in json.dumps([item.data for item in items])


async def test_each_event_is_sent_on_one_line_of_data(tmp_path: Path) -> None:
    async with serve(tmp_path, ScriptedModel()) as served:
        trace_id = await started(served.http)

        async with served.http.stream("GET", events_of(trace_id)) as response:
            text = (await response.aread()).decode("utf-8")

        blocks = [block for block in text.split("\n\n") if block]
        assert len(blocks) == len(served.run.events.events)
        for block in blocks:
            names = [line.split(":", 1)[0] for line in block.split("\n")]
            assert sorted(names) == ["data", "event", "id"], block


async def test_the_agent_starts_when_the_stream_is_opened(tmp_path: Path) -> None:
    async with serve(tmp_path, [SLOW]) as served:
        trace_id = await started(served.http)
        assert served.adapter.requests == []

        async with Reader(served.http, trace_id) as reader:
            first = await reader.next()
            await until(lambda: served.adapter.in_flight == 1)

            assert first.event == "phase_started" and first.data["position"] == 1
            assert served.run.state == "running"
            assert session_of(served.app).trace_running is True


async def test_a_second_opening_is_refused_and_the_first_goes_on(tmp_path: Path) -> None:
    """FR-048: a trace cannot be joined again."""
    async with serve(
        tmp_path,
        [
            Timed(5.0, turn(ask("end_phase", note="This phase is done."))),
            *to_last_phase(3),
            turn(fin()),
        ],
    ) as served:
        trace_id = await started(served.http)
        async with Reader(served.http, trace_id) as reader:
            await reader.next()
            await until(lambda: served.adapter.in_flight == 1)

            problem(await served.http.get(events_of(trace_id)), 409, "stream_already_opened")

            assert served.run.running
            served.clock.advance(5.0)
            rest = await reader.rest()
            assert rest[-1].event == "completed"
        problem(await served.http.get(events_of(trace_id)), 409, "stream_already_opened")
        assert len(served.adapter.requests) == len(served.settings.phases)


async def test_the_events_of_a_trace_that_is_not_held_are_not_found(tmp_path: Path) -> None:
    async with serve(tmp_path, ScriptedModel()) as served:
        problem(await served.http.get(events_of("no-such-trace")), 404, "trace_not_found")


# --- comment lines (FR-041) -------------------------------------------------------------------


async def test_a_comment_line_is_sent_after_each_quiet_interval_on_the_injected_clock(
    tmp_path: Path,
) -> None:
    """A long model call is never shown as a lost connection."""
    async with serve(tmp_path, [SLOW], quiet_stream_seconds=15) as served:
        trace_id = await started(served.http)
        async with Reader(served.http, trace_id) as reader:
            assert (await reader.next()).event == "phase_started"
            await until(lambda: served.adapter.in_flight == 1 and served.clock.sleepers >= 3)

            served.clock.advance(15.0)
            first = await reader.next()
            await until(lambda: served.clock.sleepers >= 3)
            served.clock.advance(15.0)
            second = await reader.next()

            assert first.comment is not None and second.comment is not None
            assert first.event == "" and first.id == ""
            assert served.run.events.last_seq == 1  # a comment line is not an event


async def test_no_comment_line_is_sent_before_the_interval_has_passed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Research R15: the framework's own keep-alive, which runs on real time at an interval
    that is no setting, is not in use; the only comment lines are the service's."""
    import fastapi.routing

    monkeypatch.setattr(fastapi.routing, "_PING_INTERVAL", 0.05)
    async with serve(tmp_path, [SLOW], quiet_stream_seconds=15) as served:
        trace_id = await started(served.http)
        async with Reader(served.http, trace_id) as reader:
            await reader.next()
            await until(lambda: served.adapter.in_flight == 1 and served.clock.sleepers >= 3)

            served.clock.advance(14.0)
            await asyncio.sleep(0.3)  # six of the framework's intervals, in real time
            await served.http.post(f"{API}/traces/{trace_id}/cancel")
            rest = await reader.rest()

            assert [item.event for item in rest] == ["cancelled"]
            assert all(item.comment is None for item in rest)


# --- cancel -----------------------------------------------------------------------------------


async def test_a_cancel_is_accepted_and_the_stream_ends_as_cancelled_within_two_seconds(
    tmp_path: Path,
) -> None:
    """FR-043."""
    async with serve(tmp_path, [SLOW]) as served:
        trace_id = await started(served.http)
        async with Reader(served.http, trace_id) as reader:
            await reader.next()
            await until(lambda: served.adapter.in_flight == 1)

            began = time.perf_counter()
            response = await served.http.post(f"{API}/traces/{trace_id}/cancel")
            rest = await reader.rest()
            seconds = time.perf_counter() - began

        assert response.status_code == 202
        assert response.json() == {"trace_id": trace_id}
        assert seconds < STOP_DEADLINE_SECONDS
        assert [item.event for item in rest] == ["cancelled"]
        assert rest[0].data["counts"] == {"walls": 0, "portals": 0, "lights": 0}
        assert served.adapter.abandoned == 1
        assert served.run.ending == CANCELLED
        assert len(served.adapter.requests) == 1


async def test_a_cancel_before_the_stream_is_opened_is_reported_when_it_is(
    tmp_path: Path,
) -> None:
    async with serve(tmp_path, ScriptedModel()) as served:
        trace_id = await started(served.http)

        response = await served.http.post(f"{API}/traces/{trace_id}/cancel")
        _, items = await whole_stream(served.http, trace_id)

        assert response.status_code == 202
        assert [item.event for item in items] == ["cancelled"]
        assert set(items[0].data) == {"type", "trace_id", "seq", "counts"}
        assert served.adapter.requests == [] and served.toolbox.calls == []


async def test_a_cancel_of_an_ended_trace_is_accepted_and_changes_nothing(tmp_path: Path) -> None:
    async with serve(tmp_path, ScriptedModel()) as served:
        trace_id = await started(served.http)
        await whole_stream(served.http, trace_id)
        before = served.run.events.events

        response = await served.http.post(f"{API}/traces/{trace_id}/cancel")

        assert response.status_code == 202
        assert served.run.state == "completed" and served.run.events.events == before


async def test_a_cancel_of_a_trace_that_is_not_held_is_not_found(tmp_path: Path) -> None:
    async with serve(tmp_path, ScriptedModel()) as served:
        problem(await served.http.post(f"{API}/traces/nothing/cancel"), 404, "trace_not_found")


# --- the reader goes away (FR-048) ------------------------------------------------------------


async def test_closing_the_streams_connection_stops_the_trace_as_a_cancel_does(
    tmp_path: Path,
) -> None:
    async with serve(tmp_path, [SLOW]) as served:
        trace_id = await started(served.http)
        async with Reader(served.http, trace_id) as reader:
            await reader.next()
            await until(lambda: served.adapter.in_flight == 1)
        run = served.run

        began = time.perf_counter()
        await asyncio.wait_for(run.wait(), STOP_DEADLINE_SECONDS)
        seconds = time.perf_counter() - began

        assert seconds < STOP_DEADLINE_SECONDS
        assert run.state == "cancelled" and run.ending == READER_WENT_AWAY
        assert served.adapter.abandoned == 1
        served.clock.advance(10_000.0)
        await settle()
        assert len(served.adapter.requests) == 1  # no call was made after it
        # The trace is not rejoinable, and the map and the grid can change again.
        problem(await served.http.get(events_of(trace_id)), 409, "stream_already_opened")
        assert session_of(served.app).trace_running is False
        await a_map(served.http)


async def test_a_new_trace_discards_the_one_before_it(tmp_path: Path) -> None:
    async with serve(tmp_path, ScriptedModel()) as served:
        map_id = await a_map(served.http)
        first = (await start(served.http, map_id)).json()["trace_id"]
        await whole_stream(served.http, first)

        second = (await start(served.http, map_id)).json()["trace_id"]

        problem(await served.http.get(events_of(first)), 404, "trace_not_found")
        _, items = await whole_stream(served.http, second)
        assert items[-1].event == "completed"
        assert all(item.data["trace_id"] == second for item in items)


async def test_a_new_grid_and_a_new_map_discard_the_trace(tmp_path: Path) -> None:
    """CR-004."""
    async with serve(tmp_path, ScriptedModel()) as served:
        http = served.http
        map_id = await a_map(http)
        first = (await start(http, map_id)).json()["trace_id"]
        await http.put(f"{API}/maps/{map_id}/grid", json={"columns": 4, "crop_consent": False})
        problem(await http.get(events_of(first)), 404, "trace_not_found")

        second = (await start(http, map_id)).json()["trace_id"]
        await a_map(http)

        problem(await http.get(events_of(second)), 404, "trace_not_found")
        assert session_of(served.app).trace is None
