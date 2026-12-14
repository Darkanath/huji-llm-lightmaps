"""A conversation that fails (orchestrated trace, T045; spec FR-051 to FR-053, SC-008;
data-model.md sections 2 and 5).

From hand-written turns keyed by conversation, on the map of these tests (4 by 3 cells) cut
by hand into four tiles, two by two, each 3 cells wide and 2 high: neighbours share two
columns or one row. Every wall of these tests lies in a corner of the map that only its own
tile covers, so no role is told of an end left unconnected.

A role or a reviewer that fails, fails its tile alone: the roles after it and the reviewer
still work, the next tile is traced, and nothing on the map is touched. A brief or a final
check that fails ends the trace as failed, with the map as it was.
"""

from pathlib import Path
from typing import Any

import pytest

from tests.api.test_team_start import serve, traced
from tests.contract.test_team_record import of, the, valid
from tests.replay.adapter import ask, turn
from tests.replay.kit import TeamKit, build_team, play
from tests.replay.scripted import BRIEF_KEY, FINAL_CHECK_KEY, ConversationKey
from tests.team.test_team_segmented import Scripted, small
from tests.team.test_team_unsegmented import (
    ACCEPT,
    BRIEF_TURN,
    DONE,
    END_CHECK,
    LOOK,
    NOTHING,
    first_text,
    phases,
    pt,
    send_back,
)
from tracer.adapters.base import ModelTurn
from tracer.agent.graph import Halted
from tracer.contract.models import (
    ItemsAccepted,
    ItemsChanged,
    ItemsRemoved,
    Reasoning,
    WallOpened,
    WallPlaced,
)
from tracer.team.graph import run_team
from tracer.team.parts import Failure
from tracer.team.state import TeamState
from tracer.team.tiles import Tile
from tracer.trace.calls import failed
from tracer.trace.reasons import Cause
from tracer.trace.record import record_lines

FOUR = [
    Tile(1, 0, 0, 3, 2, 2.0),
    Tile(2, 1, 0, 3, 2, 2.0),
    Tile(3, 0, 1, 3, 2, 2.0),
    Tile(4, 1, 1, 3, 2, 2.0),
]
ROLES = ("walls", "portals", "lights", "reviewer")
CORNER = {1: (0.0, 0.5), 2: (3.5, 0.5), 3: (0.0, 2.5), 4: (3.5, 2.5)}
"""Where each tile's wall starts: half a cell long, in the corner only that tile covers."""


def wall_of(tile: int) -> ModelTurn:
    x, y = CORNER[tile]
    return turn(
        ask(
            "place_walls",
            note="A wall.",
            walls=[{"id": f"t{tile}-w", "a": pt(x, y), "b": pt(x + 0.5, y)}],
        )
    )


def four(
    changed: dict[ConversationKey, list[ModelTurn]] | None = None,
) -> dict[ConversationKey, list[ModelTurn]]:
    """A trace of four tiles in which each walls role places its tile's wall and every
    other conversation ends at once, with ``changed`` scripts put in."""
    scripts: dict[ConversationKey, list[ModelTurn]] = {
        BRIEF_KEY: [BRIEF_TURN],
        FINAL_CHECK_KEY: [END_CHECK],
    }
    for tile in CORNER:
        scripts[("walls", tile, 1)] = [wall_of(tile), DONE]
        scripts[("portals", tile, 1)] = [DONE]
        scripts[("lights", tile, 1)] = [DONE]
        scripts[("reviewer", tile, 1)] = [ACCEPT]
    return scripts | (changed or {})


async def trace(
    tmp_path: Path, scripts: dict[ConversationKey, list[ModelTurn]], **given: Any
) -> tuple[TeamKit, TeamState]:
    kit = build_team(tmp_path, scripts, tiles=FOUR, **given)
    state = await play(run_team(kit.team), kit.clock)
    assert kit.scripts.faults == []
    return kit, state


