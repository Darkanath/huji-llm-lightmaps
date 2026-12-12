"""Drafts never reach the screen or the export (task T026; FR-026, FR-029, FR-030; plan.md
"Drafts never reach the screen or the export").

A draft is a wall, portal or light source the model has in mind and has not committed. It
exists only as an argument of a toolbox action and in that action's answer. Three things are
shown here:

1. **By running it.** A trace whose model asks for candidate lines, merges, joins, snaps and
   draws its drafts over the map, and never commits, sends the screen no placed event and has
   "nothing to export"; the toolbox is not even asked for a file.
2. **By running it against the real toolbox.** A trace that draws drafts and commits one wall
   exports a file with that one wall.
3. **By the source.** Placed events are emitted in one place, which only the committed items'
   hook reaches; the export module reads the committed items and has no way to anything
   else. (That ``CommittedItems.add_accepted`` has one caller, ``agent/commit.py``, is held
   by ``tests/unit/test_commit.py``.)
"""

import ast
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx

from tests.conftest import RealToolbox
from tests.replay.adapter import Script, ask, to_last_phase, turn
from tests.replay.clock import HandClock
from tests.replay.service import (
    API,
    Service,
    environ_with_keys,
    image_bytes,
    iter_sse,
    replay_entries,
    settings_for,
)
from tests.replay.toolbox import FakeToolbox
from tracer import export
from tracer.adapters.base import ModelTurn
from tracer.api.app import create_app, session_of
from tracer.clock import Clock, RealClock
from tracer.store import Store
from tracer.toolbox import Toolbox, ToolboxClient

SOURCE = Path(export.__file__).parent
PLACED = ("wall_placed", "portal_placed", "light_placed")
DRAFT_IDS = ("draft-wall-1", "draft-wall-2", "draft-portal-1", "draft-light-1")


def segment(item_id: str, x: float, y: float, to_x: float, to_y: float) -> dict[str, Any]:
    return {"id": item_id, "a": {"x": x, "y": y}, "b": {"x": to_x, "y": to_y}}


DRAFT_WALLS = [
    segment("draft-wall-1", 0.0, 0.0, 2.02, 0.0),
    segment("draft-wall-2", 2.0, 0.04, 2.0, 2.0),
]
DRAFT_PORTALS = [segment("draft-portal-1", 2.0, 2.0, 3.0, 2.0)]
DRAFT_LIGHTS = [{"id": "draft-light-1", "position": {"x": 1.0, "y": 1.0}}]
WHOLE_MAP = {"x": 0.0, "y": 0.0, "width": 4.0, "height": 3.0}


def careful_but_never_committing() -> list[ModelTurn]:
    """The careful path of the wall prompt, stopped short of its last step."""
    return [
        turn(
            ask(
                "detect_segments",
                note="Asking for candidate lines.",
                region=WHOLE_MAP,
                min_length=0.5,
            ),
            ask("merge_segments", note="Merging pieces.", walls=DRAFT_WALLS),
            ask(
                "join_endpoints",
                note="Joining the ends.",
                walls=DRAFT_WALLS,
                portals=DRAFT_PORTALS,
            ),
        ),
        turn(
            ask(
                "snap_points",
                note="Snapping a corner to the grid.",
                points=[{"x": 2.02, "y": 0.0}, {"x": 2.0, "y": 0.04}],
            ),
            ask(
                "overlay_geometry",
                note="Drawing the drafts over the map.",
                walls=DRAFT_WALLS,
                portals=DRAFT_PORTALS,
                lights=DRAFT_LIGHTS,
                include_committed=True,
            ),
        ),
        *to_last_phase(),
        turn(ask("finish", note="Leaving without committing.")),
    ]


@asynccontextmanager
async def serve(
    tmp_path: Path, script: Script, toolbox: Toolbox, store: Store, clock: Clock
) -> AsyncGenerator[tuple[httpx.AsyncClient, Any]]:
    entries, _ = replay_entries(script, clock)
    settings = settings_for(tmp_path, entries, prompts_dir=None)
    app = create_app(settings, environ_with_keys(), entries, toolbox, clock, store=store)
    async with Service(app) as service, service.client() as http:
        yield http, app


