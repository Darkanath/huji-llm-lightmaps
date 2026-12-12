"""The Google adapter against a local fake server (task T041; research R3, R4).

No test here reaches the provider or needs a key: the adapter is pointed at
``tests.replay.http_server.FakeProvider``, which keeps what it was sent and answers from a
script. The answers have the shape the Interactions API gave in the live call of 2026-12-12
(``tracer/MODELS.md``). The tests cover what the adapter sends, how it reads an answer, how it
classes a failure, that neither it nor its SDK ever tries again or continues an answer by
itself, and that a call in flight is abandoned at once and leaves nothing running.
"""

import asyncio
import base64
import json
from typing import Any

import pytest

from tests.replay.abandon import abandon
from tests.replay.http_server import HANG, FakeProvider, Reply, Scripted
from tracer.adapters.base import (
    AssistantEntry,
    Entry,
    ModelAdapter,
    ModelRequest,
    Picture,
    ProviderFailure,
    ToolResultEntry,
    UserEntry,
)
from tracer.adapters.google import GoogleAdapter
from tracer.adapters.registry import ADAPTERS
from tracer.agent.actions import ToolRequest, offered_tools
from tracer.fixed import STOP_DEADLINE_SECONDS
from tracer.trace.cost import Usage

KEY = "AIza-test-not-a-real-key"
SECRET_TEXT = "the provider's own words, quoting AIza-test-not-a-real-key"
PNG = Picture("image/png", b"\x89PNG-one")
JPEG = Picture("image/jpeg", b"\xff\xd8-two")
FIRST: tuple[Entry, ...] = (
    UserEntry("The map is 4 columns by 3 rows.", (PNG,)),
    UserEntry("Phase one."),
)


def request(
    conversation: tuple[Entry, ...] = FIRST,
    *,
    timeout: float = 30.0,
    reasoning: bool = False,
    effort: str = "low",
) -> ModelRequest:
    return ModelRequest(
        provider_model="gemini-test-1",
        system="You trace maps.",
        tools=offered_tools(),
        conversation=conversation,
        effort=effort,
        reasoning=reasoning,
        max_output_tokens=16000,
        timeout_seconds=timeout,
    )


def interaction(
    *steps: dict[str, Any],
    status: str = "requires_action",
    usage: dict[str, Any] | None = None,
) -> Reply:
    """An answer of the Interactions API as the provider sends it."""
    return Reply(
        200,
        {
            "id": "",
            "object": "interaction",
            "status": status,
            "model": "gemini-test-1",
            "created": "2026-12-12T17:57:02Z",
            "updated": "2026-12-12T17:57:02Z",
            "service_tier": "standard",
            "steps": list(steps),
            "usage": usage
            if usage is not None
            else {
                "initial_input_tokens": 3120,
                "total_input_tokens": 3120,
                "total_cached_tokens": 3000,
                "total_output_tokens": 33,
                "total_thought_tokens": 44,
                "total_tool_use_tokens": 0,
                "total_tokens": 3197,
            },
        },
    )


def error(status: int, code: str) -> Reply:
    """An error as the provider sends it, with words that must never be passed on."""
    return Reply(status, {"error": {"message": SECRET_TEXT, "code": code}})


KEY_INVALID = Reply(
    400,
    json.dumps(
        [
            {
                "error": {
                    "code": 400,
                    "message": SECRET_TEXT,
                    "status": "INVALID_ARGUMENT",
                    "details": [
                        {
                            "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                            "reason": "API_KEY_INVALID",
                            "domain": "googleapis.com",
                        }
                    ],
                }
            }
        ]
    ),
)
"""What the provider answered a wrong key with on 2026-12-12: a 400, in a list."""


def call_step(request_id: str, name: str, **arguments: Any) -> dict[str, Any]:
    return {"type": "function_call", "id": request_id, "name": name, "arguments": arguments}


THOUGHT = {"type": "thought", "signature": "c2lnLTE="}
SUMMARY = {
    "type": "thought",
    "signature": "c2lnLTI=",
    "summary": [{"type": "text", "text": "The grid is clear."}],
}
TEXT = {"type": "model_output", "content": [{"type": "text", "text": "Looking."}]}
LOOK = call_step("call_1", "overlay_grid", note="Looking at the grid.")
CROP = call_step(
    "call_2", "crop_region", note="Closer.", region={"x": 0, "y": 0, "width": 2, "height": 2}
)
FINISH = call_step("call_9", "finish", note="Done.")


