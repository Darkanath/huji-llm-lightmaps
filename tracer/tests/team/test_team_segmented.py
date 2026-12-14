"""The team on a map cut into tiles (orchestrated trace, T043; spec FR-007 to FR-010, FR-018,
FR-045 to FR-047, SC-010; research R11, R12; data-model.md sections 1 and 6).

Two ways in. The graph, from hand-written turns keyed by conversation, on the map of these
tests (4 by 3 cells) cut by hand into a left tile (columns 0 to 3) and a right tile (columns
1 to 4). And the service, where the start asks for the map to be cut and the run cuts it
with ``[tracer.team.segmented]``: there the tile's side is 3 cells and the overlap 1, which
cuts the same two tiles.
"""

from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from tests.api.test_team_start import serve, traced
from tests.contract.test_team_record import of, the, valid
from tests.replay.adapter import Timed, ask, turn
from tests.replay.kit import TeamKit, build_team, play
from tests.replay.scripted import BRIEF_KEY, FINAL_CHECK_KEY, ConversationKey
from tests.team.test_handover import Drawing, furnished, map_bytes, overlays
from tests.team.test_team_unsegmented import (
    ACCEPT,
    BRIEF_TURN,
    DONE,
    END_CHECK,
    NOTHING,
    first_text,
    phases,
    pt,
    send_back,
)
from tracer.adapters.base import AssistantEntry, ModelRequest, ModelTurn, UserEntry
from tracer.config import SegmentedSettings, TeamLimits
from tracer.contract.models import ItemsChanged, Reasoning
from tracer.fixed import VIEW_MARGIN_PX
from tracer.maps.images import CellRange
from tracer.team.actor import Actor
from tracer.team.graph import run_team
from tracer.team.handover import hand_over
from tracer.team.looked import pixels_per_cell
from tracer.team.state import Brief, TeamState
from tracer.team.tiles import Tile, cut
from tracer.trace.record import record_lines

LEFT, RIGHT = Tile(1, 0, 0, 3, 3, 2.0), Tile(2, 1, 0, 3, 3, 2.0)
TWO = [LEFT, RIGHT]
ROLES = ("walls", "portals", "lights", "reviewer")


def wall_turn(item_id: str, a: tuple[float, float], b: tuple[float, float]) -> ModelTurn:
    return turn(
        ask("place_walls", note="A wall.", walls=[{"id": item_id, "a": pt(*a), "b": pt(*b)}])
    )


def plain(
    changed: dict[ConversationKey, list[ModelTurn]] | None = None,
) -> dict[ConversationKey, list[ModelTurn]]:
    """A trace of two tiles in which every conversation ends at once, with ``changed``
    scripts put in."""
    scripts: dict[ConversationKey, list[ModelTurn]] = {
        BRIEF_KEY: [BRIEF_TURN],
        FINAL_CHECK_KEY: [END_CHECK],
    }
    for tile in (1, 2):
        for role in ROLES:
            scripts[(role, tile, 1)] = [ACCEPT if role == "reviewer" else DONE]
    return scripts | (changed or {})


async def trace(
    tmp_path: Path, scripts: dict[ConversationKey, list[ModelTurn]], **given: Any
) -> tuple[TeamKit, TeamState]:
    kit = build_team(tmp_path, scripts, tiles=TWO, **given)
    state = await play(run_team(kit.team), kit.clock)
    return kit, state


# --- the tiles in order -----------------------------------------------------------------------


async def test_the_tiles_are_worked_on_in_order_each_by_the_four_roles(tmp_path: Path) -> None:
    kit, state = await trace(tmp_path, plain())

    assert kit.scripts.started == [
        BRIEF_KEY,
        *((role, 1, 1) for role in ROLES),
        *((role, 2, 1) for role in ROLES),
        FINAL_CHECK_KEY,
    ]
    assert kit.scripts.unplayed == {} and kit.scripts.faults == [] and kit.endings == []
    assert state["final_check_done"] is True
    assert [(p.outcome, p.rounds) for p in kit.team.progress.values()] == [("accepted", 1)] * 2


