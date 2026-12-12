"""The committed recordings, and the service replaying one (tasks T035 to T039; FR-079,
FR-080). Test code only.

``replayed`` runs the service with a recording's turns in a provider's place, over the
sample map the recording was made of. Given the real toolbox it runs on real time, as the
recording was made; without one it runs over the fake toolbox on a clock moved by hand,
which is how a stop or a failure is put at a chosen point: ``script`` is then the recording's
turns altered there (``Timed``, a ``ProviderFailure``, a turn cut short).
"""

import asyncio
import time
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI

from tests.conftest import RealToolbox
from tests.replay.adapter import ReplayAdapter, Reply, Script, ScriptExhausted, Timed
from tests.replay.clock import HandClock
from tests.replay.kit import settle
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
from tracer.adapters.base import AssistantEntry, ModelAdapter, ModelRequest
from tracer.adapters.registry import AdapterEntry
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
OPENAI = RECORDINGS / "openai" / "tavern_map_grid-openai-sol.json"
"""One real trace of the tavern sample map by ``openai-sol`` at medium effort."""
GOOGLE = RECORDINGS / "google" / "tavern_map_grid-gemini-neon.json"
"""One real trace of the tavern sample map by ``gemini-neon`` at medium effort."""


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
    build: Callable[[str], ModelAdapter] | None = None,
    **changes: object,
) -> AsyncGenerator[Replayed]:
    """The service playing ``script`` (the recording's turns when left out), with ``changes``
    to the committed ``[tracer]`` settings. ``build`` puts another adapter in the replay
    adapter's place, made from the key as the registry's entry makes it: a real adapter
    pointed at a local fake of its provider. ``Replayed.adapter`` then plays nothing."""
    clock: Clock = RealClock() if real_toolbox is not None else HandClock()
    entries, adapter = replay_entries(recording.turns if script is None else script, clock)
    if build is not None:
        entries = {
            name: AdapterEntry(efforts=entry.efforts, build=build)
            for name, entry in entries.items()
        }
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


def first_at(recording: Recording, step: int, replies: Sequence[Reply]) -> Script:
    """The recording with ``replies`` given, in order, to the first calls made for ``step``,
    and the recorded turn to every call after them: a call that fails and is tried again, a
    call that is slow once."""
    turns = recording.turns
    left = list(replies)

    def script(request: ModelRequest) -> Reply:
        at = step_of(request)
        if at == step and left:
            return left.pop(0)
        return turns[at]

    return script


def slow_once(recording: Recording, step: int, seconds: float) -> Script:
    """The recording with the model call of ``step`` lasting ``seconds`` on the clock the
    first time it is made, and as recorded after that."""
    return first_at(recording, step, [Timed(seconds, recording.turns[step])])


def committed_before(recording: Recording, step: int) -> dict[str, int]:
    """How many walls, portals and light sources the turns before ``step`` placed.

    A real trace may hold a commit that was refused because its items had not been drawn and
    looked at first (``tracer.agent.commit``), so the rule is followed here as the service
    follows it: a wall or portal counts as seen when an ``overlay_geometry`` of an earlier
    turn drew it, by its two ends, since the last commit that was accepted; a batch with an
    item not seen places nothing. Every other check is taken to pass and every drawing to
    succeed, which the whole recording's own counts confirm (``test_recorded_*``)."""
    counts = {"walls": 0, "portals": 0, "lights": 0}
    drawn: dict[frozenset[tuple[float, float]], int] = {}

    def ends(item: Mapping[str, Any]) -> frozenset[tuple[float, float]]:
        return frozenset((item[end]["x"], item[end]["y"]) for end in ("a", "b"))

    for index, turn in enumerate(recording.turns[:step]):
        for request in turn.tool_requests:
            arguments = request.arguments
            if request.name == "overlay_geometry":
                for kind in ("walls", "portals"):
                    for item in arguments.get(kind, ()):
                        drawn.setdefault(ends(item), index)
                continue
            kind = request.name.removeprefix("commit_")
            if kind not in counts:
                continue
            batch = arguments[kind]
            if kind != "lights" and any(drawn.get(ends(item), index) >= index for item in batch):
                continue
            counts[kind] += len(batch)
            drawn.clear()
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


# --- a replay on the hand clock ---------------------------------------------------------------

MODEL_TOOLS = frozenset(
    {
        "crop_region",
        "overlay_grid",
        "overlay_geometry",
        "convert_points",
        "snap_points",
        "detect_segments",
        "merge_segments",
        "join_endpoints",
    }
)
"""The toolbox tools a model can ask for; the others are the service's own calls."""


def hand(served: Replayed) -> HandClock:
    """The clock of a replay over the fake toolbox."""
    assert isinstance(served.clock, HandClock)
    return served.clock


def fake(served: Replayed) -> FakeToolbox:
    """The toolbox of a replay without the real one."""
    assert isinstance(served.toolbox, FakeToolbox)
    return served.toolbox


def toolbox_requests_before(recording: Recording, step: int) -> int:
    """How many toolbox actions the turns before ``step`` ask for."""
    return sum(
        request.name in MODEL_TOOLS
        for turn in recording.turns[:step]
        for request in turn.tool_requests
    )


def model_toolbox_calls(served: Replayed) -> int:
    """How many calls the toolbox was given on the model's behalf."""
    return sum(call.tool in MODEL_TOOLS for call in fake(served).calls)


async def read_to_end(
    served: Replayed,
    stream: Stream,
    *,
    tick: float = 0.1,
    at_most: float = 60.0,
    breath: float = 0.001,
) -> tuple[list[dict[str, Any]], float, float]:
    """Read the stream to its end, moving the hand clock on by ``tick`` whenever the trace
    waits: the events, and the time that passed on the injected clock and in real time. The
    test fails when ``at_most`` seconds pass on the clock without an ending. ``breath`` is
    the real time left between two moves of the clock, for a trace that also waits on
    something real (a local server)."""
    clock = hand(served)
    clock_from, real_from = clock.now(), time.perf_counter()
    rest = asyncio.ensure_future(stream.rest())
    while not rest.done():
        await settle()
        if rest.done():
            break
        assert clock.now() - clock_from < at_most, "the trace did not end in time on the clock"
        clock.advance(tick)
        await asyncio.sleep(breath)
    return await rest, clock.now() - clock_from, time.perf_counter() - real_from


async def nothing_starts_after(served: Replayed) -> None:
    """SC-006: with the clock moved far past anything still waiting, no model call and no
    toolbox call has been added, and none is in flight."""
    model_calls, toolbox_calls = len(served.adapter.requests), len(fake(served).calls)
    hand(served).advance(10_000.0)
    await settle()
    assert len(served.adapter.requests) == model_calls
    assert len(fake(served).calls) == toolbox_calls
    assert served.adapter.in_flight == 0 and fake(served).in_flight == 0
