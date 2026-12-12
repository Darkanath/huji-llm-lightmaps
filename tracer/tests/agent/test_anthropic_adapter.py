"""The Anthropic adapter against a local fake server (task T030; research R3, R4).

No test here reaches the provider or needs a key: the adapter is pointed at
``tests.replay.http_server.FakeProvider``, which keeps what it was sent and answers from a
script. The tests cover what the adapter sends, how it reads an answer, how it classes a
failure, that it never tries again, and that a call in flight is abandoned at once and leaves
nothing running (the helper of T017).
"""

import asyncio
import base64
import json
from typing import Any, cast

import pytest

from tests.replay.abandon import abandon
from tests.replay.http_server import HANG, FakeProvider, Reply, Scripted
from tracer.adapters.anthropic import AnthropicAdapter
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
        provider_model="claude-test-1",
        system="You trace maps.",
        tools=offered_tools(),
        conversation=conversation,
        effort=effort,
        reasoning=reasoning,
        max_output_tokens=16000,
        timeout_seconds=timeout,
    )


def message(
    *content: dict[str, Any],
    stop_reason: str = "tool_use",
    usage: dict[str, Any] | None = None,
) -> Reply:
    """A Messages API answer as the provider sends it."""
    return Reply(
        200,
        {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-test-1",
            "content": list(content),
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": usage
            or {
                "input_tokens": 120,
                "cache_read_input_tokens": 3000,
                "cache_creation_input_tokens": 450,
                "output_tokens": 77,
            },
        },
    )


def error(status: int, kind: str) -> Reply:
    """An error as the provider sends it, with words that must never be passed on."""
    return Reply(status, {"type": "error", "error": {"type": kind, "message": SECRET_TEXT}})


def tool_use(request_id: str, name: str, **arguments: Any) -> dict[str, Any]:
    return {"type": "tool_use", "id": request_id, "name": name, "input": arguments}


THINKING = {"type": "thinking", "thinking": "", "signature": "sig-1"}
SUMMARY = {"type": "thinking", "thinking": "The grid is clear.", "signature": "sig-2"}
TEXT = {"type": "text", "text": "Looking."}
LOOK = tool_use("toolu_1", "overlay_grid", note="Looking at the grid.")
CROP = tool_use(
    "toolu_2", "crop_region", note="Closer.", region={"x": 0, "y": 0, "width": 2, "height": 2}
)
FINISH = tool_use("toolu_9", "finish", note="Done.")


async def call(script: list[Scripted], asked: ModelRequest | None = None) -> tuple[Any, Any]:
    """Make one call against the script; give the turn and the request the server read."""
    async with FakeProvider(script) as server:
        adapter = AnthropicAdapter(KEY, base_url=server.url)
        try:
            turn = await adapter.call(asked or request())
        finally:
            await adapter.aclose()
        assert len(server.requests) == 1
        return turn, server.requests[0]


async def failure_of(script: list[Scripted], asked: ModelRequest | None = None) -> ProviderFailure:
    """The failure one call against the script raises; exactly one request was made."""
    async with FakeProvider(script) as server:
        adapter = AnthropicAdapter(KEY, base_url=server.url)
        try:
            with pytest.raises(ProviderFailure) as raised:
                await adapter.call(asked or request())
        finally:
            await adapter.aclose()
        assert len(server.requests) == 1, "the adapter must never try again"
        return raised.value


# --- what is sent ----------------------------------------------------------------------------


async def test_it_stands_behind_the_adapter_interface_and_the_registry_builds_it() -> None:
    built: ModelAdapter = ADAPTERS["anthropic"].build(KEY)
    try:
        assert isinstance(built, AnthropicAdapter)
    finally:
        await built.aclose()


async def test_the_call_goes_to_the_messages_endpoint_with_the_key_and_no_beta() -> None:
    _, sent = await call([message(FINISH)])

    # The installed SDK sends an API key as a bearer token; the key given is the one sent.
    assert (sent.method, sent.path) == ("POST", "/v1/messages")
    assert sent.headers["authorization"] == f"Bearer {KEY}"
    assert "anthropic-beta" not in sent.headers