async def test_a_trace_of_several_tiles_has_the_limits_of_a_segmented_trace(
    tmp_path: Path,
) -> None:
    kit, _ = await trace(tmp_path, plain())

    assert kit.team.limits == kit.settings.team.segmented.limits(2)
    assert kit.team.limits != kit.settings.team.unsegmented


# --- the phases -------------------------------------------------------------------------------


async def test_there_is_a_phase_for_each_tile_and_role_at_the_tiles_position(
    tmp_path: Path,
) -> None:
    kit, _ = await trace(tmp_path, plain())

    assert phases(kit) == [
        ("Reading the map", 1, 4),
        ("Tile 1 of 2: Walls", 2, 4),
        ("Tile 1 of 2: Portals", 2, 4),
        ("Tile 1 of 2: Light sources", 2, 4),
        ("Tile 1 of 2: Reviewer", 2, 4),
        ("Tile 2 of 2: Walls", 3, 4),
        ("Tile 2 of 2: Portals", 3, 4),
        ("Tile 2 of 2: Light sources", 3, 4),
        ("Tile 2 of 2: Reviewer", 3, 4),
        ("Checking the whole map", 4, 4),
    ]


async def test_a_send_back_on_one_tile_gives_that_tile_alone_another_round(
    tmp_path: Path,
) -> None:
    scripts = plain(
        {
            ("reviewer", 2, 1): [send_back(lights="A lamp is missing.")],
            ("lights", 2, 2): [DONE],
            ("reviewer", 2, 2): [ACCEPT],
        }
    )

    kit, _ = await trace(tmp_path, scripts)

    assert kit.scripts.started[5:] == [
        ("walls", 2, 1),
        ("portals", 2, 1),
        ("lights", 2, 1),
        ("reviewer", 2, 1),
        ("lights", 2, 2),
        ("reviewer", 2, 2),
        FINAL_CHECK_KEY,
    ]
    assert phases(kit)[-3:] == [
        ("Tile 2 of 2: Light sources, again", 3, 4),
        ("Tile 2 of 2: Reviewer, again", 3, 4),
        ("Checking the whole map", 4, 4),
    ]
    assert [(p.outcome, p.rounds) for p in kit.team.progress.values()] == [
        ("accepted", 1),
        ("accepted", 2),
    ]


# --- who acted --------------------------------------------------------------------------------


async def test_the_tile_is_in_the_feeds_prefix_and_beside_each_change(tmp_path: Path) -> None:
    change = turn(
        ask(
            "change_items",
            note="Longer.",
            items=[{"id": "t2-w1", "a": pt(2.0, 2.0), "b": pt(4.0, 2.0)}],
            reason="The wall runs to the edge.",
        )
    )
    scripts = plain({("walls", 2, 1): [wall_turn("t2-w1", (2.0, 2.0), (3.0, 2.0)), change, DONE]})

    kit, _ = await trace(tmp_path, scripts)

    assert [event.text for event in kit.of(Reasoning)] == [
        "Orchestrator: The map is read.",
        "Walls, tile 1: Done here.",
        "Portals, tile 1: Done here.",
        "Light sources, tile 1: Done here.",
        "Reviewer, tile 1: The tile is right.",
        "Walls, tile 2: A wall.",
        "Walls, tile 2: Longer.",
        "Walls, tile 2: Done here.",
        "Portals, tile 2: Done here.",
        "Light sources, tile 2: Done here.",
        "Reviewer, tile 2: The tile is right.",
        "Orchestrator: The map is checked.",
    ]
    assert [event.by for event in kit.of(ItemsChanged)] == ["Walls, tile 2"]
    (placed,) = kit.team.items.walls
    assert (placed.tile, placed.state) == (2, "accepted")


# --- a role places inside its tile only -------------------------------------------------------


async def test_placing_outside_the_tile_is_refused_and_the_next_tile_may_place_there(
    tmp_path: Path,
) -> None:
    beyond = wall_turn("far", (3.5, 1.0), (4.0, 1.0))
    scripts = plain({("walls", 1, 1): [beyond, DONE], ("walls", 2, 1): [beyond, DONE]})

    kit, _ = await trace(tmp_path, scripts)

    refusal = kit.scripts.requests_of(("walls", 1, 1))[1].conversation[-1]
    assert "has the point (3.5, 1.0) outside this tile, which covers x from 0 to 3" in str(refusal)
    (placed,) = kit.team.items.walls
    assert (placed.id, placed.tile) == ("far", 2)


