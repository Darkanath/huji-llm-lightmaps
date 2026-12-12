"""The Google adapter (task T041; research R3, R4; data-model.md section 4).

One call to the Interactions API per ``call``, not streamed, not stored (``store`` false), with
the request's timeout. What is said here of the provider was seen in the live call of
2026-12-12 unless it is marked as read only (``tracer/MODELS.md``; research R15).

**What is sent.** The system prompt as ``system_instruction`` and the tools as function
declarations with their schemas as defined, the same on every call of a trace; no tool choice,
so the model chooses freely. The effort is the request's, as ``thinking_level``. A summary of
the thoughts is asked for (``thinking_summaries`` ``auto``) only when the request asks for
reasoning; left out, the provider gives none. Nothing is said about caching: the provider
caches a repeated prefix by itself and reports the cached tokens.

**The conversation** is a list of steps, rendered the same way every time, so that what was
sent before is sent again byte for byte. User entries that follow each other are one
``user_input`` step; within an entry the pictures come before the text. An answer goes back as
its continuation: the provider's own steps, thought steps with their signatures included,
exactly as they came. They are taken from the body of the response, not from the SDK's
objects, so that a step of a kind this SDK does not know goes back unchanged too. Each tool
result is a ``function_result`` step with the request's id and name, pictures before text.

**What comes back.** ``function_call`` steps are the requests; ``model_output`` steps hold
the visible text; ``thought`` steps hold the summary when one was asked for. The usage counts
cached tokens inside its input total and thought tokens beside its output total: the first are
subtracted, the second added, since thoughts are billed as output. When the answer was cut
short (status ``incomplete``, or ``requires_continuation``), its last step is the one that was
being written: if that is a request, it is left out of the requests and of the continuation
alike (read only: no cut-short answer has been seen).

**Never tried again, never continued.** The SDK tries a failed call five times and sends a
cut-short one again with a continuation token, both by default. Both are turned off: retries
are counted by the caller, and one ``call`` is one request.

**Failures** are raised as ``ProviderFailure`` ``from None``, with nothing of the provider's
message, which may quote the key. The provider answers a key it does not accept with a 400
whose details give the reason ``API_KEY_INVALID``; that reason, a fixed word of the provider's
contract, is the one thing read from an error's body. An interaction that ended in any other
status than the four above did not run to an answer and is ``unavailable``. **No failure is
classed as refused**: how this API reports a request it declines has not been seen, and its
types name no reason for it (research R15).

**Abandoning.** ``call`` awaits the SDK's call directly: cancelling the task that awaits it
raises at once and closes the connection, and the adapter starts no task of its own.
"""

import base64
from collections.abc import Mapping, Sequence
from typing import Any, Final, cast

from google import genai
from google.genai import (
    _interactions_errors as sdk_errors,  # pyright: ignore[reportPrivateUsage]
)
from google.genai import errors as genai_errors
from google.genai import types as genai_types

from tracer.adapters.base import (
    AssistantEntry,
    Entry,
    Json,
    ModelRequest,
    ModelTurn,
    Picture,
    ProviderFailure,
    Stop,
    ToolResultEntry,
)
from tracer.agent.actions import ToolDefinition, ToolRequest
from tracer.trace.cost import Usage

_TIMED_OUT_STATUSES: Final = frozenset({408, 504})
"""The provider's own way of saying the request took too long."""
_KEY_STATUSES: Final = frozenset({401, 403})
"""The key is missing, wrong, or not allowed what was asked."""
_KEY_REASON: Final = "API_KEY_INVALID"
"""The reason the provider gives, in a 400, for a key it does not accept."""
_UNAVAILABLE_STATUSES: Final = frozenset({409, 429})
"""Below 500, the statuses that may pass if the same call is made again."""

_ANSWERED: Final = frozenset({"completed", "requires_action"})
"""The statuses of an interaction that ran to an answer."""
_CUT_SHORT: Final = frozenset({"incomplete", "requires_continuation"})
"""The statuses of an answer that reached the output limit."""

_SDK_ATTEMPTS: Final = 1
"""How often the SDK may make a call, the first time included: once."""


