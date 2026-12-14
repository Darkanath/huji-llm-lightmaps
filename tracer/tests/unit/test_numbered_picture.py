"""A picture with the whole map's cell numbers in a margin (orchestrated trace, T027; research
R8).

Every picture a model of the team is given shows the numbers of the whole map's lines along
its edges, whatever part of the map it shows: a tile that starts at column 9 is numbered from
9. The numbers are compared with ones drawn here, at the place the line must have.
"""

import pytest
from PIL import Image, ImageDraw, ImageFont

from tracer.fixed import (
    NUMBER_SIZE_PX,
    VIEW_BACKGROUND,
    VIEW_LABEL_GAP_PX,
    VIEW_LINE_DARK,
    VIEW_MARGIN_PX,
    VIEW_NUMBER_COLOUR,
)
from tracer.maps.images import CellRange, numbered_picture

M = VIEW_MARGIN_PX
PX = 30
"""Pixels a cell is drawn at in these pictures: roomy, so every line is numbered."""
GREY = (200, 200, 200)


def plain(columns: float, rows: float, px: int = PX) -> Image.Image:
    return Image.new("RGB", (round(columns * px), round(rows * px)), GREY)


def label(size: tuple[int, int], at: tuple[int, int], text: str, anchor: str) -> Image.Image:
    expected = Image.new("RGB", size, VIEW_BACKGROUND)
    font = ImageFont.load_default(NUMBER_SIZE_PX)
    ImageDraw.Draw(expected).text(at, text, fill=VIEW_NUMBER_COLOUR, font=font, anchor=anchor)
    return expected


def same(picture: Image.Image, expected: Image.Image, box: tuple[int, int, int, int]) -> bool:
    return picture.crop(box).tobytes() == expected.crop(box).tobytes()


def is_blank(picture: Image.Image, box: tuple[int, int, int, int]) -> bool:
    crop = picture.crop(box)
    return crop.getcolors(10) == [(crop.width * crop.height, VIEW_BACKGROUND)]


TILE = CellRange(x=9, y=17, columns=6, rows=4)
"""A tile from column 9 to 15 and from row 17 to 21."""


def test_the_picture_gains_a_margin_on_all_four_edges_and_is_not_enlarged() -> None:
    numbered = numbered_picture(plain(6, 4), TILE, grid=False, max_px=2000)

    assert numbered.size == (6 * PX + 2 * M, 4 * PX + 2 * M)


def test_the_argument_is_not_changed() -> None:
    picture = plain(6, 4)
    before = picture.tobytes()

    numbered_picture(picture, TILE, grid=True, max_px=2000)

    assert picture.tobytes() == before


@pytest.mark.parametrize("line", [10, 12, 14])
def test_a_column_line_is_numbered_with_the_whole_maps_number_above_and_below(line: int) -> None:
    numbered = numbered_picture(plain(6, 4), TILE, grid=False, max_px=2000)
    x = M + (line - 9) * PX
    above = label(numbered.size, (x, M - VIEW_LABEL_GAP_PX), str(line), "md")
    below = label(numbered.size, (x, M + 4 * PX + VIEW_LABEL_GAP_PX), str(line), "mt")

    assert same(numbered, above, (x - 5, 0, x + 6, M - VIEW_LABEL_GAP_PX))
    assert same(numbered, below, (x - 5, M + 4 * PX + VIEW_LABEL_GAP_PX, x + 6, numbered.height))


@pytest.mark.parametrize("line", [18, 19, 20])
def test_a_row_line_is_numbered_with_the_whole_maps_number_left_and_right(line: int) -> None:
    numbered = numbered_picture(plain(6, 4), TILE, grid=False, max_px=2000)
    y = M + (line - 17) * PX
    left = label(numbered.size, (M - VIEW_LABEL_GAP_PX, y), str(line), "rm")
    right = label(numbered.size, (M + 6 * PX + VIEW_LABEL_GAP_PX, y), str(line), "lm")

    assert same(numbered, left, (0, y - 6, M - VIEW_LABEL_GAP_PX, y + 7))
    assert same(numbered, right, (M + 6 * PX + VIEW_LABEL_GAP_PX, y - 6, numbered.width, y + 7))


def test_the_first_and_the_last_line_of_the_picture_are_numbered_on_every_edge() -> None:
    """At a corner two numbers stand close together, so each is only looked for."""
    numbered = numbered_picture(plain(6, 4), TILE, grid=False, max_px=2000)
    width, height = numbered.size
    right, bottom = M + 6 * PX, M + 4 * PX

    assert not is_blank(numbered, (M - 2, 2, M + 8, M - 4))  # 9, above
    assert not is_blank(numbered, (right - 8, 2, right + 8, M - 4))  # 15, above
    assert not is_blank(numbered, (M - 2, bottom + 4, M + 8, height - 2))  # 9, below
    assert not is_blank(numbered, (2, M + 2, M - 4, M + 8))  # 17, left
    assert not is_blank(numbered, (2, bottom - 8, M - 4, bottom - 2))  # 21, left
    assert not is_blank(numbered, (right + 4, bottom - 8, width - 2, bottom - 2))  # 21, right
    assert is_blank(numbered, (0, 0, 4, 4))


