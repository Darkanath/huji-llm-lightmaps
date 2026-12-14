"""One conversation of the team (orchestrated trace, T030; data-model.md section 5; the
team's actions contract).

A conversation is a loop of one model call and the actions of its answer, on the shared step
of the single agent. Here: the actor on every kept call, every ending, the steps running
out, output that cannot be used, and every action handler changing the map only after the
checks and the permission.
"""

from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from tests.replay.adapter import ask, turn
from tests.replay.kit import CELL, TeamKit, build_team, picture_size, play
from tests.replay.scripted import BRIEF_KEY, FINAL_CHECK_KEY, ConversationKey, key_of
from tracer.adapters.base import ModelTurn, ToolResultEntry, UserEntry
from tracer.agent.graph import Halted
from tracer.contract.models import (
    ItemsAccepted,
    ItemsChanged,
    ItemsRemoved,
    Reasoning,
    ToolCall,
    WallOpened,
    WallPlaced,
)
from tracer.fixed import VIEW_MARGIN_PX
from tracer.maps.images import CellRange
from tracer.team.actions import offered_tools
from tracer.team.actor import Actor
from tracer.team.conversation import Ran, run_conversation
from tracer.team.state import Brief
from tracer.team.tiles import Tile
from tracer.trace.calls import CAPPED, failed
from tracer.trace.items import Doer, NewItem
from tracer.trace.reasons import Cause

BRIEF = Actor("orchestrator", "brief")
FINAL = Actor("orchestrator", "final_check")
WALLS = Actor("walls", "tile", tile=1, round=1)
PORTALS = Actor("portals", "tile", tile=1, round=1)
LIGHTS = Actor("lights", "tile", tile=1, round=1)
REVIEWER = Actor("reviewer", "tile", tile=1, round=1)
LAST_REVIEW = Actor("reviewer", "tile", tile=1, round=2)

HAND_OVER = UserEntry(text="This is the tile.")


def pt(x: float, y: float) -> dict[str, float]:
    return {"x": x, "y": y}


def wall(item_id: str, a: tuple[float, float], b: tuple[float, float]) -> dict[str, Any]:
    return {"id": item_id, "a": pt(*a), "b": pt(*b)}


def place_walls(*walls: dict[str, Any]) -> Any:
    return ask("place_walls", note="Placing walls.", walls=list(walls))


DONE = turn(ask("done", note="All placed."))
W1 = wall("w1", (0.0, 1.0), (4.0, 1.0))
W2 = wall("w2", (2.0, 0.0), (2.0, 3.0))


async def run(kit: TeamKit, actor: Actor) -> Ran:
    """The conversation, as after a hand-over that showed the whole map closely: what an
    ending skipped is ``test_push_back``'s."""
    kit.team.looks[actor] = [CellRange(0, 0, kit.team.columns, kit.team.rows)]
    return await play(
        run_conversation(kit.team, actor, system="You are on the team.", hand_over=HAND_OVER),
        kit.clock,
    )


def team_of(tmp_path: Path, actor: Actor, *turns: ModelTurn, **given: Any) -> TeamKit:
    return build_team(tmp_path, {key_of(actor): list(turns)}, **given)


def put(kit: TeamKit, actor: Actor, *items: NewItem) -> None:
    """Items already on the map, placed by ``actor`` before the conversation of the test."""
    kit.team.items.place(list(items), Doer(actor, 1, "Somebody"))


def results(kit: TeamKit, key: ConversationKey, call: int) -> list[ToolResultEntry]:
    """The results the model was given before its ``call``-th call (from 1)."""
    conversation = kit.scripts.requests_of(key)[call - 1].conversation
    found: list[ToolResultEntry] = []
    for entry in reversed(conversation):
        if not isinstance(entry, ToolResultEntry):
            break
        found.insert(0, entry)
    return found


def said(kit: TeamKit, key: ConversationKey, call: int = 2) -> str:
    return " | ".join(entry.text for entry in results(kit, key, call))


# --- what the model is given ------------------------------------------------------------------


async def test_the_model_is_given_the_system_prompt_the_hand_over_and_its_own_actions(
    tmp_path: Path,
) -> None:
    kit = team_of(tmp_path, WALLS, DONE)

    await run(kit, WALLS)

    (request,) = kit.scripts.requests_of(("walls", 1, 1))
    assert request.system == "You are on the team."
    assert request.conversation == (HAND_OVER,)
    assert request.tools == offered_tools(WALLS, kit.settings.team)
    assert request.provider_model == kit.team.models["walls"].provider_model


