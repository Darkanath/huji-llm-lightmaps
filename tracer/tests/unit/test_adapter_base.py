"""The adapter interface (task T017; data-model.md section 4; research R4).

One protocol, three implementations to come. These tests fix the data every adapter is given
and gives back, the rules of a conversation all three providers share, and a failure that can
carry nothing of a provider's message.
"""

import dataclasses
from typing import Any, get_args

import pytest

from tracer.adapters import base
from tracer.adapters.base import (
    AssistantEntry,
    ConversationError,
    Entry,
    ModelRequest,
    ModelTurn,
    Picture,
    ProviderFailure,
    ToolResultEntry,
    UserEntry,
    check_conversation,
)
from tracer.agent.actions import ToolDefinition, ToolRequest, offered_tools
from tracer.trace.cost import Usage

PNG = Picture("image/png", b"\x89PNG\r\n\x1a\n")
USAGE = Usage(input_tokens=10, cached_input_tokens=2, cache_write_tokens=3, output_tokens=4)


def ask(request_id: str, name: str = "finish") -> ToolRequest:
    return ToolRequest(request_id, name, {"note": "Done."})


def assistant(*ids: str) -> AssistantEntry:
    return AssistantEntry(continuation=[{"kind": "items"}], tool_requests=tuple(map(ask, ids)))


def request(conversation: tuple[Entry, ...] = (UserEntry("Trace this map."),)) -> ModelRequest:
    return ModelRequest(
        provider_model="model-1",
        system="You trace maps.",
        tools=offered_tools(),
        conversation=conversation,
        effort="low",
        reasoning=False,
        max_output_tokens=16000,
        timeout_seconds=120.0,
    )


def names(shape: type) -> list[str]:
    return [field.name for field in dataclasses.fields(shape)]


# --- the shapes of data-model.md section 4 ---------------------------------------------------


def test_a_request_has_the_fields_of_the_data_model() -> None:
    assert names(ModelRequest) == [
        "provider_model",
        "system",
        "tools",
        "conversation",
        "effort",
        "reasoning",
        "max_output_tokens",
        "timeout_seconds",
    ]


def test_a_turn_has_the_fields_of_the_data_model() -> None:
    assert names(ModelTurn) == [
        "tool_requests",
        "text",
        "reasoning",
        "stop",
        "usage",
        "continuation",
    ]


def test_a_turn_stops_in_one_of_four_ways() -> None:
    assert get_args(base.Stop.__value__) == ("actions", "end", "truncated", "refused")


def test_a_turns_usage_is_the_four_disjoint_counts_of_the_cost_module() -> None:
    usage = next(f for f in dataclasses.fields(ModelTurn) if f.name == "usage")

    assert usage.type is Usage
    assert names(Usage) == [
        "input_tokens",
        "cached_input_tokens",
        "cache_write_tokens",
        "output_tokens",
    ]


def test_the_entries_hold_what_the_data_model_says() -> None:
    assert names(UserEntry) == ["text", "images"]
    assert names(AssistantEntry) == ["continuation", "tool_requests"]
    assert names(ToolResultEntry) == ["request_id", "text", "images", "failed"]


def test_requests_turns_and_entries_cannot_be_changed() -> None:
    turn = ModelTurn((), "", None, "end", USAGE, None)

    for value, field in ((request(), "system"), (turn, "text"), (UserEntry("x"), "text")):
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(value, field, "changed")


def test_the_tools_of_a_request_are_the_action_definitions() -> None:
    assert all(isinstance(tool, ToolDefinition) for tool in request().tools)
    assert len(request().tools) == 13


# --- a request is checked when it is made ----------------------------------------------------


@pytest.mark.parametrize(
    ("change", "named"),
    [
        ({"provider_model": " "}, "provider_model"),
        ({"effort": ""}, "effort"),
        ({"max_output_tokens": 0}, "max_output_tokens"),
        ({"timeout_seconds": 0.0}, "timeout_seconds"),
        ({"timeout_seconds": float("inf")}, "timeout_seconds"),
        ({"tools": (*offered_tools(), offered_tools()[0])}, "crop_region"),
    ],
)
def test_a_request_with_an_unusable_value_is_refused(change: dict[str, Any], named: str) -> None:
    with pytest.raises(ValueError, match=named):
        dataclasses.replace(request(), **change)


def test_a_request_with_a_malformed_conversation_is_refused() -> None:
    with pytest.raises(ConversationError):
        request(conversation=(assistant("a"),))


# --- the rules of a conversation --------------------------------------------------------------


def test_a_conversation_as_the_agent_builds_it_is_accepted() -> None:
    check_conversation(
        (
            UserEntry("The map is 4 columns by 3 rows.", (PNG,)),
            UserEntry("Phase: reading."),
            assistant("a", "b"),
            ToolResultEntry("b", "Not carried out.", failed=True),
            ToolResultEntry("a", "A picture.", (PNG,)),
            UserEntry("Phase: walls."),
            AssistantEntry(continuation=None, tool_requests=()),
            UserEntry("Your answer held no action: ask for at least one."),
        )
    )


