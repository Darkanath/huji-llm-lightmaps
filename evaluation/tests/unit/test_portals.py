"""Portals (research R6, R7; data-model.md section 5, "Portals and light sources").

The reference portal of most tests is the doorway from (2, 0) to (3, 0), 1 cell long. The
portal distance, the wall distance and the length tolerance are 0.25 and the blocked share
0.5 unless a test says otherwise. Every expected value is worked out by hand in the comment
beside it.
"""

import math

import pytest

from evaluation.geometry import Piece
from evaluation.items import Portal
from evaluation.portals import Blocked, pair_distance, score_portals
from tests.support import piece, scoring

DOOR = piece(2, 0, 3, 0)
ACROSS = piece(0, 0, 5, 0)
"""A traced wall drawn across the doorway."""


def portals(*pieces: Piece) -> list[Portal]:
    return [Portal(p, f"p{i}") for i, p in enumerate(pieces, 1)]


# --- May match, and the distance of a pair (R6) -----------------------------------------


def test_the_distance_of_a_pair_is_the_mean_of_the_four_end_distances() -> None:
    # The traced portal runs from (2, 0) to (3, 0.25). Its ends are 0 and 0.25 from the
    # door. The door's end (2, 0) is on it; the door's end (3, 0) is 0.25 / sqrt(1 + 0.25^2)
    # from its line (the foot falls on the piece, at 1 / 1.0625 of its length).
    expected = (0 + 0.25 + 0 + 0.25 / math.sqrt(1.0625)) / 4
    got = pair_distance(DOOR, piece(2, 0, 3, 0.25), scoring())
    assert got is not None and math.isclose(got, expected, abs_tol=1e-12)


@pytest.mark.parametrize(
    ("traced", "matches"),
    [
        (piece(2, 0.25, 3, 0.25), True),  # each traced end 0.25 from the door: at the limit
        (piece(2, 0, 3, 0.26), False),  # one traced end 0.26 from the door
    ],
)
def test_each_traced_end_must_be_within_the_distance_of_the_reference_portal(
    traced: Piece, matches: bool
) -> None:
    assert (pair_distance(DOOR, traced, scoring()) is not None) is matches


@pytest.mark.parametrize(
    ("traced", "matches"),
    [
        (piece(2.25, 0, 3, 0), True),  # the door's end (2, 0) is 0.25 from the traced portal
        (piece(2.26, 0, 3, 0), False),  # 0.26
    ],
)
def test_each_reference_end_must_be_within_the_distance_of_the_traced_portal(
    traced: Piece, matches: bool
) -> None:
    # The lengths differ by up to 0.26 here; the tolerance is opened so only the ends decide.
    settings = scoring(portal_length_tolerance=1.0)
    assert (pair_distance(DOOR, traced, settings) is not None) is matches


@pytest.mark.parametrize(
    ("traced", "matches"),
    [
        (piece(2, 0, 3.25, 0), True),  # 0.25 longer than the door's 1: at the limit
        (piece(2, 0, 3.26, 0), False),
        (piece(2, 0, 2.75, 0), True),  # 0.25 shorter
        (piece(2, 0, 2.74, 0), False),
    ],
)
def test_the_lengths_may_differ_by_the_tolerance(traced: Piece, matches: bool) -> None:
    # The portal distance is opened to 1 cell so only the lengths decide.
    settings = scoring(portal_distance_cells=1.0)
    assert (pair_distance(DOOR, traced, settings) is not None) is matches


def test_the_tolerance_is_a_share_of_the_reference_portals_length() -> None:
    # Reference 2 cells, traced 1.5: they differ by 0.5, which is 0.25 of 2 and more than
    # 0.25 of 1.5.
    settings = scoring(portal_distance_cells=1.0)
    assert pair_distance(piece(0, 0, 2, 0), piece(0, 0, 1.5, 0), settings) is not None
    assert pair_distance(piece(0, 0, 1.5, 0), piece(0, 0, 2, 0), settings) is None


# --- The result -------------------------------------------------------------------------