def image_block(picture: Picture) -> dict[str, Any]:
    return {
        "type": "image",
        "mime_type": picture.media_type,
        "data": base64.b64encode(picture.data).decode("ascii"),
    }


async def call(script: list[Scripted], asked: ModelRequest | None = None) -> tuple[Any, Any]:
    """Make one call against the script; give the turn and the request the server read."""
    async with FakeProvider(script) as server:
        adapter = GoogleAdapter(KEY, base_url=server.url)
        try:
            turn = await adapter.call(asked or request())
        finally:
            await adapter.aclose()
        assert len(server.requests) == 1
        return turn, server.requests[0]


async def failure_of(script: list[Scripted], asked: ModelRequest | None = None) -> ProviderFailure:
    """The failure one call against the script raises; exactly one request was made."""
    async with FakeProvider(script) as server:
        adapter = GoogleAdapter(KEY, base_url=server.url)
        try:
            with pytest.raises(ProviderFailure) as raised:
                await adapter.call(asked or request())
        finally:
            await adapter.aclose()
        assert len(server.requests) == 1, "neither the adapter nor its SDK may try again"
        return raised.value


# --- what is sent ----------------------------------------------------------------------------


async def test_it_stands_behind_the_adapter_interface_and_the_registry_builds_it() -> None:
    built: ModelAdapter = ADAPTERS["google"].build(KEY)
    try:
        assert isinstance(built, GoogleAdapter)
    finally:
        await built.aclose()


async def test_the_call_goes_to_the_interactions_endpoint_with_the_key_in_its_header() -> None:
    _, sent = await call([interaction(FINISH)])

    assert sent.method == "POST"
    assert sent.path.endswith("/interactions")
    assert sent.headers["x-goog-api-key"] == KEY
    assert KEY not in sent.path


async def test_nothing_is_stored_streamed_or_run_in_the_background() -> None:
    _, sent = await call([interaction(FINISH)])

    assert sent.body["store"] is False
    assert not sent.body.get("stream")
    assert not sent.body.get("background")
    assert "previous_interaction_id" not in sent.body


async def test_the_model_the_system_prompt_and_the_limits_are_those_of_the_request() -> None:
    _, sent = await call([interaction(FINISH)], request(effort="medium"))

    assert sent.body["model"] == "gemini-test-1"
    assert sent.body["system_instruction"] == "You trace maps."
    assert sent.body["generation_config"] == {
        "thinking_level": "medium",
        "max_output_tokens": 16000,
    }


async def test_a_summary_is_asked_for_only_when_the_request_asks_for_reasoning() -> None:
    _, sent = await call([interaction(FINISH)], request(reasoning=True))

    assert sent.body["generation_config"] == {
        "thinking_level": "low",
        "max_output_tokens": 16000,
        "thinking_summaries": "auto",
    }


async def test_every_tool_is_offered_as_it_is_defined_and_the_model_chooses_freely() -> None:
    _, sent = await call([interaction(FINISH)])

    assert sent.body["tools"] == [
        {
            "type": "function",
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.schema,
        }
        for tool in offered_tools()
    ]
    assert "tool_choice" not in sent.body["generation_config"]


async def test_user_entries_that_follow_each_other_are_one_step_pictures_before_text() -> None:
    _, sent = await call([interaction(FINISH)])

    assert sent.body["input"] == [
        {
            "type": "user_input",
            "content": [
                image_block(PNG),
                {"type": "text", "text": "The map is 4 columns by 3 rows."},
                {"type": "text", "text": "Phase one."},
            ],
        }
    ]