async def test_the_model_the_system_prompt_and_the_limits_are_those_of_the_request() -> None:
    _, sent = await call([message(FINISH)], request(effort="medium"))

    assert sent.body["model"] == "claude-test-1"
    assert sent.body["system"] == "You trace maps."
    assert sent.body["max_tokens"] == 16000
    assert sent.body["output_config"] == {"effort": "medium"}
    assert "stream" not in sent.body or sent.body["stream"] is False


async def test_the_whole_request_is_cached_from_the_top_level() -> None:
    _, sent = await call([message(FINISH)])

    assert sent.body["cache_control"] == {"type": "ephemeral"}


async def test_no_fallback_model_is_ever_named() -> None:
    _, sent = await call([message(FINISH)])

    assert "fallbacks" not in sent.body
    assert "fallback" not in json.dumps(sent.body).lower()


STRICT = {"commit_walls", "commit_portals", "commit_lights", "end_phase", "finish"}
"""The actions that write the result or end work. The provider refuses all thirteen tools as
strict ("the compiled grammar is too large", read at the live check of T032)."""


def keywords(value: Any, found: set[str]) -> set[str]:
    """Every keyword of the schema; the names under ``properties`` are not keywords."""
    if isinstance(value, dict):
        for key, item in cast(dict[str, Any], value).items():
            if key == "properties":
                for schema in cast(dict[str, Any], item).values():
                    keywords(schema, found)
            else:
                found.add(key)
                keywords(item, found)
    elif isinstance(value, list):
        for item in cast(list[Any], value):
            keywords(item, found)
    return found


async def test_every_tool_is_offered_as_it_is_defined_and_the_model_chooses_freely() -> None:
    _, sent = await call([message(FINISH)])

    tools = sent.body["tools"]
    assert [tool["name"] for tool in tools] == [tool.name for tool in offered_tools()]
    assert sent.body["tool_choice"] == {"type": "auto"}
    for tool, offered in zip(tools, offered_tools(), strict=True):
        assert tool["description"] == offered.description
        assert tool["input_schema"]["type"] == "object"
        assert tool["input_schema"]["additionalProperties"] is False
        assert "note" in tool["input_schema"]["required"]


async def test_the_actions_that_write_the_result_or_end_work_are_strict() -> None:
    _, sent = await call([message(FINISH)])

    assert {tool["name"] for tool in sent.body["tools"] if tool.get("strict")} == STRICT
    assert {tool.name for tool in offered_tools()} >= STRICT


async def test_a_strict_schema_holds_no_keyword_the_provider_refuses() -> None:
    """Bounds are not accepted in a strict schema; the service checks them itself."""
    _, sent = await call([message(FINISH)])

    refused = {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf"}
    refused |= {"minLength", "maxLength", "default"}
    for tool in sent.body["tools"]:
        if tool["name"] in STRICT:
            assert not keywords(tool["input_schema"], set()) & refused, tool["name"]


async def test_a_tool_that_is_not_strict_has_no_strict_field_and_its_schema_as_defined() -> None:
    _, sent = await call([message(FINISH)])

    defined = {tool.name: tool.schema for tool in offered_tools()}
    loose = [tool for tool in sent.body["tools"] if tool["name"] not in STRICT]
    assert len(loose) == len(defined) - len(STRICT)
    for tool in loose:
        assert "strict" not in tool
        assert tool["input_schema"] == defined[tool["name"]]


async def test_thinking_is_adaptive_and_no_summary_is_asked_for_by_default() -> None:
    _, sent = await call([message(FINISH)])

    assert sent.body["thinking"] == {"type": "adaptive"}


async def test_a_summary_is_asked_for_when_the_request_asks_for_reasoning() -> None:
    _, sent = await call([message(FINISH)], request(reasoning=True))

    assert sent.body["thinking"] == {"type": "adaptive", "display": "summarized"}


async def test_user_entries_that_follow_each_other_are_one_turn_pictures_before_text() -> None:
    _, sent = await call([message(FINISH)])

    assert sent.body["messages"] == [
        {
            "role": "user",
            "content": [
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/png",
                        "data": base64.b64encode(PNG.data).decode("ascii"),
                    },
                },
                {"type": "text", "text": "The map is 4 columns by 3 rows."},
                {"type": "text", "text": "Phase one."},
            ],
        }
    ]


