"""The failures of a trace (task T038; FR-042, FR-045, FR-046, FR-080; data-model.md
section 6).

Each test replays the recorded Anthropic trace of T035 altered at the point of the failure:
a reply of the provider replaced by a failure, an answer replaced by one that cannot be used,
a toolbox call made to fail. Every failure ends the trace as ``failed`` with the
``reason_kind`` and the fixed sentence of its cause, and with what was committed before it.

**Nothing of the provider's text or the key** reaches an event, a response, a log or the
record (FR-045). The replay adapter cannot test that by itself, since a ``ProviderFailure``
holds no text at all. So the last tests of this file put a **real adapter** in its place
(the Anthropic one, then the Google one, then the OpenAI one), pointed at the local fake
provider, which answers with errors that quote the key and with words of its own; and another
makes an unexpected error whose message holds both.
"""

import json
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.replay.adapter import Reply as ModelReply
from tests.replay.adapter import Timed, ask, turn
from tests.replay.http_server import FakeProvider, Reply
from tests.replay.kit import until
from tests.replay.recorded import (
    ANTHROPIC,
    Replayed,
    Stream,
    committed_before,
    fake,
    first_at,
    first_step_calling,
    nothing_starts_after,
    read_to_end,
    replayed,
)
from tests.replay.recorder import load
from tests.replay.service import API, FAKE_KEY
from tracer.adapters.anthropic import AnthropicAdapter
from tracer.adapters.base import ModelRequest, ModelTurn, ProviderFailure
from tracer.adapters.google import GoogleAdapter
from tracer.adapters.openai import OpenAIAdapter
from tracer.toolbox import InvalidToolboxReply, ToolboxError, ToolboxTimedOut, ToolboxUnreachable

RECORDING = load(ANTHROPIC)
TURNS = RECORDING.turns
STEP = first_step_calling(RECORDING, "commit_portals")
"""Where most tests put the failure: the walls are committed by then, the portals are not."""
KEPT = committed_before(RECORDING, STEP)

PROVIDER_WORDS = "PROVIDER-WORDS-THAT-MUST-NOT-BE-PASSED-ON"
QUOTING = f"{PROVIDER_WORDS}: invalid x-api-key {FAKE_KEY}"
"""What a provider's error says: words of its own, quoting the key."""

PROVIDER_ERROR = ("provider_error", "The model provider returned an error.")
KEY_NOT_ACCEPTED = ("provider_error", "The model provider did not accept the API key.")
REFUSAL = ("provider_error", "The model provider declined to process this map.")
TIMEOUT = ("provider_unavailable", "The model provider did not answer in time.")
OUTPUT_UNUSABLE = ("invalid_model_output", "The model's output could not be used.")
TOOLBOX_UNREACHABLE = ("internal_error", "A part of the application could not be reached.")
UNEXPECTED = ("internal_error", "The trace stopped because of an internal error.")


def failed_as(events: list[dict[str, Any]], expected: tuple[str, str]) -> dict[str, Any]:
    """The one ending event, which is ``failed`` with this kind and sentence."""
    endings = [e for e in events if e["type"] in ("completed", "cancelled", "failed", "capped")]
    assert [e["type"] for e in endings] == ["failed"]
    ending = events[-1]
    assert (ending["reason_kind"], ending["reason"]) == expected
    return ending


def summary_of(served: Replayed) -> dict[str, Any]:
    """The summary line of the one record written."""
    (record,) = Path(served.settings.records_dir).glob("*.jsonl")
    summary: dict[str, Any] = json.loads(record.read_text(encoding="utf-8").splitlines()[-1])
    assert summary["type"] == "summary"
    return summary


