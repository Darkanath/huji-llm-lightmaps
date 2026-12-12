"""The agent's graph (task T022; plan.md "The agent"; data-model.md sections 3, 5 and 7).

Every turn here is written by hand and played by the replay adapter; the toolbox is the fake
one and the clock is moved by hand. No provider is called and no key is needed.
"""

import re
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from tests.replay.abandon import abandon
from tests.replay.adapter import USAGE, Timed, ask, to_last_phase, turn
from tests.replay.kit import CELL, FIRST_VIEW, Kit, build, picture_size, play
from tests.replay.service import PROMPTS_DIR, image_bytes, raw_configuration, settings_for
from tracer.adapters.base import (
    AssistantEntry,
    ModelRequest,
    ModelTurn,
    ProviderFailure,
    ToolResultEntry,
    UserEntry,
)
from tracer.agent.actions import OFFERED_ACTIONS, ToolRequest, offered_tools
from tracer.agent.graph import Halted, read_prompts, recursion_limit, run_graph
from tracer.agent.state import AgentState
from tracer.agent.summaries import shorten
from tracer.contract.models import (
    LightPlaced,
    PhaseStarted,
    PortalPlaced,
    Reasoning,
    ToolCall,
    WallPlaced,
)
from tracer.fixed import STOP_DEADLINE_SECONDS
from tracer.toolbox import (
    InvalidToolboxReply,
    ToolboxError,
    ToolboxTimedOut,
    ToolboxUnreachable,
    ToolSucceeded,
)
from tracer.trace.calls import CAPPED, Ending, failed
from tracer.trace.cost import price
from tracer.trace.reasons import Cause

PHASES = [phase["name"] for phase in raw_configuration()["tracer"]["phases"]]


# --- turns written by hand --------------------------------------------------------------------


def crop(note: str = "Looking at the top-left cell.", x: float = 0.0) -> ToolRequest:
    region = {"x": x, "y": 0.0, "width": 1.0, "height": 1.0}
    return ask("crop_region", note=note, region=region)


def end(note: str = "This phase is done.") -> ToolRequest:
    return ask("end_phase", note=note)


def fin(note: str = "The map is traced.") -> ToolRequest:
    return ask("finish", note=note)


def walls(*ids: str, note: str = "Placing walls.", x: float = 1.0) -> ToolRequest:
    items = [
        {"id": item, "a": {"x": 0.0, "y": float(n)}, "b": {"x": x, "y": float(n)}}
        for n, item in enumerate(ids)
    ]
    return ask("commit_walls", note=note, walls=items)


def always(*requests: ToolRequest) -> Any:
    """A script that gives the same answer to every call."""

    def script(request: ModelRequest) -> ModelTurn:
        return turn(*requests)

    return script


async def run(kit: Kit) -> AgentState | None:
    """Run the graph to its end; None when a node halted it (see ``kit.endings``)."""
    try:
        return await play(run_graph(kit.agent, FIRST_VIEW), kit.clock)
    except Halted:
        return None


def results(state: AgentState) -> list[ToolResultEntry]:
    return [entry for entry in state["conversation"] if isinstance(entry, ToolResultEntry)]


# --- phases -----------------------------------------------------------------------------------


async def test_the_phases_are_the_configured_ones_in_order(tmp_path: Path) -> None:
    kit = build(tmp_path, [turn(end()), turn(end()), turn(end()), turn(end()), turn(fin())])

    state = await run(kit)

    assert state is not None and state["finished"] is True
    assert [(e.name, e.position, e.total) for e in kit.of(PhaseStarted)] == [
        (name, position, len(PHASES)) for position, name in enumerate(PHASES, start=1)
    ]
    assert [e.type for e in kit.events] == ["phase_started"] * 5
    assert kit.endings == []
    assert state["phase_index"] == 4
    assert state["step_count"] == 5


async def test_a_phases_prompt_is_appended_as_a_message(tmp_path: Path) -> None:
    kit = build(tmp_path, [turn(end()), *to_last_phase(3), turn(fin())])

    await run(kit)

    first, second = kit.adapter.requests[:2]
    assert first.conversation == (FIRST_VIEW, UserEntry(text=f"Phase: {PHASES[0]}.\n"))
    assert second.conversation[:2] == first.conversation
    assert isinstance(second.conversation[2], AssistantEntry)
    assert isinstance(second.conversation[3], ToolResultEntry)
    assert second.conversation[4] == UserEntry(text=f"Phase: {PHASES[1]}.\n")
    assert len(second.conversation) == 5


async def test_the_system_prompt_and_the_tools_never_change_within_a_trace(
    tmp_path: Path,
) -> None:
    """Every action is offered in every phase: phases describe and do not restrict."""
    kit = build(
        tmp_path,
        [turn(end()), turn(end()), turn(crop()), turn(end()), turn(end()), turn(fin())],
    )

    await run(kit)

    model = kit.agent.model
    for request in kit.adapter.requests:
        assert request.system == kit.agent.system_prompt == "You trace maps.\n"
        assert request.tools == offered_tools()
        assert request.provider_model == model.provider_model
        assert request.effort == model.effort
        assert request.reasoning is False
        assert request.max_output_tokens == kit.settings.max_output_tokens
        assert request.timeout_seconds == kit.settings.model_call_timeout_seconds
    assert len(kit.adapter.requests) == 6