def test_a_range_that_starts_and_ends_between_lines_numbers_only_the_lines_it_shows() -> None:
    """Cells 9.5 to 12.5 across: the lines 10, 11 and 12 are shown, half a cell in."""
    shown = CellRange(x=9.5, y=2.25, columns=3, rows=2)

    numbered = numbered_picture(plain(3, 2), shown, grid=False, max_px=2000)

    x10 = M + round(0.5 * PX)
    ten = label(numbered.size, (x10, M - VIEW_LABEL_GAP_PX), "10", "md")
    assert same(numbered, ten, (x10 - 8, 0, x10 + 9, M - VIEW_LABEL_GAP_PX))
    # Nothing stands above the picture's own left and right edges: no line is there.
    assert is_blank(numbered, (M - 6, 0, M + 3, M - VIEW_LABEL_GAP_PX))
    assert is_blank(numbered, (M + 3 * PX - 3, 0, M + 3 * PX + 6, M - VIEW_LABEL_GAP_PX))
    # Row 3 is three quarters of a cell down.
    y3 = M + round(0.75 * PX)
    three = label(numbered.size, (M - VIEW_LABEL_GAP_PX, y3), "3", "rm")
    assert same(numbered, three, (0, y3 - 6, M - VIEW_LABEL_GAP_PX, y3 + 7))


def test_without_the_grid_the_picture_itself_is_untouched_and_ticks_mark_the_lines() -> None:
    """On an overlay only the margin and tick marks are added, so that no line hides the
    geometry."""
    numbered = numbered_picture(plain(6, 4), TILE, grid=False, max_px=2000)

    inside = numbered.crop((M, M, M + 6 * PX, M + 4 * PX))
    assert inside.getcolors(10) == [(6 * PX * 4 * PX, GREY)]
    x = M + 3 * PX
    tick = [numbered.getpixel((x, y)) for y in range(M - VIEW_LABEL_GAP_PX, M)]
    assert tick == [VIEW_LINE_DARK[:3]] * VIEW_LABEL_GAP_PX
    assert numbered.getpixel((x + PX // 2, M - 1)) == VIEW_BACKGROUND


def test_with_the_grid_every_line_between_cells_is_drawn_over_the_picture() -> None:
    numbered = numbered_picture(plain(6, 4), TILE, grid=True, max_px=2000)

    for line in range(1, 6):
        assert numbered.getpixel((M + line * PX, M + PX // 2)) != GREY, line
    for line in range(1, 4):
        assert numbered.getpixel((M + PX // 2, M + line * PX)) != GREY, line
    assert numbered.getpixel((M + PX // 2, M + PX // 2)) == GREY  # a cell's middle


def test_a_picture_too_large_is_reduced_to_fit_with_its_margins() -> None:
    numbered = numbered_picture(plain(60, 40, 40), CellRange(0, 0, 60, 40), grid=True, max_px=1000)

    assert max(numbered.size) == 1000
    assert numbered.size == (1000, round(40 * 40 * (1000 - 2 * M) / (60 * 40)) + 2 * M)


def test_numbers_that_would_run_together_are_given_at_every_second_fifth_or_tenth_line() -> None:
    """60 cells drawn at 2 pixels each: only every tenth line can be numbered, and the lines
    numbered are the multiples of ten in the whole map's numbering. For a picture from column
    15 those are 20, 30, ...; 15 and 25 get neither a number nor a tick."""
    shown = CellRange(x=15, y=1, columns=60, rows=6)
    numbered = numbered_picture(plain(60, 6, 2), shown, grid=False, max_px=2000)

    x15, x20, x25 = M, M + 5 * 2, M + 10 * 2
    twenty = label(numbered.size, (x20, M - VIEW_LABEL_GAP_PX), "20", "md")
    assert same(numbered, twenty, (x20 - 8, 0, x20 + 9, M - VIEW_LABEL_GAP_PX))
    assert numbered.getpixel((x20, M - 1)) == VIEW_LINE_DARK[:3]
    assert numbered.getpixel((x15, M - 1)) == VIEW_BACKGROUND
    assert numbered.getpixel((x25, M - 1)) == VIEW_BACKGROUND


def test_the_whole_map_from_zero_is_numbered_as_the_first_view_is() -> None:
    from tracer.maps.images import numbered_view

    picture = plain(5, 4, 20)

    numbered = numbered_picture(picture, CellRange(0, 0, 5, 4), grid=True, max_px=2000)

    assert numbered.tobytes() == numbered_view(picture, 5, 4, 20, 2000).image.tobytes()


@pytest.mark.parametrize(
    "shown",
    [
        CellRange(0, 0, 0, 4),
        CellRange(0, 0, 6, 0),
        CellRange(-1, 0, 6, 4),
        CellRange(0, -0.5, 6, 4),
    ],
)
def test_a_range_of_no_cells_or_from_before_the_maps_corner_is_refused(shown: CellRange) -> None:
    with pytest.raises(ValueError, match="range"):
        numbered_picture(plain(6, 4), shown, grid=False, max_px=2000)


def test_max_px_too_small_for_the_margins_is_refused() -> None:
    with pytest.raises(ValueError, match="max_px"):
        numbered_picture(plain(6, 4), TILE, grid=False, max_px=2 * M)
