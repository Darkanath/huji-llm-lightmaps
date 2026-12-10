"""Pixel and cell conversion, origin normalisation and output rounding.

The only conversion code in the package; every tool group uses it. For a grid with cell size
``s`` and origin ``(ox, oy)`` (data-model.md "Coordinate systems"):

- pixels to cells: ``x = (x_px - ox) / s``
- cells to pixels: ``x_px = x * s + ox``

Nothing is rounded here except by the rounding helpers, which tools call once, at the output
boundary (research.md R10).
"""

from toolbox import config
from toolbox.models import Grid, PixelPoint

type Pair = tuple[float, float]


def px_to_cells(point_px: Pair, grid: Grid) -> Pair:
    """Map pixels to map cells. ``grid.cell_size_px`` may be fractional."""
    size = grid.cell_size_px
    return (
        (point_px[0] - grid.origin_px.x_px) / size,
        (point_px[1] - grid.origin_px.y_px) / size,
    )


def cells_to_px(point: Pair, grid: Grid) -> Pair:
    """Map cells to map pixels."""
    size = grid.cell_size_px
    return (point[0] * size + grid.origin_px.x_px, point[1] * size + grid.origin_px.y_px)


def image_origin_cells(grid: Grid) -> Pair:
    """The image's top-left corner in cells: ``(-ox / s, -oy / s)``."""
    return px_to_cells((0.0, 0.0), grid)


def normalise_origin(grid: Grid) -> Grid:
    """The same grid, with its origin moved by whole cells into ``[0, cell_size_px)``.

    The origin is rounded to pixel output precision. A value that rounds up to the cell size
    is the next grid line, so it becomes 0. Nothing but the origin changes (FR-052).
    """
    size = grid.cell_size_px
    origin = PixelPoint(
        x_px=_into_cell(grid.origin_px.x_px, size),
        y_px=_into_cell(grid.origin_px.y_px, size),
    )
    return grid.model_copy(update={"origin_px": origin})


def _into_cell(value: float, size: float) -> float:
    # Python's % takes the sign of the divisor, but can return `size` itself for a tiny
    # negative value; rounding can also reach `size`. Both are the line at 0.
    result = round_px(value % size)
    return 0.0 if result >= size else result


def round_cells(value: float) -> float:
    """Round a value in cells for output. Never returns negative zero."""
    return round(value, config.ROUND_CELLS_DECIMALS) + 0.0


def round_px(value: float) -> float:
    """Round a value in pixels for output. Never returns negative zero."""
    return round(value, config.ROUND_PX_DECIMALS) + 0.0


def round_cells_pair(point: Pair) -> Pair:
    return (round_cells(point[0]), round_cells(point[1]))


def round_px_pair(point: Pair) -> Pair:
    return (round_px(point[0]), round_px(point[1]))
