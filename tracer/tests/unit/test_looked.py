"""What an ending skipped, measured (orchestrated trace, T037a; spec FR-019a).

Pure: pictures are made here, and items are points in cells of the whole map.
"""

import io
from typing import Any, cast

import pytest
from PIL import Image

from tracer.fixed import VIEW_MARGIN_PX
from tracer.maps.images import CellRange, numbered_picture
from tracer.team.checks import Bounds
from tracer.team.looked import (
    Area,
    Double,
    NearMiss,
    areas,
    cells_touched,
    close_scale,
    close_side,
    doubles,
    near_misses,
    not_seen,
    pixels_per_cell,
    seen_closely,
)

MAP = Bounds(0, 0, 10, 8)
approx = cast(Any, pytest.approx)


def picture(width: int, height: int, shown: CellRange, *, max_px: int = 2000) -> bytes:
    """A numbered picture as a model of the team receives it."""
    made = numbered_picture(Image.new("RGB", (width, height)), shown, grid=True, max_px=max_px)
    out = io.BytesIO()
    made.save(out, format="PNG")
    return out.getvalue()


# --- how closely a picture shows its cells ----------------------------------------------------


def test_a_picture_shows_its_cells_at_its_pixels_between_the_margins_per_cell() -> None:
    assert pixels_per_cell(picture(400, 300, CellRange(0, 0, 4, 3)), CellRange(0, 0, 4, 3)) == 100
    assert pixels_per_cell(picture(800, 600, CellRange(2, 1, 4, 3)), CellRange(2, 1, 4, 3)) == 200


def test_a_picture_reduced_for_the_model_is_measured_as_reduced() -> None:
    shown = CellRange(0, 0, 40, 30)
    room = 1000 - 2 * VIEW_MARGIN_PX

    assert pixels_per_cell(picture(4000, 3000, shown, max_px=1000), shown) == approx(
        room / 40, abs=0.05
    )


def test_the_coarser_of_the_two_directions_counts() -> None:
    shown = CellRange(0, 0, 4, 6)

    assert pixels_per_cell(picture(400, 300, shown), shown) == 50


def test_what_is_not_a_png_or_shows_no_cell_is_refused() -> None:
    with pytest.raises(ValueError):
        pixels_per_cell(b"not a picture", CellRange(0, 0, 4, 3))
    with pytest.raises(ValueError):
        pixels_per_cell(picture(400, 300, CellRange(0, 0, 4, 3)), CellRange(0, 0, 0, 3))


# --- the cells an item holds or touches -------------------------------------------------------


def test_a_light_source_holds_its_cell() -> None:
    assert cells_touched(((2.5, 1.5),)) == {(2, 1)}


def test_a_point_on_a_line_or_a_corner_touches_every_cell_beside_it() -> None:
    assert cells_touched(((2.0, 1.5),)) == {(1, 1), (2, 1)}
    assert cells_touched(((2.0, 1.0),)) == {(1, 0), (2, 0), (1, 1), (2, 1)}


def test_a_wall_inside_cells_holds_each_cell_it_passes_through() -> None:
    assert cells_touched(((0.5, 0.5), (3.5, 0.5))) == {(0, 0), (1, 0), (2, 0), (3, 0)}
    assert cells_touched(((0.5, 0.5), (0.5, 2.5))) == {(0, 0), (0, 1), (0, 2)}


def test_a_wall_on_a_grid_line_touches_the_cells_on_both_sides() -> None:
    assert cells_touched(((1.0, 2.0), (3.0, 2.0))) == {
        (column, row) for column in range(0, 4) for row in (1, 2)
    }


def test_a_diagonal_wall_holds_only_the_cells_along_it() -> None:
    assert cells_touched(((0.25, 0.25), (2.75, 2.75))) == {
        (0, 0),
        (1, 1),
        (2, 2),
        # Through the two corners it touches their four cells.
        (0, 1),
        (1, 0),
        (1, 2),
        (2, 1),
    }
    assert cells_touched(((0.1, 0.4), (2.9, 0.6))) == {(0, 0), (1, 0), (2, 0)}


def test_the_order_of_a_walls_ends_does_not_matter() -> None:
    assert cells_touched(((3.5, 2.5), (0.5, 0.5))) == cells_touched(((0.5, 0.5), (3.5, 2.5)))


# --- seen closely -----------------------------------------------------------------------------