async def halted(
    tmp_path: Path, scripts: dict[ConversationKey, list[ModelTurn]], **given: Any
) -> TeamKit:
    kit = build_team(tmp_path, scripts, tiles=FOUR, **given)
    with pytest.raises(Halted):
        await play(run_team(kit.team), kit.clock)
    assert kit.scripts.faults == []
    return kit


def said(kit: TeamKit) -> list[str]:
    """The lines that say a tile failed."""
    return [event.text for event in kit.of(Reasoning) if "recorded as failed" in event.text]


def outcomes(kit: TeamKit) -> list[str]:
    return [progress.outcome for progress in kit.team.progress.values()]


def states(kit: TeamKit) -> dict[str, str]:
    return {item.id: item.state for item in kit.team.items.items}


def nothing_taken_back(kit: TeamKit) -> None:
    """No item was changed, removed or opened: what was placed is what is on the map."""
    assert kit.of(ItemsChanged) == [] and kit.of(ItemsRemoved) == [] and kit.of(WallOpened) == []
    assert kit.ids == [event.id for event in kit.of(WallPlaced)]


def all_the_conversations() -> list[ConversationKey]:
    return [
        BRIEF_KEY,
        *((role, tile, 1) for tile in CORNER for role in ROLES),
        FINAL_CHECK_KEY,
    ]


# --- spec SC-008: four tiles, the second fails ------------------------------------------------


async def test_of_four_tiles_the_second_fails_alone_and_the_third_and_fourth_are_worked_on(
    tmp_path: Path,
) -> None:
    """The walls role of tile 2 places its wall and uses its second and last step to look."""
    kit, state = await trace(
        tmp_path,
        four({("walls", 2, 1): [wall_of(2), LOOK]}),
        team={"steps_per_conversation": 2},
    )

    # Every conversation of every tile was held, the rest of tile 2 among them.
    assert kit.scripts.started == all_the_conversations()
    assert kit.scripts.unplayed == {}
    assert state["final_check_done"] is True and kit.endings == []
    # Tile 2 failed, and only tile 2.
    assert outcomes(kit) == ["accepted", "failed", "accepted", "accepted"]
    assert kit.team.progress[2].failed_by == [Failure("walls", 1, "out_of_steps")]
    assert [progress.rounds for progress in kit.team.progress.values()] == [1, 1, 1, 1]
    # The feed names the second tile, once, in plain language.
    assert said(kit) == [
        "Walls, tile 2 used up its 2 steps before its work was done. Tile 2 is recorded as "
        "failed; the trace goes on with what is placed."
    ]
    # Every item shown before the failure is still on the map, where it was placed, and the
    # third and fourth tiles placed theirs.
    nothing_taken_back(kit)
    assert kit.ids == ["t1-w", "t2-w", "t3-w", "t4-w"]
    assert [(wall.id, wall.tile) for wall in kit.team.items.walls] == [
        ("t1-w", 1),
        ("t2-w", 2),
        ("t3-w", 3),
        ("t4-w", 4),
    ]
    assert set(states(kit).values()) == {"accepted"}


async def test_the_failure_is_said_before_the_next_role_of_the_tile_starts(
    tmp_path: Path,
) -> None:
    kit, _ = await trace(
        tmp_path,
        four({("walls", 2, 1): [wall_of(2), LOOK]}),
        team={"steps_per_conversation": 2},
    )

    order = [
        event.name if event.type == "phase_started" else "failed"
        for event in kit.events
        if event.type == "phase_started"
        or (isinstance(event, Reasoning) and "recorded as failed" in event.text)
    ]
    at = order.index("failed")
    assert order[at - 1 : at + 2] == ["Tile 2 of 4: Walls", "failed", "Tile 2 of 4: Portals"]
    assert phases(kit)[-1] == ("Checking the whole map", 6, 6)


# --- each role, each way of failing -----------------------------------------------------------