async def test_an_answer_goes_back_unchanged_and_its_results_follow_in_one_turn() -> None:
    continuation = [THINKING, TEXT, LOOK, CROP]
    conversation: tuple[Entry, ...] = (
        *FIRST,
        AssistantEntry(
            continuation,
            (
                ToolRequest("toolu_1", "overlay_grid", {"note": "Looking at the grid."}),
                ToolRequest("toolu_2", "crop_region", {"note": "Closer."}),
            ),
        ),
        ToolResultEntry("toolu_1", "Columns 0 to 3, rows 0 to 2.", (JPEG,)),
        ToolResultEntry("toolu_2", "The region is outside the map.", failed=True),
        UserEntry("Phase two."),
    )

    _, sent = await call([message(FINISH)], request(conversation))

    messages = sent.body["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant", "user"]
    assert messages[1]["content"] == continuation
    assert messages[2]["content"] == [
        {
            "type": "tool_result",
            "tool_use_id": "toolu_1",
            "content": [
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/jpeg",
                        "data": base64.b64encode(JPEG.data).decode("ascii"),
                    },
                },
                {"type": "text", "text": "Columns 0 to 3, rows 0 to 2."},
            ],
        },
        {
            "type": "tool_result",
            "tool_use_id": "toolu_2",
            "content": [{"type": "text", "text": "The region is outside the map."}],
            "is_error": True,
        },
        {"type": "text", "text": "Phase two."},
    ]


async def test_what_was_sent_before_is_sent_again_byte_for_byte() -> None:
    """The conversation is append-only: an earlier turn is never rendered differently."""
    longer: tuple[Entry, ...] = (
        *FIRST,
        AssistantEntry([LOOK], (ToolRequest("toolu_1", "overlay_grid", {"note": "n"}),)),
        ToolResultEntry("toolu_1", "Done."),
    )
    async with FakeProvider([message(LOOK), message(FINISH)]) as server:
        adapter = AnthropicAdapter(KEY, base_url=server.url)
        await adapter.call(request())
        await adapter.call(request(longer))
        await adapter.aclose()

    first, second = (received.body for received in server.requests)
    assert second["messages"][0] == first["messages"][0]
    assert second["tools"] == first["tools"]
    assert second["system"] == first["system"]


async def test_an_answer_that_held_nothing_is_left_out_of_what_is_sent() -> None:
    """An answer cut short before any block cannot be sent back: the provider takes no empty
    turn. The entries around it are joined into one user turn."""
    conversation: tuple[Entry, ...] = (*FIRST, AssistantEntry([], ()), UserEntry("Go on."))

    _, sent = await call([message(FINISH)], request(conversation))

    assert [m["role"] for m in sent.body["messages"]] == ["user"]
    assert sent.body["messages"][0]["content"][-1] == {"type": "text", "text": "Go on."}


# --- what comes back -------------------------------------------------------------------------


async def test_tool_requests_are_read_in_order_with_their_ids_and_parsed_arguments() -> None:
    turn, _ = await call([message(THINKING, TEXT, LOOK, CROP)])

    assert turn.stop == "actions"
    assert turn.tool_requests == (
        ToolRequest("toolu_1", "overlay_grid", {"note": "Looking at the grid."}),
        ToolRequest(
            "toolu_2",
            "crop_region",
            {"note": "Closer.", "region": {"x": 0, "y": 0, "width": 2, "height": 2}},
        ),
    )
    assert turn.text == "Looking."


