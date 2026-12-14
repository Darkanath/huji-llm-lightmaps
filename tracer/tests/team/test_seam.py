"""A seam between two tiles (orchestrated trace, T042; spec FR-018, FR-019, FR-019a; the
team's actions contract, "An ending that skipped something").

The map of these tests, 4 by 3 cells of 100 pixels, cut by hand into a left tile (columns 0
to 3) and a right tile (columns 1 to 4): they share columns 1 to 3. The left tile is traced;
the walls role of the right tile is at work.
"""

from pathlib import Path
from typing import Any, cast

import pytest

from tests.replay.adapter import ask, turn
from tests.replay.kit import CELL, TeamKit, build_team, picture_size, play
from tests.replay.scripted import key_of
from tests.team.test_conversation import place_walls, put, said, wall
from tests.team.test_handover import SAID_IN_THE_FEED, TOO_LARGE
from tracer.adapters.base import UserEntry
from tracer.contract.models import Reasoning
from tracer.fixed import VIEW_MARGIN_PX
from tracer.team.actor import Actor
from tracer.team.checks import Bounds
from tracer.team.conversation import Ran, run_conversation
from tracer.team.handover import hand_over
from tracer.team.looked import NearMiss, Unconnected, unconnected_ends
from tracer.team.state import Brief
from tracer.team.tiles import Tile
from tracer.trace.items import NewItem

approx = cast(Any, pytest.approx)
LEFT, RIGHT = Tile(1, 0, 0, 3, 3, 2.0), Tile(2, 1, 0, 3, 3, 2.0)
TILES = [LEFT, RIGHT]
WALLS_LEFT = Actor("walls", "tile", tile=1, round=1)
PORTALS_LEFT = Actor("portals", "tile", tile=1, round=1)
WALLS_RIGHT = Actor("walls", "tile", tile=2, round=1)
BRIEF = Brief("Ink.", "Black.", "Gaps.", "Dots.", "Tables.")
DONE = turn(ask("done", note="All placed."))
NO_CANDIDATES = {"hand_over_candidates": False}

# The left tile's wall along row 1 ends inside the right tile, at (2.5, 1.0).
ACROSS = NewItem("t1-w1", "wall", ((0.0, 1.0), (2.5, 1.0)))
TOUCHING = 1e-6
RIGHT_BOUNDS = Bounds(1, 0, 3, 3)


def seam(tmp_path: Path, *turns: Any, **given: Any) -> TeamKit:
    kit = build_team(tmp_path, {key_of(WALLS_RIGHT): list(turns)}, tiles=TILES, **given)
    put(kit, WALLS_LEFT, ACROSS)
    return kit


async def run(kit: TeamKit) -> Ran:
    return await play(
        run_conversation(
            kit.team, WALLS_RIGHT, system="Walls.", hand_over=UserEntry(text="The tile.")
        ),
        kit.clock,
    )


# --- the measuring (pure) ---------------------------------------------------------------------


def test_an_end_of_an_earlier_tiles_wall_inside_the_tile_with_nothing_at_it_is_unconnected() -> (
    None
):
    earlier = [("a", (0.0, 1.0), (2.5, 1.0))]

    assert unconnected_ends(earlier, earlier, [], within=RIGHT_BOUNDS, touching=TOUCHING) == [
        Unconnected("a", (2.5, 1.0))
    ]


def test_an_end_outside_the_tile_is_not_this_tiles_to_connect() -> None:
    earlier = [("a", (0.0, 1.0), (0.5, 1.0)), ("b", (0.5, 2.0), (1.0, 2.0))]

    # (1.0, 2.0) lies on the tile's edge, which is inside it.
    assert unconnected_ends(earlier, earlier, [], within=RIGHT_BOUNDS, touching=TOUCHING) == [
        Unconnected("b", (1.0, 2.0))
    ]


def test_an_end_with_a_walls_end_at_it_or_a_wall_passing_through_it_is_connected() -> None:
    a = ("a", (0.0, 1.0), (2.5, 1.0))
    on = ("on", (2.5, 1.0), (4.0, 1.0))
    through = ("through", (2.5, 0.0), (2.5, 3.0))

    assert unconnected_ends([a], [a, on], [], within=Bounds(2, 0, 1, 3), touching=TOUCHING) == []
    assert (
        unconnected_ends([a], [a, through], [], within=Bounds(2, 0, 1, 3), touching=TOUCHING) == []
    )


