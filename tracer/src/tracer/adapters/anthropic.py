"""The Anthropic adapter (task T030; research R3, R4; data-model.md section 4).

One call to the Messages API per ``call``, not streamed, with the request's timeout.

**What is sent.** The system prompt and the tools as they are, the same on every call of a
trace; ``tool_choice`` ``auto``, since the current models refuse a forced call. Thinking is
adaptive, with a summary asked for only when the request asks for reasoning; the effort is the
request's. The whole request is cached from the top level (``cache_control``), which is why
cached tokens are priced.

**Strict tools.** The provider refuses all thirteen tools as strict: "the compiled grammar is
too large ... reduce the number of strict tools" (read at the live check of T032, 2026-12-12;
six passed, seven did not). So the tools that are strict are the five that write the result
or end work, ``STRICT_TOOLS``: what reaches the map is then always of its shape. Their schemas
pass through the SDK's own ``transform_schema``, which moves the bounds a strict schema may
not hold (``minimum``, ``default`` and the like) into the description, where the model still
reads them. The other tools are sent with their schemas as defined. The service checks every
answer itself (``tracer.agent.actions``) and asks again for one it cannot use, so nothing
rests on the provider's check.

**The conversation** is rendered the same way every time, so that what was sent before is sent
again byte for byte. Entries that the provider reads as the user's (user entries and tool
results) and follow each other become one user turn, in their order; within an entry the
pictures come before the text. An answer goes back as its continuation: the provider's own
content blocks, thinking blocks included, exactly as they came. They are taken from the body
of the response, not from the SDK's objects, so that a block of a kind this SDK does not know
goes back unchanged too.

**What comes back.** ``tool_use`` blocks are the requests. A refusal is a stop reason and
becomes a turn with its usage, never an error. When the output limit cut the answer short, its
last block is the one that was being written: if that is a request, it is left out of the
requests and of the continuation alike.

**Never tried again, never rerouted.** The client is built with ``max_retries=0``; retries are
counted by the caller. No fallback model is named: a refusal is reported, not rerouted.

**Failures** are raised as ``ProviderFailure`` ``from None``, with nothing of the provider's
message, which may quote the key.

**Abandoning.** ``call`` awaits the SDK's call directly: cancelling the task that awaits it
raises at once and closes the connection, and the adapter starts no task of its own.
"""

import base64
from collections.abc import Mapping, Sequence
from typing import Any, Final, cast

import anthropic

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

STRICT_TOOLS: Final = frozenset(
    {"commit_walls", "commit_portals", "commit_lights", "end_phase", "finish"}
)
"""The tools sent as strict: those that write the result or end work (module docstring)."""

_CUT_SHORT: Final = frozenset({"max_tokens", "model_context_window_exceeded"})


class _Unreadable(Exception):
    """The body of an answer is not a message this adapter can read."""


def _picture(picture: Picture) -> dict[str, Any]:
    return {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": picture.media_type,
            "data": base64.b64encode(picture.data).decode("ascii"),
        },
    }


def _pictures_then_text(images: Sequence[Picture], text: str) -> list[dict[str, Any]]:
    blocks = [_picture(image) for image in images]
    if text:
        blocks.append({"type": "text", "text": text})
    return blocks


def _messages(conversation: Sequence[Entry]) -> list[dict[str, Any]]:
    """The conversation as the provider's messages: user and assistant turns in alternation."""
    messages: list[dict[str, Any]] = []

    def user_blocks() -> list[dict[str, Any]]:
        if not messages or messages[-1]["role"] != "user":
            messages.append({"role": "user", "content": []})
        blocks: list[dict[str, Any]] = messages[-1]["content"]
        return blocks

    for entry in conversation:
        if isinstance(entry, AssistantEntry):
            blocks = entry.continuation
            if isinstance(blocks, list | tuple) and blocks:
                messages.append({"role": "assistant", "content": list(blocks)})
        elif isinstance(entry, ToolResultEntry):
            result: dict[str, Any] = {
                "type": "tool_result",
                "tool_use_id": entry.request_id,
                "content": _pictures_then_text(entry.images, entry.text),
            }
            if entry.failed:
                result["is_error"] = True
            user_blocks().append(result)
        else:
            user_blocks().extend(_pictures_then_text(entry.images, entry.text))
    return messages


def _tool(definition: ToolDefinition) -> dict[str, Any]:
    tool: dict[str, Any] = {"name": definition.name, "description": definition.description}
    if definition.name in STRICT_TOOLS:
        tool["input_schema"] = anthropic.transform_schema(definition.schema)
        tool["strict"] = True
    else:
        tool["input_schema"] = definition.schema
    return tool


def _count(usage: Mapping[str, Any], name: str, *, required: bool = False) -> int:
    count = usage.get(name)
    if count is None and not required:
        return 0
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        raise _Unreadable(name)
    return count


