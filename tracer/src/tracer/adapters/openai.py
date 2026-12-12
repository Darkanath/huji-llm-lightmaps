"""The OpenAI adapter (task T040; research R3, R4; data-model.md section 4).

One call to the Responses API per ``call``, not streamed, not stored (``store`` false), with
the request's timeout. What is said here of the provider was seen in the live calls of
2026-12-12 unless it is marked as read only (``tracer/MODELS.md``; research R15).

**What is sent.** The system prompt as ``instructions`` and the tools as functions, the same
on every call of a trace; ``tool_choice`` ``auto``. The effort is the request's, as
``reasoning.effort``; a summary of the reasoning is asked for (``summary`` ``auto``) only when
the request asks for reasoning. Since nothing is stored at the provider, its reasoning items
are asked for encrypted (``include``), which is the form that can be sent back. Nothing is
said about caching: the provider caches a repeated prefix by itself and reports what it read
from the cache and what it wrote to it.

**Strict tools.** The provider refuses the thirteen tools as strict: a strict schema must
require every property it declares, and the tools have optional ones. So the tools that are
strict are the five that write the result or end work, ``STRICT_TOOLS``, whose schemas the
provider accepts as they are defined; the others are sent as not strict. The service checks
every answer itself (``tracer.agent.actions``), so nothing rests on the provider's check.

**The conversation** is a list of items, rendered the same way every time, so that what was
sent before is sent again byte for byte. User entries that follow each other are one user
message; within an entry the pictures come before the text. A picture is sent with the detail
``original``: the service has already bounded its size, and with ``high`` the provider makes
a large picture smaller, which would move what the model reads off the grid. An answer goes
back as its continuation: the provider's own output items, reasoning items included, exactly
as they came. They are taken from the body of the response, not from the SDK's objects, so
that an item of a kind this SDK does not know goes back unchanged too. Each tool result is a
``function_call_output`` item with the request's ``call_id``, pictures before text. The
provider has no mark for a result that failed; the result's text says so.

**What comes back.** ``function_call`` items are the requests, known by their ``call_id``,
with their arguments as JSON in text. ``message`` items hold the visible text; ``reasoning``
items hold the summary when one was asked for. The usage counts what was read from the cache
and what was written to it inside its input total, and the reasoning inside its output
total: the first two are subtracted, the last is left where it is. When the answer was cut
short (status ``incomplete``, reason ``max_output_tokens``) the request that was being
written has the status ``incomplete`` itself: it is left out of the requests and of the
continuation alike, and what stood before it may go back, a reasoning item included.

**A refusal** is a turn with its usage, never an error, in two cases, both read only: the
answer was stopped by the provider's filter (``incomplete``, reason ``content_filter``), or
the model declined in a ``refusal`` part and asked for no action. A request the provider
answers with the error code ``content_policy_violation`` is a failure classed as refused.

**Never tried again.** The client is built with ``max_retries=0``; retries are counted by the
caller.

**Failures** are raised as ``ProviderFailure`` ``from None``, with nothing of the provider's
message, which may quote the key. Two fixed words of the provider's contract are the one
thing read from an error's body: the code above, and the type ``insufficient_quota``, which
comes with the status of a rate limit but is not cured by waiting (an account without
credit), so it is ``rejected`` and not tried again. A response that ended in any other status
than ``completed`` or ``incomplete`` did not run to an answer and is ``unavailable``.

**Abandoning.** ``call`` awaits the SDK's call directly: cancelling the task that awaits it
raises at once and closes the connection, and the adapter starts no task of its own.
"""

import base64
import json
from collections.abc import Mapping, Sequence
from typing import Any, Final, cast

import openai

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
_UNAVAILABLE_STATUSES: Final = frozenset({409, 429})
"""Below 500, the statuses that may pass if the same call is made again."""
_NO_CREDIT: Final = "insufficient_quota"
"""The error type of an account that may not spend: not cured by waiting."""
_DECLINED: Final = "content_policy_violation"
"""The error code of a request the provider declines by its policy (read only)."""

STRICT_TOOLS: Final = frozenset(
    {"commit_walls", "commit_portals", "commit_lights", "end_phase", "finish"}
)
"""The tools sent as strict: those that write the result or end work (module docstring)."""

_CUT_SHORT: Final = "max_output_tokens"
_FILTERED: Final = "content_filter"
_PICTURE_DETAIL: Final = "original"


class _Unreadable(Exception):
    """The body of an answer is not a response this adapter can read."""