async def traced_on_the_clock(
    served: Replayed, *, tick: float = 0.5, at_most: float = 60.0
) -> tuple[list[dict[str, Any]], float]:
    """Trace the recording's map up to the first call of ``STEP``, in real time and with the
    clock standing still; from there move the clock on whenever the trace waits. The events,
    and the time that passed on the clock from that call."""
    started = await served.start(await served.map())
    async with Stream(served.http, started["events_url"]) as stream:
        await until(lambda: len(served.adapter.requests) == STEP + 1)
        events, on_clock, _ = await read_to_end(
            served, stream, tick=tick, at_most=at_most, breath=0.005
        )
    return events, on_clock


# --- the provider (FR-042) --------------------------------------------------------------------


async def test_a_provider_error_fails_the_trace_after_the_retries_and_their_pauses(
    tmp_path: Path,
) -> None:
    failure = ProviderFailure("unavailable")
    async with replayed(
        tmp_path, None, RECORDING, script=first_at(RECORDING, STEP, [failure] * 3)
    ) as served:
        retries = served.settings.provider_retries
        pause = served.settings.provider_retry_pause_seconds
        assert retries == 2

        events, on_clock = await traced_on_the_clock(served)

        ending = failed_as(events, PROVIDER_ERROR)
        assert ending["counts"] == KEPT
        # The call and its two retries, with a pause before each retry and none after.
        assert len(served.adapter.requests) == STEP + 1 + retries
        assert retries * pause <= on_clock < retries * pause + 1.0
        assert summary_of(served)["ending"] == "failed"
        await nothing_starts_after(served)


async def test_a_provider_error_that_passes_on_a_retry_does_not_fail_the_trace(
    tmp_path: Path,
) -> None:
    failure = ProviderFailure("unavailable")
    async with replayed(
        tmp_path, None, RECORDING, script=first_at(RECORDING, STEP, [failure] * 2)
    ) as served:
        events, _ = await traced_on_the_clock(served, at_most=400.0)

        assert events[-1]["type"] == "completed"
        assert events[-1]["counts"] == RECORDING.counts
        assert len(served.adapter.requests) == len(TURNS) + 2


async def test_a_provider_that_does_not_answer_in_time_fails_the_trace_after_the_retries(
    tmp_path: Path,
) -> None:
    """Each try would last 200 seconds; a model call may take 120."""
    slow = Timed(200.0, TURNS[STEP])
    async with replayed(
        tmp_path, None, RECORDING, script=first_at(RECORDING, STEP, [slow] * 3)
    ) as served:
        timeout = served.settings.model_call_timeout_seconds
        pause = served.settings.provider_retry_pause_seconds
        assert timeout == 120

        events, on_clock = await traced_on_the_clock(served, tick=5.0, at_most=500.0)

        ending = failed_as(events, TIMEOUT)
        assert ending["counts"] == KEPT
        assert len(served.adapter.requests) == STEP + 3
        assert 3 * timeout + 2 * pause <= on_clock < 3 * timeout + 2 * pause + 5.0
        await nothing_starts_after(served)


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (ProviderFailure("rejected", key_not_accepted=True), KEY_NOT_ACCEPTED),
        (ProviderFailure("rejected"), PROVIDER_ERROR),
        (ProviderFailure("refused"), REFUSAL),
    ],
    ids=["key-not-accepted", "request-rejected", "refused"],
)
async def test_a_failure_that_is_not_worth_trying_again_fails_the_trace_at_once(
    tmp_path: Path, failure: ProviderFailure, expected: tuple[str, str]
) -> None:
    async with replayed(
        tmp_path, None, RECORDING, script=first_at(RECORDING, STEP, [failure])
    ) as served:
        events = await served.trace(await served.map())

        ending = failed_as(events, expected)
        assert ending["counts"] == KEPT
        assert len(served.adapter.requests) == STEP + 1  # not tried again
        await nothing_starts_after(served)