@pytest.mark.parametrize("role", ["walls", "portals", "lights"])
@pytest.mark.parametrize(
    ("script", "cause", "sentence"),
    [
        ([LOOK, LOOK], "out_of_steps", "used up its 2 steps before its work was done."),
        ([NOTHING, NOTHING], "unusable_output", "gave output that could not be used."),
    ],
)
async def test_a_role_that_fails_fails_its_tile_and_the_roles_after_it_and_the_reviewer_work(
    tmp_path: Path, role: str, script: list[ModelTurn], cause: str, sentence: str
) -> None:
    kit, state = await trace(
        tmp_path,
        four({(role, 3, 1): script}),
        team={"steps_per_conversation": 2},
        output_corrections=1,
    )

    assert kit.scripts.started == all_the_conversations()
    assert state["final_check_done"] is True and kit.endings == []
    assert outcomes(kit) == ["accepted", "accepted", "failed", "accepted"]
    assert kit.team.progress[3].failed_by == [Failure(role, 1, cause)]  # type: ignore[arg-type]
    name = {"walls": "Walls", "portals": "Portals", "lights": "Light sources"}[role]
    assert said(kit) == [
        f"{name}, tile 3 {sentence} Tile 3 is recorded as failed; the trace goes on with "
        "what is placed."
    ]
    nothing_taken_back(kit)


async def test_what_the_reviewer_accepts_on_a_failed_tile_is_accepted_as_on_any_tile(
    tmp_path: Path,
) -> None:
    kit, _ = await trace(
        tmp_path,
        four({("portals", 2, 1): [LOOK, LOOK], FINAL_CHECK_KEY: [LOOK, END_CHECK]}),
        team={"steps_per_conversation": 2},
    )

    assert kit.team.progress[2].outcome == "failed"  # whatever the reviewer did
    assert ["t2-w"] in [event.ids for event in kit.of(ItemsAccepted)]
    assert "- wall t2-w: (3.5, 0.5) to (4.0, 0.5), accepted" in first_text(kit, FINAL_CHECK_KEY)


async def test_two_roles_that_fail_on_one_tile_are_both_recorded_and_both_said(
    tmp_path: Path,
) -> None:
    kit, _ = await trace(
        tmp_path,
        four({("walls", 1, 1): [LOOK, LOOK], ("lights", 1, 1): [NOTHING, NOTHING]}),
        team={"steps_per_conversation": 2},
        output_corrections=1,
    )

    assert kit.team.progress[1].failed_by == [
        Failure("walls", 1, "out_of_steps"),
        Failure("lights", 1, "unusable_output"),
    ]
    assert len(said(kit)) == 2
    assert outcomes(kit) == ["failed", "accepted", "accepted", "accepted"]


# --- the rounds -------------------------------------------------------------------------------


async def test_a_role_that_fails_after_a_send_back_is_recorded_with_its_round(
    tmp_path: Path,
) -> None:
    kit, _ = await trace(
        tmp_path,
        four(
            {
                ("reviewer", 2, 1): [send_back(portals="A door is missing.")],
                ("portals", 2, 2): [LOOK, LOOK],
                ("reviewer", 2, 2): [ACCEPT],
            }
        ),
        team={"steps_per_conversation": 2},
    )

    progress = kit.team.progress[2]
    assert (progress.outcome, progress.rounds) == ("failed", 2)
    assert progress.failed_by == [Failure("portals", 2, "out_of_steps")]
    assert ("reviewer", 2, 2) in kit.scripts.started  # the reviewer still reviews
    assert outcomes(kit) == ["accepted", "failed", "accepted", "accepted"]