async def test_an_answer_goes_back_unchanged_and_each_result_follows_as_its_own_step() -> None:
    continuation = [THOUGHT, TEXT, LOOK, CROP]
    conversation: tuple[Entry, ...] = (
        *FIRST,
        AssistantEntry(
            continuation,
            (
                ToolRequest("call_1", "overlay_grid", {"note": "Looking at the grid."}),
                ToolRequest("call_2", "crop_region", {"note": "Closer."}),
            ),
        ),
        ToolResultEntry("call_1", "Columns 0 to 3, rows 0 to 2.", (JPEG,)),
        ToolResultEntry("call_2", "The region is outside the map.", failed=True),
        UserEntry("Phase two."),
    )

    _, sent = await call([interaction(FINISH)], request(conversation))

    steps = sent.body["input"]
    assert [step["type"] for step in steps] == [
        "user_input",
        "thought",
        "model_output",
        "function_call",
        "function_call",
        "function_result",
        "function_result",
        "user_input",
    ]
    assert steps[1:5] == continuation
    assert steps[5] == {
        "type": "function_result",
        "call_id": "call_1",
        "name": "overlay_grid",
        "result": [image_block(JPEG), {"type": "text", "text": "Columns 0 to 3, rows 0 to 2."}],
    }
    assert steps[6] == {
        "type": "function_result",
        "call_id": "call_2",
        "name": "crop_region",
        "result": [{"type": "text", "text": "The region is outside the map."}],
        "is_error": True,
    }
    assert steps[7] == {"type": "user_input", "content": [{"type": "text", "text": "Phase two."}]}


async def test_what_was_sent_before_is_sent_again_byte_for_byte() -> None:
    """The conversation is append-only: an earlier step is never rendered differently."""
    longer: tuple[Entry, ...] = (
        *FIRST,
        AssistantEntry([LOOK], (ToolRequest("call_1", "overlay_grid", {"note": "n"}),)),
        ToolResultEntry("call_1", "Done."),
    )
    async with FakeProvider([interaction(LOOK), interaction(FINISH)]) as server:
        adapter = GoogleAdapter(KEY, base_url=server.url)
        await adapter.call(request())
        await adapter.call(request(longer))
        await adapter.aclose()

    first, second = (received.body for received in server.requests)
    assert second["input"][0] == first["input"][0]
    assert second["tools"] == first["tools"]
    assert second["system_instruction"] == first["system_instruction"]


async def test_an_answer_that_held_nothing_is_left_out_of_what_is_sent() -> None:
    conversation: tuple[Entry, ...] = (*FIRST, AssistantEntry([], ()), UserEntry("Go on."))

    _, sent = await call([interaction(FINISH)], request(conversation))

    assert [step["type"] for step in sent.body["input"]] == ["user_input"]
    assert sent.body["input"][0]["content"][-1] == {"type": "text", "text": "Go on."}


# --- what comes back -------------------------------------------------------------------------


async def test_tool_requests_are_read_in_order_with_their_ids_and_parsed_arguments() -> None:
    turn, _ = await call([interaction(THOUGHT, TEXT, LOOK, CROP)])

    assert turn.stop == "actions"
    assert turn.tool_requests == (
        ToolRequest("call_1", "overlay_grid", {"note": "Looking at the grid."}),
        ToolRequest(
            "call_2",
            "crop_region",
            {"note": "Closer.", "region": {"x": 0, "y": 0, "width": 2, "height": 2}},
        ),
    )
    assert turn.text == "Looking."


async def test_the_continuation_is_the_providers_steps_exactly_as_they_came() -> None:
    turn, _ = await call([interaction(THOUGHT, TEXT, LOOK)])

    assert turn.continuation == [THOUGHT, TEXT, LOOK]
    assert json.loads(json.dumps(turn.continuation)) == [THOUGHT, TEXT, LOOK]
    assert turn.entry() == AssistantEntry(turn.continuation, turn.tool_requests)


async def test_a_step_of_a_kind_not_known_yet_goes_back_as_it_came() -> None:
    later = {"type": "of_a_later_release", "payload": {"a": [1, 2]}}

    turn, _ = await call([interaction(later, FINISH)])

    assert turn.continuation == [later, FINISH]
    assert [r.name for r in turn.tool_requests] == ["finish"]


async def test_usage_is_four_disjoint_counts_with_thoughts_counted_as_output() -> None:
    """The provider counts cached tokens inside its input total, and thought tokens beside
    its output total; thoughts are billed as output."""
    turn, _ = await call([interaction(FINISH)])

    assert turn.usage == Usage(
        input_tokens=120, cached_input_tokens=3000, cache_write_tokens=0, output_tokens=77
    )


