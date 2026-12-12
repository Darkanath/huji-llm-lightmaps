"""The recorder of real traces, and the file a recording is kept in (task T035; FR-079).
Test code only.

A recording is **the provider-neutral turns an adapter returned** for one real trace, in
order, with what the trace was of and how it ended. It is not raw HTTP: it holds no header
and no key. It does not hold the provider's own items either (the continuation: thinking
blocks with their signatures, reasoning items); in their place a turn names its requests, as
a hand-written turn of ``tests.replay.adapter`` does. What the model was *given* is not
recorded: on replay the service builds it again from the same map.

``RecordingAdapter`` stands in front of a real adapter and keeps each turn it returns.
``record_trace`` runs one trace through the service's own requests with such an adapter in
the registry's place. ``python -m tests.replay.recorder`` makes a recording with a real
provider: it is the only way one is made, it is run by hand, and it costs money.
"""

import asyncio
import json
import os
import sys
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import httpx

from tests.conftest import TOOLBOX_PROJECT, RealToolbox, start_toolbox, stop_toolbox
from tests.replay.service import API, PROMPTS_DIR, Service, iter_sse, settings_for
from tracer.adapters.base import ModelAdapter, ModelRequest, ModelTurn, Stop
from tracer.adapters.registry import ADAPTERS, AdapterEntry
from tracer.agent.actions import ToolRequest
from tracer.api.app import create_app
from tracer.clock import RealClock
from tracer.store import Store
from tracer.toolbox import ToolboxClient
from tracer.trace.cost import Usage

FORMAT = 1
"""The version of the file's layout. A file of another version is refused."""


class RecordingError(Exception):
    """A recording could not be made or read."""


@dataclass(frozen=True)
class Recording:
    """One real trace, as the turns its adapter returned."""

    provider: str
    model_id: str
    """The configured model, as the user chooses it."""
    provider_model: str
    effort: str
    map_file: str
    """The sample map's file name, in ``toolbox/samples/maps``."""
    columns: int
    recorded_on: str
    """The date, ``YYYY-MM-DD``."""
    ending: str
    """The type of the trace's ending event."""
    counts: Mapping[str, int]
    """Walls, portals and light sources placed, as the ending event gave them."""
    turns: tuple[ModelTurn, ...]


class RecordingAdapter:
    """In front of an adapter: gives its turns unchanged and keeps them."""

    def __init__(self, inner: ModelAdapter) -> None:
        self._inner = inner
        self.turns: list[ModelTurn] = []
        """Every turn returned, in order. A call that failed or was abandoned left none."""

    async def call(self, request: ModelRequest) -> ModelTurn:
        answered = await self._inner.call(request)
        self.turns.append(answered)
        return answered

    async def aclose(self) -> None:
        await self._inner.aclose()


# --- the file ---------------------------------------------------------------------------------


def _turn_document(turn: ModelTurn) -> dict[str, Any]:
    return {
        "stop": turn.stop,
        "text": turn.text,
        "reasoning": turn.reasoning,
        "usage": {
            "input_tokens": turn.usage.input_tokens,
            "cached_input_tokens": turn.usage.cached_input_tokens,
            "cache_write_tokens": turn.usage.cache_write_tokens,
            "output_tokens": turn.usage.output_tokens,
        },
        "tool_requests": [
            {"id": request.id, "name": request.name, "arguments": request.arguments}
            for request in turn.tool_requests
        ],
    }


def _turn(document: Mapping[str, Any]) -> ModelTurn:
    requests = tuple(
        ToolRequest(item["id"], item["name"], item["arguments"])
        for item in document["tool_requests"]
    )
    return ModelTurn(
        tool_requests=requests,
        text=document["text"],
        reasoning=document["reasoning"],
        stop=cast(Stop, document["stop"]),
        usage=Usage(**document["usage"]),
        continuation={"replayed": [request.id for request in requests]},
    )


