"""A model's action as a call to the toolbox, and the toolbox's answer as what the model reads
(task T018; plan.md "Actions"; contracts/model-actions.md; FR-024, FR-032, FR-056).

The backend supplies the working image and the confirmed grid on every call, turns regions
from cells into pixels, says "door" to the toolbox and "portal" to the model, and gives each
light source its range. The model can name neither a stored file nor a grid.
"""

import json
from typing import Any

import pytest

from tracer.agent import toolbox_actions
from tracer.agent.actions import (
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
    result_for,
    validate_uvtt_call,
)
from tracer.config import LightDefaults, PortalDefaults
from tracer.toolbox import ToolFailed, ToolSucceeded
from tracer.trace.committed import CommittedItems, LightSource, Portal, Wall

IMAGE = "img-0123456789abcdef"
OTHER_IMAGE = "img-fedcba9876543210"
GRID = {
    "cell_size_px": 70,
    "origin_px": {"x_px": 0, "y_px": 0},
    "source": "given",
    "confirmed": True,
}
SUPPLIED = Supplied(
    working_image_id=IMAGE,
    cell_size_px=70,
    light=LightDefaults(range=6.0, color="#ffeedd", intensity=2.0),
    portal=PortalDefaults(state="open"),
)
NOTE = "Looking."
WALL = Segment(id="w1", a=Point(x=0.0, y=0.0), b=Point(x=2.0, y=0.0))
PORTAL = Segment(id="p1", a=Point(x=2.0, y=0.0), b=Point(x=3.0, y=0.0))
LIGHT = Light(id="l1", position=Point(x=1.5, y=1.5))


def nothing_committed() -> CommittedItems:
    return CommittedItems()


def some_committed() -> CommittedItems:
    committed = CommittedItems()
    commit_walls(committed, [Wall("cw", (0.0, 1.0), (4.0, 1.0))], 10, 6, 100)
    commit_portals(committed, [Portal("cp", (4.0, 1.0), (5.0, 1.0))], 10, 6, 100)
    commit_lights(committed, [LightSource("cl", (2.0, 2.0))], 10, 6, 100)
    return committed


def call(action: Any, committed: CommittedItems | None = None) -> ToolboxCall:
    made = call_for(action, SUPPLIED, committed or nothing_committed())
    assert isinstance(made, ToolboxCall), made
    return made


# --- which actions are the toolbox's ----------------------------------------------------------


def test_eight_of_the_offered_actions_are_calls_to_the_toolbox() -> None:
    names = [shape.model_fields["name"].default for shape in TOOLBOX_ACTIONS]

    assert names == [
        "crop_region",
        "overlay_grid",
        "overlay_geometry",
        "convert_points",
        "snap_points",
        "detect_segments",
        "merge_segments",
        "join_endpoints",
    ]
    assert set(OFFERED_ACTIONS) - set(names) == {
        "commit_walls",
        "commit_portals",
        "commit_lights",
        "end_phase",
        "finish",
    }


def test_a_call_names_the_tool_of_the_actions_name() -> None:
    assert call(OverlayGrid(note=NOTE)).tool == "overlay_grid"
    assert call(SnapPoints(note=NOTE, points=[Point(x=1.1, y=2.0)])).tool == "snap_points"


def test_the_note_never_reaches_the_toolbox() -> None:
    for action in (
        OverlayGrid(note=NOTE),
        ConvertPoints(note=NOTE, points=[Point(x=1.0, y=1.0)], from_unit="grid"),
        MergeSegments(note=NOTE, walls=[WALL]),
    ):
        assert NOTE not in json.dumps(call(action).arguments)


# --- the image and the grid are supplied ------------------------------------------------------


def test_the_working_image_is_supplied_where_the_tool_takes_an_image() -> None:
    for action in (
        CropRegion(note=NOTE, region=Region(x=0.0, y=0.0, width=1.0, height=1.0)),
        OverlayGrid(note=NOTE),
        OverlayGeometry(note=NOTE, walls=[WALL]),
        DetectSegments(note=NOTE, min_length=0.5),
    ):
        assert call(action).arguments["image_id"] == IMAGE


def test_the_confirmed_grid_is_supplied_where_the_tool_takes_a_grid() -> None:
    for action in (
        OverlayGrid(note=NOTE),
        OverlayGeometry(note=NOTE, walls=[WALL]),
        ConvertPoints(note=NOTE, points=[Point(x=1.0, y=1.0)], from_unit="px"),
        DetectSegments(note=NOTE, min_length=0.5),
    ):
        assert call(action).arguments["grid"] == GRID