def test_an_end_with_a_portals_end_at_it_is_connected_and_a_portal_passing_by_is_not() -> None:
    a = ("a", (0.0, 1.0), (2.5, 1.0))
    door = ("door", (2.5, 1.0), (3.0, 1.0))
    crossing = ("crossing", (2.5, 0.5), (2.5, 1.5))
    here = Bounds(2, 0, 1, 3)

    assert unconnected_ends([a], [a], [door], within=here, touching=TOUCHING) == []
    assert unconnected_ends([a], [a], [crossing], within=here, touching=TOUCHING) == [
        Unconnected("a", (2.5, 1.0))
    ]


def test_ends_are_given_in_the_order_of_the_walls_first_end_first() -> None:
    walls = [("b", (3.0, 2.0), (1.5, 2.0)), ("a", (2.0, 0.5), (2.0, 1.5))]

    assert unconnected_ends(walls, walls, [], within=RIGHT_BOUNDS, touching=TOUCHING) == [
        Unconnected("b", (3.0, 2.0)),
        Unconnected("b", (1.5, 2.0)),
        Unconnected("a", (2.0, 0.5)),
        Unconnected("a", (2.0, 1.5)),
    ]


# --- the hand-over of a later tile ------------------------------------------------------------


async def test_the_walls_role_is_handed_its_tile_enlarged_with_earlier_walls_drawn_and_listed(
    tmp_path: Path,
) -> None:
    kit = seam(tmp_path, team=NO_CANDIDATES)

    entry = await play(hand_over(kit.team, WALLS_RIGHT, brief=BRIEF), kit.clock)

    crop, overlay = kit.toolbox.calls
    region = {"x_px": 1 * CELL, "y_px": 0, "width_px": 3 * CELL, "height_px": 3 * CELL}
    assert (crop.tool, crop.arguments["region"], crop.arguments["scale"]) == (
        "crop_region",
        region,
        2.0,
    )
    assert (overlay.tool, overlay.arguments["region"], overlay.arguments["scale"]) == (
        "overlay_geometry",
        region,
        2.0,
    )
    # Positions are in cells of the whole map, also in what is drawn.
    assert overlay.arguments["geometry"]["walls"] == [
        {"id": "t1-w1", "a": {"x": 0.0, "y": 1.0}, "b": {"x": 2.5, "y": 1.0}}
    ]
    side = 3 * CELL * 2 + 2 * VIEW_MARGIN_PX
    assert [picture_size(picture) for picture in entry.images] == [(side, side)] * 2
    assert "This tile covers columns 1 to 4 and rows 0 to 3" in entry.text
    assert "columns 1.00 to 4.00 and rows 0.00 to 3.00" in entry.text
    assert "- t1-w1: (0.0, 1.0) to (2.5, 1.0), of an earlier tile" in entry.text
    assert (
        "Where a wall of an earlier tile goes on in this tile, start your wall exactly at "
        "its end." in entry.text
    )


async def test_a_wall_of_an_earlier_tile_that_does_not_reach_the_tile_is_not_handed_over(
    tmp_path: Path,
) -> None:
    kit = build_team(tmp_path, {}, tiles=TILES, team=NO_CANDIDATES)
    put(kit, WALLS_LEFT, NewItem("t1-far", "wall", ((0.0, 2.0), (0.5, 2.0))))

    entry = await play(hand_over(kit.team, WALLS_RIGHT, brief=BRIEF), kit.clock)

    assert "t1-far" not in entry.text and "No wall is placed inside this tile yet." in entry.text
    assert "start your wall exactly" not in entry.text
    assert [call.tool for call in kit.toolbox.calls] == ["crop_region"]


async def test_the_first_tile_is_told_nothing_of_earlier_tiles(tmp_path: Path) -> None:
    kit = build_team(tmp_path, {}, tiles=TILES, team=NO_CANDIDATES)
    put(kit, WALLS_LEFT, ACROSS)

    entry = await play(hand_over(kit.team, WALLS_LEFT, brief=BRIEF, sent_back={}), kit.clock)

    assert "- t1-w1: (0.0, 1.0) to (2.5, 1.0)\n" in entry.text + "\n"
    assert "of an earlier tile" not in entry.text
    assert "start your wall exactly" not in entry.text