async def test_a_refusal_given_as_an_answer_fails_the_trace_and_is_charged(
    tmp_path: Path,
) -> None:
    refused = turn(text="", stop="refused", usage=TURNS[STEP].usage)
    async with replayed(
        tmp_path, None, RECORDING, script=first_at(RECORDING, STEP, [refused])
    ) as served:
        events = await served.trace(await served.map())

        ending = failed_as(events, REFUSAL)
        assert ending["counts"] == KEPT
        assert len(served.adapter.requests) == STEP + 1
        assert ending["cost"]["amount"] > 0
        await nothing_starts_after(served)


async def test_the_key_not_being_accepted_on_the_first_call_keeps_nothing(tmp_path: Path) -> None:
    failure = ProviderFailure("rejected", key_not_accepted=True)
    async with replayed(
        tmp_path, None, RECORDING, script=first_at(RECORDING, 0, [failure])
    ) as served:
        events = await served.trace(await served.map())

        ending = failed_as(events, KEY_NOT_ACCEPTED)
        assert ending["counts"] == {"walls": 0, "portals": 0, "lights": 0}
        assert [e["type"] for e in events if e["type"].endswith("_placed")] == []


# --- output that cannot be used (FR-046) ------------------------------------------------------

NO_ACTION = turn(text="The walls look right to me.")
UNKNOWN_ACTION = turn(ask("place_everything", note="Placing the lot."))
CUT_SHORT = turn(ask("crop_region", note="Looking."), stop="truncated")
BAD_ARGUMENTS = turn(ask("commit_walls", note="Walls.", walls="all of them"))


def with_unusable(answers: Sequence[ModelTurn]) -> list[ModelReply]:
    """The recorded turns with unusable answers put in before the turn of ``STEP``."""
    return [*TURNS[:STEP], *answers, *TURNS[STEP:]]


@pytest.mark.parametrize(
    "unusable",
    [NO_ACTION, UNKNOWN_ACTION, CUT_SHORT, BAD_ARGUMENTS],
    ids=["no-action", "unknown-action", "cut-short", "bad-arguments"],
)
async def test_output_that_stays_unusable_fails_the_trace_after_the_corrections(
    tmp_path: Path, unusable: ModelTurn
) -> None:
    corrections = 2
    script = with_unusable([unusable] * (corrections + 1))
    async with replayed(tmp_path, None, RECORDING, script=script) as served:
        assert served.settings.output_corrections == corrections
        events = await served.trace(await served.map())

        ending = failed_as(events, OUTPUT_UNUSABLE)
        assert ending["counts"] == KEPT
        # The answer and one more for each correction; none of them was acted on.
        assert len(served.adapter.requests) == STEP + corrections + 1
        assert [e["type"] for e in events if e["type"] == "portal_placed"] == []
        await nothing_starts_after(served)


async def test_output_that_is_usable_after_the_corrections_does_not_fail_the_trace(
    tmp_path: Path,
) -> None:
    script = with_unusable([NO_ACTION, UNKNOWN_ACTION])
    async with replayed(tmp_path, None, RECORDING, script=script) as served:
        events = await served.trace(await served.map())

        assert events[-1]["type"] == "completed"
        assert events[-1]["counts"] == RECORDING.counts
        assert len(served.adapter.requests) == len(TURNS) + 2


# --- the toolbox ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (ToolboxUnreachable("overlay_geometry: no connection"), TOOLBOX_UNREACHABLE),
        (ToolboxTimedOut("overlay_geometry: no answer in 30 seconds"), TOOLBOX_UNREACHABLE),
        (InvalidToolboxReply("overlay_geometry: not as the contract says"), UNEXPECTED),
        (ToolboxError("overlay_geometry: could not be used"), UNEXPECTED),
    ],
    ids=["unreachable", "timed-out", "invalid-reply", "other-error"],
)
async def test_the_toolbox_failing_fails_the_trace(
    tmp_path: Path, error: ToolboxError, expected: tuple[str, str]
) -> None:
    step = first_step_calling(RECORDING, "overlay_geometry")
    async with replayed(tmp_path, None, RECORDING) as served:
        map_id = await served.map()
        fake(served).answer_next("overlay_geometry", error)

        events = await served.trace(map_id)

        ending = failed_as(events, expected)
        assert ending["counts"] == committed_before(RECORDING, step)
        assert len(served.adapter.requests) == step + 1
        assert fake(served).calls[-1].tool == "overlay_geometry"
        await nothing_starts_after(served)


