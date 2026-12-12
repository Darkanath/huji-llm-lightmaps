"""The replay adapter and the scripted model (task T017; research R11, R14; FR-084).

Both are test code. The replay adapter stands behind the adapter interface and plays turns in
place of a provider; time passes on the injected clock only. The scripted model answers any map.
The last tests prove what the interface promises of every adapter: a call can be abandoned.
"""

import asyncio

import pytest

from tests.replay.abandon import abandon
from tests.replay.adapter import ReplayAdapter, ScriptExhausted, Timed, ask, turn
from tests.replay.clock import HandClock
from tests.replay.scripted import ScriptedModel
from tracer.adapters.base import (
    Entry,
    ModelAdapter,
    ModelRequest,
    ModelTurn,
    ProviderFailure,
    ToolResultEntry,
    UserEntry,
)
from tracer.agent.actions import (
    CommitLights,
    CommitPortals,
    CommitWalls,
    CropRegion,
    EndPhase,
    Finish,
    Unusable,
    offered_tools,
    parse_answer,
)
from tracer.fixed import STOP_DEADLINE_SECONDS

FIRST = (UserEntry("The map is 1 columns by 1 rows."), UserEntry("Phase one."))


def request(
    conversation: tuple[Entry, ...] = FIRST, *, timeout: float = 120.0, reasoning: bool = False
) -> ModelRequest:
    return ModelRequest(
        provider_model="model-1",
        system="You trace maps.",
        tools=offered_tools(),
        conversation=conversation,
        effort="low",
        reasoning=reasoning,
        max_output_tokens=16000,
        timeout_seconds=timeout,
    )


FINISH = turn(ask("finish", note="Done."))
LOOK = turn(ask("overlay_grid", note="Looking at the grid."))


# --- playing turns ---------------------------------------------------------------------------


async def test_it_stands_behind_the_adapter_interface() -> None:
    adapter: ModelAdapter = ReplayAdapter([FINISH], HandClock())

    assert await adapter.call(request()) is FINISH


async def test_turns_are_played_in_order_and_each_request_is_kept() -> None:
    adapter = ReplayAdapter([LOOK, FINISH], HandClock())
    first, second = request(), request(timeout=60.0)

    assert [await adapter.call(first), await adapter.call(second)] == [LOOK, FINISH]
    assert adapter.requests == [first, second]


async def test_a_call_beyond_the_script_is_an_error_of_the_test() -> None:
    adapter = ReplayAdapter([FINISH], HandClock())
    await adapter.call(request())

    with pytest.raises(ScriptExhausted):
        await adapter.call(request())


async def test_a_scripted_failure_is_raised() -> None:
    adapter = ReplayAdapter(
        [ProviderFailure("rejected", key_not_accepted=True), FINISH], HandClock()
    )

    with pytest.raises(ProviderFailure) as raised:
        await adapter.call(request())

    assert raised.value.key_not_accepted
    assert await adapter.call(request()) is FINISH


async def test_a_script_may_be_a_function_of_the_request() -> None:
    adapter = ReplayAdapter(lambda asked: FINISH if asked.reasoning else LOOK, HandClock())

    assert await adapter.call(request(reasoning=True)) is FINISH
    assert await adapter.call(request()) is LOOK


async def test_a_timed_turn_takes_its_time_on_the_clock_and_no_real_time() -> None:
    clock = HandClock()
    adapter = ReplayAdapter([Timed(60.0, FINISH)], clock)

    call = asyncio.ensure_future(adapter.call(request()))
    await asyncio.sleep(0)
    clock.advance(59.0)
    await asyncio.sleep(0)
    assert not call.done()
    assert adapter.in_flight == 1

    clock.advance(1.0)

    assert await call is FINISH
    assert adapter.in_flight == 0


async def test_a_turn_longer_than_the_requests_timeout_fails_as_a_timeout() -> None:
    clock = HandClock()
    adapter = ReplayAdapter([Timed(500.0, FINISH)], clock)

    call = asyncio.ensure_future(adapter.call(request(timeout=120.0)))
    await asyncio.sleep(0)
    clock.advance(120.0)

    with pytest.raises(ProviderFailure) as raised:
        await call
    assert (raised.value.kind, raised.value.timed_out) == ("unavailable", True)
    assert clock.now() == 120.0


async def test_a_closed_adapter_takes_no_call() -> None:
    adapter = ReplayAdapter([FINISH], HandClock())

    await adapter.aclose()

    assert adapter.closed
    with pytest.raises(RuntimeError, match="closed"):
        await adapter.call(request())


# --- abandoning a call (FR-043; research R3) ---------------------------------------------------