def test_a_tool_that_takes_no_image_and_no_grid_is_given_none() -> None:
    assert call(
        CropRegion(note=NOTE, region=Region(x=0.0, y=0.0, width=1.0, height=1.0))
    ).arguments.keys() == {"image_id", "region"}
    for action in (
        SnapPoints(note=NOTE, points=[Point(x=1.0, y=1.0)]),
        MergeSegments(note=NOTE, walls=[WALL]),
        JoinEndpoints(note=NOTE, walls=[WALL]),
    ):
        assert not {"image_id", "grid"} & call(action).arguments.keys()


@pytest.mark.parametrize("field", ["image_id", "grid", "document_id", "working_image_id"])
def test_the_model_cannot_name_a_stored_file_or_state_a_grid(field: str) -> None:
    """The shapes refuse the field, so no action that reaches ``call_for`` can hold one."""
    for name, shape in OFFERED_ACTIONS.items():
        assert field not in shape.model_fields, name
        with pytest.raises(ValueError, match=field):
            shape.model_validate({"note": NOTE, field: OTHER_IMAGE})


def test_only_the_supplied_image_ever_appears_in_a_call() -> None:
    """An item may be named like a file; it stays an item's name and is never the image."""
    sly = Segment(id=OTHER_IMAGE, a=Point(x=0.0, y=0.0), b=Point(x=1.0, y=0.0))

    arguments = call(OverlayGeometry(note=NOTE, walls=[sly])).arguments

    assert arguments["image_id"] == IMAGE
    assert arguments["geometry"]["walls"][0]["id"] == OTHER_IMAGE


# --- cells to pixels ----------------------------------------------------------------------------


def test_a_region_in_cells_becomes_pixels_of_the_working_image() -> None:
    region = Region(x=12.0, y=4.5, width=8.0, height=6.25)

    expected = {"x_px": 840.0, "y_px": 315.0, "width_px": 560.0, "height_px": 437.5}
    for action in (
        CropRegion(note=NOTE, region=region),
        OverlayGrid(note=NOTE, region=region),
        OverlayGeometry(note=NOTE, region=region),
        DetectSegments(note=NOTE, region=region, min_length=1.0),
    ):
        assert call(action).arguments["region"] == expected


def test_a_region_left_out_is_left_out_so_the_tool_takes_the_whole_map() -> None:
    for action in (
        OverlayGrid(note=NOTE),
        OverlayGeometry(note=NOTE),
        DetectSegments(note=NOTE, min_length=1.0),
    ):
        assert "region" not in call(action).arguments


def test_what_the_model_leaves_out_is_left_to_the_toolboxs_defaults() -> None:
    assert call(SnapPoints(note=NOTE, points=[Point(x=1.0, y=1.0)])).arguments == {
        "points": [{"x": 1.0, "y": 1.0}]
    }
    assert call(MergeSegments(note=NOTE)).arguments == {
        "geometry": {"walls": [], "doors": [], "lights": []}
    }


def test_what_the_model_gives_is_passed_on() -> None:
    assert (
        call(
            CropRegion(note=NOTE, region=Region(x=0.0, y=0.0, width=1.0, height=1.0), scale=4.0)
        ).arguments["scale"]
        == 4.0
    )
    assert call(
        SnapPoints(note=NOTE, points=[Point(x=1.0, y=1.0)], targets=["edge"], tolerance=0.5)
    ).arguments == {"points": [{"x": 1.0, "y": 1.0}], "targets": ["edge"], "tolerance": 0.5}
    assert call(DetectSegments(note=NOTE, min_length=1.5, max_candidates=20)).arguments | {
        "image_id": 0,
        "grid": 0,
    } == {
        "image_id": 0,
        "grid": 0,
        "min_length": 1.5,
        "max_candidates": 20,
    }
    assert call(
        MergeSegments(
            note=NOTE,
            walls=[WALL],
            gap_tolerance=0.2,
            offset_tolerance=0.1,
            angle_tolerance_deg=3.0,
        )
    ).arguments | {"geometry": 0} == {
        "geometry": 0,
        "gap_tolerance": 0.2,
        "offset_tolerance": 0.1,
        "angle_tolerance_deg": 3.0,
    }
    assert call(JoinEndpoints(note=NOTE, walls=[WALL], tolerance=0.3)).arguments["tolerance"] == 0.3


def test_points_to_convert_are_sent_as_bare_pairs_with_their_unit() -> None:
    arguments = call(
        ConvertPoints(
            note=NOTE, points=[Point(x=140.0, y=70.0), Point(x=1.0, y=2.0)], from_unit="px"
        )
    ).arguments

    assert arguments == {"grid": GRID, "from_unit": "px", "points": [[140.0, 70.0], [1.0, 2.0]]}


