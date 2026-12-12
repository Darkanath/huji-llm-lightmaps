"""The store and the tools, against the real toolbox (task T019; research R7 and R11).

The toolbox runs as its own process, started from its own project by the ``real_toolbox``
fixture on a free port of the loopback address and a temporary store. This service shares
that store by implementing the documented layout itself (``tracer.store``), so the round trip
is proven in both directions: a file ``store.py`` wrote is accepted by a tool, and an image a
tool wrote is read back by ``store.py`` with its bytes checked. No toolbox code is imported.

The same process also shows that what ``agent/toolbox_actions.py`` builds is accepted by the
toolbox itself and not only by its schemas, and that the fake toolbox of the tests answers
with the fields the real one answers with.
"""

import hashlib
import io
import json
from collections.abc import AsyncIterator
from typing import Any

import pytest
from PIL import Image

from tests.conftest import RealToolbox
from tests.replay.clock import HandClock
from tests.replay.toolbox import FakeToolbox
from tracer import fixed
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
    result_for,
    validate_uvtt_call,
)
from tracer.clock import RealClock
from tracer.config import LightDefaults, PortalDefaults
from tracer.store import Store
from tracer.toolbox import ToolboxClient, ToolFailed, ToolSucceeded
from tracer.trace.committed import CommittedItems, LightSource, Portal, Wall

CELL = 50
COLUMNS, ROWS = 8, 6
NOTE = "Looking."
WALL = Segment(id="w1", a=Point(x=0.0, y=0.0), b=Point(x=2.0, y=0.0))
PORTAL = Segment(id="p1", a=Point(x=2.0, y=0.0), b=Point(x=3.0, y=0.0))
LIGHT = Light(id="l1", position=Point(x=1.5, y=1.5))
REGION = Region(x=1.0, y=1.0, width=4.0, height=3.0)


def a_map() -> bytes:
    """A map of 8 by 6 cells of 50 pixels: dark grid lines on a ground that differs from
    pixel to pixel, so that a crop can be told from every other crop."""
    image = Image.new("RGB", (COLUMNS * CELL, ROWS * CELL))
    pixels = image.load()
    assert pixels is not None
    for x in range(image.width):
        for y in range(image.height):
            line = x % CELL == 0 or y % CELL == 0
            pixels[x, y] = (20, 20, 20) if line else (120 + x % 100, 110 + y % 90, (x * y) % 200)
    data = io.BytesIO()
    image.save(data, format="PNG")
    return data.getvalue()


MAP = a_map()


@pytest.fixture
def store(real_toolbox: RealToolbox) -> Store:
    return Store(real_toolbox.store_root)


@pytest.fixture
def supplied(store: Store) -> Supplied:
    return Supplied(
        working_image_id=store.write_image(MAP),
        cell_size_px=CELL,
        light=LightDefaults(range=6.0, color="#ffeedd", intensity=1.5),
        portal=PortalDefaults(state="open"),
    )


@pytest.fixture
async def toolbox(real_toolbox: RealToolbox) -> AsyncIterator[ToolboxClient]:
    client = ToolboxClient(real_toolbox.url, 30.0, RealClock())
    yield client
    await client.aclose()


def committed() -> CommittedItems:
    items = CommittedItems()
    commit_walls(items, [Wall("cw", (0.0, 1.0), (4.0, 1.0))], COLUMNS, ROWS, 100)
    commit_portals(items, [Portal("cp", (4.0, 1.0), (5.0, 1.0))], COLUMNS, ROWS, 100)
    commit_lights(items, [LightSource("cl", (2.5, 2.5))], COLUMNS, ROWS, 100)
    return items


