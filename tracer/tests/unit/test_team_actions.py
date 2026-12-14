"""The actions offered to each agent of the team (orchestrated trace, T029; the team's
actions contract, "Toolbox actions" and "The backend's own actions").

What an agent may ask for is the toolbox actions of its configured subset and the backend's
own actions of its row. Anything else is unusable output, as is a change without a reason.
"""

from dataclasses import replace
from typing import Any, cast

import jsonschema
import pytest

from tests.replay.service import settings_for
from tracer.agent import actions as single
from tracer.agent.answer import Reason, ToolRequest, Unusable, Usable
from tracer.config import TeamSettings
from tracer.fixed import TEAM_TOOLS
from tracer.team.actions import (
    BACKEND_ACTIONS,
    TOOLBOX_ACTIONS,
    AcceptTile,
    ChangeItems,
    Done,
    EndCheck,
    OpenWall,
    OverlayGeometry,
    PlaceWalls,
    RemoveItems,
    SendBack,
    TeamAction,
    WriteBrief,
    offered_actions,
    offered_tools,
    parse_team_answer,
    shortened,
)
from tracer.team.actor import Actor

BRIEF = Actor("orchestrator", "brief")
FINAL = Actor("orchestrator", "final_check")


def on_tile(agent: str) -> Actor:
    return Actor(agent, "tile", tile=1, round=1)  # type: ignore[arg-type]  # an agent


SEATS = {
    "brief": BRIEF,
    "walls": on_tile("walls"),
    "portals": on_tile("portals"),
    "lights": on_tile("lights"),
    "reviewer": on_tile("reviewer"),
    "final_check": FINAL,
}


@pytest.fixture(scope="module")
def team(tmp_path_factory: pytest.TempPathFactory) -> TeamSettings:
    """The shipped subsets: the table of the contract."""
    settings = settings_for(tmp_path_factory.mktemp("team"))
    shipped = {
        "walls": TEAM_TOOLS,
        "portals": ("crop_region", "overlay_geometry"),
        "lights": ("crop_region", "overlay_geometry"),
        "reviewer": ("crop_region", "overlay_geometry"),
    }
    team = settings.team
    for role, tools in shipped.items():
        team = replace(team, **{role: replace(team.role(role), tools=tools)})  # type: ignore[arg-type]
    return replace(
        team,
        orchestrator=replace(
            team.orchestrator,
            tools_brief=(),
            tools_final_check=(
                "crop_region",
                "overlay_geometry",
                "detect_segments",
                "join_endpoints",
            ),
        ),
        max_brief_chars=60,
    )


def ask(name: str, **arguments: Any) -> ToolRequest:
    return ToolRequest(f"call-{name}", name, {"note": "Because.", **arguments})


def parse(
    team: TeamSettings, seat: str, *requests: ToolRequest, most: int = 4
) -> Usable[TeamAction] | Unusable:
    return parse_team_answer(
        requests, most, offered_actions(SEATS[seat], team), max_brief_chars=team.max_brief_chars
    )


def problem(result: Usable[TeamAction] | Unusable) -> str:
    assert isinstance(result, Unusable), result
    return result.reasons[0].problem


WALL = {"id": "1-w1", "a": {"x": 1.0, "y": 1.0}, "b": {"x": 4.0, "y": 1.0}}
LIGHT = {"id": "1-l1", "position": {"x": 2.0, "y": 2.0}}
REQUESTS: dict[str, ToolRequest] = {
    "crop_region": ask("crop_region", region={"x": 0.0, "y": 0.0, "width": 4.0, "height": 4.0}),
    "overlay_geometry": ask("overlay_geometry", include_placed=True),
    "detect_segments": ask("detect_segments", min_length=1.0),
    "snap_points": ask("snap_points", points=[{"x": 1.1, "y": 2.0}]),
    "merge_segments": ask("merge_segments", walls=[WALL]),
    "join_endpoints": ask("join_endpoints", walls=[WALL]),
    "write_brief": ask(
        "write_brief", style="Ink.", walls="Black.", portals="Gaps.", lights="None.", leave_out="-"
    ),
    "place_walls": ask("place_walls", walls=[WALL]),
    "place_portals": ask("place_portals", portals=[WALL]),
    "place_lights": ask("place_lights", lights=[LIGHT]),
    "change_items": ask("change_items", items=[WALL, LIGHT], reason="It was off the line."),
    "remove_items": ask("remove_items", ids=["1-w1"], reason="It is a table, not a wall."),
    "open_wall": ask(
        "open_wall",
        wall_id="1-w1",
        a={"x": 2.0, "y": 1.0},
        b={"x": 3.0, "y": 1.0},
        portal_id="1-p1",
        reason="A door is drawn here.",
    ),
    "done": ask("done"),
    "accept_tile": ask("accept_tile"),
    "send_back": ask("send_back", fixes=[{"role": "walls", "what": "The east wall is missing."}]),
    "end_check": ask("end_check"),
}