# --- door and portal ----------------------------------------------------------------------------


def test_portals_are_sent_to_the_toolbox_as_doors() -> None:
    for action in (
        OverlayGeometry(note=NOTE, walls=[WALL], portals=[PORTAL]),
        MergeSegments(note=NOTE, walls=[WALL], portals=[PORTAL]),
        JoinEndpoints(note=NOTE, walls=[WALL], portals=[PORTAL]),
    ):
        geometry = call(action).arguments["geometry"]
        assert "portals" not in geometry
        assert geometry["doors"] == [
            {"id": "p1", "a": {"x": 2.0, "y": 0.0}, "b": {"x": 3.0, "y": 0.0}}
        ]
        assert geometry["walls"] == [
            {"id": "w1", "a": {"x": 0.0, "y": 0.0}, "b": {"x": 2.0, "y": 0.0}}
        ]


def test_an_item_named_portal_keeps_its_name() -> None:
    named = Segment(id="portal", a=Point(x=0.0, y=0.0), b=Point(x=1.0, y=0.0))

    geometry = call(MergeSegments(note=NOTE, portals=[named])).arguments["geometry"]

    assert geometry["doors"][0]["id"] == "portal"


# --- a light source's range ---------------------------------------------------------------------


def test_a_light_source_in_a_preview_gets_the_configured_range() -> None:
    geometry = call(OverlayGeometry(note=NOTE, lights=[LIGHT])).arguments["geometry"]

    assert geometry["lights"] == [{"id": "l1", "position": {"x": 1.5, "y": 1.5}, "range": 6.0}]


def test_the_committed_items_are_drawn_too_when_asked_for() -> None:
    action = OverlayGeometry(
        note=NOTE, walls=[WALL], portals=[PORTAL], lights=[LIGHT], include_committed=True
    )

    geometry = call(action, some_committed()).arguments["geometry"]

    assert [item["id"] for item in geometry["walls"]] == ["cw", "w1"]
    assert [item["id"] for item in geometry["doors"]] == ["cp", "p1"]
    assert [item["id"] for item in geometry["lights"]] == ["cl", "l1"]
    assert geometry["lights"][0] == {"id": "cl", "position": {"x": 2.0, "y": 2.0}, "range": 6.0}


def test_the_committed_items_are_not_drawn_unless_asked_for() -> None:
    geometry = call(OverlayGeometry(note=NOTE, walls=[WALL]), some_committed()).arguments[
        "geometry"
    ]

    assert [item["id"] for item in geometry["walls"]] == ["w1"]
    assert geometry["doors"] == [] and geometry["lights"] == []


def test_a_draft_named_like_a_committed_item_is_refused_before_the_toolbox_is_called() -> None:
    """The toolbox would refuse the two as one identifier used twice, without saying that one
    of them is committed; the model is told what it can do about it."""
    clash = Segment(id="cw", a=Point(x=0.0, y=0.0), b=Point(x=1.0, y=0.0))
    action = OverlayGeometry(note=NOTE, walls=[WALL, clash], include_committed=True)

    refused = call_for(action, SUPPLIED, some_committed())

    assert isinstance(refused, ToolFailed)
    assert refused.code == "duplicate_id"
    assert refused.field == "walls[1].id"
    assert "'cw'" in refused.message and "committed" in refused.message
    assert refused.accepted is not None and "include_committed" in refused.accepted


def test_the_same_name_is_no_clash_when_the_committed_items_are_not_drawn() -> None:
    clash = Segment(id="cw", a=Point(x=0.0, y=0.0), b=Point(x=1.0, y=0.0))

    assert isinstance(
        call_for(OverlayGeometry(note=NOTE, walls=[clash]), SUPPLIED, some_committed()), ToolboxCall
    )


# --- the three calls the service makes itself ---------------------------------------------------


def test_the_grid_measurement_is_asked_for_an_image() -> None:
    assert propose_grids_call(OTHER_IMAGE) == ToolboxCall(
        "propose_grids", {"image_id": OTHER_IMAGE}
    )