async def test_end_phase_in_the_last_phase_is_refused_with_a_hint_to_finish(
    tmp_path: Path,
) -> None:
    script = [turn(end()), turn(end()), turn(end()), turn(end()), turn(end()), turn(fin())]
    kit = build(tmp_path, script)

    state = await run(kit)

    assert state is not None
    assert len(kit.of(PhaseStarted)) == 5
    refused = results(state)[4]
    assert refused.failed is True and "finish" in refused.text
    assert kit.feed == []


async def test_finish_before_the_last_phase_is_refused_with_a_hint_to_end_the_phase(
    tmp_path: Path,
) -> None:
    """FR-031: ``finish`` is accepted only in the last phase."""
    script = [turn(end()), turn(fin()), turn(crop()), turn(end()), turn(end()), turn(end())]
    kit = build(tmp_path, [*script, turn(fin())])

    state = await run(kit)

    assert state is not None and state["finished"] is True
    refused = kit.adapter.requests[2].conversation[-1]
    assert isinstance(refused, ToolResultEntry)
    assert refused.failed is True
    assert "end_phase" in refused.text and "last phase" in refused.text
    # No phase is reported that the model did not enter, and the refusal makes no line.
    assert [call.phase for call in kit.agent.calls.model] == [1, 2, 2, 2, 3, 4, 5]
    assert [e.position for e in kit.of(PhaseStarted)] == [1, 2, 3, 4, 5]
    assert [line[0] for line in kit.feed] == ["reasoning", "tool_call"]


async def test_a_refused_finish_leaves_the_rest_of_its_answer_carried_out(tmp_path: Path) -> None:
    """The fourth phase's work is committed with ``finish`` beside it: the work is kept, the
    trace is not finished, and it finishes only from the last phase."""
    script = [
        turn(end()),
        turn(end()),
        turn(end()),
        turn(crop(), fin(), crop(x=1.0)),
        turn(end()),
        turn(fin()),
    ]
    kit = build(tmp_path, script)

    state = await run(kit)

    assert state is not None and state["finished"] is True
    assert [call.tool for call in kit.toolbox.calls] == ["crop_region", "crop_region"]
    fourth = [e for e in kit.adapter.requests[4].conversation if isinstance(e, ToolResultEntry)]
    assert [entry.failed for entry in fourth[-3:]] == [False, True, False]
    assert [e.position for e in kit.of(PhaseStarted)] == [1, 2, 3, 4, 5]
    assert [call.phase for call in kit.agent.calls.model] == [1, 2, 3, 4, 4, 5]


async def test_finish_beside_the_end_phase_that_leads_to_the_last_phase_is_refused(
    tmp_path: Path,
) -> None:
    """The last phase is entered before the trace can finish in it."""
    script = [turn(end()), turn(end()), turn(end()), turn(end(), fin()), turn(fin())]
    kit = build(tmp_path, script)

    state = await run(kit)

    assert state is not None and state["finished"] is True
    assert len(kit.adapter.requests) == 5
    both = [e for e in kit.adapter.requests[4].conversation if isinstance(e, ToolResultEntry)]
    assert [entry.failed for entry in both[-2:]] == [False, True]
    assert kit.agent.calls.model[4].phase == 5


async def test_a_finished_trace_has_entered_every_phase(tmp_path: Path) -> None:
    """FR-035: a phase is reported when the model enters it, and never otherwise."""
    kit = build(tmp_path, [turn(end()), turn(end()), turn(end()), turn(end()), turn(fin())])

    state = await run(kit)

    assert state is not None and state["finished"] is True
    assert state["phase_index"] == len(PHASES) - 1
    assert [e.position for e in kit.of(PhaseStarted)] == [1, 2, 3, 4, 5]
    assert sorted({call.phase for call in kit.agent.calls.model}) == [1, 2, 3, 4, 5]
    assert results(state)[-1].failed is False


async def test_actions_after_finish_in_the_same_step_are_not_carried_out(tmp_path: Path) -> None:
    script = [*to_last_phase(), turn(fin(), crop(note="Too late."), walls("w1"))]
    kit = build(tmp_path, script)

    state = await run(kit)

    assert state is not None and state["finished"] is True
    assert kit.toolbox.calls == []
    assert kit.of(WallPlaced) == []
    after = results(state)[-2:]
    assert [entry.failed for entry in after] == [True, True]
    assert all("Not carried out" in entry.text for entry in after)
    # A line for each, and no note line: no toolbox action or commit was carried out.
    assert kit.feed == [
        ("tool_call", "crop_region", "failed"),
        ("tool_call", "commit_walls", "failed"),
    ]


async def test_actions_around_end_phase_are_carried_out_in_the_phase_that_ends(
    tmp_path: Path,
) -> None:
    kit = build(tmp_path, [turn(crop(), end(), crop(x=1.0)), *to_last_phase(3), turn(fin())])

    state = await run(kit)

    assert state is not None
    assert [call.tool for call in kit.toolbox.calls] == ["crop_region", "crop_region"]
    assert [action.step for action in kit.agent.calls.toolbox] == [1, 1]
    assert [call.phase for call in kit.agent.calls.model] == [1, 2, 3, 4, 5]


