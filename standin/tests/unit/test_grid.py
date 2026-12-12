"""The grid rule against the hand-calculated cases shared with the screen.

The cases are those of ``contracts/workspace/v1/examples/grid-cases.json``. Only ``cases``
is run here: ``suggestion_cases`` belong to the screen, the stand-in suggests nothing.

The columns of a grid proposal are not of the contract's rule, only made usable by it: their
values below were worked out by hand.
"""

import json
from pathlib import Path
from typing import Any, cast

import pytest

from standin.grid import GridRefusal, UsableGrid, calculate_grid, proposed_columns

CASES_FILE = (
    Path(__file__).resolve().parents[3]
    / "contracts"
    / "workspace"
    / "v1"
    / "examples"
    / "grid-cases.json"
)


def load_cases() -> list[dict[str, Any]]:
    document = cast(dict[str, Any], json.loads(CASES_FILE.read_text(encoding="utf-8")))
    return cast(list[dict[str, Any]], document["cases"])


def expected_result(expected: dict[str, Any]) -> UsableGrid | GridRefusal:
    if "kind" in expected:
        return GridRefusal(kind=expected["kind"], nearest_columns=expected.get("nearest_columns"))
    return UsableGrid(
        columns=expected["columns"],
        rows=expected["rows"],
        cell_size_px=expected["cell_size_px"],
        crop_right_px=expected["crop_right_px"],
        crop_bottom_px=expected["crop_bottom_px"],
        exact=expected["exact"],
    )


CASES = load_cases()


def test_the_shared_file_holds_cases_with_distinct_names() -> None:
    names = [case["name"] for case in CASES]

    assert names
    assert len(set(names)) == len(names)


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_the_grid_rule_gives_the_hand_calculated_result(case: dict[str, Any]) -> None:
    result = calculate_grid(
        width=case["width"],
        height=case["height"],
        columns=case["columns"],
        max_columns=case["max_columns"],
    )

    assert result == expected_result(case["expected"]), case["how"]


@pytest.mark.parametrize(
    "case",
    [case for case in CASES if case["expected"].get("kind") == "crop_too_large"],
    ids=[case["name"] for case in CASES if case["expected"].get("kind") == "crop_too_large"],
)
def test_a_crop_too_large_case_states_its_nearest_columns(case: dict[str, Any]) -> None:
    # A case that left the field out would compare equal to "none usable" by accident.
    assert "nearest_columns" in case["expected"]


# The columns a proposal aims at


@pytest.mark.parametrize(
    ("width", "height", "cell_px", "max_columns", "columns"),
    [
        pytest.param(2800, 2100, 70, 60, 40, id="2800/70 is 40, an exact fit"),
        pytest.param(1000, 800, 70, 60, 14, id="14.29 rounds to 14: cell 71, crops 6 and 19"),
        pytest.param(1000, 800, 69, 60, 14, id="14.49 rounds down to 14"),
        pytest.param(150, 150, 100, 60, 2, id="1.5 rounds up to 2"),
        pytest.param(250, 250, 100, 60, 3, id="2.5 rounds up to 3, not to the even 2"),
        pytest.param(2800, 2100, 10, 60, 60, id="280 is above the maximum: 60, cell 46"),
        pytest.param(40, 30, 70, 60, 2, id="0.57 rounds to 1, which has no row; 2 has one"),
        pytest.param(40, 30, 500, 60, 2, id="0.08 rounds to 0: from 1, then as above"),
        pytest.param(1000, 800, 17, 60, 58, id="58.8 rounds to 59, crop 56 of cell 16; 58 fits"),
        pytest.param(101, 101, 3, 60, 33, id="33.67 rounds to 34, refused; of 33 and 35, 33"),
        pytest.param(101, 101, 4, 60, 25, id="25.25 rounds to 25: cell 4, crops 1 and 1"),
        pytest.param(50, 30, 1, 60, 50, id="cells of one pixel: 50 columns"),
        pytest.param(1, 1, 70, 60, 1, id="one pixel: one column"),
    ],
)
def test_the_proposed_columns_aim_at_the_cell_size_and_are_usable(
    width: int, height: int, cell_px: int, max_columns: int, columns: int
) -> None:
    proposed = proposed_columns(
        width=width, height=height, cell_px=cell_px, max_columns=max_columns
    )

    assert proposed == columns
    usable = calculate_grid(width=width, height=height, columns=columns, max_columns=max_columns)
    assert isinstance(usable, UsableGrid)


def test_no_columns_are_proposed_when_none_is_usable() -> None:
    # 7 by 1 with at most 5 columns: the case of the shared file with nothing usable.
    for cell_px in (1, 2, 7, 100):
        assert proposed_columns(width=7, height=1, cell_px=cell_px, max_columns=5) is None


def test_the_proposed_columns_are_usable_for_many_sizes() -> None:
    for width in range(1, 140, 7):
        for height in range(1, 140, 11):
            for cell_px in (1, 3, 10, 64, 500):
                for max_columns in (1, 5, 60):
                    proposed = proposed_columns(
                        width=width, height=height, cell_px=cell_px, max_columns=max_columns
                    )
                    if proposed is None:
                        assert not any(
                            isinstance(
                                calculate_grid(
                                    width=width,
                                    height=height,
                                    columns=columns,
                                    max_columns=max_columns,
                                ),
                                UsableGrid,
                            )
                            for columns in range(1, max_columns + 1)
                        )
                    else:
                        assert isinstance(
                            calculate_grid(
                                width=width,
                                height=height,
                                columns=proposed,
                                max_columns=max_columns,
                            ),
                            UsableGrid,
                        )