OFFERED: dict[str, tuple[str, ...]] = {
    "brief": ("write_brief",),
    "walls": (*TEAM_TOOLS, "place_walls", "change_items", "remove_items", "done"),
    "portals": (
        "crop_region",
        "overlay_geometry",
        "place_portals",
        "change_items",
        "remove_items",
        "open_wall",
        "done",
    ),
    "lights": (
        "crop_region",
        "overlay_geometry",
        "place_lights",
        "change_items",
        "remove_items",
        "done",
    ),
    "reviewer": (
        "crop_region",
        "overlay_geometry",
        "change_items",
        "remove_items",
        "open_wall",
        "accept_tile",
        "send_back",
    ),
    "final_check": (
        "crop_region",
        "overlay_geometry",
        "detect_segments",
        "join_endpoints",
        "place_walls",
        "place_portals",
        "place_lights",
        "change_items",
        "remove_items",
        "open_wall",
        "end_check",
    ),
}
"""Both tables of the contract, a row per agent: its tools, then the backend's actions."""


# --- what each agent is offered ---------------------------------------------------------------


def test_the_table_of_this_test_names_every_action_there_is() -> None:
    assert set(REQUESTS) == set(TEAM_TOOLS) | set(BACKEND_ACTIONS)
    assert {name for row in OFFERED.values() for name in row} == set(REQUESTS)


@pytest.mark.parametrize("seat", list(SEATS))
def test_an_agent_is_offered_its_tools_in_the_configured_order_then_its_own_actions(
    team: TeamSettings, seat: str
) -> None:
    assert tuple(offered_actions(SEATS[seat], team)) == OFFERED[seat]
    assert tuple(tool.name for tool in offered_tools(SEATS[seat], team)) == OFFERED[seat]


@pytest.mark.parametrize(
    ("seat", "name"), [(seat, name) for seat in SEATS for name in OFFERED[seat]]
)
def test_an_offered_action_is_usable(team: TeamSettings, seat: str, name: str) -> None:
    result = parse(team, seat, REQUESTS[name])

    assert isinstance(result, Usable), result
    assert result.actions[0].action.name == name


@pytest.mark.parametrize(
    ("seat", "name"),
    [(seat, name) for seat in SEATS for name in REQUESTS if name not in OFFERED[seat]],
)
def test_an_action_or_a_tool_outside_the_agents_subset_is_refused(
    team: TeamSettings, seat: str, name: str
) -> None:
    said = problem(parse(team, seat, REQUESTS[name]))

    assert "not offered" in said
    assert said.endswith(", ".join(OFFERED[seat]))


def test_a_tool_taken_out_of_a_roles_configured_subset_is_no_longer_offered(
    team: TeamSettings,
) -> None:
    fewer = replace(team, walls=replace(team.walls, tools=("crop_region",)))

    offered = offered_actions(SEATS["walls"], fewer)

    assert tuple(offered) == ("crop_region", "place_walls", "change_items", "remove_items", "done")


@pytest.mark.parametrize("name", ["commit_walls", "end_phase", "finish", "overlay_grid"])
def test_the_single_agents_own_actions_are_offered_to_nobody(team: TeamSettings, name: str) -> None:
    for seat in SEATS:
        assert "not offered" in problem(parse(team, seat, ask(name)))


# --- the tool definitions ---------------------------------------------------------------------


@pytest.mark.parametrize("seat", list(SEATS))
def test_every_definition_is_a_sound_schema_with_a_required_note_and_no_extra_field(
    team: TeamSettings, seat: str
) -> None:
    for tool in offered_tools(SEATS[seat], team):
        jsonschema.Draft202012Validator.check_schema(tool.schema)
        assert tool.schema["additionalProperties"] is False, tool.name
        assert "note" in tool.schema["required"], tool.name
        assert "name" not in tool.schema["properties"], tool.name
        assert tool.description, tool.name


def test_no_description_speaks_of_committing(team: TeamSettings) -> None:
    """A placed item can still change: the single agent's word would mislead."""
    for seat in SEATS:
        for tool in offered_tools(SEATS[seat], team):
            assert "commit" not in tool.description.lower(), tool.name
            assert "commit" not in str(tool.schema).lower(), tool.name


def test_snap_points_is_described_as_for_ends_on_the_grid_only(team: TeamSettings) -> None:
    """OQ-5 of the contract."""
    snap = next(t for t in offered_tools(SEATS["walls"], team) if t.name == "snap_points")

    assert "only for an end that plainly lies on a grid line or in the middle of a cell" in (
        snap.description
    )
    assert "never for a diagonal, curved or otherwise off-grid wall" in snap.description