async def test_the_continuation_is_the_providers_content_exactly_as_it_came() -> None:
    turn, _ = await call([message(THINKING, TEXT, LOOK)])

    assert turn.continuation == [THINKING, TEXT, LOOK]
    assert json.loads(json.dumps(turn.continuation)) == [THINKING, TEXT, LOOK]
    assert turn.entry() == AssistantEntry(turn.continuation, turn.tool_requests)


async def test_a_block_of_a_kind_not_known_yet_goes_back_as_it_came() -> None:
    later = {"type": "of_a_later_release", "payload": {"a": [1, 2]}}

    turn, _ = await call([message(later, FINISH)])

    assert turn.continuation == [later, FINISH]
    assert [r.name for r in turn.tool_requests] == ["finish"]


async def test_usage_is_four_disjoint_counts() -> None:
    turn, _ = await call([message(FINISH)])

    assert turn.usage == Usage(
        input_tokens=120, cached_input_tokens=3000, cache_write_tokens=450, output_tokens=77
    )


async def test_a_count_the_provider_leaves_out_is_zero() -> None:
    turn, _ = await call([message(FINISH, usage={"input_tokens": 9, "output_tokens": 4})])

    assert turn.usage == Usage(
        input_tokens=9, cached_input_tokens=0, cache_write_tokens=0, output_tokens=4
    )


async def test_the_summary_is_the_reasoning_when_it_was_asked_for() -> None:
    turn, _ = await call([message(SUMMARY, THINKING, FINISH)], request(reasoning=True))

    assert turn.reasoning == "The grid is clear."


async def test_there_is_no_reasoning_when_the_summary_is_empty() -> None:
    turn, _ = await call([message(THINKING, FINISH)], request(reasoning=True))

    assert turn.reasoning is None


async def test_there_is_no_reasoning_when_none_was_asked_for() -> None:
    turn, _ = await call([message(SUMMARY, FINISH)])

    assert turn.reasoning is None


@pytest.mark.parametrize(
    ("stop_reason", "stop"),
    [
        ("end_turn", "end"),
        ("stop_sequence", "end"),
        ("pause_turn", "end"),
        ("max_tokens", "truncated"),
        ("model_context_window_exceeded", "truncated"),
    ],
)
async def test_an_answer_without_requests_ends_or_is_cut_short(stop_reason: str, stop: str) -> None:
    turn, _ = await call([message(TEXT, stop_reason=stop_reason)])

    assert turn.stop == stop
    assert turn.tool_requests == ()
    assert turn.continuation == [TEXT]


async def test_a_request_cut_short_by_the_output_limit_is_left_out_of_both() -> None:
    """The last block of an answer that reached the limit is the one that was being written."""
    turn, _ = await call([message(TEXT, LOOK, CROP, stop_reason="max_tokens")])

    assert turn.stop == "truncated"
    assert [r.id for r in turn.tool_requests] == ["toolu_1"]
    assert turn.continuation == [TEXT, LOOK]


async def test_an_answer_cut_short_keeps_its_complete_requests_to_be_answered() -> None:
    turn, _ = await call([message(LOOK, TEXT, stop_reason="max_tokens")])

    assert turn.stop == "truncated"
    assert [r.id for r in turn.tool_requests] == ["toolu_1"]
    assert turn.continuation == [LOOK, TEXT]


async def test_a_refusal_is_a_turn_with_its_usage_not_an_error() -> None:
    turn, _ = await call([message(stop_reason="refusal")])

    assert turn.stop == "refused"
    assert turn.tool_requests == ()
    assert turn.usage.output_tokens == 77


async def test_a_refusal_never_carries_requests() -> None:
    turn, _ = await call([message(LOOK, stop_reason="refusal")])

    assert turn.stop == "refused"
    assert turn.tool_requests == ()
    assert turn.continuation == []


async def test_requests_make_the_stop_actions_whatever_reason_the_provider_gives() -> None:
    turn, _ = await call([message(LOOK, stop_reason="end_turn")])

    assert turn.stop == "actions"


