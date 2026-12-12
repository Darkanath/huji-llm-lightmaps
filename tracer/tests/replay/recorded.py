"""The committed recordings, and the service replaying one (tasks T035 to T039; FR-079,
FR-080). Test code only.

``replayed`` runs the service with a recording's turns in a provider's place, over the
sample map the recording was made of. Given the real toolbox it runs on real time, as the
recording was made; without one it runs over the fake toolbox on a clock moved by hand,
which is how a stop or a failure is put at a chosen point: ``script`` is then the recording's
turns altered there (``Timed``, a ``ProviderFailure``, a turn cut short).
"""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI

from tests.conftest import RealToolbox
from tests.replay.adapter import ReplayAdapter, Reply, Script, ScriptExhausted, Timed
from tests.replay.clock import HandClock
from tests.replay.recorder import Recording
from tests.replay.service import (
    API,
    Service,
    Sse,
    environ_with_keys,
    iter_sse,
    replay_entries,
    settings_for,
)
from tests.replay.toolbox import FakeToolbox
from tracer.adapters.base import AssistantEntry, ModelRequest
from tracer.api.app import create_app, session_of
from tracer.clock import Clock, RealClock
from tracer.config import Settings
from tracer.store import Store
from tracer.toolbox import Toolbox, ToolboxClient
from tracer.trace.run import TraceRun

REPOSITORY = Path(__file__).resolve().parents[3]
SAMPLE_MAPS = REPOSITORY / "toolbox" / "samples" / "maps"
RECORDINGS = Path(__file__).resolve().parents[1] / "recordings"
ANTHROPIC = RECORDINGS / "anthropic" / "tavern_map_grid-claude-opus.json"
"""One real trace of the tavern sample map by ``claude-opus`` at medium effort."""


@dataclass
class Replayed:
    """The service replaying a recording, and what a test looks at."""

    app: FastAPI
    http: httpx.AsyncClient
    adapter: ReplayAdapter
    toolbox: Toolbox
    store: Store
    clock: Clock
    settings: Settings
    recording: Recording

    @property
    def run(self) -> TraceRun:
        run = session_of(self.app).trace
        assert run is not None
        return run

    async def map(self) -> str:
        """Submit the recording's map and confirm its grid: the map's id."""
        name = self.recording.map_file
        submitted = await self.http.post(
            f"{API}/maps", params={"filename": name}, content=(SAMPLE_MAPS / name).read_bytes()
        )
        assert submitted.status_code == 201, submitted.text
        map_id: str = submitted.json()["map_id"]
        grid = await self.http.put(
            f"{API}/maps/{map_id}/grid",
            json={"columns": self.recording.columns, "crop_consent": False},
        )
        assert grid.status_code == 200, grid.text
        return map_id

    async def start(self, map_id: str) -> dict[str, Any]:
        """Start a trace with the recording's model: the answer, with ``events_url``."""
        started = await self.http.post(
            f"{API}/traces", json={"map_id": map_id, "model_id": self.recording.model_id}
        )
        assert started.status_code == 201, started.text
        body: dict[str, Any] = started.json()
        return body

    async def trace(self, map_id: str) -> list[dict[str, Any]]:
        """Start a trace and read its stream to the end: its events."""
        started = await self.start(map_id)
        async with self.http.stream("GET", started["events_url"]) as response:
            return [item.data async for item in iter_sse(response) if item.comment is None]


@asynccontextmanager
async def replayed(
    tmp_path: Path,
    real_toolbox: RealToolbox | None,
    recording: Recording,
    *,
    script: Script | None = None,
    **changes: object,
) -> AsyncGenerator[Replayed]:
    """The service playing ``script`` (the recording's turns when left out), with ``changes``
    to the committed ``[tracer]`` settings."""
    clock: Clock = RealClock() if real_toolbox is not None else HandClock()
    entries, adapter = replay_entries(recording.turns if script is None else script, clock)
    settings = settings_for(tmp_path, entries, prompts_dir=None, **changes)
    toolbox: Toolbox
    if real_toolbox is not None:
        store = Store(real_toolbox.store_root)
        toolbox = ToolboxClient(real_toolbox.url, settings.toolbox_call_timeout_seconds, clock)
    else:
        store = Store(tmp_path / "store")
        # A recording holds the model's own mistakes, which the real toolbox refuses.
        toolbox = FakeToolbox(store, clock, refuse_forbidden_inputs=True)
    app = create_app(settings, environ_with_keys(), entries, toolbox, clock, store=store)
    try:
        async with Service(app) as service, service.client() as http:
            yield Replayed(app, http, adapter, toolbox, store, clock, settings, recording)
    finally:
        await toolbox.aclose()


# --- a recording altered at one point (FR-080) ------------------------------------------------


def step_of(request: ModelRequest) -> int:
    """Which answer of the trace the request asks for, from 0: the answers given so far."""
    return sum(isinstance(entry, AssistantEntry) for entry in request.conversation)


def altered(recording: Recording, replacements: Mapping[int, Reply]) -> Script:
    """The recording's turns with the reply at each given step (from 0) replaced. The script
    is a function of the request, so one adapter serves a trace started again from the
    beginning. A replacement is played every time its step is asked for."""
    turns = recording.turns

    def script(request: ModelRequest) -> Reply:
        step = step_of(request)
        if step in replacements:
            return replacements[step]
        if step >= len(turns):
            raise ScriptExhausted(f"answer {step + 1} was asked for; {len(turns)} are recorded")
        return turns[step]

    return script


def slow_once(recording: Recording, step: int, seconds: float) -> Script:
    """The recording with the model call of ``step`` lasting ``seconds`` on the clock the
    first time it is made, and as recorded after that."""
    turns = recording.turns
    fired: list[int] = []

    def script(request: ModelRequest) -> Reply:
        at = step_of(request)
        if at == step and not fired:
            fired.append(at)
            return Timed(seconds, turns[at])
        return turns[at]

    return script


def committed_before(recording: Recording, step: int) -> dict[str, int]:
    """How many walls, portals and light sources the turns before ``step`` committed."""
    counts = {"walls": 0, "portals": 0, "lights": 0}
    for turn in recording.turns[:step]:
        for request in turn.tool_requests:
            kind = request.name.removeprefix("commit_")
            if kind in counts:
                counts[kind] += len(request.arguments[kind])
    return counts


def first_step_calling(recording: Recording, tool: str) -> int:
    """The first step (from 0) that asks for ``tool``."""
    for step, turn in enumerate(recording.turns):
        if any(request.name == tool for request in turn.tool_requests):
            return step
    raise AssertionError(f"the recording never asks for {tool}")


class Stream:
    """One opening of a trace's event stream."""

    def __init__(self, http: httpx.AsyncClient, events_url: str) -> None:
        self._context = http.stream("GET", events_url)
        self.response: httpx.Response
        self._items: AsyncIterator[Sse]

    async def __aenter__(self) -> "Stream":
        self.response = await self._context.__aenter__()
        self._items = iter_sse(self.response)
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._context.__aexit__(None, None, None)

    async def next(self, seconds: float = 5.0) -> Sse:
        """The next event or comment line; fails when none comes in ``seconds`` of real time."""
        return await asyncio.wait_for(anext(self._items), seconds)

    async def rest(self) -> list[dict[str, Any]]:
        """The events up to the end of the stream."""
        return [item.data async for item in self._items if item.comment is None]
