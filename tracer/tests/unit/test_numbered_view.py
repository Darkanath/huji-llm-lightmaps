"""The numbered view and the stated range of cells (task T010; research R8, model-actions.md)."""

from typing import cast

import pytest
from PIL import Image, ImageDraw, ImageFont

from tracer.agent.summaries import cells_range_text
from tracer.fixed import (
    NUMBER_LEAST_SIZE_PX,
    NUMBER_SIZE_PX,
    NUMBER_STEPS,
    VIEW_BACKGROUND,
    VIEW_LABEL_GAP_PX,
    VIEW_MARGIN_PX,
    VIEW_NUMBER_COLOUR,
)
from tracer.maps.images import numbered_view

CELL = 10
ROOMY = 20


def _map(columns: int, rows: int, cell: int = CELL) -> Image.Image:
    return Image.new("RGB", (columns * cell, rows * cell), (255, 255, 255))


def _luma(pixel: object) -> float:
    r, g, b = cast(tuple[int, int, int], pixel)
    return float(r + g + b) / 3


def _is_blank(view: Image.Image, box: tuple[int, int, int, int]) -> bool:
    crop = view.crop(box)
    return crop.getcolors(10) == [(crop.width * crop.height, VIEW_BACKGROUND)]


@pytest.mark.parametrize(
    ("columns", "rows", "max_px"),
    [(60, 60, 2000), (60, 34, 2000), (60, 245, 1600), (3, 3, 2000), (1, 1, 2000), (60, 60, 1000)],
)
def test_the_whole_picture_fits_max_px(columns: int, rows: int, max_px: int) -> None:
    cell = 40 if columns >= 60 else CELL
    view = numbered_view(_map(columns, rows, cell), columns, rows, cell, max_px)
    assert max(view.image.size) <= max_px
    assert view.image.width > 2 * VIEW_MARGIN_PX
    assert view.image.height > 2 * VIEW_MARGIN_PX


def test_the_working_image_is_not_changed() -> None:
    working = _map(5, 4)
    before = working.tobytes()
    numbered_view(working, 5, 4, CELL, 2000)
    assert working.tobytes() == before
    assert working.size == (50, 40)


def test_a_small_map_is_not_enlarged() -> None:
    view = numbered_view(_map(3, 3), 3, 3, CELL, 2000)
    assert view.image.size == (30 + 2 * VIEW_MARGIN_PX, 30 + 2 * VIEW_MARGIN_PX)


def test_a_roomy_map_numbers_every_line_from_zero() -> None:
    view = numbered_view(_map(60, 34, 40), 60, 34, 40, 2000)
    assert view.step == 1
    assert not view.orientation_only
    assert NUMBER_SIZE_PX == 12


def test_a_label_is_drawn_where_the_line_is() -> None:
    columns, rows = 5, 4
    view = numbered_view(_map(columns, rows, ROOMY), columns, rows, ROOMY, 2000)
    expected = Image.new("RGB", view.image.size, VIEW_BACKGROUND)
    font = ImageFont.load_default(NUMBER_SIZE_PX)
    ImageDraw.Draw(expected).text(
        (VIEW_MARGIN_PX + 3 * ROOMY, VIEW_MARGIN_PX - VIEW_LABEL_GAP_PX),
        "3",
        fill=VIEW_NUMBER_COLOUR,
        font=font,
        anchor="md",
    )
    box = (VIEW_MARGIN_PX + 3 * ROOMY - 4, 0, VIEW_MARGIN_PX + 3 * ROOMY + 4, VIEW_MARGIN_PX - 1)
    assert view.image.crop(box).tobytes() == expected.crop(box).tobytes()


def test_the_last_line_is_numbered_on_every_edge() -> None:
    columns, rows = 5, 4
    view = numbered_view(_map(columns, rows), columns, rows, CELL, 2000)
    w, h = view.image.size
    m = VIEW_MARGIN_PX
    x = m + columns * CELL
    y = m + rows * CELL
    assert not _is_blank(view.image, (x - 8, 2, x + 8, m - 4))  # top, column 5
    assert not _is_blank(view.image, (x - 8, h - m + 4, x + 8, h - 2))  # bottom
    assert not _is_blank(view.image, (2, y - 8, m - 4, y + 8))  # left, row 4
    assert not _is_blank(view.image, (w - m + 4, y - 8, w - 2, y + 8))  # right
    assert not _is_blank(view.image, (m - 8, 2, m + 8, m - 4))  # line 0 is numbered


def test_the_first_and_last_numbers_are_both_present_for_a_zero_corner() -> None:
    view = numbered_view(_map(2, 2), 2, 2, CELL, 2000)
    m = VIEW_MARGIN_PX
    assert not _is_blank(view.image, (2, m - 8, m - 4, m + 8))  # row 0 on the left


def test_margins_hold_nothing_but_numbers_and_the_map_is_not_covered() -> None:
    view = numbered_view(_map(3, 3), 3, 3, CELL, 2000)
    m = VIEW_MARGIN_PX
    assert _is_blank(view.image, (0, 0, 4, 4))
    assert _is_blank(view.image, (view.image.width - 4, view.image.height - 4, *view.image.size))
    assert view.image.getpixel((m + 15, m + 15)) == (255, 255, 255)  # a cell's middle


