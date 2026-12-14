"""What each conversation is handed at its start (orchestrated trace, T031; the team's
actions contract, "What each conversation is handed at its start"; spec FR-038).

One test for each row of the table, then what holds for every hand-over: the backend makes
the toolbox calls itself, they are kept as handed over, and they give no feed line and no
item.
"""

import io
import random
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, ClassVar

import pytest
from PIL import Image, ImageDraw

from tests.replay.kit import CELL, COLUMNS, ROWS, TeamKit, build_team, picture_size, play
from tests.replay.toolbox import FakeToolbox
from tracer.adapters.base import Picture, UserEntry
from tracer.agent.graph import Halted
from tracer.fixed import VIEW_MARGIN_PX
from tracer.team import pictures
from tracer.team.actor import Actor
from tracer.team.handover import hand_over
from tracer.team.state import Brief
from tracer.team.tiles import Tile
from tracer.toolbox import ToolboxUnreachable, ToolFailed, ToolSucceeded
from tracer.trace.calls import failed
from tracer.trace.items import Doer, NewItem
from tracer.trace.reasons import Cause

M = VIEW_MARGIN_PX
BRIEF_ACTOR = Actor("orchestrator", "brief")
FINAL = Actor("orchestrator", "final_check")
WALLS = Actor("walls", "tile", tile=1, round=1)
PORTALS = Actor("portals", "tile", tile=1, round=1)
LIGHTS = Actor("lights", "tile", tile=1, round=1)
REVIEWER = Actor("reviewer", "tile", tile=1, round=1)

BRIEF = Brief("Inked lines.", "Thick black.", "Gaps with a bar.", "Small flames.", "Tables.")
BRIEF_LINES = (
    "- Style: Inked lines.",
    "- Walls: Thick black.",
    "- Portals: Gaps with a bar.",
    "- Light sources: Small flames.",
    "- Leave out: Tables.",
)
WHOLE = (COLUMNS * CELL + 2 * M, ROWS * CELL + 2 * M)
"""A picture of the whole map of these tests, 400 by 300 pixels, with its margins."""
ONE = [Tile(1, 0, 0, COLUMNS, ROWS, 1.0)]
"""The whole map as one tile that is not enlarged, so that every picture has that size."""


async def given(kit: TeamKit, actor: Actor, **more: Any) -> UserEntry:
    return await play(hand_over(kit.team, actor, brief=BRIEF, **more), kit.clock)


def put(kit: TeamKit, actor: Actor, *items: NewItem) -> None:
    kit.team.items.place(list(items), Doer(actor, 1, "Somebody"))


def furnished(kit: TeamKit) -> None:
    """A wall, a portal and a light source of tile 1, and an accepted wall."""
    put(kit, WALLS, NewItem("w1", "wall", ((0.0, 1.0), (4.0, 1.0))))
    put(kit, WALLS, NewItem("w2", "wall", ((2.0, 0.0), (2.0, 3.0))))
    put(kit, PORTALS, NewItem("p1", "portal", ((1.0, 2.0), (1.5, 2.0))))
    put(kit, LIGHTS, NewItem("l1", "light", ((3.5, 2.5),)))
    kit.team.items.accept(["w2"], Doer(REVIEWER, 1, "Reviewer"))


def tools_called(kit: TeamKit) -> list[str]:
    return [call.tool for call in kit.toolbox.calls]


def drawn(kit: TeamKit, call: int = -1) -> dict[str, list[str]]:
    geometry = kit.toolbox.calls[call].arguments["geometry"]
    return {
        kind: [item["id"] for item in geometry.get(kind, [])]
        for kind in ("walls", "doors", "lights")
    }


# --- the brief --------------------------------------------------------------------------------


async def test_the_brief_is_handed_the_whole_map_as_the_single_agents_first_view(
    tmp_path: Path,
) -> None:
    kit = build_team(tmp_path, {}, tiles=ONE)

    entry = await given(kit, BRIEF_ACTOR)

    assert [picture_size(picture) for picture in entry.images] == [WHOLE]
    assert "The map is 4 columns by 3 rows." in entry.text
    assert "Inked lines." not in entry.text  # the brief is not written yet
    assert kit.toolbox.calls == [] and kit.team.calls.toolbox == []


# --- the walls role ---------------------------------------------------------------------------


