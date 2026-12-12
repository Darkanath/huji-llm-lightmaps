"""The adapter interface: what every provider's adapter is given and gives back (task T017).

Defined by data-model.md section 4 and research R4. One protocol, ``ModelAdapter``, with one
implementation per provider. Nothing outside ``tracer.adapters`` imports a provider's SDK, and
nothing here names a provider.

**The conversation is append-only** (research R4). The agent keeps a list of entries and hands
all of it to the adapter on every call; the system prompt and the tools never change within a
trace. An adapter turns the entries into its provider's own messages, the same way every time,
so that what was sent before is sent again byte for byte.

**The continuation.** With each answer an adapter returns the provider's own items for that
turn (thinking blocks, reasoning items, thought steps) as plain JSON. The agent stores it in an
``AssistantEntry`` and hands it back unchanged; nothing outside the adapter looks inside it. It
is JSON so that a recorded trace can be written to a file and played back, and so that no SDK
object outlives the call that made it.

**Tool requests and their results.** ``ModelTurn.tool_requests`` lists every request the
continuation holds, each with the identifier its provider correlates results by. Every one must
be answered by a ``ToolResultEntry`` before the next call, whether it was carried out or not;
all three providers refuse a conversation in which a request has no result. An adapter never
returns a request it could not hand back: one cut short by the output limit is left out of both
``tool_requests`` and the continuation. ``check_conversation`` holds these rules, and a
``ModelRequest`` cannot be made from a conversation that breaks them.

**Abandoning a call.** ``ModelAdapter.call`` is abandoned by cancelling the task that awaits it
(research R3): the cancellation is raised at once, the connection is closed, and nothing of the
call keeps running. An adapter must not shield the call, swallow ``CancelledError`` or leave a
task of its own behind.

**Failures.** An adapter raises ``ProviderFailure`` and nothing else for anything its provider
did. The failure holds a kind and two facts, never a word of the provider's message, which may
quote the key (FR-045). An adapter raises it ``from None``.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Literal, Protocol, cast, get_args

from tracer.agent.actions import ToolDefinition, ToolRequest
from tracer.trace.cost import Usage

type Json = bool | int | float | str | Sequence[Json] | Mapping[str, Json] | None
"""A JSON value: what a continuation is made of."""

type MediaType = Literal["image/png", "image/jpeg", "image/webp"]
"""The image types the store holds, which are also the types every provider accepts."""

type Stop = Literal["actions", "end", "truncated", "refused"]
"""Why a turn ended: the model asked for actions; it ended its answer without any; its answer
was cut short by the output limit; the provider declined (a refusal reported as an answer, with
its usage, rather than as an error)."""

type FailureKind = Literal["unavailable", "rejected", "refused"]
"""``unavailable``: timeout, connection, rate limit or server error, worth trying again.
``rejected``: the key or the request was not accepted. ``refused``: the provider declined."""

_MEDIA_TYPES: Final[tuple[str, ...]] = get_args(MediaType.__value__)
_STOPS: Final[tuple[str, ...]] = get_args(Stop.__value__)
_FAILURE_KINDS: Final[tuple[str, ...]] = get_args(FailureKind.__value__)


# --- the conversation -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Picture:
    """An image given to the model: its type and its bytes, never a stored file's identifier."""

    media_type: MediaType
    data: bytes

    def __post_init__(self) -> None:
        if self.media_type not in _MEDIA_TYPES:
            raise ValueError(
                f"a picture is one of {', '.join(_MEDIA_TYPES)}, not {self.media_type!r}"
            )
        if not isinstance(self.data, bytes):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise TypeError(f"a picture's data is bytes, not {type(self.data).__name__}")
        if not self.data:
            raise ValueError("a picture's data is empty")


@dataclass(frozen=True, slots=True)
class UserEntry:
    """What the backend says to the model: the first view of the map, a phase's prompt, a
    correction. The pictures come before the text."""

    text: str
    images: tuple[Picture, ...] = ()


