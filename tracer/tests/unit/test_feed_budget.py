"""The feed budget (orchestrated trace, T026; data-model.md section 6; research R12; spec
FR-047).

The lines a trace may send are shared out: a share for the brief, a share for the final
check, the rest equally among the tiles. A line for a change, a removal, an opened wall or a
failed tile is never left out; a note, a reasoning line or a tool call is left out once its
part has one line left, and one line then says how many were.
"""

import pytest

from tracer.team.feed import FeedBudget, FeedPart


def budget(max_lines: int = 100, brief: int = 10, final: int = 20, tiles: int = 3) -> FeedBudget:
    return FeedBudget(max_lines=max_lines, brief_share=brief, final_share=final, tiles=tiles)


def allowances(b: FeedBudget) -> list[int]:
    return [part.allowance for part in b.parts]


# --- the allowances ---------------------------------------------------------------------------


def test_the_parts_are_the_brief_each_tile_and_the_final_check_in_order() -> None:
    assert budget(tiles=2).parts == (
        FeedPart("brief", None, 10),
        FeedPart("tile", 1, 35),
        FeedPart("tile", 2, 35),
        FeedPart("final_check", None, 20),
    )


def test_the_rest_is_divided_equally_and_the_remainder_goes_to_the_first_tiles() -> None:
    """100 - 10 - 20 = 70 over 3 tiles: 23 each and 1 over, which the first tile gets."""
    assert allowances(budget(tiles=3)) == [10, 24, 23, 23, 20]
    assert allowances(budget(max_lines=101, tiles=4)) == [10, 18, 18, 18, 17, 20]
    assert sum(allowances(budget(max_lines=2000, brief=40, final=200, tiles=7))) == 2000


def test_a_single_tile_gets_all_of_the_rest() -> None:
    assert allowances(budget(tiles=1)) == [10, 70, 20]


@pytest.mark.parametrize(
    ("given", "said"),
    [
        ({"tiles": 0}, "tile"),
        ({"brief": 0}, "share"),
        ({"final": 0}, "share"),
        ({"max_lines": 30}, "less than"),
        ({"max_lines": 29}, "less than"),
    ],
)
def test_a_budget_that_cannot_be_is_refused(given: dict[str, int], said: str) -> None:
    with pytest.raises(ValueError, match=said):
        budget(**given)


def test_more_tiles_than_lines_to_share_leaves_later_tiles_nothing_of_their_own() -> None:
    assert allowances(budget(max_lines=32, tiles=3)) == [10, 1, 1, 0, 20]


# --- droppable lines --------------------------------------------------------------------------


def test_it_starts_in_the_brief_with_the_briefs_share() -> None:
    b = budget()

    assert (b.current, b.left, b.left_out, b.left_out_total) == (b.parts[0], 10, 0, 0)


def test_a_droppable_line_is_sent_while_the_part_has_more_than_one_line_left() -> None:
    """Of 10 lines, nine notes are sent; the tenth line is held for saying what was left out."""
    b = budget()

    sent = [b.droppable() for _ in range(12)]

    assert sent == [True] * 9 + [False] * 3
    assert (b.left, b.left_out, b.left_out_total) == (1, 3, 3)


def test_ending_a_part_tells_how_many_were_left_out_and_that_line_is_counted() -> None:
    b = budget()
    for _ in range(12):
        b.droppable()

    assert b.end_part() == 3
    # The "left out" line took the brief's last line: tile 1 starts with its own 24.
    assert (b.current, b.left, b.left_out, b.left_out_total) == (b.parts[1], 24, 0, 3)


def test_ending_a_part_with_nothing_left_out_says_nothing_and_passes_on_what_is_unused() -> None:
    b = budget()
    for _ in range(4):
        assert b.droppable()

    assert b.end_part() == 0
    assert (b.current, b.left) == (b.parts[1], 24 + 6)


def test_the_line_held_back_passes_on_when_it_was_not_needed() -> None:
    """Nine notes of ten sent, none left out: the tenth line goes to the next part."""
    b = budget()
    for _ in range(9):
        b.droppable()

    assert b.end_part() == 0
    assert b.left == 25


# --- kept lines -------------------------------------------------------------------------------


def test_a_kept_line_is_always_sent_and_counted_and_may_take_the_part_below_zero() -> None:
    b = budget()

    for _ in range(13):
        b.kept()

    assert (b.left, b.left_out) == (-3, 0)
    assert not b.droppable()
    assert b.left_out == 1


def test_the_next_part_starts_with_less_after_a_part_went_below_zero() -> None:
    """The brief sent 13 kept lines of its 10 and left one note out: with the "left out" line
    it is 4 over, so tile 1 has 24 - 4 = 20."""
    b = budget()
    for _ in range(13):
        b.kept()
    b.droppable()

    assert b.end_part() == 1
    assert (b.current, b.left, b.left_out_total) == (b.parts[1], 20, 1)


def test_a_part_that_starts_below_one_line_sends_only_kept_lines() -> None:
    b = budget(max_lines=32, tiles=3)  # 10, 1, 1, 0, 20
    for _ in range(12):
        b.kept()
    assert b.end_part() == 0
    assert b.left == -1

    assert not b.droppable()
    b.kept()
    assert (b.left, b.left_out) == (-2, 1)
    assert b.end_part() == 1
    assert b.left == -2


def test_left_out_is_counted_for_the_part_and_for_the_whole_trace() -> None:
    b = budget(max_lines=36, brief=2, final=2, tiles=2)  # 2, 16, 16, 2
    for _ in range(3):
        b.droppable()  # 1 sent, 2 left out
    assert b.end_part() == 2
    for _ in range(20):
        b.droppable()  # 15 sent, 5 left out
    assert (b.left_out, b.left_out_total) == (5, 7)
    assert b.end_part() == 5

    assert (b.left_out, b.left_out_total) == (0, 7)


# --- the end ----------------------------------------------------------------------------------


def test_the_parts_run_in_order_and_after_the_last_there_is_none() -> None:
    b = budget(tiles=2)
    seen = [b.current.kind]
    for _ in range(3):
        b.end_part()
        seen.append(b.current.kind)

    assert seen == ["brief", "tile", "tile", "final_check"]
    assert b.end_part() == 0
    with pytest.raises(RuntimeError, match="no part"):
        b.end_part()


def test_a_line_after_the_last_part_ended_is_a_fault_of_the_caller() -> None:
    b = budget(tiles=1)
    for _ in range(3):
        b.end_part()

    with pytest.raises(RuntimeError, match="no part"):
        b.droppable()
    with pytest.raises(RuntimeError, match="no part"):
        b.kept()


def test_a_trace_that_stays_within_its_parts_never_sends_more_than_max_feed_lines() -> None:
    """Every part flooded with notes: the lines sent, the "left out" lines included, are
    exactly the budget."""
    b = budget(max_lines=60, brief=5, final=7, tiles=4)
    sent = 0
    for _ in b.parts:
        sent += sum(b.droppable() for _ in range(100))
        sent += 1 if b.end_part() else 0

    assert sent == 60