@pytest.mark.parametrize(
    ("conversation", "problem"),
    [
        ((), "empty"),
        ((assistant(), UserEntry("x")), "must begin with a user entry"),
        ((UserEntry("x"), assistant("a")), "is not answered: a"),
        ((UserEntry("x"), assistant("a", "b"), ToolResultEntry("a", "ok")), "is not answered: b"),
        (
            (UserEntry("x"), assistant("a", "b"), ToolResultEntry("a", "ok"), UserEntry("y")),
            "is not answered: b",
        ),
        ((UserEntry("x"), ToolResultEntry("a", "ok")), "answers no request"),
        (
            (UserEntry("x"), assistant("a"), ToolResultEntry("z", "ok")),
            "answers no request",
        ),
        (
            (
                UserEntry("x"),
                assistant("a"),
                ToolResultEntry("a", "ok"),
                ToolResultEntry("a", "ok"),
            ),
            "answers no request",
        ),
        ((UserEntry("x"), assistant("a", "a"), ToolResultEntry("a", "ok")), "twice"),
        ((UserEntry("x"), assistant(""), ToolResultEntry("", "ok")), "has no id"),
        ((UserEntry("x"), assistant(), assistant(), UserEntry("y")), "two answers"),
        ((UserEntry("x"), assistant()), "must end with a user entry or a tool result"),
    ],
)
def test_a_malformed_conversation_is_refused_saying_why(
    conversation: tuple[Entry, ...], problem: str
) -> None:
    with pytest.raises(ConversationError, match=problem):
        check_conversation(conversation)


def test_the_refusal_names_the_entry_at_fault() -> None:
    with pytest.raises(ConversationError, match="entry 2"):
        check_conversation((UserEntry("x"), ToolResultEntry("a", "ok")))


# --- pictures -------------------------------------------------------------------------------


def test_a_picture_is_png_jpeg_or_webp_bytes() -> None:
    for media_type in ("image/png", "image/jpeg", "image/webp"):
        assert Picture(media_type, b"data").media_type == media_type  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="image/gif"):
        Picture("image/gif", b"data")  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="bytes"):
        Picture("image/png", "ZGF0YQ==")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="empty"):
        Picture("image/png", b"")


# --- a turn ---------------------------------------------------------------------------------


def test_a_turn_becomes_the_entry_the_agent_appends() -> None:
    turn = ModelTurn((ask("a"),), "text", "summary", "actions", USAGE, {"blocks": [1, 2.5, "x"]})

    assert turn.entry() == AssistantEntry({"blocks": [1, 2.5, "x"]}, (ask("a"),))


def test_a_turn_with_an_unknown_stop_is_refused() -> None:
    with pytest.raises(ValueError, match="stop"):
        ModelTurn((), "", None, "paused", USAGE, None)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "continuation",
    [object(), {"a": object()}, [b"bytes"], {1: "key"}, {"a": float("nan")}, ("a", {1, 2})],
)
def test_a_continuation_that_is_not_json_is_refused(continuation: Any) -> None:
    """A recording holds the turns as JSON, and no SDK object may outlive its adapter."""
    with pytest.raises(TypeError, match="continuation"):
        ModelTurn((), "", None, "end", USAGE, continuation)


def test_a_turn_that_asks_twice_under_one_id_is_refused() -> None:
    with pytest.raises(ValueError, match="twice"):
        ModelTurn((ask("a"), ask("a")), "", None, "actions", USAGE, None)


# --- a provider's failure --------------------------------------------------------------------


def test_a_failure_is_one_of_three_kinds() -> None:
    assert get_args(base.FailureKind.__value__) == ("unavailable", "rejected", "refused")
    for kind in ("unavailable", "rejected", "refused"):
        assert ProviderFailure(kind).kind == kind  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="overloaded"):
        ProviderFailure("overloaded")  # type: ignore[arg-type]


def test_only_an_unavailable_provider_is_tried_again() -> None:
    assert ProviderFailure("unavailable").retryable
    assert not ProviderFailure("rejected").retryable
    assert not ProviderFailure("refused").retryable


def test_a_failure_tells_a_timeout_and_a_refused_key_apart() -> None:
    """data-model.md section 6 has a reason of its own for each."""
    assert ProviderFailure("unavailable", timed_out=True).timed_out
    assert not ProviderFailure("unavailable").timed_out
    assert ProviderFailure("rejected", key_not_accepted=True).key_not_accepted
    assert not ProviderFailure("rejected").key_not_accepted
    with pytest.raises(ValueError, match="timed_out"):
        ProviderFailure("rejected", timed_out=True)
    with pytest.raises(ValueError, match="key_not_accepted"):
        ProviderFailure("unavailable", key_not_accepted=True)


def test_a_failure_cannot_carry_a_providers_message() -> None:
    with pytest.raises(TypeError):
        ProviderFailure("rejected", "invalid x-api-key: sk-secret")  # type: ignore[call-arg]

    failure = ProviderFailure("rejected", key_not_accepted=True)

    assert failure.args == ("rejected",)
    assert str(failure) == "the provider rejected the call: the key was not accepted"
    assert str(ProviderFailure("unavailable", timed_out=True)) == (
        "the provider was unavailable: the call timed out"
    )
    assert str(ProviderFailure("refused")) == "the provider refused the call"
