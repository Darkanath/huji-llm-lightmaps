"""A tile and its enlargement (orchestrated trace; data-model.md section 2; research R8), and
the rule that cuts a map into tiles (task T038; research R11; spec SC-006), against cases
calculated by hand."""

from itertools import pairwise

import pytest

from tracer.fixed import VIEW_MARGIN_PX
from tracer.team.checks import Bounds
from tracer.team.tiles import Tile, cut, enlargement, starts, whole_map

ROOM = 2000 - 2 * VIEW_MARGIN_PX
"""What a picture of 2,000 pixels leaves for the map between its numbered margins."""


@pytest.mark.parametrize(
    ("width", "height", "cell", "scale"),
    [
        (14, 14, 70, ROOM / 980),  # the sample maps: a tile of 980 pixels
        (14, 10, 70, ROOM / 980),  # the longer side counts
        (4, 3, 100, ROOM / 400),
        (2, 2, 100, 8.0),  # never above the toolbox's largest enlargement
        (60, 40, 70, 1.0),  # a tile larger than the picture is cut at 1 and reduced later
        (1, 1, ROOM, 1.0),
    ],
)
def test_a_tile_is_enlarged_to_fill_the_picture_between_one_and_eight_times(
    width: int, height: int, cell: int, scale: float
) -> None:
    assert enlargement(width, height, cell, 2000) == pytest.approx(scale)


def test_an_unsegmented_trace_has_one_tile_the_whole_map() -> None:
    tile = whole_map(60, 34, 70, 2000)

    assert (tile.number, tile.x, tile.y, tile.width, tile.height, tile.scale) == (
        1,
        0,
        0,
        60,
        34,
        1.0,
    )


def test_a_tiles_bounds_are_its_rectangle_in_cells_edges_included() -> None:
    bounds = Tile(2, 9, 0, 14, 14, 2.0).bounds

    assert bounds == Bounds(9, 0, 14, 14)
    assert bounds.holds((23.0, 14.0)) and not bounds.holds((23.01, 14.0))


# --- the cutting rule (research R11) ----------------------------------------------------------
#
# Per direction, with L the length, s the tile size and v the overlap, in cells: one tile when
# L <= s; otherwise n = ceil((L - v) / (s - v)) tiles of size s, the i-th starting at
# round(i * (L - s) / (n - 1)).


@pytest.mark.parametrize(
    ("length", "expected"),
    [
        # n = ceil(22 / 11) = 2; step 11 / 1
        (25, (0, 11)),
        # n = ceil(37 / 11) = 4; step 26 / 3 = 8.67: 0, 8.67, 17.33, 26
        (40, (0, 9, 17, 26)),
        # n = ceil(57 / 11) = 6; step 46 / 5 = 9.2: 0, 9.2, 18.4, 27.6, 36.8, 46
        (60, (0, 9, 18, 28, 37, 46)),
        # a map of exactly one tile
        (14, (0,)),
        # one cell larger: n = ceil(12 / 11) = 2; step 1 / 1
        (15, (0, 1)),
        # smaller than a tile
        (9, (0,)),
        (1, (0,)),
        # n = ceil(23 / 11) = 3; step 12 / 2 = 6: the last tile that still fits three
        (26, (0, 6, 12)),
        # n = ceil(34 / 11) = 4; step 23 / 3 = 7.67: 0, 7.67, 15.33, 23
        (37, (0, 8, 15, 23)),
    ],
)
def test_the_starts_of_the_tiles_along_one_direction(
    length: int, expected: tuple[int, ...]
) -> None:
    assert starts(length, size=14, overlap=3) == expected


def test_a_start_exactly_between_two_cells_goes_to_the_higher() -> None:
    """L = 9, s = 4, v = 1: n = ceil(8 / 3) = 3; step 5 / 2 = 2.5: 0, 2.5, 5."""
    assert starts(9, size=4, overlap=1) == (0, 3, 5)
    # L = 11, s = 4, v = 1: n = ceil(10 / 3) = 4; step 7 / 3: 0, 2.33, 4.67, 7
    assert starts(11, size=4, overlap=1) == (0, 2, 5, 7)


def test_without_overlap_the_tiles_lie_side_by_side() -> None:
    assert starts(28, size=14, overlap=0) == (0, 14)
    assert starts(29, size=14, overlap=0) == (0, 8, 15)  # 15 / 2 = 7.5