async def test_a_conversation_is_held_with_the_model_of_its_agent(tmp_path: Path) -> None:
    kit = team_of(tmp_path, REVIEWER, turn(ask("accept_tile", note="Fine.")))
    other = replace(kit.settings.models[0], provider_model="another-model", id="another")
    kit.team.models["reviewer"] = other

    await run(kit, REVIEWER)

    assert kit.scripts.requests_of(("reviewer", 1, 1))[0].provider_model == "another-model"


# --- the actor on every kept call -------------------------------------------------------------


async def test_every_model_call_and_toolbox_call_is_kept_with_its_actor(tmp_path: Path) -> None:
    crop = ask(
        "crop_region", note="A look.", region={"x": 0.0, "y": 0.0, "width": 1.0, "height": 1.0}
    )
    kit = team_of(tmp_path, PORTALS, turn(crop), DONE)

    await run(kit, PORTALS)

    assert [call.actor for call in kit.team.calls.model] == [PORTALS, PORTALS]
    assert [call.step for call in kit.team.calls.model] == [1, 2]
    assert [call.actor for call in kit.team.calls.toolbox] == [PORTALS]
    assert not kit.team.calls.toolbox[0].handed_over


async def test_a_model_call_is_kept_at_the_position_of_its_part(tmp_path: Path) -> None:
    """One tile: the brief is 1, the tile 2, the final check 3."""
    kit = build_team(
        tmp_path,
        {
            BRIEF_KEY: [
                turn(
                    ask(
                        "write_brief",
                        note="n",
                        style="s",
                        walls="w",
                        portals="p",
                        lights="l",
                        leave_out="o",
                    )
                )
            ],
            ("lights", 1, 1): [DONE],
            FINAL_CHECK_KEY: [turn(ask("end_check", note="Checked."))],
        },
    )

    for actor in (BRIEF, LIGHTS, FINAL):
        await run(kit, actor)

    assert [call.phase for call in kit.team.calls.model] == [1, 2, 3]


# --- every ending -----------------------------------------------------------------------------


@pytest.mark.parametrize("actor", [WALLS, PORTALS, LIGHTS])
async def test_done_ends_the_turn_of_a_placing_role(tmp_path: Path, actor: Actor) -> None:
    kit = team_of(tmp_path, actor, DONE)

    ran = await run(kit, actor)

    assert ran == Ran("done", steps=1)
    assert kit.endings == []


async def test_write_brief_keeps_the_brief_and_ends(tmp_path: Path) -> None:
    brief = ask(
        "write_brief",
        note="Read.",
        style="Ink.",
        walls="Black.",
        portals="Gaps.",
        lights="Dots.",
        leave_out="Tables.",
    )
    kit = team_of(tmp_path, BRIEF, turn(brief))

    ran = await run(kit, BRIEF)

    assert ran.outcome == "brief_written"
    assert ran.brief == Brief("Ink.", "Black.", "Gaps.", "Dots.", "Tables.")


async def test_accept_tile_makes_every_provisional_item_of_the_tile_accepted(
    tmp_path: Path,
) -> None:
    kit = team_of(tmp_path, REVIEWER, turn(ask("accept_tile", note="All good.")))
    put(kit, WALLS, NewItem("w1", "wall", ((0.0, 1.0), (4.0, 1.0))))
    put(kit, LIGHTS, NewItem("l1", "light", ((1.0, 2.0),)))
    put(kit, FINAL, NewItem("whole", "light", ((3.0, 2.0),)))

    ran = await run(kit, REVIEWER)

    assert ran.outcome == "accepted"
    assert kit.of(ItemsAccepted)[0].ids == ["w1", "l1"]
    assert [item.state for item in kit.team.items.items] == ["accepted", "accepted", "provisional"]


async def test_accept_tile_with_nothing_on_the_tile_ends_without_an_event(tmp_path: Path) -> None:
    kit = team_of(tmp_path, REVIEWER, turn(ask("accept_tile", note="Empty and right.")))

    ran = await run(kit, REVIEWER)

    assert ran.outcome == "accepted" and kit.of(ItemsAccepted) == []


async def test_send_back_names_the_roles_and_what_each_is_to_fix(tmp_path: Path) -> None:
    fixes = [
        {"role": "walls", "what": "The east wall is missing."},
        {"role": "lights", "what": "The brazier at (3, 2)."},
        {"role": "walls", "what": "w1 is a table."},
    ]
    kit = team_of(tmp_path, REVIEWER, turn(ask("send_back", note="Not yet.", fixes=fixes)))

    ran = await run(kit, REVIEWER)

    assert ran.outcome == "sent_back"
    assert ran.fixes == {
        "walls": "The east wall is missing. w1 is a table.",
        "lights": "The brazier at (3, 2).",
    }


