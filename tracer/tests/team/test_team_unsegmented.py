"""The team's graph on a map of one tile (orchestrated trace, T032; data-model.md section 4;
spec FR-017, FR-023 to FR-025, FR-036, FR-047, FR-052, FR-053).

From hand-written turns keyed by conversation: the order of the conversations, a send-back
and the rounds of review, the final check, the phases the user is shown, the feed with who
speaks, and what a conversation that fails does to its tile and to the trace.
"""

from pathlib import Path
from typing import Any

import pytest

from tests.replay.adapter import ask, turn
from tests.replay.kit import TeamKit, build_team, play
from tests.replay.scripted import BRIEF_KEY, FINAL_CHECK_KEY, ConversationKey
from tracer.adapters.base import ModelTurn, UserEntry
from tracer.agent.graph import Halted
from tracer.contract.models import ItemsAccepted, ItemsRemoved, PhaseStarted, Reasoning
from tracer.team.graph import run_team
from tracer.team.state import Brief, TeamState
from tracer.trace.calls import failed
from tracer.trace.reasons import Cause


def pt(x: float, y: float) -> dict[str, float]:
    return {"x": x, "y": y}


BRIEF_TURN = turn(
    ask(
        "write_brief",
        note="The map is read.",
        style="Ink.",
        walls="Black.",
        portals="Gaps.",
        lights="Dots.",
        leave_out="Tables.",
    )
)
DONE = turn(ask("done", note="Done here."))
ACCEPT = turn(ask("accept_tile", note="The tile is right."))
END_CHECK = turn(ask("end_check", note="The map is checked."))
LOOK = turn(
    ask("crop_region", note="A look.", region={"x": 0.0, "y": 0.0, "width": 1.0, "height": 1.0})
)
NOTHING = turn(text="Hm.")
PLACE_WALL = turn(
    ask("place_walls", note="A wall.", walls=[{"id": "w1", "a": pt(0.0, 1.0), "b": pt(4.0, 1.0)}])
)
PLACE_LIGHT = turn(
    ask("place_lights", note="A lamp.", lights=[{"id": "l1", "position": pt(1.0, 2.0)}])
)


def send_back(**fixes: str) -> ModelTurn:
    listed = [{"role": role, "what": what} for role, what in fixes.items()]
    return turn(ask("send_back", note="Not yet.", fixes=listed))


def plain(**changed: list[ModelTurn]) -> dict[ConversationKey, list[ModelTurn]]:
    """A trace in which every conversation ends at once, with ``changed`` scripts put in:
    ``walls=[...]`` for round 1, ``walls_2=[...]`` for round 2, ``brief`` and ``final_check``.
    """
    scripts: dict[ConversationKey, list[ModelTurn]] = {
        BRIEF_KEY: [BRIEF_TURN],
        ("walls", 1, 1): [DONE],
        ("portals", 1, 1): [DONE],
        ("lights", 1, 1): [DONE],
        ("reviewer", 1, 1): [ACCEPT],
        FINAL_CHECK_KEY: [END_CHECK],
    }
    for name, script in changed.items():
        if name in ("brief", "final_check"):
            scripts[(name, None, None)] = script
        else:
            role, _, round_ = name.partition("_")
            scripts[(role, 1, int(round_ or 1))] = script
    return scripts


async def trace(
    tmp_path: Path, scripts: dict[ConversationKey, list[ModelTurn]], **given: Any
) -> tuple[TeamKit, TeamState]:
    kit = build_team(tmp_path, scripts, **given)
    state = await play(run_team(kit.team), kit.clock)
    return kit, state


async def halted(
    tmp_path: Path, scripts: dict[ConversationKey, list[ModelTurn]], **given: Any
) -> TeamKit:
    kit = build_team(tmp_path, scripts, **given)
    with pytest.raises(Halted):
        await play(run_team(kit.team), kit.clock)
    return kit


def phases(kit: TeamKit) -> list[tuple[str, int, int]]:
    return [(event.name, event.position, event.total) for event in kit.of(PhaseStarted)]


def first_text(kit: TeamKit, key: ConversationKey) -> str:
    first = kit.scripts.requests_of(key)[0].conversation[0]
    assert isinstance(first, UserEntry)
    return first.text


# --- the order of the conversations -----------------------------------------------------------