def test_a_cell_is_seen_when_a_close_picture_shows_its_middle() -> None:
    looks = [CellRange(2, 1, 3, 2)]

    assert seen_closely((2, 1), looks) and seen_closely((4, 2), looks)
    assert not seen_closely((5, 2), looks) and not seen_closely((1, 1), looks)
    assert seen_closely((2, 1), [CellRange(2.4, 1.4, 1, 1)])
    assert not seen_closely((2, 1), [CellRange(2.6, 1.0, 1, 1)])
    assert not seen_closely((2, 1), [])


def test_the_cells_not_seen_are_those_of_items_inside_the_tile_that_no_close_look_showed() -> None:
    items = [((0.5, 0.5), (3.5, 0.5)), ((7.5, 6.5),)]
    looks = [CellRange(0, 0, 2, 2)]

    assert not_seen(items, looks, MAP) == {(2, 0), (3, 0), (7, 6)}
    assert not_seen(items, [*looks, CellRange(2, 0, 8, 8)], MAP) == set()
    assert not_seen([], looks, MAP) == set()


def test_cells_outside_the_tile_are_not_the_conversations_to_look_at() -> None:
    wall = ((1.5, 0.5), (6.5, 0.5))

    assert not_seen([wall], [], Bounds(3, 0, 2, 2)) == {(3, 0), (4, 0)}
    assert not_seen([((9.5, 7.5), (12.0, 7.5))], [], MAP) == {(9, 7)}


# --- the areas, as a short list ---------------------------------------------------------------


def test_cells_that_touch_are_one_area_the_rectangle_around_them() -> None:
    assert areas({(2, 0), (3, 0), (4, 1)}, [], side=19) == [Area(2, 0, 3, 2)]
    assert areas(set(), [], side=19) == []


def test_cells_apart_are_areas_apart_from_the_top_then_the_left() -> None:
    cells = {(7, 6), (0, 0), (1, 0), (2, 0), (0, 5), (9, 0)}

    assert areas(cells, [], side=19) == [
        Area(0, 0, 3, 1),
        Area(9, 0, 1, 1),
        Area(0, 5, 1, 1),
        Area(7, 6, 1, 1),
    ]


def test_the_areas_that_hold_the_most_items_come_first() -> None:
    """Three light sources in one cell at the bottom, one wall through three cells at the
    top: the cell is first, though it is the smaller."""
    wall = ((0.5, 0.5), (2.5, 0.5))
    lights = [((7.2, 6.2),), ((7.5, 6.5),), ((7.8, 6.8),)]
    cells = {(0, 0), (1, 0), (2, 0), (7, 6)}

    assert areas(cells, [wall, *lights], side=19) == [Area(7, 6, 1, 1), Area(0, 0, 3, 1)]


def test_an_item_counts_for_an_area_only_by_the_cells_of_the_area() -> None:
    """The wall touches the first area only in cells that were seen: it counts for neither."""
    wall = ((3.5, 0.5), (5.5, 0.5))
    light = ((9.5, 0.5),)

    assert areas({(0, 0), (9, 0)}, [wall, light], side=19) == [Area(9, 0, 1, 1), Area(0, 0, 1, 1)]


def test_a_group_larger_than_one_picture_shows_is_cut_into_areas_that_fit() -> None:
    """A row of 10 cells, 4 to a picture: three areas, none longer than 4."""
    row = {(column, 2) for column in range(10)}

    found = areas(row, [], side=4)

    assert found == [Area(0, 2, 4, 1), Area(4, 2, 3, 1), Area(7, 2, 3, 1)]
    assert all(area.columns <= 4 and area.rows <= 4 for area in found)


def test_a_group_is_cut_both_ways_and_each_area_holds_only_its_cells() -> None:
    """An L of 5 by 5 cells with 3 to a picture: the corner without a cell gives no area,
    and each area is the rectangle around the cells it holds."""
    shape = {(0, row) for row in range(5)} | {(column, 4) for column in range(5)}

    found = areas(shape, [], side=3)

    assert found == [Area(0, 0, 1, 3), Area(0, 3, 3, 2), Area(3, 4, 2, 1)]
    covered = {
        (area.x + dx, area.y + dy)
        for area in found
        for dx in range(area.columns)
        for dy in range(area.rows)
    }
    assert shape <= covered


def test_a_picture_of_one_cell_cuts_every_cell_apart() -> None:
    assert areas({(0, 0), (1, 0)}, [], side=1) == [Area(0, 0, 1, 1), Area(1, 0, 1, 1)]


