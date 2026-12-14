"""The check of a model's answer, for any list of offered actions (FR-025 of the single-pass
trace; moved here from ``tracer.agent.actions`` by task T019b of the orchestrated trace, so
that a conversation of the team checks its answers the same way).

A shape is a strict pydantic model with a ``name`` that is the action's own; the caller gives
the shapes it offers. Nothing here knows which actions exist.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError


@dataclass(frozen=True)
class ToolRequest:
    """One tool request of the model's answer: its call identifier, name and parsed arguments."""

    id: str
    name: str
    arguments: Mapping[str, Any]  # parsed JSON from the provider: any shape until checked


@dataclass(frozen=True)
class RequestedAction[A]:
    """A checked action and the call identifier its result must answer."""

    id: str
    action: A


@dataclass(frozen=True)
class Usable[A]:
    """An answer that may be acted on: ``actions`` to carry out, ``beyond`` the limit to refuse."""

    actions: tuple[RequestedAction[A], ...]
    beyond: tuple[RequestedAction[A], ...]


@dataclass(frozen=True)
class Reason:
    """What was wrong with one request. ``position`` counts from 1; 0 means the answer itself."""

    position: int
    id: str
    problem: str


@dataclass(frozen=True)
class Unusable:
    """An answer of which no part is acted on, with a reason for each request at fault."""

    reasons: tuple[Reason, ...]


def _problems(error: ValidationError) -> str:
    """What a failed check found, by place and kind. The model's own values are not repeated."""
    found: list[str] = []
    for item in error.errors():
        place = ".".join(str(part) for part in item["loc"] if part != "name") or "arguments"
        kind = item["type"]
        if kind == "missing":
            found.append(f"{place}: is required")
        elif kind == "extra_forbidden":
            found.append(f"{place}: is not allowed here")
        else:
            found.append(f"{place}: {item['msg']}")
    return "; ".join(found)


def _check[A: BaseModel](
    request: ToolRequest, position: int, offered: Mapping[str, type[A]]
) -> RequestedAction[A] | Reason:
    shape = offered.get(request.name)
    if shape is None:
        return Reason(
            position,
            request.id,
            "the action is not offered; the offered actions are " + ", ".join(offered),
        )
    if not isinstance(request.arguments, Mapping):  # pyright: ignore[reportUnnecessaryIsInstance]
        return Reason(position, request.id, f"{request.name}: the arguments must be an object")
    if "name" in request.arguments:
        return Reason(position, request.id, f"{request.name}: name: is not allowed here")
    try:
        action = shape.model_validate({**request.arguments, "name": request.name})
    except ValidationError as error:
        return Reason(position, request.id, f"{request.name}: {_problems(error)}")
    return RequestedAction(request.id, action)


def parse_answer[A: BaseModel](
    tool_requests: Sequence[ToolRequest],
    max_actions_per_step: int,
    offered: Mapping[str, type[A]],
) -> Usable[A] | Unusable:
    """Check every request of an answer; act on none of it unless every request is sound.

    ``offered`` is the shape of each action this conversation may ask for, by name, in the
    order they are listed to the model. An answer is usable when it has at least one request,
    every request names an offered action and every argument set fits that action's shape.
    More requests than ``max_actions_per_step`` is not unusable: the first
    ``max_actions_per_step`` are to be carried out and the rest are reported in ``beyond``
    (each is still checked).
    """
    if max_actions_per_step < 1:
        raise ValueError("max_actions_per_step must be at least 1")
    if not tool_requests:
        return Unusable((Reason(0, "", "the answer holds no action: ask for at least one"),))
    checked = [_check(request, i, offered) for i, request in enumerate(tool_requests, start=1)]
    reasons = tuple(item for item in checked if isinstance(item, Reason))
    if reasons:
        return Unusable(reasons)
    actions = tuple(item for item in checked if isinstance(item, RequestedAction))
    return Usable(actions[:max_actions_per_step], actions[max_actions_per_step:])