# --- the walls role's first done --------------------------------------------------------------


async def test_the_first_done_is_answered_with_the_unconnected_ends_of_earlier_tiles(
    tmp_path: Path,
) -> None:
    kit = seam(tmp_path, DONE, DONE)

    ran = await run(kit)

    assert said(kit, key_of(WALLS_RIGHT), 2) == (
        "Not ended yet. 1 end of a wall of an earlier tile lies inside this tile with nothing "
        "connected to it: 't1-w1' at (2.5, 1.0). Where such a wall goes on in this tile, "
        "start your wall exactly at its end, or use done again: the next done ends your "
        "turn whatever you did."
    )
    assert (ran.outcome, ran.steps) == ("done", 2)
    pushed = kit.team.pushed_back[WALLS_RIGHT]
    assert pushed.unconnected == (Unconnected("t1-w1", (2.5, 1.0)),)
    assert pushed.more_unconnected == 0 and pushed.near_misses == ()
    assert [line.text for line in kit.of(Reasoning) if "before it ended" in line.text] == [
        "Walls, tile 2: 1 end of an earlier tile's wall has nothing connected; said before "
        "it ended."
    ]
    # Reported only: the earlier wall is as it was.
    assert kit.team.items.item_with_id("t1-w1").points == ((0.0, 1.0), (2.5, 1.0))  # pyright: ignore[reportOptionalMemberAccess]


async def test_a_wall_continued_exactly_at_the_end_connects_and_the_first_done_ends(
    tmp_path: Path,
) -> None:
    """Spec, User Story 3: a wall continued across a seam ends exactly on its neighbour."""
    kit = seam(tmp_path, turn(place_walls(wall("t2-w1", (2.5, 1.0), (4.0, 1.0)))), DONE)

    ran = await run(kit)

    assert (ran.outcome, ran.steps) == ("done", 2) and kit.team.pushed_back == {}
    earlier, continued = kit.team.items.walls
    assert earlier.b == continued.a == (2.5, 1.0)
    assert (earlier.tile, continued.tile) == (1, 2)


async def test_a_wall_that_stops_short_of_the_end_is_both_a_near_miss_and_unconnected(
    tmp_path: Path,
) -> None:
    """One answer with both lists: there is one mechanism (spec FR-019, FR-019a)."""
    kit = seam(tmp_path, turn(place_walls(wall("t2-w1", (2.6, 1.0), (4.0, 1.0)))), DONE, DONE)

    ran = await run(kit)

    assert said(kit, key_of(WALLS_RIGHT), 3) == (
        "Not ended yet. 1 end of your walls lies close to another wall without touching it: "
        "'t2-w1' at (2.6, 1.0), 0.1 cells from 't1-w1'. join_endpoints closes them: use it "
        "on these walls and change them with its result. 1 end of a wall of an earlier tile "
        "lies inside this tile with nothing connected to it: 't1-w1' at (2.5, 1.0). Where "
        "such a wall goes on in this tile, start your wall exactly at its end, or use done "
        "again: the next done ends your turn whatever you did."
    )
    assert ran.steps == 3
    pushed = kit.team.pushed_back[WALLS_RIGHT]
    assert pushed.near_misses == (NearMiss("t2-w1", (2.6, 1.0), "t1-w1", approx(0.1)),)
    assert pushed.unconnected == (Unconnected("t1-w1", (2.5, 1.0)),)
    assert [line.text for line in kit.of(Reasoning) if "before it ended" in line.text] == [
        "Walls, tile 2: 1 end of walls nearly meets another wall, and 1 end of an earlier "
        "tile's wall has nothing connected; said before it ended."
    ]