async def test_a_count_the_provider_leaves_out_is_zero() -> None:
    usage = {"total_input_tokens": 9, "total_output_tokens": 4}

    turn, _ = await call([interaction(FINISH, usage=usage)])

    assert turn.usage == Usage(
        input_tokens=9, cached_input_tokens=0, cache_write_tokens=0, output_tokens=4
    )


async def test_the_summary_is_the_reasoning_when_it_was_asked_for() -> None:
    turn, _ = await call([interaction(SUMMARY, THOUGHT, FINISH)], request(reasoning=True))

    assert turn.reasoning == "The grid is clear."


async def test_there_is_no_reasoning_when_no_thought_has_a_summary() -> None:
    turn, _ = await call([interaction(THOUGHT, FINISH)], request(reasoning=True))

    assert turn.reasoning is None


async def test_there_is_no_reasoning_when_none_was_asked_for() -> None:
    turn, _ = await call([interaction(SUMMARY, FINISH)])

    assert turn.reasoning is None


@pytest.mark.parametrize(
    ("status", "stop"),
    [
        ("completed", "end"),
        ("requires_action", "end"),
        ("incomplete", "truncated"),
        ("requires_continuation", "truncated"),
    ],
)
async def test_an_answer_without_requests_ends_or_is_cut_short(status: str, stop: str) -> None:
    turn, _ = await call([interaction(TEXT, status=status)])

    assert turn.stop == stop
    assert turn.tool_requests == ()
    assert turn.continuation == [TEXT]


async def test_the_requests_of_an_answer_cut_short_are_whole_and_all_are_kept() -> None:
    """Seen live (2026-12-12): the provider leaves the request that was being written out of
    a cut-short answer itself, so the last request it gives is a whole one."""
    turn, _ = await call([interaction(TEXT, LOOK, CROP, status="incomplete")])

    assert turn.stop == "truncated"
    assert [r.id for r in turn.tool_requests] == ["call_1", "call_2"]
    assert turn.continuation == [TEXT, LOOK, CROP]


async def test_an_answer_cut_short_keeps_its_complete_requests_to_be_answered() -> None:
    turn, _ = await call([interaction(LOOK, TEXT, status="incomplete")])

    assert turn.stop == "truncated"
    assert [r.id for r in turn.tool_requests] == ["call_1"]
    assert turn.continuation == [LOOK, TEXT]


async def test_an_answer_cut_short_is_not_continued_by_the_sdk() -> None:
    """The SDK would send the request again with a continuation token; one call is one call."""
    reply = interaction(TEXT, status="requires_continuation")
    assert isinstance(reply.body, dict)
    reply = Reply(200, {**reply.body, "continuation_token": "token-1"})

    turn, _ = await call([reply])

    assert turn.stop == "truncated"


async def test_requests_make_the_stop_actions_whatever_status_the_provider_gives() -> None:
    turn, _ = await call([interaction(LOOK, status="completed")])

    assert turn.stop == "actions"


# --- failures ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (408, "deadline_exceeded"),
        (409, "conflict"),
        (429, "too_many_requests"),
        (500, "internal"),
        (503, "service_unavailable"),
        (504, "deadline_exceeded"),
    ],
)
async def test_a_provider_that_cannot_answer_now_is_unavailable(status: int, code: str) -> None:
    failure = await failure_of([error(status, code)])

    assert failure.kind == "unavailable"
    assert failure.retryable
    assert failure.timed_out is (status in (408, 504))


@pytest.mark.parametrize(
    ("status", "code"),
    [(400, "invalid_request"), (404, "not_found"), (413, "too_large"), (422, "invalid_request")],
)
async def test_a_request_the_provider_does_not_accept_is_rejected(status: int, code: str) -> None:
    failure = await failure_of([error(status, code)])

    assert failure.kind == "rejected"
    assert not failure.key_not_accepted
    assert not failure.retryable