async def test_a_toolbox_call_that_outlasts_its_timeout_fails_the_trace(tmp_path: Path) -> None:
    """The fake toolbox takes 60 seconds; the client of the real one gives up at the
    configured timeout, which the fake stands for by raising what the client raises."""
    step = first_step_calling(RECORDING, "detect_segments")
    async with replayed(tmp_path, None, RECORDING) as served:
        map_id = await served.map()
        fake(served).delay_next("detect_segments", served.settings.toolbox_call_timeout_seconds)
        fake(served).answer_next("detect_segments", ToolboxTimedOut("detect_segments"))
        started = await served.start(map_id)
        async with Stream(served.http, started["events_url"]) as stream:
            await until(lambda: fake(served).in_flight == 1)
            events, on_clock, _ = await read_to_end(served, stream, tick=1.0)

        ending = failed_as(events, TOOLBOX_UNREACHABLE)
        assert ending["counts"] == committed_before(RECORDING, step)
        assert on_clock == pytest.approx(served.settings.toolbox_call_timeout_seconds, abs=1.0)
        await nothing_starts_after(served)


# --- an unexpected error ----------------------------------------------------------------------


async def test_an_unexpected_error_fails_the_trace_and_nothing_of_it_is_passed_on(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """An error nobody foresaw, whose message quotes the key and a provider's words."""
    caplog.set_level(logging.DEBUG)

    def script(request: ModelRequest) -> ModelReply:
        step = sum(1 for entry in request.conversation if hasattr(entry, "continuation"))
        if step == STEP:
            raise RuntimeError(QUOTING)
        return TURNS[step]

    async with replayed(tmp_path, None, RECORDING, script=script) as served:
        map_id = await served.map()
        events = await served.trace(map_id)
        export = await served.http.get(f"{API}/maps/{map_id}/export")

        ending = failed_as(events, UNEXPECTED)
        assert ending["counts"] == KEPT
        assert export.status_code == 200
        nothing_secret(served, caplog, events, [export])
        # The log says that it happened and what kind of error it was.
        logged = [r.getMessage() for r in caplog.records if r.name.startswith("tracer")]
        assert any("RuntimeError" in line and "test_failures.py" in line for line in logged)
        await nothing_starts_after(served)


# --- nothing of the provider's text or the key (FR-045) ---------------------------------------


def nothing_secret(
    served: Replayed,
    caplog: pytest.LogCaptureFixture,
    events: list[dict[str, Any]],
    responses: Sequence[httpx.Response],
) -> None:
    """Neither the key nor a word of the provider is in the events, the responses, the log
    or the record."""
    written = {
        "the events": json.dumps(events),
        "the log": caplog.text,
        "the record": "\n".join(
            path.read_text(encoding="utf-8")
            for path in Path(served.settings.records_dir).glob("*.jsonl")
        ),
        **{f"response {n}": r.text + str(r.headers) for n, r in enumerate(responses, start=1)},
    }
    assert written["the record"] != ""
    for where, text in written.items():
        assert FAKE_KEY not in text, f"the key is in {where}"
        assert PROVIDER_WORDS not in text, f"the provider's words are in {where}"


def as_message(answered: ModelTurn) -> Reply:
    """A recorded turn as the provider's Messages API sends it."""
    content = [
        {"type": "tool_use", "id": r.id, "name": r.name, "input": r.arguments}
        for r in answered.tool_requests
    ]
    usage = answered.usage
    return Reply(
        200,
        {
            "id": "msg_recorded",
            "type": "message",
            "role": "assistant",
            "model": RECORDING.provider_model,
            "content": content,
            "stop_reason": "tool_use",
            "stop_sequence": None,
            "usage": {
                "input_tokens": usage.input_tokens,
                "cache_read_input_tokens": usage.cached_input_tokens,
                "cache_creation_input_tokens": usage.cache_write_tokens,
                "output_tokens": usage.output_tokens,
            },
        },
    )


def provider_error(status: int, kind: str) -> Reply:
    """An error of the provider whose message quotes the key."""
    return Reply(status, {"type": "error", "error": {"type": kind, "message": QUOTING}})


REFUSED_ANSWER = Reply(
    200,
    {
        "id": "msg_refused",
        "type": "message",
        "role": "assistant",
        "model": RECORDING.provider_model,
        "content": [{"type": "text", "text": QUOTING}],
        "stop_reason": "refusal",
        "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 5},
    },
)


@pytest.mark.parametrize(
    ("replies", "expected", "calls"),
    [
        ([provider_error(401, "authentication_error")], KEY_NOT_ACCEPTED, 1),
        ([provider_error(400, "invalid_request_error")], PROVIDER_ERROR, 1),
        ([provider_error(500, "api_error")] * 3, PROVIDER_ERROR, 3),
        ([provider_error(529, "overloaded_error")] * 3, PROVIDER_ERROR, 3),
        ([provider_error(429, "rate_limit_error")] * 3, PROVIDER_ERROR, 3),
        ([REFUSED_ANSWER], REFUSAL, 1),
    ],
    ids=["401", "400", "500", "529", "429", "refusal"],
)
async def test_through_the_real_anthropic_adapter_nothing_the_provider_says_is_passed_on(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    replies: list[Reply],
    expected: tuple[str, str],
    calls: int,
) -> None:
    """The recorded trace is played by a local fake of the provider, through the real
    adapter, up to ``STEP``; there the provider answers with errors that quote the key."""
    caplog.set_level(logging.DEBUG)
    recorded = [as_message(answered) for answered in TURNS[:STEP]]
    async with (
        FakeProvider([*recorded, *replies]) as provider,
        replayed(
            tmp_path,
            None,
            RECORDING,
            build=lambda api_key: AnthropicAdapter(api_key, base_url=provider.url),
        ) as served,
    ):
        map_id = await served.map()
        started = await served.start(map_id)
        async with Stream(served.http, started["events_url"]) as stream:
            await until(lambda: len(provider.requests) >= 1)
            # The adapter's calls take real time: the clock is moved slowly beside them,
            # far enough for the pauses between tries and well short of the time limit.
            events, _, _ = await read_to_end(served, stream, tick=0.2, at_most=400.0, breath=0.01)
        export = await served.http.get(f"{API}/maps/{map_id}/export")
        again = await served.http.post(f"{API}/traces/{started['trace_id']}/cancel")

        ending = failed_as(events, expected)
        assert ending["counts"] == KEPT
        assert len(provider.requests) == STEP + calls
        # The key did reach the provider, and the provider's words did come back.
        assert FAKE_KEY in str(provider.requests[-1].headers)
        assert export.status_code == 200
        nothing_secret(served, caplog, events, [export, again])


# --- the same through the real Google adapter (task T041) --------------------------------------


def as_interaction(answered: ModelTurn) -> Reply:
    """A recorded turn as the provider's Interactions API sends it."""
    steps = [
        {"type": "function_call", "id": r.id, "name": r.name, "arguments": r.arguments}
        for r in answered.tool_requests
    ]
    usage = answered.usage
    return Reply(
        200,
        {
            "id": "",
            "object": "interaction",
            "status": "requires_action",
            "model": RECORDING.provider_model,
            "steps": steps,
            "usage": {
                "total_input_tokens": usage.input_tokens + usage.cached_input_tokens,
                "total_cached_tokens": usage.cached_input_tokens,
                "total_output_tokens": usage.output_tokens,
                "total_thought_tokens": 0,
            },
        },
    )


def interactions_error(status: int, code: str) -> Reply:
    """An error of the Interactions API whose message quotes the key."""
    return Reply(status, {"error": {"message": QUOTING, "code": code}})


KEY_INVALID = Reply(
    400,
    json.dumps(
        [
            {
                "error": {
                    "code": 400,
                    "message": QUOTING,
                    "status": "INVALID_ARGUMENT",
                    "details": [{"reason": "API_KEY_INVALID", "domain": "googleapis.com"}],
                }
            }
        ]
    ),
)
"""How that provider answers a key it does not accept: a 400, in a list."""

FAILED_INTERACTION = Reply(
    200,
    {
        "id": "",
        "object": "interaction",
        "status": "failed",
        "steps": [{"type": "model_output", "content": [{"type": "text", "text": QUOTING}]}],
        "errors": [{"code": "some-code", "message": QUOTING}],
        "usage": {"total_input_tokens": 10, "total_output_tokens": 5},
    },
)


@pytest.mark.parametrize(
    ("replies", "expected", "calls"),
    [
        ([KEY_INVALID], KEY_NOT_ACCEPTED, 1),
        ([interactions_error(403, "permission_denied")], KEY_NOT_ACCEPTED, 1),
        ([interactions_error(400, "invalid_request")], PROVIDER_ERROR, 1),
        ([interactions_error(500, "internal")] * 3, PROVIDER_ERROR, 3),
        ([interactions_error(503, "service_unavailable")] * 3, PROVIDER_ERROR, 3),
        ([interactions_error(429, "too_many_requests")] * 3, PROVIDER_ERROR, 3),
        ([FAILED_INTERACTION] * 3, PROVIDER_ERROR, 3),
    ],
    ids=["key invalid", "403", "400", "500", "503", "429", "failed interaction"],
)
async def test_through_the_real_google_adapter_nothing_the_provider_says_is_passed_on(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    replies: list[Reply],
    expected: tuple[str, str],
    calls: int,
) -> None:
    """As the test above, with the Google adapter in the provider's place. The calls counted
    are the service's own tries: the SDK makes none of its own."""
    caplog.set_level(logging.DEBUG)
    recorded = [as_interaction(answered) for answered in TURNS[:STEP]]
    async with (
        FakeProvider([*recorded, *replies]) as provider,
        replayed(
            tmp_path,
            None,
            RECORDING,
            build=lambda api_key: GoogleAdapter(api_key, base_url=provider.url),
        ) as served,
    ):
        map_id = await served.map()
        started = await served.start(map_id)
        async with Stream(served.http, started["events_url"]) as stream:
            await until(lambda: len(provider.requests) >= 1)
            events, _, _ = await read_to_end(served, stream, tick=0.2, at_most=400.0, breath=0.01)
        export = await served.http.get(f"{API}/maps/{map_id}/export")
        again = await served.http.post(f"{API}/traces/{started['trace_id']}/cancel")

        ending = failed_as(events, expected)
        assert ending["counts"] == KEPT
        assert len(provider.requests) == STEP + calls
        # The key did reach the provider, and the provider's words did come back.
        assert FAKE_KEY in str(provider.requests[-1].headers)
        assert export.status_code == 200
        nothing_secret(served, caplog, events, [export, again])


# --- the same through the real OpenAI adapter (task T040) --------------------------------------


def as_response(answered: ModelTurn) -> Reply:
    """A recorded turn as the provider's Responses API sends it."""
    items = [
        {
            "type": "function_call",
            "id": f"fc_{r.id}",
            "call_id": r.id,
            "name": r.name,
            "arguments": json.dumps(r.arguments),
            "status": "completed",
        }
        for r in answered.tool_requests
    ]
    usage = answered.usage
    return Reply(
        200,
        {
            "id": "resp_1",
            "object": "response",
            "status": "completed",
            "model": RECORDING.provider_model,
            "output": items,
            "usage": {
                "input_tokens": usage.input_tokens + usage.cached_input_tokens,
                "input_tokens_details": {"cached_tokens": usage.cached_input_tokens},
                "output_tokens": usage.output_tokens,
            },
        },
    )


def responses_error(status: int, code: str, kind: str = "invalid_request_error") -> Reply:
    """An error of the Responses API whose message quotes the key."""
    return Reply(status, {"error": {"message": QUOTING, "type": kind, "code": code}})


FAILED_RESPONSE = Reply(
    200,
    {
        "id": "resp_1",
        "object": "response",
        "status": "failed",
        "error": {"code": "server_error", "message": QUOTING},
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": QUOTING}],
            }
        ],
        "usage": {"input_tokens": 10, "output_tokens": 5},
    },
)