def offered(supplied: Supplied) -> list[tuple[Any, ToolboxCall]]:
    """One action of each of the eight offered kinds, with its call."""
    actions: list[Any] = [
        CropRegion(note=NOTE, region=REGION, scale=2.0),
        OverlayGrid(note=NOTE, region=REGION),
        OverlayGeometry(
            note=NOTE, walls=[WALL], portals=[PORTAL], lights=[LIGHT], include_committed=True
        ),
        ConvertPoints(note=NOTE, points=[Point(x=100.0, y=25.0)], from_unit="px"),
        SnapPoints(note=NOTE, points=[Point(x=1.1, y=2.0), Point(x=0.5, y=0.5)]),
        DetectSegments(note=NOTE, min_length=1.0, region=REGION, max_candidates=20),
        MergeSegments(note=NOTE, walls=[WALL], portals=[PORTAL], gap_tolerance=0.2),
        JoinEndpoints(note=NOTE, walls=[WALL], portals=[PORTAL], tolerance=0.2),
    ]
    calls: list[tuple[Any, ToolboxCall]] = []
    for action in actions:
        made = call_for(action, supplied, committed())
        assert isinstance(made, ToolboxCall), made
        calls.append((action, made))
    return calls


async def output_of(toolbox: ToolboxClient, call: ToolboxCall) -> dict[str, Any]:
    outcome = await toolbox.call(call.tool, call.arguments)
    assert isinstance(outcome, ToolSucceeded), (call.tool, outcome)
    return dict(outcome.output)


# --- the round trip ---------------------------------------------------------------------------


async def test_an_image_this_service_wrote_is_accepted_by_a_tool(
    toolbox: ToolboxClient, store: Store
) -> None:
    image_id = store.write_image(MAP)

    output = await output_of(toolbox, propose_grids_call(image_id))

    assert (output["image_width_px"], output["image_height_px"]) == (COLUMNS * CELL, ROWS * CELL)


async def test_an_image_a_tool_wrote_is_read_back_with_its_bytes_checked(
    toolbox: ToolboxClient, store: Store, supplied: Supplied
) -> None:
    crop = call_for(CropRegion(note=NOTE, region=REGION), supplied, CommittedItems())
    assert isinstance(crop, ToolboxCall)

    output = await output_of(toolbox, crop)
    data = store.read_image(output["image_id"])

    # The identifier is the layout's: the prefix and 16 hex digits of the SHA-256 of the bytes.
    digest = hashlib.sha256(data).hexdigest()[: fixed.ID_HEX_DIGITS]
    assert output["image_id"] == fixed.IMAGE_ID_PREFIX + digest
    # The bytes are the picture the tool reported: its size, and the map's own pixels there.
    picture = Image.open(io.BytesIO(data)).convert("RGB")
    assert picture.size == (output["width_px"], output["height_px"]) == (4 * CELL, 3 * CELL)
    box = (CELL, CELL, 5 * CELL, 4 * CELL)
    expected = Image.open(io.BytesIO(MAP)).convert("RGB").crop(box)
    assert picture.tobytes() == expected.tobytes()


async def test_a_tool_takes_as_input_the_image_another_tool_wrote_read_through_the_store(
    toolbox: ToolboxClient, store: Store, supplied: Supplied
) -> None:
    """Both directions in one chain: written here, cropped there, read here, written here
    again under the identifier the toolbox gave it, and accepted there."""
    crop = call_for(CropRegion(note=NOTE, region=REGION), supplied, CommittedItems())
    assert isinstance(crop, ToolboxCall)
    cropped_id = (await output_of(toolbox, crop))["image_id"]

    again = store.write_image(store.read_image(cropped_id))

    assert again == cropped_id, "both sides name the same bytes the same"
    output = await output_of(toolbox, propose_grids_call(again))
    assert (output["image_width_px"], output["image_height_px"]) == (4 * CELL, 3 * CELL)


async def test_the_export_is_read_from_the_store_and_is_valid(
    toolbox: ToolboxClient, store: Store, supplied: Supplied
) -> None:
    assembled = await output_of(toolbox, assemble_uvtt_call(supplied, committed()))

    document = json.loads(store.read_document(assembled["document_id"]))
    validated = await output_of(toolbox, validate_uvtt_call(assembled["document_id"]))

    assert (assembled["walls"], assembled["doors"], assembled["lights"]) == (1, 1, 1)
    assert assembled["map_size_cells"] == {"x": COLUMNS, "y": ROWS}
    assert assembled["grid_unconfirmed"] is False
    assert document["resolution"]["pixels_per_grid"] == CELL
    assert len(document["line_of_sight"]) == 1
    assert [portal["closed"] for portal in document["portals"]] == [False]  # configured: open
    assert [light["range"] for light in document["lights"]] == [6.0]
    assert validated["valid"] is True, validated