def _picture(picture: Picture) -> dict[str, Any]:
    data = base64.b64encode(picture.data).decode("ascii")
    return {
        "type": "input_image",
        "image_url": f"data:{picture.media_type};base64,{data}",
        "detail": _PICTURE_DETAIL,
    }


def _pictures_then_text(images: Sequence[Picture], text: str) -> list[dict[str, Any]]:
    parts = [_picture(image) for image in images]
    if text:
        parts.append({"type": "input_text", "text": text})
    return parts


def _items(conversation: Sequence[Entry]) -> list[dict[str, Any]]:
    """The conversation as the provider's input items."""
    items: list[dict[str, Any]] = []
    # The content of the last item, when that item is a user message of this rendering.
    open_message: list[dict[str, Any]] | None = None
    for entry in conversation:
        if isinstance(entry, AssistantEntry):
            answer = entry.continuation
            if isinstance(answer, list | tuple) and answer:
                items.extend(cast(Sequence[dict[str, Any]], answer))
                open_message = None
        elif isinstance(entry, ToolResultEntry):
            items.append(
                {
                    "type": "function_call_output",
                    "call_id": entry.request_id,
                    "output": _pictures_then_text(entry.images, entry.text),
                }
            )
            open_message = None
        else:
            if open_message is None:
                open_message = []
                items.append({"role": "user", "content": open_message})
            open_message.extend(_pictures_then_text(entry.images, entry.text))
    return items


def _tool(definition: ToolDefinition) -> dict[str, Any]:
    return {
        "type": "function",
        "name": definition.name,
        "description": definition.description,
        "parameters": definition.schema,
        "strict": definition.name in STRICT_TOOLS,
    }


def _count(usage: Mapping[str, Any], name: str) -> int:
    count = usage.get(name)
    if count is None:
        return 0
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        raise _Unreadable(name)
    return count


def _usage(counts: Mapping[str, Any]) -> Usage:
    details = counts.get("input_tokens_details")
    inside: Mapping[str, Any] = (
        cast(Mapping[str, Any], details) if isinstance(details, Mapping) else {}
    )
    total_input = _count(counts, "input_tokens")
    cached = _count(inside, "cached_tokens")
    written = _count(inside, "cache_write_tokens")
    if cached + written > total_input:
        raise _Unreadable("input_tokens_details")
    return Usage(
        input_tokens=total_input - cached - written,
        cached_input_tokens=cached,
        cache_write_tokens=written,
        output_tokens=_count(counts, "output_tokens"),
    )


def _parts(item: Mapping[str, Any], name: str) -> list[Mapping[str, Any]]:
    """The parts of an item's ``content`` or ``summary`` that are objects."""
    listed = item.get(name)
    if not isinstance(listed, list):
        return []
    return [
        cast(Mapping[str, Any], part)
        for part in cast(list[Any], listed)
        if isinstance(part, Mapping)
    ]


def _texts(parts: Sequence[Mapping[str, Any]], kind: str) -> list[str]:
    return [
        part["text"] for part in parts if part.get("type") == kind and isinstance(part["text"], str)
    ]


def _request(item: Mapping[str, Any]) -> ToolRequest | None:
    """The request of a ``function_call`` item, or None when the item cannot be read."""
    call_id, name, text = item.get("call_id"), item.get("name"), item.get("arguments")
    if not (isinstance(call_id, str) and call_id and isinstance(name, str)):
        return None
    if not isinstance(text, str):
        return None
    try:
        arguments = json.loads(text)
    except ValueError:
        return None
    if not isinstance(arguments, dict):
        return None
    return ToolRequest(call_id, name, cast(dict[str, Any], arguments))


