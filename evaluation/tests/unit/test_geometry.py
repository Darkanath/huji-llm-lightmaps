"""Points and pieces (research R3): length, distances, projection, and the interval of R
within d of T, in each arrangement of plan.md "Testing".

The interval is given as distances along R from its first end, in cells. Every expected
value is worked out by hand in the comment beside it.
"""

import math

import pytest

from evaluation.geometry import (
    Piece,
    Point,
    length,
    piece_distance,
    point_distance,
    project,
    within,
)

TOLERANCE = 1e-12


def piece(ax: float, ay: float, bx: float, by: float) -> Piece:
    return Piece(Point(ax, ay), Point(bx, by))


def close(got: tuple[float, float] | None, expected: tuple[float, float]) -> bool:
    return got is not None and all(
        math.isclose(g, e, abs_tol=TOLERANCE) for g, e in zip(got, expected, strict=True)
    )


ALONG_X = piece(0, 0, 10, 0)

# --- Length, distance, projection -------------------------------------------------------


def test_length() -> None:
    assert length(piece(0, 0, 3, 4)) == 5
    assert length(piece(2, 2, 2, 2)) == 0


@pytest.mark.parametrize(
    ("point", "target", "expected"),
    [
        (Point(5, 1), ALONG_X, 1),  # beside the piece: the perpendicular
        (Point(13, 4), ALONG_X, 5),  # beyond the end (10, 0): a 3-4-5 triangle
        (Point(-3, -4), ALONG_X, 5),  # before the start
        (Point(3, 4), piece(0, 0, 0, 0), 5),  # a piece of no length is its point
        (Point(4, 0), ALONG_X, 0),  # on the piece
    ],
)
def test_point_distance(point: Point, target: Piece, expected: float) -> None:
    assert math.isclose(point_distance(point, target), expected, abs_tol=TOLERANCE)


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        (ALONG_X, piece(5, -1, 5, 1), 0),  # crossing
        (ALONG_X, piece(2, 1, 6, 1), 1),  # parallel, one cell apart
        (ALONG_X, piece(10.5, 0, 12, 0), 0.5),  # end on, half a cell between the ends
        (piece(0, 0, 1, 0), piece(2, 1, 3, 5), math.sqrt(2)),  # apart: (1, 0) to (2, 1)
        (ALONG_X, piece(10, 0, 10, 3), 0),  # touching at an end
        (piece(0, 0, 0, 0), piece(3, 4, 3, 4), 5),  # two pieces of no length
    ],
)
def test_piece_distance(first: Piece, second: Piece, expected: float) -> None:
    assert math.isclose(piece_distance(first, second), expected, abs_tol=TOLERANCE)
    assert math.isclose(piece_distance(second, first), expected, abs_tol=TOLERANCE)


@pytest.mark.parametrize(
    ("point", "expected"),
    [
        (Point(1, 1), 0),  # the first end
        (Point(4, 5), 5),  # the second end: the piece is 5 long
        (Point(7, 9), 10),  # beyond the second end, on the line
        (Point(-2, -3), -5),  # before the first end
        (Point(1 - 4, 1 + 3), 0),  # off the line, at right angles to it from (1, 1)
    ],
)
def test_project(point: Point, expected: float) -> None:
    # The line of (1, 1) to (4, 5) runs along (0.6, 0.8).
    assert math.isclose(project(point, piece(1, 1, 4, 5)), expected, abs_tol=TOLERANCE)


def test_project_onto_a_piece_of_no_length_is_refused() -> None:
    with pytest.raises(ValueError, match="no length"):
        project(Point(1, 1), piece(2, 2, 2, 2))


# --- The interval of R within d of T ---------------------------------------------------


def test_parallel_and_near() -> None:
    # T runs from (2, 0.2) to (5, 0.2), 0.2 from R. Beside T: [2, 5]. Round its ends, radius
    # 0.25: (s - 2)^2 + 0.04 <= 0.0625, so |s - 2| <= 0.15; the same at 5. Together
    # [1.85, 5.15].
    assert close(within(ALONG_X, piece(2, 0.2, 5, 0.2), 0.25), (1.85, 5.15))


def test_parallel_and_apart() -> None:
    assert within(ALONG_X, piece(2, 0.3, 5, 0.3), 0.25) is None


def test_parallel_exactly_at_the_distance() -> None:
    # 0.25 from R: beside T, [2, 5]; the round ends touch R at 2 and at 5 only.
    assert within(ALONG_X, piece(2, 0.25, 5, 0.25), 0.25) == (2, 5)


def test_crossing() -> None:
    # T crosses R at x = 5, upright. Within 0.25 of T: |s - 5| <= 0.25. Its ends are 1 away.
    assert close(within(ALONG_X, piece(5, -1, 5, 1), 0.25), (4.75, 5.25))


def test_slanted_crossing() -> None:
    # T is the line y = x - 5, crossing R at (5, 0) at 45 degrees. A point (s, 0) is
    # |s - 5| / sqrt(2) from it, so within 0.25 when |s - 5| <= 0.25 * sqrt(2).
    half = 0.25 * math.sqrt(2)
    assert close(within(ALONG_X, piece(3, -2, 7, 2), 0.25), (5 - half, 5 + half))


def test_end_on() -> None:
    # T starts 0.1 beyond R's end, on R's line: |s - 10.1| <= 0.25 gives [9.85, 10.35], cut
    # at R's end, 10.
    assert close(within(ALONG_X, piece(10.1, 0, 12, 0), 0.25), (9.85, 10))


def test_end_on_exactly_at_the_distance() -> None:
    # T starts 0.25 beyond R's end: one point of R, its end.
    assert within(piece(0, 0, 1, 0), piece(1.25, 0, 2, 0), 0.25) == (1, 1)


def test_apart() -> None:
    assert within(ALONG_X, piece(3, 2, 6, 5), 0.25) is None


def test_the_same_piece() -> None:
    same = piece(0, 0, 3, 4)
    assert close(within(same, same, 0.25), (0, 5))


def test_t_covers_r_and_more() -> None:
    assert close(within(piece(2, 0, 4, 0), ALONG_X, 0.25), (0, 2))


def test_r_reversed_measures_from_its_own_first_end() -> None:
    # R from (10, 0) to (0, 0): T beside x in [2, 5] lies 5 to 8 along R, round ends added.
    assert close(within(piece(10, 0, 0, 0), piece(2, 0.2, 5, 0.2), 0.25), (4.85, 8.15))


def test_t_of_no_length() -> None:
    # T is the point (5, 0.2): |s - 5| <= 0.15, as for a round end.
    assert close(within(ALONG_X, piece(5, 0.2, 5, 0.2), 0.25), (4.85, 5.15))


def test_r_of_no_length_within() -> None:
    assert within(piece(1, 1, 1, 1), piece(0, 0, 2, 0), 1) == (0, 0)


def test_r_of_no_length_apart() -> None:
    assert within(piece(1, 1, 1, 1), piece(0, 0, 2, 0), 0.5) is None
