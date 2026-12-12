"""The fake toolbox of the tests (task T018): it stands behind the client's interface.

A fake that drifts from the toolbox would make the agent's tests prove nothing, so it is held
to the toolbox's committed schemas from both sides: it refuses an input the contract forbids,
and every output it gives fits the tool's output schema.
"""

import asyncio
import io
import json
from pathlib import Path
from typing import Any, cast

import pytest
from jsonschema import Draft202012Validator
from PIL import Image

from tests.replay.abandon import abandon
from tests.replay.clock import HandClock
from tests.replay.service import image_bytes
from tests.replay.toolbox import FakeToolbox
from tracer.agent.actions import (
    ConvertPoints,
    CropRegion,
    DetectSegments,
    JoinEndpoints,
    Light,
    MergeSegments,
    OverlayGeometry,
    OverlayGrid,
    Point,
    Region,
    Segment,
    SnapPoints,
)
from tracer.agent.commit import commit_lights, commit_portals, commit_walls
from tracer.agent.toolbox_actions import (
    Supplied,
    ToolboxCall,
    assemble_uvtt_call,
    call_for,
    propose_grids_call,
    validate_uvtt_call,
)
from tracer.config import LightDefaults, PortalDefaults
from tracer.fixed import STOP_DEADLINE_SECONDS
from tracer.store import Store
from tracer.toolbox import (
    Toolbox,
    ToolboxTimedOut,
    ToolboxUnreachable,
    ToolFailed,
    ToolSucceeded,
)
from tracer.trace.committed import CommittedItems, LightSource, Portal, Wall

SCHEMAS = Path(__file__).resolve().parents[3] / "toolbox" / "contracts" / "schemas"
NOTE = "Looking."
CELL = 50
COLUMNS, ROWS = 8, 6
WALL = Segment(id="w1", a=Point(x=0.0, y=0.0), b=Point(x=2.0, y=0.0))
PORTAL = Segment(id="p1", a=Point(x=2.0, y=0.0), b=Point(x=3.0, y=0.0))
LIGHT = Light(id="l1", position=Point(x=1.5, y=1.5))


def png(width: int, height: int) -> bytes:
    data = io.BytesIO()
    Image.new("RGB", (width, height), (90, 120, 60)).save(data, format="PNG")
    return data.getvalue()


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path)


@pytest.fixture
def clock() -> HandClock:
    return HandClock()


@pytest.fixture
def supplied(store: Store) -> Supplied:
    return Supplied(
        working_image_id=store.write_image(png(COLUMNS * CELL, ROWS * CELL)),
        cell_size_px=CELL,
        light=LightDefaults(range=6.0, color="#ffffff", intensity=1.0),
        portal=PortalDefaults(state="closed"),
    )


@pytest.fixture
def fake(store: Store, clock: HandClock) -> FakeToolbox:
    return FakeToolbox(store, clock)


def committed() -> CommittedItems:
    items = CommittedItems()
    commit_walls(items, [Wall("cw", (0.0, 1.0), (4.0, 1.0))], COLUMNS, ROWS, 100)
    commit_portals(items, [Portal("cp", (4.0, 1.0), (5.0, 1.0))], COLUMNS, ROWS, 100)
    commit_lights(items, [LightSource("cl", (2.5, 2.5))], COLUMNS, ROWS, 100)
    return items


def made(action: Any, supplied: Supplied) -> ToolboxCall:
    built = call_for(action, supplied, CommittedItems())
    assert isinstance(built, ToolboxCall)
    return built


def every_call(supplied: Supplied) -> list[ToolboxCall]:
    region = Region(x=1.0, y=1.0, width=4.0, height=3.0)
    return [
        made(CropRegion(note=NOTE, region=region, scale=2.0), supplied),
        made(OverlayGrid(note=NOTE), supplied),
        made(OverlayGeometry(note=NOTE, walls=[WALL], portals=[PORTAL], lights=[LIGHT]), supplied),
        made(ConvertPoints(note=NOTE, points=[Point(x=100.0, y=25.0)], from_unit="px"), supplied),
        made(SnapPoints(note=NOTE, points=[Point(x=1.1, y=2.0), Point(x=0.5, y=0.5)]), supplied),
        made(DetectSegments(note=NOTE, min_length=1.0, region=region), supplied),
        made(MergeSegments(note=NOTE, walls=[WALL], portals=[PORTAL]), supplied),
        made(JoinEndpoints(note=NOTE, walls=[WALL], portals=[PORTAL]), supplied),
        propose_grids_call(supplied.working_image_id),
        assemble_uvtt_call(supplied, committed()),
    ]


def output_problems(tool: str, output: Any) -> list[str]:
    schema = json.loads((SCHEMAS / f"{tool}.output.json").read_text(encoding="utf-8"))
    return [error.message for error in cast(Any, Draft202012Validator(schema)).iter_errors(output)]


