"""Opening a wall (orchestrated trace, T024; research R10; spec FR-027, FR-029, SC-005).

The agent names a wall and the two ends of an opening. Code puts each named end onto the
wall's line, cuts the wall there and puts a portal between the cut points. Every expected
number below was worked out by hand and is stated in the test, so that the cut can be
checked on paper.

A cut point that the arithmetic can land on only within a rounding error is compared with
``approx``; that pieces and portal **meet** is compared exactly, bit for bit, since they are
given the very same numbers.
"""

import itertools

import pytest

from tracer.team.opening import Opening, Refused, open_wall, piece_ids

TOLERANCE = 0.25
A, B = (2.0, 3.0), (10.0, 3.0)
"""A horizontal wall, 8 cells long."""


def cut(p: tuple[float, float], q: tuple[float, float], tolerance: float = TOLERANCE) -> Opening:
    opening = open_wall(A, B, p, q, tolerance)
    assert isinstance(opening, Opening), opening
    return opening


def refused(
    p: tuple[float, float],
    q: tuple[float, float],
    a: tuple[float, float] = A,
    b: tuple[float, float] = B,
    tolerance: float = TOLERANCE,
) -> str:
    result = open_wall(a, b, p, q, tolerance)
    assert isinstance(result, Refused), result
    return result.cause


def assert_meets_exactly(a: tuple[float, float], b: tuple[float, float], opening: Opening) -> None:
    """SC-005: no gap and no overlap. Walking from ``a`` to ``b`` over the pieces and the
    portal, each part starts at the very point where the one before ended."""
    parts = [*opening.pieces[:1], opening.portal, *opening.pieces[1:]]
    if len(opening.pieces) == 1 and opening.portal[0] == a:
        parts = [opening.portal, opening.pieces[0]]
    assert parts[0][0] == a and parts[-1][1] == b
    for before, after in itertools.pairwise(parts):
        assert before[1] == after[0]
    for start, end in parts:
        assert start != end, "no part of zero length"


# --- an opening in the middle -----------------------------------------------------------------


def test_an_opening_in_the_middle_leaves_two_pieces_and_a_portal_between_them() -> None:
    """Wall (2,3)-(10,3). The named ends (4, 3.1) and (6, 2.9) are 0.1 off the line; put onto
    it they are (4, 3) and (6, 3)."""
    opening = cut((4.0, 3.1), (6.0, 2.9))

    assert opening.pieces == (((2.0, 3.0), (4.0, 3.0)), ((6.0, 3.0), (10.0, 3.0)))
    assert opening.portal == ((4.0, 3.0), (6.0, 3.0))
    assert_meets_exactly(A, B, opening)


def test_the_order_in_which_the_two_ends_are_named_does_not_matter() -> None:
    assert cut((6.0, 2.9), (4.0, 3.1)) == cut((4.0, 3.1), (6.0, 2.9))


def test_a_wall_given_from_right_to_left_is_cut_in_its_own_direction() -> None:
    """Wall (10,3)-(2,3), the same line the other way: the first piece starts at its ``a``."""
    opening = open_wall(B, A, (4.0, 3.0), (6.0, 3.0), TOLERANCE)

    assert isinstance(opening, Opening)
    assert opening.pieces == (((10.0, 3.0), (6.0, 3.0)), ((4.0, 3.0), (2.0, 3.0)))
    assert opening.portal == ((6.0, 3.0), (4.0, 3.0))
    assert_meets_exactly(B, A, opening)


# --- an opening at one end --------------------------------------------------------------------


def test_an_opening_at_one_end_leaves_one_piece() -> None:
    """The named end (1.9, 3) lies 0.1 beyond the wall's end (2, 3), within the tolerance: it
    is brought back to that end. The other is (4, 3). No piece of zero length is made."""
    opening = cut((1.9, 3.0), (4.0, 3.0))

    assert opening.portal == ((2.0, 3.0), (4.0, 3.0))
    assert opening.pieces == (((4.0, 3.0), (10.0, 3.0)),)
    assert_meets_exactly(A, B, opening)