async def test_send_back_is_refused_in_the_last_round_with_the_hint_to_remove_and_accept(
    tmp_path: Path,
) -> None:
    fixes = [{"role": "walls", "what": "Again."}]
    kit = team_of(
        tmp_path,
        LAST_REVIEW,
        turn(ask("send_back", note="Not yet.", fixes=fixes)),
        turn(ask("accept_tile", note="Then so.")),
    )

    ran = await run(kit, LAST_REVIEW)

    assert ran.outcome == "accepted" and ran.fixes == {}
    (refusal,) = results(kit, ("reviewer", 1, 2), 2)
    assert refusal.failed
    assert "last round" in refusal.text and "remove" in refusal.text
    assert "accept_tile" in refusal.text


async def test_end_check_makes_every_item_on_the_map_accepted(tmp_path: Path) -> None:
    kit = team_of(tmp_path, FINAL, turn(ask("end_check", note="Checked.")))
    put(kit, WALLS, NewItem("w1", "wall", ((0.0, 1.0), (4.0, 1.0))))
    put(kit, FINAL, NewItem("whole", "light", ((3.0, 2.0),)))

    ran = await run(kit, FINAL)

    assert ran.outcome == "check_ended"
    assert kit.of(ItemsAccepted)[0].ids == ["w1", "whole"]


async def test_what_follows_an_ending_in_the_same_answer_is_not_carried_out(
    tmp_path: Path,
) -> None:
    kit = team_of(tmp_path, WALLS, turn(ask("done", note="Done."), place_walls(W1)))

    ran = await run(kit, WALLS)

    assert ran.outcome == "done"
    assert kit.ids == [] and kit.of(WallPlaced) == []


# --- the steps running out --------------------------------------------------------------------


async def test_a_role_that_uses_up_its_steps_ends_as_out_of_steps_and_the_trace_goes_on(
    tmp_path: Path,
) -> None:
    kit = team_of(
        tmp_path,
        WALLS,
        turn(place_walls(W1)),
        turn(place_walls(W2)),
        DONE,
        team={"steps_per_conversation": 2},
    )

    ran = await run(kit, WALLS)

    assert ran == Ran("out_of_steps", steps=2)
    assert len(kit.scripts.requests_of(("walls", 1, 1))) == 2
    assert kit.ids == ["w1", "w2"]  # what it placed stays (spec FR-052)
    assert kit.endings == []


async def test_the_final_check_has_its_own_number_of_steps(tmp_path: Path) -> None:
    look = ask(
        "crop_region", note="A look.", region={"x": 0.0, "y": 0.0, "width": 1.0, "height": 1.0}
    )
    kit = team_of(
        tmp_path,
        FINAL,
        *[turn(look)] * 4,
        team={"steps_per_conversation": 1, "final_check_steps": 3},
    )

    ran = await run(kit, FINAL)

    assert ran == Ran("out_of_steps", steps=3)


async def test_the_last_step_may_still_end_the_turn(tmp_path: Path) -> None:
    kit = team_of(tmp_path, WALLS, turn(place_walls(W1)), DONE, team={"steps_per_conversation": 2})

    assert (await run(kit, WALLS)).outcome == "done"


# --- output that cannot be used ---------------------------------------------------------------


async def test_an_unusable_answer_is_corrected_and_none_of_it_is_carried_out(
    tmp_path: Path,
) -> None:
    bad = turn(place_walls(W1), ask("end_check", note="Not mine."))
    kit = team_of(tmp_path, WALLS, bad, DONE)

    ran = await run(kit, WALLS)

    assert ran == Ran("done", steps=2)
    assert kit.ids == []
    first, second = results(kit, ("walls", 1, 1), 2)
    assert first.failed and "none of the answer was carried out" in first.text
    assert second.failed and "not offered" in second.text
    assert [call.outcome for call in kit.team.calls.model] == ["unusable", "answered"]


async def test_an_answer_that_asks_for_nothing_is_told_how_this_conversation_ends(
    tmp_path: Path,
) -> None:
    kit = team_of(
        tmp_path, REVIEWER, turn(text="It looks fine."), turn(ask("accept_tile", note="Fine."))
    )

    await run(kit, REVIEWER)

    last = kit.scripts.requests_of(("reviewer", 1, 1))[1].conversation[-1]
    assert isinstance(last, UserEntry)
    assert "accept_tile" in last.text and "send_back" in last.text
    assert "finish" not in last.text