async def test_the_walls_role_is_handed_the_tile_and_the_candidates_with_the_walls_drawn(
    tmp_path: Path,
) -> None:
    kit = build_team(tmp_path, {}, tiles=ONE)
    furnished(kit)
    kit.toolbox.answer_next(
        "detect_segments",
        ToolSucceeded(
            {
                "unit": "grid",
                "candidates": [
                    {
                        "id": "s-9",
                        "a": {"x": 0.0, "y": 0.5},
                        "b": {"x": 3.0, "y": 0.5},
                        "strength": 0.9,
                        "chain_id": "k2",
                        "chain_index": 0,
                    },
                    {
                        "id": "s-4",
                        "a": {"x": 3.0, "y": 0.5},
                        "b": {"x": 3.5, "y": 1.0},
                        "strength": 0.7,
                        "chain_id": "k2",
                        "chain_index": 1,
                    },
                    {
                        "id": "s-1",
                        "a": {"x": 1.0, "y": 2.5},
                        "b": {"x": 2.0, "y": 2.5},
                        "strength": 0.4,
                    },
                ],
                "chains": [{"id": "k2", "candidate_ids": ["s-9", "s-4"], "closed": False}],
                "truncated": False,
                "total_found": 3,
            }
        ),
    )

    entry = await given(kit, WALLS)

    assert tools_called(kit) == ["crop_region", "detect_segments", "overlay_geometry"]
    assert [picture_size(picture) for picture in entry.images] == [WHOLE, WHOLE]
    # The candidates are labelled c1.. in the order the tool gave them; the walls on the map
    # keep their own identifiers; nothing else is drawn.
    assert drawn(kit) == {"walls": ["w1", "w2", "c1", "c2", "c3"], "doors": [], "lights": []}
    for line in (
        *BRIEF_LINES,
        "This tile covers columns 0 to 4 and rows 0 to 3 of the map.",
        "- c1: (0.0, 0.5) to (3.0, 0.5), chain 1",
        "- c2: (3.0, 0.5) to (3.5, 1.0), chain 1",
        "- c3: (1.0, 2.5) to (2.0, 2.5)",
        "- w1: (0.0, 1.0) to (4.0, 1.0)",
        "- w2: (2.0, 0.0) to (2.0, 3.0)",
    ):
        assert line in entry.text, line
    assert "cut short" not in entry.text
    assert "p1" not in entry.text and "l1" not in entry.text


async def test_the_most_candidates_handed_over_is_the_configured_number_and_a_cut_list_is_said(
    tmp_path: Path,
) -> None:
    kit = build_team(tmp_path, {}, tiles=ONE, team={"max_candidates_handed_over": 7})
    kit.toolbox.answer_next(
        "detect_segments",
        ToolSucceeded(
            {
                "unit": "grid",
                "candidates": [
                    {
                        "id": "x",
                        "a": {"x": 0.0, "y": 0.5},
                        "b": {"x": 3.0, "y": 0.5},
                        "strength": 0.9,
                    }
                ],
                "chains": [],
                "truncated": True,
                "total_found": 40,
            }
        ),
    )

    entry = await given(kit, WALLS)

    detect = kit.toolbox.calls[1].arguments
    assert detect["max_candidates"] == 7
    assert detect["region"] == {"x_px": 0, "y_px": 0, "width_px": 400, "height_px": 300}
    assert "min_length" not in detect  # the tool's own
    assert "The list was cut short: 40 were found and the 1 strongest are given." in entry.text


async def test_with_candidates_off_the_walls_role_is_handed_the_same_less_the_candidates(
    tmp_path: Path,
) -> None:
    """Spec FR-037: it may still ask the toolbox for them."""
    kit = build_team(tmp_path, {}, tiles=ONE, team={"hand_over_candidates": False})
    furnished(kit)

    entry = await given(kit, WALLS)

    assert tools_called(kit) == ["crop_region", "overlay_geometry"]
    assert drawn(kit) == {"walls": ["w1", "w2"], "doors": [], "lights": []}
    assert "c1" not in entry.text and "- w1: (0.0, 1.0) to (4.0, 1.0)" in entry.text
    assert "detect_segments" in entry.text


async def test_with_no_candidate_and_no_wall_there_is_no_second_picture(tmp_path: Path) -> None:
    kit = build_team(tmp_path, {}, tiles=ONE, team={"hand_over_candidates": False})

    entry = await given(kit, WALLS)

    assert tools_called(kit) == ["crop_region"]
    assert len(entry.images) == 1
    assert "No wall is placed inside this tile yet." in entry.text


async def test_a_tile_is_cut_at_its_scale_and_numbered_in_cells_of_the_whole_map(
    tmp_path: Path,
) -> None:
    """Tile 2 covers columns 1 to 4 and rows 1 to 3, enlarged twice: 600 by 400 pixels."""
    tiles = [Tile(1, 0, 0, 2, 3, 1.0), Tile(2, 1, 1, 3, 2, 2.0)]
    kit = build_team(tmp_path, {}, tiles=tiles, team={"hand_over_candidates": False})
    put(
        kit,
        Actor("walls", "tile", tile=1, round=1),
        NewItem("1-w1", "wall", ((0.0, 0.5), (1.5, 0.5))),
    )
    put(
        kit,
        Actor("walls", "tile", tile=1, round=1),
        NewItem("1-w2", "wall", ((0.0, 2.0), (2.0, 2.0))),
    )

    entry = await given(kit, Actor("walls", "tile", tile=2, round=1))

    crop = kit.toolbox.calls[0].arguments
    assert crop["region"] == {"x_px": 100, "y_px": 100, "width_px": 300, "height_px": 200}
    assert crop["scale"] == 2.0
    assert picture_size(entry.images[0]) == (600 + 2 * M, 400 + 2 * M)
    assert "This tile covers columns 1 to 4 and rows 1 to 3 of the map." in entry.text
    assert "columns 1.00 to 4.00 and rows 1.00 to 3.00" in entry.text
    # Only the wall that reaches into the tile is drawn and listed, with its exact ends.
    assert drawn(kit) == {"walls": ["1-w2"], "doors": [], "lights": []}
    assert "- 1-w2: (0.0, 2.0) to (2.0, 2.0)" in entry.text and "1-w1" not in entry.text


# --- the portals role -------------------------------------------------------------------------


