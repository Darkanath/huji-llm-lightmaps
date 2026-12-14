"""An ending that skipped something is answered once with what it skipped (orchestrated
trace, T037b; spec FR-019a; the team's actions contract, "An ending that skipped
something").

From scripted turns on the map of these tests, 4 by 3 cells of 100 pixels. The backend only
measures and reports: nothing on the map changes by the answer.
"""

from pathlib import Path
from typing import Any, cast

import pytest

from tests.replay.adapter import ask, turn
from tests.replay.kit import TeamKit, play
from tests.replay.scripted import FINAL_CHECK_KEY, ConversationKey, key_of
from tests.replay.service import image_bytes
from tests.team.test_conversation import (
    FINAL,
    LAST_REVIEW,
    LIGHTS,
    PORTALS,
    REVIEWER,
    WALLS,
    place_walls,
    put,
    results,
    said,
    team_of,
    wall,
)
from tracer.adapters.base import UserEntry
from tracer.contract.models import ItemsAccepted, Reasoning
from tracer.maps.images import CellRange
from tracer.team.actor import Actor
from tracer.team.conversation import Ran, run_conversation
from tracer.team.handover import hand_over
from tracer.team.looked import Area, Double, NearMiss
from tracer.team.state import Brief
from tracer.team.tiles import Tile
from tracer.trace.items import NewItem

approx = cast(Any, pytest.approx)
ACCEPT = turn(ask("accept_tile", note="All good."))
DONE = turn(ask("done", note="All placed."))
END_CHECK = turn(ask("end_check", note="The map is right."))
BRIEF = Brief("Ink.", "Black.", "Gaps.", "Dots.", "Tables.")
ENDING = {REVIEWER: ACCEPT, PORTALS: DONE, FINAL: END_CHECK, WALLS: DONE, LIGHTS: DONE}
ENDS_AS = {REVIEWER: "accepted", PORTALS: "done", FINAL: "check_ended"}
LOOKERS = [PORTALS, REVIEWER, FINAL]

TOP_WALL = NewItem("w1", "wall", ((0.5, 0.5), (2.5, 0.5)))
A_LIGHT = NewItem("l1", "light", ((3.5, 2.5),))


async def run(kit: TeamKit, actor: Actor) -> Ran:
    """The conversation, handed a text alone: it was shown nothing."""
    return await play(
        run_conversation(
            kit.team, actor, system="You are on the team.", hand_over=UserEntry(text="The tile.")
        ),
        kit.clock,
    )


async def handed_and_run(kit: TeamKit, actor: Actor) -> Ran:
    """The conversation with the hand-over the backend prepares for it."""

    async def both() -> Ran:
        first = await hand_over(kit.team, actor, brief=BRIEF)
        return await run_conversation(kit.team, actor, system="On the team.", hand_over=first)

    return await play(both(), kit.clock)


def sub(tmp_path: Path, name: str) -> Path:
    made = tmp_path / name
    made.mkdir()
    return made


def key(actor: Actor) -> ConversationKey:
    return FINAL_CHECK_KEY if actor == FINAL else key_of(actor)


def look(x: float, y: float, width: float, height: float, scale: float = 1.0) -> Any:
    return ask(
        "crop_region",
        note="A closer look.",
        region={"x": x, "y": y, "width": width, "height": height},
        scale=scale,
    )


def feed_of_the_answer(kit: TeamKit) -> list[str]:
    return [line.text for line in kit.of(Reasoning) if "before it ended" in line.text]


# --- skipped, and answered once ---------------------------------------------------------------


@pytest.mark.parametrize("actor", LOOKERS, ids=["portals", "reviewer", "final_check"])
async def test_an_ending_without_a_close_look_is_answered_with_the_areas_skipped(
    tmp_path: Path, actor: Actor
) -> None:
    kit = team_of(tmp_path, actor, ENDING[actor], ENDING[actor])
    put(kit, WALLS, TOP_WALL)
    put(kit, LIGHTS, A_LIGHT)
    before = list(kit.team.items.items)

    ran = await run(kit, actor)

    (answer,) = results(kit, key(actor), 2)
    where = "the map" if actor == FINAL else "the tile"
    again = ENDING[actor].tool_requests[0].name
    assert answer.failed is False and not answer.images
    assert answer.text == (
        f"Not ended yet. 2 areas of {where} hold items that you were not shown closely, "
        "those with the most items first: columns 0 to 3, rows 0 to 1; columns 3 to 4, rows "
        "2 to 3. Look at each with crop_region or overlay_geometry at scale 1 or more: one "
        "picture at that scale shows up to 19 by 19 cells closely, and no area listed is "
        f"larger, or use {again} again: the next {again} ends your turn whatever you did."
    )
    assert (ran.outcome, ran.steps) == (ENDS_AS[actor], 2)
    assert kit.team.pushed_back[actor].areas == (Area(0, 0, 3, 1), Area(3, 2, 1, 1))
    assert kit.team.pushed_back[actor].more_areas == 0
    # Nothing was created, moved or removed by the answer.
    assert [(item.id, item.points) for item in kit.team.items.items] == [
        (item.id, item.points) for item in before
    ]