def test_the_export_is_assembled_from_the_committed_items_and_the_configuration() -> None:
    made = assemble_uvtt_call(SUPPLIED, some_committed())

    assert made.tool == "assemble_uvtt"
    assert made.arguments == {
        "image_id": IMAGE,
        "grid": GRID,
        "geometry": {
            "walls": [{"id": "cw", "a": {"x": 0.0, "y": 1.0}, "b": {"x": 4.0, "y": 1.0}}],
            "doors": [
                {"id": "cp", "a": {"x": 4.0, "y": 1.0}, "b": {"x": 5.0, "y": 1.0}, "state": "open"}
            ],
            "lights": [
                {
                    "id": "cl",
                    "position": {"x": 2.0, "y": 2.0},
                    "range": 6.0,
                    "color": "#ffeedd",
                    "intensity": 2.0,
                }
            ],
        },
    }


def test_the_export_never_asks_for_an_unconfirmed_grid() -> None:
    arguments = assemble_uvtt_call(SUPPLIED, some_committed()).arguments

    assert "allow_unconfirmed_grid" not in arguments
    assert arguments["grid"]["confirmed"] is True


def test_a_document_is_validated_by_its_identifier() -> None:
    assert validate_uvtt_call("doc-0123456789abcdef") == ToolboxCall(
        "validate_uvtt", {"document_id": "doc-0123456789abcdef"}
    )


@pytest.mark.parametrize("bad", ["", "img-123", "doc-0123456789abcdef", "IMG-0123456789ABCDEF"])
def test_an_identifier_that_is_not_an_images_is_a_fault_of_the_caller(bad: str) -> None:
    with pytest.raises(ValueError, match="image"):
        propose_grids_call(bad)
    with pytest.raises(ValueError, match="image"):
        Supplied(bad, 70, SUPPLIED.light, SUPPLIED.portal)
    with pytest.raises(ValueError, match="document"):
        validate_uvtt_call("img-0123456789abcdef")


def test_a_cell_size_below_one_pixel_is_a_fault_of_the_caller() -> None:
    with pytest.raises(ValueError, match="cell_size_px"):
        Supplied(IMAGE, 0, SUPPLIED.light, SUPPLIED.portal)


# --- the answer, as the model reads it ----------------------------------------------------------

PICTURE = {
    "image_id": OTHER_IMAGE,
    "width_px": 560,
    "height_px": 420,
    "region": {"x_px": 840, "y_px": 280, "width_px": 560, "height_px": 420},
    "scale": 1.0,
}
RANGE = (
    "This picture shows columns 12.00 to 20.00 and rows 4.00 to 10.00 (8.00 by 6.00 cells). "
    "Its left edge is x = 12.00, its right edge x = 20.00, its top edge y = 4.00, its bottom "
    "edge y = 10.00."
)
CROP = CropRegion(note=NOTE, region=Region(x=12.0, y=4.0, width=8.0, height=6.0))


def test_a_picture_comes_with_the_range_of_cells_the_tool_reported() -> None:
    result = result_for(CROP, ToolSucceeded(PICTURE), SUPPLIED)

    assert result.succeeded
    assert result.text == RANGE
    assert result.image_id == OTHER_IMAGE
    assert result.summary == "Returned a picture, 560 by 420 pixels."


def test_the_model_is_never_told_a_stored_files_identifier() -> None:
    outcomes: list[tuple[Any, ToolSucceeded | ToolFailed]] = [
        (CROP, ToolSucceeded(PICTURE)),
        (OverlayGrid(note=NOTE), ToolSucceeded(PICTURE | {"lines_drawn": 14})),
        (
            CROP,
            ToolFailed(
                "image_not_found",
                "image_id",
                f"no image has the identifier '{IMAGE}'",
                None,
                "Use an identifier returned by a tool or by the upload",
            ),
        ),
    ]
    for action, outcome in outcomes:
        result = result_for(action, outcome, SUPPLIED)
        assert "img-" not in result.text and "img-" not in result.summary


def test_an_overlay_of_the_grid_says_how_many_lines_were_drawn() -> None:
    result = result_for(
        OverlayGrid(note=NOTE), ToolSucceeded(PICTURE | {"lines_drawn": 14}), SUPPLIED
    )

    assert result.text == RANGE + " 14 grid lines are drawn."
    assert result.image_id == OTHER_IMAGE


def test_an_overlay_of_geometry_names_the_colours_and_the_items_drawn_saying_portal() -> None:
    output = PICTURE | {
        "legend": {"walls": "red", "doors": "blue", "lights": "yellow"},
        "drawn_ids": ["w1", "p1"],
    }

    result = result_for(OverlayGeometry(note=NOTE, walls=[WALL]), ToolSucceeded(output), SUPPLIED)

    assert result.text == (
        RANGE + " Walls are drawn in red, portals in blue, light sources in yellow. "
        "Items drawn: w1, p1."
    )
    assert "door" not in result.text.lower()