async def test_a_failed_tile_that_is_sent_back_is_worked_on_again_and_stays_failed(
    tmp_path: Path,
) -> None:
    kit, _ = await trace(
        tmp_path,
        four(
            {
                ("walls", 2, 1): [LOOK, LOOK],
                ("reviewer", 2, 1): [send_back(walls="The corner wall is missing.")],
                ("walls", 2, 2): [wall_of(2), DONE],
                ("reviewer", 2, 2): [ACCEPT],
            }
        ),
        team={"steps_per_conversation": 2},
    )

    progress = kit.team.progress[2]
    assert (progress.outcome, progress.rounds) == ("failed", 2)
    assert progress.failed_by == [Failure("walls", 1, "out_of_steps")]
    assert states(kit)["t2-w"] == "accepted"


# --- the reviewer -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("script", "cause"),
    [([LOOK, LOOK], "out_of_steps"), ([NOTHING, NOTHING], "unusable_output")],
)
async def test_a_reviewer_that_fails_leaves_its_tiles_items_provisional_and_the_trace_goes_on(
    tmp_path: Path, script: list[ModelTurn], cause: str
) -> None:
    """The final check looks once before it ends, so that what it was handed can be read."""
    kit, state = await trace(
        tmp_path,
        four({("reviewer", 2, 1): script, FINAL_CHECK_KEY: [LOOK, END_CHECK]}),
        team={"steps_per_conversation": 2},
        output_corrections=1,
    )

    assert kit.scripts.started == all_the_conversations()  # no second round: nothing sent back
    assert outcomes(kit) == ["accepted", "failed", "accepted", "accepted"]
    assert kit.team.progress[2].failed_by == [Failure("reviewer", 1, cause)]  # type: ignore[arg-type]
    assert said(kit)[0].startswith("Reviewer, tile 2 ")
    # Tile 2's wall alone is provisional when the final check starts ...
    handed = first_text(kit, FINAL_CHECK_KEY)
    assert "- wall t2-w: (3.5, 0.5) to (4.0, 0.5), provisional" in handed
    for tile in (1, 3, 4):
        x, y = CORNER[tile]
        assert f"- wall t{tile}-w: ({x}, {y}) to ({x + 0.5}, {y}), accepted" in handed
    # ... and no one accepted it before the final check ended.
    assert [event.ids for event in kit.of(ItemsAccepted)] == [
        ["t1-w"],
        ["t3-w"],
        ["t4-w"],
        ["t2-w"],
    ]
    assert state["final_check_done"] is True
    nothing_taken_back(kit)


# --- every tile failed ------------------------------------------------------------------------


async def test_with_every_tile_failed_the_final_check_still_runs_and_the_trace_completes(
    tmp_path: Path,
) -> None:
    kit, state = await trace(
        tmp_path,
        four({("lights", tile, 1): [LOOK, LOOK] for tile in CORNER}),
        team={"steps_per_conversation": 2},
    )

    assert outcomes(kit) == ["failed"] * 4
    assert said(kit) == [
        f"Light sources, tile {tile} used up its 2 steps before its work was done. Tile "
        f"{tile} is recorded as failed; the trace goes on with what is placed."
        for tile in CORNER
    ]
    assert kit.scripts.started == all_the_conversations()
    assert state["final_check_done"] is True and kit.endings == []
    assert kit.ids == ["t1-w", "t2-w", "t3-w", "t4-w"]


async def test_with_every_reviewer_failed_everything_is_provisional_until_the_final_check_ends(
    tmp_path: Path,
) -> None:
    kit = await halted(
        tmp_path,
        four(
            {("reviewer", tile, 1): [LOOK, LOOK] for tile in CORNER}
            | {FINAL_CHECK_KEY: [NOTHING, NOTHING]}
        ),
        team={"steps_per_conversation": 2},
        output_corrections=1,
    )

    assert outcomes(kit) == ["failed"] * 4
    assert kit.endings == [failed(Cause.OUTPUT_UNUSABLE)]
    # The final check failed: nothing was accepted because the trace stopped.
    assert kit.of(ItemsAccepted) == []
    assert states(kit) == dict.fromkeys(["t1-w", "t2-w", "t3-w", "t4-w"], "provisional")