async def test_nothing_is_accepted_until_the_second_ending(tmp_path: Path) -> None:
    kit = team_of(tmp_path, REVIEWER, ACCEPT, turn(look(0, 0, 1, 1)), ACCEPT)
    put(kit, WALLS, TOP_WALL)

    ran = await run(kit, REVIEWER)

    accepted_at = [event.type for event in kit.events].index("items_accepted")
    assert (ran.outcome, ran.steps) == ("accepted", 3)
    assert len(kit.of(ItemsAccepted)) == 1
    assert accepted_at > [event.type for event in kit.events].index("tool_call")


async def test_the_second_ending_is_accepted_whatever_was_looked_at(tmp_path: Path) -> None:
    """Told once: the second ending is not answered again, though nothing was looked at."""
    kit = team_of(tmp_path, REVIEWER, ACCEPT, ACCEPT)
    put(kit, WALLS, TOP_WALL)

    ran = await run(kit, REVIEWER)

    assert (ran.outcome, ran.steps) == ("accepted", 2)
    assert len(feed_of_the_answer(kit)) == 1


async def test_the_answer_is_one_line_of_the_feed_that_can_be_left_out(tmp_path: Path) -> None:
    kit = team_of(tmp_path, REVIEWER, ACCEPT, ACCEPT)
    put(kit, WALLS, TOP_WALL)

    await run(kit, REVIEWER)

    assert feed_of_the_answer(kit) == [
        "Reviewer: 1 area with items was not shown closely; said before it ended."
    ]


async def test_the_line_is_left_out_when_the_part_has_no_room_and_the_answer_is_kept(
    tmp_path: Path,
) -> None:
    """The part has 2 lines: the first note is sent, the last line is held for the count."""
    short = team_of(tmp_path, REVIEWER, ACCEPT, ACCEPT, team={"feed_share_brief": 2})
    put(short, WALLS, TOP_WALL)

    await run(short, REVIEWER)

    assert feed_of_the_answer(short) == []
    assert short.team.budget.left_out == 2  # the answer's line, and the second ending's note
    assert short.team.pushed_back[REVIEWER].areas == (Area(0, 0, 3, 1),)


# --- nothing skipped --------------------------------------------------------------------------


@pytest.mark.parametrize("actor", LOOKERS, ids=["portals", "reviewer", "final_check"])
async def test_an_ending_with_nothing_on_the_map_ends_at_once(tmp_path: Path, actor: Actor) -> None:
    kit = team_of(tmp_path, actor, ENDING[actor])

    ran = await run(kit, actor)

    assert (ran.outcome, ran.steps) == (ENDS_AS[actor], 1)
    assert actor not in kit.team.pushed_back and feed_of_the_answer(kit) == []


async def test_an_ending_after_a_close_look_at_every_item_ends_at_once(tmp_path: Path) -> None:
    kit = team_of(tmp_path, REVIEWER, turn(look(0, 0, 3, 1), look(3, 2, 1, 1)), ACCEPT)
    put(kit, WALLS, TOP_WALL)
    put(kit, LIGHTS, A_LIGHT)

    ran = await run(kit, REVIEWER)

    assert (ran.outcome, ran.steps) == ("accepted", 2)
    assert REVIEWER not in kit.team.pushed_back


async def test_a_look_that_is_not_close_enough_does_not_count(tmp_path: Path) -> None:
    """A cell of 100 pixels: at scale 1 below a closeness of 150, at scale 2 above it."""
    close = {"close_look_px_per_cell": 150}
    coarse = team_of(
        sub(tmp_path, "a"), REVIEWER, turn(look(0, 0, 3, 1)), ACCEPT, ACCEPT, team=close
    )
    fine = team_of(sub(tmp_path, "b"), REVIEWER, turn(look(0, 0, 3, 1, 2.0)), ACCEPT, team=close)
    put(coarse, WALLS, TOP_WALL)
    put(fine, WALLS, TOP_WALL)

    assert (await run(coarse, REVIEWER)).steps == 3
    assert (await run(fine, REVIEWER)).steps == 2