async def test_an_end_at_a_portal_of_the_earlier_tile_is_connected_and_the_portals_free_end_is_told(
    tmp_path: Path,
) -> None:
    """The castle's hall: tile 1's wall ends at its door, and the door's far end, inside
    tile 2, is where tile 2's wall is to go on (spec FR-019)."""
    kit = seam(tmp_path, DONE, DONE)
    put(kit, PORTALS_LEFT, NewItem("t1-door", "portal", ((2.5, 1.0), (3.0, 1.0))))

    ran = await run(kit)

    assert said(kit, key_of(WALLS_RIGHT), 2) == (
        "Not ended yet. 1 end of a portal of an earlier tile lies inside this tile with "
        "nothing connected to it: portal 't1-door' at (3.0, 1.0). Where a wall goes on from "
        "such an end in this tile, start your wall exactly at it, or use done again: the "
        "next done ends your turn whatever you did."
    )
    assert ran.steps == 2
    assert kit.team.pushed_back[WALLS_RIGHT].unconnected == (
        Unconnected("t1-door", (3.0, 1.0), "portal"),
    )
    assert [line.text for line in kit.of(Reasoning) if "before it ended" in line.text] == [
        "Walls, tile 2: 1 end of an earlier tile's portal has nothing connected; said before "
        "it ended."
    ]


async def test_a_wall_started_at_the_portals_free_end_connects_it(tmp_path: Path) -> None:
    kit = seam(tmp_path, turn(place_walls(wall("t2-w1", (3.0, 1.0), (4.0, 1.0)))), DONE)
    put(kit, PORTALS_LEFT, NewItem("t1-door", "portal", ((2.5, 1.0), (3.0, 1.0))))

    assert (await run(kit)).steps == 2 and kit.team.pushed_back == {}


async def test_ends_of_a_wall_and_of_a_portal_are_one_list_each_named_by_its_kind(
    tmp_path: Path,
) -> None:
    kit = seam(tmp_path, DONE, DONE)
    put(kit, PORTALS_LEFT, NewItem("t1-door", "portal", ((1.5, 2.0), (2.0, 2.0))))

    await run(kit)

    assert (
        "3 ends of walls and portals of earlier tiles lie inside this tile with nothing "
        "connected to them: wall 't1-w1' at (2.5, 1.0); portal 't1-door' at (1.5, 2.0); "
        "portal 't1-door' at (2.0, 2.0). Where a wall goes on from such an end in this tile, "
        "start your wall exactly at it, or use done again" in said(kit, key_of(WALLS_RIGHT), 2)
    )
    assert [line.text for line in kit.of(Reasoning) if "before it ended" in line.text] == [
        "Walls, tile 2: 3 ends of earlier tiles' walls and portals have nothing connected; "
        "said before it ended."
    ]


def test_a_free_end_of_an_earlier_tiles_portal_is_unconnected_unless_something_is_at_it() -> None:
    wall_a = ("a", (0.0, 1.0), (2.5, 1.0))
    door = ("door", (2.5, 1.0), (3.0, 1.0))
    next_door = ("next", (3.0, 1.0), (3.5, 1.0))
    through = ("through", (3.0, 0.0), (3.0, 2.0))
    here = Bounds(2, 0, 2, 3)

    def found(walls: Any, portals: Any) -> Any:
        return unconnected_ends(
            [], walls, portals, earlier_portals=[door], within=here, touching=TOUCHING
        )

    assert found([wall_a], [door]) == [Unconnected("door", (3.0, 1.0), "portal")]
    assert found([wall_a, through], [door]) == []
    assert found([wall_a], [door, next_door]) == []
    # Outside the tile it is not this tile's to connect.
    assert (
        unconnected_ends(
            [],
            [wall_a],
            [door],
            earlier_portals=[door],
            within=Bounds(0, 0, 2.6, 3),
            touching=TOUCHING,
        )
        == []
    )


async def test_an_end_outside_the_tile_and_an_end_of_its_own_wall_are_not_listed(
    tmp_path: Path,
) -> None:
    kit = build_team(
        tmp_path,
        {key_of(WALLS_RIGHT): [turn(place_walls(wall("t2-alone", (2.0, 2.0), (3.0, 2.0)))), DONE]},
        tiles=TILES,
    )
    put(kit, WALLS_LEFT, NewItem("t1-far", "wall", ((0.0, 2.5), (0.5, 2.5))))

    ran = await run(kit)

    assert (ran.outcome, ran.steps) == ("done", 2) and kit.team.pushed_back == {}


