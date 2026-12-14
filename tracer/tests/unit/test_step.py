"""The shared step as the team uses it (orchestrated trace, task T019b).

``tracer.agent.step`` holds one model call and one toolbox action for any conversation with a
model. The single agent's use of it is held by ``tests/agent``; here is what the team needs of
it and the single agent does not use: an actor on the kept calls, no phase, a cap of its own,
a feed that can add a prefix or send nothing, items held by another store than the committed
items, and a list of offered actions of its own.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import Literal, NoReturn

import pytest
from pydantic import BaseModel, ConfigDict

from tests.replay.adapter import ask, turn
from tests.replay.kit import Kit, build, picture_size, play
from tests.replay.service import image_bytes
from tracer.adapters.base import ModelAdapter, ToolResultEntry, UserEntry
from tracer.agent import answer
from tracer.agent.actions import CropRegion, OverlayGeometry, Region, parse_answer
from tracer.agent.answer import ToolRequest, Unusable, Usable
from tracer.agent.graph import Halted
from tracer.agent.step import (
    EventFeed,
    FeedSink,
    StepParts,
    call_model,
    correction,
    toolbox_action,
    why_unusable,
)
from tracer.agent.toolbox_actions import PlacedItems, Supplied, call_for
from tracer.clock import Clock
from tracer.config import ModelSettings, Settings
from tracer.contract.models import Reasoning, ToolCall
from tracer.store import Store
from tracer.team.actor import Actor
from tracer.toolbox import Toolbox, ToolFailed
from tracer.trace.calls import CAPPED, NO_PHASE, Calls, Ending, ModelCall
from tracer.trace.calls import ToolboxAction as KeptToolboxAction
from tracer.trace.committed import LightSource, Portal, Wall
from tracer.trace.cost import CostMeter, Usage

WALLS_ON_TILE_2 = Actor(agent="walls", part="tile", tile=2, round=1)


@dataclass
class Prefixed:
    """A feed that says who is speaking."""

    events: EventFeed
    prefix: str

    def reasoning(self, text: str) -> None:
        self.events.reasoning(f"{self.prefix}: {text}")

    def tool_call(
        self,
        tool: str,
        request_summary: str,
        outcome: Literal["succeeded", "failed"],
        outcome_summary: str,
    ) -> None:
        self.events.tool_call(tool, f"{self.prefix}: {request_summary}", outcome, outcome_summary)


class Silent:
    """A feed that sends nothing: a call the backend makes for itself."""

    def reasoning(self, text: str) -> None:
        del text

    def tool_call(
        self,
        tool: str,
        request_summary: str,
        outcome: Literal["succeeded", "failed"],
        outcome_summary: str,
    ) -> None:
        del tool, request_summary, outcome, outcome_summary


@dataclass(frozen=True)
class OtherStore:
    """Items held by something that is not the committed items."""

    walls: Sequence[Wall] = ()
    portals: Sequence[Portal] = ()
    lights: Sequence[LightSource] = ()

    def item_with_id(self, item_id: str) -> object | None:
        held = (*self.walls, *self.portals, *self.lights)
        return next((item for item in held if item.id == item_id), None)


@dataclass
class Parts:
    """What a conversation of the team would give the step."""

    settings: Settings
    model: ModelSettings
    adapter: ModelAdapter
    toolbox: Toolbox
    store: Store
    clock: Clock
    feed: FeedSink
    committed: PlacedItems
    cost: CostMeter
    calls: Calls
    supplied: Supplied
    budget_cap: Decimal
    actor: Actor | None
    endings: list[Ending]

    def halt(self, ending: Ending) -> NoReturn:
        self.endings.append(ending)
        raise Halted


def parts_of(kit: Kit, **changes: object) -> Parts:
    agent = kit.agent
    given: dict[str, object] = {
        "settings": agent.settings,
        "model": agent.model,
        "adapter": agent.adapter,
        "toolbox": agent.toolbox,
        "store": agent.store,
        "clock": agent.clock,
        "feed": EventFeed(agent.events),
        "committed": OtherStore(),
        "cost": agent.cost,
        "calls": agent.calls,
        "supplied": agent.supplied,
        "budget_cap": agent.settings.budget_cap,
        "actor": WALLS_ON_TILE_2,
        "endings": kit.endings,
    }
    return Parts(**(given | changes))  # type: ignore[arg-type]  # the test's own fields


CROP = CropRegion(note="Looking closely.", region=Region(x=0.0, y=0.0, width=1.0, height=1.0))
ASK = (UserEntry(text="Go on."),)


async def one_call(parts: StepParts, kit: Kit, *, phase: int | None = None) -> None:
    await play(
        call_model(parts, step=1, phase=phase, system="s", tools=(), conversation=ASK), kit.clock
    )


# --- the single agent is a set of parts, with no actor ----------------------------------------


def test_the_single_agent_gives_its_own_cap_its_queue_as_the_feed_and_no_actor(
    tmp_path: Path,
) -> None:
    agent = build(tmp_path, []).agent

    assert agent.budget_cap == agent.settings.budget_cap
    assert agent.actor is None
    assert agent.feed == EventFeed(agent.events)


async def test_a_call_kept_without_an_actor_has_none(tmp_path: Path) -> None:
    kit = build(tmp_path, [turn(ask("finish", note="Done."))])
    parts = parts_of(kit, actor=None)

    await one_call(parts, kit, phase=3)
    await play(toolbox_action(parts, step=1, request_id="r", action=CROP), kit.clock)

    assert kit.agent.calls.model[0].actor is None and kit.agent.calls.model[0].phase == 3
    assert kit.agent.calls.toolbox[0].actor is None


# --- the actor and the phase ------------------------------------------------------------------


async def test_a_model_call_is_kept_with_the_actor_of_its_parts_and_outside_any_phase(
    tmp_path: Path,
) -> None:
    kit = build(tmp_path, [turn(ask("finish", note="Done."))])

    await one_call(parts_of(kit), kit)

    (kept,) = kit.agent.calls.model
    assert kept.actor == WALLS_ON_TILE_2
    assert kept.phase == NO_PHASE == 0
    assert (kept.step, kept.attempt, kept.outcome) == (1, 1, "answered")


async def test_a_toolbox_action_is_kept_with_the_actor_of_its_parts(tmp_path: Path) -> None:
    kit = build(tmp_path, [])

    await play(toolbox_action(parts_of(kit), step=4, request_id="r", action=CROP), kit.clock)

    (kept,) = kit.agent.calls.toolbox
    assert kept.actor == WALLS_ON_TILE_2
    assert (kept.step, kept.tool, kept.outcome) == (4, "crop_region", "succeeded")


def test_an_answer_marked_unusable_keeps_its_actor_and_its_phase() -> None:
    usage = Usage(input_tokens=1, cached_input_tokens=0, cache_write_tokens=0, output_tokens=1)
    calls = Calls()
    calls.add(ModelCall(2, NO_PHASE, 1, 0.0, 1.0, "answered", usage, Decimal(1), WALLS_ON_TILE_2))

    calls.last_answer_was_unusable()

    assert calls.model == [
        ModelCall(2, NO_PHASE, 1, 0.0, 1.0, "unusable", usage, Decimal(1), WALLS_ON_TILE_2)
    ]


# --- the cap ----------------------------------------------------------------------------------


async def test_the_cap_is_the_one_of_the_parts_not_the_single_agents(tmp_path: Path) -> None:
    kit = build(tmp_path, [turn(ask("finish", note="Done."))])
    assert kit.settings.budget_cap > Decimal("0.000001")

    with pytest.raises(Halted):
        await one_call(parts_of(kit, budget_cap=Decimal("0.000001")), kit)

    assert kit.endings == [CAPPED]
    assert kit.agent.calls.model[0].outcome == "answered"


async def test_a_cap_above_the_single_agents_lets_the_call_through(tmp_path: Path) -> None:
    kit = build(tmp_path, [turn(ask("finish", note="Done."))], budget_cap="0.000001")
    assert kit.settings.budget_cap == Decimal("0.000001")

    await one_call(parts_of(kit, budget_cap=Decimal("100")), kit)

    assert kit.endings == []


# --- the feed ---------------------------------------------------------------------------------


async def test_the_feed_of_the_parts_can_add_a_prefix(tmp_path: Path) -> None:
    script = [turn(ask("finish", note="Done."), reasoning="I see a hall.")]
    kit = build(tmp_path, script, provider_reasoning=True)
    parts = parts_of(kit, feed=Prefixed(EventFeed(kit.agent.events), "Walls, tile 2"))

    await one_call(parts, kit)
    await play(toolbox_action(parts, step=1, request_id="r", action=CROP), kit.clock)

    (reasoning,) = kit.of(Reasoning)
    (tool_call,) = kit.of(ToolCall)
    assert reasoning.text == "Walls, tile 2: I see a hall."
    assert tool_call.request_summary.startswith("Walls, tile 2: ")
    assert (tool_call.tool, tool_call.outcome) == ("crop_region", "succeeded")


async def test_the_feed_of_the_parts_can_send_nothing_and_the_calls_are_kept_all_the_same(
    tmp_path: Path,
) -> None:
    script = [turn(ask("finish", note="Done."), reasoning="I see a hall.")]
    kit = build(tmp_path, script, provider_reasoning=True)
    parts = parts_of(kit, feed=Silent())

    await one_call(parts, kit)
    entry = await play(toolbox_action(parts, step=1, request_id="r", action=CROP), kit.clock)

    assert kit.events == ()
    assert len(kit.agent.calls.model) == 1 and len(kit.agent.calls.toolbox) == 1
    assert isinstance(entry, ToolResultEntry) and not entry.failed and entry.images


# --- items held by another store --------------------------------------------------------------

DRAFT = {"id": "w1", "a": {"x": 0.0, "y": 0.0}, "b": {"x": 1.0, "y": 0.0}}


def overlay(**given: object) -> OverlayGeometry:
    return OverlayGeometry.model_validate(
        {"name": "overlay_geometry", "note": "Drawing.", "walls": [DRAFT]} | given
    )


def test_an_identifier_in_use_is_asked_of_whatever_holds_the_items(tmp_path: Path) -> None:
    supplied = build(tmp_path, []).agent.supplied
    holding = OtherStore(walls=(Wall("w1", (0.0, 0.0), (2.0, 0.0)),))

    refused = call_for(overlay(include_committed=True), supplied, holding)
    drawn = call_for(overlay(include_committed=True), supplied, OtherStore())

    assert isinstance(refused, ToolFailed)
    assert (refused.code, refused.field) == ("duplicate_id", "walls[0].id")
    assert not isinstance(drawn, ToolFailed)


def test_the_items_drawn_with_the_drafts_are_read_from_whatever_holds_them(
    tmp_path: Path,
) -> None:
    supplied = build(tmp_path, []).agent.supplied
    holding = OtherStore(
        walls=(Wall("held", (0.0, 0.0), (2.0, 0.0)),),
        portals=(Portal("door", (1.0, 1.0), (2.0, 1.0)),),
        lights=(LightSource("lamp", (0.5, 0.5)),),
    )

    call = call_for(overlay(include_committed=True), supplied, holding)

    assert not isinstance(call, ToolFailed)
    said = str(call.arguments)
    assert "'held'" in said and "'door'" in said and "'lamp'" in said and "'w1'" in said


async def test_a_toolbox_action_refused_for_an_identifier_in_use_is_answered_and_kept(
    tmp_path: Path,
) -> None:
    kit = build(tmp_path, [])
    parts = parts_of(kit, committed=OtherStore(walls=(Wall("w1", (0.0, 0.0), (2.0, 0.0)),)))

    entry = await play(
        toolbox_action(parts, step=1, request_id="r", action=overlay(include_committed=True)),
        kit.clock,
    )

    assert entry.failed
    assert kit.agent.calls.toolbox[0].error_code == "duplicate_id"
    assert kit.toolbox.calls == []


# --- the check of an answer, for any list of offered actions ----------------------------------


class Wave(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    name: Literal["wave"] = "wave"
    times: int


OFFERED = {"wave": Wave}


def test_an_answer_is_checked_against_the_actions_it_is_given() -> None:
    usable = answer.parse_answer([ToolRequest("a", "wave", {"times": 2})], 4, OFFERED)

    assert isinstance(usable, Usable)
    assert [(r.id, r.action) for r in usable.actions] == [("a", Wave(times=2))]
    assert usable.beyond == ()


def test_an_action_of_another_list_is_not_offered_and_the_reason_names_this_list() -> None:
    unusable = answer.parse_answer([ToolRequest("a", "finish", {"note": "Done."})], 4, OFFERED)

    assert isinstance(unusable, Unusable)
    (reason,) = unusable.reasons
    assert (reason.position, reason.id) == (1, "a")
    assert reason.problem == "the action is not offered; the offered actions are wave"


def test_a_shape_that_does_not_fit_is_named_by_place_without_the_models_value() -> None:
    unusable = answer.parse_answer(
        [ToolRequest("a", "wave", {"times": "secret"}), ToolRequest("b", "wave", {})], 4, OFFERED
    )

    assert isinstance(unusable, Unusable)
    first, second = unusable.reasons
    assert first.problem.startswith("wave: times: ") and "secret" not in first.problem
    assert second.problem == "wave: times: is required"


def test_more_actions_than_one_step_may_hold_are_beyond_and_none_is_unusable() -> None:
    requests = [ToolRequest(str(i), "wave", {"times": i}) for i in range(3)]

    usable = answer.parse_answer(requests, 2, OFFERED)

    assert isinstance(usable, Usable)
    assert [r.id for r in usable.actions] == ["0", "1"] and [r.id for r in usable.beyond] == ["2"]


def test_an_answer_with_no_request_and_a_limit_below_one_are_refused() -> None:
    empty = answer.parse_answer([], 4, OFFERED)

    assert isinstance(empty, Unusable) and empty.reasons[0].position == 0
    with pytest.raises(ValueError, match="at least 1"):
        answer.parse_answer([], 0, OFFERED)


def test_the_single_agents_check_is_the_same_check_with_its_own_actions() -> None:
    requests = [ToolRequest("a", "finish", {"note": "Done."})]

    assert parse_answer(requests, 4) == answer.parse_answer(requests, 4, _single_agents())
    assert isinstance(parse_answer([ToolRequest("a", "wave", {"times": 1})], 4), Unusable)


def _single_agents() -> dict[str, type[BaseModel]]:
    from tracer.agent.actions import OFFERED_ACTIONS

    return dict(OFFERED_ACTIONS)


# --- what is appended after an answer that is not acted on ------------------------------------


def test_an_answer_with_no_request_is_corrected_by_a_message() -> None:
    (entry,) = correction(turn(text="I think."), None)

    assert isinstance(entry, UserEntry) and "asks for no action" in entry.text


def test_every_request_of_an_unusable_answer_is_answered_with_what_was_wrong_where_it_was() -> None:
    requests = (ToolRequest("a", "wave", {"times": 1}), ToolRequest("b", "wave", {}))
    unusable = answer.parse_answer(requests, 4, OFFERED)
    assert isinstance(unusable, Unusable)

    sound, at_fault = correction(turn(*requests), unusable)

    assert isinstance(sound, ToolResultEntry) and isinstance(at_fault, ToolResultEntry)
    assert (sound.request_id, sound.failed) == ("a", True)
    assert "another action of this answer could not be used" in sound.text
    assert at_fault.text == "Not carried out. wave: times: is required. Ask again."


@pytest.mark.parametrize(("stop", "said"), [("truncated", "cut off"), ("end", "did not end")])
def test_an_answer_that_did_not_stop_for_its_actions_is_answered_so(stop: str, said: str) -> None:
    request = ToolRequest("a", "wave", {"times": 1})

    (entry,) = correction(turn(request, stop=stop), None)  # type: ignore[arg-type]  # a Stop

    assert isinstance(entry, ToolResultEntry) and entry.failed and said in entry.text


# --- what the team adds to a toolbox action (task T030) ---------------------------------------


async def test_a_toolbox_action_can_be_summarised_in_the_callers_words(tmp_path: Path) -> None:
    kit = build(tmp_path, [])
    region = Region(x=0.0, y=0.0, width=1.0, height=1.0)

    await play(
        toolbox_action(
            parts_of(kit),
            step=1,
            request_id="r1",
            action=CropRegion(note="Look.", region=region),
            summary="A closer look.",
        ),
        kit.clock,
    )

    assert kit.agent.calls.toolbox[0].request_summary == "A closer look."
    assert kit.of(ToolCall)[0].request_summary == "A closer look."


async def test_the_picture_of_a_toolbox_action_can_be_dressed_before_the_model_sees_it(
    tmp_path: Path,
) -> None:
    """The caller is given the tool's output and the stored picture, and returns the picture
    the model is shown: the team adds the whole map's cell numbers this way."""
    kit = build(tmp_path, [])
    seen: list[tuple[str, object, int]] = []

    def dress(action: object, output: Mapping[str, object], data: bytes) -> bytes:
        seen.append((type(action).__name__, output["region"], len(data)))
        return image_bytes(12, 34)

    entry = await play(
        toolbox_action(
            parts_of(kit),
            step=1,
            request_id="r1",
            action=CropRegion(note="Look.", region=Region(x=1.0, y=0.0, width=2.0, height=1.0)),
            dress=dress,
        ),
        kit.clock,
    )

    assert picture_size(entry.images[0]) == (12, 34)
    assert seen[0][:2] == (
        "CropRegion",
        {"x_px": 100, "y_px": 0, "width_px": 200, "height_px": 100},
    )