# --- a reason ---------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["change_items", "remove_items", "open_wall"])
def test_a_change_a_removal_or_an_opening_without_a_reason_is_refused(
    team: TeamSettings, name: str
) -> None:
    arguments = {k: v for k, v in REQUESTS[name].arguments.items() if k != "reason"}

    said = problem(parse(team, "final_check", ToolRequest("x", name, arguments)))

    assert said == f"{name}: reason: is required"


@pytest.mark.parametrize("blank", ["", "   ", "\n"])
@pytest.mark.parametrize("name", ["change_items", "remove_items", "open_wall"])
def test_a_blank_reason_is_refused(team: TeamSettings, name: str, blank: str) -> None:
    arguments = {**REQUESTS[name].arguments, "reason": blank}

    assert "reason" in problem(parse(team, "final_check", ToolRequest("x", name, arguments)))


def test_a_reason_within_the_limit_is_kept_as_written_without_its_edges() -> None:
    assert shortened("  It was off the line. ", 200) == "It was off the line."
    assert shortened("x" * 200, 200) == "x" * 200


def test_a_longer_reason_is_cut_to_the_limit_visibly() -> None:
    cut = shortened("word " * 100, 20)

    assert cut == "word word word word…"
    assert len(shortened("x" * 201, 200)) == 200 and shortened("x" * 201, 200).endswith("…")


def test_a_reason_of_several_lines_is_shown_as_one() -> None:
    assert shortened("First.\n\n  Second.", 200) == "First. Second."


# --- the brief --------------------------------------------------------------------------------


def test_a_brief_within_the_limit_is_usable(team: TeamSettings) -> None:
    result = parse(team, "brief", REQUESTS["write_brief"])

    assert isinstance(result, Usable)
    brief = result.actions[0].action
    assert isinstance(brief, WriteBrief)
    assert (brief.style, brief.leave_out) == ("Ink.", "-")


def test_a_brief_of_exactly_the_limit_is_usable_and_one_more_is_not(team: TeamSettings) -> None:
    """The five texts together are held to 60 characters here; the note does not count."""
    texts = {"style": "s" * 20, "walls": "w" * 10, "portals": "p" * 10, "lights": "l" * 10}

    fits = parse(team, "brief", ask("write_brief", **texts, leave_out="o" * 10))
    over = parse(team, "brief", ask("write_brief", **texts, leave_out="o" * 11))

    assert isinstance(fits, Usable)
    assert isinstance(over, Unusable)
    assert over.reasons == (
        Reason(
            1,
            "call-write_brief",
            "write_brief: the five texts together are 61 characters; at most 60 are accepted",
        ),
    )


@pytest.mark.parametrize("missing", ["style", "walls", "portals", "lights", "leave_out"])
def test_a_brief_without_one_of_its_five_texts_is_refused(team: TeamSettings, missing: str) -> None:
    arguments = {k: v for k, v in REQUESTS["write_brief"].arguments.items() if k != missing}

    said = problem(parse(team, "brief", ToolRequest("x", "write_brief", arguments)))

    assert said == f"write_brief: {missing}: is required"


def test_a_blank_text_of_the_brief_is_refused(team: TeamSettings) -> None:
    arguments = {**REQUESTS["write_brief"].arguments, "lights": " "}

    assert "lights" in problem(parse(team, "brief", ToolRequest("x", "write_brief", arguments)))


# --- the shapes -------------------------------------------------------------------------------


def test_every_action_needs_its_note(team: TeamSettings) -> None:
    for seat, names in OFFERED.items():
        for name in names:
            arguments = {k: v for k, v in REQUESTS[name].arguments.items() if k != "note"}
            said = problem(parse(team, seat, ToolRequest("x", name, arguments)))
            assert said == f"{name}: note: is required", (seat, name)


def test_no_action_takes_a_field_it_does_not_have(team: TeamSettings) -> None:
    extras: tuple[tuple[str, dict[str, Any]], ...] = (
        ("place_walls", {"state": "accepted"}),
        ("done", {"reason": "No."}),
        ("accept_tile", {"ids": ["a"]}),
        ("overlay_geometry", {"include_committed": True}),
        ("open_wall", {"pieces": []}),
    )
    for name, extra in extras:
        seat = next(seat for seat, names in OFFERED.items() if name in names)
        arguments = {**REQUESTS[name].arguments, **extra}
        said = problem(parse(team, seat, ToolRequest("x", name, arguments)))
        assert "is not allowed here" in said, name


