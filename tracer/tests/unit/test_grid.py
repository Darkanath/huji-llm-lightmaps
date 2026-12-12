"""The grid rule (task T008; contracts/workspace/v1/README.md, "The grid rule").

Every case of ``contracts/workspace/v1/examples/grid-cases.json`` is run, then each refusal
kind, the order of refusals, the boundaries and the worked examples of the README.
Decision: a ``bool`` is not a whole number of columns, so ``True`` is refused as
``columns_out_of_range`` (it must not pass as one column).
"""

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

from tracer.maps.grid import ConfirmedGrid, GridRefusal, confirm_grid, crop_box

REPOSITORY = Path(__file__).resolve().parents[3]
CASES_FILE = REPOSITORY / "contracts" / "workspace" / "v1" / "examples" / "grid-cases.json"
CASES: list[dict[str, Any]] = json.loads(CASES_FILE.read_text(encoding="utf-8"))["cases"]


def _grid(width: int, height: int, columns: int, max_columns: int = 60) -> ConfirmedGrid:
    return confirm_grid(width, height, columns, max_columns, crop_consent=True)


def _refusal(
    width: int, height: int, columns: int, max_columns: int = 60, *, consent: bool = True
) -> GridRefusal:
    with pytest.raises(GridRefusal) as caught:
        confirm_grid(width, height, columns, max_columns, crop_consent=consent)
    return caught.value


@pytest.mark.parametrize("case", CASES, ids=[f"{i:02d}" for i in range(len(CASES))])
def test_shared_case(case: dict[str, Any]) -> None:
    expected = case["expected"]
    args = (case["width"], case["height"], case["columns"], case["max_columns"])
    if "kind" not in expected:
        grid = confirm_grid(*args, crop_consent=True)
        assert grid.columns == expected["columns"], case["name"]
        assert grid.rows == expected["rows"], case["name"]
        assert grid.cell_size_px == expected["cell_size_px"], case["name"]
        assert grid.crop_right_px == expected["crop_right_px"], case["name"]
        assert grid.crop_bottom_px == expected["crop_bottom_px"], case["name"]
        assert grid.exact == expected["exact"], case["name"]
        return
    with pytest.raises(GridRefusal) as caught:
        confirm_grid(*args, crop_consent=True)
    refusal = caught.value
    assert refusal.kind == expected["kind"], case["name"]
    if expected["kind"] == "crop_too_large":
        assert refusal.nearest_columns == expected["nearest_columns"], case["name"]
    else:
        assert refusal.nearest_columns is None, case["name"]


def test_every_case_has_a_unique_name_and_the_file_is_not_empty() -> None:
    names = [case["name"] for case in CASES]
    assert len(names) == len(set(names)) > 0


def test_columns_out_of_range_below_carries_the_limit() -> None:
    refusal = _refusal(2800, 2100, 0, 60)
    assert refusal.kind == "columns_out_of_range"
    assert refusal.limit_name == "max_columns"
    assert refusal.limit_value == 60


def test_columns_out_of_range_above_carries_the_configured_value() -> None:
    refusal = _refusal(2800, 2100, 41, 40)
    assert (refusal.kind, refusal.limit_name, refusal.limit_value) == (
        "columns_out_of_range",
        "max_columns",
        40,
    )


def test_bool_is_not_a_whole_number_of_columns() -> None:
    refusal = _refusal(2800, 2100, True)
    assert refusal.kind == "columns_out_of_range"


def test_cell_too_small_has_no_limit_and_no_nearest() -> None:
    refusal = _refusal(50, 50, 51)
    assert refusal.kind == "cell_too_small"
    assert refusal.limit_name is None
    assert refusal.limit_value is None
    assert refusal.nearest_columns is None


def test_no_complete_row() -> None:
    refusal = _refusal(100, 9, 10)
    assert refusal.kind == "no_complete_row"
    assert refusal.nearest_columns is None


def test_crop_too_large_carries_nearest_columns() -> None:
    refusal = _refusal(1000, 800, 60)
    assert refusal.kind == "crop_too_large"
    assert refusal.nearest_columns == 58


def test_crop_too_large_with_none_usable_leaves_nearest_out() -> None:
    refusal = _refusal(7, 1, 4, 5)
    assert refusal.kind == "crop_too_large"
    assert refusal.nearest_columns is None


def test_crop_exactly_one_cell_is_refused() -> None:
    refusal = _refusal(55, 40, 10)
    assert refusal.kind == "crop_too_large"
    assert refusal.nearest_columns == 9


def test_crop_one_pixel_below_a_cell_is_usable() -> None:
    grid = _grid(54, 40, 10)
    assert (grid.cell_size_px, grid.crop_right_px) == (5, 4)


def test_crop_consent_required_when_a_crop_remains() -> None:
    refusal = _refusal(2000, 1500, 30, consent=False)
    assert refusal.kind == "crop_consent_required"
    assert refusal.nearest_columns is None


def test_crop_consent_required_for_a_bottom_crop_alone() -> None:
    refusal = _refusal(100, 19, 10, consent=False)
    assert refusal.kind == "crop_consent_required"


def test_no_consent_needed_when_nothing_is_cropped() -> None:
    grid = confirm_grid(2800, 2100, 40, 60, crop_consent=False)
    assert grid.exact is True


def test_consent_given_without_a_crop_is_harmless() -> None:
    assert _grid(2800, 2100, 40).crop_right_px == 0


def test_crop_too_large_comes_before_consent() -> None:
    assert _refusal(1000, 800, 60, consent=False).kind == "crop_too_large"


def test_no_complete_row_comes_before_crop_too_large() -> None:
    assert _refusal(100, 6, 13).kind == "no_complete_row"


def test_cell_too_small_comes_before_no_complete_row() -> None:
    assert _refusal(1, 0, 2).kind == "cell_too_small"


def test_columns_out_of_range_comes_before_cell_too_small() -> None:
    assert _refusal(50, 50, 61).kind == "columns_out_of_range"


def test_columns_out_of_range_when_max_columns_is_below_one() -> None:
    assert _refusal(100, 100, 1, 0).kind == "columns_out_of_range"


def test_one_column_and_max_columns_boundaries() -> None:
    assert _grid(500, 700, 1).rows == 1
    assert _grid(6000, 3000, 60).cell_size_px == 100


def test_worked_examples_of_the_readme() -> None:
    first = _grid(2800, 2100, 40)
    assert (first.cell_size_px, first.rows, first.crop_right_px, first.crop_bottom_px) == (
        70,
        30,
        0,
        0,
    )
    second = _grid(2000, 1500, 30)
    assert (second.cell_size_px, second.rows, second.crop_right_px, second.crop_bottom_px) == (
        66,
        22,
        20,
        48,
    )
    third = _refusal(1000, 800, 60)
    assert (third.kind, third.nearest_columns) == ("crop_too_large", 58)


def test_two_equally_near_columns_give_the_smaller() -> None:
    assert _refusal(101, 101, 29).nearest_columns == 25


def test_nearest_stays_within_max_columns() -> None:
    assert _refusal(101, 101, 42, 45).nearest_columns == 33


def test_crop_box_is_the_cells_from_the_top_left() -> None:
    assert crop_box(_grid(2000, 1500, 30)) == (0, 0, 1980, 1452)


def test_result_is_frozen() -> None:
    grid = _grid(2800, 2100, 40)
    with pytest.raises(dataclasses.FrozenInstanceError):
        grid.columns = 1  # type: ignore[misc]


def test_refusal_is_an_exception_carrying_its_kind_in_its_text() -> None:
    assert "crop_too_large" in str(_refusal(1000, 800, 60))