# --- the brief and the final check ------------------------------------------------------------


@pytest.mark.parametrize(
    ("script", "cause"),
    [([NOTHING, NOTHING], Cause.OUTPUT_UNUSABLE), ([NOTHING], Cause.STEP_LIMIT)],
)
async def test_a_brief_that_fails_ends_the_trace_as_failed_before_any_tile(
    tmp_path: Path, script: list[ModelTurn], cause: Cause
) -> None:
    steps = 1 if cause is Cause.STEP_LIMIT else 2
    kit = await halted(
        tmp_path,
        four({BRIEF_KEY: script}),
        team={"steps_per_conversation": steps},
        output_corrections=1,
    )

    assert kit.endings == [failed(cause)]
    assert kit.scripts.started == [BRIEF_KEY]
    assert outcomes(kit) == ["pending"] * 4 and said(kit) == []
    assert kit.ids == []


@pytest.mark.parametrize(
    ("script", "cause"),
    [([LOOK, LOOK], Cause.STEP_LIMIT), ([NOTHING, NOTHING], Cause.OUTPUT_UNUSABLE)],
)
async def test_a_final_check_that_fails_ends_the_trace_as_failed_and_keeps_the_map_as_it_was(
    tmp_path: Path, script: list[ModelTurn], cause: Cause
) -> None:
    """Tile 2's reviewer failed too, so one wall is provisional: it stays provisional."""
    kit = await halted(
        tmp_path,
        four({("reviewer", 2, 1): [LOOK, LOOK], FINAL_CHECK_KEY: script}),
        team={"steps_per_conversation": 2, "final_check_steps": 2},
        output_corrections=1,
    )

    assert kit.endings == [failed(cause)]
    assert outcomes(kit) == ["accepted", "failed", "accepted", "accepted"]
    assert states(kit) == {
        "t1-w": "accepted",
        "t2-w": "provisional",
        "t3-w": "accepted",
        "t4-w": "accepted",
    }
    nothing_taken_back(kit)
    # The final check is not a tile: its failure is the trace's, and no tile is named for it.
    assert len(said(kit)) == 1 and said(kit)[0].startswith("Reviewer, tile 2 ")


# --- the record of a trace with a failed tile -------------------------------------------------


async def test_the_record_says_which_tile_failed_by_whom_and_that_the_export_is_partial(
    tmp_path: Path,
) -> None:
    """Through the service, the map cut in two: the portals role of tile 2 never acts."""
    script = Scripted({("portals", 2): [NOTHING, NOTHING, NOTHING]})
    async with serve(tmp_path, script, team=small()) as served:
        events = await traced(served, segment=True)
        run = served.run
        lines = valid(record_lines(run))

    assert events[-1]["type"] == "completed"
    assert [(tile["number"], tile["outcome"], tile["rounds"]) for tile in of(lines, "tile")] == [
        (1, "accepted", 1),
        (2, "failed", 1),
    ]
    first, second = of(lines, "tile")
    assert first["failed_by"] == []
    assert second["failed_by"] == [{"role": "portals", "round": 1, "cause": "unusable_output"}]
    summary = the(lines, "summary")
    assert summary["ending"] == "completed" and summary["failed_tiles"] == [2]
    assert summary["partial"] is True and summary["export_partial_because"] == "failed_tile"
    assert "partial_because" not in summary
    assert run.failed_tiles == (2,) and run.export_complete is False
    assert any(
        event["type"] == "reasoning" and event["text"].startswith("Portals, tile 2 gave output")
        for event in events
    )


async def test_a_completed_trace_with_no_failed_tile_is_complete(tmp_path: Path) -> None:
    async with serve(tmp_path, Scripted(), team=small()) as served:
        await traced(served, segment=True)
        run = served.run
        summary = the(valid(record_lines(run)), "summary")

    assert run.failed_tiles == () and run.export_complete is True
    assert summary["partial"] is False and "export_partial_because" not in summary