async def succeeded(fake: Toolbox, call: ToolboxCall) -> dict[str, Any]:
    outcome = await fake.call(call.tool, call.arguments)
    assert isinstance(outcome, ToolSucceeded), outcome
    return dict(outcome.output)


# --- held to the contract from both sides -----------------------------------------------------


async def test_it_stands_behind_the_clients_interface(
    fake: FakeToolbox, supplied: Supplied
) -> None:
    held: Toolbox = fake

    assert isinstance(
        await held.call("propose_grids", {"image_id": supplied.working_image_id}), ToolSucceeded
    )
    await held.aclose()


async def test_every_output_fits_the_toolboxs_output_schema(
    fake: FakeToolbox, supplied: Supplied
) -> None:
    calls = every_call(supplied)
    for call in calls:
        assert output_problems(call.tool, await succeeded(fake, call)) == [], call.tool

    document_id = (await succeeded(fake, calls[-1]))["document_id"]
    validated = await succeeded(fake, validate_uvtt_call(document_id))
    assert output_problems("validate_uvtt", validated) == []
    assert validated["valid"] is True
    assert {call.tool for call in calls} | {"validate_uvtt"} == set(FakeToolbox.TOOLS)
    assert len(FakeToolbox.TOOLS) == 11


async def test_an_input_the_contract_forbids_fails_the_test_that_sent_it(
    fake: FakeToolbox, supplied: Supplied
) -> None:
    with pytest.raises(AssertionError, match="snap_points"):
        await fake.call("snap_points", {"points": [{"x": 1, "y": 1}], "grid": {}})
    with pytest.raises(AssertionError, match="clip_geometry"):
        await fake.call("clip_geometry", {})


async def test_every_call_is_kept_with_the_time_it_started(
    fake: FakeToolbox, supplied: Supplied, clock: HandClock
) -> None:
    first = propose_grids_call(supplied.working_image_id)
    await fake.call(first.tool, first.arguments)
    clock.advance(3.0)
    second = made(OverlayGrid(note=NOTE), supplied)
    await fake.call(second.tool, second.arguments)

    assert [(call.tool, call.started_at) for call in fake.calls] == [
        ("propose_grids", 0.0),
        ("overlay_grid", 3.0),
    ]
    assert fake.calls[1].arguments == second.arguments


# --- pictures and documents are real files of the store ----------------------------------------


async def test_a_picture_is_a_stored_image_of_the_size_it_reports(
    fake: FakeToolbox, supplied: Supplied, store: Store
) -> None:
    crop = made(
        CropRegion(note=NOTE, region=Region(x=1.0, y=1.0, width=4.0, height=3.0), scale=2.0),
        supplied,
    )

    output = await succeeded(fake, crop)

    picture = Image.open(io.BytesIO(store.read_image(output["image_id"])))
    assert picture.size == (output["width_px"], output["height_px"]) == (400, 300)
    assert output["region"] == {"x_px": 50.0, "y_px": 50.0, "width_px": 200.0, "height_px": 150.0}
    assert output["scale"] == 2.0


async def test_an_overlay_of_the_whole_map_reports_the_whole_map(
    fake: FakeToolbox, supplied: Supplied
) -> None:
    output = await succeeded(fake, made(OverlayGrid(note=NOTE), supplied))

    assert output["region"] == {"x_px": 0, "y_px": 0, "width_px": 400, "height_px": 300}
    assert output["lines_drawn"] == (COLUMNS + 1) + (ROWS + 1)


async def test_an_assembled_document_can_be_read_from_the_store(
    fake: FakeToolbox, supplied: Supplied, store: Store
) -> None:
    output = await succeeded(fake, assemble_uvtt_call(supplied, committed()))

    document = json.loads(store.read_document(output["document_id"]))
    assert (output["walls"], output["doors"], output["lights"]) == (1, 1, 1)
    assert output["map_size_cells"] == {"x": COLUMNS, "y": ROWS}
    assert len(document["line_of_sight"]) == 1 and len(document["portals"]) == 1


# --- the tool's own errors ----------------------------------------------------------------------


async def test_a_region_outside_the_map_is_the_tools_own_error(
    fake: FakeToolbox, supplied: Supplied
) -> None:
    outside = made(
        CropRegion(note=NOTE, region=Region(x=1_000_000.0, y=0.0, width=1.0, height=1.0)),
        supplied,
    )

    outcome = await fake.call(outside.tool, outside.arguments)

    assert isinstance(outcome, ToolFailed)
    assert (outcome.code, outcome.field) == ("region_out_of_bounds", "region")
    assert "400 by 300" in outcome.message


async def test_an_image_that_is_not_stored_is_the_tools_own_error(fake: FakeToolbox) -> None:
    outcome = await fake.call("propose_grids", {"image_id": "img-00000000000000ff"})

    assert isinstance(outcome, ToolFailed) and outcome.code == "image_not_found"


