"""What a trace keeps of its calls and how it ended (tasks T022, T023; data-model.md
sections 6 and 8).

The agent's nodes add a ``ModelCall`` for every call to the model (a retry and an abandoned
call included), a ``ToolboxAction`` for every toolbox action, and a ``Commit`` for every commit
action. Times are seconds of the injected clock; the record's writer turns them into dates.
An ``Ending`` is how a trace ended and why.

Nothing here holds a key, image data, a provider's words or the model's own values beyond the
identifiers of committed items.
"""

from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Final, Literal

from tracer.team.actor import Actor
from tracer.trace.cost import Usage
from tracer.trace.reasons import Cause

type EndingKind = Literal["completed", "cancelled", "failed", "capped"]
type ModelCallOutcome = Literal[
    "answered", "unusable", "unavailable", "rejected", "refused", "abandoned"
]
type ToolboxOutcome = Literal["succeeded", "failed", "unreachable", "abandoned"]
type CommitKind = Literal["walls", "portals", "lights"]


@dataclass(frozen=True, slots=True)
class Ending:
    """How a trace ended. ``cause`` is set for failed and capped, and only for them."""

    kind: EndingKind
    cause: Cause | None = None
    reader_went_away: bool = False
    """The reader of the stream went away, which stops a trace as a cancel does."""

    def __post_init__(self) -> None:
        needs_cause = self.kind in ("failed", "capped")
        if needs_cause != (self.cause is not None):
            raise ValueError(f"an ending of kind {self.kind} with cause {self.cause}")
        if self.kind == "capped" and self.cause is not Cause.CAP:
            raise ValueError("a capped ending has the cap as its cause")
        if self.kind == "failed" and self.cause is Cause.CAP:
            raise ValueError("the cap is not a failure")
        if self.reader_went_away and self.kind != "cancelled":
            raise ValueError("a reader going away cancels")


COMPLETED = Ending("completed")
CANCELLED = Ending("cancelled")
READER_WENT_AWAY = Ending("cancelled", reader_went_away=True)
CAPPED = Ending("capped", Cause.CAP)


def failed(cause: Cause) -> Ending:
    """The failed ending of this cause."""
    return Ending("failed", cause)


NO_PHASE: Final = 0
"""The ``phase`` of a model call made by a conversation that has no phases. Positions count
from 1, so no phase has it."""


@dataclass(frozen=True, slots=True)
class ModelCall:
    """One call to the model."""

    step: int
    """From 1."""
    phase: int
    """The phase's position, from 1; ``NO_PHASE`` for a call made outside any phase."""
    attempt: int
    """From 1; above 1 for a retry of the same step."""
    started: float
    duration_seconds: float
    outcome: ModelCallOutcome
    usage: Usage
    """All zero for a call that gave no answer."""
    cost: Decimal
    """What this call cost, exact."""
    actor: Actor | None = None
    """Who made the call, for a trace of the team; none for the single agent."""
    unusable_because: str | None = None
    """Why the answer was not acted on, in the backend's own words, when it was unusable and
    the reason was given."""


@dataclass(frozen=True, slots=True)
class ToolboxAction:
    """One toolbox action of the model and what came of it."""

    step: int
    tool: str
    """The action's name, as the model and the feed know it."""
    request_summary: str
    outcome: ToolboxOutcome
    outcome_summary: str
    started: float
    duration_seconds: float
    error_code: str | None = None
    """The tool's own error code when it failed with one."""
    actor: Actor | None = None
    """Who asked for it, for a trace of the team; none for the single agent."""
    handed_over: bool = False
    """The backend made the call itself, to prepare what a conversation of the team is handed
    at its start: no model asked for it and it has no line in the feed."""


@dataclass(frozen=True, slots=True)
class Commit:
    """One commit action: accepted with its items' identifiers, or refused with the reason."""

    step: int
    kind: CommitKind
    accepted: bool
    item_ids: tuple[str, ...] = ()
    refusal: str | None = None


type Kept = ModelCall | ToolboxAction | Commit


@dataclass(slots=True)
class Calls:
    """Every call of one trace: by kind, and in the order they happened."""

    model: list[ModelCall] = field(default_factory=list[ModelCall])
    toolbox: list[ToolboxAction] = field(default_factory=list[ToolboxAction])
    commits: list[Commit] = field(default_factory=list[Commit])
    _order: list[tuple[Literal["model", "toolbox", "commit"], int]] = field(
        default_factory=list[tuple[Literal["model", "toolbox", "commit"], int]]
    )
    """Each call added, as its kind and its place in that kind's list."""

    def add(self, call: Kept) -> None:
        """Keep a call, after every call kept before it."""
        if isinstance(call, ModelCall):
            self._order.append(("model", len(self.model)))
            self.model.append(call)
        elif isinstance(call, ToolboxAction):
            self._order.append(("toolbox", len(self.toolbox)))
            self.toolbox.append(call)
        else:
            self._order.append(("commit", len(self.commits)))
            self.commits.append(call)

    @property
    def in_order(self) -> list[Kept]:
        """Every call, in the order they were added: the order they happened in."""
        lists: dict[str, list[ModelCall] | list[ToolboxAction] | list[Commit]] = {
            "model": self.model,
            "toolbox": self.toolbox,
            "commit": self.commits,
        }
        return [lists[kind][place] for kind, place in self._order]

    def last_answer_was_unusable(self, because: str | None = None) -> None:
        """The last model call answered, and its answer failed the check of its shape.
        ``because`` says why, for the record."""
        last = self.model[-1]
        if last.outcome != "answered":
            raise ValueError(f"the last model call was {last.outcome}, not answered")
        self.model[-1] = replace(last, outcome="unusable", unusable_because=because)