async def test_a_second_end_phase_in_one_step_moves_one_phase_only(tmp_path: Path) -> None:
    kit = build(tmp_path, [turn(end(), end()), *to_last_phase(3), turn(fin())])

    state = await run(kit)

    assert state is not None
    assert [call.phase for call in kit.agent.calls.model] == [1, 2, 3, 4, 5]
    first, second = results(state)[:2]
    assert first.failed is False and second.failed is True


# --- corrections ------------------------------------------------------------------------------


async def test_an_answer_without_an_action_is_corrected_and_asked_again(tmp_path: Path) -> None:
    kit = build(tmp_path, [turn(text="The map is done."), *to_last_phase(4), turn(fin())])

    state = await run(kit)

    assert state is not None and state["finished"] is True
    second = kit.adapter.requests[1]
    assert isinstance(second.conversation[-2], AssistantEntry)
    correction = second.conversation[-1]
    assert isinstance(correction, UserEntry) and "action" in correction.text
    assert [call.outcome for call in kit.agent.calls.model][:2] == ["unusable", "answered"]
    assert [call.step for call in kit.agent.calls.model][:2] == [1, 2]
    assert state["corrections_used"] == 0
    assert kit.feed == []


async def test_no_part_of_an_unusable_answer_is_acted_on(tmp_path: Path) -> None:
    """FR-025: one request at fault, and the sound one beside it is not carried out."""
    faulty = ask("crop_region", note="No region given.")
    kit = build(tmp_path, [turn(crop(), walls("w1"), faulty), *to_last_phase(4), turn(fin())])

    state = await run(kit)

    assert state is not None
    assert kit.toolbox.calls == []
    assert kit.of(WallPlaced) == []
    assert kit.feed == []
    answers = results(state)[:3]
    assert [entry.failed for entry in answers] == [True, True, True]
    assert "region" in answers[2].text and "is required" in answers[2].text
    assert "region" not in answers[0].text
    asked = kit.adapter.requests[1].conversation[2]
    assert isinstance(asked, AssistantEntry)
    assert [entry.request_id for entry in answers] == [r.id for r in asked.tool_requests]


@pytest.mark.parametrize("stop", ["truncated", "end"])
async def test_an_answer_that_did_not_stop_for_its_actions_is_unusable(
    tmp_path: Path, stop: Any
) -> None:
    kit = build(tmp_path, [turn(crop(), stop=stop), *to_last_phase(4), turn(fin())])

    state = await run(kit)

    assert state is not None
    assert kit.toolbox.calls == []
    assert results(state)[0].failed is True
    assert kit.agent.calls.model[0].outcome == "unusable"


async def test_the_trace_fails_when_the_corrections_are_used_up(tmp_path: Path) -> None:
    kit = build(tmp_path, always(), output_corrections=2)

    state = await run(kit)

    assert state is None
    assert kit.endings == [failed(Cause.OUTPUT_UNUSABLE)]
    assert len(kit.adapter.requests) == 3  # the answer and two corrections of it


async def test_with_no_corrections_allowed_the_first_unusable_answer_fails_the_trace(
    tmp_path: Path,
) -> None:
    kit = build(tmp_path, always(), output_corrections=0)

    await run(kit)

    assert kit.endings == [failed(Cause.OUTPUT_UNUSABLE)]
    assert len(kit.adapter.requests) == 1


async def test_corrections_are_counted_afresh_after_a_usable_answer(tmp_path: Path) -> None:
    bad = turn(text="Nothing to do.")
    kit = build(
        tmp_path,
        [bad, bad, turn(crop()), bad, bad, *to_last_phase(4), turn(fin())],
        output_corrections=2,
    )

    state = await run(kit)

    assert state is not None and state["finished"] is True
    assert kit.endings == []


# --- limits -----------------------------------------------------------------------------------


async def test_actions_beyond_the_most_of_a_step_are_answered_as_not_carried_out(
    tmp_path: Path,
) -> None:
    script = [turn(crop(), crop(x=1.0), crop(x=2.0), end()), *to_last_phase(4), turn(fin())]
    kit = build(tmp_path, script, max_actions_per_step=2)

    state = await run(kit)

    assert state is not None
    assert len(kit.toolbox.calls) == 2
    third, fourth = results(state)[2:4]
    assert third.failed and fourth.failed
    assert "at most 2 actions" in third.text and "at most 2 actions" in fourth.text
    # The end_phase beyond the limit did not end the phase and has no feed line.
    assert kit.agent.calls.model[1].phase == 1
    assert kit.feed == [
        ("reasoning", "Looking at the top-left cell."),
        ("tool_call", "crop_region", "succeeded"),
        ("tool_call", "crop_region", "succeeded"),
        ("tool_call", "crop_region", "failed"),
    ]


async def test_the_step_limit_ends_the_trace_without_a_further_call(tmp_path: Path) -> None:
    kit = build(tmp_path, always(crop()), step_limit=3)

    state = await run(kit)

    assert state is None
    assert kit.endings == [failed(Cause.STEP_LIMIT)]
    assert len(kit.adapter.requests) == 3
    assert len(kit.toolbox.calls) == 3