async def test_the_portals_role_is_handed_the_tile_with_every_wall_drawn_and_labelled(
    tmp_path: Path,
) -> None:
    kit = build_team(tmp_path, {}, tiles=ONE)
    furnished(kit)
    put(kit, FINAL, NewItem("far", "wall", ((0.0, 2.9), (1.0, 2.9))))

    entry = await given(kit, PORTALS)

    assert tools_called(kit) == ["overlay_geometry"]
    # The portals already placed are drawn beside the walls (spec FR-021a); a portal of this
    # tile's own is not said to be an earlier tile's.
    assert drawn(kit) == {"walls": ["w1", "w2", "far"], "doors": ["p1"], "lights": []}
    assert [picture_size(picture) for picture in entry.images] == [WHOLE]
    assert "of an earlier tile" not in entry.text and "Do not place them again" not in entry.text
    for line in (
        *BRIEF_LINES,
        "Picture 1: the tile with every wall inside it, and the portals already placed, "
        "drawn and labelled.",
        "- w1: (0.0, 1.0) to (4.0, 1.0), provisional, this tile's",
        "- w2: (2.0, 0.0) to (2.0, 3.0), accepted, this tile's",
        "- far: (0.0, 2.9) to (1.0, 2.9), provisional, not this tile's",
        "- p1: (1.0, 2.0) to (1.5, 2.0)",
    ):
        assert line in entry.text, line
    assert "l1" not in entry.text


async def test_with_no_wall_the_portals_role_is_handed_the_plain_tile(tmp_path: Path) -> None:
    kit = build_team(tmp_path, {}, tiles=ONE)

    entry = await given(kit, PORTALS)

    assert tools_called(kit) == ["crop_region"]
    assert "No wall is placed inside this tile." in entry.text
    assert "No portal is placed inside this tile yet." in entry.text


# --- the light-sources role -------------------------------------------------------------------


async def test_the_light_sources_role_is_handed_the_tile_enlarged_with_the_grid(
    tmp_path: Path,
) -> None:
    kit = build_team(tmp_path, {}, tiles=ONE)
    furnished(kit)

    entry = await given(kit, LIGHTS)

    # The plain tile, then the light sources already placed, drawn alone (spec FR-021a).
    assert tools_called(kit) == ["crop_region", "overlay_geometry"]
    assert drawn(kit) == {"walls": [], "doors": [], "lights": ["l1"]}
    assert [picture_size(picture) for picture in entry.images] == [WHOLE, WHOLE]
    for line in (
        *BRIEF_LINES,
        "Picture 1: the tile, enlarged, with the grid.",
        "Picture 2: the tile with the light sources already placed, drawn and labelled.",
        "- l1: (3.5, 2.5)",
    ):
        assert line in entry.text, line
    assert "w1" not in entry.text and "of an earlier tile" not in entry.text


async def test_with_no_light_source_the_light_sources_role_is_handed_the_tile_alone(
    tmp_path: Path,
) -> None:
    kit = build_team(tmp_path, {}, tiles=ONE)
    put(kit, WALLS, NewItem("w1", "wall", ((0.0, 1.0), (4.0, 1.0))))

    entry = await given(kit, LIGHTS)

    assert tools_called(kit) == ["crop_region"]
    assert [picture_size(picture) for picture in entry.images] == [WHOLE]
    assert "No light source is placed inside this tile yet." in entry.text


# --- the reviewer -----------------------------------------------------------------------------


async def test_the_reviewer_is_handed_the_tile_with_every_item_drawn_and_listed(
    tmp_path: Path,
) -> None:
    kit = build_team(tmp_path, {}, tiles=ONE)
    furnished(kit)

    entry = await given(kit, REVIEWER)

    assert tools_called(kit) == ["overlay_geometry"]
    assert drawn(kit) == {"walls": ["w1", "w2"], "doors": ["p1"], "lights": ["l1"]}
    for line in (
        *BRIEF_LINES,
        "- wall w1: (0.0, 1.0) to (4.0, 1.0), provisional, this tile's",
        "- wall w2: (2.0, 0.0) to (2.0, 3.0), accepted, this tile's",
        "- portal p1: (1.0, 2.0) to (1.5, 2.0), provisional, this tile's",
        "- light source l1: (3.5, 2.5), provisional, this tile's",
    ):
        assert line in entry.text, line
    assert "sent back" not in entry.text


async def test_in_a_later_round_the_reviewer_is_told_what_was_sent_back(tmp_path: Path) -> None:
    kit = build_team(tmp_path, {}, tiles=ONE)
    furnished(kit)

    entry = await given(
        kit,
        Actor("reviewer", "tile", tile=1, round=2),
        sent_back={"walls": "The east wall is missing.", "lights": "The brazier."},
    )

    assert "In the round before, this was sent back:" in entry.text
    assert "- Walls: The east wall is missing." in entry.text
    assert "- Light sources: The brazier." in entry.text


async def test_a_reviewer_of_an_empty_tile_is_handed_the_plain_tile(tmp_path: Path) -> None:
    kit = build_team(tmp_path, {}, tiles=ONE)

    entry = await given(kit, REVIEWER)

    assert tools_called(kit) == ["crop_region"]
    assert "No item is placed inside this tile." in entry.text


