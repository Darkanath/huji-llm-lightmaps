"""The export (task T025; FR-030, FR-049, FR-051 to FR-057; the contract's request 8).

The file is built and validated by the **real toolbox**, started by the fixture of T019: the
service calls it over MCP and reads the document from the store they share. The model's
turns are still played by the replay adapter. What cannot be had from a real toolbox (it
failing, being out of reach, writing something else than was asked) is tested with the fake
one.
"""

import base64
import io
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from PIL import Image

from tests.conftest import RealToolbox
from tests.replay.adapter import ReplayAdapter, Script, Timed, ask, to_last_phase, turn
from tests.replay.clock import HandClock
from tests.replay.kit import until
from tests.replay.recorded import (
    ANTHROPIC,
    Replayed,
    Stream,
    first_at,
    first_step_calling,
    replayed,
    slow_once,
)
from tests.replay.recorder import load
from tests.replay.scripted import ScriptedModel
from tests.replay.service import (
    API,
    Service,
    environ_with_keys,
    image_bytes,
    iter_sse,
    raw_configuration,
    replay_entries,
    settings_for,
)
from tests.replay.toolbox import FakeToolbox
from tracer import fixed
from tracer.adapters.base import ProviderFailure
from tracer.agent.actions import ToolRequest
from tracer.api.app import create_app, session_of
from tracer.clock import RealClock
from tracer.export import content_disposition, export_file_name
from tracer.store import Store, identifier
from tracer.toolbox import (
    InvalidToolboxReply,
    Toolbox,
    ToolboxClient,
    ToolboxError,
    ToolboxTimedOut,
    ToolboxUnreachable,
    ToolFailed,
    ToolOutcome,
    ToolSucceeded,
)
from tracer.trace.run import TraceRun

HEADER = "lightmaps-export-completeness"
MODEL = "claude-haiku"


@dataclass
class Served:
    app: FastAPI
    http: httpx.AsyncClient
    adapter: ReplayAdapter
    store: Store
    toolbox: Toolbox

    @property
    def run(self) -> TraceRun:
        run = session_of(self.app).trace
        assert run is not None
        return run


@asynccontextmanager
async def serve_real(
    tmp_path: Path, real_toolbox: RealToolbox, script: Script, **changes: object
) -> AsyncGenerator[Served]:
    """The service over the real toolbox and the store it shares with it, on real time."""
    clock = RealClock()
    entries, adapter = replay_entries(script, clock)
    settings = settings_for(tmp_path, entries, prompts_dir=None, **changes)
    store = Store(real_toolbox.store_root)
    toolbox = ToolboxClient(real_toolbox.url, settings.toolbox_call_timeout_seconds, clock)
    app = create_app(settings, environ_with_keys(), entries, toolbox, clock, store=store)
    try:
        async with Service(app) as service, service.client() as http:
            yield Served(app, http, adapter, store, toolbox)
    finally:
        await toolbox.aclose()


@asynccontextmanager
async def serve_fake(tmp_path: Path, script: Script) -> AsyncGenerator[Served]:
    """The service over the fake toolbox, for what a real one cannot be made to do."""
    clock = HandClock()
    entries, adapter = replay_entries(script, clock)
    settings = settings_for(tmp_path, entries, prompts_dir=None)
    store = Store(tmp_path / "store")
    toolbox = FakeToolbox(store, clock)
    app = create_app(settings, environ_with_keys(), entries, toolbox, clock, store=store)
    async with Service(app) as service, service.client() as http:
        yield Served(app, http, adapter, store, toolbox)


async def a_map(
    http: httpx.AsyncClient,
    name: str = "hall.png",
    size: tuple[int, int] = (400, 300),
    columns: int = 4,
) -> str:
    response = await http.post(f"{API}/maps", params={"filename": name}, content=image_bytes(*size))
    assert response.status_code == 201, response.text
    map_id: str = response.json()["map_id"]
    grid = await http.put(
        f"{API}/maps/{map_id}/grid", json={"columns": columns, "crop_consent": True}
    )
    assert grid.status_code == 200, grid.text
    return map_id


