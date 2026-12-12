"""The committed recordings, and the service replaying one (tasks T035 to T039; FR-079,
FR-080). Test code only.

``replayed`` runs the service with a recording's turns in a provider's place, over the
sample map the recording was made of. Given the real toolbox it runs on real time, as the
recording was made; without one it runs over the fake toolbox on a clock moved by hand,
which is how a stop or a failure is put at a chosen point: ``script`` is then the recording's
turns altered there (``Timed``, a ``ProviderFailure``, a turn cut short).
"""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI

from tests.conftest import RealToolbox
from tests.replay.adapter import ReplayAdapter, Script
from tests.replay.clock import HandClock
from tests.replay.recorder import Recording
from tests.replay.service import (
    API,
    Service,
    environ_with_keys,
    iter_sse,
    replay_entries,
    settings_for,
)
from tests.replay.toolbox import FakeToolbox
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
        toolbox = FakeToolbox(store, clock)
    app = create_app(settings, environ_with_keys(), entries, toolbox, clock, store=store)
    try:
        async with Service(app) as service, service.client() as http:
            yield Replayed(app, http, adapter, toolbox, store, clock, settings, recording)
    finally:
        await toolbox.aclose()