async def test_output_that_stays_unusable_ends_the_conversation_as_unusable(
    tmp_path: Path,
) -> None:
    """Two corrections are configured: the third unusable answer in a row ends it."""
    kit = team_of(tmp_path, LIGHTS, *[turn(text="Hm.")] * 3, DONE)

    ran = await run(kit, LIGHTS)

    assert ran == Ran("unusable_output", steps=3)
    assert kit.endings == []


async def test_a_usable_answer_starts_the_count_of_corrections_again(tmp_path: Path) -> None:
    nothing = turn(text="Hm.")
    kit = team_of(tmp_path, WALLS, nothing, nothing, turn(place_walls(W1)), nothing, nothing, DONE)

    assert (await run(kit, WALLS)).outcome == "done"


async def test_a_brief_longer_than_the_limit_is_unusable_output(tmp_path: Path) -> None:
    long = ask(
        "write_brief", note="n", style="s" * 30, walls="w", portals="p", lights="l", leave_out="o"
    )
    short = ask(
        "write_brief", note="n", style="s", walls="w", portals="p", lights="l", leave_out="o"
    )
    kit = team_of(tmp_path, BRIEF, turn(long), turn(short), team={"max_brief_chars": 20})

    ran = await run(kit, BRIEF)

    assert ran.outcome == "brief_written" and ran.steps == 2
    assert "at most 20" in said(kit, BRIEF_KEY)


# --- placing ----------------------------------------------------------------------------------


async def test_a_placement_puts_provisional_items_of_the_tile_on_the_map(tmp_path: Path) -> None:
    kit = team_of(tmp_path, WALLS, turn(place_walls(W1, W2)), DONE)

    await run(kit, WALLS)

    placed = kit.of(WallPlaced)
    assert [(event.id, event.state) for event in placed] == [
        ("w1", "provisional"),
        ("w2", "provisional"),
    ]
    w1 = kit.team.items.item_with_id("w1")
    assert w1 is not None and (w1.tile, w1.placed_by, w1.points) == (
        1,
        "walls",
        ((0.0, 1.0), (4.0, 1.0)),
    )
    assert w1.history[0].step == 1
    assert said(kit, ("walls", 1, 1)) == (
        "Placed 2 walls. On the map now: 2 walls, 0 portals, 0 light sources."
    )


@pytest.mark.parametrize(
    ("batch", "cause"),
    [
        ([W1, wall("w1", (0.0, 2.0), (1.0, 2.0))], "more than once"),
        ([wall("c7", (0.0, 2.0), (1.0, 2.0))], "reserved"),
        ([wall("far", (0.0, 2.0), (9.0, 2.0))], "outside the map"),
        ([wall("dot", (1.0, 2.0), (1.0, 2.0))], "same point"),
        ([wall("old", (0.0, 2.0), (1.0, 2.0))], "already used"),
        ([], "no item"),
    ],
)
async def test_a_placement_that_fails_a_check_is_refused_whole_and_nothing_is_placed(
    tmp_path: Path, batch: list[dict[str, Any]], cause: str
) -> None:
    kit = team_of(tmp_path, WALLS, turn(place_walls(*batch)), DONE)
    put(kit, WALLS, NewItem("old", "wall", ((0.0, 0.0), (1.0, 0.0))))

    await run(kit, WALLS)

    (refusal,) = results(kit, ("walls", 1, 1), 2)
    assert refusal.failed and cause in refusal.text and refusal.text.endswith("Nothing was placed.")
    assert kit.ids == ["old"] and len(kit.of(WallPlaced)) == 1
    assert (
        "tool_call",
        "place_walls",
        f"Walls: Place {len(batch)} walls.",
        "failed",
    ) in kit.feed or (
        len(batch) == 1
        and ("tool_call", "place_walls", "Walls: Place 1 wall.", "failed") in kit.feed
    )


async def test_a_role_cannot_place_outside_its_tile_and_the_final_check_can(
    tmp_path: Path,
) -> None:
    """The tile covers columns 0 to 2; the wall runs to column 4."""
    left = Tile(number=1, x=0, y=0, width=2, height=3, scale=1.0)
    right = Tile(number=2, x=1, y=0, width=3, height=3, scale=1.0)
    kit = build_team(
        tmp_path,
        {
            ("walls", 1, 1): [turn(place_walls(W1)), DONE],
            FINAL_CHECK_KEY: [turn(place_walls(W1)), turn(ask("end_check", note="Checked."))],
        },
        tiles=[left, right],
    )

    await run(kit, WALLS)
    assert kit.ids == []
    assert "outside this tile, which covers x from 0 to 2" in said(kit, ("walls", 1, 1))

    await run(kit, FINAL)
    w1 = kit.team.items.item_with_id("w1")
    assert w1 is not None and (w1.tile, w1.placed_by) == (None, "orchestrator")