async def traced(http: httpx.AsyncClient, map_id: str) -> list[dict[str, Any]]:
    """Start a trace on the map, read its stream to the end, and give its events."""
    started = await http.post(f"{API}/traces", json={"map_id": map_id, "model_id": MODEL})
    assert started.status_code == 201, started.text
    async with http.stream("GET", started.json()["events_url"]) as response:
        return [item.data async for item in iter_sse(response)]


def export_of(map_id: str) -> str:
    return f"{API}/maps/{map_id}/export"


def problem(response: httpx.Response, status: int, kind: str) -> dict[str, Any]:
    assert response.status_code == status, response.text
    body: dict[str, Any] = response.json()
    assert body["kind"] == kind, body
    return body


def xy(point: dict[str, float]) -> tuple[float, float]:
    return (point["x"], point["y"])


def wall(item_id: str, y: float) -> dict[str, Any]:
    return {"id": item_id, "a": {"x": 0.0, "y": y}, "b": {"x": 1.5, "y": y}}


def drawn(*walls: dict[str, Any]) -> ToolRequest:
    """The walls drawn over the map as drafts: a commit of walls is refused unless they were
    drawn in an earlier answer (``tracer.agent.commit``)."""
    return ask("overlay_geometry", note="Drawing the drafts to look at them.", walls=list(walls))


# --- the file, by the real toolbox ------------------------------------------------------------


async def test_a_completed_trace_exports_a_valid_file_the_toolbox_built(
    tmp_path: Path, real_toolbox: RealToolbox
) -> None:
    async with serve_real(tmp_path, real_toolbox, ScriptedModel()) as served:
        map_id = await a_map(served.http, "The Old Mill.png")
        events = await traced(served.http, map_id)
        assert events[-1]["type"] == "completed"

        response = await served.http.get(export_of(map_id))

        assert response.status_code == 200, response.text
        assert response.headers["content-type"] == "application/octet-stream"
        assert response.headers["content-disposition"] == (
            'attachment; filename="The Old Mill.dd2vtt"'
        )
        assert response.headers[HEADER] == "complete"
        # The bytes are a document of the store, as the toolbox wrote it: not one was changed.
        document_id = identifier(fixed.DOCUMENT_ID_PREFIX, response.content)
        assert served.store.read_document(document_id) == response.content
        # And the toolbox itself calls it valid.
        check = await served.toolbox.call("validate_uvtt", {"document_id": document_id})
        assert isinstance(check, ToolSucceeded)
        assert check.output["valid"] is True and check.output["problems"] == []
        assert check.output["grid_unconfirmed"] is False


async def test_the_files_geometry_is_exactly_what_the_screen_was_sent(
    tmp_path: Path, real_toolbox: RealToolbox
) -> None:
    """FR-030: the same items, kinds and coordinates. FR-056: a light source's range and a
    portal's state come from the configuration."""
    configured = raw_configuration()["tracer"]
    async with serve_real(tmp_path, real_toolbox, ScriptedModel()) as served:
        map_id = await a_map(served.http)
        events = await traced(served.http, map_id)

        document = json.loads((await served.http.get(export_of(map_id))).content)

    placed = {
        kind: [e for e in events if e["type"] == f"{kind}_placed"]
        for kind in ("wall", "portal", "light")
    }
    assert len(placed["wall"]) == 2 and len(placed["portal"]) == 1 and len(placed["light"]) == 1
    assert [[xy(a), xy(b)] for a, b in document["line_of_sight"]] == [
        [xy(e["a"]), xy(e["b"])] for e in placed["wall"]
    ]
    (portal,) = document["portals"]
    assert [xy(end) for end in portal["bounds"]] == [
        xy(placed["portal"][0]["a"]),
        xy(placed["portal"][0]["b"]),
    ]
    assert portal["closed"] is (configured["portal"]["state"] == "closed")
    (light,) = document["lights"]
    assert xy(light["position"]) == xy(placed["light"][0]["position"])
    assert light["range"] == configured["light"]["range"]
    assert light["intensity"] == configured["light"]["intensity"]
    assert light["color"].lower().lstrip("#").endswith(configured["light"]["color"].lstrip("#"))
    assert document["resolution"]["map_size"] == {"x": 4, "y": 3}
    assert document["resolution"]["pixels_per_grid"] == 100
    assert document["resolution"]["map_origin"] == {"x": 0, "y": 0}