@pytest.mark.parametrize(
    "reply",
    [KEY_INVALID, error(401, "unauthenticated"), error(403, "permission_denied")],
    ids=["400 API_KEY_INVALID", "401", "403"],
)
async def test_a_key_the_provider_does_not_accept_is_rejected_as_such(reply: Reply) -> None:
    failure = await failure_of([reply])

    assert failure.kind == "rejected"
    assert failure.key_not_accepted


async def test_a_call_that_is_not_answered_in_time_is_unavailable_and_timed_out() -> None:
    failure = await failure_of([HANG], request(timeout=0.2))

    assert failure.kind == "unavailable"
    assert failure.timed_out


async def test_a_provider_that_cannot_be_reached_is_unavailable() -> None:
    async with FakeProvider([]) as server:
        url = server.url
    adapter = GoogleAdapter(KEY, base_url=url)
    try:
        with pytest.raises(ProviderFailure) as raised:
            await adapter.call(request())
    finally:
        await adapter.aclose()

    assert raised.value.kind == "unavailable"
    assert not raised.value.timed_out


@pytest.mark.parametrize("body", ["<html>not json</html>", '{"object": "interaction"}', "[]"])
async def test_an_answer_that_cannot_be_read_is_unavailable(body: str) -> None:
    failure = await failure_of([Reply(200, body)])

    assert failure.kind == "unavailable"
    assert not failure.timed_out


@pytest.mark.parametrize("status", ["failed", "cancelled", "budget_exceeded", "in_progress"])
async def test_an_interaction_that_did_not_run_to_an_answer_is_unavailable(status: str) -> None:
    failure = await failure_of([interaction(TEXT, status=status)])

    assert failure.kind == "unavailable"


async def test_a_request_whose_arguments_are_not_an_object_is_unavailable() -> None:
    broken = {"type": "function_call", "id": "call_1", "name": "finish", "arguments": "text"}

    failure = await failure_of([interaction(broken)])

    assert failure.kind == "unavailable"


@pytest.mark.parametrize("status", [400, 401, 429, 500])
async def test_a_failure_carries_nothing_of_the_providers_words_or_the_key(status: int) -> None:
    failure = await failure_of([error(status, "some_error")])

    assert failure.__cause__ is None
    assert failure.__suppress_context__
    for said in (str(failure), repr(failure), repr(failure.args)):
        assert "provider's own words" not in said
        assert KEY not in said


async def test_the_adapter_never_shows_its_key() -> None:
    adapter = GoogleAdapter(KEY)
    try:
        assert KEY not in repr(adapter)
        assert KEY not in str(adapter)
        assert not hasattr(adapter, "__dict__")
    finally:
        await adapter.aclose()


# --- abandoning a call (FR-043; research R3) ---------------------------------------------------


async def test_a_call_in_flight_is_abandoned_at_once_and_leaves_nothing_running() -> None:
    async with FakeProvider([HANG]) as server:
        adapter = GoogleAdapter(KEY, base_url=server.url)

        abandoned = await abandon(lambda: adapter.call(request()), lambda: server.in_flight == 1)
        closed_in_time = False
        for _ in range(200):
            if server.closed_by_client == 1:
                closed_in_time = True
                break
            await _moment()
        await adapter.aclose()

    assert abandoned.seconds < STOP_DEADLINE_SECONDS
    assert abandoned.left_running - server.handlers == set(), "the adapter left a task"
    assert closed_in_time, "the connection of the abandoned call was not closed"
    assert server.in_flight == 0


async def test_the_adapter_still_answers_after_a_call_was_abandoned() -> None:
    async with FakeProvider([HANG, interaction(FINISH)]) as server:
        adapter = GoogleAdapter(KEY, base_url=server.url)
        await abandon(lambda: adapter.call(request()), lambda: server.in_flight == 1)

        turn = await adapter.call(request())
        await adapter.aclose()

    assert [r.name for r in turn.tool_requests] == ["finish"]
    assert len(server.requests) == 2


async def test_a_closed_adapter_makes_no_call() -> None:
    async with FakeProvider([]) as server:
        adapter = GoogleAdapter(KEY, base_url=server.url)
        await adapter.aclose()
        await adapter.aclose()

        with pytest.raises(RuntimeError, match="closed"):
            await adapter.call(request())

    assert server.requests == []


async def _moment() -> None:
    await asyncio.sleep(0.005)