@pytest.mark.parametrize(("size", "overlap"), [(14, 3), (14, 0), (10, 9), (2, 1), (1, 0), (7, 3)])
def test_the_first_starts_at_0_the_last_ends_at_the_edge_and_neighbours_overlap_enough(
    size: int, overlap: int
) -> None:
    for length in range(1, 200):
        found = starts(length, size=size, overlap=overlap)
        assert found[0] == 0
        assert found[-1] + min(size, length) == length
        assert list(found) == sorted(set(found))
        for one, next_ in pairwise(found):
            assert one + size - next_ >= overlap, (length, found)
        if length > size:
            fewest = -(-(length - overlap) // (size - overlap))
            assert len(found) == fewest


@pytest.mark.parametrize(("size", "overlap"), [(14, 14), (14, 15), (0, 0), (-1, 0), (14, -1)])
def test_settings_that_cannot_cut_are_refused(size: int, overlap: int) -> None:
    with pytest.raises(ValueError):
        starts(25, size=size, overlap=overlap)
    with pytest.raises(ValueError):
        cut(25, 25, size=size, overlap=overlap, cell_size_px=70, max_px=2000)


def test_a_length_of_no_cell_is_refused() -> None:
    with pytest.raises(ValueError):
        starts(0, size=14, overlap=3)


def test_the_sample_maps_of_25_cells_are_cut_into_four_tiles_row_by_row() -> None:
    tiles = cut(25, 25, size=14, overlap=3, cell_size_px=70, max_px=2000)

    assert [(t.number, t.x, t.y, t.width, t.height) for t in tiles] == [
        (1, 0, 0, 14, 14),
        (2, 11, 0, 14, 14),
        (3, 0, 11, 14, 14),
        (4, 11, 11, 14, 14),
    ]
    assert [t.scale for t in tiles] == [pytest.approx(ROOM / 980)] * 4


def test_a_map_of_40_by_25_cells_is_cut_into_eight_tiles_from_the_top_left() -> None:
    tiles = cut(40, 25, size=14, overlap=3, cell_size_px=70, max_px=2000)

    assert [(t.number, t.x, t.y) for t in tiles] == [
        (1, 0, 0),
        (2, 9, 0),
        (3, 17, 0),
        (4, 26, 0),
        (5, 0, 11),
        (6, 9, 11),
        (7, 17, 11),
        (8, 26, 11),
    ]


def test_a_map_no_larger_than_one_tile_is_one_tile_the_whole_map() -> None:
    assert cut(14, 14, size=14, overlap=3, cell_size_px=70, max_px=2000) == (
        whole_map(14, 14, 70, 2000),
    )
    assert cut(9, 6, size=14, overlap=3, cell_size_px=70, max_px=2000) == (
        whole_map(9, 6, 70, 2000),
    )


def test_a_map_one_cell_larger_than_a_tile_is_cut_in_that_direction_only() -> None:
    tiles = cut(15, 14, size=14, overlap=3, cell_size_px=70, max_px=2000)

    assert [(t.number, t.x, t.y, t.width, t.height) for t in tiles] == [
        (1, 0, 0, 14, 14),
        (2, 1, 0, 14, 14),
    ]


def test_a_map_narrower_than_a_tile_is_cut_along_its_length_at_its_own_width() -> None:
    """The map of 700 by 6000 pixels of the hand-over tests: 7 by 60 cells of 100 pixels."""
    tiles = cut(7, 60, size=14, overlap=3, cell_size_px=100, max_px=2000)

    assert [(t.number, t.x, t.y, t.width, t.height) for t in tiles] == [
        (number, 0, y, 7, 14) for number, y in enumerate((0, 9, 18, 28, 37, 46), start=1)
    ]
    assert [t.scale for t in tiles] == [pytest.approx(ROOM / 1400)] * 6


def test_every_cell_of_the_map_is_in_a_tile_and_no_tile_reaches_outside() -> None:
    for columns, rows in ((25, 25), (40, 25), (60, 34), (15, 14), (7, 60), (1, 1)):
        tiles = cut(columns, rows, size=14, overlap=3, cell_size_px=70, max_px=2000)
        covered = {
            (x, y)
            for t in tiles
            for x in range(t.x, t.x + t.width)
            for y in range(t.y, t.y + t.height)
        }
        assert covered == {(x, y) for x in range(columns) for y in range(rows)}
        assert [t.number for t in tiles] == list(range(1, len(tiles) + 1))