def test_an_overlay_with_nothing_inside_says_so() -> None:
    output: dict[str, Any] = PICTURE | {
        "legend": {"walls": "red", "doors": "blue", "lights": "yellow"},
        "drawn_ids": [],
    }

    result = result_for(OverlayGeometry(note=NOTE), ToolSucceeded(output), SUPPLIED)

    assert result.text.endswith("No item lies inside this picture.")


def test_converted_points_come_back_as_positions_with_their_unit() -> None:
    action = ConvertPoints(note=NOTE, points=[Point(x=140.0, y=70.0)], from_unit="px")

    result = result_for(action, ToolSucceeded({"unit": "grid", "points": [[2.0, 1.0]]}), SUPPLIED)

    assert json.loads(result.text) == {"unit": "grid", "points": [{"x": 2.0, "y": 1.0}]}
    assert result.image_id is None
    assert result.summary == "Converted 1 point to grid cells."


def test_merged_geometry_comes_back_saying_portal_and_without_what_the_model_cannot_say() -> None:
    output = {
        "geometry": {
            "unit": "grid",
            "walls": [{"id": "w1", "a": {"x": 0, "y": 0}, "b": {"x": 4, "y": 0}}],
            "doors": [
                {"id": "p1", "a": {"x": 4, "y": 0}, "b": {"x": 5, "y": 0}, "state": "closed"}
            ],
            "lights": [],
        },
        "provenance": {
            "derived": [
                {"id": "w1", "kind": "wall", "sources": ["w1", "w2"], "change": "merged"},
                {"id": "p1", "kind": "door", "sources": ["p1"], "change": "unchanged"},
            ],
            "removed": [{"id": "w2", "kind": "wall", "reason": "merged_into", "into": "w1"}],
        },
    }

    result = result_for(MergeSegments(note=NOTE, walls=[WALL]), ToolSucceeded(output), SUPPLIED)

    assert json.loads(result.text) == {
        "walls": [{"id": "w1", "a": {"x": 0, "y": 0}, "b": {"x": 4, "y": 0}}],
        "portals": [{"id": "p1", "a": {"x": 4, "y": 0}, "b": {"x": 5, "y": 0}}],
        "provenance": {
            "derived": [
                {"id": "w1", "kind": "wall", "sources": ["w1", "w2"], "change": "merged"},
                {"id": "p1", "kind": "portal", "sources": ["p1"], "change": "unchanged"},
            ],
            "removed": [{"id": "w2", "kind": "wall", "reason": "merged_into", "into": "w1"}],
        },
    }
    assert "door" not in result.text and "state" not in result.text


def test_snapped_points_and_candidates_come_back_whole() -> None:
    snapped = {
        "unit": "grid",
        "results": [
            {
                "snapped": True,
                "point": {"x": 1.0, "y": 2.0},
                "target": "intersection",
                "distance": 0.1,
            }
        ],
    }
    found = {
        "unit": "grid",
        "candidates": [{"id": "c1", "a": {"x": 0, "y": 0}, "b": {"x": 3, "y": 0}, "strength": 0.9}],
        "chains": [],
        "truncated": False,
        "total_found": 1,
    }

    snap = result_for(
        SnapPoints(note=NOTE, points=[Point(x=1.1, y=2.0)]), ToolSucceeded(snapped), SUPPLIED
    )
    detect = result_for(DetectSegments(note=NOTE, min_length=1.0), ToolSucceeded(found), SUPPLIED)

    assert json.loads(snap.text) == {"results": snapped["results"]}
    assert json.loads(detect.text) == {key: found[key] for key in found if key != "unit"}
    assert snap.summary == "1 of 1 point snapped; the largest move was 0.1 cells."


def test_a_tools_own_error_tells_the_model_what_was_wrong_and_what_is_accepted() -> None:
    failed = ToolFailed(
        code="invalid_input",
        field="geometry.doors[0].a",
        message="doors[0] has both ends at one point",
        accepted="a door with two different ends",
        remedy="Correct the named field",
    )

    result = result_for(MergeSegments(note=NOTE, portals=[PORTAL]), failed, SUPPLIED)

    assert not result.succeeded
    assert result.image_id is None
    assert result.text == (
        "portals[0] has both ends at one point Accepted: a portal with two different ends"
    )
    assert result.summary == result.text


def test_every_toolbox_action_has_a_call_and_an_answer() -> None:
    """A new action that is a toolbox call must be given both, or this fails."""
    assert (
        set(toolbox_actions.TOOLBOX_ACTIONS)
        == set(toolbox_actions.CALLS)
        == set(toolbox_actions.ANSWERS)
    )