def test_a_change_takes_walls_portals_and_light_sources_together(team: TeamSettings) -> None:
    result = parse(team, "reviewer", REQUESTS["change_items"])

    assert isinstance(result, Usable)
    change = result.actions[0].action
    assert isinstance(change, ChangeItems)
    assert [type(item).__name__ for item in change.items] == ["Segment", "Light"]
    assert change.reason == "It was off the line."


def test_a_change_of_an_item_given_neither_as_two_ends_nor_as_a_position_is_refused(
    team: TeamSettings,
) -> None:
    for item in ({"id": "a"}, {"id": "a", "a": {"x": 1.0, "y": 1.0}}, {**WALL, **LIGHT}):
        request = ask("change_items", items=[item], reason="Why.")
        assert "items.0" in problem(parse(team, "reviewer", request)), item


def test_send_back_needs_at_least_one_fix_for_a_placing_role(team: TeamSettings) -> None:
    none = parse(team, "reviewer", ask("send_back", fixes=[]))
    to_reviewer = parse(
        team, "reviewer", ask("send_back", fixes=[{"role": "reviewer", "what": "Look again."}])
    )
    blank = parse(team, "reviewer", ask("send_back", fixes=[{"role": "walls", "what": " "}]))
    good = parse(team, "reviewer", REQUESTS["send_back"])

    assert "fixes" in problem(none)
    assert "fixes.0.role" in problem(to_reviewer)
    assert "fixes.0.what" in problem(blank)
    assert isinstance(good, Usable)
    sent = good.actions[0].action
    assert isinstance(sent, SendBack)
    assert [(fix.role, fix.what) for fix in sent.fixes] == [("walls", "The east wall is missing.")]


def test_the_actions_that_only_end_a_turn_take_nothing_but_the_note(team: TeamSettings) -> None:
    for seat, name, shape in (
        ("walls", "done", Done),
        ("reviewer", "accept_tile", AcceptTile),
        ("final_check", "end_check", EndCheck),
    ):
        result = parse(team, seat, REQUESTS[name])
        assert isinstance(result, Usable)
        assert isinstance(result.actions[0].action, shape)
        assert set(shape.model_fields) == {"name", "note"}


def test_the_other_shapes_carry_what_the_contract_lists() -> None:
    assert set(PlaceWalls.model_fields) == {"name", "note", "walls"}
    assert set(RemoveItems.model_fields) == {"name", "note", "ids", "reason"}
    assert set(OpenWall.model_fields) == {
        "name",
        "note",
        "wall_id",
        "a",
        "b",
        "portal_id",
        "reason",
    }


def test_more_actions_than_a_step_may_hold_are_reported_beyond(team: TeamSettings) -> None:
    result = parse(team, "walls", *[REQUESTS["done"]] * 3, most=2)

    assert isinstance(result, Usable)
    assert (len(result.actions), len(result.beyond)) == (2, 1)


def test_one_unsound_request_makes_the_whole_answer_unusable(team: TeamSettings) -> None:
    result = parse(team, "walls", REQUESTS["place_walls"], REQUESTS["end_check"])

    assert isinstance(result, Unusable)
    assert [reason.position for reason in result.reasons] == [2]


# --- a toolbox action as the single agent's ---------------------------------------------------


@pytest.mark.parametrize("name", TEAM_TOOLS)
def test_a_toolbox_action_is_carried_out_as_the_single_agents_of_the_same_name(
    team: TeamSettings, name: str
) -> None:
    result = parse(team, "walls", REQUESTS[name])
    assert isinstance(result, Usable)
    action = result.actions[0].action

    assert isinstance(action, tuple(TOOLBOX_ACTIONS.values()))

    carried: Any = cast(Any, action).for_toolbox()

    assert type(carried) is single.OFFERED_ACTIONS[name]
    assert carried.note == "Because."


def test_include_placed_draws_every_item_on_the_map() -> None:
    drawn = OverlayGeometry(note="Look.", include_placed=True).for_toolbox()
    not_drawn = OverlayGeometry(note="Look.").for_toolbox()

    assert drawn.include_committed is True
    assert not_drawn.include_committed is False


# --- the brief's limit is told with the action (T037) -------------------------------------------


def test_the_write_brief_definition_states_the_most_characters_of_the_setting(
    team: TeamSettings,
) -> None:
    (definition,) = offered_tools(SEATS["brief"], team)

    assert definition.name == "write_brief"
    assert f"at most {team.max_brief_chars} characters" in definition.description
    assert "{" not in definition.description


@pytest.mark.parametrize("seat", [seat for seat in SEATS if seat != "brief"])
def test_no_other_definition_is_changed_by_the_briefs_limit(team: TeamSettings, seat: str) -> None:
    for definition in offered_tools(SEATS[seat], team):
        assert "{" not in definition.description
        assert str(team.max_brief_chars) not in definition.description
