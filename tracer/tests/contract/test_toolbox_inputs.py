"""Every MCP input this service can produce, against the toolbox's committed schemas (T018).

plan.md, "Actions": a test builds every input ``agent/toolbox_actions.py`` can produce and
validates it against ``toolbox/contracts/schemas/*.input.json``, so that a change of the tool
contract is caught here, without importing toolbox code and without a running toolbox.

"Every producible input" is taken by shape: for each of the eight actions offered to the
model, every combination of its optional fields left out or given, with and without committed
items; and the three calls the service makes itself.
"""

import itertools
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import pytest
from jsonschema import Draft202012Validator

from tracer.agent.actions import (
    NOT_OFFERED_TOOLS,
    OFFERED_ACTIONS,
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
    TOOLBOX_ACTIONS,
    Supplied,
    ToolboxCall,
    assemble_uvtt_call,
    call_for,
    propose_grids_call,
    validate_uvtt_call,
)
from tracer.config import LightDefaults, PortalDefaults
from tracer.trace.committed import CommittedItems, LightSource, Portal, Wall

SCHEMAS = Path(__file__).resolve().parents[3] / "toolbox" / "contracts" / "schemas"
IMAGE = "img-0123456789abcdef"
NOTE = "Looking."
REGION = Region(x=1.5, y=0.0, width=2.25, height=3.0)
WALLS = [
    Segment(id="w1", a=Point(x=0.0, y=0.0), b=Point(x=2.0, y=0.0)),
    Segment(id="w:2", a=Point(x=2.0, y=0.0), b=Point(x=2.0, y=3.5)),
]
PORTALS = [Segment(id="p-1", a=Point(x=2.0, y=1.0), b=Point(x=2.0, y=2.0))]
LIGHTS = [Light(id="l.1", position=Point(x=1.5, y=1.5))]
POINTS = [Point(x=1.1, y=2.9), Point(x=0.0, y=0.0)]

REQUIRED: dict[type, dict[str, Any]] = {
    CropRegion: {"region": REGION},
    OverlayGrid: {},
    OverlayGeometry: {},
    ConvertPoints: {"points": POINTS, "from_unit": "px"},
    SnapPoints: {"points": POINTS},
    DetectSegments: {"min_length": 0.75},
    MergeSegments: {},
    JoinEndpoints: {},
}
"""What each toolbox action cannot be made without."""

OPTIONAL: dict[type, dict[str, Any]] = {
    CropRegion: {"scale": 3.0},
    OverlayGrid: {"region": REGION, "scale": 2.0},
    OverlayGeometry: {
        "walls": WALLS,
        "portals": PORTALS,
        "lights": LIGHTS,
        "include_committed": True,
        "region": REGION,
        "scale": 2.5,
    },
    ConvertPoints: {},
    SnapPoints: {"targets": ["intersection", "centre"], "tolerance": 0.5},
    DetectSegments: {"region": REGION, "max_candidates": 40},
    MergeSegments: {
        "walls": WALLS,
        "portals": PORTALS,
        "gap_tolerance": 0.2,
        "offset_tolerance": 0.1,
        "angle_tolerance_deg": 3.0,
    },
    JoinEndpoints: {"walls": WALLS, "portals": PORTALS, "tolerance": 0.2},
}
"""Each field the model may leave out, with a value for when it does not."""


def supplied(state: str = "closed") -> Supplied:
    return Supplied(
        working_image_id=IMAGE,
        cell_size_px=70,
        light=LightDefaults(range=6.0, color="#ffffff", intensity=1.0),
        portal=PortalDefaults(state=state),  # type: ignore[arg-type]
    )


def committed(filled: bool) -> CommittedItems:
    items = CommittedItems()
    if filled:
        commit_walls(items, [Wall("cw", (0.0, 1.0), (4.0, 1.0))], 10, 6, 100)
        commit_portals(items, [Portal("cp", (4.0, 1.0), (5.0, 1.0))], 10, 6, 100)
        commit_lights(items, [LightSource("cl", (2.5, 2.5))], 10, 6, 100)
    return items


