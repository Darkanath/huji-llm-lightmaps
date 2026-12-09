"""Conversion between map pixels and grid cells (data-model.md "Coordinate systems")."""

import math

import pytest

from toolbox.core import coords
from toolbox.models import Grid, PixelPoint


def grid(size: float, ox: float = 0, oy: float = 0, **change: object) -> Grid:
    fields: dict[str, object] = {
        "cell_size_px": size,
        "origin_px": PixelPoint(x_px=ox, y_px=oy),
        "source": "detected",
        "confirmed": False,
    }
    return Grid.model_validate(fields | change)


# ------------------------------------------------------------------------- conversion


@pytest.mark.parametrize(
    ("g", "px", "cells"),
    [
        (grid(70), (0, 0), (0, 0)),
        (grid(70), (140, 35), (2, 0.5)),
        (grid(70, 10, 20), (80, 90), (1, 1)),
        (grid(70, 10, 20), (0, 0), (-10 / 70, -20 / 70)),
        (grid(70, -35, 0), (0, 0), (0.5, 0)),
        (grid(95.9), (287.7, 47.95), (3, 0.5)),
        (grid(33.25, 1.5, 2.5), (1.5 + 4 * 33.25, 2.5 - 33.25), (4, -1)),
    ],
)
def test_pixels_to_cells_and_back(
    g: Grid, px: tuple[float, float], cells: tuple[float, float]
) -> None:
    assert coords.px_to_cells(px, g) == pytest.approx(cells, abs=1e-12)
    assert coords.cells_to_px(cells, g) == pytest.approx(px, abs=1e-9)


def test_formula_is_the_data_model_formula() -> None:
    g = grid(37.5, 12.25, -3)
    x_px, y_px = 1234.5, 987.25
    assert coords.px_to_cells((x_px, y_px), g) == ((x_px - 12.25) / 37.5, (y_px + 3) / 37.5)
    assert coords.cells_to_px((2.5, -1), g) == (2.5 * 37.5 + 12.25, -1 * 37.5 - 3)


def test_image_top_left_in_cells() -> None:
    # What assemble_uvtt writes as map_origin.
    assert coords.image_origin_cells(grid(70)) == (0, 0)
    assert coords.image_origin_cells(grid(70, 10, 20)) == (-10 / 70, -20 / 70)
    assert coords.image_origin_cells(grid(70, 10, 20)) == coords.px_to_cells(
        (0, 0), grid(70, 10, 20)
    )


# ------------------------------------------------------------------------ normalisation


@pytest.mark.parametrize(
    ("size", "origin", "expected"),
    [
        (70, (0, 0), (0, 0)),
        (70, (10, 20), (10, 20)),
        (70, (150, -30), (10, 40)),
        (70, (70, 140), (0, 0)),
        (70, (-70, -700), (0, 0)),
        (70, (69.9999, 0), (0, 0)),  # rounds to 70.000 pixels, which is the next line: 0
        (70, (-1e-12, 0), (0, 0)),
        (70, (-0.0, -0.0), (0, 0)),
        (95.9, (5 + 2 * 95.9, -95.9 + 7.25), (5, 7.25)),
        (12.5, (1000.125, 0.0004), (0.125, 0)),
    ],
)
def test_origin_is_normalised_into_one_cell(
    size: float, origin: tuple[float, float], expected: tuple[float, float]
) -> None:
    result = coords.normalise_origin(grid(size, *origin))
    x, y = result.origin_px.x_px, result.origin_px.y_px
    assert (x, y) == pytest.approx(expected, abs=1e-9)
    assert 0 <= x < size
    assert 0 <= y < size
    # Never negative zero, which would print as -0.0.
    assert math.copysign(1, x) == 1
    assert math.copysign(1, y) == 1


def test_normalisation_changes_only_the_origin() -> None:
    before = grid(95.9, -300, 1000, source="given", confirmed=True)
    after = coords.normalise_origin(before)
    assert after.cell_size_px == before.cell_size_px
    assert (after.source, after.confirmed) == ("given", True)


def test_normalised_grid_has_the_same_lines() -> None:
    before = grid(70, 150, -30)
    after = coords.normalise_origin(before)
    for px in [(0, 0), (123.4, 567.8), (-50, 2000)]:
        a = coords.px_to_cells(px, before)
        b = coords.px_to_cells(px, after)
        # The same point is a whole number of cells apart in the two grids.
        assert a[0] - b[0] == pytest.approx(round(a[0] - b[0]), abs=1e-9)
        assert a[1] - b[1] == pytest.approx(round(a[1] - b[1]), abs=1e-9)


def test_normalisation_is_idempotent() -> None:
    once = coords.normalise_origin(grid(95.9, -1234.5678, 9876.54321))
    assert coords.normalise_origin(once) == once


# ----------------------------------------------------------------------------- rounding


def test_rounding_precision() -> None:
    assert coords.round_cells(1 / 3) == 0.333333
    assert coords.round_px(1 / 3) == 0.333
    assert coords.round_cells(2.0000004) == 2.0
    assert coords.round_px(1234.56789) == 1234.568


@pytest.mark.parametrize("value", [-0.0, -1e-9, -4e-7])
def test_rounding_never_gives_negative_zero(value: float) -> None:
    cells = coords.round_cells(value)
    px = coords.round_px(value)
    assert cells == 0
    assert px == 0
    assert math.copysign(1, cells) == 1
    assert math.copysign(1, px) == 1


def test_rounding_pairs() -> None:
    assert coords.round_cells_pair((1 / 3, -0.0)) == (0.333333, 0.0)
    assert coords.round_px_pair((2 / 3, 1e-5)) == (0.667, 0.0)