async def test_each_tile_is_handed_its_own_part_of_the_map(tmp_path: Path) -> None:
    kit, _ = await trace(tmp_path, plain())

    assert "This tile covers columns 0 to 3 and rows 0 to 3" in first_text(kit, ("walls", 1, 1))
    assert "This tile covers columns 1 to 4 and rows 0 to 3" in first_text(kit, ("walls", 2, 1))
    assert "The map is 4 columns by 3 rows." in first_text(kit, BRIEF_KEY)


# --- a tile that fails, fails alone -----------------------------------------------------------


async def test_a_tile_that_fails_is_said_by_its_number_and_the_next_tile_is_traced(
    tmp_path: Path,
) -> None:
    scripts = plain({("portals", 1, 1): [NOTHING] * 4})

    kit, state = await trace(tmp_path, scripts, output_corrections=2)

    assert state["final_check_done"] is True and kit.endings == []
    assert [p.outcome for p in kit.team.progress.values()] == ["failed", "accepted"]
    assert (
        "Portals, tile 1 gave output that could not be used. Tile 1 is recorded as failed; "
        "the trace goes on with what is placed."
    ) in [event.text for event in kit.of(Reasoning)]
    assert kit.scripts.started[-5:] == [*((role, 2, 1) for role in ROLES), FINAL_CHECK_KEY]
    assert "- tile 1: columns 0 to 3, rows 0 to 3" in first_text(kit, FINAL_CHECK_KEY)


# --- the feed: an allowance for each tile -----------------------------------------------------


async def test_each_tile_has_its_own_allowance_and_passes_on_what_it_did_not_use(
    tmp_path: Path,
) -> None:
    """16 lines in all: 2 for the brief, 3 for the final check, and the 11 left divided as 6
    for tile 1 and 5 for tile 2. Tile 1 uses 4 and passes 2 on with the brief's 1; the walls
    role of tile 2 asks for ten looks."""
    kit, _ = await trace(
        tmp_path,
        plain({("walls", 2, 1): [*[turn(look_at(1.0)) for _ in range(10)], DONE]}),
        loaded={"max_feed_lines": 16},
        team={"feed_share_brief": 2, "feed_share_final_check": 3},
    )

    assert [part.allowance for part in kit.team.budget.parts] == [2, 6, 5, 3]
    texts = [line[1] if line[0] == "reasoning" else line[2] for line in kit.feed]
    # Tile 2 has 5 + (1 + 6 - 4) = 8: 7 notes and tool calls, then the count. It asked for
    # 24 (ten looks of two lines each and the note of each of the four endings).
    assert texts[:5] == [
        "Orchestrator: The map is read.",
        "Walls, tile 1: Done here.",
        "Portals, tile 1: Done here.",
        "Light sources, tile 1: Done here.",
        "Reviewer, tile 1: The tile is right.",
    ]
    assert len(texts[5:-1]) == 8
    assert texts[-2] == (
        "17 more lines were left out of this feed here; the trace record has them all."
    )
    assert texts[-1] == "Orchestrator: The map is checked."
    assert len(texts) == 14 and kit.team.budget.left_out_total == 17


def look_at(x: float) -> Any:
    return ask(
        "crop_region", note="A look.", region={"x": x, "y": 0.0, "width": 1.0, "height": 1.0}
    )


# --- the pictures of a tile -------------------------------------------------------------------


async def test_a_tile_beyond_the_toolboxs_largest_is_drawn_in_parts_and_joined(
    tmp_path: Path,
) -> None:
    """The one path of every picture with items (``_Prepared.drawn``), for a tile: with the
    toolbox's largest at 290 pixels the right tile, 300 pixels a side, is asked for in two
    parts a side, of that tile alone, and joined."""
    kit = build_team(
        tmp_path, {}, tiles=TWO, loaded={"toolbox_max_output_image_px": 290}, toolbox=Drawing
    )
    furnished(kit)

    entry = await play(
        hand_over(kit.team, Actor("portals", "tile", tile=2, round=1), brief=BRIEF), kit.clock
    )

    regions = [asked["region"] for asked in overlays(kit)]
    assert len(regions) == 4
    assert min(region["x_px"] for region in regions) == 100
    assert max(region["x_px"] + region["width_px"] for region in regions) == 400
    assert all("scale" not in asked for asked in overlays(kit))
    assert len(entry.images) == 1 and kit.feed == []
    assert "Picture 1: the tile with every wall inside it, and the portals already" in entry.text