def _turn(body: object, *, reasoning_asked: bool) -> ModelTurn:
    """The provider's response as a turn. Raises ``_Unreadable`` when it is not one."""
    if not isinstance(body, Mapping):
        raise _Unreadable("body")
    answer = cast(Mapping[str, Any], body)
    status = answer.get("status")
    output = answer.get("output")
    usage = answer.get("usage")
    if not isinstance(output, list) or not isinstance(usage, Mapping):
        raise _Unreadable("output or usage")
    listed = cast(list[Any], output)
    if not all(isinstance(item, Mapping) for item in listed):
        raise _Unreadable("an item")
    items = cast(list[Mapping[str, Any]], listed)
    used = _usage(cast(Mapping[str, Any], usage))

    cut_short = False
    if status == "incomplete":
        details = answer.get("incomplete_details")
        reason = (
            cast(Mapping[str, Any], details).get("reason") if isinstance(details, Mapping) else None
        )
        if reason == _FILTERED:
            return ModelTurn((), "", None, "refused", used, [])
        if reason != _CUT_SHORT:
            raise _Unreadable("incomplete_details")
        cut_short = True
    elif status != "completed":
        raise _Unreadable("status")

    kept: list[Mapping[str, Any]] = []
    requests: list[ToolRequest] = []
    texts: list[str] = []
    summaries: list[str] = []
    declined = False
    for position, item in enumerate(items):
        kind = item.get("type")
        if kind == "function_call":
            request = _request(item)
            being_written = item.get("status") == "incomplete" or (
                request is None and position == len(items) - 1
            )
            if cut_short and being_written:
                continue
            if request is None:
                raise _Unreadable("a tool request")
            requests.append(request)
        elif kind == "message":
            parts = _parts(item, "content")
            texts.extend(_texts(parts, "output_text"))
            declined = declined or any(part.get("type") == "refusal" for part in parts)
        elif kind == "reasoning":
            summaries.extend(_texts(_parts(item, "summary"), "summary_text"))
        kept.append(item)

    if declined and not requests and not cut_short:
        return ModelTurn((), "", None, "refused", used, [])

    stop: Stop = "truncated" if cut_short else "actions" if requests else "end"
    summary = "\n".join(part for part in summaries if part.strip())
    return ModelTurn(
        tool_requests=tuple(requests),
        text="\n".join(texts),
        reasoning=summary if reasoning_asked and summary else None,
        stop=stop,
        usage=used,
        continuation=cast(Json, kept),
    )


def _word(body: object, name: str) -> object:
    """A field of an error's body, whether or not the body is still wrapped in ``error``."""
    if not isinstance(body, Mapping):
        return None
    fields = cast(Mapping[str, object], body)
    inner = fields.get("error")
    if isinstance(inner, Mapping):
        fields = cast(Mapping[str, object], inner)
    return fields.get(name)


def _failure(error: openai.OpenAIError) -> ProviderFailure:
    """The failure for whatever the SDK raised; nothing of the error's text is kept."""
    if isinstance(error, openai.APITimeoutError):
        return ProviderFailure("unavailable", timed_out=True)
    if isinstance(error, openai.APIStatusError):
        status = error.status_code
        if status in _TIMED_OUT_STATUSES:
            return ProviderFailure("unavailable", timed_out=True)
        if status in _KEY_STATUSES:
            return ProviderFailure("rejected", key_not_accepted=True)
        if _word(error.body, "code") == _DECLINED:
            return ProviderFailure("refused")
        if _word(error.body, "type") == _NO_CREDIT:
            return ProviderFailure("rejected")
        if status >= 500 or status in _UNAVAILABLE_STATUSES:
            return ProviderFailure("unavailable")
        return ProviderFailure("rejected")
    # No connection, an answer that could not be read, or anything else of the SDK's: the
    # same call may succeed if made again.
    return ProviderFailure("unavailable")


class OpenAIAdapter:
    """OpenAI behind ``tracer.adapters.base.ModelAdapter``. It holds the key in its client
    and nowhere else."""

    __slots__ = ("_client", "_closed")

    def __init__(self, api_key: str, *, base_url: str | None = None) -> None:
        self._client = openai.AsyncOpenAI(api_key=api_key, base_url=base_url, max_retries=0)
        self._closed = False

    def __repr__(self) -> str:
        return "OpenAIAdapter()"

    async def call(self, request: ModelRequest) -> ModelTurn:
        """Make one call. See ``ModelAdapter.call``."""
        if self._closed:
            raise RuntimeError("the adapter is closed")
        reasoning: dict[str, str] = {"effort": request.effort}
        if request.reasoning:
            reasoning["summary"] = "auto"
        failure: ProviderFailure
        try:
            response = await self._client.responses.with_raw_response.create(
                model=request.provider_model,
                instructions=request.system,
                input=cast(Any, _items(request.conversation)),
                tools=cast(Any, [_tool(definition) for definition in request.tools]),
                tool_choice="auto",
                reasoning=cast(Any, reasoning),
                include=["reasoning.encrypted_content"],
                max_output_tokens=request.max_output_tokens,
                store=False,
                timeout=request.timeout_seconds,
            )
            return _turn(json.loads(response.text), reasoning_asked=request.reasoning)
        except openai.OpenAIError as error:
            failure = _failure(error)
        except (_Unreadable, ValueError):
            # ValueError: a body that is not JSON.
            failure = ProviderFailure("unavailable")
        raise failure from None

    async def aclose(self) -> None:
        """Close the client's connections. See ``ModelAdapter.aclose``."""
        if not self._closed:
            self._closed = True
            await self._client.close()