async def test_the_most_items_on_the_map_ends_the_whole_trace(tmp_path: Path) -> None:
    kit = team_of(tmp_path, WALLS, turn(place_walls(W1, W2)), DONE, max_committed_items=1)

    with pytest.raises(Halted):
        await run(kit, WALLS)

    assert kit.endings == [failed(Cause.MOST_COMMITTED_ITEMS)]
    assert kit.ids == []


# --- changing and removing --------------------------------------------------------------------


async def test_a_role_changes_what_it_placed_and_the_user_reads_who_and_why(
    tmp_path: Path,
) -> None:
    change = ask(
        "change_items",
        note="Fixing.",
        items=[wall("w1", (0.0, 1.5), (4.0, 1.5))],
        reason="  It was off\nthe line. ",
    )
    kit = team_of(tmp_path, WALLS, turn(place_walls(W1)), turn(change), DONE)

    await run(kit, WALLS)

    (changed,) = kit.of(ItemsChanged)
    assert (changed.by, changed.reason) == ("Walls", "It was off the line.")
    w1 = kit.team.items.item_with_id("w1")
    assert w1 is not None and w1.points == ((0.0, 1.5), (4.0, 1.5))
    assert said(kit, ("walls", 1, 1), 3) == "Changed 1 item."


async def test_a_reason_longer_than_the_limit_is_cut_visibly(tmp_path: Path) -> None:
    remove = ask("remove_items", note="Removing.", ids=["w1"], reason="word " * 30)
    kit = team_of(
        tmp_path, WALLS, turn(place_walls(W1)), turn(remove), DONE, team={"max_reason_chars": 12}
    )

    await run(kit, WALLS)

    (removed,) = kit.of(ItemsRemoved)
    assert (removed.ids, removed.by, removed.reason) == (["w1"], "Walls", "word word w…")
    assert kit.ids == []
    assert kit.team.items.gone[0].history[-1].reason == "word word w…"


@pytest.mark.parametrize(
    ("action", "cause"),
    [
        (
            ask(
                "change_items", note="n", items=[wall("theirs", (0.0, 2.0), (1.0, 2.0))], reason="r"
            ),
            "did not place",
        ),
        (ask("remove_items", note="n", ids=["theirs"], reason="r"), "did not place"),
        (
            ask(
                "change_items", note="n", items=[wall("nobody", (0.0, 2.0), (1.0, 2.0))], reason="r"
            ),
            "no item 'nobody'",
        ),
        (ask("remove_items", note="n", ids=["nobody"], reason="r"), "no item 'nobody'"),
        (ask("remove_items", note="n", ids=["mine", "mine"], reason="r"), "more than once"),
        (ask("remove_items", note="n", ids=[], reason="r"), "no item"),
        (
            ask("change_items", note="n", items=[wall("mine", (0.0, 2.0), (9.0, 2.0))], reason="r"),
            "outside the map",
        ),
        (
            ask(
                "change_items",
                note="n",
                items=[{"id": "mine", "position": pt(1.0, 1.0)}],
                reason="r",
            ),
            "two ends",
        ),
        (
            ask(
                "change_items",
                note="n",
                items=[
                    wall("mine", (0.0, 2.0), (1.0, 2.0)),
                    wall("theirs", (0.0, 2.5), (1.0, 2.5)),
                ],
                reason="r",
            ),
            "did not place",
        ),
        (ask("remove_items", note="n", ids=["mine", "accepted"], reason="r"), "is accepted"),
    ],
)
async def test_a_change_or_removal_that_is_not_allowed_or_fails_a_check_changes_nothing(
    tmp_path: Path, action: Any, cause: str
) -> None:
    """Refused whole: the map is as before, no event is sent, and the model is told why."""
    kit = team_of(tmp_path, WALLS, turn(action), DONE)
    put(kit, WALLS, NewItem("mine", "wall", ((0.0, 0.0), (1.0, 0.0))))
    put(kit, PORTALS, NewItem("theirs", "portal", ((0.0, 0.5), (1.0, 0.5))))
    put(kit, WALLS, NewItem("accepted", "wall", ((0.0, 0.2), (1.0, 0.2))))
    kit.team.items.accept(["accepted"], Doer(REVIEWER, 1, "Reviewer"))
    before, events = kit.team.items.items, len(kit.events)

    await run(kit, WALLS)

    (refusal,) = results(kit, ("walls", 1, 1), 2)
    assert refusal.failed and cause in refusal.text
    assert refusal.text.endswith(("Nothing was changed.", "Nothing was removed."))
    assert kit.team.items.items == before
    assert [e.type for e in kit.events[events:]] == ["reasoning", "tool_call", "reasoning"]
    assert kit.of(ToolCall)[-1].outcome == "failed"