# --- a role after a send-back -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("agent", "own"),
    [("portals", "- p1: (1.0, 2.0) to (1.5, 2.0)"), ("lights", "- l1: (3.5, 2.5)")],
)
async def test_a_role_after_a_send_back_is_handed_the_tile_as_it_now_is_and_what_to_fix(
    tmp_path: Path, agent: str, own: str
) -> None:
    kit = build_team(tmp_path, {}, tiles=ONE)
    furnished(kit)
    actor = Actor(agent, "tile", tile=1, round=2)  # type: ignore[arg-type]  # an agent

    entry = await given(kit, actor, sent_back={agent: "One is missing by the stairs."})

    assert tools_called(kit) == ["overlay_geometry"]
    assert drawn(kit) == {"walls": ["w1", "w2"], "doors": ["p1"], "lights": ["l1"]}
    assert own in entry.text
    assert kit.team.prompts.again.strip() in entry.text
    assert entry.text.rstrip().endswith(
        "The reviewer asks you to fix: One is missing by the stairs."
    )


async def test_the_walls_role_after_a_send_back_keeps_its_candidates_beside_the_tile_as_it_is(
    tmp_path: Path,
) -> None:
    kit = build_team(tmp_path, {}, tiles=ONE)
    furnished(kit)

    entry = await given(
        kit, Actor("walls", "tile", tile=1, round=2), sent_back={"walls": "The east wall."}
    )

    assert tools_called(kit) == ["overlay_geometry", "detect_segments", "overlay_geometry"]
    assert drawn(kit, 0) == {"walls": ["w1", "w2"], "doors": ["p1"], "lights": ["l1"]}
    assert drawn(kit, 2) == {"walls": ["w1", "w2", "c1"], "doors": [], "lights": []}
    assert len(entry.images) == 2
    assert "The reviewer asks you to fix: The east wall." in entry.text


# --- the final check --------------------------------------------------------------------------


async def test_the_final_check_is_handed_the_whole_map_with_every_item_and_the_failed_tiles(
    tmp_path: Path,
) -> None:
    tiles = [Tile(1, 0, 0, 2, 3, 1.0), Tile(2, 1, 0, 3, 3, 1.0)]
    kit = build_team(tmp_path, {}, tiles=tiles)
    put(
        kit,
        Actor("walls", "tile", tile=1, round=1),
        NewItem("1-w1", "wall", ((0.0, 1.0), (2.0, 1.0))),
    )
    put(kit, Actor("lights", "tile", tile=2, round=1), NewItem("2-l1", "light", ((3.5, 2.5),)))
    kit.team.items.accept(["1-w1"], Doer(REVIEWER, 1, "Reviewer"))
    kit.team.progress[2].outcome = "failed"

    entry = await given(kit, FINAL)

    assert tools_called(kit) == ["overlay_geometry"]
    assert "region" not in kit.toolbox.calls[0].arguments  # the whole map
    assert drawn(kit) == {"walls": ["1-w1"], "doors": [], "lights": ["2-l1"]}
    assert [picture_size(picture) for picture in entry.images] == [WHOLE]
    for line in (
        *BRIEF_LINES,
        "The map is 4 columns by 3 rows.",
        "- wall 1-w1: (0.0, 1.0) to (2.0, 1.0), accepted",
        "- light source 2-l1: (3.5, 2.5), provisional",
        "- tile 2: columns 1 to 4, rows 0 to 3",
    ):
        assert line in entry.text, line


async def test_the_final_check_of_an_empty_map_with_no_failed_tile_is_told_so(
    tmp_path: Path,
) -> None:
    kit = build_team(tmp_path, {}, tiles=ONE)

    entry = await given(kit, FINAL)

    assert kit.toolbox.calls == []
    assert [picture_size(picture) for picture in entry.images] == [WHOLE]
    assert "No item is on the map." in entry.text
    assert "No tile failed." in entry.text


# --- every hand-over --------------------------------------------------------------------------


@pytest.mark.parametrize("actor", [WALLS, PORTALS, LIGHTS, REVIEWER, FINAL])
async def test_a_hand_over_is_the_backends_own_no_feed_line_no_item_and_kept_apart(
    tmp_path: Path, actor: Actor
) -> None:
    kit = build_team(tmp_path, {}, tiles=ONE)
    furnished(kit)
    before, events = kit.team.items.items, len(kit.events)

    await given(kit, actor)

    assert len(kit.events) == events  # no feed line, no event at all
    assert kit.team.items.items == before  # no item created or changed
    kept = kit.team.calls.toolbox
    assert len(kept) == len(kit.toolbox.calls) >= 1
    assert all(
        call.handed_over and call.actor == actor and call.outcome == "succeeded" for call in kept
    )
    assert kit.team.budget.left == kit.settings.team.feed_share_brief  # nothing counted
    assert kit.team.calls.model == []


async def test_a_hand_over_states_the_range_of_each_picture(tmp_path: Path) -> None:
    kit = build_team(tmp_path, {}, tiles=ONE)

    entry = await given(kit, LIGHTS)

    assert "This picture shows columns 0.00 to 4.00 and rows 0.00 to 3.00" in entry.text


async def test_the_toolbox_being_unreachable_during_a_hand_over_ends_the_trace(
    tmp_path: Path,
) -> None:
    kit = build_team(tmp_path, {}, tiles=ONE)
    kit.toolbox.answer_next("crop_region", ToolboxUnreachable("down"))

    with pytest.raises(Halted):
        await given(kit, LIGHTS)

    assert kit.endings == [failed(Cause.TOOLBOX_UNREACHABLE)]
    assert kit.team.calls.toolbox[0].outcome == "unreachable"
    assert kit.team.calls.toolbox[0].handed_over


