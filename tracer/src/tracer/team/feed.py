"""The feed budget of a trace of the team (orchestrated trace, task T026; its data-model.md
section 6; research R12; spec FR-047).

A trace may send ``[tracer].max_feed_lines`` lines. They are shared out when the trace
starts: a share for the brief, a share for the final check, and the rest divided equally
among the tiles (whole lines; the remainder goes to the first tiles). What a part does not
use passes to the next part.

There are two kinds of line:

- **droppable**: a note, a provider's reasoning line, a tool call. It is sent while the part
  has more than one line left; after that it is only counted, and when the part ends one
  line says how many were left out.
- **kept**: a change, a removal, an opened wall, a failed tile, and the "left out" line
  itself. It is always sent and is counted against the part, which may go below zero; the
  next part then starts with less.

This object only counts. It sends nothing and writes no text: the caller asks ``droppable()``
whether to send a line, tells ``kept()`` that it sends one, and on ``end_part()`` learns how
many lines were left out, which it says in one line that this object has already counted.
"""

from dataclasses import dataclass
from typing import Literal

type PartKind = Literal["brief", "tile", "final_check"]


@dataclass(frozen=True, slots=True)
class FeedPart:
    """A part of a trace and the lines set aside for it."""

    kind: PartKind
    tile: int | None
    """The tile's number, from 1; none for the brief and the final check."""
    allowance: int


class FeedBudget:
    """How many feed lines each part of a trace may still send."""

    def __init__(self, *, max_lines: int, brief_share: int, final_share: int, tiles: int) -> None:
        if tiles < 1:
            raise ValueError("a trace has at least one tile")
        if brief_share < 1 or final_share < 1:
            raise ValueError("each share of the feed is at least one line")
        rest = max_lines - brief_share - final_share
        if rest < 1:
            raise ValueError(
                "the shares of the brief and the final check must together be less than "
                "the most feed lines"
            )
        each, over = divmod(rest, tiles)
        self._parts = (
            FeedPart("brief", None, brief_share),
            *(
                FeedPart("tile", number, each + (1 if number <= over else 0))
                for number in range(1, tiles + 1)
            ),
            FeedPart("final_check", None, final_share),
        )
        self._at = 0
        self._left = brief_share
        self._left_out = 0
        self._left_out_total = 0

    @property
    def parts(self) -> tuple[FeedPart, ...]:
        """The brief, each tile, the final check, in order, each with its allowance."""
        return self._parts

    @property
    def current(self) -> FeedPart:
        """The part now running."""
        self._running()
        return self._parts[self._at]

    @property
    def left(self) -> int:
        """Lines left to the current part; below zero when kept lines went past it."""
        return self._left

    @property
    def left_out(self) -> int:
        """Droppable lines not sent in the current part."""
        return self._left_out

    @property
    def left_out_total(self) -> int:
        """Droppable lines not sent in the whole trace."""
        return self._left_out_total

    def droppable(self) -> bool:
        """Whether a droppable line is sent. Sent, it is counted against the part; not sent,
        it is counted as left out."""
        self._running()
        if self._left > 1:
            self._left -= 1
            return True
        self._left_out += 1
        self._left_out_total += 1
        return False

    def kept(self) -> None:
        """A kept line is being sent: count it against the part."""
        self._running()
        self._left -= 1

    def end_part(self) -> int:
        """End the current part and start the next with what is left added to its allowance.
        Returns how many lines were left out in the part that ended; when that is above zero
        the caller sends one kept line saying so, which is counted here."""
        self._running()
        left_out = self._left_out
        if left_out:
            self._left -= 1
        self._left_out = 0
        self._at += 1
        if self._at < len(self._parts):
            self._left += self._parts[self._at].allowance
        return left_out

    def _running(self) -> None:
        if self._at >= len(self._parts):
            raise RuntimeError("no part of the trace is running: the last one has ended")