class _Unreadable(Exception):
    """The body of an answer is not an interaction this adapter can read."""


def _picture(picture: Picture) -> dict[str, Any]:
    return {
        "type": "image",
        "mime_type": picture.media_type,
        "data": base64.b64encode(picture.data).decode("ascii"),
    }


def _pictures_then_text(images: Sequence[Picture], text: str) -> list[dict[str, Any]]:
    blocks = [_picture(image) for image in images]
    if text:
        blocks.append({"type": "text", "text": text})
    return blocks


def _steps(conversation: Sequence[Entry]) -> list[dict[str, Any]]:
    """The conversation as the provider's steps."""
    steps: list[dict[str, Any]] = []
    names: dict[str, str] = {}
    # The content of the last step, when that step is a user entry of this rendering.
    open_input: list[dict[str, Any]] | None = None
    for entry in conversation:
        if isinstance(entry, AssistantEntry):
            names.update({request.id: request.name for request in entry.tool_requests})
            answer = entry.continuation
            if isinstance(answer, list | tuple) and answer:
                steps.extend(cast(Sequence[dict[str, Any]], answer))
                open_input = None
        elif isinstance(entry, ToolResultEntry):
            result: dict[str, Any] = {
                "type": "function_result",
                "call_id": entry.request_id,
                "name": names[entry.request_id],
                "result": _pictures_then_text(entry.images, entry.text),
            }
            if entry.failed:
                result["is_error"] = True
            steps.append(result)
            open_input = None
        else:
            if open_input is None:
                open_input = []
                steps.append({"type": "user_input", "content": open_input})
            open_input.extend(_pictures_then_text(entry.images, entry.text))
    return steps


def _tool(definition: ToolDefinition) -> dict[str, Any]:
    return {
        "type": "function",
        "name": definition.name,
        "description": definition.description,
        "parameters": definition.schema,
    }


def _count(usage: Mapping[str, Any], name: str) -> int:
    count = usage.get(name)
    if count is None:
        return 0
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        raise _Unreadable(name)
    return count


def _usage(counts: Mapping[str, Any]) -> Usage:
    total_input = _count(counts, "total_input_tokens")
    cached = _count(counts, "total_cached_tokens")
    if cached > total_input:
        raise _Unreadable("total_cached_tokens")
    return Usage(
        input_tokens=total_input - cached,
        cached_input_tokens=cached,
        cache_write_tokens=0,
        output_tokens=_count(counts, "total_output_tokens")
        + _count(counts, "total_thought_tokens"),
    )


def _texts(blocks: object) -> list[str]:
    """The text of every text block of a step's content or summary."""
    if not isinstance(blocks, list):
        return []
    return [
        block["text"]
        for block in cast(list[Any], blocks)
        if isinstance(block, Mapping)
        and block.get("type") == "text"  # pyright: ignore[reportUnknownMemberType]
        and isinstance(block.get("text"), str)  # pyright: ignore[reportUnknownMemberType]
    ]


def _turn(body: object, *, reasoning_asked: bool) -> ModelTurn:
    """The provider's interaction as a turn. Raises ``_Unreadable`` when it is not one."""
    if not isinstance(body, Mapping):
        raise _Unreadable("body")
    answer = cast(Mapping[str, Any], body)
    status = answer.get("status")
    listed = answer.get("steps", [])
    usage = answer.get("usage")
    if not isinstance(listed, list) or not isinstance(usage, Mapping):
        raise _Unreadable("steps or usage")
    steps = cast(list[Any], listed)
    if not all(isinstance(step, Mapping) for step in steps):
        raise _Unreadable("a step")
    cut_short = status in _CUT_SHORT
    if not cut_short and status not in _ANSWERED:
        raise _Unreadable("status")
    used = _usage(cast(Mapping[str, Any], usage))

    if cut_short and steps and steps[-1].get("type") == "function_call":
        steps = steps[:-1]

    requests: list[ToolRequest] = []
    texts: list[str] = []
    summaries: list[str] = []
    for step in steps:
        kind = step.get("type")
        if kind == "function_call":
            request_id, name, arguments = step.get("id"), step.get("name"), step.get("arguments")
            if not (
                isinstance(request_id, str)
                and request_id
                and isinstance(name, str)
                and isinstance(arguments, Mapping)
            ):
                raise _Unreadable("a tool request")
            requests.append(ToolRequest(request_id, name, cast(Mapping[str, Any], arguments)))
        elif kind == "model_output":
            texts.extend(_texts(step.get("content")))
        elif kind == "thought":
            summaries.extend(_texts(step.get("summary")))

    stop: Stop = "truncated" if cut_short else "actions" if requests else "end"
    summary = "\n".join(part for part in summaries if part.strip())
    return ModelTurn(
        tool_requests=tuple(requests),
        text="\n".join(texts),
        reasoning=summary if reasoning_asked and summary else None,
        stop=stop,
        usage=used,
        continuation=cast(Json, steps),
    )