def offered_calls() -> Iterator[ToolboxCall]:
    """One call for every way an offered action can be filled in."""
    for shape in TOOLBOX_ACTIONS:
        optional = OPTIONAL[shape]
        for size in range(len(optional) + 1):
            for chosen in itertools.combinations(optional, size):
                fields = REQUIRED[shape] | {name: optional[name] for name in chosen}
                action = shape(note=NOTE, **fields)
                for filled in (False, True):
                    made = call_for(action, supplied(), committed(filled))
                    assert isinstance(made, ToolboxCall), made
                    yield made
    yield call_for(  # type: ignore[misc]
        ConvertPoints(note=NOTE, points=POINTS, from_unit="grid"), supplied(), committed(False)
    )


def service_calls() -> Iterator[ToolboxCall]:
    """The three calls the service makes itself, in every form."""
    yield propose_grids_call(IMAGE)
    for state in ("closed", "open"):
        for filled in (False, True):
            yield assemble_uvtt_call(supplied(state), committed(filled))
    yield validate_uvtt_call("doc-0123456789abcdef")


def validator(tool: str) -> Draft202012Validator:
    schema = json.loads((SCHEMAS / f"{tool}.input.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def problems(made: ToolboxCall) -> list[str]:
    return [
        f"{made.tool}: {'/'.join(map(str, error.absolute_path))}: {error.message}"
        for error in cast(Any, validator(made.tool)).iter_errors(made.arguments)
    ]


OFFERED = list(offered_calls())
SERVICE = list(service_calls())


def test_inputs_are_built_for_all_eight_offered_tools_and_the_services_three() -> None:
    eight = {name for name in OFFERED_ACTIONS if not name.startswith(("commit_", "end_", "fin"))}

    assert {made.tool for made in OFFERED} == eight
    assert len(eight) == 8
    assert {made.tool for made in SERVICE} == {"propose_grids", "assemble_uvtt", "validate_uvtt"}
    assert not {made.tool for made in OFFERED} & set(NOT_OFFERED_TOOLS)
    for tool in {made.tool for made in OFFERED + SERVICE}:
        assert (SCHEMAS / f"{tool}.input.json").is_file(), tool


def test_every_way_of_filling_in_an_action_is_covered() -> None:
    """Two to the number of optional fields, with and without committed items."""
    expected = sum(2 * 2 ** len(OPTIONAL[shape]) for shape in TOOLBOX_ACTIONS) + 1

    assert len(OFFERED) == expected == 2 * (2 + 4 + 64 + 1 + 4 + 4 + 32 + 8) + 1
    for shape in TOOLBOX_ACTIONS:
        fields = set(shape.model_fields) - {"note", "name"}
        assert fields == set(REQUIRED[shape]) | set(OPTIONAL[shape]), shape.__name__


@pytest.mark.parametrize("made", OFFERED, ids=lambda made: made.tool)
def test_every_input_of_an_offered_tool_fits_the_toolboxs_schema(made: ToolboxCall) -> None:
    assert problems(made) == []


@pytest.mark.parametrize("made", SERVICE, ids=lambda made: made.tool)
def test_every_input_the_service_sends_itself_fits_the_toolboxs_schema(made: ToolboxCall) -> None:
    assert problems(made) == []


def test_every_input_is_plain_json() -> None:
    for made in OFFERED + SERVICE:
        assert json.loads(json.dumps(made.arguments)) == made.arguments


@pytest.mark.parametrize(
    ("tool", "change"),
    [
        ("snap_points", {"grid": {"cell_size_px": 70}}),
        ("crop_region", {"image_id": "tavern.png"}),
        ("overlay_geometry", {"geometry": {"portals": []}}),
        ("validate_uvtt", {"document_id": "img-0123456789abcdef"}),
    ],
)
def test_the_schemas_do_refuse_what_the_toolbox_would(tool: str, change: dict[str, Any]) -> None:
    """The check above is not vacuous: an input the contract forbids is found."""
    made = next(made for made in OFFERED + SERVICE if made.tool == tool)

    assert problems(ToolboxCall(tool, {**made.arguments, **change})) != []
