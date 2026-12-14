"""The assignment (research R6): a table of costs in, pairs out.

A row is a reference item, a column a traced item in its file's order; a cost of None is a
pair that may not match. The pairs are given as (row, column), in the order of the rows.
"""

from evaluation.matching import assign, share

NO = None


def test_the_most_matches_come_before_the_least_cost() -> None:
    # Nearest first would pair row 0 with column 0 (0.1) and leave row 1, which may match
    # only column 0, with nothing: one match. Two are possible, at 0.2 + 0.15.
    assert assign([[0.1, 0.2], [0.15, NO]]) == [(0, 1), (1, 0)]


def test_among_the_most_matches_the_least_total_cost() -> None:
    # Nearest first: (0, 0) at 0.1, then (1, 1) at 0.9, 1.0 in all. The other pairing is
    # 0.2 + 0.11 = 0.31.
    assert assign([[0.1, 0.2], [0.11, 0.9]]) == [(0, 1), (1, 0)]


def test_of_two_traced_items_equally_near_the_earlier_in_the_file_is_matched() -> None:
    assert assign([[0.5, 0.5]]) == [(0, 0)]
    assert assign([[NO, 0.5, 0.5]]) == [(0, 1)]


def test_the_distance_decides_before_the_position() -> None:
    assert assign([[0.5, 0.4]]) == [(0, 1)]


def test_no_pair_allowed() -> None:
    assert assign([[NO, NO], [NO, NO]]) == []


def test_more_traced_than_reference() -> None:
    # Row 0 is nearest column 2; row 1 may match only column 0. Column 1 is left over.
    assert assign([[0.3, 0.2, 0.1], [0.2, NO, NO]]) == [(0, 2), (1, 0)]


def test_more_reference_than_traced() -> None:
    # One traced item, three reference items; the nearest, row 1, takes it.
    assert assign([[0.3], [0.1], [0.2]]) == [(1, 0)]


def test_empty_sides() -> None:
    assert assign([]) == []
    assert assign([[], []]) == []


def test_a_share_of_nothing_is_not_a_number() -> None:
    assert share(1, 4) == 0.25
    assert share(0, 3) == 0
    assert share(0, 0) is None