async def test_the_reviewer_changes_and_removes_any_provisional_item_of_its_tile(
    tmp_path: Path,
) -> None:
    change = ask(
        "change_items", note="n", items=[{"id": "l1", "position": pt(1.5, 1.5)}], reason="Centre."
    )
    remove = ask("remove_items", note="n", ids=["w1"], reason="A table.")
    kit = team_of(tmp_path, REVIEWER, turn(change, remove), turn(ask("accept_tile", note="Fine.")))
    put(kit, WALLS, NewItem("w1", "wall", ((0.0, 1.0), (4.0, 1.0))))
    put(kit, LIGHTS, NewItem("l1", "light", ((1.0, 2.0),)))

    await run(kit, REVIEWER)

    assert kit.ids == ["l1"]
    assert kit.of(ItemsChanged)[0].by == kit.of(ItemsRemoved)[0].by == "Reviewer"


# --- opening a wall ---------------------------------------------------------------------------


def open_wall(
    wall_id: str = "w1",
    a: tuple[float, float] = (1.0, 1.1),
    b: tuple[float, float] = (2.0, 0.9),
    portal_id: str = "door",
) -> Any:
    return ask(
        "open_wall",
        note="A door.",
        wall_id=wall_id,
        a=pt(*a),
        b=pt(*b),
        portal_id=portal_id,
        reason="A door is drawn here.",
    )


async def test_the_portals_role_opens_a_wall_of_its_tile_as_one_event(tmp_path: Path) -> None:
    kit = team_of(tmp_path, PORTALS, turn(open_wall()), DONE)
    put(kit, WALLS, NewItem("w1", "wall", ((0.0, 1.0), (4.0, 1.0))))

    await run(kit, PORTALS)

    (opened,) = kit.of(WallOpened)
    assert (opened.wall_id, opened.by, opened.reason) == ("w1", "Portals", "A door is drawn here.")
    assert [(p.id, (p.a.x, p.a.y), (p.b.x, p.b.y)) for p in opened.pieces] == [
        ("w1.1", (0.0, 1.0), (1.0, 1.0)),
        ("w1.2", (2.0, 1.0), (4.0, 1.0)),
    ]
    assert (opened.portal.id, opened.portal.a.x, opened.portal.b.x) == ("door", 1.0, 2.0)
    assert kit.ids == ["w1.1", "w1.2", "door"]
    assert said(kit, ("portals", 1, 1)) == (
        "Opened the wall 'w1'. It is now the wall 'w1.1' from (0.0, 1.0) to (1.0, 1.0) and "
        "the wall 'w1.2' from (2.0, 1.0) to (4.0, 1.0); the portal 'door' runs from "
        "(1.0, 1.0) to (2.0, 1.0)."
    )


async def test_an_opening_over_the_whole_wall_leaves_only_the_portal(tmp_path: Path) -> None:
    kit = team_of(tmp_path, PORTALS, turn(open_wall(a=(0.0, 1.0), b=(4.0, 1.0))), DONE)
    put(kit, WALLS, NewItem("w1", "wall", ((0.0, 1.0), (4.0, 1.0))))

    await run(kit, PORTALS)

    assert kit.ids == ["door"]
    assert "Nothing is left of the wall" in said(kit, ("portals", 1, 1))


@pytest.mark.parametrize(
    ("actor", "action", "cause"),
    [
        (PORTALS, open_wall(wall_id="nobody"), "no item 'nobody'"),
        (PORTALS, open_wall(wall_id="l1"), "not a wall"),
        (PORTALS, open_wall(wall_id="done"), "is accepted"),
        (PORTALS, open_wall(a=(1.0, 1.4)), "from the wall"),
        (PORTALS, open_wall(a=(1.0, 1.0), b=(1.0, 1.1)), "the same point"),
        (PORTALS, open_wall(portal_id="l1"), "already used"),
        (PORTALS, open_wall(portal_id="c3"), "reserved"),
    ],
)
async def test_an_opening_that_is_not_allowed_or_cannot_be_cut_changes_nothing(
    tmp_path: Path, actor: Actor, action: Any, cause: str
) -> None:
    kit = team_of(tmp_path, actor, turn(action), DONE)
    put(kit, WALLS, NewItem("w1", "wall", ((0.0, 1.0), (4.0, 1.0))))
    put(kit, LIGHTS, NewItem("l1", "light", ((1.0, 2.0),)))
    put(kit, WALLS, NewItem("done", "wall", ((0.0, 2.0), (4.0, 2.0))))
    kit.team.items.accept(["done"], Doer(REVIEWER, 1, "Reviewer"))
    before = kit.team.items.items

    await run(kit, actor)

    (refusal,) = results(kit, key_of(actor), 2)
    assert refusal.failed and cause in refusal.text
    assert refusal.text.endswith("Nothing was changed.")
    assert kit.team.items.items == before and kit.of(WallOpened) == []