async def test_a_correction_is_a_step(tmp_path: Path) -> None:
    """So the step limit bounds every call to the model."""
    kit = build(tmp_path, always(), step_limit=2, output_corrections=5)

    await run(kit)

    assert kit.endings == [failed(Cause.STEP_LIMIT)]
    assert len(kit.adapter.requests) == 2


async def test_the_graph_can_use_every_step_of_the_limit(tmp_path: Path) -> None:
    """The recursion limit is made from the step limit and the number of phases."""
    script = [turn(end()), turn(end()), turn(end()), turn(end()), *[turn(crop())] * 8]
    kit = build(tmp_path, script, step_limit=12)

    await run(kit)

    assert kit.endings == [failed(Cause.STEP_LIMIT)]
    assert len(kit.adapter.requests) == 12
    assert recursion_limit(kit.settings) >= 2 * 12 + len(PHASES) + 1


async def test_the_cap_ends_the_trace_after_the_call_that_reached_it(tmp_path: Path) -> None:
    """FR-046: no further model call; the answer of that call is not acted on."""
    kit = build(tmp_path, always(crop()), budget_cap="0.0001")
    assert price(USAGE, kit.agent.model.prices) >= Decimal("0.0001")

    state = await run(kit)

    assert state is None
    assert kit.endings == [CAPPED]
    assert len(kit.adapter.requests) == 1
    assert kit.toolbox.calls == []
    assert kit.agent.cost.total == price(USAGE, kit.agent.model.prices)


async def test_a_commit_past_the_most_items_is_refused_and_the_trace_fails(
    tmp_path: Path,
) -> None:
    script = [turn(walls("w1", "w2")), turn(walls("w3")), turn(fin())]
    kit = build(tmp_path, script, max_committed_items=2)

    state = await run(kit)

    assert state is None
    assert kit.endings == [failed(Cause.MOST_COMMITTED_ITEMS)]
    assert [e.id for e in kit.of(WallPlaced)] == ["w1", "w2"]
    assert kit.feed[-1] == ("tool_call", "commit_walls", "failed")
    assert [(c.accepted, c.item_ids) for c in kit.agent.calls.commits] == [
        (True, ("w1", "w2")),
        (False, ()),
    ]
    assert len(kit.adapter.requests) == 2


# --- the feed ---------------------------------------------------------------------------------


async def test_a_steps_note_line_is_the_first_note_among_its_toolbox_actions_and_commits(
    tmp_path: Path,
) -> None:
    script = [
        turn(end(note="Ending first."), crop(note="Looking."), walls("w1", note="Placing.")),
        *to_last_phase(3),
        turn(fin(note="Finished.")),
    ]
    kit = build(tmp_path, script)

    await run(kit)

    assert kit.feed == [("reasoning", "Looking."), ("tool_call", "crop_region", "succeeded")]


async def test_the_note_of_end_phase_and_finish_is_never_shown(tmp_path: Path) -> None:
    script = [turn(end(note="A note of end_phase.")), *to_last_phase(3)]
    kit = build(tmp_path, [*script, turn(fin(note="Of finish."))])

    await run(kit)

    assert kit.of(Reasoning) == []


async def test_a_commits_note_is_the_note_line_and_an_accepted_commit_makes_no_tool_line(
    tmp_path: Path,
) -> None:
    kit = build(
        tmp_path,
        [turn(walls("w1", "w2", note="Placing the north wall.")), *to_last_phase(4), turn(fin())],
    )

    state = await run(kit)

    assert state is not None
    assert [e.type for e in kit.events if e.type != "phase_started"] == [
        "reasoning",
        "wall_placed",
        "wall_placed",
    ]
    assert kit.feed == [("reasoning", "Placing the north wall.")]
    answer = results(state)[0]
    assert answer.failed is False and "2 walls" in answer.text
    assert kit.agent.calls.commits[0].item_ids == ("w1", "w2")
    assert kit.agent.calls.commits[0].kind == "walls"


async def test_a_long_note_is_shortened_visibly(tmp_path: Path) -> None:
    long = "Looking at the corner where the two corridors meet, near the stairs."
    kit = build(
        tmp_path, [turn(crop(note=long)), *to_last_phase(4), turn(fin())], max_note_chars=20
    )

    await run(kit)

    text = kit.feed[0][1]
    assert text == shorten(long, 20) and len(text) == 20 and text.endswith("…")


@pytest.mark.parametrize("shown", [True, False])
async def test_the_providers_reasoning_is_a_line_only_when_the_setting_is_on(
    tmp_path: Path, shown: bool
) -> None:
    """FR-085: off, no summary is asked for and none is shown."""
    thought = "The walls here are the dark lines. " * 20
    first = turn(crop(note="Looking."), reasoning=thought)
    script = [first, *to_last_phase(), turn(fin(), reasoning="Done.")]
    kit = build(tmp_path, script, provider_reasoning=shown, max_reasoning_chars=50)

    await run(kit)

    assert all(request.reasoning is shown for request in kit.adapter.requests)
    lines = [line[1] for line in kit.feed if line[0] == "reasoning"]
    if shown:
        assert lines == [shorten(thought, 50), "Looking.", "Done."]
    else:
        assert lines == ["Looking."]