async def test_a_look_with_the_items_drawn_counts_as_a_look(tmp_path: Path) -> None:
    drawn = ask(
        "overlay_geometry",
        note="The items, enlarged.",
        include_placed=True,
        region={"x": 0.0, "y": 0.0, "width": 3.0, "height": 1.0},
    )
    kit = team_of(tmp_path, REVIEWER, turn(drawn), ACCEPT)
    put(kit, WALLS, TOP_WALL)

    assert (await run(kit, REVIEWER)).steps == 2


async def test_only_the_cells_of_the_tile_are_asked_for(tmp_path: Path) -> None:
    tiles = [Tile(1, 0, 0, 2, 3, 1.0), Tile(2, 2, 0, 2, 3, 1.0)]
    second = Actor("reviewer", "tile", tile=2, round=1)
    kit = team_of(tmp_path, second, ACCEPT, ACCEPT, tiles=tiles)
    put(kit, Actor("walls", "tile", tile=2, round=1), TOP_WALL)

    await run(kit, second)

    assert kit.team.pushed_back[second].areas == (Area(2, 0, 1, 1),)


async def test_a_long_list_is_cut_short_and_says_how_many_more(tmp_path: Path) -> None:
    """A map of 19 cells in a row with a light source in every other one: ten areas."""
    kit = team_of(tmp_path, FINAL, END_CHECK, END_CHECK, image=image_bytes(1900, 100))
    for column in range(0, 19, 2):
        put(kit, LIGHTS, NewItem(f"l{column}", "light", ((column + 0.5, 0.5),)))

    await run(kit, FINAL)

    pushed = kit.team.pushed_back[FINAL]
    assert len(pushed.areas) == 8 and pushed.more_areas == 2
    assert pushed.areas[0] == Area(0, 0, 1, 1) and pushed.areas[-1] == Area(14, 0, 1, 1)
    text = said(kit, FINAL_CHECK_KEY, 2)
    assert text.startswith("Not ended yet. 10 areas of the map hold items")
    assert "columns 14 to 15, rows 0 to 1; and 2 more areas. Look at each with" in text


# --- handed over closely ----------------------------------------------------------------------


@pytest.mark.parametrize("actor", LOOKERS, ids=["portals", "reviewer", "final_check"])
async def test_a_tile_handed_over_closely_is_never_answered_for_looking(
    tmp_path: Path, actor: Actor
) -> None:
    """The map of the tests is handed over at 100 pixels a cell or more."""
    kit = team_of(tmp_path, actor, ENDING[actor])
    put(kit, WALLS, TOP_WALL)
    put(kit, LIGHTS, A_LIGHT)

    ran = await handed_and_run(kit, actor)

    assert (ran.outcome, ran.steps) == (ENDS_AS[actor], 1)
    assert actor not in kit.team.pushed_back


@pytest.mark.parametrize("actor", LOOKERS, ids=["portals", "reviewer", "final_check"])
async def test_a_hand_over_that_is_not_close_enough_is_answered(
    tmp_path: Path, actor: Actor
) -> None:
    kit = team_of(
        tmp_path, actor, ENDING[actor], ENDING[actor], team={"close_look_px_per_cell": 1000}
    )
    put(kit, WALLS, TOP_WALL)

    ran = await handed_and_run(kit, actor)

    # A cell of 1,000 pixels: one picture shows one cell closely, so each cell is an area.
    assert ran.steps == 2
    assert kit.team.pushed_back[actor].areas == (
        Area(0, 0, 1, 1),
        Area(1, 0, 1, 1),
        Area(2, 0, 1, 1),
    )


# --- the step limit ---------------------------------------------------------------------------


async def test_an_ending_at_the_last_step_ends_the_turn(tmp_path: Path) -> None:
    """Nothing could follow the answer, so it is not given: the tile is not failed by it."""
    kit = team_of(tmp_path, REVIEWER, ACCEPT, team={"steps_per_conversation": 1})
    put(kit, WALLS, TOP_WALL)

    ran = await run(kit, REVIEWER)

    assert (ran.outcome, ran.steps) == ("accepted", 1)
    assert REVIEWER not in kit.team.pushed_back


async def test_the_answer_gives_no_step_beyond_the_limit(tmp_path: Path) -> None:
    kit = team_of(
        tmp_path,
        REVIEWER,
        ACCEPT,
        turn(look(0, 0, 1, 1)),
        turn(look(1, 0, 1, 1)),
        team={"steps_per_conversation": 3},
    )
    put(kit, WALLS, TOP_WALL)

    ran = await run(kit, REVIEWER)

    assert (ran.outcome, ran.steps) == ("out_of_steps", 3)
    assert kit.of(ItemsAccepted) == []


