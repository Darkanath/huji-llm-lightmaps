"""convert_points: core.grid.convert_points and tools.convert_points.run.

Written from the spec (FR-021, SC-005, user story 1 scenarios 3 and 4), data-model.md
"Coordinate systems" and "Defaults and limits" (output rounding), and the catalogue entry.
Expected values are worked out by hand from ``x = (x_px - ox) / s`` and ``x_px = x * s + ox``.
"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from tests.unit.grid.conftest import load_request
from toolbox import config
from toolbox.core import coords
from toolbox.core import grid as core
from toolbox.models import ConvertPointsInput, ConvertPointsOutput, Grid, PixelPoint
from toolbox.tools import convert_points

WHOLE = Grid(
    cell_size_px=70, origin_px=PixelPoint(x_px=35, y_px=20), source="given", confirmed=True
)
FRACTIONAL = Grid(
    cell_size_px=33.25,
    origin_px=PixelPoint(x_px=1.5, y_px=2.5),
    source="estimated",
    confirmed=False,
)


def test_pixels_to_cells() -> None:
    result = core.convert_points(WHOLE, "px", [(35, 20), (105, 160), (0, 0)])
    assert result.unit == "grid"
    assert result.points == [(0.0, 0.0), (1.0, 2.0), (-0.5, -0.285714)]


def test_cells_to_pixels() -> None:
    result = core.convert_points(WHOLE, "grid", [(0, 0), (1, 2), (-0.5, 0.25)])
    assert result.unit == "px"
    assert result.points == [(35.0, 20.0), (105.0, 160.0), (0.0, 37.5)]


def test_fractional_positions_on_a_fractional_grid() -> None:
    assert core.convert_points(FRACTIONAL, "px", [(51.375, 52.375)]).points == [(1.5, 1.5)]
    assert core.convert_points(FRACTIONAL, "grid", [(2.0, 0.5)]).points == [(68.0, 19.125)]


def test_output_is_rounded_to_the_configured_precision() -> None:
    cells = core.convert_points(FRACTIONAL, "px", [(10, 10)]).points[0]
    assert cells == (round(8.5 / 33.25, 6), round(7.5 / 33.25, 6))
    pixels = core.convert_points(FRACTIONAL, "grid", [(1 / 3, 1 / 7)]).points[0]
    assert pixels == (round((1 / 3) * 33.25 + 1.5, 3), round((1 / 7) * 33.25 + 2.5, 3))
    assert config.ROUND_CELLS_DECIMALS == 6
    assert config.ROUND_PX_DECIMALS == 3


def test_no_negative_zero_is_returned() -> None:
    result = core.convert_points(WHOLE, "px", [(35 - 1e-9, 20 - 1e-9)])
    assert [str(value) for value in result.points[0]] == ["0.0", "0.0"]


def test_order_and_duplicates_are_kept() -> None:
    points = [(3.0, 1.0), (1.0, 3.0), (3.0, 1.0), (2.0, 2.0)]
    result = core.convert_points(WHOLE, "grid", points)
    assert result.points == [(245.0, 90.0), (105.0, 230.0), (245.0, 90.0), (175.0, 160.0)]


def test_a_point_converted_and_back_returns_within_a_hundredth_of_a_pixel() -> None:
    start = [(10.0, 10.0), (123.456, 789.012), (0.001, 1749.999)]
    cells = core.convert_points(FRACTIONAL, "px", start)
    back = core.convert_points(FRACTIONAL, cells.unit, cells.points)
    assert back.unit == "px"
    for (x0, y0), (x1, y1) in zip(start, back.points, strict=True):
        assert abs(x1 - x0) <= 0.01
        assert abs(y1 - y0) <= 0.01


def test_the_conversion_is_the_one_in_core_coords(monkeypatch: pytest.MonkeyPatch) -> None:
    # data-model.md "Coordinate systems": coords.py holds the only conversion code.
    calls: list[str] = []

    def to_cells(point: coords.Pair, grid: Grid) -> coords.Pair:
        calls.append("px_to_cells")
        return (100.0, 200.0)

    def to_px(point: coords.Pair, grid: Grid) -> coords.Pair:
        calls.append("cells_to_px")
        return (300.0, 400.0)

    monkeypatch.setattr(coords, "px_to_cells", to_cells)
    monkeypatch.setattr(coords, "cells_to_px", to_px)
    assert core.convert_points(WHOLE, "px", [(1, 2)]).points == [(100.0, 200.0)]
    assert core.convert_points(WHOLE, "grid", [(1, 2)]).points == [(300.0, 400.0)]
    assert calls == ["px_to_cells", "cells_to_px"]


def test_the_grid_is_used_whatever_its_source_and_confirmation() -> None:
    for source in ("given", "detected", "estimated"):
        for confirmed in (True, False):
            grid = WHOLE.model_copy(update={"source": source, "confirmed": confirmed})
            assert core.convert_points(grid, "px", [(105, 160)]).points == [(1.0, 2.0)]


def test_a_repeated_call_gives_identical_output() -> None:
    points = [(12.5, 99.75), (0.0, -3.0)]
    first = core.convert_points(FRACTIONAL, "px", points)
    assert (
        first.model_dump_json() == core.convert_points(FRACTIONAL, "px", points).model_dump_json()
    )


# ----------------------------------------------------------------------- invalid input


@pytest.mark.parametrize(
    "change",
    [
        {"from_unit": "cells"},
        {"from_unit": "pixels"},
        {"points": []},
        {"points": [[1.0]]},
        {"points": [[1.0, 2.0, 3.0]]},
        {
            "grid": {
                "cell_size_px": 0,
                "origin_px": {"x_px": 0, "y_px": 0},
                "source": "given",
                "confirmed": True,
            }
        },
        {"unit": "px"},
    ],
)
def test_invalid_input_is_refused(change: dict[str, object]) -> None:
    # invalid_input, the only error the catalogue lists for this tool beyond internal_error.
    with pytest.raises(ValidationError):
        ConvertPointsInput.model_validate({**load_request("convert_points"), **change})


# ----------------------------------------------------------------------- the tool module


def files_in(root: Path) -> list[str]:
    return sorted(str(path.relative_to(root)) for path in root.rglob("*") if path.is_file())


def test_run_converts_with_the_core_function(store_root: Path) -> None:
    request = ConvertPointsInput(grid=FRACTIONAL, from_unit="grid", points=[(2.0, 0.5)])
    result = convert_points.run(request, store_root)
    assert result == core.convert_points(FRACTIONAL, "grid", [(2.0, 0.5)])
    assert result.points == [(68.0, 19.125)]


def test_run_stores_nothing_and_repeats_exactly(store_root: Path) -> None:
    request = ConvertPointsInput.model_validate(load_request("convert_points"))
    before = files_in(store_root)
    first = convert_points.run(request, store_root)
    second = convert_points.run(request, store_root)
    assert first.model_dump_json() == second.model_dump_json()
    assert files_in(store_root) == before
    assert convert_points.WRITES_TO_STORE is False


def test_example_request_runs(store_root: Path) -> None:
    request = ConvertPointsInput.model_validate(load_request("convert_points"))
    result = convert_points.run(request, store_root)
    assert result.unit == ("grid" if request.from_unit == "px" else "px")
    assert len(result.points) == len(request.points)


def test_tool_module_describes_itself() -> None:
    assert convert_points.INPUT is ConvertPointsInput
    assert convert_points.OUTPUT is ConvertPointsOutput
    assert convert_points.WRITES_TO_STORE is False
    assert convert_points.DESCRIPTION.startswith("Convert points between map pixels and grid cells")
    assert "Never do this arithmetic yourself" in convert_points.DESCRIPTION
