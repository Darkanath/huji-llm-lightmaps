"""The OpenAI adapter against a local fake server (task T040; research R3, R4).

No test here reaches the provider or needs a key: the adapter is pointed at
``tests.replay.http_server.FakeProvider``, which keeps what it was sent and answers from a
script. The answers have the shape the Responses API gave in the live calls of 2026-12-12
(``tracer/MODELS.md``). The tests cover what the adapter sends, how it reads an answer, how it
classes a failure, that neither it nor its SDK ever tries again, and that a call in flight is
abandoned at once and leaves nothing running.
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
from tracer.adapters.openai import STRICT_TOOLS, OpenAIAdapter
from tracer.adapters.registry import ADAPTERS
from tracer.agent.actions import ToolRequest, offered_tools
from tracer.fixed import STOP_DEADLINE_SECONDS
from tracer.trace.cost import Usage

KEY = "sk-test-not-a-real-key"
SECRET_TEXT = "the provider's own words, quoting sk-test-not-a-real-key"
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
        provider_model="gpt-test-1",
        system="You trace maps.",
        tools=offered_tools(),
        conversation=conversation,
        effort=effort,
        reasoning=reasoning,
        max_output_tokens=16000,
        timeout_seconds=timeout,
    )


USAGE: dict[str, Any] = {
    "input_tokens": 3479,
    "input_tokens_details": {
        "cache_write_tokens": 164,
        "cache_write_tokens_details": {"ttl_12h_tokens": 0, "ttl_30m_tokens": 164},
        "cached_tokens": 3304,
    },
    "output_tokens": 65,
    "output_tokens_details": {"reasoning_tokens": 53},
    "total_tokens": 3544,
}
"""Usage as the provider reported it: the input total holds what was read from the cache and
what was written to it, and the output total holds the reasoning."""


def response(
    *items: dict[str, Any],
    status: str = "completed",
    incomplete: str | None = None,
    usage: dict[str, Any] | None = None,
    failed_with: str | None = None,
) -> Reply:
    """An answer of the Responses API as the provider sends it."""
    return Reply(
        200,
        {
            "id": "resp_1",
            "object": "response",
            "status": status,
            "model": "gpt-test-1",
            "error": None if failed_with is None else {"code": failed_with, "message": SECRET_TEXT},
            "incomplete_details": None if incomplete is None else {"reason": incomplete},
            "output": list(items),
            "store": False,
            "usage": usage if usage is not None else USAGE,
        },
    )


def error(status: int, code: str, kind: str = "invalid_request_error") -> Reply:
    """An error as the provider sends it, with words that must never be passed on."""
    return Reply(
        status, {"error": {"message": SECRET_TEXT, "type": kind, "param": None, "code": code}}
    )


NO_CREDIT = error(429, "credit_balance_exhausted", "insufficient_quota")
"""What the provider answered every call with while the account had no credit (2026-12-12)."""


def call_item(
    call_id: str, name: str, *, status: str = "completed", **arguments: Any
) -> dict[str, Any]:
    return {
        "type": "function_call",
        "id": f"fc_{call_id}",
        "call_id": call_id,
        "name": name,
        "arguments": json.dumps(arguments),
        "status": status,
    }


REASONING: dict[str, Any] = {
    "type": "reasoning",
    "id": "rs_1",
    "summary": [],
    "content": [],
    "encrypted_content": "gAAAAAB-one",
}
SUMMARY: dict[str, Any] = {
    "type": "reasoning",
    "id": "rs_2",
    "summary": [{"type": "summary_text", "text": "The grid is clear."}],
    "content": [],
    "encrypted_content": "gAAAAAB-two",
}


def message(text: str = "Looking.", *, status: str = "completed") -> dict[str, Any]:
    return {
        "type": "message",
        "id": "msg_1",
        "role": "assistant",
        "phase": "final_answer",
        "status": status,
        "content": [{"type": "output_text", "text": text, "annotations": [], "logprobs": []}],
    }


TEXT = message()
DECLINED: dict[str, Any] = {
    "type": "message",
    "id": "msg_2",
    "role": "assistant",
    "status": "completed",
    "content": [{"type": "refusal", "refusal": SECRET_TEXT}],
}
LOOK = call_item("call_1", "overlay_grid", note="Looking at the grid.")
CROP = call_item(
    "call_2", "crop_region", note="Closer.", region={"x": 0, "y": 0, "width": 2, "height": 2}
)
FINISH = call_item("call_9", "finish", note="Done.")


def image_part(picture: Picture) -> dict[str, Any]:
    data = base64.b64encode(picture.data).decode("ascii")
    return {
        "type": "input_image",
        "image_url": f"data:{picture.media_type};base64,{data}",
        "detail": "original",
    }


def text_part(text: str) -> dict[str, Any]:
    return {"type": "input_text", "text": text}


async def call(script: list[Scripted], asked: ModelRequest | None = None) -> tuple[Any, Any]:
    """Make one call against the script; give the turn and the request the server read."""
    async with FakeProvider(script) as server:
        adapter = OpenAIAdapter(KEY, base_url=server.url)
        try:
            turn = await adapter.call(asked or request())
        finally:
            await adapter.aclose()
        assert len(server.requests) == 1
        return turn, server.requests[0]


async def failure_of(script: list[Scripted], asked: ModelRequest | None = None) -> ProviderFailure:
    """The failure one call against the script raises; exactly one request was made."""
    async with FakeProvider(script) as server:
        adapter = OpenAIAdapter(KEY, base_url=server.url)
        try:
            with pytest.raises(ProviderFailure) as raised:
                await adapter.call(asked or request())
        finally:
            await adapter.aclose()
        assert len(server.requests) == 1, "neither the adapter nor its SDK may try again"
        return raised.value


# --- what is sent ----------------------------------------------------------------------------


async def test_it_stands_behind_the_adapter_interface_and_the_registry_builds_it() -> None:
    built: ModelAdapter = ADAPTERS["openai"].build(KEY)
    try:
        assert isinstance(built, OpenAIAdapter)
    finally:
        await built.aclose()


async def test_the_call_goes_to_the_responses_endpoint_with_the_key_in_its_header() -> None:
    _, sent = await call([response(FINISH)])

    assert sent.method == "POST"
    assert sent.path.endswith("/responses")
    assert sent.headers["authorization"] == f"Bearer {KEY}"
    assert KEY not in sent.path


async def test_nothing_is_stored_streamed_or_run_in_the_background() -> None:
    _, sent = await call([response(FINISH)])

    assert sent.body["store"] is False
    assert not sent.body.get("stream")
    assert not sent.body.get("background")
    assert "previous_response_id" not in sent.body
    assert "conversation" not in sent.body


async def test_the_model_the_system_prompt_and_the_limits_are_those_of_the_request() -> None:
    _, sent = await call([response(FINISH)], request(effort="medium"))

    assert sent.body["model"] == "gpt-test-1"
    assert sent.body["instructions"] == "You trace maps."
    assert sent.body["max_output_tokens"] == 16000
    assert sent.body["reasoning"] == {"effort": "medium"}


async def test_a_summary_is_asked_for_only_when_the_request_asks_for_reasoning() -> None:
    _, sent = await call([response(FINISH)], request(reasoning=True))

    assert sent.body["reasoning"] == {"effort": "low", "summary": "auto"}


async def test_the_reasoning_is_asked_for_in_the_form_that_can_be_sent_back() -> None:
    """Nothing is stored at the provider, so its reasoning items come back encrypted and go
    back with the next call."""
    _, sent = await call([response(FINISH)])

    assert sent.body["include"] == ["reasoning.encrypted_content"]


async def test_every_tool_is_offered_and_the_model_chooses_freely() -> None:
    _, sent = await call([response(FINISH)])

    assert sent.body["tools"] == [
        {
            "type": "function",
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.schema,
            "strict": tool.name in STRICT_TOOLS,
        }
        for tool in offered_tools()
    ]
    assert sent.body["tool_choice"] == "auto"


async def test_the_tools_that_write_the_result_or_end_work_are_the_strict_ones() -> None:
    """The provider refuses all thirteen as strict (live call, 2026-12-12)."""
    names = {tool.name for tool in offered_tools()}

    assert {
        "commit_walls",
        "commit_portals",
        "commit_lights",
        "end_phase",
        "finish",
    } == STRICT_TOOLS
    assert names > STRICT_TOOLS


async def test_user_entries_that_follow_each_other_are_one_message_pictures_before_text() -> None:
    _, sent = await call([response(FINISH)])

    assert sent.body["input"] == [
        {
            "role": "user",
            "content": [
                image_part(PNG),
                text_part("The map is 4 columns by 3 rows."),
                text_part("Phase one."),
            ],
        }
    ]


async def test_an_answer_goes_back_unchanged_and_each_result_follows_as_its_own_item() -> None:
    continuation = [REASONING, TEXT, LOOK, CROP]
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

    _, sent = await call([response(FINISH)], request(conversation))

    items = sent.body["input"]
    assert [item.get("type", item.get("role")) for item in items] == [
        "user",
        "reasoning",
        "message",
        "function_call",
        "function_call",
        "function_call_output",
        "function_call_output",
        "user",
    ]
    assert items[1:5] == continuation
    assert items[5] == {
        "type": "function_call_output",
        "call_id": "call_1",
        "output": [image_part(JPEG), text_part("Columns 0 to 3, rows 0 to 2.")],
    }
    assert items[6] == {
        "type": "function_call_output",
        "call_id": "call_2",
        "output": [text_part("The region is outside the map.")],
    }
    assert items[7] == {"role": "user", "content": [text_part("Phase two.")]}


async def test_what_was_sent_before_is_sent_again_byte_for_byte() -> None:
    """The conversation is append-only: an earlier item is never rendered differently."""
    longer: tuple[Entry, ...] = (
        *FIRST,
        AssistantEntry([LOOK], (ToolRequest("call_1", "overlay_grid", {"note": "n"}),)),
        ToolResultEntry("call_1", "Done."),
    )
    async with FakeProvider([response(LOOK), response(FINISH)]) as server:
        adapter = OpenAIAdapter(KEY, base_url=server.url)
        await adapter.call(request())
        await adapter.call(request(longer))
        await adapter.aclose()

    first, second = (received.body for received in server.requests)
    assert second["input"][0] == first["input"][0]
    assert second["tools"] == first["tools"]
    assert second["instructions"] == first["instructions"]


async def test_an_answer_that_held_nothing_is_left_out_of_what_is_sent() -> None:
    conversation: tuple[Entry, ...] = (*FIRST, AssistantEntry([], ()), UserEntry("Go on."))

    _, sent = await call([response(FINISH)], request(conversation))

    assert [item["role"] for item in sent.body["input"]] == ["user"]
    assert sent.body["input"][0]["content"][-1] == text_part("Go on.")


# --- what comes back -------------------------------------------------------------------------


async def test_tool_requests_are_read_in_order_with_their_ids_and_parsed_arguments() -> None:
    turn, _ = await call([response(REASONING, TEXT, LOOK, CROP)])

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


async def test_a_request_is_known_by_the_id_its_result_must_name() -> None:
    """An item has two ids; results are correlated by ``call_id``."""
    turn, _ = await call([response(LOOK)])

    assert [r.id for r in turn.tool_requests] == ["call_1"]


async def test_the_continuation_is_the_providers_items_exactly_as_they_came() -> None:
    turn, _ = await call([response(REASONING, TEXT, LOOK)])

    assert turn.continuation == [REASONING, TEXT, LOOK]
    assert json.loads(json.dumps(turn.continuation)) == [REASONING, TEXT, LOOK]
    assert turn.entry() == AssistantEntry(turn.continuation, turn.tool_requests)


async def test_an_item_of_a_kind_not_known_yet_goes_back_as_it_came() -> None:
    later = {"type": "of_a_later_release", "payload": {"a": [1, 2]}}

    turn, _ = await call([response(later, FINISH)])

    assert turn.continuation == [later, FINISH]
    assert [r.name for r in turn.tool_requests] == ["finish"]


async def test_usage_is_four_disjoint_counts() -> None:
    """The provider counts what it read from its cache and what it wrote to it inside its
    input total, and the reasoning inside its output total."""
    turn, _ = await call([response(FINISH)])

    assert turn.usage == Usage(
        input_tokens=11, cached_input_tokens=3304, cache_write_tokens=164, output_tokens=65
    )


async def test_a_count_the_provider_leaves_out_is_zero() -> None:
    usage = {"input_tokens": 9, "output_tokens": 4}

    turn, _ = await call([response(FINISH, usage=usage)])

    assert turn.usage == Usage(
        input_tokens=9, cached_input_tokens=0, cache_write_tokens=0, output_tokens=4
    )


async def test_the_summary_is_the_reasoning_when_it_was_asked_for() -> None:
    turn, _ = await call([response(SUMMARY, REASONING, FINISH)], request(reasoning=True))

    assert turn.reasoning == "The grid is clear."


async def test_there_is_no_reasoning_when_no_item_has_a_summary() -> None:
    turn, _ = await call([response(REASONING, FINISH)], request(reasoning=True))

    assert turn.reasoning is None


async def test_there_is_no_reasoning_when_none_was_asked_for() -> None:
    turn, _ = await call([response(SUMMARY, FINISH)])

    assert turn.reasoning is None


async def test_an_answer_without_requests_ends() -> None:
    turn, _ = await call([response(REASONING, TEXT)])

    assert turn.stop == "end"
    assert turn.tool_requests == ()
    assert turn.continuation == [REASONING, TEXT]


async def test_an_answer_that_reached_the_output_limit_is_cut_short() -> None:
    cut = message("Look", status="incomplete")

    turn, _ = await call(
        [response(REASONING, cut, status="incomplete", incomplete="max_output_tokens")]
    )

    assert turn.stop == "truncated"
    assert turn.tool_requests == ()
    assert turn.continuation == [REASONING, cut]


async def test_a_request_cut_short_by_the_output_limit_is_left_out_of_both() -> None:
    """Seen live: the request that was being written has the status ``incomplete`` and
    arguments that end mid-way. What stands before it, reasoning included, may go back."""
    cut = {**CROP, "status": "incomplete", "arguments": '{"note":"Closer.","region":{"x":0'}

    turn, _ = await call(
        [response(REASONING, LOOK, cut, status="incomplete", incomplete="max_output_tokens")]
    )

    assert turn.stop == "truncated"
    assert [r.id for r in turn.tool_requests] == ["call_1"]
    assert turn.continuation == [REASONING, LOOK]


async def test_a_last_request_that_cannot_be_read_in_a_cut_short_answer_is_left_out() -> None:
    cut = {**CROP, "arguments": '{"note":"Clo'}

    turn, _ = await call([response(LOOK, cut, status="incomplete", incomplete="max_output_tokens")])

    assert [r.id for r in turn.tool_requests] == ["call_1"]
    assert turn.continuation == [LOOK]


async def test_an_answer_cut_short_keeps_its_complete_requests_to_be_answered() -> None:
    turn, _ = await call(
        [response(LOOK, TEXT, status="incomplete", incomplete="max_output_tokens")]
    )

    assert turn.stop == "truncated"
    assert [r.id for r in turn.tool_requests] == ["call_1"]
    assert turn.continuation == [LOOK, TEXT]


async def test_an_answer_the_provider_filtered_is_a_refusal_with_its_usage() -> None:
    turn, _ = await call([response(TEXT, status="incomplete", incomplete="content_filter")])

    assert turn.stop == "refused"
    assert turn.tool_requests == ()
    assert turn.continuation == []
    assert turn.usage.output_tokens == 65


async def test_an_answer_in_which_the_model_declines_is_a_refusal_with_its_usage() -> None:
    turn, _ = await call([response(DECLINED)])

    assert turn.stop == "refused"
    assert turn.text == ""
    assert turn.continuation == []
    assert turn.usage.cached_input_tokens == 3304


async def test_an_answer_that_declines_and_still_asks_for_actions_is_not_a_refusal() -> None:
    turn, _ = await call([response(DECLINED, LOOK)])

    assert turn.stop == "actions"
    assert turn.continuation == [DECLINED, LOOK]


# --- failures ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (408, "timeout"),
        (409, "conflict"),
        (429, "rate_limit_exceeded"),
        (500, "server_error"),
        (503, "overloaded"),
        (504, "timeout"),
    ],
)
async def test_a_provider_that_cannot_answer_now_is_unavailable(status: int, code: str) -> None:
    failure = await failure_of([error(status, code)])

    assert failure.kind == "unavailable"
    assert failure.retryable
    assert failure.timed_out is (status in (408, 504))


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (400, "invalid_function_parameters"),
        (400, "unsupported_value"),
        (404, "model_not_found"),
        (413, "too_large"),
        (422, "invalid_request"),
    ],
)
async def test_a_request_the_provider_does_not_accept_is_rejected(status: int, code: str) -> None:
    failure = await failure_of([error(status, code)])

    assert failure.kind == "rejected"
    assert not failure.key_not_accepted
    assert not failure.retryable


async def test_an_account_without_credit_is_rejected_and_not_tried_again() -> None:
    """A 429 like a rate limit's, but one that waiting does not cure (seen live)."""
    failure = await failure_of([NO_CREDIT])

    assert failure.kind == "rejected"
    assert not failure.key_not_accepted
    assert not failure.retryable