# --- who is never answered --------------------------------------------------------------------


async def test_the_light_sources_role_and_a_send_back_are_never_answered(tmp_path: Path) -> None:
    lights = team_of(sub(tmp_path, "a"), LIGHTS, DONE)
    put(lights, WALLS, TOP_WALL)
    back = turn(
        ask("send_back", note="Not right.", fixes=[{"role": "walls", "what": "The top wall."}])
    )
    reviewer = team_of(sub(tmp_path, "b"), REVIEWER, back)
    put(reviewer, WALLS, TOP_WALL)

    assert (await run(lights, LIGHTS)).steps == 1
    assert (await run(reviewer, REVIEWER)).outcome == "sent_back"
    assert lights.team.pushed_back == {} and reviewer.team.pushed_back == {}


async def test_the_last_round_of_review_is_answered_like_any_other(tmp_path: Path) -> None:
    kit = team_of(tmp_path, LAST_REVIEW, ACCEPT, ACCEPT)
    put(kit, WALLS, TOP_WALL)

    assert (await run(kit, LAST_REVIEW)).steps == 2


# --- the walls role: ends that nearly meet ----------------------------------------------------

NEARLY = place_walls(wall("a", (0.0, 1.0), (2.0, 1.0)), wall("b", (2.1, 1.0), (2.1, 3.0)))
MEETING = place_walls(wall("a", (0.0, 1.0), (2.0, 1.0)), wall("b", (2.0, 1.0), (2.0, 3.0)))


async def test_the_walls_roles_first_done_is_answered_with_its_ends_that_nearly_meet(
    tmp_path: Path,
) -> None:
    kit = team_of(tmp_path, WALLS, turn(NEARLY), DONE, DONE)

    ran = await run(kit, WALLS)

    assert said(kit, key_of(WALLS), 3) == (
        "Not ended yet. 2 ends of your walls lie close to another wall without touching it: "
        "'a' at (2.0, 1.0), 0.1 cells from 'b'; 'b' at (2.1, 1.0), 0.1 cells from 'a'. "
        "join_endpoints closes them: use it on these walls and change them with its result, "
        "or use done again: the next done ends your turn whatever you did."
    )
    assert (ran.outcome, ran.steps) == ("done", 3)
    assert kit.team.pushed_back[WALLS].near_misses == (
        NearMiss("a", (2.0, 1.0), "b", approx(0.1)),
        NearMiss("b", (2.1, 1.0), "a", approx(0.1)),
    )
    assert kit.team.pushed_back[WALLS].areas == ()
    assert [(item.id, item.points) for item in kit.team.items.walls] == [
        ("a", ((0.0, 1.0), (2.0, 1.0))),
        ("b", ((2.1, 1.0), (2.1, 3.0))),
    ]
    assert feed_of_the_answer(kit) == [
        "Walls: 2 ends of walls nearly meet another wall; said before it ended."
    ]


async def test_walls_whose_ends_meet_end_at_the_first_done(tmp_path: Path) -> None:
    kit = team_of(tmp_path, WALLS, turn(MEETING), DONE)

    ran = await run(kit, WALLS)

    assert (ran.outcome, ran.steps) == ("done", 2) and kit.team.pushed_back == {}


async def test_the_distance_is_the_setting(tmp_path: Path) -> None:
    kit = team_of(tmp_path, WALLS, turn(NEARLY), DONE, team={"near_miss_cells": 0.05})

    assert (await run(kit, WALLS)).steps == 2


async def test_the_walls_role_is_not_asked_to_look_and_not_told_of_walls_it_did_not_place(
    tmp_path: Path,
) -> None:
    kit = team_of(tmp_path, WALLS, DONE)
    put(kit, FINAL, NewItem("x", "wall", ((0.0, 1.0), (2.0, 1.0))))
    put(kit, FINAL, NewItem("y", "wall", ((2.1, 1.0), (2.1, 3.0))))

    ran = await run(kit, WALLS)

    assert (ran.outcome, ran.steps) == ("done", 1) and kit.team.pushed_back == {}


async def test_an_end_of_its_own_near_a_wall_of_another_is_told(tmp_path: Path) -> None:
    kit = team_of(tmp_path, WALLS, turn(place_walls(wall("a", (0.0, 1.0), (2.0, 1.0)))), DONE, DONE)
    put(kit, FINAL, NewItem("y", "wall", ((2.1, 0.0), (2.1, 3.0))))

    await run(kit, WALLS)

    assert kit.team.pushed_back[WALLS].near_misses == (NearMiss("a", (2.0, 1.0), "y", approx(0.1)),)