async def test_cancelling_the_task_that_awaits_a_call_returns_at_once_and_leaves_nothing() -> None:
    """A call that would last 60 seconds on the clock is abandoned without the clock moving."""
    clock = HandClock()
    adapter = ReplayAdapter([Timed(60.0, LOOK), FINISH], clock)

    abandoned = await abandon(lambda: adapter.call(request()), lambda: adapter.in_flight == 1)

    assert abandoned.seconds < STOP_DEADLINE_SECONDS
    assert abandoned.left_running == set()
    assert adapter.in_flight == 0
    assert clock.sleepers == 0
    assert clock.now() == 0.0


async def test_an_abandoned_turn_is_not_played_later_and_the_adapter_still_answers() -> None:
    clock = HandClock()
    adapter = ReplayAdapter([Timed(60.0, LOOK), FINISH], clock)
    await abandon(lambda: adapter.call(request()), lambda: adapter.in_flight == 1)

    assert await adapter.call(request()) is FINISH
    assert adapter.abandoned == 1


# --- the scripted model ----------------------------------------------------------------------


def run_script(model: ScriptedModel, columns: int, rows: int, *, reasoning: bool = False):
    """Answer the script as the agent would, without a toolbox: every request gets a result."""
    conversation: list[Entry] = [
        UserEntry(f"The map is {columns} columns by {rows} rows."),
        UserEntry("Phase one."),
    ]
    turns: list[ModelTurn] = []
    for _ in range(20):
        answer = model(request(tuple(conversation), reasoning=reasoning))
        turns.append(answer)
        conversation.append(answer.entry())
        conversation += [ToolResultEntry(r.id, "Done.") for r in answer.tool_requests]
        parsed = parse_answer(answer.tool_requests, max_actions_per_step=4)
        assert not isinstance(parsed, Unusable), parsed
        assert parsed.beyond == ()
        if any(isinstance(item.action, Finish) for item in parsed.actions):
            return turns
    raise AssertionError("the script never finished")


@pytest.mark.parametrize(("columns", "rows"), [(1, 1), (13, 1), (7, 60), (40, 30)])
def test_the_script_is_usable_and_inside_the_map_whatever_the_map(columns: int, rows: int) -> None:
    turns = run_script(ScriptedModel(), columns, rows)

    actions = [
        item.action
        for answer in turns
        for item in getattr(parse_answer(answer.tool_requests, 4), "actions", ())
    ]
    points = [
        point
        for action in actions
        if isinstance(action, CommitWalls | CommitPortals)
        for segment in (*getattr(action, "walls", ()), *getattr(action, "portals", ()))
        for point in (segment.a, segment.b)
    ] + [light.position for a in actions if isinstance(a, CommitLights) for light in a.lights]
    assert points
    assert all(0 <= point.x <= columns and 0 <= point.y <= rows for point in points)
    assert all(answer.stop == "actions" for answer in turns)


def test_the_script_holds_what_the_contract_tests_look_for() -> None:
    """Research R11: phases ended, a toolbox call that succeeds and one that fails, walls,
    portals and light sources, then finish as the last action."""
    turns = run_script(ScriptedModel(), 4, 3)
    actions = [
        item.action
        for answer in turns
        for item in getattr(parse_answer(answer.tool_requests, 4), "actions", ())
    ]
    kinds: list[type[object]] = [type(action) for action in actions]

    assert {CommitWalls, CommitPortals, CommitLights, CropRegion} <= set(kinds)
    assert kinds.count(EndPhase) >= 2
    assert kinds[-1] is Finish and kinds.count(Finish) == 1
    crops = [action for action in actions if isinstance(action, CropRegion)]
    assert any(crop.region.x == 0 and crop.region.y == 0 for crop in crops)
    assert any(crop.region.x > 10_000 for crop in crops), "one crop lies outside any map"


def test_the_script_is_the_same_for_every_trace_and_keeps_no_state() -> None:
    model = ScriptedModel()

    assert run_script(model, 4, 3) == run_script(model, 4, 3) == run_script(ScriptedModel(), 9, 9)


def test_the_script_gives_a_reasoning_summary_only_when_one_is_asked_for() -> None:
    assert all(answer.reasoning is None for answer in run_script(ScriptedModel(), 4, 3))
    assert all(answer.reasoning for answer in run_script(ScriptedModel(), 4, 3, reasoning=True))


async def test_the_scripted_model_plays_through_the_replay_adapter() -> None:
    adapter = ReplayAdapter(ScriptedModel(), HandClock())

    answer = await adapter.call(request())

    assert answer.tool_requests and answer.usage.input_tokens > 0