async def test_the_file_embeds_the_working_image_not_the_original(
    tmp_path: Path, real_toolbox: RealToolbox
) -> None:
    """FR-016, FR-051: six columns on 400 by 300 crop the image to 396 by 264."""
    async with serve_real(tmp_path, real_toolbox, ScriptedModel()) as served:
        map_id = await a_map(served.http, columns=6)
        await traced(served.http, map_id)

        document = json.loads((await served.http.get(export_of(map_id))).content)
        held = session_of(served.app).grid
        assert held is not None

    embedded = base64.b64decode(document["image"])
    assert Image.open(io.BytesIO(embedded)).size == (396, 264)
    assert embedded == served.store.read_image(held.working_image_id)
    assert document["resolution"]["map_size"] == {"x": 6, "y": 4}
    assert document["resolution"]["pixels_per_grid"] == 66


async def test_a_trace_that_did_not_complete_exports_what_it_committed_as_partial(
    tmp_path: Path, real_toolbox: RealToolbox
) -> None:
    """FR-049, FR-054."""
    script = [
        turn(drawn(wall("w1", 0.0), wall("w2", 1.0))),
        turn(ask("commit_walls", note="Two walls.", walls=[wall("w1", 0.0), wall("w2", 1.0)])),
        turn(text="An answer without an action."),
    ]
    async with serve_real(tmp_path, real_toolbox, script, output_corrections=0) as served:
        map_id = await a_map(served.http)
        events = await traced(served.http, map_id)
        assert events[-1]["type"] == "failed"

        response = await served.http.get(export_of(map_id))

        assert response.status_code == 200, response.text
        assert response.headers[HEADER] == "partial"
        document = json.loads(response.content)
        assert [[xy(a), xy(b)] for a, b in document["line_of_sight"]] == [
            [(0.0, 0.0), (1.5, 0.0)],
            [(0.0, 1.0), (1.5, 1.0)],
        ]
        assert document["portals"] == [] and document["lights"] == []


async def test_the_file_is_built_again_at_each_request(
    tmp_path: Path, real_toolbox: RealToolbox
) -> None:
    async with serve_real(tmp_path, real_toolbox, ScriptedModel()) as served:
        map_id = await a_map(served.http)
        await traced(served.http, map_id)

        first = await served.http.get(export_of(map_id))
        second = await served.http.get(export_of(map_id))

        assert first.status_code == second.status_code == 200
        assert first.content == second.content


# --- when there is no file --------------------------------------------------------------------


async def test_with_nothing_committed_there_is_nothing_to_export(
    tmp_path: Path, real_toolbox: RealToolbox
) -> None:
    """FR-055."""
    script = [*to_last_phase(), turn(ask("finish", note="Nothing to place."))] * 2
    async with serve_real(tmp_path, real_toolbox, script) as served:
        http = served.http
        problem(await http.get(export_of("no-such-map")), 404, "map_not_found")
        map_id = await a_map(http)
        problem(await http.get(export_of(map_id)), 409, "nothing_to_export")
        waiting = await http.post(f"{API}/traces", json={"map_id": map_id, "model_id": MODEL})
        assert waiting.status_code == 201
        problem(await http.get(export_of(map_id)), 409, "nothing_to_export")

        events = await traced(http, map_id)

        assert events[-1]["type"] == "completed"
        problem(await http.get(export_of(map_id)), 409, "nothing_to_export")


async def test_while_a_trace_is_running_the_export_is_refused(tmp_path: Path) -> None:
    script = [
        turn(drawn(wall("w1", 0.0))),
        turn(ask("commit_walls", note="A wall.", walls=[wall("w1", 0.0)])),
        Timed(10_000.0, turn(ask("finish", note="Done."))),
    ]
    async with serve_fake(tmp_path, script) as served:
        map_id = await a_map(served.http)
        started = await served.http.post(
            f"{API}/traces", json={"map_id": map_id, "model_id": MODEL}
        )
        async with served.http.stream("GET", started.json()["events_url"]):
            await until(lambda: served.adapter.in_flight == 1)

            problem(await served.http.get(export_of(map_id)), 409, "trace_running")
        await served.run.wait()

        # The reader went away: the trace is cancelled and what it committed can be had.
        response = await served.http.get(export_of(map_id))
        assert response.status_code == 200 and response.headers[HEADER] == "partial"