async def test_what_a_conversation_was_shown_is_its_own(tmp_path: Path) -> None:
    """A later round's reviewer has seen nothing of what the first was shown."""
    kit = team_of(tmp_path, LAST_REVIEW, ACCEPT, ACCEPT)
    put(kit, WALLS, TOP_WALL)
    kit.team.looks[REVIEWER] = [CellRange(0, 0, 4, 3)]

    assert (await run(kit, LAST_REVIEW)).steps == 2


# --- the scale to ask for, and areas one picture shows (2026-12-14) ---------------------------


async def test_the_answer_states_the_scale_and_no_area_is_larger_than_one_picture_shows(
    tmp_path: Path,
) -> None:
    """Cells of 100 pixels and a closeness of 150: scale 1.5. A largest picture of 364
    pixels has 300 between its margins, room for 2 such cells: the wall's three cells are
    two areas."""
    kit = team_of(
        tmp_path,
        REVIEWER,
        ACCEPT,
        ACCEPT,
        team={"close_look_px_per_cell": 150},
        loaded={"model_image_max_px": 364},
    )
    put(kit, WALLS, TOP_WALL)

    await run(kit, REVIEWER)

    assert kit.team.pushed_back[REVIEWER].areas == (Area(0, 0, 2, 1), Area(2, 0, 1, 1))
    text = said(kit, key(REVIEWER), 2)
    assert "columns 0 to 2, rows 0 to 1; columns 2 to 3, rows 0 to 1." in text
    assert (
        "at scale 1.5 or more: one picture at that scale shows up to 2 by 2 cells closely" in text
    )


async def test_a_look_at_each_area_at_the_scale_stated_is_close_enough(tmp_path: Path) -> None:
    """What the answer asks for is enough: the areas looked at as stated, nothing is left."""
    given: dict[str, Any] = {
        "team": {"close_look_px_per_cell": 150},
        "loaded": {"model_image_max_px": 364},
    }
    looks = turn(look(0, 0, 2, 1, 1.5), look(2, 0, 1, 1, 1.5))
    kit = team_of(tmp_path, REVIEWER, looks, ACCEPT, **given)
    put(kit, WALLS, TOP_WALL)

    ran = await run(kit, REVIEWER)

    assert (ran.outcome, ran.steps) == ("accepted", 2) and REVIEWER not in kit.team.pushed_back


async def test_the_areas_with_the_most_items_are_first(tmp_path: Path) -> None:
    kit = team_of(tmp_path, REVIEWER, ACCEPT, ACCEPT)
    put(kit, WALLS, TOP_WALL)
    for number in range(3):
        put(kit, LIGHTS, NewItem(f"l{number}", "light", ((3.2 + number * 0.2, 2.5),)))

    await run(kit, REVIEWER)

    assert kit.team.pushed_back[REVIEWER].areas == (Area(3, 2, 1, 1), Area(0, 0, 3, 1))


# --- the final check of a segmented trace -----------------------------------------------------

TWO_TILES = [Tile(1, 0, 0, 3, 3, 1.0), Tile(2, 1, 0, 3, 3, 1.0)]


async def test_the_final_check_of_a_segmented_trace_is_not_answered_for_closeness(
    tmp_path: Path,
) -> None:
    """Every tile had its reviewer: the whole map is not asked for again."""
    kit = team_of(tmp_path, FINAL, END_CHECK, tiles=TWO_TILES)
    put(kit, WALLS, TOP_WALL)
    put(kit, LIGHTS, A_LIGHT)

    ran = await run(kit, FINAL)

    assert (ran.outcome, ran.steps) == ("check_ended", 1)
    assert FINAL not in kit.team.pushed_back and feed_of_the_answer(kit) == []


async def test_the_reviewer_of_a_segmented_trace_is_still_answered_for_closeness(
    tmp_path: Path,
) -> None:
    kit = team_of(tmp_path, REVIEWER, ACCEPT, ACCEPT, tiles=TWO_TILES)
    put(kit, WALLS, TOP_WALL)

    assert (await run(kit, REVIEWER)).steps == 2
    assert kit.team.pushed_back[REVIEWER].areas == (Area(0, 0, 3, 1),)


# --- doubles ----------------------------------------------------------------------------------

