"""The cost of a trace, in ``Decimal`` (task T014; data-model.md sections 2 and 4; research R13).

The cost is an estimate: the tokens the provider reported, times the list prices configured
for the model (FR-066, SC-011). A model call's usage is four counts, priced with the model's
four prices (per million tokens) and added to a running total. The total is never rounded
while it runs: a call that costs less than the sixth place still counts toward the budget
cap, which stops a trace on this estimate. Only what is reported is rounded, to
``COST_DECIMAL_PLACES`` places, half up (FR-046).

The functions take the model's ``Prices`` as a parameter, never a currency or a model name.
"""

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, localcontext

from tracer.config import Prices
from tracer.contract.models import Money
from tracer.fixed import COST_DECIMAL_PLACES

_PRECISION = 100
"""Digits of the local context of every calculation: far above any count times any price, so
that no step of the sum is ever rounded by the context."""

_PER = Decimal(1_000_000)
"""The prices are per million tokens."""


@dataclass(frozen=True, slots=True)
class Usage:
    """What one model call used: four DISJOINT counts of tokens.

    ``input_tokens`` EXCLUDES the cached and the cache-write tokens, so each token is counted
    once and priced at one price. A provider that counts cached tokens inside its input total
    has them subtracted by its adapter before a ``Usage`` is built. A count is a
    non-negative ``int`` (a ``bool`` is refused).
    """

    input_tokens: int
    cached_input_tokens: int
    cache_write_tokens: int
    output_tokens: int

    def __post_init__(self) -> None:
        for name in ("input_tokens", "cached_input_tokens", "cache_write_tokens", "output_tokens"):
            count: object = getattr(self, name)
            if isinstance(count, bool):
                raise TypeError(f"{name} must be an int, not a bool")
            if not isinstance(count, int):
                raise TypeError(f"{name} must be an int, not {type(count).__name__}")
            if count < 0:
                raise ValueError(f"{name} is negative: {count}")


def price(usage: Usage, prices: Prices) -> Decimal:
    """The exact cost of ``usage`` at ``prices``: the sum of count times price, per million."""
    with localcontext() as context:
        context.prec = _PRECISION
        total = (
            usage.input_tokens * prices.input
            + usage.cached_input_tokens * prices.cached_input
            + usage.cache_write_tokens * prices.cache_write
            + usage.output_tokens * prices.output
        )
        return total / _PER


def _round(amount: Decimal) -> Decimal:
    with localcontext() as context:
        context.prec = _PRECISION
        return amount.quantize(Decimal(1).scaleb(-COST_DECIMAL_PLACES), rounding=ROUND_HALF_UP)


@dataclass(slots=True)
class CostMeter:
    """The running cost of one trace: unrounded, compared with the cap unrounded."""

    total: Decimal = field(default_factory=lambda: Decimal(0))
    """The exact sum of every call so far, never rounded."""

    def add(self, usage: Usage, prices: Prices) -> Decimal:
        """Add a call and return what that call cost (exact)."""
        cost = price(usage, prices)
        with localcontext() as context:
            context.prec = _PRECISION
            self.total = self.total + cost
        return cost

    def reported(self) -> Decimal:
        """The total as reported: ``COST_DECIMAL_PLACES`` places, rounded half up."""
        return _round(self.total)

    def reached(self, budget_cap: Decimal) -> bool:
        """True when the unrounded total is at or above the cap."""
        return self.total >= budget_cap


def contract_amount(total: Decimal, currency: str) -> Money:
    """The contract's ``Money`` for a total: the amount is a JSON number, rounded as reported.

    The contract types ``amount`` as ``number`` (a float in the model). The Decimal is rounded
    to six places first, then converted once: the float nearest to a six-place decimal writes
    back as exactly those digits, so no drift is shown.
    """
    if total < 0:
        raise ValueError(f"the total is negative: {total}")
    return Money(amount=float(_round(total)), currency=currency)