async def test_a_tool_that_refuses_a_hand_over_call_ends_the_trace_as_an_internal_error(
    tmp_path: Path,
) -> None:
    """The backend wrote the call itself: a refusal is its own fault, not the model's."""
    kit = build_team(tmp_path, {}, tiles=ONE)
    kit.toolbox.answer_next("crop_region", ToolFailed("invalid_input", "region", "No.", None, None))

    with pytest.raises(Halted):
        await given(kit, LIGHTS)

    assert kit.endings == [failed(Cause.UNEXPECTED)]
    assert kit.team.calls.toolbox[0].outcome == "failed"
    assert kit.team.calls.toolbox[0].error_code == "invalid_input"


# --- a tile too large to be cut or drawn over (research R8) -----------------------------------

SMALL = 264
"""A largest picture smaller than the map of these tests: 200 pixels inside the margins."""
TOO_LARGE = ToolFailed(
    "output_too_large",
    "scale",
    "the image would be 700 by 6000 pixels, more than 4096 on its longer side",
    "a region at most 4096 pixels on its longer side at scale 1",
    None,
)
NOT_DRAWN = "The items could not be drawn over it; their places are listed here."
SAID_IN_THE_FEED = (
    "the picture with the items drawn could not be made; the plain picture and the lists "
    "were handed over instead."
)


def large(tmp_path: Path) -> TeamKit:
    """The map as one tile that is larger than the largest picture a model is given."""
    return build_team(tmp_path, {}, tiles=ONE, loaded={"model_image_max_px": SMALL})


async def test_a_tile_larger_than_the_largest_picture_is_reduced_by_the_backend(
    tmp_path: Path,
) -> None:
    """As the first view of the single agent is: from the stored image, without the toolbox,
    which enlarges and never reduces."""
    kit = large(tmp_path)

    entry = await given(kit, LIGHTS)

    assert tools_called(kit) == []
    assert kit.team.calls.toolbox == []
    # 400 by 300 pixels reduced to 200 by 150, inside the margins.
    assert [picture_size(picture) for picture in entry.images] == [(200 + 2 * M, 150 + 2 * M)]
    assert "Picture 1: the tile, enlarged, with the grid." not in entry.text
    assert "Picture 1: the tile, reduced, with the grid." in entry.text
    assert "its right edge x = 4.00" in entry.text and "its bottom edge y = 3.00" in entry.text


async def test_a_tile_that_fits_the_largest_picture_is_still_cut_by_the_toolbox(
    tmp_path: Path,
) -> None:
    kit = build_team(tmp_path, {}, tiles=ONE, loaded={"model_image_max_px": 400 + 2 * M})

    entry = await given(kit, LIGHTS)

    assert tools_called(kit) == ["crop_region"]
    assert "Picture 1: the tile, enlarged, with the grid." in entry.text


# --- a picture beyond the toolbox's largest is drawn in parts and joined -----------------------


class Drawing(FakeToolbox):
    """A fake toolbox whose pictures show the map and the items, as the real one's do: the
    region cut from the stored map, each wall and portal a line, each light source a disc.
    With ``labels`` an item's identifier is written beside the middle of what the picture
    shows of the item, kept inside the picture: where the real one writes it."""

    labels: ClassVar[bool] = False

    def _paint(
        self, arguments: dict[str, Any], region: dict[str, Any], size: tuple[int, int], shade: int
    ) -> Image.Image:
        del shade
        left, top = region["x_px"], region["y_px"]
        right, bottom = left + region["width_px"], top + region["height_px"]
        with Image.open(io.BytesIO(self._store.read_image(arguments["image_id"]))) as stored:
            picture = stored.convert("RGB").crop((left, top, right, bottom))
        if "geometry" not in arguments:
            return picture.resize(size, Image.Resampling.NEAREST)  # pyright: ignore[reportUnknownMemberType]
        assert picture.size == size, "the hand-over draws at the map's own size"
        cell = arguments["grid"]["cell_size_px"]
        draw = ImageDraw.Draw(picture)
        boxes: list[tuple[int, int, str]] = []
        geometry = arguments["geometry"]
        for kind, colour in (("walls", (255, 59, 48)), ("doors", (52, 199, 89))):
            for item in geometry.get(kind, []):
                a = (item["a"]["x"] * cell, item["a"]["y"] * cell)
                b = (item["b"]["x"] * cell, item["b"]["y"] * cell)
                seen = clipped(a, b, (left, top, right, bottom))
                if seen is None:
                    continue
                draw.line([at(a, left, top), at(b, left, top)], fill=colour, width=3)
                middle = ((seen[0][0] + seen[1][0]) / 2, (seen[0][1] + seen[1][1]) / 2)
                boxes.append((*at(middle, left, top), item["id"]))
        for item in geometry.get("lights", []):
            x, y = item["position"]["x"] * cell, item["position"]["y"] * cell
            if left <= x <= right and top <= y <= bottom:
                px, py = at((x, y), left, top)
                draw.ellipse((px - 5, py - 5, px + 5, py + 5), fill=(255, 204, 0), outline=0)
                boxes.append((px, py, item["id"]))
        for px, py, name in boxes if self.labels else []:
            x = max(0, min(px - 20, size[0] - 40))
            y = max(0, min(py - 22, size[1] - 14))
            draw.rectangle((x, y, x + 39, y + 13), fill=(255, 255, 255), outline=(0, 0, 0))
            draw.text((x + 3, y + 1), name, fill=(0, 0, 0))
        return picture


class DrawingLabels(Drawing):
    labels = True


class DrawingAnySize(Drawing):
    """The same without the bound: what one call would have drawn."""

    largest_output_px = 10**9