# --- what toolbox_actions builds, against the toolbox itself ------------------------------------


async def test_the_real_toolbox_accepts_an_input_of_each_of_the_eight_offered_tools(
    toolbox: ToolboxClient, store: Store, supplied: Supplied
) -> None:
    seen: list[str] = []
    for action, call in offered(supplied):
        outcome = await toolbox.call(call.tool, call.arguments)
        assert isinstance(outcome, ToolSucceeded), (call.tool, outcome)

        result = result_for(action, outcome, supplied)
        assert result.succeeded and result.text and result.summary
        assert "img-" not in result.text and "door" not in result.text.lower()
        if result.image_id is not None:
            Image.open(io.BytesIO(store.read_image(result.image_id))).verify()
        seen.append(call.tool)

    assert len(seen) == len(set(seen)) == 8
    assert toolbox.sessions_opened == 1


async def test_a_picture_from_the_real_toolbox_states_the_cells_it_covers(
    toolbox: ToolboxClient, supplied: Supplied
) -> None:
    action = CropRegion(note=NOTE, region=REGION, scale=2.0)
    call = call_for(action, supplied, CommittedItems())
    assert isinstance(call, ToolboxCall)

    result = result_for(action, await toolbox.call(call.tool, call.arguments), supplied)

    assert result.text.startswith(
        "This picture shows columns 1.00 to 5.00 and rows 1.00 to 4.00 (4.00 by 3.00 cells)."
    )


async def test_a_tools_own_error_from_the_real_toolbox_is_typed(
    toolbox: ToolboxClient, supplied: Supplied
) -> None:
    outside = call_for(
        CropRegion(note=NOTE, region=Region(x=1_000_000.0, y=0.0, width=1.0, height=1.0)),
        supplied,
        CommittedItems(),
    )
    assert isinstance(outside, ToolboxCall)

    refused = await toolbox.call(outside.tool, outside.arguments)
    missing = await toolbox.call("propose_grids", {"image_id": "img-00000000000000ff"})

    assert isinstance(refused, ToolFailed) and isinstance(missing, ToolFailed)
    assert (refused.code, refused.field) == ("region_out_of_bounds", "region")
    assert refused.message and refused.accepted
    assert missing.code == "image_not_found"
    assert isinstance(
        await toolbox.call("propose_grids", {"image_id": supplied.working_image_id}), ToolSucceeded
    )


# --- the fake answers as the real one does ------------------------------------------------------


async def test_the_fake_toolbox_answers_with_the_fields_the_real_one_answers_with(
    toolbox: ToolboxClient, store: Store, supplied: Supplied
) -> None:
    fake = FakeToolbox(store, HandClock())
    calls = [call for _, call in offered(supplied)]
    calls += [
        propose_grids_call(supplied.working_image_id),
        assemble_uvtt_call(supplied, committed()),
    ]

    for call in calls:
        real = await output_of(toolbox, call)
        pretended = await fake.call(call.tool, call.arguments)
        assert isinstance(pretended, ToolSucceeded), call.tool
        assert set(pretended.output) == set(real), call.tool

    outside = call_for(
        CropRegion(note=NOTE, region=Region(x=1_000_000.0, y=0.0, width=1.0, height=1.0)),
        supplied,
        CommittedItems(),
    )
    assert isinstance(outside, ToolboxCall)
    real_error = await toolbox.call(outside.tool, outside.arguments)
    fake_error = await fake.call(outside.tool, outside.arguments)
    assert isinstance(real_error, ToolFailed) and isinstance(fake_error, ToolFailed)
    assert (fake_error.code, fake_error.field) == (real_error.code, real_error.field)