# --- the scale to ask for, and what one picture shows at it -----------------------------------


@pytest.mark.parametrize(
    ("cell_px", "closeness", "scale"),
    [
        (100, 100, 1.0),
        (140, 100, 1.0),
        (70, 100, 1.5),
        (50, 100, 2.0),
        (64, 100, 1.6),
        (30, 100, 3.4),
    ],
)
def test_the_scale_to_ask_for_is_the_least_that_is_close_rounded_up_to_a_tenth(
    cell_px: int, closeness: int, scale: float
) -> None:
    found = close_scale(cell_px, closeness, largest=8)

    assert found == scale
    assert cell_px * found >= closeness
    assert found == 1.0 or cell_px * (found - 0.1) < closeness


def test_the_scale_is_never_beyond_the_largest_enlargement() -> None:
    assert close_scale(12, 100, largest=8) == 8.0


def test_one_picture_shows_closely_the_cells_that_fit_it_at_the_closeness() -> None:
    """A picture of 2,000 pixels less its margins has room for 19 cells of 100 pixels."""
    room = 2000 - 2 * VIEW_MARGIN_PX

    assert close_side(70, 1.5, 100, room_px=room, largest_px=4096) == 19
    assert close_side(70, 1.5, 150, room_px=room, largest_px=4096) == 12


def test_one_picture_is_no_larger_than_the_toolboxs_largest() -> None:
    """A cell of 100 pixels at scale 4 is 400: ten of them fit a picture of 4,096."""
    assert close_side(100, 4.0, 100, room_px=10_000, largest_px=4096) == 10


def test_one_picture_shows_at_least_one_cell() -> None:
    assert close_side(100, 8.0, 5000, room_px=1936, largest_px=500) == 1


def test_an_area_of_the_side_is_seen_closely_in_one_picture_at_the_scale() -> None:
    """The two together: a picture of the largest area at the scale stated is close."""
    cell_px, closeness, max_px = 70, 100, 2000
    scale = close_scale(cell_px, closeness, largest=8)
    side = close_side(
        cell_px, scale, closeness, room_px=max_px - 2 * VIEW_MARGIN_PX, largest_px=4096
    )
    shown = CellRange(0, 0, side, side)
    size = round(side * cell_px * scale)

    assert pixels_per_cell(picture(size, size, shown, max_px=max_px), shown) >= closeness


def test_an_area_says_its_range_of_columns_and_rows() -> None:
    assert Area(2, 0, 3, 2).text == "columns 2 to 5, rows 0 to 2"


# --- ends that nearly meet --------------------------------------------------------------------

WITHIN = {"within": 0.15, "touching": 1e-6}


def test_an_end_close_to_another_wall_without_touching_it_is_a_near_miss() -> None:
    a = ("a", (0.0, 0.0), (4.0, 0.0))
    b = ("b", (4.1, 0.0), (4.1, 3.0))

    assert near_misses([a, b], [a, b], [], **WITHIN) == [
        NearMiss("a", (4.0, 0.0), "b", approx(0.1)),
        NearMiss("b", (4.1, 0.0), "a", approx(0.1)),
    ]


def test_an_end_near_the_middle_of_a_wall_is_one_too() -> None:
    long = ("long", (0.0, 2.0), (6.0, 2.0))
    stub = ("stub", (3.0, 0.0), (3.0, 1.9))

    assert near_misses([stub], [long, stub], [], **WITHIN) == [
        NearMiss("stub", (3.0, 1.9), "long", approx(0.1))
    ]


def test_an_end_that_touches_a_wall_or_a_portal_is_connected() -> None:
    a = ("a", (0.0, 0.0), (4.0, 0.0))
    b = ("b", (4.0, 0.0), (4.0, 3.0))
    c = ("c", (4.1, 0.0), (8.0, 0.0))
    door = ("door", (4.0, 3.0), (4.0, 4.0))
    after = ("after", (4.0, 4.1), (4.0, 6.0))

    found = near_misses([a, b, after], [a, b, c, after], [door], **WITHIN)

    # a and b meet; the lower end of b is on the door; c is not ours; after is near no wall.
    assert found == []
    assert near_misses([c], [a, b, c], [], **WITHIN) == [
        NearMiss("c", (4.1, 0.0), "a", approx(0.1))
    ]


