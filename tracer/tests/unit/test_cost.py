"""The cost of a trace: four disjoint counts priced in Decimal (task T014; FR-046, FR-066, SC-011).

Prices are per million tokens. Every expected number is worked out by hand in a comment.
"""

import json
from decimal import Decimal

import pytest

from tracer.config import Prices
from tracer.contract.models import Money
from tracer.trace.cost import CostMeter, Usage, contract_amount, price

D = Decimal
# One price per count, all different, so that a count priced at the wrong price shows.
PRICES = Prices(input=D("3"), cached_input=D("0.30"), cache_write=D("3.75"), output=D("15"))


def test_input_alone() -> None:
    # 1_000_000 * 3 / 1_000_000 = 3
    assert price(Usage(1_000_000, 0, 0, 0), PRICES) == D("3")


def test_cached_input_alone() -> None:
    # 2_000_000 * 0.30 / 1_000_000 = 0.60
    assert price(Usage(0, 2_000_000, 0, 0), PRICES) == D("0.60")


def test_cache_write_alone() -> None:
    # 400_000 * 3.75 / 1_000_000 = 1.5
    assert price(Usage(0, 0, 400_000, 0), PRICES) == D("1.5")


def test_output_alone() -> None:
    # 100_000 * 15 / 1_000_000 = 1.5
    assert price(Usage(0, 0, 0, 100_000), PRICES) == D("1.5")


def test_mixed() -> None:
    # 12_345 * 3 = 37_035; 6_789 * 0.30 = 2_036.7; 1_000 * 3.75 = 3_750; 321 * 15 = 4_815
    # sum = 47_636.7; / 1_000_000 = 0.0476367
    assert price(Usage(12_345, 6_789, 1_000, 321), PRICES) == D("0.0476367")


def test_zero_usage_is_zero() -> None:
    assert price(Usage(0, 0, 0, 0), PRICES) == D("0")


def test_huge_counts_are_exact() -> None:
    # 10**15 * 3 / 10**6 = 3 * 10**9 and 10**15 * 15 / 10**6 = 15 * 10**9; sum = 18_000_000_000
    assert price(Usage(10**15, 0, 0, 10**15), PRICES) == D("18000000000")


def test_a_price_with_many_places_is_not_cut() -> None:
    # 1 token * 0.0000001 per million / 10**6 = 1E-13, kept whole by the running total
    prices = Prices(D("0.0000001"), D("0"), D("0"), D("0"))
    assert price(Usage(1, 0, 0, 0), prices) == D("1E-13")


def test_add_returns_the_calls_cost_and_sums() -> None:
    meter = CostMeter()
    # call 1: 1_000_000 * 3 / 10**6 = 3; call 2: 100_000 * 15 / 10**6 = 1.5
    assert meter.add(Usage(1_000_000, 0, 0, 0), PRICES) == D("3")
    assert meter.add(Usage(0, 0, 0, 100_000), PRICES) == D("1.5")
    assert meter.total == D("4.5")


def test_new_meter_is_zero() -> None:
    meter = CostMeter()
    assert meter.total == D("0")
    assert meter.reported() == D("0.000000")


def test_tiny_calls_accumulate_unrounded() -> None:
    cheap = Prices(D("0.10"), D("0"), D("0"), D("0"))
    meter = CostMeter()
    # 1 token at 0.10 per million = 0.0000001, which rounds to 0.000000 alone
    first = meter.add(Usage(1, 0, 0, 0), cheap)
    assert first == D("0.0000001")
    assert meter.reported() == D("0.000000")
    # ten of them = 0.000001 exactly (a total rounded after each call would stay at 0)
    for _ in range(9):
        meter.add(Usage(1, 0, 0, 0), cheap)
    assert meter.total == D("0.000001")
    assert meter.reported() == D("0.000001")


def test_reported_has_six_places() -> None:
    meter = CostMeter()
    meter.add(Usage(1_000_000, 0, 0, 0), PRICES)
    assert str(meter.reported()) == "3.000000"


def test_rounding_is_half_up_at_the_sixth_place() -> None:
    cheap = Prices(D("0.5"), D("0"), D("0"), D("0"))
    meter = CostMeter()
    # 1 token at 0.5 per million = 0.0000005: exactly half of the sixth place, goes up
    meter.add(Usage(1, 0, 0, 0), cheap)
    assert meter.reported() == D("0.000001")
    # 5 tokens = 0.0000025 goes up to 0.000003 (half-even would give 0.000002)
    five = CostMeter()
    five.add(Usage(5, 0, 0, 0), cheap)
    assert five.reported() == D("0.000003")