def _turn(body: object, *, reasoning_asked: bool) -> ModelTurn:
    """The provider's message as a turn. Raises ``_Unreadable`` when it is not a message."""
    if not isinstance(body, Mapping):
        raise _Unreadable("body")
    message = cast(Mapping[str, Any], body)
    content = message.get("content")
    usage = message.get("usage")
    if not isinstance(content, list) or not isinstance(usage, Mapping):
        raise _Unreadable("content or usage")
    blocks = cast(list[Any], content)
    if not all(isinstance(block, Mapping) for block in blocks):
        raise _Unreadable("a block")
    counts = cast(Mapping[str, Any], usage)
    used = Usage(
        input_tokens=_count(counts, "input_tokens", required=True),
        cached_input_tokens=_count(counts, "cache_read_input_tokens"),
        cache_write_tokens=_count(counts, "cache_creation_input_tokens"),
        output_tokens=_count(counts, "output_tokens", required=True),
    )
    stop_reason = message.get("stop_reason")

    if stop_reason == "refusal":
        return ModelTurn((), "", None, "refused", used, [])

    cut_short = stop_reason in _CUT_SHORT
    if cut_short and blocks and blocks[-1].get("type") == "tool_use":
        blocks = blocks[:-1]

    requests: list[ToolRequest] = []
    texts: list[str] = []
    summaries: list[str] = []
    for block in blocks:
        kind = block.get("type")
        if kind == "tool_use":
            request_id, name, arguments = block.get("id"), block.get("name"), block.get("input")
            if not (
                isinstance(request_id, str)
                and request_id
                and isinstance(name, str)
                and isinstance(arguments, Mapping)
            ):
                raise _Unreadable("a tool request")
            requests.append(ToolRequest(request_id, name, cast(Mapping[str, Any], arguments)))
        elif kind == "text" and isinstance(block.get("text"), str):
            texts.append(block["text"])
        elif kind == "thinking" and isinstance(block.get("thinking"), str):
            summaries.append(block["thinking"])

    stop: Stop = "truncated" if cut_short else "actions" if requests else "end"
    summary = "\n".join(part for part in summaries if part.strip())
    return ModelTurn(
        tool_requests=tuple(requests),
        text="\n".join(texts),
        reasoning=summary if reasoning_asked and summary else None,
        stop=stop,
        usage=used,
        continuation=cast(Json, blocks),
    )


def _failure(error: anthropic.AnthropicError) -> ProviderFailure:
    """The failure for whatever the SDK raised; nothing of the error's text is kept."""
    if isinstance(error, anthropic.APITimeoutError):
        return ProviderFailure("unavailable", timed_out=True)
    if isinstance(error, anthropic.APIStatusError):
        status = error.status_code
        if status in _TIMED_OUT_STATUSES:
            return ProviderFailure("unavailable", timed_out=True)
        if status in _KEY_STATUSES:
            return ProviderFailure("rejected", key_not_accepted=True)
        if status >= 500 or status in _UNAVAILABLE_STATUSES:
            return ProviderFailure("unavailable")
        return ProviderFailure("rejected")
    # No connection, an answer that could not be read, or anything else of the SDK's: the
    # same call may succeed if made again.
    return ProviderFailure("unavailable")


class AnthropicAdapter:
    """Anthropic behind ``tracer.adapters.base.ModelAdapter``. It holds the key in its client
    and nowhere else."""

    __slots__ = ("_client", "_closed")

    def __init__(self, api_key: str, *, base_url: str | None = None) -> None:
        self._client = anthropic.AsyncAnthropic(api_key=api_key, base_url=base_url, max_retries=0)
        self._closed = False

    def __repr__(self) -> str:
        return "AnthropicAdapter()"

    async def call(self, request: ModelRequest) -> ModelTurn:
        """Make one call. See ``ModelAdapter.call``."""
        if self._closed:
            raise RuntimeError("the adapter is closed")
        thinking: dict[str, str] = {"type": "adaptive"}
        if request.reasoning:
            thinking["display"] = "summarized"
        failure: ProviderFailure
        try:
            response = await self._client.messages.with_raw_response.create(
                model=request.provider_model,
                max_tokens=request.max_output_tokens,
                system=request.system,
                messages=cast(Any, _messages(request.conversation)),
                tools=cast(Any, [_tool(definition) for definition in request.tools]),
                tool_choice={"type": "auto"},
                thinking=cast(Any, thinking),
                output_config=cast(Any, {"effort": request.effort}),
                cache_control={"type": "ephemeral"},
                timeout=request.timeout_seconds,
            )
            return _turn(await response.json(), reasoning_asked=request.reasoning)
        except anthropic.AnthropicError as error:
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