def test_an_end_farther_than_the_distance_or_exactly_at_it() -> None:
    a = ("a", (0.0, 0.0), (4.0, 0.0))

    assert near_misses([a], [a, ("far", (4.2, 0.0), (4.2, 3.0))], [], **WITHIN) == []
    at = ("at", (4.25, 0.0), (4.25, 3.0))
    assert near_misses([a], [a, at], [], within=0.25, touching=1e-6) == [
        NearMiss("a", (4.0, 0.0), "at", 0.25)
    ]


def test_the_nearest_wall_is_named_and_a_wall_alone_has_no_near_miss() -> None:
    a = ("a", (0.0, 0.0), (4.0, 0.0))
    near = ("near", (4.05, -1.0), (4.05, 1.0))
    nearer = ("nearer", (4.0, 0.02), (4.0, 2.0))

    assert near_misses([a], [a, near, nearer], [], **WITHIN) == [
        NearMiss("a", (4.0, 0.0), "nearer", approx(0.02))
    ]
    assert near_misses([a], [a], [], **WITHIN) == []


# --- doubles ----------------------------------------------------------------------------------

D = {"within": 0.15}


def test_two_walls_that_overlap_along_their_length_are_a_double() -> None:
    walls = [("a", (0.0, 1.0), (5.0, 1.0)), ("b", (3.0, 1.0), (8.0, 1.0))]

    assert doubles(walls, [], **D) == [Double("walls", "a", "b", (3.0, 1.0), (5.0, 1.0), 2.0)]


def test_a_wall_lying_within_another_is_a_double_whichever_is_first() -> None:
    long, short = ("long", (0.0, 1.0), (5.0, 1.0)), ("short", (2.0, 1.0), (3.0, 1.0))

    assert doubles([long, short], [], **D) == [
        Double("walls", "long", "short", (2.0, 1.0), (3.0, 1.0), 1.0)
    ]
    assert doubles([short, long], [], **D) == [
        Double("walls", "short", "long", (2.0, 1.0), (3.0, 1.0), 1.0)
    ]


def test_walls_side_by_side_within_the_distance_are_a_double_and_beyond_it_are_not() -> None:
    a = ("a", (0.0, 1.0), (5.0, 1.0))

    (found,) = doubles([a, ("b", (5.0, 1.1), (1.0, 1.1))], [], **D)
    assert (found.first, found.second, found.a, found.b) == ("a", "b", (1.0, 1.0), (5.0, 1.0))
    assert found.length == approx(4.0)
    assert doubles([a, ("b", (5.0, 1.2), (1.0, 1.2))], [], **D) == []
    assert len(doubles([a, ("b", (5.0, 1.2), (1.0, 1.2))], [], within=0.2)) == 1


@pytest.mark.parametrize(
    "other",
    [
        ("corner", (5.0, 1.0), (5.0, 4.0)),
        ("crossing", (2.0, 0.0), (2.0, 3.0)),
        ("slanted", (1.0, 0.0), (3.0, 2.0)),
        ("onwards", (5.0, 1.0), (9.0, 1.0)),
        ("tee", (2.0, 1.0), (2.0, 3.0)),
        ("beside", (0.0, 2.0), (5.0, 2.0)),
        ("after a gap", (6.0, 1.1), (9.0, 1.1)),
    ],
    ids=lambda other: other[0],
)
def test_walls_that_meet_cross_or_go_on_are_no_double(other: Any) -> None:
    assert doubles([("a", (0.0, 1.0), (5.0, 1.0)), other], [], **D) == []


def test_an_overlap_no_longer_than_the_distance_is_no_double() -> None:
    """Ends that overrun one another by the tolerance are a joint, not a double."""
    a = ("a", (0.0, 1.0), (5.0, 1.0))

    assert doubles([a, ("b", (4.85, 1.0), (9.0, 1.0))], [], **D) == []
    assert len(doubles([a, ("b", (4.8, 1.0), (9.0, 1.0))], [], **D)) == 1


def test_a_wall_at_a_shallow_slant_is_a_double_only_where_both_ends_of_the_stretch_are_near() -> (
    None
):
    a = ("a", (0.0, 1.0), (10.0, 1.0))

    assert len(doubles([a, ("b", (4.0, 0.9), (6.0, 1.1))], [], **D)) == 1
    assert doubles([a, ("b", (4.0, 0.5), (6.0, 1.5))], [], **D) == []