async def test_the_walls_role_of_the_first_tile_is_told_of_no_earlier_tile(tmp_path: Path) -> None:
    kit = build_team(tmp_path, {key_of(WALLS_LEFT): [DONE]}, tiles=TILES)
    put(kit, WALLS_RIGHT, NewItem("t2-w9", "wall", ((1.5, 2.0), (4.0, 2.0))))

    ran = await play(
        run_conversation(kit.team, WALLS_LEFT, system="Walls.", hand_over=UserEntry(text="T")),
        kit.clock,
    )

    assert (ran.outcome, ran.steps) == ("done", 1)


async def test_a_wall_placed_by_the_final_check_is_not_an_earlier_tiles(tmp_path: Path) -> None:
    kit = build_team(tmp_path, {key_of(WALLS_RIGHT): [DONE]}, tiles=TILES)
    put(kit, Actor("orchestrator", "final_check"), NewItem("x", "wall", ((1.5, 2.0), (3.0, 2.0))))

    assert (await run(kit)).steps == 1


async def test_a_long_list_of_unconnected_ends_is_cut_short(tmp_path: Path) -> None:
    kit = build_team(tmp_path, {key_of(WALLS_RIGHT): [DONE, DONE]}, tiles=TILES)
    for index in range(5):
        y = 0.25 + index * 0.5
        put(kit, WALLS_LEFT, NewItem(f"t1-s{index}", "wall", ((1.5, y), (2.5, y))))

    await run(kit)

    pushed = kit.team.pushed_back[WALLS_RIGHT]
    assert len(pushed.unconnected) == 8 and pushed.more_unconnected == 2
    text = said(kit, key_of(WALLS_RIGHT), 2)
    assert text.startswith("Not ended yet. 10 ends of walls of earlier tiles lie inside this tile")
    assert "'t1-s3' at (2.5, 1.75); and 2 more ends. Where such a wall" in text


# --- the portals and the light sources of an earlier tile (spec FR-021a) ----------------------

LIGHTS_LEFT = Actor("lights", "tile", tile=1, round=1)
PORTALS_RIGHT = Actor("portals", "tile", tile=2, round=1)
LIGHTS_RIGHT = Actor("lights", "tile", tile=2, round=1)
T1_DOOR = NewItem("t1-door", "portal", ((2.5, 1.0), (3.0, 1.0)))
T1_TORCH = NewItem("t1-torch", "light", ((2.5, 2.5),))
REGION = {"x_px": 1 * CELL, "y_px": 0, "width_px": 3 * CELL, "height_px": 3 * CELL}
ALREADY_PLACED = (
    "The {things} of an earlier tile are already placed and are drawn in the picture. Do "
    "not place them again."
)


async def handed(kit: TeamKit, actor: Actor, **more: Any) -> UserEntry:
    return await play(hand_over(kit.team, actor, brief=BRIEF, **more), kit.clock)


async def test_the_portals_role_is_handed_the_portals_of_earlier_tiles_drawn_listed_and_marked(
    tmp_path: Path,
) -> None:
    kit = seam(tmp_path)
    put(kit, PORTALS_LEFT, T1_DOOR)

    entry = await handed(kit, PORTALS_RIGHT)

    (overlay,) = kit.toolbox.calls
    assert (overlay.tool, overlay.arguments["region"]) == ("overlay_geometry", REGION)
    assert [w["id"] for w in overlay.arguments["geometry"]["walls"]] == ["t1-w1"]
    assert overlay.arguments["geometry"]["doors"] == [
        {"id": "t1-door", "a": {"x": 2.5, "y": 1.0}, "b": {"x": 3.0, "y": 1.0}}
    ]
    assert len(entry.images) == 1
    assert (
        "Picture 1: the tile with every wall inside it, and the portals already placed, "
        "drawn and labelled." in entry.text
    )
    assert "Portals already placed inside this tile:" in entry.text
    assert "- t1-door: (2.5, 1.0) to (3.0, 1.0), of an earlier tile" in entry.text
    assert ALREADY_PLACED.format(things="portals") in entry.text