@dataclass(frozen=True, slots=True)
class AssistantEntry:
    """One answer of the model: its adapter's continuation and the requests it made."""

    continuation: Json
    tool_requests: tuple[ToolRequest, ...]


@dataclass(frozen=True, slots=True)
class ToolResultEntry:
    """The result of one tool request: its text, any pictures, and whether it failed."""

    request_id: str
    text: str
    images: tuple[Picture, ...] = ()
    failed: bool = False


type Entry = UserEntry | AssistantEntry | ToolResultEntry
"""One entry of the conversation."""


class ConversationError(ValueError):
    """The conversation is one no provider would accept; a fault of the agent, not the model."""


def check_conversation(conversation: Sequence[Entry]) -> None:
    """Refuse a conversation that breaks the rules all three providers share.

    * It begins with a user entry and is not empty.
    * The requests of an answer are answered by the tool results that follow it directly, each
      request exactly once, in any order, before any other entry.
    * A tool result stands nowhere else.
    * Two answers never follow each other: an answer without requests is followed by a user
      entry.
    * It ends with a user entry or a tool result, with every request answered: there is
      something for the model to answer.

    The entry at fault is named by its position, from 1.
    """
    if not conversation:
        raise ConversationError("the conversation is empty")
    if not isinstance(conversation[0], UserEntry):
        raise ConversationError("the conversation must begin with a user entry")
    open_ids: set[str] = set()
    previous: Entry | None = None
    for position, entry in enumerate(conversation, start=1):
        where = f"entry {position}"
        if isinstance(entry, ToolResultEntry):
            if entry.request_id not in open_ids:
                raise ConversationError(
                    f"{where}: the tool result {entry.request_id!r} answers no request "
                    "still open in the answer before it"
                )
            open_ids.remove(entry.request_id)
        else:
            if open_ids:
                raise ConversationError(
                    f"{where}: a request of the answer before it is not answered: "
                    + ", ".join(sorted(open_ids))
                )
            if isinstance(entry, AssistantEntry):
                if isinstance(previous, AssistantEntry):
                    raise ConversationError(f"{where}: two answers follow each other")
                for request in entry.tool_requests:
                    if not request.id:
                        raise ConversationError(f"{where}: a request has no id")
                    if request.id in open_ids:
                        raise ConversationError(
                            f"{where}: the request id {request.id!r} is used twice"
                        )
                    open_ids.add(request.id)
        previous = entry
    if open_ids:
        raise ConversationError(
            f"entry {len(conversation)}: a request of the last answer is not answered: "
            + ", ".join(sorted(open_ids))
        )
    if isinstance(previous, AssistantEntry):
        raise ConversationError("the conversation must end with a user entry or a tool result")


# --- a call -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ModelRequest:
    """One call to a model. Everything an adapter needs besides its key is here."""

    provider_model: str
    """The provider's own identifier of the model."""
    system: str
    """The system prompt, the same for the whole trace."""
    tools: tuple[ToolDefinition, ...]
    """The action definitions, the same for the whole trace: name, description, JSON Schema."""
    conversation: tuple[Entry, ...]
    """Every entry so far, in order."""
    effort: str
    """The model's configured level, passed in the provider's own parameter."""
    reasoning: bool
    """Whether a summary of the model's reasoning is asked for (FR-085)."""
    max_output_tokens: int
    timeout_seconds: float
    """How long the provider may take to answer; past it the call fails as ``unavailable``."""

    def __post_init__(self) -> None:
        if not self.provider_model.strip():
            raise ValueError("provider_model is empty")
        if not self.effort.strip():
            raise ValueError("effort is empty")
        if self.max_output_tokens < 1:
            raise ValueError(f"max_output_tokens must be at least 1, not {self.max_output_tokens}")
        if not (math.isfinite(self.timeout_seconds) and self.timeout_seconds > 0):
            raise ValueError(f"timeout_seconds must be above 0, not {self.timeout_seconds}")
        seen: set[str] = set()
        for tool in self.tools:
            if tool.name in seen:
                raise ValueError(f"the tool {tool.name} is defined twice")
            seen.add(tool.name)
        check_conversation(self.conversation)