async def test_the_final_check_of_a_segmented_trace_is_handed_the_whole_map_with_its_items(
    tmp_path: Path,
) -> None:
    kit = build_team(tmp_path, {}, tiles=TWO)
    furnished(kit)

    entry = await play(
        hand_over(kit.team, Actor("orchestrator", "final_check"), brief=BRIEF), kit.clock
    )

    (asked,) = overlays(kit)
    assert "region" not in asked and "scale" not in asked
    assert sorted(item["id"] for item in asked["geometry"]["walls"]) == ["w1", "w2"]
    assert [item["id"] for item in asked["geometry"]["doors"]] == ["p1"]
    assert [item["id"] for item in asked["geometry"]["lights"]] == ["l1"]
    assert "Picture 1: the whole map with every item drawn and labelled." in entry.text
    assert "The map is 4 columns by 3 rows" in entry.text


BRIEF = Brief("Ink.", "Black.", "Gaps.", "Dots.", "Tables.")


async def test_a_tile_of_the_shipped_settings_on_a_map_of_70_pixels_a_cell_is_shown_closely(
    tmp_path: Path,
) -> None:
    """A 25 by 25 map of 70 pixels a cell, cut with the shipped side of 14 cells and overlap
    of 3: a tile is 980 pixels a side and is enlarged to fill the largest picture a model is
    given, 2000 pixels less the two margins: (2000 - 64) / 980 = 1.9755 times, which is
    138 pixels a cell, above ``close_look_px_per_cell`` = 100."""
    tiles = cut(25, 25, size=14, overlap=3, cell_size_px=70, max_px=2000)
    assert len(tiles) == 4
    kit = build_team(
        tmp_path,
        {},
        image=map_bytes(25 * 70, 25 * 70),
        cell=70,
        tiles=tiles,
        team={"hand_over_candidates": False},
    )
    settings = kit.settings
    segmented = settings.team.segmented
    assert (segmented.tile_size_cells, segmented.tile_overlap_cells) == (14, 3)
    assert (settings.model_image_max_px, settings.team.close_look_px_per_cell) == (2000, 100)
    walls = Actor("walls", "tile", tile=4, round=1)

    entry = await play(hand_over(kit.team, walls, brief=BRIEF), kit.clock)

    (picture,) = entry.images
    shown = CellRange(11, 11, 14, 14)
    per_cell = pixels_per_cell(picture.data, shown)
    assert per_cell == pytest.approx((2000 - 2 * VIEW_MARGIN_PX) / 14, abs=0.5)
    assert 138 <= per_cell < 139
    assert per_cell >= settings.team.close_look_px_per_cell
    assert kit.team.looks[walls] == [shown]


# --- through the service: the run cuts the map ------------------------------------------------

SMALL = SegmentedSettings(
    budget_cap_fixed=Decimal("2.50"),
    budget_cap_per_tile=Decimal("2.50"),
    max_trace_seconds_fixed=1111.0,
    max_trace_seconds_per_tile=1111.0,
    tile_size_cells=3,
    tile_overlap_cells=1,
)
"""Tiles of 3 cells sharing 1: the map of the service's tests, 4 by 3 cells, is cut in two."""


def _seat(request: ModelRequest) -> str:
    offered = {tool.name for tool in request.tools}
    for action, seat in (
        ("write_brief", "brief"),
        ("end_check", "final_check"),
        ("accept_tile", "reviewer"),
        ("place_walls", "walls"),
        ("place_portals", "portals"),
        ("place_lights", "lights"),
    ):
        if action in offered:
            return seat
    raise AssertionError(f"no seat of the team is offered {sorted(offered)}")