def test_the_step_grows_when_the_cells_are_narrow() -> None:
    cell = 3  # drawn 3 px wide: well below a two-digit number
    view = numbered_view(_map(60, 60, cell), 60, 60, cell, 2000)
    assert view.step in NUMBER_STEPS
    assert view.step > 1


def test_the_size_shrinks_to_the_least_before_the_step_grows() -> None:
    # 60 columns at 1000 px: 16 px cells, 9 px numbers, every line (research R8)
    view = numbered_view(_map(60, 60, 40), 60, 60, 40, 1000)
    assert view.step == 1
    assert NUMBER_LEAST_SIZE_PX == 9


def test_the_step_never_exceeds_ten_and_then_the_view_is_for_orientation() -> None:
    cell = 4
    view = numbered_view(_map(60, 1000, cell), 60, 1000, cell, 1600)
    assert view.step == 10
    assert view.orientation_only


def test_a_very_tall_map_is_orientation_only() -> None:
    view = numbered_view(_map(60, 245, 10), 60, 245, 10, 1600)
    assert view.orientation_only
    assert view.step in (5, 10)


def test_a_wide_map_is_not_orientation_only() -> None:
    view = numbered_view(_map(60, 60, 40), 60, 60, 40, 2000)
    assert not view.orientation_only


def test_darker_lines_only_at_numbered_steps() -> None:
    columns = 60
    cell = 3
    view = numbered_view(_map(columns, 4, cell), columns, 4, cell, 2000)
    assert view.step > 1
    m = VIEW_MARGIN_PX
    y = m + 5
    shades = {i: _luma(view.image.getpixel((m + i * cell, y))) for i in range(columns)}
    for i, shade in shades.items():
        if i % view.step == 0:
            assert shade < 150
        else:
            assert 150 < shade < 255


def test_every_line_is_dark_when_every_line_is_numbered() -> None:
    view = numbered_view(_map(5, 4, 40), 5, 4, 40, 2000)
    assert view.step == 1
    m = VIEW_MARGIN_PX
    assert {_luma(view.image.getpixel((m + i * 40, m + 5))) < 100 for i in range(5)} == {True}


def test_the_text_states_the_size() -> None:
    view = numbered_view(_map(7, 4), 7, 4, CELL, 2000)
    assert view.text == (
        "The map is 7 columns by 4 rows. Lines are numbered from 0 at the top-left corner."
    )


def test_the_text_adds_the_orientation_note_for_tiny_cells() -> None:
    view = numbered_view(_map(60, 245, 10), 60, 245, 10, 1600)
    assert view.text == (
        "The map is 60 columns by 245 rows. Lines are numbered from 0 at the top-left corner. "
        "This view is for orientation only: the cells are drawn too small to tell apart, "
        "so positions should be read from closer views."
    )


@pytest.mark.parametrize(("columns", "rows", "cell"), [(0, 3, 10), (3, 0, 10), (3, 3, 0)])
def test_columns_rows_and_cell_must_be_at_least_one(columns: int, rows: int, cell: int) -> None:
    with pytest.raises(ValueError, match="at least 1"):
        numbered_view(_map(3, 3), columns, rows, cell, 2000)


def test_max_px_too_small_for_the_margins_is_refused() -> None:
    with pytest.raises(ValueError, match="max_px"):
        numbered_view(_map(3, 3), 3, 3, CELL, 2 * VIEW_MARGIN_PX)


def test_the_image_must_match_the_grid() -> None:
    with pytest.raises(ValueError, match="size"):
        numbered_view(_map(3, 3), 4, 3, CELL, 2000)


def test_the_range_text_of_the_contract() -> None:
    assert cells_range_text((120, 40, 80, 60), 10) == (
        "This picture shows columns 12.00 to 20.00 and rows 4.00 to 10.00 (8.00 by 6.00 cells). "
        "Its left edge is x = 12.00, its right edge x = 20.00, its top edge y = 4.00, "
        "its bottom edge y = 10.00."
    )


def test_the_range_text_of_a_fractional_region() -> None:
    assert cells_range_text((5, 0, 25, 10), 20) == (
        "This picture shows columns 0.25 to 1.50 and rows 0.00 to 0.50 (1.25 by 0.50 cells). "
        "Its left edge is x = 0.25, its right edge x = 1.50, its top edge y = 0.00, "
        "its bottom edge y = 0.50."
    )


def test_the_range_text_follows_a_region_reported_smaller_than_asked() -> None:
    # asked for 0..200 wide, the tool reported the 90 px it could draw
    assert cells_range_text((0, 0, 90, 100), 10).startswith(
        "This picture shows columns 0.00 to 9.00 and rows 0.00 to 10.00 (9.00 by 10.00 cells)."
    )


def test_the_range_text_needs_a_cell_size() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        cells_range_text((0, 0, 10, 10), 0)