async def test_a_new_grid_discards_the_trace_and_its_export(
    tmp_path: Path, real_toolbox: RealToolbox
) -> None:
    async with serve_real(tmp_path, real_toolbox, ScriptedModel()) as served:
        map_id = await a_map(served.http)
        await traced(served.http, map_id)

        await served.http.put(
            f"{API}/maps/{map_id}/grid", json={"columns": 4, "crop_consent": True}
        )

        problem(await served.http.get(export_of(map_id)), 409, "nothing_to_export")


BUILT: dict[str, object] = {
    "document_id": "doc-0123456789abcdef",
    "map_size_cells": {"x": 4, "y": 3},
    "pixels_per_grid": 100,
    "walls": 2,
    "doors": 1,
    "lights": 1,
    "grid_unconfirmed": False,
    "grid_source": "given",
    "grid_confidence": None,
}
VALID: dict[str, object] = {"valid": True, "problems": [], "grid_unconfirmed": False}
FAILED = ToolFailed("image_unreadable", "image_id", "secret words of the tool", None, None)
INVALID: dict[str, object] = {
    "valid": False,
    "problems": [{"path": "$.image", "message": "secret words of the tool"}],
    "grid_unconfirmed": False,
}


@pytest.mark.parametrize(
    ("assemble", "validate"),
    [
        (ToolboxUnreachable("assemble_uvtt: refused"), None),
        (ToolboxTimedOut("assemble_uvtt: no answer"), None),
        (InvalidToolboxReply("assemble_uvtt: no output"), None),
        (FAILED, None),
        (ToolSucceeded({**BUILT, "document_id": "not-a-document"}), None),
        (ToolSucceeded({**BUILT, "document_id": None}), None),
        (ToolSucceeded({**BUILT, "grid_unconfirmed": True}), None),
        (ToolSucceeded({**BUILT, "walls": 1}), None),
        (ToolSucceeded({**BUILT, "doors": 0}), None),
        (ToolSucceeded({**BUILT, "lights": 2}), None),
        (ToolSucceeded(BUILT), ToolboxUnreachable("validate_uvtt: refused")),
        (ToolSucceeded(BUILT), FAILED),
        (ToolSucceeded(BUILT), ToolSucceeded(INVALID)),
        (ToolSucceeded(BUILT), ToolSucceeded({**VALID, "problems": [{"path": "$"}]})),
        (ToolSucceeded(BUILT), ToolSucceeded({})),
        (ToolSucceeded(BUILT), ToolSucceeded(VALID)),  # valid, but not in the store
    ],
    ids=[
        "assemble unreachable",
        "assemble timed out",
        "assemble not the contract",
        "assemble failed",
        "no document id",
        "a null document id",
        "an unconfirmed grid",
        "a wall too few",
        "a portal too few",
        "a light too many",
        "validate unreachable",
        "validate failed",
        "not valid",
        "valid with problems",
        "validate says nothing",
        "the document is not in the store",
    ],
)
async def test_without_a_valid_file_from_the_toolbox_the_export_is_unavailable(
    tmp_path: Path,
    assemble: ToolOutcome | ToolboxError,
    validate: ToolOutcome | ToolboxError | None,
) -> None:
    """FR-053: a file that does not validate is never given, and the answer is the fixed
    sentence, with nothing of what the toolbox said."""
    async with serve_fake(tmp_path, ScriptedModel()) as served:
        assert isinstance(served.toolbox, FakeToolbox)
        map_id = await a_map(served.http)
        await traced(served.http, map_id)
        served.toolbox.answer_next("assemble_uvtt", assemble)
        if validate is not None:
            served.toolbox.answer_next("validate_uvtt", validate)

        response = await served.http.get(export_of(map_id))

        body = problem(response, 503, "export_unavailable")
        assert set(body) == {"kind", "message"}
        assert "secret" not in response.text and "doc-" not in response.text
        assert HEADER not in response.headers
        # The next request builds it afresh and has it.
        assert (await served.http.get(export_of(map_id))).status_code == 200