_ENDINGS: dict[str, ModelTurn] = {
    "brief": BRIEF_TURN,
    "walls": DONE,
    "portals": DONE,
    "lights": DONE,
    "reviewer": ACCEPT,
    "final_check": END_CHECK,
}


class Scripted:
    """A script for the service, as a function of the request: ``turns`` are played by the
    seat and tile named (``("walls", 1)``), and every seat ends its turn after them."""

    def __init__(self, turns: dict[tuple[str, int], list[ModelTurn]] | None = None) -> None:
        self._turns = turns or {}

    def __call__(self, request: ModelRequest) -> ModelTurn:
        seat = _seat(request)
        first = request.conversation[0]
        assert isinstance(first, UserEntry)
        tile = 2 if "This tile covers columns 1 to 4" in first.text else 1
        step = sum(isinstance(entry, AssistantEntry) for entry in request.conversation)
        turns = self._turns.get((seat, tile), [])
        return turns[step] if step < len(turns) else _ENDINGS[seat]


def small(served_team: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"segmented": SMALL} | (served_team or {})


async def test_a_start_that_asks_for_it_cuts_the_map_with_the_settings(tmp_path: Path) -> None:
    async with serve(tmp_path, Scripted(), team=small()) as served:
        events = await traced(served, segment=True)
        run = served.run
        lines = valid(record_lines(run))

    assert run.team is not None
    assert run.team.tiles == cut(
        4, 3, size=3, overlap=1, cell_size_px=100, max_px=served.settings.model_image_max_px
    )
    assert [(tile.number, tile.x, tile.y, tile.width, tile.height) for tile in run.team.tiles] == [
        (1, 0, 0, 3, 3),
        (2, 1, 0, 3, 3),
    ]
    assert events[-1]["type"] == "completed"
    started = [e for e in events if e["type"] == "phase_started"]
    assert {e["total"] for e in started} == {4}
    assert [e["name"] for e in started][1] == "Tile 1 of 2: Walls"
    header = lines[0]
    assert header["segment_requested"] is True and len(header["tiles"]) == 2
    assert [tile["outcome"] for tile in of(lines, "tile")] == ["accepted", "accepted"]
    assert the(lines, "summary")["phases_total"] == 4


async def test_a_trace_cut_into_several_tiles_has_the_segmented_limits(tmp_path: Path) -> None:
    async with serve(tmp_path, Scripted(), team=small()) as served:
        await traced(served, segment=True)
        run = served.run
        header = record_lines(run)[0]

    assert (run.budget_cap, run.max_trace_seconds) == (Decimal("7.50"), 3333.0)
    # Two tiles: the fixed part and two parts per tile, 2.50 + 2 * 2.50 and 1111 + 2 * 1111.
    assert run.team is not None and len(run.team.tiles) == 2
    assert run.team.limits == SMALL.limits(2) == TeamLimits(Decimal("7.50"), 3333.0)
    assert header["settings"]["budget_cap"] == "7.50"
    assert header["settings"]["max_trace_seconds"] == 3333.0


async def test_the_segmented_time_limit_is_the_one_that_ends_the_trace(tmp_path: Path) -> None:
    def slow(request: ModelRequest) -> Timed | ModelTurn:
        del request
        return Timed(50.0, turn(text="Late."))

    # 3 + 2 * 2 = 7 seconds for the two tiles.
    short = replace(SMALL, max_trace_seconds_fixed=3.0, max_trace_seconds_per_tile=2.0)
    async with serve(
        tmp_path,
        slow,
        team={"segmented": short},
        limits={"max_trace_seconds": 5000.0},
        model_call_timeout_seconds=60.0,
    ) as served:
        events = await traced(served, tick=0.25, segment=True)

    assert events[-1]["type"] == "failed"
    assert "7 seconds" in events[-1]["reason"]
    assert events[-1]["elapsed_seconds"] == pytest.approx(7.0, abs=1.0)