SEEN = turn(look(0, 0, 4, 3))
"""A close look at the whole map of these tests, so that only doubles are left to answer."""
OVER = NewItem("w2", "wall", ((1.5, 0.5), (3.5, 0.5)))
DOOR = NewItem("d1", "portal", ((1.0, 0.5), (2.0, 0.5)))
W1_W2 = Double("walls", "w1", "w2", (1.5, 0.5), (2.5, 0.5), 1.0)
D1_W1 = Double("portal_on_wall", "d1", "w1", (1.0, 0.5), (2.0, 0.5), 1.0)
D1_W2 = Double("portal_on_wall", "d1", "w2", (1.5, 0.5), (2.0, 0.5), 0.5)


@pytest.mark.parametrize("actor", [REVIEWER, FINAL], ids=["reviewer", "final_check"])
async def test_the_first_ending_is_answered_with_the_doubles_naming_both_items(
    tmp_path: Path, actor: Actor
) -> None:
    kit = team_of(tmp_path, actor, SEEN, ENDING[actor], ENDING[actor])
    put(kit, WALLS, TOP_WALL, OVER)
    put(kit, PORTALS, DOOR)
    before = [(item.id, item.points) for item in kit.team.items.items]

    ran = await run(kit, actor)

    again = ENDING[actor].tool_requests[0].name
    (answer,) = results(kit, key(actor), 3)
    assert answer.failed is False and answer.text == (
        "Not ended yet. 3 pairs of items lie on top of one another: wall 'w1' and wall 'w2' "
        "for 1.0 cells from (1.5, 0.5) to (2.5, 0.5); portal 'd1' on wall 'w1', which is not "
        "opened there, for 1.0 cells from (1.0, 0.5) to (2.0, 0.5); portal 'd1' on wall "
        "'w2', which is not opened there, for 0.5 cells from (1.5, 0.5) to (2.0, 0.5). "
        "Nothing was removed: decide for each pair what is right, and remove or change an "
        f"item or open the wall, or use {again} again: the next {again} ends your turn "
        "whatever you did."
    )
    assert (ran.outcome, ran.steps) == (ENDS_AS[actor], 3)
    pushed = kit.team.pushed_back[actor]
    assert pushed.doubles == (W1_W2, D1_W1, D1_W2) and pushed.more_doubles == 0
    assert pushed.areas == () and pushed.near_misses == ()
    who = "Reviewer" if actor == REVIEWER else "Orchestrator"
    assert feed_of_the_answer(kit) == [
        f"{who}: 3 pairs of items lie on top of one another; said before it ended."
    ]
    # The backend removes nothing: every item is where it was until the model decides.
    assert [(item.id, item.points) for item in kit.team.items.items] == before


async def test_two_portals_over_one_another_are_a_double(tmp_path: Path) -> None:
    kit = team_of(tmp_path, REVIEWER, SEEN, ACCEPT, ACCEPT)
    put(kit, PORTALS, DOOR, NewItem("d2", "portal", ((1.5, 0.5), (2.5, 0.5))))

    await run(kit, REVIEWER)

    assert kit.team.pushed_back[REVIEWER].doubles == (
        Double("portals", "d1", "d2", (1.5, 0.5), (2.0, 0.5), 0.5),
    )
    assert "1 pair of items lies on top of one another: portal 'd1' and portal 'd2' for 0.5" in (
        said(kit, key(REVIEWER), 3)
    )


async def test_a_double_and_an_area_not_seen_are_one_answer(tmp_path: Path) -> None:
    kit = team_of(tmp_path, REVIEWER, ACCEPT, ACCEPT)
    put(kit, WALLS, TOP_WALL, OVER)

    ran = await run(kit, REVIEWER)

    text = said(kit, key(REVIEWER), 2)
    assert text.startswith("Not ended yet. 1 area of the tile holds items that you were not")
    assert "no area listed is larger. 1 pair of items lies on top of one another: wall" in text
    assert text.endswith(
        "or use accept_tile again: the next accept_tile ends your turn whatever you did."
    )
    assert ran.steps == 2
    pushed = kit.team.pushed_back[REVIEWER]
    assert pushed.areas == (Area(0, 0, 4, 1),) and pushed.doubles == (W1_W2,)
    assert feed_of_the_answer(kit) == [
        "Reviewer: 1 area with items was not shown closely, and 1 pair of items lies on top "
        "of one another; said before it ended."
    ]


async def test_the_second_ending_is_accepted_with_the_double_still_there(tmp_path: Path) -> None:
    kit = team_of(tmp_path, REVIEWER, SEEN, ACCEPT, ACCEPT)
    put(kit, WALLS, TOP_WALL, OVER)

    ran = await run(kit, REVIEWER)

    assert (ran.outcome, ran.steps) == ("accepted", 3)
    assert [wall.id for wall in kit.team.items.walls] == ["w1", "w2"]


