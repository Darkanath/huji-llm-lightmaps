"""The prompts of the team (orchestrated trace, T035; spec FR-039, FR-040; the team's
actions contract, "Limits the model is told").

The prompt files of ``tracer/prompts/team`` are read as the service reads them, with the
committed configuration. A prompt names an action by writing its name in backticks.
"""

import re
from dataclasses import replace
from pathlib import Path

import pytest

from tests.replay.service import settings_for
from tracer.cli import PROMPTS_DIR
from tracer.config import Settings
from tracer.team.actions import BACKEND_ACTIONS, TOOLBOX_ACTIONS, Seat, configured_tools
from tracer.team.actions import offered_actions as offered_to
from tracer.team.actor import Actor
from tracer.team.parts import TeamPrompts, read_team_prompts

SEATS: dict[Seat, Actor] = {
    "brief": Actor("orchestrator", "brief"),
    "walls": Actor("walls", "tile", tile=1, round=1),
    "portals": Actor("portals", "tile", tile=1, round=1),
    "lights": Actor("lights", "tile", tile=1, round=1),
    "reviewer": Actor("reviewer", "tile", tile=1, round=1),
    "final_check": Actor("orchestrator", "final_check"),
}
ACTIONS = frozenset(TOOLBOX_ACTIONS) | frozenset(BACKEND_ACTIONS)
MOST_LINES = 60
"""A prompt is short: what the role is for, its actions and when to use each, its limits."""