def test_found_right_missing_and_extra() -> None:
    # Two reference doors. The first traced portal lies 0.1 beside the second door; the
    # second traced portal is 2 cells from any door.
    second = piece(5, 0, 6, 0)
    traced = portals(piece(5, 0.1, 6, 0.1), piece(8, 0, 9, 0))
    got = score_portals(portals(DOOR, second), traced, [], scoring())
    assert (got.reference, got.traced, got.matched) == (2, 2, 1)
    # By length: of the doors' 2 cells, the second's 1 cell is within 0.25 of the first
    # traced portal; of the traced 2 cells, that portal's 1 cell is within 0.25 of a door.
    assert (got.reference_length, got.traced_length) == (2.0, 2.0)
    assert (got.found_length, got.right_length) == (1.0, 1.0)
    assert (got.found, got.right) == (0.5, 0.5)
    assert got.missing == (DOOR,)
    assert got.extra == (Portal(piece(8, 0, 9, 0), "p2"),)
    assert got.blocked == ()


def test_nothing_placed_and_nothing_to_find() -> None:
    nothing_placed = score_portals(portals(DOOR), [], [], scoring())
    assert (nothing_placed.found, nothing_placed.right) == (0, None)
    nothing_to_find = score_portals([], portals(DOOR), [], scoring())
    assert (nothing_to_find.found, nothing_to_find.right) == (None, 0)


# --- Found and right by length (the owner's decision of T031) --------------------------


def test_one_traced_portal_over_two_reference_portals_finds_both_by_length() -> None:
    # The two doors (2, 0)-(3, 0) and (3, 0)-(4, 0), and one traced portal (2, 0)-(4, 0).
    # No pair may match (lengths 1 and 2 differ by 1, more than 0.25 of 1), so both doors
    # are missing and the traced portal is extra; but every point of each door lies on the
    # traced portal, and every point of it on a door: found 2 of 2, right 2 of 2.
    doors = portals(DOOR, piece(3, 0, 4, 0))
    got = score_portals(doors, portals(piece(2, 0, 4, 0)), [], scoring())
    assert got.matched == 0
    assert (got.found_length, got.right_length) == (2.0, 2.0)
    # Missing and extra follow the length: no length of either side is uncovered.
    assert (got.missing, got.extra) == ((), ())
    assert (got.found, got.right) == (1.0, 1.0)


def test_a_traced_door_slightly_shorter_than_the_reference_door() -> None:
    # The traced door (2.1, 0)-(2.8, 0) is 0.7 long: it differs from the door's 1 by 0.3,
    # more than 0.25, so the two do not match. Every point of the door lies within 0.25 of
    # it (x from 2 to 3 is at most 0.2 from [2.1, 2.8]), and all of it lies on the door:
    # found 1 of 1, right 0.7 of 0.7.
    got = score_portals(portals(DOOR), portals(piece(2.1, 0, 2.8, 0)), [], scoring())
    assert got.matched == 0
    # Neither missing nor extra: the 0.3 the traced door lacks is no uncovered length,
    # since the door's ends lie 0.1 and 0.2 beyond the traced one's, within 0.25.
    assert (got.missing, got.extra) == ((), ())
    assert got.found_length == 1.0
    assert math.isclose(got.right_length, 0.7, abs_tol=1e-12)
    assert got.found == 1.0
    assert got.right is not None and math.isclose(got.right, 1.0, abs_tol=1e-12)


def test_half_a_door_finds_the_door_as_far_as_the_portal_distance_reaches() -> None:
    # The traced portal (2, 0)-(2.5, 0): the door is within 0.25 of it from x 2 to 2.75.
    got = score_portals(portals(DOOR), portals(piece(2, 0, 2.5, 0)), [], scoring())
    assert got.found is not None and math.isclose(got.found, 0.75, abs_tol=1e-12)
    assert got.right == 1.0
    # The door beyond x 2.75 is missing; nothing of the traced portal is extra.
    assert got.missing == (piece(2.75, 0, 3, 0),)
    assert got.extra == ()


def test_a_traced_portal_drawn_twice_is_counted_once() -> None:
    # Both copies match nothing more: one matches the door, the other is extra; their length
    # on top of each other counts once.
    got = score_portals(portals(DOOR), portals(DOOR, DOOR), [], scoring())
    assert got.matched == 1
    assert (got.traced_length, got.right_length, got.right) == (1.0, 1.0, 1.0)
    assert got.extra == ()


def test_portals_of_no_length_are_nothing_to_find_and_nothing_placed() -> None:
    point = piece(2, 0, 2, 0)
    nothing_to_find = score_portals(portals(point), portals(DOOR), [], scoring())
    assert (nothing_to_find.reference_length, nothing_to_find.found) == (0.0, None)
    assert nothing_to_find.right == 0.0
    nothing_placed = score_portals(portals(DOOR), portals(point), [], scoring())
    assert (nothing_placed.traced_length, nothing_placed.right) == (0.0, None)
    assert nothing_placed.found == 0.0


