"""convert_points: SC-005 and the shape of the answer, for any grid and any points."""

from typing import Literal

from hypothesis import given
from hypothesis import strategies as st

from tests.conftest import grids
from toolbox.core import grid as core
from toolbox.models import Grid

type Pair = tuple[float, float]

positions = st.floats(min_value=-10_000, max_value=20_000, allow_nan=False, allow_infinity=False)
pixel_points = st.lists(st.tuples(positions, positions), min_size=1, max_size=20)
cell_values = st.floats(min_value=-500, max_value=500, allow_nan=False, allow_infinity=False)
cell_points = st.lists(st.tuples(cell_values, cell_values), min_size=1, max_size=20)
units: st.SearchStrategy[Literal["px", "grid"]] = st.sampled_from(("px", "grid"))


@given(grids(), pixel_points)
def test_pixels_to_cells_and_back_is_within_a_hundredth_of_a_pixel(
    grid: Grid, points: list[Pair]
) -> None:
    cells = core.convert_points(grid, "px", points)
    back = core.convert_points(grid, cells.unit, cells.points)
    assert back.unit == "px"
    for (x0, y0), (x1, y1) in zip(points, back.points, strict=True):
        assert abs(x1 - x0) <= 0.01
        assert abs(y1 - y0) <= 0.01


@given(grids(), cell_points)
def test_cells_to_pixels_and_back_is_within_a_hundredth_of_a_pixel(
    grid: Grid, points: list[Pair]
) -> None:
    pixels = core.convert_points(grid, "grid", points)
    back = core.convert_points(grid, pixels.unit, pixels.points)
    assert back.unit == "grid"
    for (x0, y0), (x1, y1) in zip(points, back.points, strict=True):
        assert abs(x1 - x0) * grid.cell_size_px <= 0.01
        assert abs(y1 - y0) * grid.cell_size_px <= 0.01


@given(grids(), pixel_points, units)
def test_one_point_out_for_each_point_in_in_the_same_order(
    grid: Grid, points: list[Pair], unit: Literal["px", "grid"]
) -> None:
    whole = core.convert_points(grid, unit, points)
    assert whole.unit == ("grid" if unit == "px" else "px")
    assert whole.points == [core.convert_points(grid, unit, [p]).points[0] for p in points]