async def test_the_segmented_cap_is_the_one_that_ends_the_trace(tmp_path: Path) -> None:
    # 0.0000004 + 2 * 0.0000003 = 0.000001 for the two tiles.
    low = replace(
        SMALL, budget_cap_fixed=Decimal("0.0000004"), budget_cap_per_tile=Decimal("0.0000003")
    )
    async with serve(tmp_path, Scripted(), team={"segmented": low}) as served:
        events = await traced(served, segment=True)

    assert events[-1]["type"] == "capped"
    assert "0.000001" in events[-1]["reason"]
    assert len(served.adapter.requests) == 1


async def test_a_map_no_larger_than_a_tile_is_one_tile_with_the_unsegmented_limits(
    tmp_path: Path,
) -> None:
    """The switch on, the shipped tile of 14 cells, a map of 4 by 3: a trace as without it."""
    async with serve(tmp_path, Scripted()) as served:
        events = await traced(served, segment=True)
        run = served.run
        header = record_lines(run)[0]

    unsegmented = served.settings.team.unsegmented
    assert served.settings.team.segmented.tile_size_cells == 14
    assert run.team is not None and len(run.team.tiles) == 1
    assert run.team.limits == unsegmented
    assert (run.budget_cap, run.max_trace_seconds) == (
        unsegmented.budget_cap,
        unsegmented.max_trace_seconds,
    )
    assert header["segment_requested"] is True and len(header["tiles"]) == 1
    started = [e for e in events if e["type"] == "phase_started"]
    assert {e["total"] for e in started} == {3} and started[1]["name"] == "Walls"


@pytest.mark.parametrize("stated", [{}, {"segment": False}], ids=["not stated", "off"])
async def test_a_start_that_does_not_ask_for_it_is_not_cut_whatever_the_tiles_side(
    tmp_path: Path, stated: dict[str, Any]
) -> None:
    async with serve(tmp_path, Scripted(), team=small()) as served:
        await traced(served, **stated)
        run = served.run

    assert run.team is not None and len(run.team.tiles) == 1
    assert run.team.limits == served.settings.team.unsegmented
    assert run.budget_cap == served.settings.team.unsegmented.budget_cap


# --- a tile's allowance used up (spec SC-010) -------------------------------------------------


def feed_of(events: list[dict[str, Any]]) -> list[str]:
    """The lines of the feed, in order: a note's text, a tool call's request, or the kind of
    a change."""
    lines: list[str] = []
    for event in events:
        if event["type"] == "reasoning":
            lines.append(event["text"])
        elif event["type"] == "tool_call":
            lines.append(event["request_summary"])
        elif event["type"] in ("items_changed", "items_removed", "wall_opened"):
            lines.append(event["type"])
    return lines