async def test_a_portal_named_like_a_piece_gives_the_piece_another_name(tmp_path: Path) -> None:
    """The portal's identifier is the model's; the pieces' are the backend's."""
    kit = team_of(tmp_path, PORTALS, turn(open_wall(portal_id="w1.2")), DONE)
    put(kit, WALLS, NewItem("w1", "wall", ((0.0, 1.0), (4.0, 1.0))))

    await run(kit, PORTALS)

    assert kit.ids == ["w1.1", "w1.2.1", "w1.2"]


async def test_the_final_check_opens_an_accepted_wall_and_its_pieces_stay_accepted(
    tmp_path: Path,
) -> None:
    kit = team_of(tmp_path, FINAL, turn(open_wall()), turn(ask("end_check", note="Checked.")))
    put(kit, WALLS, NewItem("w1", "wall", ((0.0, 1.0), (4.0, 1.0))))
    kit.team.items.accept(["w1"], Doer(REVIEWER, 1, "Reviewer"))

    await run(kit, FINAL)

    (opened,) = kit.of(WallOpened)
    assert [piece.state for piece in opened.pieces] == ["accepted", "accepted"]
    assert opened.by == "Orchestrator"


# --- the feed ---------------------------------------------------------------------------------


async def test_the_first_note_of_a_step_and_each_toolbox_call_are_shown_with_who_speaks(
    tmp_path: Path,
) -> None:
    crop = ask(
        "crop_region",
        note="Looking at the corner.",
        region={"x": 0.0, "y": 0.0, "width": 1.0, "height": 1.0},
    )
    kit = team_of(tmp_path, WALLS, turn(crop, place_walls(W1)), DONE)

    await run(kit, WALLS)

    assert kit.feed == [
        ("reasoning", "Walls: Looking at the corner."),
        (
            "tool_call",
            "crop_region",
            "Walls: Crop 1 by 1 cells from column 0, row 0.",
            "succeeded",
        ),
        ("reasoning", "Walls: All placed."),
    ]


async def test_the_note_of_an_ending_is_shown_too(tmp_path: Path) -> None:
    kit = team_of(tmp_path, WALLS, DONE)

    await run(kit, WALLS)

    assert kit.feed == [("reasoning", "Walls: All placed.")]


async def test_the_provider_reasoning_is_shown_with_who_speaks_when_that_setting_is_on(
    tmp_path: Path,
) -> None:
    kit = team_of(
        tmp_path,
        WALLS,
        turn(ask("done", note="Done."), reasoning="Thinking."),
        provider_reasoning=True,
    )

    await run(kit, WALLS)

    assert kit.of(Reasoning)[0].text == "Walls: Thinking."


async def test_on_a_map_of_several_tiles_the_tile_is_named_too(tmp_path: Path) -> None:
    tiles = [Tile(1, 0, 0, 2, 3, 1.0), Tile(2, 1, 0, 3, 3, 1.0)]
    actor = Actor("walls", "tile", tile=2, round=1)
    kit = build_team(
        tmp_path,
        {("walls", 2, 1): [turn(place_walls(wall("2-w1", (1.0, 1.0), (4.0, 1.0)))), DONE]},
        tiles=tiles,
    )

    await run(kit, actor)

    assert kit.of(Reasoning)[0].text == "Walls, tile 2: Placing walls."


async def test_a_line_the_parts_allowance_has_no_room_for_is_left_out_and_counted(
    tmp_path: Path,
) -> None:
    """The brief's share is 2 lines: one is sent, the last is held for the count."""
    crop = ask(
        "crop_region", note="A look.", region={"x": 0.0, "y": 0.0, "width": 1.0, "height": 1.0}
    )
    kit = team_of(tmp_path, WALLS, turn(crop), DONE, team={"feed_share_brief": 2})
    assert kit.team.budget.current.kind == "brief"

    await run(kit, WALLS)

    assert kit.feed == [("reasoning", "Walls: A look.")]
    assert kit.team.budget.left_out == 2  # the tool call, and the note of the ending
    assert len(kit.team.calls.toolbox) == 1  # kept all the same