async def test_a_tool_use_stop_without_a_request_is_an_end() -> None:
    turn, _ = await call([message(TEXT, stop_reason="tool_use")])

    assert turn.stop == "end"


# --- failures ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (408, "timeout_error"),
        (409, "conflict_error"),
        (429, "rate_limit_error"),
        (500, "api_error"),
        (503, "api_error"),
        (504, "timeout_error"),
        (529, "overloaded_error"),
    ],
)
async def test_a_provider_that_cannot_answer_now_is_unavailable(status: int, kind: str) -> None:
    failure = await failure_of([error(status, kind)])

    assert failure.kind == "unavailable"
    assert failure.retryable
    assert failure.timed_out is (status in (408, 504))


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (400, "invalid_request_error"),
        (402, "billing_error"),
        (404, "not_found_error"),
        (413, "request_too_large"),
        (422, "invalid_request_error"),
    ],
)
async def test_a_request_the_provider_does_not_accept_is_rejected(status: int, kind: str) -> None:
    failure = await failure_of([error(status, kind)])

    assert failure.kind == "rejected"
    assert not failure.key_not_accepted
    assert not failure.retryable


@pytest.mark.parametrize(
    ("status", "kind"), [(401, "authentication_error"), (403, "permission_error")]
)
async def test_a_key_the_provider_does_not_accept_is_rejected_as_such(
    status: int, kind: str
) -> None:
    failure = await failure_of([error(status, kind)])

    assert failure.kind == "rejected"
    assert failure.key_not_accepted


async def test_a_call_that_is_not_answered_in_time_is_unavailable_and_timed_out() -> None:
    failure = await failure_of([HANG], request(timeout=0.2))

    assert failure.kind == "unavailable"
    assert failure.timed_out


async def test_a_provider_that_cannot_be_reached_is_unavailable() -> None:
    async with FakeProvider([]) as server:
        url = server.url
    adapter = AnthropicAdapter(KEY, base_url=url)
    try:
        with pytest.raises(ProviderFailure) as raised:
            await adapter.call(request())
    finally:
        await adapter.aclose()

    assert raised.value.kind == "unavailable"
    assert not raised.value.timed_out


@pytest.mark.parametrize("body", ["<html>not json</html>", '{"type": "message"}', "[]"])
async def test_an_answer_that_cannot_be_read_is_unavailable(body: str) -> None:
    failure = await failure_of([Reply(200, body)])

    assert failure.kind == "unavailable"
    assert not failure.timed_out


async def test_a_request_whose_arguments_are_not_an_object_is_unavailable() -> None:
    broken = {"type": "tool_use", "id": "toolu_1", "name": "finish", "input": "not an object"}

    failure = await failure_of([message(broken)])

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
    adapter = AnthropicAdapter(KEY)
    try:
        assert KEY not in repr(adapter)
        assert KEY not in str(adapter)
        assert not hasattr(adapter, "__dict__")
    finally:
        await adapter.aclose()


# --- abandoning a call (FR-043; research R3) ---------------------------------------------------


async def test_a_call_in_flight_is_abandoned_at_once_and_leaves_nothing_running() -> None:
    async with FakeProvider([HANG]) as server:
        adapter = AnthropicAdapter(KEY, base_url=server.url)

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
    async with FakeProvider([HANG, message(FINISH)]) as server:
        adapter = AnthropicAdapter(KEY, base_url=server.url)
        await abandon(lambda: adapter.call(request()), lambda: server.in_flight == 1)

        turn = await adapter.call(request())
        await adapter.aclose()

    assert [r.name for r in turn.tool_requests] == ["finish"]
    assert len(server.requests) == 2


async def test_a_closed_adapter_makes_no_call() -> None:
    async with FakeProvider([]) as server:
        adapter = AnthropicAdapter(KEY, base_url=server.url)
        await adapter.aclose()
        await adapter.aclose()

        with pytest.raises(RuntimeError, match="closed"):
            await adapter.call(request())

    assert server.requests == []


async def _moment() -> None:
    await asyncio.sleep(0.005)