async def test_a_toolbox_action_is_a_tool_line_whether_it_succeeds_or_fails(
    tmp_path: Path,
) -> None:
    kit = build(
        tmp_path,
        [turn(crop(), crop(note="Past the edge.", x=1000.0)), *to_last_phase(4), turn(fin())],
    )

    state = await run(kit)

    assert state is not None
    lines = kit.of(ToolCall)
    assert [(e.tool, e.outcome) for e in lines] == [
        ("crop_region", "succeeded"),
        ("crop_region", "failed"),
    ]
    for line in lines:
        assert line.request_summary and line.outcome_summary
        assert "img-" not in line.request_summary + line.outcome_summary
    assert [entry.failed for entry in results(state)[:2]] == [False, True]
    assert [(c.tool, c.outcome, c.step) for c in kit.agent.calls.toolbox] == [
        ("crop_region", "succeeded", 1),
        ("crop_region", "failed", 1),
    ]
    assert kit.agent.calls.toolbox[1].error_code == "region_out_of_bounds"


async def test_a_refused_commit_is_a_failed_tool_line_and_places_nothing(tmp_path: Path) -> None:
    outside = walls("w1", x=99.0)
    kit = build(tmp_path, [turn(outside), *to_last_phase(4), turn(fin())])

    state = await run(kit)

    assert state is not None
    assert kit.of(WallPlaced) == []
    assert kit.feed == [("reasoning", "Placing walls."), ("tool_call", "commit_walls", "failed")]
    answer = results(state)[0]
    assert answer.failed is True and "w1" in answer.text
    commit = kit.agent.calls.commits[0]
    assert commit.accepted is False and commit.refusal == answer.text and commit.item_ids == ()


async def test_portals_and_light_sources_are_committed_as_walls_are(tmp_path: Path) -> None:
    portal = {"id": "p1", "a": {"x": 0.25, "y": 1.0}, "b": {"x": 0.75, "y": 1.0}}
    light = {"id": "l1", "position": {"x": 0.5, "y": 0.5}}
    script = [
        turn(
            ask("commit_portals", note="A door.", portals=[portal]),
            ask("commit_lights", note="A torch.", lights=[light]),
        ),
        *to_last_phase(4),
        turn(fin()),
    ]
    kit = build(tmp_path, script)

    await run(kit)

    assert [e.type for e in kit.events if e.type.endswith("_placed")] == [
        "portal_placed",
        "light_placed",
    ]
    (portal_placed,) = kit.of(PortalPlaced)
    (light_placed,) = kit.of(LightPlaced)
    assert (portal_placed.id, portal_placed.a.x, portal_placed.b.x) == ("p1", 0.25, 0.75)
    assert (light_placed.id, light_placed.position.x, light_placed.position.y) == ("l1", 0.5, 0.5)
    assert [c.kind for c in kit.agent.calls.commits] == ["portals", "lights"]


# --- pictures ---------------------------------------------------------------------------------


async def test_a_picture_is_given_to_the_model_with_the_cells_it_covers(tmp_path: Path) -> None:
    kit = build(tmp_path, [turn(crop()), *to_last_phase(4), turn(fin())])

    await run(kit)

    answer = kit.adapter.requests[1].conversation[3]
    assert isinstance(answer, ToolResultEntry) and answer.failed is False
    assert "columns 0.00 to 1.00" in answer.text and "img-" not in answer.text
    (picture,) = answer.images
    assert picture.media_type == "image/png"
    assert picture_size(picture) == (CELL, CELL)


async def test_a_picture_larger_than_the_setting_is_reduced_for_the_model(tmp_path: Path) -> None:
    kit = build(tmp_path, [turn(crop()), *to_last_phase(4), turn(fin())], model_image_max_px=256)
    large = kit.store.write_image(image_bytes(1000, 500, "JPEG"))
    region = {"x_px": 0, "y_px": 0, "width_px": 100, "height_px": 50}
    output = {"image_id": large, "width_px": 1000, "height_px": 500, "region": region, "scale": 10}
    kit.toolbox.answer_next("crop_region", ToolSucceeded(output))

    await run(kit)

    answer = kit.adapter.requests[1].conversation[3]
    assert isinstance(answer, ToolResultEntry)
    assert picture_size(answer.images[0]) == (256, 128)


# --- failures ---------------------------------------------------------------------------------


async def test_an_unavailable_provider_is_asked_again_after_the_pause(tmp_path: Path) -> None:
    kit = build(tmp_path, [ProviderFailure("unavailable"), *to_last_phase(4), turn(fin())])

    state = await run(kit)

    assert state is not None and state["finished"] is True
    assert kit.clock.now() == kit.settings.provider_retry_pause_seconds
    calls = kit.agent.calls.model
    assert [(c.step, c.attempt, c.outcome) for c in calls[:2]] == [
        (1, 1, "unavailable"),
        (1, 2, "answered"),
    ]
    assert calls[0].cost == 0 and calls[0].usage.input_tokens == 0
    assert calls[1].started == kit.settings.provider_retry_pause_seconds