async def test_the_distance_of_a_double_is_the_near_miss_setting(tmp_path: Path) -> None:
    beside = NewItem("w2", "wall", ((0.5, 0.7), (2.5, 0.7)))
    narrow = team_of(sub(tmp_path, "a"), REVIEWER, SEEN, ACCEPT)
    wide = team_of(
        sub(tmp_path, "b"), REVIEWER, SEEN, ACCEPT, ACCEPT, team={"near_miss_cells": 0.25}
    )
    put(narrow, WALLS, TOP_WALL, beside)
    put(wide, WALLS, TOP_WALL, beside)

    assert (await run(narrow, REVIEWER)).steps == 2
    assert (await run(wide, REVIEWER)).steps == 3


async def test_the_reviewer_is_told_only_of_doubles_inside_its_tile(tmp_path: Path) -> None:
    """The right tile, columns 2 to 4: a double in columns 0 to 1.5 is another tile's."""
    tiles = [Tile(1, 0, 0, 2, 3, 1.0), Tile(2, 2, 0, 2, 3, 1.0)]
    second = Actor("reviewer", "tile", tile=2, round=1)
    left = Actor("walls", "tile", tile=1, round=1)
    kit = team_of(tmp_path, second, turn(look(2, 0, 2, 3)), ACCEPT, tiles=tiles)
    put(kit, left, NewItem("a", "wall", ((0.0, 2.0), (1.5, 2.0))))
    put(kit, left, NewItem("b", "wall", ((0.5, 2.0), (1.5, 2.0))))

    assert (await run(kit, second)).steps == 2 and second not in kit.team.pushed_back


async def test_a_double_with_an_earlier_tiles_item_inside_the_tile_is_told(tmp_path: Path) -> None:
    """The tavern's tile 4: its wall over a door of tile 3 that lies in the overlap."""
    tiles = [Tile(1, 0, 0, 3, 3, 1.0), Tile(2, 1, 0, 3, 3, 1.0)]
    second = Actor("reviewer", "tile", tile=2, round=1)
    kit = team_of(tmp_path, second, turn(look(1, 0, 3, 3)), ACCEPT, ACCEPT, tiles=tiles)
    put(kit, Actor("portals", "tile", tile=1, round=1), DOOR)
    put(kit, Actor("walls", "tile", tile=2, round=1), OVER)

    await run(kit, second)

    assert kit.team.pushed_back[second].doubles == (D1_W2,)


async def test_a_long_list_of_doubles_is_cut_short_and_says_how_many_more(tmp_path: Path) -> None:
    """Five walls on one line: ten pairs."""
    kit = team_of(tmp_path, REVIEWER, SEEN, ACCEPT, ACCEPT)
    put(kit, WALLS, *[NewItem(f"w{n}", "wall", ((0.5, 0.5), (2.5, 0.5))) for n in range(5)])

    await run(kit, REVIEWER)

    pushed = kit.team.pushed_back[REVIEWER]
    assert len(pushed.doubles) == 8 and pushed.more_doubles == 2
    text = said(kit, key(REVIEWER), 3)
    assert text.startswith("Not ended yet. 10 pairs of items lie on top of one another: ")
    assert "; and 2 more pairs. Nothing was removed" in text


async def test_the_portals_and_the_walls_role_are_not_answered_with_doubles(tmp_path: Path) -> None:
    portals = team_of(sub(tmp_path, "a"), PORTALS, SEEN, DONE)
    walls = team_of(sub(tmp_path, "b"), WALLS, DONE)
    for kit in (portals, walls):
        put(kit, WALLS, TOP_WALL, NewItem("w2", "wall", ((0.5, 0.5), (2.5, 0.5))))

    assert (await run(portals, PORTALS)).steps == 2
    assert (await run(walls, WALLS)).steps == 1
    assert portals.team.pushed_back == {} and walls.team.pushed_back == {}


async def test_the_final_check_of_a_segmented_trace_is_still_answered_for_doubles(
    tmp_path: Path,
) -> None:
    kit = team_of(tmp_path, FINAL, END_CHECK, END_CHECK, tiles=TWO_TILES)
    put(kit, WALLS, TOP_WALL, OVER)

    ran = await run(kit, FINAL)

    assert ran.steps == 2
    pushed = kit.team.pushed_back[FINAL]
    assert pushed.doubles == (W1_W2,) and pushed.areas == ()
    assert "not shown closely" not in said(kit, FINAL_CHECK_KEY, 2)


# --- the final check's near misses ------------------------------------------------------------

NEAR_A = NewItem("a", "wall", ((0.0, 1.0), (2.0, 1.0)))
NEAR_B = NewItem("b", "wall", ((2.1, 1.0), (2.1, 3.0)))