async def test_a_test_can_make_the_next_call_of_a_tool_fail(
    fake: FakeToolbox, supplied: Supplied
) -> None:
    error = ToolFailed("internal_error", None, "An unexpected failure", None, "Report it")
    fake.answer_next("overlay_grid", error)
    grid = made(OverlayGrid(note=NOTE), supplied)

    assert await fake.call(grid.tool, grid.arguments) == error
    assert isinstance(await fake.call(grid.tool, grid.arguments), ToolSucceeded)


async def test_a_test_can_set_what_the_grid_measurement_finds(
    fake: FakeToolbox, supplied: Supplied
) -> None:
    fake.answer_next(
        "propose_grids",
        ToolSucceeded(
            {"found": False, "proposals": [], "image_width_px": 400, "image_height_px": 300}
        ),
    )
    measure = propose_grids_call(supplied.working_image_id)

    assert (await succeeded(fake, measure))["found"] is False
    assert (await succeeded(fake, measure))["found"] is True


# --- unreachable, timed out, slow, abandoned ----------------------------------------------------


async def test_a_test_can_make_the_toolbox_unreachable_or_time_out(
    fake: FakeToolbox, supplied: Supplied
) -> None:
    grid = made(OverlayGrid(note=NOTE), supplied)
    fake.answer_next(
        "overlay_grid", ToolboxUnreachable("overlay_grid: the toolbox could not be reached")
    )
    fake.answer_next("overlay_grid", ToolboxTimedOut("overlay_grid: no answer"))

    with pytest.raises(ToolboxUnreachable):
        await fake.call(grid.tool, grid.arguments)
    with pytest.raises(ToolboxTimedOut):
        await fake.call(grid.tool, grid.arguments)
    assert len(fake.calls) == 2


async def test_a_slow_call_takes_its_time_on_the_clock(
    fake: FakeToolbox, supplied: Supplied, clock: HandClock
) -> None:
    grid = made(OverlayGrid(note=NOTE), supplied)
    fake.delay_next("overlay_grid", 20.0)

    call = asyncio.ensure_future(fake.call(grid.tool, grid.arguments))
    await asyncio.sleep(0)
    clock.advance(19.0)
    await asyncio.sleep(0)
    assert not call.done() and fake.in_flight == 1

    clock.advance(1.0)

    assert isinstance(await call, ToolSucceeded)
    assert fake.in_flight == 0


async def test_a_call_in_flight_is_abandoned_like_a_real_one(
    fake: FakeToolbox, supplied: Supplied, clock: HandClock
) -> None:
    grid = made(OverlayGrid(note=NOTE), supplied)
    fake.delay_next("overlay_grid", 20.0)

    abandoned = await abandon(
        lambda: fake.call(grid.tool, grid.arguments), lambda: fake.in_flight == 1
    )

    assert abandoned.seconds < STOP_DEADLINE_SECONDS
    assert abandoned.left_running == set()
    assert (fake.in_flight, fake.abandoned, clock.sleepers) == (0, 1, 0)


async def test_a_closed_fake_takes_no_call(fake: FakeToolbox, supplied: Supplied) -> None:
    await fake.aclose()

    with pytest.raises(RuntimeError, match="closed"):
        await fake.call("propose_grids", {"image_id": supplied.working_image_id})


# --- a model's own mistake, in a replayed recording (task T036) -------------------------------


async def test_asked_to_it_answers_a_forbidden_input_as_the_real_toolbox_does(
    tmp_path: Path,
) -> None:
    """A recorded trace holds the model's mistakes too (a scale below 1). The real toolbox
    answers such a call with ``invalid_input``; the fake does the same when told to."""
    store = Store(tmp_path)
    toolbox = FakeToolbox(store, HandClock(), refuse_forbidden_inputs=True)
    image_id = store.write_image(image_bytes(400, 300))

    outcome = await toolbox.call("crop_region", {"image_id": image_id, "scale": 0.5})

    assert isinstance(outcome, ToolFailed)
    assert outcome.code == "invalid_input"
    assert [call.tool for call in toolbox.calls] == ["crop_region"]


async def test_a_forbidden_input_is_refused_only_after_the_calls_delay(tmp_path: Path) -> None:
    store = Store(tmp_path)
    clock = HandClock()
    toolbox = FakeToolbox(store, clock, refuse_forbidden_inputs=True)
    toolbox.delay_next("crop_region", 5.0)

    call = asyncio.ensure_future(toolbox.call("crop_region", {"image_id": "x", "scale": 0.5}))
    await asyncio.sleep(0)
    assert toolbox.in_flight == 1 and not call.done()
    clock.advance(5.0)

    assert isinstance(await call, ToolFailed)