async def trace_a_map(http: httpx.AsyncClient) -> tuple[str, list[dict[str, Any]]]:
    """Submit a map, confirm its grid, trace it to the end: the map's id and the events."""
    submitted = await http.post(
        f"{API}/maps", params={"filename": "hall.png"}, content=image_bytes(400, 300)
    )
    map_id: str = submitted.json()["map_id"]
    await http.put(f"{API}/maps/{map_id}/grid", json={"columns": 4, "crop_consent": False})
    started = await http.post(f"{API}/traces", json={"map_id": map_id, "model_id": "claude-haiku"})
    assert started.status_code == 201, started.text
    async with http.stream("GET", started.json()["events_url"]) as response:
        events = [item.data async for item in iter_sse(response)]
    return map_id, events


# --- by running it ----------------------------------------------------------------------------


async def test_a_trace_that_drafts_and_previews_and_never_commits_places_nothing(
    tmp_path: Path,
) -> None:
    clock = HandClock()
    store = Store(tmp_path / "store")
    toolbox = FakeToolbox(store, clock)
    async with serve(tmp_path, careful_but_never_committing(), toolbox, store, clock) as (
        http,
        app,
    ):
        map_id, events = await trace_a_map(http)

        # The drafts were really worked on: five toolbox actions, all carried out, and the
        # drafts went to the toolbox by name.
        carried_out = [(e["tool"], e["outcome"]) for e in events if e["type"] == "tool_call"]
        assert carried_out == [
            ("detect_segments", "succeeded"),
            ("merge_segments", "succeeded"),
            ("join_endpoints", "succeeded"),
            ("snap_points", "succeeded"),
            ("overlay_geometry", "succeeded"),
        ]
        sent_to_the_toolbox = json.dumps([call.arguments for call in toolbox.calls])
        assert all(draft in sent_to_the_toolbox for draft in DRAFT_IDS)

        # The screen: no placed event, an ending that counts nothing, and no draft by name in
        # anything it was sent.
        assert [e["type"] for e in events if e["type"] in PLACED] == []
        assert events[-1]["type"] == "completed"
        assert events[-1]["counts"] == {"walls": 0, "portals": 0, "lights": 0}
        on_the_stream = json.dumps(events)
        assert not any(draft in on_the_stream for draft in DRAFT_IDS)

        # The export: nothing to export, and the toolbox was not asked for a file.
        response = await http.get(f"{API}/maps/{map_id}/export")
        assert response.status_code == 409, response.text
        assert response.json()["kind"] == "nothing_to_export"
        assert "assemble_uvtt" not in [call.tool for call in toolbox.calls]

        run = session_of(app).trace
        assert run is not None and run.committed.count == 0 and run.calls.commits == []
        # Every answer of the script was usable: nothing above is the effect of a correction.
        assert [call.outcome for call in run.calls.model] == ["answered"] * 7