@pytest.mark.parametrize("tiles", [None, TWO_TILES], ids=["unsegmented", "segmented"])
async def test_the_final_check_is_answered_with_the_near_misses_of_the_whole_map(
    tmp_path: Path, tiles: list[Tile] | None
) -> None:
    given: dict[str, Any] = {} if tiles is None else {"tiles": tiles}
    kit = team_of(tmp_path, FINAL, SEEN, END_CHECK, END_CHECK, **given)
    put(kit, WALLS, NEAR_A, NEAR_B)

    ran = await run(kit, FINAL)

    assert said(kit, FINAL_CHECK_KEY, 3) == (
        "Not ended yet. 2 ends of walls lie close to another wall without touching it: 'a' "
        "at (2.0, 1.0), 0.1 cells from 'b'; 'b' at (2.1, 1.0), 0.1 cells from 'a'. "
        "join_endpoints closes them: use it on these walls and change them with its result, "
        "or use end_check again: the next end_check ends your turn whatever you did."
    )
    assert ran.steps == 3
    pushed = kit.team.pushed_back[FINAL]
    assert pushed.near_misses == (
        NearMiss("a", (2.0, 1.0), "b", approx(0.1)),
        NearMiss("b", (2.1, 1.0), "a", approx(0.1)),
    )
    assert feed_of_the_answer(kit) == [
        "Orchestrator: 2 ends of walls nearly meet another wall; said before it ended."
    ]


async def test_the_reviewer_is_not_answered_with_near_misses(tmp_path: Path) -> None:
    kit = team_of(tmp_path, REVIEWER, SEEN, ACCEPT)
    put(kit, WALLS, NEAR_A, NEAR_B)

    assert (await run(kit, REVIEWER)).steps == 2 and kit.team.pushed_back == {}


# --- one door in two pieces (spec FR-020a) ----------------------------------------------------

HALF_A = NewItem("d1", "portal", ((1.0, 0.5), (2.0, 0.5)))
HALF_B = NewItem("d2", "portal", ((2.0, 0.5), (3.0, 0.5)))
PIECES = Double("portals_end_to_end", "d1", "d2", (2.0, 0.5), (2.0, 0.5), 0.0)


@pytest.mark.parametrize("actor", [REVIEWER, FINAL], ids=["reviewer", "final_check"])
async def test_two_portals_end_to_end_on_one_line_are_told_as_one_door_in_two_pieces(
    tmp_path: Path, actor: Actor
) -> None:
    kit = team_of(tmp_path, actor, SEEN, ENDING[actor], ENDING[actor])
    put(kit, PORTALS, HALF_A, HALF_B)

    ran = await run(kit, actor)

    again = ENDING[actor].tool_requests[0].name
    assert said(kit, key(actor), 3) == (
        "Not ended yet. 1 pair of portals touches end to end on one line: portal 'd1' and "
        "portal 'd2' at (2.0, 0.5). Such a pair is one door in two pieces: make it one "
        f"portal, unless the map draws two leaves, or use {again} again: the next {again} "
        "ends your turn whatever you did."
    )
    assert ran.steps == 3
    assert kit.team.pushed_back[actor].doubles == (PIECES,)
    assert len(kit.team.items.portals) == 2  # nothing was joined by the backend
    who = "Reviewer" if actor == REVIEWER else "Orchestrator"
    assert feed_of_the_answer(kit) == [
        f"{who}: 1 pair of portals touches end to end; said before it ended."
    ]


async def test_an_overlap_and_a_door_in_two_pieces_are_one_answer(tmp_path: Path) -> None:
    kit = team_of(tmp_path, REVIEWER, SEEN, ACCEPT, ACCEPT)
    put(kit, WALLS, TOP_WALL, OVER)
    put(kit, PORTALS, NewItem("d1", "portal", ((1.0, 2.5), (2.0, 2.5))))
    put(kit, PORTALS, NewItem("d2", "portal", ((2.0, 2.5), (3.0, 2.5))))

    await run(kit, REVIEWER)

    text = said(kit, key(REVIEWER), 3)
    assert (
        "an item or open the wall. 1 pair of portals touches end to end on one line: portal "
        "'d1' and portal 'd2' at (2.0, 2.5). Such a pair" in text
    )
    assert [d.kind for d in kit.team.pushed_back[REVIEWER].doubles] == [
        "walls",
        "portals_end_to_end",
    ]
    assert feed_of_the_answer(kit) == [
        "Reviewer: 1 pair of items lies on top of one another, and 1 pair of portals touches "
        "end to end; said before it ended."
    ]
