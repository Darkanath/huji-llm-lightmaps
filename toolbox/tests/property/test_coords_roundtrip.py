"""SC-005: a point converted to cells and back, rounded at each output, is within 0.01 pixel."""

from hypothesis import given
from hypothesis import strategies as st

from toolbox.core import coords
from toolbox.models import Grid, PixelPoint

cell_sizes = st.floats(min_value=1, max_value=1000, allow_nan=False, allow_infinity=False)
offsets = st.floats(min_value=-10_000, max_value=10_000, allow_nan=False, allow_infinity=False)
positions = st.floats(min_value=-10_000, max_value=20_000, allow_nan=False, allow_infinity=False)


@st.composite
def grids(draw: st.DrawFn) -> Grid:
    return Grid(
        cell_size_px=draw(cell_sizes),
        origin_px=PixelPoint(x_px=draw(offsets), y_px=draw(offsets)),
        source=draw(st.sampled_from(["given", "detected", "estimated"])),
        confirmed=draw(st.booleans()),
    )


@given(grids(), positions, positions)
def test_round_trip_through_rounded_cells_is_within_a_hundredth_of_a_pixel(
    g: Grid, x_px: float, y_px: float
) -> None:
    cells = coords.round_cells_pair(coords.px_to_cells((x_px, y_px), g))
    back = coords.round_px_pair(coords.cells_to_px(cells, g))
    assert abs(back[0] - x_px) <= 0.01
    assert abs(back[1] - y_px) <= 0.01


@given(grids(), positions, positions)
def test_round_trip_through_a_normalised_grid_is_within_a_hundredth_of_a_pixel(
    g: Grid, x_px: float, y_px: float
) -> None:
    # The grid an agent gets back from a tool is normalised and rounded; using it in place
    # of the original must not move a point by more than SC-005 allows.
    normal = coords.normalise_origin(g)
    cells = coords.round_cells_pair(coords.px_to_cells((x_px, y_px), normal))
    back = coords.round_px_pair(coords.cells_to_px(cells, normal))
    assert abs(back[0] - x_px) <= 0.01
    assert abs(back[1] - y_px) <= 0.01


@given(grids())
def test_normalised_origin_lies_in_one_cell(g: Grid) -> None:
    normal = coords.normalise_origin(g)
    assert 0 <= normal.origin_px.x_px < normal.cell_size_px
    assert 0 <= normal.origin_px.y_px < normal.cell_size_px
    assert coords.normalise_origin(normal) == normal