async def test_only_what_was_committed_is_in_the_file_when_drafts_were_drawn_too(
    tmp_path: Path, real_toolbox: RealToolbox
) -> None:
    """Against the real toolbox: two draft walls, a draft portal and a draft light source are
    drawn, with the tidied wall that is then committed (a wall must be drawn before it is
    committed), and the file holds that wall alone."""
    committed = segment("wall-1", 0.0, 0.0, 2.0, 0.0)
    script = [
        turn(
            ask(
                "overlay_geometry",
                note="Drawing the drafts.",
                walls=[*DRAFT_WALLS, committed],
                portals=DRAFT_PORTALS,
                lights=DRAFT_LIGHTS,
            )
        ),
        turn(ask("commit_walls", note="Committing the north wall.", walls=[committed])),
        turn(
            ask(
                "overlay_geometry",
                note="Looking at the rest again.",
                walls=DRAFT_WALLS[1:],
                portals=DRAFT_PORTALS,
                lights=DRAFT_LIGHTS,
                include_committed=True,
            ),
        ),
        *to_last_phase(),
        turn(ask("finish", note="Done.")),
    ]
    clock = RealClock()
    store = Store(real_toolbox.store_root)
    toolbox = ToolboxClient(real_toolbox.url, 30.0, clock)
    try:
        async with serve(tmp_path, script, toolbox, store, clock) as (http, _):
            map_id, events = await trace_a_map(http)
            response = await http.get(f"{API}/maps/{map_id}/export")
    finally:
        await toolbox.aclose()

    drawn = [e for e in events if e["type"] == "tool_call"]
    assert [(e["tool"], e["outcome"]) for e in drawn] == [("overlay_geometry", "succeeded")] * 2
    placed = [e for e in events if e["type"] in PLACED]
    assert [(e["type"], e["id"]) for e in placed] == [("wall_placed", "wall-1")]
    assert events[-1]["counts"] == {"walls": 1, "portals": 0, "lights": 0}

    assert response.status_code == 200, response.text
    document = json.loads(response.content)
    assert document["line_of_sight"] == [[{"x": 0.0, "y": 0.0}, {"x": 2.0, "y": 0.0}]]
    assert document["portals"] == [] and document["lights"] == []


# --- by the source ----------------------------------------------------------------------------


def references(name: str) -> dict[str, int]:
    """How often each source file of the package refers to an attribute or name ``name``."""
    found: dict[str, int] = {}
    for path in sorted(SOURCE.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        count = sum(
            (isinstance(node, ast.Attribute) and node.attr == name)
            or (isinstance(node, ast.Name) and node.id == name)
            for node in ast.walk(tree)
        )
        if count:
            found[str(path.relative_to(SOURCE))] = count
    return found


def test_placed_events_are_emitted_only_by_the_committed_items_hook() -> None:
    """The three emitters are used inside the event queue alone, by ``emit_committed``; and
    ``emit_committed`` is referred to once outside it, where a trace run gives it to its
    committed items as their hook."""
    for emitter in ("emit_wall_placed", "emit_portal_placed", "emit_light_placed"):
        assert list(references(emitter)) == ["trace/events.py"], emitter

    assert references("emit_committed") == {"trace/run.py": 1}
    hook = "self.committed = CommittedItems(on_commit=self.events.emit_committed)"
    assert hook in (SOURCE / "trace" / "run.py").read_text(encoding="utf-8")


def test_no_other_code_names_a_placed_event() -> None:
    """``emit`` takes the type as text, so the text is looked for too."""
    for path in sorted(SOURCE.rglob("*.py")):
        relative = str(path.relative_to(SOURCE))
        if relative in ("trace/events.py", "contract/models.py"):
            continue
        text = path.read_text(encoding="utf-8")
        for placed in PLACED:
            assert f'"{placed}"' not in text and f"'{placed}'" not in text, (relative, placed)


def test_the_export_can_read_nothing_but_the_committed_items() -> None:
    """``export.py`` imports the committed items and the three calls the service makes; it
    imports nothing that holds a conversation, a model's answer or an action of the model."""
    tree = ast.parse((SOURCE / "export.py").read_text(encoding="utf-8"))
    imported = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("tracer")
    }

    assert imported == {
        "tracer.agent.toolbox_actions",
        "tracer.fixed",
        "tracer.store",
        "tracer.toolbox",
        "tracer.trace.committed",
    }
    names = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module == "tracer.agent.toolbox_actions"
        for alias in node.names
    }
    assert names == {"Supplied", "ToolboxCall", "assemble_uvtt_call", "validate_uvtt_call"}


def test_the_file_is_asked_for_with_the_committed_items_only() -> None:
    """``build_export`` gives ``assemble_uvtt_call`` the committed items it was handed."""
    tree = ast.parse((SOURCE / "export.py").read_text(encoding="utf-8"))
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "assemble_uvtt_call"
    ]

    assert len(calls) == 1
    assert [ast.unparse(argument) for argument in calls[0].args] == ["supplied", "committed"]
