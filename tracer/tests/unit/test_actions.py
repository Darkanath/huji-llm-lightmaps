# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""Tests of the action shapes, the door/portal terms and the summaries (task T015).

Defined by contracts/model-actions.md, data-model.md sections 5 and 7, FR-025, FR-032, FR-036,
FR-037 and FR-039. The two limits (`max_note_chars`, `max_reasoning_chars`) are passed in, never
read from a file or fixed here.
"""

import copy
import json
import re
from typing import Any

import jsonschema
import pytest

from tracer.agent.actions import (
    NOT_OFFERED_TOOLS,
    OFFERED_ACTIONS,
    Action,
    ToolRequest,
    Unusable,
    Usable,
    offered_tools,
    parse_answer,
)
from tracer.agent.summaries import (
    shorten,
    summarise_not_carried_out,
    summarise_outcome,
    summarise_request,
)
from tracer.agent.terms import to_toolbox_terms, to_user_terms

NOTE = "Looking at the north wall."
REGION = {"x": 1.5, "y": 2, "width": 8, "height": 6}
WALL = {"id": "w-1", "a": {"x": 0, "y": 0}, "b": {"x": 4.5, "y": 0}}
PORTAL = {"id": "p:1", "a": {"x": 4, "y": 0}, "b": {"x": 5, "y": 0}}
LIGHT = {"id": "l.1", "position": {"x": 2, "y": 2.5}}

# One valid argument set for each of the 13 offered actions.
VALID: dict[str, dict[str, Any]] = {
    "crop_region": {"region": REGION, "scale": 2},
    "overlay_grid": {"region": REGION, "scale": 3},
    "overlay_geometry": {
        "walls": [WALL],
        "portals": [PORTAL],
        "lights": [LIGHT],
        "include_committed": True,
        "region": REGION,
        "scale": 2,
    },
    "convert_points": {"points": [{"x": 10, "y": 20}], "from_unit": "px"},
    "snap_points": {
        "points": [{"x": 1.1, "y": 2.2}],
        "targets": ["intersection", "edge"],
        "tolerance": 0.3,
    },
    "detect_segments": {"region": REGION, "min_length": 0.5, "max_candidates": 40},
    "merge_segments": {
        "walls": [WALL],
        "portals": [PORTAL],
        "gap_tolerance": 0.1,
        "offset_tolerance": 0.05,
        "angle_tolerance_deg": 2,
    },
    "join_endpoints": {"walls": [WALL], "portals": [PORTAL], "tolerance": 0.1},
    "commit_walls": {"walls": [WALL]},
    "commit_portals": {"portals": [PORTAL]},
    "commit_lights": {"lights": [LIGHT]},
    "end_phase": {},
    "finish": {},
}


def request(name: str, arguments: dict[str, Any] | None = None, call_id: str = "c1") -> ToolRequest:
    """A tool request carrying the note, as the model would give it."""
    args = copy.deepcopy(VALID[name] if arguments is None else arguments)
    return ToolRequest(id=call_id, name=name, arguments=args)


def with_note(name: str, **changes: Any) -> ToolRequest:
    """A valid request of ``name`` with the given argument changes and a note."""
    args = {**copy.deepcopy(VALID[name]), "note": NOTE, **changes}
    return ToolRequest(id="c1", name=name, arguments=args)


def unusable(*requests: ToolRequest, limit: int = 4) -> Unusable:
    result = parse_answer(list(requests), limit)
    assert isinstance(result, Unusable), result
    return result


def usable(*requests: ToolRequest, limit: int = 4) -> Usable[Action]:
    result = parse_answer(list(requests), limit)
    assert isinstance(result, Usable), result
    return result


# --- the shapes ---------------------------------------------------------------------------


def test_the_offered_actions_are_exactly_the_thirteen() -> None:
    assert set(VALID) == set(OFFERED_ACTIONS)
    assert len(OFFERED_ACTIONS) == 13


@pytest.mark.parametrize("name", sorted(VALID))
def test_each_shape_accepts_a_valid_argument_set(name: str) -> None:
    result = usable(with_note(name))
    assert result.actions[0].action.name == name
    assert result.actions[0].action.note == NOTE


@pytest.mark.parametrize("name", sorted(VALID))
def test_each_shape_requires_a_note(name: str) -> None:
    result = unusable(request(name))
    assert "note" in result.reasons[0].problem


@pytest.mark.parametrize("blank", ["", "   ", "\n\t "])
@pytest.mark.parametrize("name", sorted(VALID))
def test_each_shape_refuses_a_blank_note(name: str, blank: str) -> None:
    result = unusable(with_note(name, note=blank))
    assert "note" in result.reasons[0].problem


@pytest.mark.parametrize("name", sorted(VALID))
def test_each_shape_refuses_a_note_that_is_not_text(name: str) -> None:
    unusable(with_note(name, note=5))


@pytest.mark.parametrize("name", sorted(VALID))
def test_each_shape_refuses_an_extra_field(name: str) -> None:
    result = unusable(with_note(name, surprise=1))
    assert "surprise" in result.reasons[0].problem


@pytest.mark.parametrize("name", sorted(VALID))
@pytest.mark.parametrize("field", ["grid", "image_id", "state", "range", "confirmed", "name"])
def test_the_model_cannot_state_what_the_backend_supplies(name: str, field: str) -> None:
    args = {**copy.deepcopy(VALID[name]), "note": NOTE, field: "x"}
    result = unusable(ToolRequest(id="c1", name=name, arguments=args))
    assert field in result.reasons[0].problem


def test_a_light_cannot_carry_a_range() -> None:
    light = {**LIGHT, "range": 5}
    unusable(with_note("commit_lights", lights=[light]))


def test_a_portal_cannot_carry_a_state() -> None:
    portal = {**PORTAL, "state": "open"}
    unusable(with_note("commit_portals", portals=[portal]))


@pytest.mark.parametrize(
    ("name", "change"),
    [
        ("crop_region", {"region": {**REGION, "width": 0}}),
        ("crop_region", {"region": {**REGION, "width": -1}}),
        ("crop_region", {"region": {**REGION, "height": 0}}),
        ("crop_region", {"region": {**REGION, "height": -2}}),
        ("crop_region", {"region": {**REGION, "x": -0.5}}),
        ("crop_region", {"region": {**REGION, "y": -0.5}}),
        ("crop_region", {"scale": 0}),
        ("crop_region", {"scale": -1}),
        ("overlay_grid", {"region": {**REGION, "width": 0}}),
        ("overlay_grid", {"scale": 0}),
        ("overlay_geometry", {"scale": -3}),
        ("overlay_geometry", {"region": {**REGION, "height": 0}}),
        ("snap_points", {"tolerance": 0}),
        ("snap_points", {"tolerance": -0.1}),
        ("detect_segments", {"min_length": 0}),
        ("detect_segments", {"min_length": -1}),
        ("detect_segments", {"max_candidates": 0}),
        ("merge_segments", {"gap_tolerance": 0}),
        ("merge_segments", {"offset_tolerance": -1}),
        ("merge_segments", {"angle_tolerance_deg": 0}),
        ("join_endpoints", {"tolerance": 0}),
        ("join_endpoints", {"tolerance": -0.2}),
    ],
)
def test_sizes_and_tolerances_must_be_positive(name: str, change: dict[str, Any]) -> None:
    unusable(with_note(name, **change))


@pytest.mark.parametrize(
    ("name", "change"),
    [
        ("crop_region", {"region": {"x": 0, "y": 0, "width": 1}}),
        ("crop_region", {"region": "everything"}),
        ("crop_region", {"region": {**REGION, "x": "1"}}),
        ("crop_region", {"scale": "2"}),
        ("crop_region", {"scale": True}),
        ("crop_region", {"scale": float("nan")}),
        ("overlay_geometry", {"include_committed": "yes"}),
        ("overlay_geometry", {"walls": WALL}),
        ("overlay_geometry", {"lights": [PORTAL]}),
        ("convert_points", {"from_unit": "inches"}),
        ("convert_points", {"points": []}),
        ("convert_points", {"points": [[1, 2]]}),
        ("convert_points", {"points": [{"x": 1}]}),
        ("snap_points", {"targets": ["corner"]}),
        ("snap_points", {"targets": []}),
        ("snap_points", {"points": []}),
        ("detect_segments", {"max_candidates": 2.5}),
        ("detect_segments", {"max_candidates": True}),
        ("commit_walls", {"walls": "w1"}),
        ("commit_walls", {"walls": [{"id": "w", "a": {"x": 0, "y": 0}}]}),
        ("commit_walls", {"walls": [{**WALL, "a": {"x": "0", "y": 0}}]}),
        ("commit_portals", {"portals": [WALL | {"extra": 1}]}),
        ("commit_lights", {"lights": [{"id": "l"}]}),
    ],
)
def test_a_wrong_type_or_missing_part_makes_the_answer_unusable(
    name: str, change: dict[str, Any]
) -> None:
    unusable(with_note(name, **change))


@pytest.mark.parametrize(
    "missing",
    [
        ("crop_region", "region"),
        ("convert_points", "points"),
        ("convert_points", "from_unit"),
        ("snap_points", "points"),
        ("detect_segments", "min_length"),
        ("commit_walls", "walls"),
        ("commit_portals", "portals"),
        ("commit_lights", "lights"),
    ],
)
def test_a_required_argument_cannot_be_left_out(missing: tuple[str, str]) -> None:
    name, field = missing
    args = {**copy.deepcopy(VALID[name]), "note": NOTE}
    del args[field]
    result = unusable(ToolRequest(id="c1", name=name, arguments=args))
    assert field in result.reasons[0].problem


@pytest.mark.parametrize("name", ["crop_region", "overlay_grid", "overlay_geometry"])
def test_optional_parts_may_be_left_out(name: str) -> None:
    args: dict[str, Any] = {"note": NOTE}
    if name == "crop_region":
        args["region"] = REGION
    result = usable(ToolRequest(id="c1", name=name, arguments=args))
    assert result.actions[0].action.name == name


@pytest.mark.parametrize("bad_id", ["", "a b", "a/b", "x" * 65, "w\n", "é", "w;1", "<script>"])
def test_an_identifier_must_fit_the_pattern(bad_id: str) -> None:
    result = unusable(with_note("commit_walls", walls=[{**WALL, "id": bad_id}]))
    assert "id" in result.reasons[0].problem


@pytest.mark.parametrize("good_id", ["a", "x" * 64, "A_b.c:d-9"])
def test_an_identifier_of_the_allowed_kind_is_accepted(good_id: str) -> None:
    usable(with_note("commit_walls", walls=[{**WALL, "id": good_id}]))


def test_the_shape_keeps_fractional_coordinates_exactly() -> None:
    wall = {"id": "w", "a": {"x": 0.125, "y": 3}, "b": {"x": 7.3333, "y": 3}}
    action = usable(with_note("commit_walls", walls=[wall])).actions[0].action
    assert action.model_dump(mode="json")["walls"][0] == wall  # type: ignore[attr-defined]


def test_an_integer_is_accepted_where_a_number_is_asked() -> None:
    usable(with_note("snap_points", points=[{"x": 1, "y": 2}], tolerance=1))


# --- the answer ---------------------------------------------------------------------------


def test_an_answer_with_no_request_is_unusable() -> None:
    result = parse_answer([], 4)
    assert isinstance(result, Unusable)
    assert "no action" in result.reasons[0].problem


def test_an_unknown_action_name_is_unusable_and_the_offered_names_are_listed() -> None:
    result = unusable(ToolRequest(id="c9", name="paint_walls", arguments={"note": NOTE}))
    reason = result.reasons[0]
    assert reason.id == "c9"
    assert "not offered" in reason.problem
    assert "crop_region" in reason.problem


@pytest.mark.parametrize("name", NOT_OFFERED_TOOLS)
def test_a_toolbox_tool_that_is_not_offered_is_unusable(name: str) -> None:
    unusable(ToolRequest(id="c1", name=name, arguments={"note": NOTE}))


def test_a_door_named_action_is_not_offered_either() -> None:
    unusable(ToolRequest(id="c1", name="commit_doors", arguments={"note": NOTE, "doors": []}))


def test_arguments_that_are_not_an_object_are_unusable() -> None:
    result = parse_answer([ToolRequest(id="c1", name="finish", arguments=["x"])], 4)  # type: ignore[arg-type]
    assert isinstance(result, Unusable)


def test_one_bad_request_makes_the_whole_answer_unusable_and_each_is_named() -> None:
    good = with_note("crop_region")
    bad_a = ToolRequest(id="c2", name="finish", arguments={})
    bad_b = ToolRequest(id="c3", name="nope", arguments={"note": NOTE})
    result = unusable(good, bad_a, bad_b)
    assert [r.id for r in result.reasons] == ["c2", "c3"]
    assert [r.position for r in result.reasons] == [2, 3]


def test_a_valid_answer_keeps_the_order_and_the_call_ids() -> None:
    first = ToolRequest(id="a", name="crop_region", arguments={"note": NOTE, "region": REGION})
    second = ToolRequest(id="b", name="finish", arguments={"note": NOTE})
    result = usable(first, second)
    assert [r.id for r in result.actions] == ["a", "b"]
    assert result.beyond == ()


def test_more_requests_than_the_limit_are_not_unusable() -> None:
    requests = [with_note("end_phase") for _ in range(3)]
    requests = [
        ToolRequest(id=f"c{i}", name=r.name, arguments=r.arguments) for i, r in enumerate(requests)
    ]
    result = usable(*requests, limit=2)
    assert [r.id for r in result.actions] == ["c0", "c1"]
    assert [r.id for r in result.beyond] == ["c2"]


def test_exactly_the_limit_leaves_nothing_beyond() -> None:
    result = usable(with_note("end_phase"), with_note("finish"), limit=2)
    assert len(result.actions) == 2
    assert result.beyond == ()


def test_a_bad_request_beyond_the_limit_still_makes_the_answer_unusable() -> None:
    unusable(with_note("end_phase"), request("finish"), limit=1)


def test_no_part_is_acted_on_when_unusable() -> None:
    result = parse_answer([with_note("finish"), request("end_phase")], 4)
    assert not isinstance(result, Usable)


def test_the_step_limit_must_be_at_least_one() -> None:
    with pytest.raises(ValueError, match="max_actions_per_step"):
        parse_answer([with_note("finish")], 0)


def test_a_reason_does_not_repeat_what_the_model_put_in_a_value() -> None:
    secret = "SENTINEL-" + "z" * 40
    result = unusable(with_note("crop_region", scale=secret))
    assert secret not in result.reasons[0].problem


# --- the tool definitions -----------------------------------------------------------------


def test_the_tool_list_is_exactly_the_offered_thirteen() -> None:
    tools = offered_tools()
    assert [t.name for t in tools] == list(OFFERED_ACTIONS)
    assert len(tools) == 13


def test_the_not_offered_tools_are_six_and_absent_from_the_list() -> None:
    assert set(NOT_OFFERED_TOOLS) == {
        "propose_grids",
        "clip_geometry",
        "translate_geometry",
        "combine_areas",
        "assemble_uvtt",
        "validate_uvtt",
    }
    assert not {t.name for t in offered_tools()} & set(NOT_OFFERED_TOOLS)


def test_each_tool_has_a_description_in_plain_words() -> None:
    for tool in offered_tools():
        assert len(tool.description) > 20, tool.name


def test_the_tool_definitions_never_say_door() -> None:
    for tool in offered_tools():
        text = json.dumps([tool.name, tool.description, tool.schema]).lower()
        assert "door" not in text, tool.name
    assert any("portal" in tool.description for tool in offered_tools())


@pytest.mark.parametrize("name", sorted(VALID))
def test_each_schema_is_valid_json_schema_and_forbids_extras(name: str) -> None:
    tool = next(t for t in offered_tools() if t.name == name)
    jsonschema.Draft202012Validator.check_schema(tool.schema)
    assert tool.schema["type"] == "object"
    assert tool.schema["additionalProperties"] is False
    assert "note" in tool.schema["required"]
    assert "name" not in tool.schema["properties"]


@pytest.mark.parametrize("name", sorted(VALID))
def test_each_schema_accepts_the_valid_arguments_and_refuses_a_missing_note(name: str) -> None:
    tool = next(t for t in offered_tools() if t.name == name)
    validator = jsonschema.Draft202012Validator(tool.schema)
    validator.validate({**VALID[name], "note": NOTE})
    assert not validator.is_valid(VALID[name])
    assert not validator.is_valid({**VALID[name], "note": NOTE, "grid": {}})


def test_no_schema_has_a_grid_or_an_image_identifier_field() -> None:
    def names(node: Any) -> set[str]:
        found: set[str] = set()
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "properties":
                    found |= set(value)
                found |= names(value)
        elif isinstance(node, list):
            for value in node:
                found |= names(value)
        return found

    for tool in offered_tools():
        assert not names(tool.schema) & {"grid", "image_id", "range", "state"}, tool.name


def test_every_nested_object_of_every_schema_forbids_extras() -> None:
    def walk(node: Any, where: str) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object":
                assert node.get("additionalProperties") is False, where
            for key, value in node.items():
                walk(value, f"{where}/{key}")
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, f"{where}/{index}")

    for tool in offered_tools():
        walk(tool.schema, tool.name)


# --- door and portal ----------------------------------------------------------------------


def test_keys_are_translated_both_ways() -> None:
    user = {"portals": [{"id": "p1", "a": {"x": 1}}], "walls": []}
    toolbox = {"doors": [{"id": "p1", "a": {"x": 1}}], "walls": []}
    assert to_toolbox_terms(user) == toolbox
    assert to_user_terms(toolbox) == user


def test_keys_are_translated_at_every_depth() -> None:
    nested = {"geometry": {"doors": [{"doors": 1}]}, "legend": {"doors": "#fff"}}
    assert to_user_terms(nested) == {
        "geometry": {"portals": [{"portals": 1}]},
        "legend": {"portals": "#fff"},
    }


def test_a_kind_value_is_translated_but_other_values_and_identifiers_are_not() -> None:
    data = {"id": "door_1", "kind": "door", "reason": "a door", "sources": ["door-2"]}
    assert to_user_terms(data) == {
        "id": "door_1",
        "kind": "portal",
        "reason": "a door",
        "sources": ["door-2"],
    }
    assert to_toolbox_terms({"kind": "portal"}) == {"kind": "door"}


def test_translating_a_structure_does_not_change_the_original() -> None:
    original = {"doors": [{"kind": "door"}]}
    snapshot = copy.deepcopy(original)
    to_user_terms(original)
    assert original == snapshot


def test_scalars_other_than_text_pass_through() -> None:
    assert to_user_terms(3) == 3
    assert to_user_terms(None) is None
    assert to_user_terms([1.5, True]) == [1.5, True]


@pytest.mark.parametrize(
    ("toolbox", "user"),
    [
        ("door", "portal"),
        ("Door", "Portal"),
        ("DOOR", "PORTAL"),
        ("doors", "portals"),
        ("Doors", "Portals"),
        ("The door is open.", "The portal is open."),
        ("doors[0].a is outside", "portals[0].a is outside"),
        ("Between a door and doors.", "Between a portal and portals."),
        ("door, door; (door)", "portal, portal; (portal)"),
    ],
)
def test_words_in_a_text_are_translated_and_the_case_is_kept(toolbox: str, user: str) -> None:
    assert to_user_terms(toolbox) == user
    assert to_toolbox_terms(user) == toolbox


@pytest.mark.parametrize("text", ["doorway", "outdoor", "indoors", "doorman", "door_1", "x2door"])
def test_a_longer_word_or_an_identifier_is_left_alone(text: str) -> None:
    assert to_user_terms(text) == text


def test_no_door_survives_in_a_text_written_for_the_user() -> None:
    texts = [
        "doors[2].b is outside the map.",
        "Duplicate id in doors. Each door needs its own id.",
        "DOORS and Doors and doors",
        "door\ndoor\tdoor",
    ]
    for text in texts:
        assert not re.search(r"(?i)(?<![a-z0-9_])doors?(?![a-z0-9_])", to_user_terms(text))


# --- shortening ---------------------------------------------------------------------------


def test_a_text_within_the_limit_is_unchanged() -> None:
    assert shorten("abc", 3) == "abc"
    assert shorten("abc", 10) == "abc"
    assert shorten("", 5) == ""


def test_one_over_the_limit_is_shortened_with_an_ellipsis_within_the_limit() -> None:
    assert shorten("abcd", 3) == "ab…"
    assert shorten("abcdefghij", 5) == "abcd…"


def test_exactly_the_limit_is_not_shortened_and_one_more_is() -> None:
    assert shorten("x" * 20, 20) == "x" * 20
    result = shorten("x" * 21, 20)
    assert result == "x" * 19 + "…"
    assert len(result) == 20


def test_a_limit_of_one_gives_the_ellipsis_alone() -> None:
    assert shorten("ab", 1) == "…"
    assert shorten("a", 1) == "a"


def test_the_limit_must_be_at_least_one() -> None:
    with pytest.raises(ValueError, match="max_chars"):
        shorten("abc", 0)


def test_whitespace_is_collapsed_and_trimmed_before_measuring() -> None:
    assert shorten("  one\n\ttwo   three  ", 100) == "one two three"
    assert shorten("ab  cd", 5) == "ab cd"
    assert shorten("ab  cd", 4) == "ab…"


def test_the_text_never_ends_in_a_space_before_the_ellipsis() -> None:
    assert shorten("ab cdef", 4) == "ab…"
    assert shorten("ab cdef", 5) == "ab c…"


def test_the_limits_are_parameters_not_constants() -> None:
    long = "word " * 100
    assert len(shorten(long, 50)) <= 50
    assert len(shorten(long, 80)) <= 80
    assert shorten(long, 50) != shorten(long, 80)


# --- summaries ----------------------------------------------------------------------------

IMAGE_ID = re.compile(r"img-[0-9a-f]{16}|doc-[0-9a-f]{16}")
BASE64 = re.compile(r"[A-Za-z0-9+/]{40,}={0,2}|data:image")


def parsed(name: str) -> Any:
    return usable(with_note(name)).actions[0].action


@pytest.mark.parametrize("name", sorted(VALID))
def test_every_request_has_a_plain_summary_without_image_ids_or_door(name: str) -> None:
    text = summarise_request(parsed(name))
    assert text
    assert not IMAGE_ID.search(text)
    assert "door" not in text.lower()
    assert "{" not in text and "[" not in text


def test_request_summaries_say_what_was_asked_in_cells() -> None:
    assert summarise_request(parsed("crop_region")) == (
        "Crop 8 by 6 cells from column 1.5, row 2, at scale 2."
    )
    assert summarise_request(parsed("commit_walls")) == "Commit 1 wall."
    assert summarise_request(parsed("commit_portals")) == "Commit 1 portal."
    assert summarise_request(parsed("commit_lights")) == "Commit 1 light source."
    assert "1 wall, 1 portal, 1 light source and the committed items" in summarise_request(
        parsed("overlay_geometry")
    )


def test_a_request_summary_counts_and_uses_the_plural() -> None:
    action = usable(with_note("commit_walls", walls=[WALL, {**WALL, "id": "w2"}])).actions[0].action
    assert summarise_request(action) == "Commit 2 walls."


@pytest.mark.parametrize("name", sorted(VALID))
def test_a_summary_never_holds_the_note_or_an_image_identifier_the_model_wrote(name: str) -> None:
    args = {**VALID[name], "note": "see img-0123456789abcdef and doors"}
    action = usable(ToolRequest(id="c", name=name, arguments=args)).actions[0].action
    text = summarise_request(action)
    assert "img-" not in text


TOOL_ERROR = {
    "code": "region_out_of_bounds",
    "message": "Region of img-0123456789abcdef lies outside; doors[0] is fine.",
    "field": "region",
    "accepted": "x + width <= 40",
}

RESULTS: dict[str, dict[str, Any]] = {
    "crop_region": {
        "image_id": "img-0123456789abcdef",
        "width_px": 400,
        "height_px": 300,
        "region": {"x_px": 0, "y_px": 0, "width_px": 100, "height_px": 75},
        "scale": 4,
    },
    "overlay_grid": {
        "image_id": "img-0123456789abcdef",
        "width_px": 400,
        "height_px": 300,
        "region": {"x_px": 0, "y_px": 0, "width_px": 100, "height_px": 75},
        "scale": 4,
        "lines_drawn": 9,
    },
    "overlay_geometry": {
        "image_id": "img-0123456789abcdef",
        "width_px": 400,
        "height_px": 300,
        "region": {"x_px": 0, "y_px": 0, "width_px": 100, "height_px": 75},
        "scale": 4,
        "drawn_ids": ["w-1", "p:1"],
        "legend": {"walls": "#ff0000", "doors": "#00ff00", "lights": "#0000ff"},
    },
    "convert_points": {"unit": "grid", "points": [[1, 2], [3, 4]]},
    "snap_points": {
        "unit": "grid",
        "results": [
            {"snapped": True, "point": {"x": 1, "y": 1}, "target": "edge", "distance": 0.1},
            {"snapped": False, "point": {"x": 2, "y": 2}, "target": None, "distance": 0},
        ],
    },
    "detect_segments": {
        "unit": "grid",
        "candidates": [],
        "chains": [{"id": "ch1"}],
        "total_found": 80,
        "truncated": True,
    },
    "merge_segments": {
        "geometry": {"walls": [], "doors": [{"id": "p"}], "lights": [], "unit": "grid"},
        "provenance": {
            "derived": [{"id": "w", "kind": "wall", "sources": ["a", "b"], "change": "merged"}],
            "removed": [{"id": "d", "kind": "door", "reason": "duplicate", "into": None}],
        },
    },
    "join_endpoints": {
        "geometry": {"walls": [{"id": "w"}], "doors": [], "lights": [], "unit": "grid"},
        "provenance": {
            "derived": [{"id": "w", "kind": "wall", "sources": ["w"], "change": "moved"}],
            "removed": [],
        },
    },
}


@pytest.mark.parametrize("name", sorted(RESULTS))
def test_every_toolbox_outcome_has_a_plain_summary_without_ids_data_or_door(name: str) -> None:
    text = summarise_outcome(name, True, RESULTS[name])
    assert text
    assert not IMAGE_ID.search(text)
    assert not BASE64.search(text)
    assert "door" not in text.lower()


def test_outcome_summaries_state_the_result() -> None:
    assert summarise_outcome("crop_region", True, RESULTS["crop_region"]) == (
        "Returned a picture, 400 by 300 pixels."
    )
    assert summarise_outcome("overlay_grid", True, RESULTS["overlay_grid"]) == (
        "Returned a picture, 400 by 300 pixels, with 9 grid lines."
    )
    assert "2 items drawn" in summarise_outcome(
        "overlay_geometry", True, RESULTS["overlay_geometry"]
    )
    assert summarise_outcome("convert_points", True, RESULTS["convert_points"]) == (
        "Converted 2 points to grid cells."
    )
    assert summarise_outcome("snap_points", True, RESULTS["snap_points"]) == (
        "1 of 2 points snapped; the largest move was 0.1 cells."
    )
    assert summarise_outcome("detect_segments", True, RESULTS["detect_segments"]) == (
        "Found 80 candidate segments, returned 0, with 1 chain. There were more than were returned."
    )
    assert "1 portal" in summarise_outcome("merge_segments", True, RESULTS["merge_segments"])
    assert summarise_outcome("join_endpoints", True, RESULTS["join_endpoints"]) == (
        "Joined ends: 1 item moved, 0 removed."
    )


def test_a_failed_outcome_says_what_was_wrong_and_what_is_accepted_without_the_image_id() -> None:
    text = summarise_outcome("crop_region", False, TOOL_ERROR)
    assert "lies outside" in text
    assert "x + width <= 40" in text
    assert "img-" not in text
    assert "door" not in text.lower()
    assert "portals[0]" in text


def test_a_failed_outcome_without_a_message_still_says_it_failed() -> None:
    assert summarise_outcome("crop_region", False, {}) == "The action failed."


def test_a_failed_commit_reason_is_summarised_as_given() -> None:
    reason = "Wall w1: the identifier was used before."
    assert summarise_outcome("commit_walls", False, {"message": reason}) == reason


def test_base64_and_data_uris_are_removed_from_a_failure_text() -> None:
    blob = "A" * 80
    text = summarise_outcome("crop_region", False, {"message": f"bad data:image/png;base64,{blob}"})
    assert blob not in text
    assert "data:image" not in text


def test_the_stored_document_identifier_is_removed_too() -> None:
    text = summarise_outcome("crop_region", False, {"message": "no doc-0123456789abcdef here"})
    assert "doc-0123" not in text


def test_an_action_not_carried_out_is_summarised_with_the_limit() -> None:
    text = summarise_not_carried_out(parsed("crop_region"), 4)
    assert text == "Not carried out: at most 4 actions are carried out in one step."
    assert summarise_not_carried_out(parsed("crop_region"), 1).endswith(
        "1 action is carried out in one step."
    )