async def test_the_brief_then_the_four_roles_in_order_then_the_final_check(tmp_path: Path) -> None:
    kit, state = await trace(tmp_path, plain())

    assert kit.scripts.started == [
        BRIEF_KEY,
        ("walls", 1, 1),
        ("portals", 1, 1),
        ("lights", 1, 1),
        ("reviewer", 1, 1),
        FINAL_CHECK_KEY,
    ]
    assert kit.scripts.unplayed == {} and kit.scripts.faults == []
    assert state["final_check_done"] is True
    assert state["brief"] == kit.team.brief == Brief("Ink.", "Black.", "Gaps.", "Dots.", "Tables.")
    assert kit.endings == []
    assert kit.team.progress[1].outcome == "accepted" and kit.team.progress[1].rounds == 1


async def test_each_conversation_has_its_own_prompt_and_is_handed_the_brief(tmp_path: Path) -> None:
    kit, _ = await trace(tmp_path, plain())

    systems = {key: kit.scripts.requests_of(key)[0].system for key in kit.scripts.started}
    assert len(set(systems.values())) == 6
    assert systems[("walls", 1, 1)] == kit.team.prompts.walls
    assert systems[FINAL_CHECK_KEY] == kit.team.prompts.final_check
    assert "Ink." not in first_text(kit, BRIEF_KEY)
    for key in kit.scripts.started[1:]:
        assert "- Style: Ink." in first_text(kit, key), key
        assert len(kit.scripts.requests_of(key)[0].conversation[0].images) >= 1  # type: ignore[union-attr]


async def test_each_role_is_handed_the_map_as_the_roles_before_it_left_it(tmp_path: Path) -> None:
    kit, _ = await trace(tmp_path, plain(walls=[PLACE_WALL, DONE], lights=[PLACE_LIGHT, DONE]))

    assert "- w1: (0.0, 1.0) to (4.0, 1.0), provisional, this tile's" in first_text(
        kit, ("portals", 1, 1)
    )
    assert "- light source l1: (1.0, 2.0), provisional, this tile's" in first_text(
        kit, ("reviewer", 1, 1)
    )
    assert "- wall w1: (0.0, 1.0) to (4.0, 1.0), accepted" in first_text(kit, FINAL_CHECK_KEY)


# --- accepting --------------------------------------------------------------------------------


async def test_accept_tile_accepts_the_tiles_items_and_end_check_whatever_is_left(
    tmp_path: Path,
) -> None:
    late = turn(
        ask("place_lights", note="One more.", lights=[{"id": "late", "position": pt(3.0, 2.0)}])
    )
    kit, _ = await trace(tmp_path, plain(walls=[PLACE_WALL, DONE], final_check=[late, END_CHECK]))

    assert [event.ids for event in kit.of(ItemsAccepted)] == [["w1"], ["late"]]
    assert [item.state for item in kit.team.items.items] == ["accepted", "accepted"]


# --- a send-back and the rounds of review -----------------------------------------------------


async def test_a_send_back_has_the_named_roles_work_again_in_order_then_the_reviewer(
    tmp_path: Path,
) -> None:
    scripts = plain(
        reviewer=[send_back(lights="The brazier.", walls="The east wall.")],
        walls_2=[DONE],
        lights_2=[DONE],
        reviewer_2=[ACCEPT],
    )

    kit, _ = await trace(tmp_path, scripts)

    assert kit.scripts.started[4:] == [
        ("reviewer", 1, 1),
        ("walls", 1, 2),
        ("lights", 1, 2),
        ("reviewer", 1, 2),
        FINAL_CHECK_KEY,
    ]
    assert first_text(kit, ("walls", 1, 2)).endswith("The reviewer asks you to fix: The east wall.")
    assert first_text(kit, ("lights", 1, 2)).endswith("The reviewer asks you to fix: The brazier.")
    assert "- Walls: The east wall." in first_text(kit, ("reviewer", 1, 2))
    assert kit.team.progress[1].rounds == 2 and kit.team.progress[1].outcome == "accepted"


async def test_the_last_round_cannot_send_back(tmp_path: Path) -> None:
    """Two rounds are configured: in the second the send-back is refused and the reviewer
    accepts after removing what it judges wrong."""
    remove = ask("remove_items", note="Then it goes.", ids=["w1"], reason="Still a table.")
    scripts = plain(
        walls=[PLACE_WALL, DONE],
        reviewer=[send_back(walls="w1 is a table.")],
        walls_2=[DONE],
        reviewer_2=[send_back(walls="Still a table."), turn(remove), ACCEPT],
    )

    kit, _ = await trace(tmp_path, scripts)

    assert ("walls", 1, 3) not in kit.scripts.started
    assert kit.ids == [] and len(kit.of(ItemsRemoved)) == 1
    assert kit.team.progress[1].rounds == 2


