"""Walls (research R3, R4, R5; data-model.md section 5, table "Walls").

Lengths are in cells; an interval is distances along its piece from the piece's first end.
The wall distance is 0.25 and the step of walls off 0.01 unless a test says otherwise.
Every expected value is worked out by hand in the comment beside it.
"""

import math

import pytest

from evaluation.geometry import Piece
from evaluation.walls import Part, non_overlapping, score_walls
from tests.support import piece, scoring

TOLERANCE = 1e-9
REFERENCE = [piece(0, 0, 4, 0)]


def close(got: float | None, expected: float) -> bool:
    return got is not None and math.isclose(got, expected, abs_tol=1e-12)


# --- Non-overlapping pieces (R4) --------------------------------------------------------


@pytest.mark.parametrize(
    ("pieces", "expected"),
    [
        # Overlapping on one line, on [1, 3]: one piece over both.
        ([piece(0, 0, 3, 0), piece(1, 0, 4, 0)], [piece(0, 0, 4, 0)]),
        # The second drawn the other way round: the same.
        ([piece(0, 0, 3, 0), piece(4, 0, 1, 0)], [piece(0, 0, 4, 0)]),
        # One inside the other: the longer one.
        ([piece(0, 0, 4, 0), piece(1, 0, 2, 0)], [piece(0, 0, 4, 0)]),
        # End to end on one line: they touch, so they are one.
        ([piece(0, 0, 1.5, 0), piece(1.5, 0, 4, 0)], [piece(0, 0, 4, 0)]),
        # On one line with a gap between: two.
        ([piece(0, 0, 1, 0), piece(2, 0, 4, 0)], [piece(0, 0, 1, 0), piece(2, 0, 4, 0)]),
        # Crossing: not on one line.
        ([piece(0, 0, 4, 0), piece(2, -1, 2, 1)], [piece(0, 0, 4, 0), piece(2, -1, 2, 1)]),
        # A piece of no length is dropped.
        ([piece(0, 0, 4, 0), piece(1, 1, 1, 1)], [piece(0, 0, 4, 0)]),
        # Slanted, overlapping on the line y = x.
        ([piece(0, 0, 2, 2), piece(1, 1, 3, 3)], [piece(0, 0, 3, 3)]),
    ],
)
def test_pieces_on_one_line_are_united_along_it(pieces: list[Piece], expected: list[Piece]) -> None:
    assert list(non_overlapping(pieces, TOLERANCE)) == expected


def test_on_one_line_means_within_the_tolerance_of_it() -> None:
    first = piece(0, 0, 3, 0)
    # 0.0005 from the line of the first: on it at a tolerance of 0.001, beside it at 0.0001.
    second = piece(1, 0.0005, 4, 0.0005)
    assert len(non_overlapping([first, second], 0.001)) == 1
    assert len(non_overlapping([first, second], 0.0001)) == 2


# --- Found and right, by united intervals (R3) ------------------------------------------


def test_found_counts_length_covered_twice_once() -> None:
    # Two traced pieces, 0.1 above and 0.1 below the reference, both over x in [1, 3].
    # Each covers the reference from 1 - r to 3 + r, where r = sqrt(0.25^2 - 0.1^2)
    # = sqrt(0.0525) is how far the round end of a piece reaches along the reference.
    # United, that is one interval of 2 + 2r, not two.
    reach = math.sqrt(0.0525)
    got = score_walls(REFERENCE, [piece(1, 0.1, 3, 0.1), piece(1, -0.1, 3, -0.1)], scoring())
    assert close(got.found_length, 2 + 2 * reach)
    assert close(got.found, (2 + 2 * reach) / 4)
    # Both traced pieces lie wholly within 0.25 of the reference: 4 of 4 cells.
    assert (got.traced_length, got.right_length, got.right) == (4, 4, 1)
    assert got.reference_length == 4


def test_a_doubled_wall_is_not_more_length() -> None:
    # The reference wall drawn twice, and 1 cell of wall far from it. On one line the two
    # are 4 cells, not 8: the trace is 5 cells long, 4 of them right. 4 / 5 = 0.8.
    got = score_walls(
        REFERENCE, [piece(0, 0, 4, 0), piece(0, 0, 4, 0), piece(0, 2, 1, 2)], scoring()
    )
    assert (got.traced_length, got.right_length) == (5, 4)
    assert close(got.right, 0.8)
    assert got.pieces == 3