def test_extra_is_the_traced_length_beyond_the_distance_with_its_portals_id() -> None:
    # The traced portal (2, 0)-(4, 0) over the door alone: within 0.25 of it up to x 3.25.
    got = score_portals(portals(DOOR), portals(piece(2, 0, 4, 0)), [], scoring())
    assert got.missing == ()
    assert got.extra == (Portal(piece(3.25, 0, 4, 0), "p1"),)


def test_a_traced_door_shorter_by_more_than_the_distance_at_one_end_leaves_that_end_missing() -> (
    None
):
    # The traced door (2, 0)-(2.6, 0) reaches the door's first end; the door is within 0.25
    # of it up to x 2.85, and its last 0.15 is missing.
    got = score_portals(portals(DOOR), portals(piece(2, 0, 2.6, 0)), [], scoring())
    assert len(got.missing) == 1
    missing = got.missing[0]
    assert math.isclose(missing.a.x, 2.85, abs_tol=1e-12) and missing.b == DOOR.b
    assert got.extra == ()


# --- Blocked (R7) -----------------------------------------------------------------------


def blocked(
    walls: list[Piece], traced: list[Portal] | None = None, **changed: float
) -> tuple[Blocked, ...]:
    return score_portals(portals(DOOR), traced or [], walls, scoring(**changed)).blocked


def test_a_wall_across_the_doorway_blocks_it() -> None:
    # The wall's part within 0.25 of the door is x in [1.75, 3.25]; on the door's line that
    # is [-0.25, 1.25], and between the door's ends [0, 1]: all of it.
    assert blocked([ACROSS]) == (Blocked(DOOR, 1.0),)


def test_walls_that_stop_at_both_jambs_do_not() -> None:
    # The last 0.25 of each wall is within 0.25 of the door, but on the door's line it
    # falls at [-0.25, 0] and [1, 1.25]: nothing between the door's ends.
    assert blocked([piece(0, 0, 2, 0), piece(3, 0, 5, 0)]) == ()


def test_a_wall_meeting_a_jamb_at_a_right_angle_does_not() -> None:
    # The wall's part within 0.25 of the door is y in [-0.25, 0.25] at x = 2: on the
    # door's line, the single point 0.
    assert blocked([piece(2, -1, 2, 1)]) == ()


def test_a_traced_portal_within_the_portal_distance_keeps_it_from_being_blocked() -> None:
    # Traced portals 2 cells long, too long to match the door, so the door is missing.
    # 0.25 beside it comes within the portal distance; 0.26 does not.
    assert blocked([ACROSS], portals(piece(2, 0.25, 4, 0.25))) == ()
    assert blocked([ACROSS], portals(piece(2, 0.26, 4, 0.26))) == (Blocked(DOOR, 1.0),)


def test_covering_at_and_just_under_the_blocked_share() -> None:
    # A wall from x = 0 that ends inside the doorway covers the door from 2 to its end.
    assert blocked([piece(0, 0, 2.5, 0)]) == (Blocked(DOOR, 0.5),)
    assert blocked([piece(0, 0, 2.49, 0)]) == ()


def test_covering_by_several_walls_is_counted_once() -> None:
    # From 2 to 2.5 and from 2.25 to 2.75: [0, 0.5] and [0.25, 0.75] of the door, 0.75
    # united, not 1.
    assert blocked([piece(0, 0, 2.5, 0), piece(2.25, 0, 2.75, 0)], blocked_share=0.75) == (
        Blocked(DOOR, 0.75),
    )


def test_a_matched_portal_is_not_blocked() -> None:
    assert blocked([ACROSS], portals(DOOR)) == ()


def test_a_portal_of_no_length_is_never_blocked() -> None:
    got = score_portals(portals(piece(2, 0, 2, 0)), [], [ACROSS], scoring())
    # It has no length to be missing, by length; and it is not blocked.
    assert got.missing == ()
    assert got.blocked == ()


@pytest.mark.parametrize(
    "wall",
    [
        piece(0, 1, 5, 1),  # 1 cell from the doorway: no part of it is within 0.25
        piece(2.5, 0, 2.5, 0),  # a wall of no length in the doorway: a point covers nothing
    ],
)
def test_a_wall_that_covers_nothing(wall: Piece) -> None:
    assert blocked([wall], blocked_share=0.01) == ()