def save(path: Path, recording: Recording) -> None:
    """Write the recording as indented JSON, one request to a line."""
    document = {
        "format": FORMAT,
        "provider": recording.provider,
        "model_id": recording.model_id,
        "provider_model": recording.provider_model,
        "effort": recording.effort,
        "map_file": recording.map_file,
        "columns": recording.columns,
        "recorded_on": recording.recorded_on,
        "ending": recording.ending,
        "counts": dict(recording.counts),
        "turns": [_turn_document(turn) for turn in recording.turns],
    }
    path.write_text(json.dumps(document, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def load(path: Path) -> Recording:
    """Read a recording; ``RecordingError`` when the file is of another format."""
    document = json.loads(path.read_text(encoding="utf-8"))
    if document.get("format") != FORMAT:
        raise RecordingError(
            f"{path.name} is of format {document.get('format')!r}; this reader reads {FORMAT}"
        )
    return Recording(
        provider=document["provider"],
        model_id=document["model_id"],
        provider_model=document["provider_model"],
        effort=document["effort"],
        map_file=document["map_file"],
        columns=document["columns"],
        recorded_on=document["recorded_on"],
        ending=document["ending"],
        counts=document["counts"],
        turns=tuple(_turn(turn) for turn in document["turns"]),
    )


# --- making one -------------------------------------------------------------------------------


async def record_trace(
    *,
    build: Callable[[str], ModelAdapter] | None,
    environ: Mapping[str, str],
    toolbox: RealToolbox,
    map_path: Path,
    columns: int,
    model_id: str,
    recorded_on: str,
    work_dir: Path,
) -> Recording:
    """Trace ``map_path`` once with the configured model ``model_id`` through the service's
    own requests, over the real toolbox, with the committed configuration and prompts, and
    give the recording. ``build`` makes the adapter from the key in place of the registry's
    entries; None leaves each provider its real adapter. ``environ`` holds the key under its
    provider's variable and is given to nothing but the service."""
    clock = RealClock()
    recorders: list[RecordingAdapter] = []

    def recording(make: Callable[[str], ModelAdapter]) -> Callable[[str], ModelAdapter]:
        def made(api_key: str) -> ModelAdapter:
            recorders.append(RecordingAdapter(make(api_key)))
            return recorders[-1]

        return made

    entries = {
        name: AdapterEntry(efforts=entry.efforts, build=recording(build or entry.build))
        for name, entry in ADAPTERS.items()
    }
    settings = settings_for(work_dir, entries, prompts_dir=PROMPTS_DIR)
    model = next((m for m in settings.models if m.id == model_id), None)
    if model is None:
        raise RecordingError(f"the configuration has no model {model_id!r}")
    # Only the key of the model's provider reaches the service: another provider's variable
    # in the environment would have its adapter built, and nothing else of it is wanted.
    variable = next(p.key_variable for p in settings.providers if p.id == model.provider_id)
    key = {variable: environ.get(variable, "")}
    store = Store(toolbox.store_root)
    client = ToolboxClient(toolbox.url, settings.toolbox_call_timeout_seconds, clock)
    app = create_app(settings, key, entries, client, clock, store=store)
    try:
        async with (
            Service(app) as service,
            httpx.AsyncClient(base_url=service.base_url, timeout=None) as http,
        ):
            submitted = await http.post(
                f"{API}/maps", params={"filename": map_path.name}, content=map_path.read_bytes()
            )
            _expect(submitted, 201, "the map")
            map_id = submitted.json()["map_id"]
            grid = await http.put(
                f"{API}/maps/{map_id}/grid", json={"columns": columns, "crop_consent": False}
            )
            _expect(grid, 200, "the grid")
            started = await http.post(
                f"{API}/traces", json={"map_id": map_id, "model_id": model_id}
            )
            _expect(started, 201, "the trace")
            async with http.stream("GET", started.json()["events_url"]) as stream:
                events = [item.data async for item in iter_sse(stream) if item.comment is None]
            ending = events[-1]
            if ending["type"] == "completed":
                _expect(await http.get(f"{API}/maps/{map_id}/export"), 200, "the export")
    finally:
        await client.aclose()
    turns = tuple(turn for recorder in recorders for turn in recorder.turns)
    return Recording(
        provider=model.provider_id,
        model_id=model.id,
        provider_model=model.provider_model,
        effort=model.effort,
        map_file=map_path.name,
        columns=columns,
        recorded_on=recorded_on,
        ending=ending["type"],
        counts=dict(ending.get("counts", {})),
        turns=turns,
    )


def _expect(response: httpx.Response, status: int, what: str) -> None:
    if response.status_code != status:
        # The body is the service's own problem document; it never holds a key.
        raise RecordingError(f"{what} was answered {response.status_code}: {response.text}")


def main(arguments: list[str]) -> int:
    """``python -m tests.replay.recorder <map file> <columns> <model id> <out file>``.

    Calls the real provider of the model, once, with the key in its variable of the
    environment. The recording is written whatever the ending, and the ending is printed;
    nothing of the environment is."""
    map_file, columns, model_id, out_file = arguments
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        toolbox, process = start_toolbox(TOOLBOX_PROJECT, folder / "store", folder / "toolbox.log")
        try:
            made = asyncio.run(
                record_trace(
                    build=None,
                    environ=dict(os.environ),
                    toolbox=toolbox,
                    map_path=Path(map_file),
                    columns=int(columns),
                    model_id=model_id,
                    recorded_on=datetime.now(UTC).date().isoformat(),
                    work_dir=folder,
                )
            )
        finally:
            stop_toolbox(process)
    save(Path(out_file), made)
    print(f"{made.ending}: {len(made.turns)} turns, {dict(made.counts)} -> {out_file}")
    return 0 if made.ending == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
