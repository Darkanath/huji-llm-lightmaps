"""The reasons of a failed or capped trace (task T016; data-model.md section 6, OQ-1), and
the line that says a tile failed (orchestrated trace, T045; spec FR-052).

One fixed sentence per cause, with the configured limit put in where there is one. The
sentences are written here; nothing from a provider, an exception or a key ever enters one, so
``reason_for`` and ``tile_failed`` take no such argument. The kinds are the four the contract
knows.
"""

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Final, Literal

ReasonKind = Literal[
    "provider_error", "provider_unavailable", "invalid_model_output", "internal_error"
]


class Cause(StrEnum):
    """Every cause of a failed or capped ending."""

    PROVIDER_ERROR_AFTER_RETRIES = "provider_error_after_retries"
    KEY_NOT_ACCEPTED = "key_not_accepted"
    REFUSAL = "refusal"
    TIMEOUT_AFTER_RETRIES = "timeout_after_retries"
    OUTPUT_UNUSABLE = "output_unusable"
    STEP_LIMIT = "step_limit"
    MOST_COMMITTED_ITEMS = "most_committed_items"
    TOTAL_TIME_LIMIT = "total_time_limit"
    TOOLBOX_UNREACHABLE = "toolbox_unreachable"
    UNEXPECTED = "unexpected"
    CAP = "cap"


@dataclass(frozen=True)
class Reason:
    """A reason: the contract's ``reason_kind`` (none for the cap) and the sentence."""

    kind: ReasonKind | None
    text: str


CAUSES_WITH_LIMIT: Final[frozenset[Cause]] = frozenset(
    {Cause.STEP_LIMIT, Cause.MOST_COMMITTED_ITEMS, Cause.TOTAL_TIME_LIMIT, Cause.CAP}
)

_TABLE: Final[dict[Cause, tuple[ReasonKind | None, str]]] = {
    Cause.PROVIDER_ERROR_AFTER_RETRIES: ("provider_error", "The model provider returned an error."),
    Cause.KEY_NOT_ACCEPTED: ("provider_error", "The model provider did not accept the API key."),
    Cause.REFUSAL: ("provider_error", "The model provider declined to process this map."),
    Cause.TIMEOUT_AFTER_RETRIES: (
        "provider_unavailable",
        "The model provider did not answer in time.",
    ),
    Cause.OUTPUT_UNUSABLE: ("invalid_model_output", "The model's output could not be used."),
    Cause.STEP_LIMIT: (
        "invalid_model_output",
        "The trace took more than the {n} steps allowed.",
    ),
    Cause.MOST_COMMITTED_ITEMS: (
        "invalid_model_output",
        "The trace placed the most items allowed, {n}.",
    ),
    Cause.TOTAL_TIME_LIMIT: (
        "invalid_model_output",
        "The trace took longer than the {n} allowed.",
    ),
    Cause.TOOLBOX_UNREACHABLE: (
        "internal_error",
        "A part of the application could not be reached.",
    ),
    Cause.UNEXPECTED: ("internal_error", "The trace stopped because of an internal error."),
    Cause.CAP: (None, "The trace reached its budget of {n}."),
}

_MONEY_PLACES: Final[Decimal] = Decimal("0.01")


def _number(value: float) -> str:
    """A whole number without ``.0``; any other as short as it can be written."""
    exact = Decimal(str(value))
    if exact == exact.to_integral_value():
        return str(int(exact))
    return format(exact.normalize(), "f")


def _money(amount: float, currency: str) -> str:
    """An amount of money: two decimal places at least, more when the amount needs them."""
    exact = Decimal(str(amount))
    if exact == exact.quantize(_MONEY_PLACES):
        return f"{exact.quantize(_MONEY_PLACES)} {currency}"
    return f"{format(exact.normalize(), 'f')} {currency}"


def _seconds(value: float) -> str:
    unit = "second" if Decimal(str(value)) == 1 else "seconds"
    return f"{_number(value)} {unit}"


def reason_for(cause: Cause, limit: float | None = None, currency: str | None = None) -> Reason:
    """The reason of a cause, the configured ``limit`` put in where the cause has one.

    A cause with a limit requires it and one without refuses it. ``currency`` goes with the cap
    only (its limit is an amount of money).
    """
    kind, sentence = _TABLE[cause]
    if cause not in CAUSES_WITH_LIMIT:
        if limit is not None or currency is not None:
            raise ValueError(f"{cause.value} takes no limit and no currency")
        return Reason(kind=kind, text=sentence)
    if limit is None:
        raise ValueError(f"{cause.value} needs a limit")
    if cause is Cause.CAP:
        if currency is None:
            raise ValueError("cap needs a currency")
        return Reason(kind=kind, text=sentence.format(n=_money(limit, currency)))
    if currency is not None:
        raise ValueError(f"{cause.value} takes no currency")
    n = _seconds(limit) if cause is Cause.TOTAL_TIME_LIMIT else _number(limit)
    return Reason(kind=kind, text=sentence.format(n=n))


# --- a failed tile (orchestrated trace; spec FR-052) ------------------------------------------

type TileFailure = Literal["out_of_steps", "unusable_output"]
"""The two ways a conversation of a role or of a reviewer fails its tile."""

TILE_FAILURES: Final[dict[TileFailure, str]] = {
    "out_of_steps": "{who} used up its {steps} before its work was done.",
    "unusable_output": "{who} gave output that could not be used.",
}
_TILE_GOES_ON: Final = "{where} is recorded as failed; the trace goes on with what is placed."


def tile_failed(cause: TileFailure, who: str, *, tile: int | None, steps: int | None = None) -> str:
    """The feed's line for a tile that failed: who failed it and how, and which tile.

    ``who`` is the actor as the user is told of it (``tracer.team.actor.by_text``). ``tile``
    is the tile's number, or none when the map is one tile and is named as the map.
    ``steps`` is the conversation's step limit: ``out_of_steps`` requires it and
    ``unusable_output`` refuses it.
    """
    sentence = TILE_FAILURES[cause]
    if cause == "out_of_steps":
        if steps is None:
            raise ValueError("out_of_steps needs the steps the conversation was allowed")
        what = sentence.format(who=who, steps=f"{steps} step" if steps == 1 else f"{steps} steps")
    else:
        if steps is not None:
            raise ValueError("unusable_output takes no steps")
        what = sentence.format(who=who)
    where = "The map" if tile is None else f"Tile {tile}"
    return f"{what} {_TILE_GOES_ON.format(where=where)}"