class DrawingLess(Drawing):
    """A toolbox whose largest picture is smaller than the configuration says."""

    largest_output_px = 1000


def at(point: tuple[float, float], left: float, top: float) -> tuple[int, int]:
    return round(point[0] - left), round(point[1] - top)


type Dot = tuple[float, float]


def clipped(a: Dot, b: Dot, box: tuple[float, float, float, float]) -> tuple[Dot, Dot] | None:
    """The part of the segment inside the box, its edges included; none when there is none."""
    low, high = 0.0, 1.0
    for start, delta, least, most in (
        (a[0], b[0] - a[0], box[0], box[2]),
        (a[1], b[1] - a[1], box[1], box[3]),
    ):
        if delta == 0:
            if not least <= start <= most:
                return None
            continue
        first, second = (least - start) / delta, (most - start) / delta
        low, high = max(low, min(first, second)), min(high, max(first, second))
        if low > high:
            return None
    dx, dy = b[0] - a[0], b[1] - a[1]
    return (a[0] + low * dx, a[1] + low * dy), (a[0] + high * dx, a[1] + high * dy)


@cache
def map_bytes(width: int, height: int) -> bytes:
    """A map in which every place looks unlike the places near it and far from it: a tile of
    noise repeated, under one shade that rises across the map and one that rises down it."""
    source = random.Random(11)
    noise = Image.frombytes("L", (256, 256), bytes(source.randrange(256) for _ in range(65536)))
    fine = Image.new("L", (width, height))
    for x in range(0, width, 256):
        for y in range(0, height, 256):
            fine.paste(noise, (x, y))
    shade = Image.linear_gradient("L")
    across = shade.rotate(90).resize((width, height))  # pyright: ignore[reportUnknownMemberType]
    down = shade.resize((width, height))  # pyright: ignore[reportUnknownMemberType]
    out = io.BytesIO()
    Image.merge("RGB", (across, down, fine)).save(out, format="PNG", compress_level=1)
    return out.getvalue()


@dataclass(frozen=True)
class LargeMap:
    name: str
    width: int
    height: int
    cell: int
    parts: int
    """How many parts its picture is drawn in, the toolbox's largest being 4096 pixels."""

    @property
    def columns(self) -> int:
        return self.width // self.cell

    @property
    def rows(self) -> int:
        return self.height // self.cell


SIXTY = LargeMap("60 by 60 cells", 4200, 4200, 70, parts=4)
LONG = LargeMap("700 by 6000 pixels", 700, 6000, 100, parts=2)
"""The map of the contract suite that is larger than the toolbox's largest picture."""
LARGE_MAPS = pytest.mark.parametrize("on", [SIXTY, LONG], ids=lambda on: on.name)


def large_kit(tmp_path: Path, on: LargeMap, toolbox: type[FakeToolbox] = Drawing) -> TeamKit:
    """The large map as one tile, the whole map: an unsegmented trace."""
    kit = build_team(
        tmp_path, {}, image=map_bytes(on.width, on.height), cell=on.cell, toolbox=toolbox
    )
    assert (kit.team.columns, kit.team.rows) == (on.columns, on.rows)
    assert kit.team.tiles == (Tile(1, 0, 0, on.columns, on.rows, 1.0),)
    return kit


def furnished_large(kit: TeamKit, on: LargeMap) -> None:
    """Items all over the map: across the joins, along them, beside them and far from them."""
    c, r = float(on.columns), float(on.rows)
    put(kit, WALLS, NewItem("w1", "wall", ((1.0, r / 12), (1.0, r - 5))))  # down, across a join
    put(kit, WALLS, NewItem("w2", "wall", ((0.0, r / 2), (c, r / 2))))  # along the middle
    put(kit, WALLS, NewItem("w3", "wall", ((0.0, 0.0), (c, r))))  # corner to corner
    put(kit, WALLS, NewItem("w4", "wall", ((c / 2, 2.0), (c / 2, r - 2))))  # down the middle
    put(kit, WALLS, NewItem("w5", "wall", ((c - 1, r - 1), (c, r - 1))))
    put(kit, PORTALS, NewItem("p1", "portal", ((2.0, r / 2 - 0.5), (2.0, r / 2 + 0.5))))
    put(kit, PORTALS, NewItem("p2", "portal", ((c / 2 - 1, 3.0), (c / 2 + 1, 3.0))))
    put(kit, LIGHTS, NewItem("l1", "light", ((c / 2, r / 2),)))
    put(kit, LIGHTS, NewItem("l2", "light", ((c / 2 - 0.4, r / 2 + 1.2),)))
    put(kit, LIGHTS, NewItem("l3", "light", ((c - 0.5, 0.5),)))


def overlays(kit: TeamKit) -> list[dict[str, Any]]:
    return [call.arguments for call in kit.toolbox.calls if call.tool == "overlay_geometry"]


async def in_one_call(kit: TeamKit, on: LargeMap) -> Image.Image:
    """What one call would have drawn of the whole map with the geometry of the hand-over's
    calls, numbered as a hand-over's picture is."""
    asked = overlays(kit)[0]
    whole = {"x_px": 0, "y_px": 0, "width_px": on.width, "height_px": on.height}
    answer = await DrawingAnySize(kit.store, kit.clock).call(
        "overlay_geometry", asked | {"region": whole}
    )
    assert isinstance(answer, ToolSucceeded)
    numbered = pictures.numbered(
        kit.store.read_image(str(answer.output["image_id"])),
        whole,
        on.cell,
        grid=False,
        max_px=kit.settings.model_image_max_px,
    )
    return Image.open(io.BytesIO(numbered))