@pytest.fixture(scope="module")
def settings(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    return settings_for(tmp_path_factory.mktemp("prompts"), prompts_dir=PROMPTS_DIR)


@pytest.fixture(scope="module")
def prompts(settings: Settings) -> TeamPrompts:
    return read_team_prompts(settings)


def named(text: str) -> set[str]:
    """The actions a prompt names."""
    return {name for name in re.findall(r"`([a-z_]+)`", text) if name in ACTIONS}


def item_of(text: str, action: str) -> str:
    """The list item of a prompt that says when to use ``action``, on one line."""
    (item,) = re.findall(rf"^- `{action}`[^\n]*(?:\n  [^\n]*)*", text, flags=re.M)
    return re.sub(r"\s+", " ", item)


@pytest.mark.parametrize("seat", list(SEATS))
def test_a_prompt_names_exactly_the_actions_its_conversation_is_offered(
    settings: Settings, prompts: TeamPrompts, seat: Seat
) -> None:
    """The toolbox tools of the role's configured subset and the backend's own actions of
    its seat: none missing, and none it is not offered (spec FR-039)."""
    offered = set(offered_to(SEATS[seat], settings.team))

    assert named(prompts.of(seat)) == offered
    assert set(configured_tools(seat, settings.team)) <= named(prompts.of(seat))


@pytest.mark.parametrize("seat", list(SEATS))
def test_a_prompt_says_when_to_use_each_action(
    settings: Settings, prompts: TeamPrompts, seat: Seat
) -> None:
    """Each action has a list item of its own that begins with its name and goes on to say
    something about it."""
    text = prompts.of(seat)
    for action in offered_to(SEATS[seat], settings.team):
        assert len(item_of(text, action).split()) >= 8, (seat, action)


def test_the_text_given_after_a_send_back_names_only_what_every_placing_role_has(
    settings: Settings, prompts: TeamPrompts
) -> None:
    """One text for the three placing roles, added to the hand-over."""
    shared = (
        set(offered_to(SEATS["walls"], settings.team))
        & set(offered_to(SEATS["portals"], settings.team))
        & set(offered_to(SEATS["lights"], settings.team))
    )

    assert prompts.again.strip()
    assert named(prompts.again) <= shared
    assert "done" in named(prompts.again)


@pytest.mark.parametrize("seat", list(SEATS))
def test_a_prompt_states_the_limits_of_its_conversation(settings: Settings, seat: Seat) -> None:
    """The steps of this conversation and the most actions in one step, from the
    configuration, and that the trace as a whole has a time limit and a budget."""
    changed = settings_for(
        Path(settings.path).parent,
        prompts_dir=PROMPTS_DIR,
        max_actions_per_step=3,
    )
    team = changed.team
    changed = replace_team(changed, steps_per_conversation=17, final_check_steps=13)
    text = read_team_prompts(changed).of(seat)
    steps = 13 if seat == "final_check" else 17

    assert team.steps_per_conversation != 17
    assert f"{steps} steps" in text
    assert "3 actions" in text
    assert "time limit" in text and "budget" in text
    assert "{" not in text and "}" not in text


def replace_team(settings: Settings, **changes: int) -> Settings:
    return replace(settings, team=replace(settings.team, **changes))


@pytest.mark.parametrize(
    "name", ["brief", "walls", "portals", "lights", "reviewer", "final_check", "again"]
)
def test_a_prompt_is_short(prompts: TeamPrompts, name: str) -> None:
    text: str = getattr(prompts, name)

    assert 0 < len(text.splitlines()) <= MOST_LINES
    assert "Placeholder" not in text


@pytest.mark.parametrize("seat", list(SEATS))
def test_a_prompt_says_that_only_actions_are_read_and_where_positions_are_measured_from(
    prompts: TeamPrompts, seat: Seat
) -> None:
    text = prompts.of(seat)

    assert "`note`" in text
    assert "grid cells" in text


# --- the walls role (spec FR-040) -------------------------------------------------------------


def test_the_walls_prompt_says_walls_may_lie_anywhere_and_are_placed_where_drawn(
    prompts: TeamPrompts,
) -> None:
    text = re.sub(r"\s+", " ", prompts.walls)

    for where in ("on grid lines", "through the middle of cells", "diagonally", "along curves"):
        assert where in text, where
    assert "where it is drawn" in text
    assert "never moved to fit the grid" in text


def test_the_walls_prompt_limits_snap_points_to_ends_plainly_on_the_grid(
    prompts: TeamPrompts,
) -> None:
    rule = item_of(prompts.walls, "snap_points")

    assert "only on ends that plainly lie on a grid line or in the middle of a cell" in rule
    assert "Never use it on diagonal, curved or otherwise off-grid walls" in rule


def test_the_walls_prompt_asks_for_join_endpoints_on_all_its_walls(
    prompts: TeamPrompts,
) -> None:
    rule = item_of(prompts.walls, "join_endpoints")

    assert "on all your walls" in rule
    assert "so that corners close wherever they are" in rule


def test_the_walls_prompt_says_to_follow_candidate_chains_along_curves(
    prompts: TeamPrompts,
) -> None:
    rule = item_of(prompts.walls, "detect_segments")

    assert "Along curves follow a chain of candidates" in rule


def test_no_other_prompt_is_offered_snap_points(prompts: TeamPrompts) -> None:
    """With the committed subsets only the walls role snaps, so only its prompt names it."""
    for name in ("brief", "portals", "lights", "reviewer", "final_check", "again"):
        assert "snap_points" not in getattr(prompts, name), name


# --- the brief's limit (T037: the briefs of the first real traces were refused for length) ------


def test_the_brief_prompt_names_the_most_characters_of_the_setting(settings: Settings) -> None:
    changed = replace_team(settings, max_brief_chars=1777)
    text = re.sub(r"\s+", " ", read_team_prompts(changed).brief)

    assert settings.team.max_brief_chars != 1777
    assert "at most 1777 characters" in text
    assert f"at most {settings.team.max_brief_chars} characters" in re.sub(
        r"\s+", " ", read_team_prompts(settings).brief
    )


def test_the_limit_is_not_written_as_a_number_in_the_briefs_file(settings: Settings) -> None:
    file = settings.team.orchestrator.prompt_brief_path.read_text(encoding="utf-8")

    assert "{max_brief_chars}" in file
    assert str(settings.team.max_brief_chars) not in file


def test_the_brief_prompt_asks_how_thick_walls_are_and_how_many_buildings_there_are(
    prompts: TeamPrompts,
) -> None:
    """Within the five texts: under walls and under portals (T037, the castle)."""
    rule = item_of(prompts.brief, "write_brief")

    assert "for every thick structure on the map" in rule
    assert "a solid wall or a walkable structure with a parapet on each side" in rule
    assert "cells wide" in rule
    assert "a thick wall is one wall" not in rule  # the rule of the first castle trace
    assert "how many separate buildings and enclosed structures" in rule


# --- the owner's rule of the middle of a wall (spec FR-040; T037, the castle) -------------------


def test_the_walls_prompt_states_the_owners_rule_before_anything_about_tools(
    prompts: TeamPrompts,
) -> None:
    text = re.sub(r"\s+", " ", prompts.walls)
    rule = "A solid wall is traced as one line along the middle of its own thickness"

    assert "rule of the map's owner" in text and rule in text
    assert "A structure wide enough to walk on, with a parapet or edge wall on each side" in text
    assert "(a curtain wall with a wall-walk, a barbican, a bridge), is not one wall" in text
    assert "each parapet is a wall, traced along its own middle" in text
    assert "the walkway between them is left open" in text
    assert "A thick wall is one wall" not in text  # the rule of the first castle trace
    assert text.index("the walkway between them is left open") < min(
        text.index(f"`{action}`") for action in named(prompts.walls)
    )
    first_action = min(text.index(f"`{action}`") for action in named(prompts.walls))
    assert text.index(rule) < first_action


def test_the_walls_prompt_says_what_candidates_are_and_ends_its_steps_by_joining(
    prompts: TeamPrompts,
) -> None:
    text = re.sub(r"\s+", " ", prompts.walls)
    steps = re.findall(r"^(\d)\. ([^\n]*(?:\n   [^\n]*)*)", prompts.walls, flags=re.M)

    assert "Two parallel candidates are the two faces of one solid wall" in text
    assert "(place one wall midway)" in text
    assert "or the two parapets of a walkable structure (place both)" in text
    assert "the brief says which" in text
    assert "instead of placing by eye" in text
    assert "too small to tell where a wall's middle is" in text
    assert [number for number, _ in steps] == [str(n) for n in range(1, len(steps) + 1)]
    assert len(steps) >= 4
    assert "`join_endpoints` on all your walls" in re.sub(r"\s+", " ", steps[-2][1])
    assert "`done`" in steps[-1][1]


def test_the_portals_prompt_asks_for_a_way_into_every_building(prompts: TeamPrompts) -> None:
    text = re.sub(r"\s+", " ", prompts.portals)

    assert "Every building and every closed room needs a way in" in text
    assert "closer view of each building before you decide it has no portal" in text
    assert "on the wall's line, where the walls role placed it" in text
    assert "through a walkable structure" in text
    assert "gets a portal on each parapet line it passes" in text


@pytest.mark.parametrize("name", ["reviewer", "final_check"])
def test_a_checking_prompt_lists_what_to_check_and_what_to_do_about_it(
    prompts: TeamPrompts, name: str
) -> None:
    text = re.sub(r"\s+", " ", getattr(prompts, name))

    for fault in (
        "A solid wall traced as two lines",
        "A walkable structure traced as one line through its walkway, or with a gate on one "
        "side only",
        "A wall off the middle of the drawn wall",
        "A building or a closed room with no portal",
        "Ends that nearly meet but do not",
    ):
        assert f"- {fault}: " in text, fault
    assert "without a closer view of your own is not a review" in text


def test_the_final_check_keeps_its_list_of_the_whole_map(prompts: TeamPrompts) -> None:
    text = re.sub(r"\s+", " ", prompts.final_check)

    assert "walls that should meet across the border of two tiles" in text
    assert "placed twice where tiles overlap" in text
    assert "anything plainly missing" in text


# --- an ending that skipped something (spec FR-019a) --------------------------------------------


@pytest.mark.parametrize(
    ("name", "ending", "what"),
    [
        ("portals", "done", "areas you were not shown closely"),
        ("reviewer", "accept_tile", "areas you were not shown closely"),
        ("final_check", "end_check", "areas you were not shown closely"),
    ],
)
def test_a_prompt_says_its_ending_may_be_answered_once_and_what_to_do(
    prompts: TeamPrompts, name: str, ending: str, what: str
) -> None:
    rule = item_of(getattr(prompts, name), ending)

    assert f"may be answered once with {what}" in rule
    assert "look at them, or use it again" in rule


def test_the_walls_prompt_says_its_done_may_be_answered_with_ends_that_nearly_meet(
    prompts: TeamPrompts,
) -> None:
    text = re.sub(r"\s+", " ", prompts.walls)

    assert "may be answered once with ends that nearly meet" in text
    assert "close them, then `done` again" in text


def test_the_prompts_never_answered_do_not_say_so(prompts: TeamPrompts) -> None:
    for name in ("brief", "lights", "again"):
        assert "answered once" not in getattr(prompts, name), name


def test_the_brief_prompt_says_how_to_tell_a_walkable_structure_from_a_solid_wall(
    prompts: TeamPrompts,
) -> None:
    """castle-3: the brief called the curtain walls solid and their crenellated edges faces."""
    rule = item_of(prompts.brief, "write_brief")

    assert "walkable when each of its two edges is drawn as a line or rim of its own" in rule
    assert "(crenellations, a parapet, a raised edge)" in rule
    assert "Crenellations are parapets, never the faces of a solid wall" in rule
    assert "solid only when it is one filled band with no such edges" in rule


# --- doors where structures meet (the segmented castle: eight junctions, no door) --------------

JUNCTION_FAULT = (
    "A structure that a walkway or corridor runs into with no way through at the junction"
)


def test_the_brief_prompt_asks_for_every_place_where_one_structure_runs_into_another(
    prompts: TeamPrompts,
) -> None:
    """Within the five texts, under portals: the towers of the castle open onto the
    wall-walks, the brief noticed it, and nobody was told where."""
    rule = item_of(prompts.brief, "write_brief")

    assert "every place where one structure runs into another" in rule
    assert "(a walkway into a tower, a corridor into a room, a bridge into a gatehouse)" in rule
    assert "whether a door or opening is drawn there" in rule
    assert (
        rule.index("how doors, windows and other openings look")
        < rule.index("every place where one structure runs into another")
        < rule.index("how light sources look")
    )


def test_the_portals_prompt_asks_for_a_closer_view_of_every_junction(prompts: TeamPrompts) -> None:
    text = re.sub(r"\s+", " ", prompts.portals)

    assert "Wherever a walkway, corridor or passage meets another structure" in text
    assert "take a closer view of that junction" in text
    assert (
        "If a door or opening is drawn there and a wall was traced across it, open the wall "
        "there with `open_wall`" in text
    )
    assert "Check every junction the brief names before you end" in text


@pytest.mark.parametrize("name", ["reviewer", "final_check"])
def test_a_checking_prompt_lists_a_junction_with_no_way_through(
    prompts: TeamPrompts, name: str
) -> None:
    text = re.sub(r"\s+", " ", getattr(prompts, name))

    assert f"- {JUNCTION_FAULT}: " in text
    assert (
        text.index("- A building or a closed room with no portal: ")
        < text.index(f"- {JUNCTION_FAULT}: ")
        < text.index("- Ends that nearly meet but do not: ")
    )


# --- what else an ending may be answered with (doubles, the final check's near misses) ---------


def test_the_checking_prompts_say_their_ending_may_be_answered_with_doubles(
    prompts: TeamPrompts,
) -> None:
    accept = item_of(prompts.reviewer, "accept_tile")
    end = item_of(prompts.final_check, "end_check")

    assert "or items lying on top of one another: look at them, or use it again" in accept
    assert "items lying on top of one another or ends that nearly meet: look at them" in end
    assert "on top of one another" not in prompts.portals


# --- a portal is not split at a tile's edge (spec FR-020a) -------------------------------------

PIECES_FAULT = "Two portals that touch end to end on one line"


def test_the_portals_prompt_says_not_to_place_an_opening_that_reaches_the_tiles_edge(
    prompts: TeamPrompts,
) -> None:
    text = re.sub(r"\s+", " ", prompts.portals)

    assert (
        "A door, window or gate that reaches the edge of your tile's picture is not placed, "
        "unless that edge is the edge of the map" in text
    )
    assert "the neighbouring tile shows it whole and places it" in text
    assert "which edges of your tile are edges of the map" in text


def test_the_reviewer_prompt_says_not_to_place_or_open_an_opening_that_reaches_the_tiles_edge(
    prompts: TeamPrompts,
) -> None:
    """Spec FR-020a holds for the reviewer too."""
    text = re.sub(r"\s+", " ", prompts.reviewer)

    assert (
        "A door, window or gate that reaches the edge of your tile's picture is neither "
        "placed nor opened by you, nor sent back, unless that edge is the edge of the map" in text
    )
    assert "the neighbouring tile shows it whole and places it" in text
    assert "which edges of your tile are edges of the map" in text


# --- a portal in doubt is kept (the owner's rule) ----------------------------------------------

KEEP_IN_DOUBT = (
    "A portal is removed only when the map plainly shows no opening there: a portal can be "
    "opened in play, a wall cannot."
)


@pytest.mark.parametrize(
    ("name", "in_doubt"),
    [
        ("portals", "place a portal there"),
        ("reviewer", "keep or open a portal there"),
        ("final_check", "keep or open a portal there"),
    ],
)
def test_a_prompt_that_places_or_checks_portals_keeps_a_portal_in_doubt(
    prompts: TeamPrompts, name: str, in_doubt: str
) -> None:
    text = re.sub(r"\s+", " ", getattr(prompts, name))

    assert (
        "When it is unclear whether an opening between two structures has a door, "
        f"{in_doubt}." in text
    )
    assert KEEP_IN_DOUBT in text


@pytest.mark.parametrize("name", ["reviewer", "final_check"])
def test_a_checking_prompt_lists_a_door_in_two_pieces(prompts: TeamPrompts, name: str) -> None:
    text = re.sub(r"\s+", " ", getattr(prompts, name))

    assert (
        f"- {PIECES_FAULT}: one door in two pieces; make it one portal, unless the map "
        "draws two leaves." in text
    )