DECLINED_ANSWER = Reply(
    200,
    {
        "id": "resp_1",
        "object": "response",
        "status": "completed",
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "refusal", "refusal": QUOTING}],
            }
        ],
        "usage": {"input_tokens": 10, "output_tokens": 5},
    },
)


@pytest.mark.parametrize(
    ("replies", "expected", "calls"),
    [
        ([responses_error(401, "invalid_api_key")], KEY_NOT_ACCEPTED, 1),
        ([responses_error(403, "permission_denied")], KEY_NOT_ACCEPTED, 1),
        ([responses_error(400, "unsupported_value")], PROVIDER_ERROR, 1),
        (
            [responses_error(429, "credit_balance_exhausted", "insufficient_quota")],
            PROVIDER_ERROR,
            1,
        ),
        ([responses_error(400, "content_policy_violation")], REFUSAL, 1),
        ([DECLINED_ANSWER], REFUSAL, 1),
        ([responses_error(500, "server_error")] * 3, PROVIDER_ERROR, 3),
        ([responses_error(429, "rate_limit_exceeded")] * 3, PROVIDER_ERROR, 3),
        ([FAILED_RESPONSE] * 3, PROVIDER_ERROR, 3),
    ],
    ids=[
        "401",
        "403",
        "400",
        "no credit",
        "declined by policy",
        "declined in the answer",
        "500",
        "429",
        "failed response",
    ],
)
async def test_through_the_real_openai_adapter_nothing_the_provider_says_is_passed_on(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    replies: list[Reply],
    expected: tuple[str, str],
    calls: int,
) -> None:
    """As the tests above, with the OpenAI adapter in the provider's place. The calls counted
    are the service's own tries: the SDK makes none of its own."""
    caplog.set_level(logging.DEBUG)
    recorded = [as_response(answered) for answered in TURNS[:STEP]]
    async with (
        FakeProvider([*recorded, *replies]) as provider,
        replayed(
            tmp_path,
            None,
            RECORDING,
            build=lambda api_key: OpenAIAdapter(api_key, base_url=provider.url),
        ) as served,
    ):
        map_id = await served.map()
        started = await served.start(map_id)
        async with Stream(served.http, started["events_url"]) as stream:
            await until(lambda: len(provider.requests) >= 1)
            events, _, _ = await read_to_end(served, stream, tick=0.2, at_most=400.0, breath=0.01)
        export = await served.http.get(f"{API}/maps/{map_id}/export")
        again = await served.http.post(f"{API}/traces/{started['trace_id']}/cancel")

        ending = failed_as(events, expected)
        assert ending["counts"] == KEPT
        assert len(provider.requests) == STEP + calls
        # The key did reach the provider, and the provider's words did come back.
        assert FAKE_KEY in str(provider.requests[-1].headers)
        assert export.status_code == 200
        nothing_secret(served, caplog, events, [export, again])