def test_traced_wall_within_the_distance_of_a_jamb_is_right() -> None:
    # Reference walls on y = 0 from 0 to 2 and from 3 to 5; a doorway between the jambs at
    # 2 and 3. The trace draws one wall from 0 to 5, across the doorway. Its part within
    # 0.25 of the first wall is [0, 2.25], of the second [2.75, 5]: 4.5 of its 5 cells.
    # The middle 0.5 of the doorway is farther than 0.25 from both jambs and is not right.
    got = score_walls([piece(0, 0, 2, 0), piece(3, 0, 5, 0)], [piece(0, 0, 5, 0)], scoring())
    assert close(got.right_length, 4.5)
    assert close(got.right, 0.9)
    assert close(got.found, 1)


def test_the_pieces_read_count_those_of_no_length() -> None:
    got = score_walls(REFERENCE, [piece(0, 0, 4, 0), piece(1, 1, 1, 1)], scoring())
    assert got.pieces == 2
    assert got.traced_length == 4


# --- What is not a number ---------------------------------------------------------------


def test_nothing_traced() -> None:
    got = score_walls(REFERENCE, [], scoring())
    assert (got.found, got.found_length) == (0, 0)
    assert got.right is None  # nothing placed
    assert got.off is None  # nothing found


def test_nothing_to_find() -> None:
    got = score_walls([piece(1, 1, 1, 1)], [piece(0, 0, 4, 0)], scoring())
    assert got.reference_length == 0
    assert got.found is None  # nothing to find
    assert got.right == 0


# --- Walls off, the midpoint rule (R5) --------------------------------------------------


def test_off_is_the_mean_distance_over_the_found_length() -> None:
    # The trace runs from (0, 0) to (4, 0.2). The point (x, 0) of the reference is
    # 0.2 x / sqrt(4^2 + 0.2^2) from that line, with its foot on the piece for every x up
    # to 4: 0 at x = 0, 0.8 / sqrt(16.04) = 0.1998 at x = 4, under 0.25, so all is found.
    # The distance is linear in x, so its mean is half its greatest: 0.4 / sqrt(16.04).
    got = score_walls(REFERENCE, [piece(0, 0, 4, 0.2)], scoring())
    assert close(got.found, 1)
    assert close(got.off, 0.4 / math.sqrt(16.04))


def test_off_is_measured_to_the_nearest_traced_wall() -> None:
    # One traced wall 0.1 above the whole reference and one 0.2 below: 0.1 everywhere.
    got = score_walls(REFERENCE, [piece(0, -0.2, 4, -0.2), piece(0, 0.1, 4, 0.1)], scoring())
    assert close(got.off, 0.1)


def test_off_is_cut_into_steps_of_the_setting() -> None:
    # The trace is the reference's first half. Found is [0, 2.25]: the round end reaches
    # 0.25 past (2, 0). The distance is 0 up to x = 2 and x - 2 after it.
    # Exactly: the integral is 0.25^2 / 2 = 0.03125, over 2.25: 1 / 72.
    # With one step of 2.25 the middle is x = 1.125, where the distance is 0: off is 0.
    trace = [piece(0, 0, 2, 0)]
    assert close(score_walls(REFERENCE, trace, scoring()).off, 1 / 72)
    assert score_walls(REFERENCE, trace, scoring(walls_off_step_cells=5.0)).off == 0


# --- The intervals kept for the picture -------------------------------------------------


def test_the_found_missed_right_and_invented_intervals_are_kept() -> None:
    # The trace: the reference's first half, which reaches 0.25 past its end at (2, 0); and
    # a wall from (5, 0) to (5, 1), whose nearest point is 1 cell from the reference's end
    # (4, 0): all of it is invented.
    got = score_walls(REFERENCE, [piece(0, 0, 2, 0), piece(5, 0, 5, 1)], scoring())
    assert got.reference_parts == (Part(piece(0, 0, 4, 0), ((0.0, 2.25),), ((2.25, 4.0),)),)
    assert got.traced_parts == (
        Part(piece(0, 0, 2, 0), ((0.0, 2.0),), ()),
        Part(piece(5, 0, 5, 1), (), ((0.0, 1.0),)),
    )


def test_a_wall_that_only_touches_the_distance_adds_no_length_and_no_off() -> None:
    # The trace: the reference's first cell, and a wall from (3, 0.25) up to (3, 1), whose
    # end is exactly 0.25 from the one point (3, 0). Found is [0, 1.25] and that point,
    # which has no length. Over [0, 1.25] the distance is 0 up to x = 1 and x - 1 after
    # it: 0.25^2 / 2 = 0.03125, over 1.25: 0.025.
    got = score_walls(REFERENCE, [piece(0, 0, 1, 0), piece(3, 0.25, 3, 1)], scoring())
    assert got.reference_parts[0].within == ((0.0, 1.25), (3.0, 3.0))
    assert close(got.found_length, 1.25)
    assert close(got.off, 0.025)