async def test_the_portals_role_is_told_which_edges_of_its_tile_are_edges_of_the_map(
    tmp_path: Path,
) -> None:
    """The right tile, columns 1 to 4 of 4 and every row: only its left edge is a seam."""
    kit = seam(tmp_path)

    right = await handed(kit, PORTALS_RIGHT)
    left = await handed(kit, PORTALS_LEFT)

    assert (
        "The top, right and bottom edges of this tile are edges of the map. Its left edge is "
        "not: do not place a door, window or gate that reaches it; the neighbouring tile "
        "shows it whole and places it." in right.text
    )
    assert (
        "The left, top and bottom edges of this tile are edges of the map. Its right edge is "
        "not: do not place" in left.text
    )


async def test_a_tile_in_the_middle_and_a_tile_that_is_the_whole_map_are_told_so(
    tmp_path: Path,
) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    inner = build_team(tmp_path / "a", {}, tiles=[Tile(1, 1, 1, 2, 1, 1.0)])
    whole = build_team(tmp_path / "b", {}, tiles=[Tile(1, 0, 0, 4, 3, 1.0)])
    actor = Actor("portals", "tile", tile=1, round=1)

    assert (
        "No edge of this tile is an edge of the map: do not place a door, window or gate "
        "that reaches an edge; the neighbouring tile shows it whole and places it."
        in (await handed(inner, actor)).text
    )
    text = (await handed(whole, actor)).text
    assert "Every edge of this tile is an edge of the map." in text
    assert "neighbouring tile" not in text


REVIEWER_RIGHT = Actor("reviewer", "tile", tile=2, round=1)


async def test_the_reviewer_is_told_which_edges_of_its_tile_are_edges_of_the_map(
    tmp_path: Path,
) -> None:
    """Spec FR-020a holds for the reviewer too: it neither opens a wall at an opening that
    reaches an inner edge nor sends one back to be placed."""
    kit = seam(tmp_path, team=NO_CANDIDATES)

    text = (await handed(kit, REVIEWER_RIGHT)).text

    assert (
        "The top, right and bottom edges of this tile are edges of the map. Its left edge is "
        "not: do not open a wall at a door, window or gate that reaches it, nor send it back "
        "to be placed; the neighbouring tile shows it whole and places it." in text
    )


async def test_the_reviewer_of_a_tile_that_is_the_whole_map_is_told_so(tmp_path: Path) -> None:
    whole = build_team(tmp_path, {}, tiles=[Tile(1, 0, 0, 4, 3, 1.0)])

    text = (await handed(whole, Actor("reviewer", "tile", tile=1, round=1))).text

    assert "Every edge of this tile is an edge of the map." in text
    assert "neighbouring tile" not in text


async def test_only_the_portals_role_and_the_reviewer_are_told_of_the_edges(
    tmp_path: Path,
) -> None:
    kit = seam(tmp_path, team=NO_CANDIDATES)

    for actor in (WALLS_RIGHT, LIGHTS_RIGHT):
        assert "edges of the map" not in (await handed(kit, actor)).text


async def test_a_portal_of_an_earlier_tile_is_drawn_also_where_no_wall_is(tmp_path: Path) -> None:
    kit = build_team(tmp_path, {}, tiles=TILES)
    put(kit, PORTALS_LEFT, T1_DOOR)

    entry = await handed(kit, PORTALS_RIGHT)

    (overlay,) = kit.toolbox.calls
    assert overlay.tool == "overlay_geometry"
    assert [d["id"] for d in overlay.arguments["geometry"]["doors"]] == ["t1-door"]
    assert (
        "walls" not in overlay.arguments["geometry"] or not overlay.arguments["geometry"]["walls"]
    )
    assert "Picture 1: the tile with the portals already placed, drawn and labelled." in entry.text
    assert "No wall is placed inside this tile." in entry.text


async def test_a_portal_of_an_earlier_tile_that_does_not_reach_the_tile_is_not_handed_over(
    tmp_path: Path,
) -> None:
    kit = seam(tmp_path)
    put(kit, PORTALS_LEFT, NewItem("t1-far", "portal", ((0.0, 2.0), (0.5, 2.0))))

    entry = await handed(kit, PORTALS_RIGHT)

    (overlay,) = kit.toolbox.calls
    assert not overlay.arguments["geometry"].get("doors")
    assert "t1-far" not in entry.text and "No portal is placed inside this tile yet." in entry.text
    assert "Do not place them again" not in entry.text
    assert "Picture 1: the tile with every wall inside it drawn and labelled." in entry.text