async def test_the_fake_toolbox_gives_a_file_too(tmp_path: Path) -> None:
    """So that the unavailable cases above fail for the reason they name."""
    async with serve_fake(tmp_path, ScriptedModel()) as served:
        map_id = await a_map(served.http)
        await traced(served.http, map_id)

        response = await served.http.get(export_of(map_id))

        assert response.status_code == 200 and response.headers[HEADER] == "complete"
        assert isinstance(served.toolbox, FakeToolbox)
        assert [call.tool for call in served.toolbox.calls][-2:] == [
            "assemble_uvtt",
            "validate_uvtt",
        ]


# --- the file's name (FR-057) -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("map_name", "file_name"),
    [
        ("hall.png", "hall.dd2vtt"),
        ("The Old Mill.JPEG", "The Old Mill.dd2vtt"),
        ("map.final.v2.webp", "map.final.v2.dd2vtt"),
        ("no-extension", "no-extension.dd2vtt"),
        (".hidden", ".hidden.dd2vtt"),
        (".hidden.png", ".hidden.dd2vtt"),
        ("trailing.", "trailing.dd2vtt"),
        ("מפה.png", "מפה.dd2vtt"),
    ],
)
def test_the_files_name_is_the_maps_without_its_extension(map_name: str, file_name: str) -> None:
    assert export_file_name(map_name) == file_name


@pytest.mark.parametrize(
    ("file_name", "header"),
    [
        ("hall.dd2vtt", 'attachment; filename="hall.dd2vtt"'),
        ("The Old Mill.dd2vtt", 'attachment; filename="The Old Mill.dd2vtt"'),
        (
            "מפה.dd2vtt",
            "attachment; filename=\"___.dd2vtt\"; filename*=UTF-8''%D7%9E%D7%A4%D7%94.dd2vtt",
        ),
        (
            'a"b\\c.dd2vtt',
            "attachment; filename=\"a_b_c.dd2vtt\"; filename*=UTF-8''a%22b%5Cc.dd2vtt",
        ),
        (
            "line\nbreak.dd2vtt",
            "attachment; filename=\"line_break.dd2vtt\"; filename*=UTF-8''line%0Abreak.dd2vtt",
        ),
    ],
)
def test_the_header_names_the_file_in_ascii_and_in_full_when_they_differ(
    file_name: str, header: str
) -> None:
    assert content_disposition(file_name) == header
    assert header.isascii()


async def test_a_name_that_is_not_ascii_is_given_whole_in_the_header(tmp_path: Path) -> None:
    async with serve_fake(tmp_path, ScriptedModel()) as served:
        map_id = await a_map(served.http, "טירה ישנה.png")
        await traced(served.http, map_id)

        response = await served.http.get(export_of(map_id))

        assert response.headers["content-disposition"] == content_disposition("טירה ישנה.dd2vtt")


# --- the partial export after each ending, from the recorded trace (task T039) ----------------
#
# The recorded Anthropic trace of T035 is replayed against the real toolbox and stopped,
# failed or capped once its walls are committed and before its portals are: the file then
# holds the walls alone and is marked partial (FR-049, FR-054). Ended before anything was
# committed, the export is refused as the contract says.

RECORDED = load(ANTHROPIC)
AFTER_THE_WALLS = first_step_calling(RECORDED, "commit_portals")
"""The step (from 0) whose answer would commit the portals; the walls are committed by then."""
WALLS = RECORDED.counts["walls"]


def cost_through(step: int) -> Decimal:
    """What the recorded trace has cost once the call of ``step`` (from 0) is answered, at
    the committed prices of its model."""
    prices = raw_configuration()["tracer"]["models"][RECORDED.model_id]["prices"]
    total = Decimal(0)
    for answered in RECORDED.turns[: step + 1]:
        used = answered.usage
        total += (
            used.input_tokens * Decimal(prices["input"])
            + used.cached_input_tokens * Decimal(prices["cached_input"])
            + used.cache_write_tokens * Decimal(prices["cache_write"])
            + used.output_tokens * Decimal(prices["output"])
        ) / 1_000_000
    return total


async def ended_by_a_cancel(served: Replayed, map_id: str) -> dict[str, Any]:
    """Trace until the one slow model call is in flight, cancel, and give the ending event."""
    started = await served.start(map_id)
    async with Stream(served.http, started["events_url"]) as stream:
        await until(lambda: served.adapter.in_flight == 1)
        cancelled = await served.http.post(f"{API}/traces/{started['trace_id']}/cancel")
        assert cancelled.status_code == 202
        events = await stream.rest()
    return events[-1]