@pytest.mark.parametrize(
    "reply",
    [error(401, "invalid_api_key"), error(403, "permission_denied")],
    ids=["401", "403"],
)
async def test_a_key_the_provider_does_not_accept_is_rejected_as_such(reply: Reply) -> None:
    failure = await failure_of([reply])

    assert failure.kind == "rejected"
    assert failure.key_not_accepted


async def test_a_request_the_provider_declines_by_its_policy_is_refused() -> None:
    failure = await failure_of([error(400, "content_policy_violation")])

    assert failure.kind == "refused"
    assert not failure.retryable


async def test_a_call_that_is_not_answered_in_time_is_unavailable_and_timed_out() -> None:
    failure = await failure_of([HANG], request(timeout=0.2))

    assert failure.kind == "unavailable"
    assert failure.timed_out


async def test_a_provider_that_cannot_be_reached_is_unavailable() -> None:
    async with FakeProvider([]) as server:
        url = server.url
    adapter = OpenAIAdapter(KEY, base_url=url)
    try:
        with pytest.raises(ProviderFailure) as raised:
            await adapter.call(request())
    finally:
        await adapter.aclose()

    assert raised.value.kind == "unavailable"
    assert not raised.value.timed_out


@pytest.mark.parametrize("body", ["<html>not json</html>", '{"object": "response"}', "[]"])
async def test_an_answer_that_cannot_be_read_is_unavailable(body: str) -> None:
    failure = await failure_of([Reply(200, body)])

    assert failure.kind == "unavailable"
    assert not failure.timed_out


