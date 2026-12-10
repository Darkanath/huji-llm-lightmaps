"""The grid rule against the hand-calculated cases shared with the screen.

The cases are those of ``contracts/workspace/v1/examples/grid-cases.json``. Only ``cases``
is run here: ``suggestion_cases`` belong to the screen, the stand-in suggests nothing.
"""

import json
from pathlib import Path
from typing import Any, cast

import pytest

from standin.grid import GridRefusal, UsableGrid, calculate_grid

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