async def test_a_tile_that_uses_up_its_allowance_says_so_and_the_record_holds_every_line(
    tmp_path: Path,
) -> None:
    """Spec SC-010. 16 lines in all: 2 for the brief, 3 for the final check, 6 for tile 1 and
    5 for tile 2.

    - The brief sends its note and passes 1 on: tile 1 has 7.
    - Tile 1 asks for 26 lines that may be left out: the walls role's ten looks (a note and
      a tool call each), the notes of its placing, its change and its ending, and the notes
      of the three other endings. 6 are sent, which leaves the 1 kept for the count, and 20
      are left out. The change is always sent: the tile is at 0. The count is sent: -1.
    - Tile 2 has 5 - 1 = 4 and asks for the 4 notes of its endings: 3 are sent, 1 is left
      out, and the count is sent: 0.
    - The final check has 3 and sends its note.
    """
    looks = [turn(look_at(0.0)) for _ in range(10)]
    place = wall_turn("w", (0.0, 1.0), (0.5, 1.0))
    change = turn(
        ask(
            "change_items",
            note="Longer.",
            items=[{"id": "w", "a": pt(0.0, 1.0), "b": pt(0.75, 1.0)}],
            reason="It runs further.",
        )
    )
    script = Scripted({("walls", 1): [*looks, place, change]})
    async with serve(
        tmp_path,
        script,
        team=small({"feed_share_brief": 2, "feed_share_final_check": 3}),
        loaded={"max_feed_lines": 16},
    ) as served:
        events = await traced(served, segment=True)
        lines = valid(record_lines(served.run))

    assert events[-1]["type"] == "completed"
    feed = feed_of(events)
    one_look = ["Walls, tile 1: A look.", feed[2]]
    assert feed[2].startswith("Walls, tile 1: ")
    assert feed == [
        "Orchestrator: The map is read.",
        *one_look * 3,
        "items_changed",
        "20 more lines were left out of this feed here; the trace record has them all.",
        "Walls, tile 2: Done here.",
        "Portals, tile 2: Done here.",
        "Light sources, tile 2: Done here.",
        "1 more line was left out of this feed here; the trace record has them all.",
        "Orchestrator: The map is checked.",
    ]
    assert len(feed) == 14 <= 16
    # What the feed states it left out is what the record counts, and the record holds all.
    summary = the(lines, "summary")
    assert summary["feed_lines_left_out"] == 20 + 1
    asked_for = [line for line in of(lines, "toolbox_call") if not line["handed_over"]]
    assert len(asked_for) == 10
    assert all(
        line["actor"] == {"agent": "walls", "part": "tile", "tile": 1, "round": 1}
        for line in asked_for
    )
    assert {line["request_summary"] for line in asked_for} == {
        feed[2].removeprefix("Walls, tile 1: ")
    }
    steps = {
        (c["actor"]["agent"], c["actor"].get("tile")): c["steps"] for c in of(lines, "conversation")
    }
    assert steps[("walls", 1)] == 13 and steps[("walls", 2)] == 1
    assert len(of(lines, "model_call")) == 13 + 9
    assert sum(c["steps"] for c in of(lines, "conversation")) == 13 + 9
    assert [(item["what"], item["items"][0]["id"]) for item in of(lines, "item")][:2] == [
        ("placed", "w"),
        ("changed", "w"),
    ]


# --- the record of a seam ---------------------------------------------------------------------


async def test_the_unconnected_ends_answered_are_on_the_walls_roles_line(tmp_path: Path) -> None:
    script = Scripted({("walls", 1): [wall_turn("t1-w", (0.0, 1.0), (2.5, 1.0))]})
    async with serve(tmp_path, script, team=small()) as served:
        await traced(served, segment=True)
        lines = valid(record_lines(served.run))

    by_tile = {
        c["actor"]["tile"]: c for c in of(lines, "conversation") if c["actor"]["agent"] == "walls"
    }
    assert "pushed_back" not in by_tile[1]
    assert by_tile[2]["steps"] == 2
    assert by_tile[2]["pushed_back"] == {
        "unconnected": {"ends": [{"wall": "t1-w", "end": {"x": 2.5, "y": 1.0}}], "more": 0}
    }


async def test_the_doubles_answered_are_on_the_reviewers_and_the_final_checks_lines(
    tmp_path: Path,
) -> None:
    """Two walls of tile 1 over one another along row 2, inside both tiles: both reviewers
    and the final check are told, nobody removes one, and the record states each answer."""
    over = turn(
        ask(
            "place_walls",
            note="Two walls.",
            walls=[
                {"id": "t1-a", "a": pt(0.0, 2.0), "b": pt(2.5, 2.0)},
                {"id": "t1-b", "a": pt(1.0, 2.0), "b": pt(2.5, 2.0)},
            ],
        )
    )
    async with serve(tmp_path, Scripted({("walls", 1): [over]}), team=small()) as served:
        await traced(served, segment=True)
        run = served.run
        lines = valid(record_lines(run))

    pair = {
        "kind": "walls",
        "first": "t1-a",
        "second": "t1-b",
        "a": {"x": 1.0, "y": 2.0},
        "b": {"x": 2.5, "y": 2.0},
        "length": 1.5,
    }
    told = [
        c
        for c in of(lines, "conversation")
        if c["actor"]["agent"] in ("reviewer", "orchestrator") and c["actor"]["part"] != "brief"
    ]
    assert len(told) == 3
    for conversation in told:
        assert conversation["pushed_back"]["doubles"] == {"pairs": [pair], "more": 0}
    # A segmented trace: the final check is told of the double and not of closeness.
    assert set(told[-1]["pushed_back"]) == {"doubles"}
    # Measured and reported only: both walls are on the map at the end.
    assert the(lines, "summary")["counts"]["walls"] == 2