def _json_fault(value: object, path: str) -> str | None:
    """Where ``value`` is not JSON, or None when all of it is."""
    if value is None or isinstance(value, bool | int | str):
        return None
    if isinstance(value, float):
        return None if math.isfinite(value) else f"{path} is not a finite number"
    if isinstance(value, Mapping):
        for key, item in cast(Mapping[object, object], value).items():
            if not isinstance(key, str):
                return f"{path} has a key that is not text"
            fault = _json_fault(item, f"{path}.{key}")
            if fault is not None:
                return fault
        return None
    if isinstance(value, list | tuple):
        for index, item in enumerate(cast(Sequence[object], value)):
            fault = _json_fault(item, f"{path}[{index}]")
            if fault is not None:
                return fault
        return None
    return f"{path} is a {type(value).__name__}"


@dataclass(frozen=True, slots=True)
class ModelTurn:
    """One answer of a model, in terms no provider owns."""

    tool_requests: tuple[ToolRequest, ...]
    """Every request of the answer: ``id``, ``name`` and ``arguments`` as a parsed object."""
    text: str
    """Any visible text. It is not what the feed shows (research R4)."""
    reasoning: str | None
    """The summary of the model's reasoning, or None when none was asked for or given."""
    stop: Stop
    usage: Usage
    """Four disjoint counts; an adapter subtracts what its provider counts twice."""
    continuation: Json
    """The provider's own items for this turn, as JSON; stored and handed back unchanged."""

    def __post_init__(self) -> None:
        if self.stop not in _STOPS:
            raise ValueError(f"stop is one of {', '.join(_STOPS)}, not {self.stop!r}")
        seen: set[str] = set()
        for request in self.tool_requests:
            if request.id in seen:
                raise ValueError(f"the request id {request.id!r} is used twice")
            seen.add(request.id)
        fault = _json_fault(self.continuation, "continuation")
        if fault is not None:
            raise TypeError(f"a continuation is JSON, but {fault}")

    def entry(self) -> AssistantEntry:
        """The entry the agent appends for this turn."""
        return AssistantEntry(self.continuation, self.tool_requests)


class ProviderFailure(Exception):
    """A call a provider did not answer with a turn. It carries nothing of the provider's text.

    ``timed_out`` (with ``unavailable``) and ``key_not_accepted`` (with ``rejected``) are the two
    facts beyond the kind that the reasons of data-model.md section 6 tell apart.
    """

    def __init__(
        self, kind: FailureKind, *, timed_out: bool = False, key_not_accepted: bool = False
    ) -> None:
        if kind not in _FAILURE_KINDS:
            raise ValueError(f"a failure is one of {', '.join(_FAILURE_KINDS)}, not {kind!r}")
        if timed_out and kind != "unavailable":
            raise ValueError("timed_out goes with unavailable only")
        if key_not_accepted and kind != "rejected":
            raise ValueError("key_not_accepted goes with rejected only")
        super().__init__(kind)
        self.kind: FailureKind = kind
        self.timed_out = timed_out
        self.key_not_accepted = key_not_accepted

    @property
    def retryable(self) -> bool:
        """True when the same call may succeed if made again."""
        return self.kind == "unavailable"

    def __str__(self) -> str:
        if self.kind == "unavailable":
            return "the provider was unavailable" + (
                ": the call timed out" if self.timed_out else ""
            )
        if self.kind == "rejected":
            detail = ": the key was not accepted" if self.key_not_accepted else ""
            return "the provider rejected the call" + detail
        return "the provider refused the call"


class ModelAdapter(Protocol):
    """One provider behind the interface. An adapter holds its key and its SDK's client."""

    async def call(self, request: ModelRequest) -> ModelTurn:
        """Make one call and return the model's answer.

        Raises ``ProviderFailure`` for whatever the provider did instead of answering, the
        request's timeout included. The adapter never retries: retries are counted in one place,
        by the caller. Cancelling the task that awaits this abandons the call (module docstring).
        """
        ...

    async def aclose(self) -> None:
        """Close the adapter's connections. No call is made afterwards."""
        ...