async def test_with_one_round_of_review_the_first_review_cannot_send_back(tmp_path: Path) -> None:
    scripts = plain(reviewer=[send_back(walls="More."), ACCEPT])

    kit, _ = await trace(tmp_path, scripts, team={"review_rounds": 1})

    assert kit.scripts.started[4:] == [("reviewer", 1, 1), FINAL_CHECK_KEY]


async def test_with_three_rounds_a_tile_can_be_sent_back_twice(tmp_path: Path) -> None:
    scripts = plain(
        reviewer=[send_back(portals="A door.")],
        portals_2=[DONE],
        reviewer_2=[send_back(lights="A lamp.")],
        lights_3=[DONE],
        reviewer_3=[ACCEPT],
    )

    kit, _ = await trace(tmp_path, scripts, team={"review_rounds": 3})

    assert kit.scripts.started[4:] == [
        ("reviewer", 1, 1),
        ("portals", 1, 2),
        ("reviewer", 1, 2),
        ("lights", 1, 3),
        ("reviewer", 1, 3),
        FINAL_CHECK_KEY,
    ]
    # Only what the last review sent back is handed on.
    assert "A door." not in first_text(kit, ("lights", 1, 3))


# --- phases -----------------------------------------------------------------------------------


async def test_a_phase_is_sent_for_the_brief_each_role_at_work_and_the_final_check(
    tmp_path: Path,
) -> None:
    kit, _ = await trace(tmp_path, plain())

    assert phases(kit) == [
        ("Reading the map", 1, 3),
        ("Walls", 2, 3),
        ("Portals", 2, 3),
        ("Light sources", 2, 3),
        ("Reviewer", 2, 3),
        ("Checking the whole map", 3, 3),
    ]


async def test_a_role_working_again_after_a_send_back_is_shown_as_such(tmp_path: Path) -> None:
    scripts = plain(reviewer=[send_back(walls="More.")], walls_2=[DONE], reviewer_2=[ACCEPT])

    kit, _ = await trace(tmp_path, scripts)

    assert phases(kit)[4:] == [
        ("Reviewer", 2, 3),
        ("Walls, again", 2, 3),
        ("Reviewer, again", 2, 3),
        ("Checking the whole map", 3, 3),
    ]


async def test_a_phase_is_sent_before_the_conversations_first_model_call(tmp_path: Path) -> None:
    kit, _ = await trace(tmp_path, plain())

    assert kit.types[:2] == ["phase_started", "reasoning"]


# --- the feed ---------------------------------------------------------------------------------


async def test_every_line_says_who_speaks(tmp_path: Path) -> None:
    kit, _ = await trace(tmp_path, plain(walls=[PLACE_WALL, DONE]))

    assert [event.text for event in kit.of(Reasoning)] == [
        "Orchestrator: The map is read.",
        "Walls: A wall.",
        "Walls: Done here.",
        "Portals: Done here.",
        "Light sources: Done here.",
        "Reviewer: The tile is right.",
        "Orchestrator: The map is checked.",
    ]


async def test_each_part_has_its_allowance_and_says_how_many_lines_it_left_out(
    tmp_path: Path,
) -> None:
    """12 lines in all: 2 for the brief, 3 for the final check, 7 for the tile. The walls role
    alone asks for ten looks, each a note and a tool call."""
    looks = [LOOK] * 10
    kit, _ = await trace(
        tmp_path,
        plain(walls=[*looks, DONE]),
        loaded={"max_feed_lines": 12},
        team={"feed_share_brief": 2, "feed_share_final_check": 3},
    )

    texts = [line[1] if line[0] == "reasoning" else line[2] for line in kit.feed]
    assert texts[0] == "Orchestrator: The map is read."
    tile = texts[1:-1]
    # The brief used 1 of its 2: the tile has 7 + 1 = 8 lines, 7 for notes and tool calls and
    # the last for the count. The tile asked for 24 (ten looks of two lines each and the
    # note of each of the four endings), so 24 - 7 = 17 were left out.
    assert len(tile) == 8
    assert (
        tile[-1] == "17 more lines were left out of this feed here; the trace record has them all."
    )
    assert texts[-1] == "Orchestrator: The map is checked."
    assert len(texts) <= 12
    assert kit.team.budget.left_out_total == 17
    assert len(kit.team.calls.toolbox) >= 10  # nothing is left out of what is kept