@pytest.mark.parametrize(
    ("failure", "cause", "calls"),
    [
        (ProviderFailure("unavailable"), Cause.PROVIDER_ERROR_AFTER_RETRIES, 3),
        (ProviderFailure("unavailable", timed_out=True), Cause.TIMEOUT_AFTER_RETRIES, 3),
        (ProviderFailure("rejected", key_not_accepted=True), Cause.KEY_NOT_ACCEPTED, 1),
        (ProviderFailure("rejected"), Cause.PROVIDER_ERROR_AFTER_RETRIES, 1),
        (ProviderFailure("refused"), Cause.REFUSAL, 1),
    ],
    ids=["error", "timeout", "key", "rejected", "refused"],
)
async def test_a_provider_failure_ends_the_trace_with_its_cause(
    tmp_path: Path, failure: ProviderFailure, cause: Cause, calls: int
) -> None:
    def script(request: ModelRequest) -> ProviderFailure:
        return failure

    kit = build(tmp_path, script, provider_retries=2)

    state = await run(kit)

    assert state is None
    assert kit.endings == [failed(cause)]
    assert len(kit.adapter.requests) == calls
    assert [c.outcome for c in kit.agent.calls.model] == [failure.kind] * calls
    assert [c.attempt for c in kit.agent.calls.model] == list(range(1, calls + 1))


async def test_an_answer_the_provider_refused_ends_the_trace(tmp_path: Path) -> None:
    kit = build(tmp_path, [turn(text="I cannot help with this.", stop="refused")])

    await run(kit)

    assert kit.endings == [failed(Cause.REFUSAL)]
    assert [c.outcome for c in kit.agent.calls.model] == ["refused"]
    assert len(kit.adapter.requests) == 1


@pytest.mark.parametrize(
    ("error", "cause", "outcome"),
    [
        (ToolboxUnreachable("crop_region: refused"), Cause.TOOLBOX_UNREACHABLE, "unreachable"),
        (ToolboxTimedOut("crop_region: no answer"), Cause.TOOLBOX_UNREACHABLE, "unreachable"),
        (InvalidToolboxReply("crop_region: no output"), Cause.UNEXPECTED, "failed"),
    ],
    ids=["unreachable", "timed out", "not the contract"],
)
async def test_a_toolbox_that_does_not_answer_ends_the_trace(
    tmp_path: Path, error: ToolboxError, cause: Cause, outcome: str
) -> None:
    kit = build(tmp_path, [turn(crop(), crop(x=1.0)), turn(fin())])
    kit.toolbox.answer_next("crop_region", error)

    state = await run(kit)

    assert state is None
    assert kit.endings == [failed(cause)]
    assert len(kit.toolbox.calls) == 1  # the second action of the step was not tried
    assert len(kit.adapter.requests) == 1
    assert [c.outcome for c in kit.agent.calls.toolbox] == [outcome]
    assert kit.of(ToolCall) == []


# --- what is kept for the record --------------------------------------------------------------


async def test_every_call_is_kept_with_its_step_its_time_and_its_cost(tmp_path: Path) -> None:
    script = [
        Timed(3.0, turn(crop())),
        turn(end()),
        Timed(2.0, turn(walls("w1"))),
        *to_last_phase(3),
        turn(fin()),
    ]
    kit = build(tmp_path, script)
    kit.toolbox.delay_next("crop_region", 4.0)

    await run(kit)

    calls = kit.agent.calls
    cost = price(USAGE, kit.agent.model.prices)
    assert [(c.step, c.phase, c.attempt, c.outcome) for c in calls.model] == [
        (1, 1, 1, "answered"),
        (2, 1, 1, "answered"),
        (3, 2, 1, "answered"),
        (4, 2, 1, "answered"),
        (5, 3, 1, "answered"),
        (6, 4, 1, "answered"),
        (7, 5, 1, "answered"),
    ]
    assert [(c.started, c.duration_seconds) for c in calls.model] == [
        (0.0, 3.0),
        (7.0, 0.0),
        (7.0, 2.0),
        (9.0, 0.0),
        (9.0, 0.0),
        (9.0, 0.0),
        (9.0, 0.0),
    ]
    assert all(c.usage == USAGE and c.cost == cost for c in calls.model)
    assert kit.agent.cost.total == 7 * cost
    (action,) = calls.toolbox
    assert (action.step, action.tool, action.outcome) == (1, "crop_region", "succeeded")
    assert (action.started, action.duration_seconds) == (3.0, 4.0)
    assert action.request_summary and action.outcome_summary and action.error_code is None
    (commit,) = calls.commits
    assert (commit.step, commit.kind, commit.accepted, commit.item_ids) == (
        3,
        "walls",
        True,
        ("w1",),
    )


# --- a stop abandons what is in flight (FR-043) -----------------------------------------------


async def test_a_model_call_in_flight_is_abandoned_when_the_graphs_task_is_cancelled(
    tmp_path: Path,
) -> None:
    kit = build(tmp_path, [Timed(100.0, turn(fin()))])

    result = await abandon(
        lambda: run_graph(kit.agent, FIRST_VIEW), lambda: kit.adapter.in_flight == 1
    )

    assert result.seconds < STOP_DEADLINE_SECONDS
    assert result.left_running == set()
    assert kit.adapter.abandoned == 1 and kit.adapter.in_flight == 0
    assert len(kit.adapter.requests) == 1
    assert [c.outcome for c in kit.agent.calls.model] == ["abandoned"]
    assert kit.endings == []