async def test_a_failed_toolbox_action_has_no_picture_to_dress(tmp_path: Path) -> None:
    kit = build(tmp_path, [])

    def dress(action: object, output: Mapping[str, object], data: bytes) -> bytes:
        raise AssertionError("nothing to dress")

    entry = await play(
        toolbox_action(
            parts_of(kit),
            step=1,
            request_id="r1",
            action=CropRegion(note="Look.", region=Region(x=900.0, y=0.0, width=2.0, height=1.0)),
            dress=dress,
        ),
        kit.clock,
    )

    assert entry.failed and entry.images == ()


def test_a_kept_toolbox_call_is_not_handed_over_unless_said() -> None:
    """A hand-over's call is the backend's own, and is counted apart (spec FR-048)."""
    kept = KeptToolboxAction(1, "crop_region", "Crop.", "succeeded", "A picture.", 0.0, 0.1)

    assert kept.handed_over is False
    assert replace(kept, handed_over=True).handed_over is True


# --- why an answer was not acted on, for the record (T050) --------------------------------------


def test_an_answer_with_no_action_is_said_to_ask_for_none() -> None:
    assert why_unusable(turn(text="Words only."), None) == "the answer asked for no action"
    assert why_unusable(turn(text="Wor", stop="truncated"), None) == (
        "the answer asked for no action"
    )