def test_two_portals_that_overlap_are_a_double() -> None:
    portals = [("p1", (1.0, 2.0), (2.0, 2.0)), ("p2", (1.5, 2.0), (2.5, 2.0))]

    assert doubles([], portals, **D) == [Double("portals", "p1", "p2", (1.5, 2.0), (2.0, 2.0), 0.5)]


def test_portals_end_to_end_on_one_line_are_one_door_in_two_pieces() -> None:
    """The castle's hall door: a portal of each tile, meeting at the seam."""
    portals = [("p1", (1.0, 2.0), (2.0, 2.0)), ("p2", (2.0, 2.0), (3.0, 2.0))]

    assert doubles([], portals, **D) == [
        Double("portals_end_to_end", "p1", "p2", (2.0, 2.0), (2.0, 2.0), 0.0)
    ]


def test_ends_within_the_distance_touch_and_a_far_end_a_little_off_the_line_is_on_it() -> None:
    """As the castle's was placed: (13.2, 10.0) to (14, 10.0), then (14, 10.0) to (15, 10.1)."""
    first = ("a", (13.2, 10.0), (14.0, 10.0))

    (found,) = doubles([], [first, ("b", (15.0, 10.1), (14.1, 10.0))], **D)

    assert (found.kind, found.first, found.second) == ("portals_end_to_end", "a", "b")
    assert (found.a, found.b, found.length) == ((14.0, 10.0), (14.1, 10.0), 0.0)


@pytest.mark.parametrize(
    "other",
    [
        ("corner", (2.0, 2.0), (2.0, 3.0)),
        ("slanted", (2.0, 2.0), (3.0, 2.5)),
        ("apart", (2.2, 2.0), (3.0, 2.0)),
        ("beside", (2.0, 2.3), (3.0, 2.3)),
    ],
    ids=lambda other: other[0],
)
def test_portals_that_meet_at_a_corner_or_lie_apart_are_not_end_to_end(other: Any) -> None:
    assert doubles([], [("p1", (1.0, 2.0), (2.0, 2.0)), other], **D) == []


def test_portals_that_overlap_are_told_once_as_overlapping() -> None:
    portals = [("p1", (1.0, 2.0), (2.0, 2.0)), ("p2", (1.5, 2.0), (2.5, 2.0))]

    assert [d.kind for d in doubles([], portals, **D)] == ["portals"]


def test_walls_end_to_end_are_never_told() -> None:
    walls = [("a", (1.0, 2.0), (2.0, 2.0)), ("b", (2.0, 2.0), (3.0, 2.0))]

    assert doubles(walls, [], **D) == []


def test_a_portal_lying_on_a_wall_is_a_double_named_portal_first() -> None:
    """The tavern's tile 4: a wall drawn over a door an earlier tile had placed."""
    wall = ("w-s4", (12.95, 20.0), (11.0, 20.0))
    door = ("door-s1", (11.5, 20.0), (12.5, 20.0))

    (found,) = doubles([wall], [door], **D)

    assert found == Double("portal_on_wall", "door-s1", "w-s4", (11.5, 20.0), (12.5, 20.0), 1.0)


def test_a_portal_in_the_opening_of_a_wall_is_no_double() -> None:
    """As ``open_wall`` leaves it: the pieces end where the portal begins and ends."""
    pieces = [("w.1", (0.0, 1.0), (2.0, 1.0)), ("w.2", (3.0, 1.0), (5.0, 1.0))]

    assert doubles(pieces, [("door", (2.0, 1.0), (3.0, 1.0))], **D) == []


def test_doubles_are_given_walls_first_then_portals_then_portals_on_walls() -> None:
    walls = [("a", (0.0, 1.0), (5.0, 1.0)), ("b", (3.0, 1.0), (8.0, 1.0))]
    portals = [
        ("p1", (1.0, 1.0), (2.0, 1.0)),
        ("p2", (1.5, 1.0), (2.5, 1.0)),
        ("p3", (2.5, 1.0), (2.9, 1.0)),
    ]

    found = doubles(walls, portals, **D)

    assert [(d.kind, d.first, d.second) for d in found] == [
        ("walls", "a", "b"),
        ("portals", "p1", "p2"),
        ("portal_on_wall", "p1", "a"),
        ("portal_on_wall", "p2", "a"),
        ("portal_on_wall", "p3", "a"),
        ("portals_end_to_end", "p2", "p3"),
    ]


def test_nothing_placed_has_no_double() -> None:
    assert doubles([], [], **D) == []
    assert doubles([("a", (0.0, 1.0), (5.0, 1.0))], [], **D) == []