def walls_alone(response: httpx.Response) -> None:
    """The file holds the recorded walls and nothing else, and says it is partial."""
    assert response.status_code == 200, response.text
    assert response.headers[HEADER] == "partial"
    document = json.loads(response.content)
    assert len(document["line_of_sight"]) == WALLS
    assert document["portals"] == [] and document["lights"] == []
    assert document["resolution"]["map_size"] == {"x": 25, "y": 25}


async def test_after_a_cancel_the_export_holds_what_was_committed_as_partial(
    tmp_path: Path, real_toolbox: RealToolbox
) -> None:
    script = slow_once(RECORDED, AFTER_THE_WALLS, 60.0)
    async with replayed(tmp_path, real_toolbox, RECORDED, script=script) as served:
        map_id = await served.map()
        ending = await ended_by_a_cancel(served, map_id)
        assert ending["type"] == "cancelled"
        assert ending["counts"] == {"walls": WALLS, "portals": 0, "lights": 0}

        walls_alone(await served.http.get(export_of(map_id)))


async def test_after_a_failure_the_export_holds_what_was_committed_as_partial(
    tmp_path: Path, real_toolbox: RealToolbox
) -> None:
    script = first_at(RECORDED, AFTER_THE_WALLS, [ProviderFailure("rejected")])
    async with replayed(tmp_path, real_toolbox, RECORDED, script=script) as served:
        map_id = await served.map()
        events = await served.trace(map_id)
        assert events[-1]["type"] == "failed"
        assert events[-1]["counts"] == {"walls": WALLS, "portals": 0, "lights": 0}

        walls_alone(await served.http.get(export_of(map_id)))


async def test_after_the_cap_the_export_holds_what_was_committed_as_partial(
    tmp_path: Path, real_toolbox: RealToolbox
) -> None:
    """The cap is what the trace has cost when the call that would commit the portals is
    answered: that call reaches it, and its answer is not acted on."""
    cap = str(cost_through(AFTER_THE_WALLS))
    async with replayed(tmp_path, real_toolbox, RECORDED, budget_cap=cap) as served:
        map_id = await served.map()
        events = await served.trace(map_id)
        assert events[-1]["type"] == "capped"
        assert events[-1]["counts"] == {"walls": WALLS, "portals": 0, "lights": 0}

        walls_alone(await served.http.get(export_of(map_id)))


async def test_the_partial_file_is_the_same_whenever_it_is_asked_for(
    tmp_path: Path, real_toolbox: RealToolbox
) -> None:
    script = first_at(RECORDED, AFTER_THE_WALLS, [ProviderFailure("rejected")])
    async with replayed(tmp_path, real_toolbox, RECORDED, script=script) as served:
        map_id = await served.map()
        await served.trace(map_id)

        first = await served.http.get(export_of(map_id))
        second = await served.http.get(export_of(map_id))

        walls_alone(second)
        assert json.loads(first.content) == json.loads(second.content)


@pytest.mark.parametrize("ending", ["cancelled", "failed", "capped"])
async def test_an_ending_with_nothing_committed_has_no_export(
    tmp_path: Path, real_toolbox: RealToolbox, ending: str
) -> None:
    """The contract's request 8: 409 ``nothing_to_export``."""
    script: Script | None = None
    cap = "1.00"
    if ending == "cancelled":
        script = slow_once(RECORDED, 0, 60.0)
    elif ending == "failed":
        script = first_at(RECORDED, 0, [ProviderFailure("rejected", key_not_accepted=True)])
    else:
        cap = "0.01"
    async with replayed(tmp_path, real_toolbox, RECORDED, script=script, budget_cap=cap) as served:
        map_id = await served.map()
        if ending == "cancelled":
            last = await ended_by_a_cancel(served, map_id)
        else:
            last = (await served.trace(map_id))[-1]
        assert last["type"] == ending
        assert last["counts"] == {"walls": 0, "portals": 0, "lights": 0}

        body = problem(await served.http.get(export_of(map_id)), 409, "nothing_to_export")

        assert set(body) >= {"kind", "message"}
        assert HEADER not in (await served.http.get(export_of(map_id))).headers