def test_just_below_half_rounds_down() -> None:
    prices = Prices(D("0.4999"), D("0"), D("0"), D("0"))
    meter = CostMeter()
    # 1 token * 0.4999 / 10**6 = 0.0000004999 -> 0.000000
    meter.add(Usage(1, 0, 0, 0), prices)
    assert meter.reported() == D("0.000000")


def test_many_calls_sum_exactly() -> None:
    prices = Prices(D("0.1"), D("0"), D("0"), D("0.2"))
    meter = CostMeter()
    # 1_000_000 input at 0.1 = 0.1 and 1_000_000 output at 0.2 = 0.2: 0.1 + 0.2 = 0.3 exactly
    meter.add(Usage(1_000_000, 0, 0, 1_000_000), prices)
    assert meter.total == D("0.3")
    # a thousand calls of 0.1 each: 100 exactly
    other = CostMeter()
    for _ in range(1000):
        other.add(Usage(1_000_000, 0, 0, 0), prices)
    assert other.total == D("100")


def test_cap_below_at_and_above() -> None:
    meter = CostMeter()
    meter.add(Usage(1_000_000, 0, 0, 0), PRICES)  # total 3
    assert not meter.reached(D("3.000001"))
    assert meter.reached(D("3"))
    assert meter.reached(D("2.999999"))


def test_cap_compares_the_unrounded_total() -> None:
    cheap = Prices(D("0.4"), D("0"), D("0"), D("0"))
    meter = CostMeter()
    # 1 token = 0.0000004: reports 0.000000, but is above a cap of 0.0000003
    meter.add(Usage(1, 0, 0, 0), cheap)
    assert meter.reported() == D("0.000000")
    assert meter.reached(D("0.0000003"))
    assert not meter.reached(D("0.0000005"))


def test_a_zero_cap_is_reached_at_once() -> None:
    assert CostMeter().reached(D("0"))


@pytest.mark.parametrize(
    "counts",
    [(-1, 0, 0, 0), (0, -1, 0, 0), (0, 0, -1, 0), (0, 0, 0, -1)],
)
def test_negative_count_is_refused(counts: tuple[int, int, int, int]) -> None:
    with pytest.raises(ValueError, match="negative"):
        Usage(*counts)


@pytest.mark.parametrize("position", [0, 1, 2, 3])
def test_bool_count_is_refused(position: int) -> None:
    counts: list[object] = [0, 0, 0, 0]
    counts[position] = True
    with pytest.raises(TypeError, match="bool"):
        Usage(*counts)  # type: ignore[arg-type]


@pytest.mark.parametrize("bad", [1.5, "3", None])
def test_non_int_count_is_refused(bad: object) -> None:
    with pytest.raises(TypeError, match="int"):
        Usage(bad, 0, 0, 0)  # type: ignore[arg-type]


def test_a_meter_is_not_changed_by_a_refused_usage() -> None:
    meter = CostMeter()
    meter.add(Usage(1_000_000, 0, 0, 0), PRICES)
    with pytest.raises(ValueError, match="negative"):
        meter.add(Usage(-1, 0, 0, 0), PRICES)
    assert meter.total == D("3")


def test_contract_amount_is_money_of_the_reported_total() -> None:
    meter = CostMeter()
    # 12_345 * 3 / 10**6 = 0.037035
    meter.add(Usage(12_345, 0, 0, 0), PRICES)
    money = contract_amount(meter.total, "USD")
    assert isinstance(money, Money)
    assert money.currency == "USD"
    assert D(str(money.amount)) == D("0.037035")


def test_contract_amount_rounds_half_up_and_writes_without_drift() -> None:
    # 0.0000005 -> 0.000001; the JSON text carries the decimal digits, not a float's tail
    money = contract_amount(D("0.0000005"), "EUR")
    assert json.loads(money.model_dump_json()) == {"amount": 0.000001, "currency": "EUR"}
    assert D(str(money.amount)) == D("0.000001")
    # 0.1 + 0.2 of the price sums is 0.3 (a float sum would be 0.30000000000000004)
    assert contract_amount(D("0.1") + D("0.2"), "USD").amount == 0.3


def test_contract_amount_of_zero() -> None:
    assert contract_amount(D("0"), "USD").amount == 0.0


def test_contract_amount_refuses_a_bad_currency() -> None:
    with pytest.raises(ValueError, match="currency"):
        contract_amount(D("1"), "usd")


def test_contract_amount_refuses_a_negative_total() -> None:
    with pytest.raises(ValueError, match="negative"):
        contract_amount(D("-1"), "USD")