# --- a conversation that fails ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("script", "said"),
    [
        ([LOOK, LOOK, DONE], "Walls used up its 2 steps before its work was done."),
        ([NOTHING, NOTHING, NOTHING], "Walls gave output that could not be used."),
    ],
)
async def test_a_role_that_fails_fails_its_tile_alone_and_the_others_still_work(
    tmp_path: Path, script: list[ModelTurn], said: str
) -> None:
    kit, state = await trace(
        tmp_path,
        plain(walls=script, lights=[PLACE_LIGHT, DONE]),
        team={"steps_per_conversation": 3 if script[0] is NOTHING else 2},
    )

    assert kit.scripts.started[1:] == [
        ("walls", 1, 1),
        ("portals", 1, 1),
        ("lights", 1, 1),
        ("reviewer", 1, 1),
        FINAL_CHECK_KEY,
    ]
    line = next(e.text for e in kit.of(Reasoning) if "failed" in e.text)
    assert line == f"{said} The map is recorded as failed; the trace goes on with what is placed."
    progress = kit.team.progress[1]
    assert progress.outcome == "failed"  # whatever the reviewer did
    assert [(f.role, f.round) for f in progress.failed_by] == [("walls", 1)]
    assert [item.state for item in kit.team.items.items] == ["accepted"]  # the reviewer accepted
    assert state["final_check_done"] is True and kit.endings == []


async def test_a_reviewer_that_fails_leaves_the_tiles_items_provisional_until_the_final_check(
    tmp_path: Path,
) -> None:
    kit, _ = await trace(
        tmp_path,
        plain(walls=[PLACE_WALL, DONE], reviewer=[LOOK, LOOK], final_check=[LOOK, END_CHECK]),
        team={"steps_per_conversation": 2},
    )

    assert kit.team.progress[1].outcome == "failed"
    assert [f.role for f in kit.team.progress[1].failed_by] == ["reviewer"]
    # Provisional when the final check started; accepted by end_check.
    assert "- wall w1: (0.0, 1.0) to (4.0, 1.0), provisional" in first_text(kit, FINAL_CHECK_KEY)
    assert "- tile 1: columns 0 to 4, rows 0 to 3" in first_text(kit, FINAL_CHECK_KEY)
    assert [event.ids for event in kit.of(ItemsAccepted)] == [["w1"]]


async def test_the_line_of_a_failed_tile_is_sent_even_when_the_allowance_is_used_up(
    tmp_path: Path,
) -> None:
    kit, _ = await trace(
        tmp_path,
        plain(walls=[LOOK, LOOK]),
        loaded={"max_feed_lines": 5},
        team={"feed_share_brief": 2, "feed_share_final_check": 2, "steps_per_conversation": 2},
    )

    assert any("recorded as failed" in event.text for event in kit.of(Reasoning))


@pytest.mark.parametrize(
    ("changed", "team", "cause"),
    [
        ({"brief": [NOTHING, NOTHING, NOTHING]}, {}, Cause.OUTPUT_UNUSABLE),
        ({"brief": [NOTHING, NOTHING]}, {"steps_per_conversation": 2}, Cause.STEP_LIMIT),
        ({"final_check": [LOOK, LOOK, LOOK]}, {"final_check_steps": 3}, Cause.STEP_LIMIT),
        ({"final_check": [NOTHING, NOTHING, NOTHING]}, {}, Cause.OUTPUT_UNUSABLE),
    ],
)
async def test_a_brief_or_a_final_check_that_fails_ends_the_trace_as_failed(
    tmp_path: Path, changed: dict[str, list[ModelTurn]], team: dict[str, int], cause: Cause
) -> None:
    kit = await halted(tmp_path, plain(**changed), team=team)

    assert kit.endings == [failed(cause)]
    if "brief" in changed:
        assert kit.scripts.started == [BRIEF_KEY]


async def test_the_final_check_is_held_to_its_own_steps_and_keeps_what_is_on_the_map(
    tmp_path: Path,
) -> None:
    kit = await halted(
        tmp_path,
        plain(walls=[PLACE_WALL, DONE], final_check=[LOOK, LOOK, END_CHECK]),
        team={"final_check_steps": 2, "steps_per_conversation": 9},
    )

    assert kit.endings == [failed(Cause.STEP_LIMIT)]
    assert len(kit.scripts.requests_of(FINAL_CHECK_KEY)) == 2
    assert kit.ids == ["w1"]


async def test_a_trace_ended_inside_a_conversation_starts_no_other(tmp_path: Path) -> None:
    two = turn(
        ask(
            "place_walls",
            note="Two walls.",
            walls=[
                {"id": "w1", "a": pt(0.0, 1.0), "b": pt(4.0, 1.0)},
                {"id": "w2", "a": pt(0.0, 2.0), "b": pt(4.0, 2.0)},
            ],
        )
    )
    kit = await halted(tmp_path, plain(walls=[two, DONE]), max_committed_items=1)

    assert kit.endings == [failed(Cause.MOST_COMMITTED_ITEMS)]
    assert kit.scripts.started == [BRIEF_KEY, ("walls", 1, 1)]