async def test_a_toolbox_call_in_flight_is_abandoned_when_the_graphs_task_is_cancelled(
    tmp_path: Path,
) -> None:
    kit = build(tmp_path, [turn(crop(), crop(x=1.0))])
    kit.toolbox.delay_next("crop_region", 100.0)

    result = await abandon(
        lambda: run_graph(kit.agent, FIRST_VIEW), lambda: kit.toolbox.in_flight == 1
    )

    assert result.seconds < STOP_DEADLINE_SECONDS
    assert result.left_running == set()
    assert kit.toolbox.abandoned == 1
    assert len(kit.toolbox.calls) == 1 and len(kit.adapter.requests) == 1
    assert [c.outcome for c in kit.agent.calls.toolbox] == ["abandoned"]
    assert kit.of(ToolCall) == []


async def test_the_pause_before_a_retry_is_abandoned_too(tmp_path: Path) -> None:
    kit = build(tmp_path, [ProviderFailure("unavailable"), turn(fin())])

    result = await abandon(
        lambda: run_graph(kit.agent, FIRST_VIEW), lambda: kit.clock.sleepers == 1
    )

    assert result.seconds < STOP_DEADLINE_SECONDS
    assert result.left_running == set()
    assert len(kit.adapter.requests) == 1
    assert [c.outcome for c in kit.agent.calls.model] == ["unavailable"]


# --- the prompt files -------------------------------------------------------------------------

NAMED = re.compile(r"`([a-z]+(?:_[a-z]+)+)`")
PLACEHOLDER = re.compile(r"\{[a-z_]+\}")


def real_prompts(tmp_path: Path, **changes: object) -> tuple[str, tuple[str, ...]]:
    return read_prompts(settings_for(tmp_path, None, prompts_dir=PROMPTS_DIR, **changes))


def test_there_is_a_system_prompt_and_a_prompt_for_every_phase(tmp_path: Path) -> None:
    system, phases = real_prompts(tmp_path)

    assert len(phases) == len(PHASES)
    assert all(len(text.strip()) > 100 for text in (system, *phases))


def test_the_system_prompt_states_the_limits_of_the_configuration(tmp_path: Path) -> None:
    system, _ = real_prompts(tmp_path, step_limit=37, max_actions_per_step=3, max_trace_seconds=421)

    assert "37 steps" in system
    assert "3 actions" in system
    assert "421 seconds" in system
    assert "final" in system
    assert PLACEHOLDER.search(system) is None


def test_a_placeholder_the_service_does_not_know_is_refused(tmp_path: Path) -> None:
    folder = tmp_path / "own"
    folder.mkdir()
    for phase in raw_configuration()["tracer"]["phases"]:
        (folder / phase["prompt"]).write_text("A phase.\n", encoding="utf-8")
    (folder / "system.md").write_text("At most {steps_allowed} steps.\n", encoding="utf-8")

    with pytest.raises(ValueError, match="steps_allowed"):
        read_prompts(settings_for(tmp_path, prompts_dir=folder))


def test_a_phases_prompt_is_given_as_written(tmp_path: Path) -> None:
    """Only the system prompt has places for the limits."""
    _, phases = real_prompts(tmp_path)

    assert phases[1] == (PROMPTS_DIR / "walls.md").read_text(encoding="utf-8")
    assert all(PLACEHOLDER.search(text) is None for text in phases)


def test_the_system_prompt_says_finish_is_for_the_last_phase_only(tmp_path: Path) -> None:
    """FR-031: what the graph refuses, the model is told beforehand."""
    system, _ = real_prompts(tmp_path)
    phases = system[system.index("## Phases") : system.index("## Limits")]

    assert "`finish`" in phases and "only in the last" in " ".join(phases.split())
    assert "in whatever phase" not in phases
    assert "`end_phase`" in phases


def test_the_prompts_name_only_actions_that_are_offered(tmp_path: Path) -> None:
    system, phases = real_prompts(tmp_path)

    for text in (system, *phases):
        assert set(NAMED.findall(text)) <= set(OFFERED_ACTIONS), NAMED.findall(text)


def test_the_wall_prompt_tells_the_careful_path_in_order(tmp_path: Path) -> None:
    """Ask for candidate lines, choose, join ends, draw the drafts over the map and look, then
    commit."""
    _, phases = real_prompts(tmp_path)
    walls_prompt = phases[1]

    order = ["`detect_segments`", "`join_endpoints`", "`overlay_geometry`", "`commit_walls`"]
    places = [walls_prompt.index(name) for name in order]
    assert places == sorted(places)
    assert "final" in walls_prompt


def test_the_system_prompt_tells_how_positions_are_given(tmp_path: Path) -> None:
    system, _ = real_prompts(tmp_path)

    for needed in ("grid cells", "top-left", "note", "`finish`", "`end_phase`"):
        assert needed in system, needed