@pytest.mark.parametrize("status", ["failed", "cancelled", "queued", "in_progress"])
async def test_a_response_that_did_not_run_to_an_answer_is_unavailable(status: str) -> None:
    failure = await failure_of([response(TEXT, status=status, failed_with="server_error")])

    assert failure.kind == "unavailable"


async def test_an_answer_cut_short_for_a_reason_not_known_is_unavailable() -> None:
    failure = await failure_of(
        [response(TEXT, status="incomplete", incomplete="of_a_later_release")]
    )

    assert failure.kind == "unavailable"


@pytest.mark.parametrize("arguments", ["not json", "[1, 2]", '"text"', None, {"note": "n"}])
async def test_a_request_whose_arguments_are_not_an_object_in_text_is_unavailable(
    arguments: object,
) -> None:
    broken = {**FINISH, "arguments": arguments}

    failure = await failure_of([response(broken)])

    assert failure.kind == "unavailable"


async def test_a_request_without_the_id_its_result_must_name_is_unavailable() -> None:
    broken = {key: value for key, value in FINISH.items() if key != "call_id"}

    failure = await failure_of([response(broken)])

    assert failure.kind == "unavailable"


@pytest.mark.parametrize(
    "usage",
    [
        {"input_tokens": 5, "input_tokens_details": {"cached_tokens": 9}, "output_tokens": 1},
        {"input_tokens": -1, "output_tokens": 1},
        {"input_tokens": "many", "output_tokens": 1},
    ],
)
async def test_usage_that_does_not_add_up_is_unavailable(usage: dict[str, Any]) -> None:
    failure = await failure_of([response(FINISH, usage=usage)])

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
    adapter = OpenAIAdapter(KEY)
    try:
        assert KEY not in repr(adapter)
        assert KEY not in str(adapter)
        assert not hasattr(adapter, "__dict__")
    finally:
        await adapter.aclose()


# --- abandoning a call (FR-043; research R3) ---------------------------------------------------


async def test_a_call_in_flight_is_abandoned_at_once_and_leaves_nothing_running() -> None:
    async with FakeProvider([HANG]) as server:
        adapter = OpenAIAdapter(KEY, base_url=server.url)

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
    async with FakeProvider([HANG, response(FINISH)]) as server:
        adapter = OpenAIAdapter(KEY, base_url=server.url)
        await abandon(lambda: adapter.call(request()), lambda: server.in_flight == 1)

        turn = await adapter.call(request())
        await adapter.aclose()

    assert [r.name for r in turn.tool_requests] == ["finish"]
    assert len(server.requests) == 2


async def test_a_closed_adapter_makes_no_call() -> None:
    async with FakeProvider([]) as server:
        adapter = OpenAIAdapter(KEY, base_url=server.url)
        await adapter.aclose()
        await adapter.aclose()

        with pytest.raises(RuntimeError, match="closed"):
            await adapter.call(request())

    assert server.requests == []


async def _moment() -> None:
    await asyncio.sleep(0.005)