def is_the_same(picture: Picture, expected: Image.Image) -> bool:
    given_picture = Image.open(io.BytesIO(picture.data))
    return given_picture.size == expected.size and (
        given_picture.convert("RGB").tobytes() == expected.convert("RGB").tobytes()
    )


SEATS = pytest.mark.parametrize(
    ("actor", "at_picture", "what"),
    [
        (PORTALS, 0, "Picture 1: the tile with every wall inside it, and the portals already"),
        (REVIEWER, 0, "Picture 1: the tile as it now is, with every item inside it drawn"),
        (WALLS, 1, "Picture 2: the tile with the candidate lines (c1, c2, ...) and the walls"),
        (FINAL, 0, "Picture 1: the whole map with every item drawn and labelled."),
    ],
    ids=["portals", "reviewer", "walls", "final check"],
)


@LARGE_MAPS
@SEATS
async def test_a_picture_beyond_the_toolboxs_largest_is_drawn_in_parts_and_joined(
    tmp_path: Path, on: LargeMap, actor: Actor, at_picture: int, what: str
) -> None:
    """The toolbox enlarges and never reduces, and a region can be given: the backend asks
    for the picture in parts within the bound and joins them. What the model is given is
    what one call would have drawn, and the cell numbers are added after joining."""
    kit = large_kit(tmp_path, on)
    furnished_large(kit, on)

    entry = await given(kit, actor)

    assert kit.endings == [] and kit.feed == []
    assert what in entry.text and "could not be drawn" not in entry.text
    asked = overlays(kit)
    assert len(asked) == on.parts
    for arguments in asked:
        region = arguments["region"]
        assert max(region["width_px"], region["height_px"]) <= 4096
        assert "scale" not in arguments
        assert arguments["geometry"] == asked[0]["geometry"]
    assert is_the_same(entry.images[at_picture], await in_one_call(kit, on))
    kept = [call for call in kit.team.calls.toolbox if call.tool == "overlay_geometry"]
    assert len(kept) == on.parts
    assert all(call.handed_over and call.outcome == "succeeded" for call in kept)
    assert all(call.actor == actor and call.step == 0 for call in kept)
    assert [call.request_summary for call in kept] == [
        f"Hand-over: the items drawn, part {number} of {on.parts}."
        for number in range(1, on.parts + 1)
    ]


@LARGE_MAPS
@pytest.mark.parametrize("actor", [REVIEWER, FINAL], ids=["reviewer", "final check"])
async def test_parts_whose_labels_differ_are_joined_all_the_same(
    tmp_path: Path, on: LargeMap, actor: Actor
) -> None:
    """An item across a join is labelled in each part beside the middle of what that part
    shows of it. The join runs where the parts agree, so the picture is made."""
    kit = large_kit(tmp_path, on, DrawingLabels)
    furnished_large(kit, on)

    entry = await given(kit, actor)

    assert kit.endings == [] and kit.feed == []
    assert len(overlays(kit)) == on.parts
    assert "could not be drawn" not in entry.text
    longer = max(on.width, on.height)
    room = kit.settings.model_image_max_px - 2 * M
    assert picture_size(entry.images[0]) == (
        round(on.width * room / longer) + 2 * M,
        round(on.height * room / longer) + 2 * M,
    )


async def test_a_picture_within_the_toolboxs_largest_is_one_call_as_before(
    tmp_path: Path,
) -> None:
    kit = build_team(tmp_path, {}, tiles=ONE)
    furnished(kit)

    await given(kit, FINAL)

    (asked,) = overlays(kit)
    assert "region" not in asked
    (kept,) = kit.team.calls.toolbox
    assert kept.request_summary == "Hand-over: the items drawn."


async def test_the_bound_is_the_toolboxs_setting(tmp_path: Path) -> None:
    """A lower ``[toolbox].max_output_image_px``: the map of these tests is drawn in parts."""
    kit = build_team(
        tmp_path, {}, tiles=ONE, loaded={"toolbox_max_output_image_px": 300}, toolbox=Drawing
    )
    furnished(kit)

    entry = await given(kit, FINAL)

    assert kit.feed == []
    assert [
        tuple(asked["region"][key] for key in ("x_px", "y_px", "width_px", "height_px"))
        for asked in overlays(kit)
    ] == [(0, 0, 292, 300), (36, 0, 292, 300), (72, 0, 292, 300), (108, 0, 292, 300)]
    assert [picture_size(picture) for picture in entry.images] == [WHOLE]


# --- when the picture cannot be made: the plain tile, the lists, and a line in the feed -------


def said_in_the_feed(kit: TeamKit, who: str) -> bool:
    return kit.feed == [("reasoning", f"{who}: {SAID_IN_THE_FEED}")]


async def test_a_part_the_toolbox_refuses_as_too_large_leaves_the_plain_tile_and_the_lists(
    tmp_path: Path,
) -> None:
    """The toolbox's bound is lower than the configuration says: the path has failed."""
    kit = large_kit(tmp_path, LONG, DrawingLess)
    furnished_large(kit, LONG)

    entry = await given(kit, PORTALS)

    assert kit.endings == []
    assert tools_called(kit) == ["overlay_geometry"]  # no further part is asked for
    assert len(entry.images) == 1
    assert f"Picture 1: the tile, reduced, with the grid. {NOT_DRAWN}" in entry.text
    assert "- w5: (6.0, 59.0) to (7.0, 59.0), provisional, this tile's" in entry.text
    (kept,) = kit.team.calls.toolbox
    assert (kept.outcome, kept.error_code, kept.handed_over) == ("failed", "output_too_large", True)
    assert said_in_the_feed(kit, "Portals")