def test_an_ending_is_made_only_as_the_table_allows() -> None:
    assert failed(Cause.STEP_LIMIT) == Ending("failed", Cause.STEP_LIMIT)
    for wrong in (
        lambda: Ending("failed"),
        lambda: Ending("completed", Cause.STEP_LIMIT),
        lambda: Ending("capped", Cause.STEP_LIMIT),
        lambda: Ending("failed", Cause.CAP),
        lambda: Ending("completed", reader_went_away=True),
    ):
        with pytest.raises(ValueError):
            wrong()


# --- looking before committing (owner's decision, 2026-12-12) ---------------------------------
#
# These tests build the agent with the rule as the service has it (``look_first=True``); the
# others of this file are given an agent that counts every draft as drawn.


def segment(item_id: str, n: int = 0, x: float = 1.0) -> dict[str, Any]:
    return {"id": item_id, "a": {"x": 0.0, "y": float(n)}, "b": {"x": x, "y": float(n)}}


def draw(*, walls: list[dict[str, Any]] | None = None, portals: list[dict[str, Any]] | None = None,
         include_committed: bool = False) -> ToolRequest:  # fmt: skip
    return ask(
        "overlay_geometry",
        note="Drawing the drafts.",
        walls=walls or [],
        portals=portals or [],
        include_committed=include_committed,
    )


async def test_walls_committed_without_being_drawn_are_refused_and_nothing_is_placed(
    tmp_path: Path,
) -> None:
    kit = build(tmp_path, [turn(walls("w1")), *to_last_phase(4), turn(fin())], look_first=True)

    state = await run(kit)

    assert state is not None
    assert kit.of(WallPlaced) == []
    answer = results(state)[0]
    assert answer.failed is True
    assert "overlay_geometry" in answer.text and "w1" in answer.text
    commit = kit.agent.calls.commits[0]
    assert commit.accepted is False and commit.refusal == answer.text
    assert kit.feed[-1] == ("tool_call", "commit_walls", "failed")


async def test_walls_drawn_in_one_answer_and_committed_in_the_next_are_placed(
    tmp_path: Path,
) -> None:
    script = [turn(draw(walls=[segment("w1")])), turn(walls("w1")), *to_last_phase(4), turn(fin())]
    kit = build(tmp_path, script, look_first=True)

    await run(kit)

    assert [placed.id for placed in kit.of(WallPlaced)] == ["w1"]


async def test_drawing_and_committing_in_one_answer_is_refused(tmp_path: Path) -> None:
    script = [turn(draw(walls=[segment("w1")]), walls("w1")), *to_last_phase(4), turn(fin())]
    kit = build(tmp_path, script, look_first=True)

    state = await run(kit)

    assert state is not None
    assert kit.of(WallPlaced) == []
    assert "later answer" in results(state)[1].text


async def test_portals_are_held_to_the_rule_and_light_sources_are_not(tmp_path: Path) -> None:
    portal = {"id": "p1", "a": {"x": 0.25, "y": 1.0}, "b": {"x": 0.75, "y": 1.0}}
    light = {"id": "l1", "position": {"x": 0.5, "y": 0.5}}
    script = [
        turn(
            ask("commit_portals", note="A door.", portals=[portal]),
            ask("commit_lights", note="A torch.", lights=[light]),
        ),
        turn(draw(portals=[portal])),
        turn(ask("commit_portals", note="A door.", portals=[portal])),
        *to_last_phase(4),
        turn(fin()),
    ]
    kit = build(tmp_path, script, look_first=True)

    await run(kit)

    assert [e.type for e in kit.events if e.type.endswith("_placed")] == [
        "light_placed",
        "portal_placed",
    ]
    assert [commit.accepted for commit in kit.agent.calls.commits] == [False, True, True]


async def test_after_a_commit_the_next_walls_must_be_drawn_again(tmp_path: Path) -> None:
    script = [
        turn(draw(walls=[segment("w1"), segment("w2", 1)])),
        turn(walls("w1")),
        turn(ask("commit_walls", note="The second.", walls=[segment("w2", 1)])),
        *to_last_phase(4),
        turn(fin()),
    ]
    kit = build(tmp_path, script, look_first=True)

    await run(kit)

    assert [placed.id for placed in kit.of(WallPlaced)] == ["w1"]
    assert [commit.accepted for commit in kit.agent.calls.commits] == [True, False]


async def test_a_drawing_that_failed_showed_nothing(tmp_path: Path) -> None:
    """A draft named like a committed item, with the committed items drawn too, is refused
    before the toolbox is called: no picture came back, so nothing was looked at."""
    script = [
        turn(draw(walls=[segment("w1")])),
        turn(walls("w1")),
        turn(draw(walls=[segment("w1"), segment("w2", 1)], include_committed=True)),
        turn(ask("commit_walls", note="The second.", walls=[segment("w2", 1)])),
        *to_last_phase(4),
        turn(fin()),
    ]
    kit = build(tmp_path, script, look_first=True)

    await run(kit)

    assert ("tool_call", "overlay_geometry", "failed") in kit.feed
    assert [placed.id for placed in kit.of(WallPlaced)] == ["w1"]
    assert [commit.accepted for commit in kit.agent.calls.commits] == [True, False]