def test_an_opening_at_the_other_end_leaves_the_other_piece() -> None:
    """Named ends (7, 3) and (10.25, 3): the second is 0.25 beyond (10, 3), exactly the
    tolerance, which is still accepted."""
    opening = cut((7.0, 3.0), (10.25, 3.0))

    assert opening.pieces == (((2.0, 3.0), (7.0, 3.0)),)
    assert opening.portal == ((7.0, 3.0), (10.0, 3.0))
    assert_meets_exactly(A, B, opening)


def test_an_end_named_exactly_at_the_walls_end_makes_no_piece_there() -> None:
    opening = cut((2.0, 3.0), (5.0, 3.0))

    assert opening.pieces == (((5.0, 3.0), (10.0, 3.0)),)
    assert opening.portal == ((2.0, 3.0), (5.0, 3.0))


# --- an opening over the whole wall -----------------------------------------------------------


def test_an_opening_over_the_whole_wall_leaves_no_piece() -> None:
    """Named ends (2, 3) and (10.2, 3): the wall's own end, and 0.2 beyond the other."""
    opening = cut((2.0, 3.0), (10.2, 3.0))

    assert opening.pieces == ()
    assert opening.portal == ((2.0, 3.0), (10.0, 3.0))
    assert_meets_exactly(A, B, opening)


# --- an opening on a diagonal -----------------------------------------------------------------


def test_an_opening_on_a_diagonal_is_put_onto_the_walls_line() -> None:
    """Wall (0,0)-(8,6): length 10, direction (0.8, 0.6), normal (-0.6, 0.8).

    First named end: the point at 3 cells along, (2.4, 1.8), moved 0.1 off the line along the
    normal: (2.4 - 0.06, 1.8 + 0.08) = (2.34, 1.88). Put back onto the line it is (2.4, 1.8):
    (2.34 * 8 + 1.88 * 6) / 100 = (18.72 + 11.28) / 100 = 0.3 of the way.

    Second named end: (5.6, 4.2), on the line, 7 cells along: (5.6 * 8 + 4.2 * 6) / 100 = 0.7.
    """
    a, b = (0.0, 0.0), (8.0, 6.0)

    opening = open_wall(a, b, (2.34, 1.88), (5.6, 4.2), TOLERANCE)

    assert isinstance(opening, Opening)
    near, far = opening.portal
    assert near == pytest.approx((2.4, 1.8), abs=1e-12)
    assert far == pytest.approx((5.6, 4.2), abs=1e-12)
    assert opening.pieces == ((a, near), (far, b))
    assert_meets_exactly(a, b, opening)


def test_an_opening_on_a_vertical_wall() -> None:
    """Wall (5,1)-(5,9). Named ends (5.2, 3) and (4.9, 6): put onto the line, (5, 3) and
    (5, 6)."""
    a, b = (5.0, 1.0), (5.0, 9.0)

    opening = open_wall(a, b, (5.2, 3.0), (4.9, 6.0), TOLERANCE)

    assert isinstance(opening, Opening)
    assert opening.pieces == (((5.0, 1.0), (5.0, 3.0)), ((5.0, 6.0), (5.0, 9.0)))
    assert opening.portal == ((5.0, 3.0), (5.0, 6.0))
    assert_meets_exactly(a, b, opening)


# --- every coordinate is one the wall or the cut gave -----------------------------------------


@pytest.mark.parametrize(
    ("a", "b", "p", "q"),
    [
        ((0.1, 0.2), (7.3, 5.9), (2.0, 1.7), (5.1, 4.2)),
        ((1.0 / 3.0, 2.0 / 7.0), (9.7, 0.1), (3.0, 0.2), (6.0, 0.15)),
        ((12.5, 30.0), (0.3, 0.7), (9.0, 21.5), (4.0, 9.6)),
    ],
)
def test_pieces_and_portal_share_their_ends_bit_for_bit_on_awkward_numbers(
    a: tuple[float, float], b: tuple[float, float], p: tuple[float, float], q: tuple[float, float]
) -> None:
    opening = open_wall(a, b, p, q, tolerance=0.5)

    assert isinstance(opening, Opening) and len(opening.pieces) == 2
    assert_meets_exactly(a, b, opening)
    # The wall's own ends are kept as they were, not recomputed.
    assert opening.pieces[0][0] is a and opening.pieces[1][1] is b