async def test_the_first_tiles_portals_role_is_told_nothing_of_earlier_tiles(
    tmp_path: Path,
) -> None:
    """After a send-back its own portals are listed, and are not an earlier tile's."""
    kit = seam(tmp_path)
    put(kit, PORTALS_LEFT, T1_DOOR)

    entry = await handed(kit, PORTALS_LEFT, sent_back={})

    assert "- t1-door: (2.5, 1.0) to (3.0, 1.0)\n" in entry.text + "\n"
    assert "of an earlier tile" not in entry.text and "Do not place them again" not in entry.text


async def test_the_light_sources_role_is_handed_the_lights_of_earlier_tiles_drawn_listed_and_marked(
    tmp_path: Path,
) -> None:
    kit = seam(tmp_path)
    put(kit, LIGHTS_LEFT, T1_TORCH)

    entry = await handed(kit, LIGHTS_RIGHT)

    crop, overlay = kit.toolbox.calls
    assert (crop.tool, crop.arguments["region"], crop.arguments["scale"]) == (
        "crop_region",
        REGION,
        2.0,
    )
    assert (overlay.tool, overlay.arguments["region"], overlay.arguments["scale"]) == (
        "overlay_geometry",
        REGION,
        2.0,
    )
    # The light sources alone: the walls and portals are not this role's.
    (light,) = overlay.arguments["geometry"]["lights"]
    assert (light["id"], light["position"]) == ("t1-torch", {"x": 2.5, "y": 2.5})
    assert not overlay.arguments["geometry"].get("walls")
    assert len(entry.images) == 2
    assert "Picture 1: the tile, enlarged, with the grid." in entry.text
    assert (
        "Picture 2: the tile with the light sources already placed, drawn and labelled."
        in entry.text
    )
    assert "- t1-torch: (2.5, 2.5), of an earlier tile" in entry.text
    assert ALREADY_PLACED.format(things="light sources") in entry.text


async def test_with_no_light_source_inside_the_tile_there_is_no_second_picture(
    tmp_path: Path,
) -> None:
    kit = seam(tmp_path)
    put(kit, LIGHTS_LEFT, NewItem("t1-far", "light", ((0.5, 2.5),)))

    entry = await handed(kit, LIGHTS_RIGHT)

    assert [call.tool for call in kit.toolbox.calls] == ["crop_region"]
    assert len(entry.images) == 1 and "t1-far" not in entry.text
    assert "No light source is placed inside this tile yet." in entry.text
    assert "Do not place them again" not in entry.text


async def test_light_sources_that_cannot_be_drawn_are_handed_over_in_the_list_alone(
    tmp_path: Path,
) -> None:
    """The plain tile is already given, so nothing is given in the picture's place."""
    kit = seam(tmp_path)
    put(kit, LIGHTS_LEFT, T1_TORCH)
    kit.toolbox.answer_next("overlay_geometry", TOO_LARGE)

    entry = await handed(kit, LIGHTS_RIGHT)

    assert kit.endings == [] and len(entry.images) == 1
    assert "- t1-torch: (2.5, 2.5), of an earlier tile" in entry.text
    assert (
        "The light sources already placed could not be drawn over the tile; read their "
        "places from the list." in entry.text
    )
    assert "The light sources of an earlier tile are already placed. Do not place" in entry.text
    assert any(SAID_IN_THE_FEED in line.text for line in kit.of(Reasoning))


async def test_portals_that_cannot_be_drawn_are_not_said_to_be_in_the_picture(
    tmp_path: Path,
) -> None:
    kit = seam(tmp_path)
    put(kit, PORTALS_LEFT, T1_DOOR)
    kit.toolbox.answer_next("overlay_geometry", TOO_LARGE)

    entry = await handed(kit, PORTALS_RIGHT)

    assert "- t1-door: (2.5, 1.0) to (3.0, 1.0), of an earlier tile" in entry.text
    assert "The portals of an earlier tile are already placed. Do not place them again." in (
        entry.text
    )