async def test_a_change_is_shown_even_when_the_allowance_is_used_up(tmp_path: Path) -> None:
    remove = ask("remove_items", note="Removing.", ids=["w1"], reason="A table.")
    kit = team_of(
        tmp_path,
        REVIEWER,
        turn(remove),
        turn(ask("accept_tile", note="Fine.")),
        team={"feed_share_brief": 1},
    )
    put(kit, WALLS, NewItem("w1", "wall", ((0.0, 1.0), (4.0, 1.0))))

    await run(kit, REVIEWER)

    assert len(kit.of(ItemsRemoved)) == 1 and kit.feed == []
    assert (kit.team.budget.left, kit.team.budget.left_out) == (0, 2)


# --- toolbox actions --------------------------------------------------------------------------


async def test_a_picture_the_model_asks_for_has_the_whole_maps_numbers_in_a_margin(
    tmp_path: Path,
) -> None:
    crop = ask(
        "crop_region",
        note="A look.",
        region={"x": 1.0, "y": 1.0, "width": 2.0, "height": 1.0},
        scale=2.0,
    )
    kit = team_of(tmp_path, LIGHTS, turn(crop), DONE)

    await run(kit, LIGHTS)

    (result,) = results(kit, ("lights", 1, 1), 2)
    assert picture_size(result.images[0]) == (
        2 * CELL * 2 + 2 * VIEW_MARGIN_PX,
        CELL * 2 + 2 * VIEW_MARGIN_PX,
    )
    assert "columns 1.00 to 3.00" in result.text


async def test_include_placed_draws_the_items_on_the_map(tmp_path: Path) -> None:
    overlay = ask(
        "overlay_geometry",
        note="Checking.",
        include_placed=True,
        walls=[wall("draft", (0.0, 2.0), (1.0, 2.0))],
    )
    kit = team_of(tmp_path, REVIEWER, turn(overlay), turn(ask("accept_tile", note="Fine.")))
    put(kit, WALLS, NewItem("w1", "wall", ((0.0, 1.0), (4.0, 1.0))))

    await run(kit, REVIEWER)

    drawn = kit.toolbox.calls[-1].arguments["geometry"]["walls"]
    assert [item["id"] for item in drawn] == ["w1", "draft"]
    assert kit.of(ToolCall)[0].request_summary == (
        "Reviewer: Draw 1 wall and the items on the map over the whole map."
    )
    assert "Items drawn: w1, draft." in said(kit, ("reviewer", 1, 1))


async def test_a_draft_named_like_an_item_on_the_map_is_refused_in_the_teams_words(
    tmp_path: Path,
) -> None:
    overlay = ask("overlay_geometry", note="Checking.", include_placed=True, walls=[W1])
    kit = team_of(tmp_path, WALLS, turn(place_walls(W1)), turn(overlay), DONE)

    await run(kit, WALLS)

    (refusal,) = results(kit, ("walls", 1, 1), 3)
    assert refusal.failed and "'w1' is already on the map" in refusal.text
    assert "commit" not in refusal.text
    assert kit.toolbox.calls == []
    assert kit.team.calls.toolbox[-1].outcome == "failed"
    assert kit.team.calls.toolbox[-1].actor == WALLS


async def test_a_toolbox_action_that_fails_is_answered_and_the_conversation_goes_on(
    tmp_path: Path,
) -> None:
    crop = ask(
        "crop_region", note="Too far.", region={"x": 900.0, "y": 0.0, "width": 1.0, "height": 1.0}
    )
    kit = team_of(tmp_path, WALLS, turn(crop), DONE)

    ran = await run(kit, WALLS)

    assert ran.outcome == "done"
    assert results(kit, ("walls", 1, 1), 2)[0].failed


async def test_more_actions_than_a_step_may_hold_are_answered_as_not_carried_out(
    tmp_path: Path,
) -> None:
    walls = [place_walls(wall(f"w{n}", (0.0, n / 2), (1.0, n / 2))) for n in range(1, 4)]
    kit = team_of(tmp_path, WALLS, turn(*walls), DONE, max_actions_per_step=2)

    await run(kit, WALLS)

    assert kit.ids == ["w1", "w2"]
    last = results(kit, ("walls", 1, 1), 2)[-1]
    assert last.failed and "2" in last.text


# --- the trace's own limits -------------------------------------------------------------------


async def test_the_cap_of_the_team_ends_the_trace_and_the_answer_is_not_acted_on(
    tmp_path: Path,
) -> None:
    kit = team_of(tmp_path, WALLS, turn(place_walls(W1)), DONE)
    kit.team.limits = replace(kit.team.limits, budget_cap=Decimal("0.000001"))

    with pytest.raises(Halted):
        await run(kit, WALLS)

    assert kit.endings == [CAPPED] and kit.ids == []