def _names_reason(value: object, reason: str) -> bool:
    """Whether an error's body gives ``reason`` as its reason, at any depth."""
    if isinstance(value, Mapping):
        items = cast(Mapping[object, object], value)
        return items.get("reason") == reason or any(
            _names_reason(item, reason) for item in items.values()
        )
    if isinstance(value, list | tuple):
        return any(_names_reason(item, reason) for item in cast(Sequence[object], value))
    return False


def _failure(error: Exception) -> ProviderFailure:
    """The failure for whatever the SDK raised; nothing of the error's text is kept."""
    if isinstance(error, sdk_errors.APITimeoutError):
        return ProviderFailure("unavailable", timed_out=True)
    if isinstance(error, sdk_errors.APIStatusError):
        status = error.status_code
        if status in _TIMED_OUT_STATUSES:
            return ProviderFailure("unavailable", timed_out=True)
        if status in _KEY_STATUSES or _names_reason(error.body, _KEY_REASON):
            return ProviderFailure("rejected", key_not_accepted=True)
        if status is None or status >= 500 or status in _UNAVAILABLE_STATUSES:
            return ProviderFailure("unavailable")
        return ProviderFailure("rejected")
    # No connection, an answer that could not be read, or anything else of the SDK's: the
    # same call may succeed if made again.
    return ProviderFailure("unavailable")


class GoogleAdapter:
    """Google behind ``tracer.adapters.base.ModelAdapter``. It holds the key in its client
    and nowhere else."""

    __slots__ = ("_client", "_closed")

    def __init__(self, api_key: str, *, base_url: str | None = None) -> None:
        self._client = genai.Client(
            api_key=api_key,
            http_options=genai_types.HttpOptions(
                base_url=base_url,
                retry_options=genai_types.HttpRetryOptions(attempts=_SDK_ATTEMPTS),
            ),
        )
        self._closed = False

    def __repr__(self) -> str:
        return "GoogleAdapter()"

    async def call(self, request: ModelRequest) -> ModelTurn:
        """Make one call. See ``ModelAdapter.call``."""
        if self._closed:
            raise RuntimeError("the adapter is closed")
        generation: dict[str, Any] = {
            "thinking_level": request.effort,
            "max_output_tokens": request.max_output_tokens,
        }
        if request.reasoning:
            generation["thinking_summaries"] = "auto"
        # The SDK's own ``create`` is hidden from a type checker; its options are those of
        # its documentation.
        interactions = cast(Any, self._client.aio.interactions)
        failure: ProviderFailure
        try:
            response = await interactions.with_raw_response.create(
                model=request.provider_model,
                system_instruction=request.system,
                input=_steps(request.conversation),
                tools=[_tool(definition) for definition in request.tools],
                generation_config=generation,
                store=False,
                automatic_continuation=False,
                timeout=request.timeout_seconds,
            )
            return _turn(await response.json(), reasoning_asked=request.reasoning)
        except (sdk_errors.GeminiNextGenAPIClientError, genai_errors.APIError) as error:
            failure = _failure(error)
        except (_Unreadable, ValueError):
            # ValueError: a body that is not JSON.
            failure = ProviderFailure("unavailable")
        raise failure from None

    async def aclose(self) -> None:
        """Close the client's connections. See ``ModelAdapter.aclose``."""
        if not self._closed:
            self._closed = True
            await self._client.aio.aclose()
            self._client.close()