# --- each refusal -----------------------------------------------------------------------------


def test_an_end_farther_from_the_wall_than_the_tolerance_is_refused() -> None:
    """(4, 3.3) is 0.3 from the line, above the tolerance of 0.25."""
    cause = refused((4.0, 3.3), (6.0, 3.0))

    assert "0.3 cells from the wall" in cause and "0.25" in cause
    assert "(4.0, 3.3)" in cause


def test_an_end_exactly_at_the_tolerance_from_the_wall_is_accepted() -> None:
    opening = cut((4.0, 3.25), (6.0, 2.75))

    assert opening.portal == ((4.0, 3.0), (6.0, 3.0))


def test_an_end_beyond_the_walls_end_by_more_than_the_tolerance_is_refused() -> None:
    """(1.7, 3) is 0.3 beyond the end (2, 3); (10.5, 3) is 0.5 beyond (10, 3)."""
    before = refused((1.7, 3.0), (6.0, 3.0))
    after = refused((4.0, 3.0), (10.5, 3.0))

    assert "beyond the end (2.0, 3.0)" in before and "0.3 cells" in before
    assert "beyond the end (10.0, 3.0)" in after and "0.5 cells" in after


def test_two_ends_that_come_to_the_same_point_on_the_wall_are_refused() -> None:
    """(4, 3) and (4, 3.1) are both put onto (4, 3)."""
    assert "the same point" in refused((4.0, 3.0), (4.0, 3.1))


def test_two_ends_both_brought_back_to_the_same_end_of_the_wall_are_refused() -> None:
    assert "the same point" in refused((1.9, 3.0), (1.8, 3.1))


def test_a_tolerance_of_nothing_accepts_only_ends_on_the_wall() -> None:
    assert cut((4.0, 3.0), (6.0, 3.0), tolerance=0.0).portal == ((4.0, 3.0), (6.0, 3.0))
    assert "from the wall" in refused((4.0, 3.001), (6.0, 3.0), tolerance=0.0)


def test_a_wall_of_no_length_cannot_be_opened() -> None:
    assert "no length" in refused((4.0, 3.0), (5.0, 3.0), a=(4.0, 3.0), b=(4.0, 3.0))


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_an_end_that_is_no_number_is_refused(bad: float) -> None:
    assert "not a finite number" in refused((bad, 3.0), (6.0, 3.0))


# --- the names of the pieces ------------------------------------------------------------------


def never(_: str) -> bool:
    return False


def test_the_pieces_are_named_after_the_wall() -> None:
    assert piece_ids("w7", 2, never) == ("w7.1", "w7.2")
    assert piece_ids("w7", 1, never) == ("w7.1",)
    assert piece_ids("w7", 0, never) == ()


def test_a_name_already_used_gets_a_further_suffix() -> None:
    """A piece of a piece: ``w7.1`` opened again gives ``w7.1.1`` and ``w7.1.2``; and when
    ``w7.1`` is already used for something else, the piece of ``w7`` is ``w7.1.1``."""
    used = {"w7.1", "w7.2", "w7.2.1"}

    assert piece_ids("w7.1", 2, never) == ("w7.1.1", "w7.1.2")
    assert piece_ids("w7", 2, used.__contains__) == ("w7.1.1", "w7.2.1.1")


def test_the_two_pieces_never_get_the_same_name() -> None:
    assert piece_ids("w", 2, {"w.2"}.__contains__) == ("w.1", "w.2.1")
    assert piece_ids("w", 2, {"w.1", "w.2", "w.1.1"}.__contains__) == ("w.1.1.1", "w.2.1")


def test_a_name_that_would_be_longer_than_an_identifier_may_be_is_refused() -> None:
    long = "x" * 63

    assert piece_ids("x" * 62, 2, never) == ("x" * 62 + ".1", "x" * 62 + ".2")
    assert piece_ids(long, 1, never) is None