def test_an_answer_cut_off_or_not_ended_by_its_actions_is_said_to_be() -> None:
    request = ask("crop_region", note="Looking.")

    assert why_unusable(turn(request, stop="truncated"), None) == (
        "the answer was cut off at the most output tokens"
    )
    assert why_unusable(turn(request, stop="end"), None) == (
        "the answer did not end by asking for its actions"
    )


def test_an_answer_that_failed_its_check_is_said_with_each_actions_problem() -> None:
    requests = (ask("crop_region", note="Looking."), ask("crop_region", note="Again."))
    found = Unusable(
        (answer.Reason(1, "a", "crop_region: region: is required"), answer.Reason(2, "b", "No."))
    )

    assert why_unusable(turn(*requests), found) == (
        "action 1: crop_region: region: is required; action 2: No."
    )


def test_the_reason_is_kept_with_the_call_marked_unusable() -> None:
    usage = Usage(input_tokens=1, cached_input_tokens=0, cache_write_tokens=0, output_tokens=1)
    calls = Calls()
    calls.add(ModelCall(2, NO_PHASE, 1, 0.0, 1.0, "answered", usage, Decimal(1), WALLS_ON_TILE_2))

    calls.last_answer_was_unusable("the answer asked for no action")

    assert calls.model[0].outcome == "unusable"
    assert calls.model[0].unusable_because == "the answer asked for no action"