async def test_parts_that_cannot_be_joined_leave_the_plain_map_and_the_lists(
    tmp_path: Path,
) -> None:
    """The plain fake toolbox answers each part with a picture of its own colour."""
    kit = large_kit(tmp_path, LONG, FakeToolbox)
    furnished_large(kit, LONG)

    entry = await given(kit, FINAL)

    assert kit.endings == []
    assert tools_called(kit) == ["overlay_geometry"] * 2
    assert len(entry.images) == 1
    assert f"Picture 1: the whole map, reduced, with the grid. {NOT_DRAWN}" in entry.text
    assert "- wall w1: (1.0, 5.0) to (1.0, 55.0), provisional" in entry.text
    assert all(call.handed_over for call in kit.team.calls.toolbox)
    assert said_in_the_feed(kit, "Orchestrator")


async def test_a_bound_with_no_room_beside_the_overlap_leaves_the_plain_tile_and_the_lists(
    tmp_path: Path,
) -> None:
    kit = build_team(tmp_path, {}, tiles=ONE, loaded={"toolbox_max_output_image_px": 200})
    furnished(kit)

    entry = await given(kit, REVIEWER)

    assert kit.endings == [] and tools_called(kit) == ["crop_region"]
    assert f"Picture 1: the tile with the grid. {NOT_DRAWN}" in entry.text
    assert said_in_the_feed(kit, "Reviewer")


async def test_one_picture_the_toolbox_refuses_as_too_large_leaves_the_plain_tile(
    tmp_path: Path,
) -> None:
    kit = large(tmp_path)
    furnished(kit)
    kit.toolbox.answer_next("overlay_geometry", TOO_LARGE)

    entry = await given(kit, REVIEWER)

    assert kit.endings == []
    assert [picture_size(picture) for picture in entry.images] == [(200 + 2 * M, 150 + 2 * M)]
    assert f"Picture 1: the tile, reduced, with the grid. {NOT_DRAWN}" in entry.text
    assert "- light source l1: (3.5, 2.5), provisional, this tile's" in entry.text
    assert said_in_the_feed(kit, "Reviewer")


async def test_candidates_that_cannot_be_drawn_are_handed_over_in_the_list_alone(
    tmp_path: Path,
) -> None:
    kit = large(tmp_path)
    kit.toolbox.answer_next("overlay_geometry", TOO_LARGE)

    entry = await given(kit, WALLS)

    assert kit.endings == []
    assert tools_called(kit) == ["detect_segments", "overlay_geometry"]
    # The plain tile once; the candidates' picture is left out, not given a second time.
    assert len(entry.images) == 1
    assert "Picture 1: the tile, reduced, with the grid." in entry.text
    assert "Picture 2" not in entry.text
    assert "The candidates could not be drawn over the tile; read their places from the list." in (
        entry.text
    )
    assert "- c1:" in entry.text
    assert said_in_the_feed(kit, "Walls")


async def test_the_line_in_the_feed_is_never_left_out(tmp_path: Path) -> None:
    kit = large(tmp_path)
    furnished(kit)
    while kit.team.budget.droppable():
        pass
    kit.toolbox.answer_next("overlay_geometry", TOO_LARGE)

    await given(kit, FINAL)

    assert said_in_the_feed(kit, "Orchestrator")


async def test_any_other_refusal_of_a_drawing_still_ends_the_trace(tmp_path: Path) -> None:
    kit = large(tmp_path)
    furnished(kit)
    kit.toolbox.answer_next(
        "overlay_geometry", ToolFailed("invalid_input", "geometry", "No.", None, None)
    )

    with pytest.raises(Halted):
        await given(kit, PORTALS)

    assert kit.endings == [failed(Cause.UNEXPECTED)]
    assert kit.feed == []


async def test_the_toolbox_out_of_reach_during_a_part_ends_the_trace(tmp_path: Path) -> None:
    kit = large_kit(tmp_path, LONG)
    furnished_large(kit, LONG)
    kit.toolbox.answer_next("overlay_geometry", ToolSucceeded(await first_part(kit)))
    kit.toolbox.answer_next("overlay_geometry", ToolboxUnreachable("down"))

    with pytest.raises(Halted):
        await given(kit, FINAL)

    assert kit.endings == [failed(Cause.TOOLBOX_UNREACHABLE)]
    assert [call.outcome for call in kit.team.calls.toolbox] == ["succeeded", "unreachable"]


async def first_part(kit: TeamKit) -> dict[str, Any]:
    """An answer of the right kind for the first part of the long map."""
    region = {"x_px": 0, "y_px": 0, "width_px": 700, "height_px": 3128}
    answer = await Drawing(kit.store, kit.clock).call(
        "overlay_geometry",
        {
            "image_id": kit.team.supplied.working_image_id,
            "grid": {
                "cell_size_px": 100,
                "origin_px": {"x_px": 0, "y_px": 0},
                "source": "given",
                "confirmed": True,
            },
            "geometry": {"unit": "grid"},
            "region": region,
        },
    )
    assert isinstance(answer, ToolSucceeded)
    return dict(answer.output)
