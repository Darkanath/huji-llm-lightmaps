"""Walls: found, right and off, by length (research R3, R4, R5; data-model.md section 5).

Both sides' pieces are first made into pieces that do not overlap (R4), so that length on
top of length counts once (spec FR-014). Then, for every piece of one side, the parts of it
within the wall distance of each piece of the other side are united (R3): the united length
is its found length (a reference piece) or its right length (a traced piece). Walls off is
the mean distance from the found length to the nearest traced piece, by the midpoint rule
(R5). The intervals are kept, for the picture.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from evaluation.config import Scoring
from evaluation.geometry import Interval, Piece, Point, length, point_distance, project, within


@dataclass(frozen=True, slots=True)
class Part:
    """One piece of one side, and what of it lies within the distance of the other side.

    For a reference piece `within` is found and `beyond` is missed; for a traced piece they
    are right and invented. Both are in order along the piece, as distances from its first
    end.
    """

    piece: Piece
    within: tuple[Interval, ...]
    beyond: tuple[Interval, ...]


@dataclass(frozen=True, slots=True)
class WallScore:
    """The walls of one trace against its reference (data-model.md section 5, "Walls")."""

    reference_length: float
    traced_length: float
    """Both after the pieces were made non-overlapping."""
    found_length: float
    right_length: float
    found: float | None
    """None is "nothing to find": the reference has no length."""
    right: float | None
    """None is "nothing placed": the trace has no length."""
    off: float | None
    """None is blank: nothing was found."""
    pieces: int
    """The traced pieces read, those of no length included."""
    reference_parts: tuple[Part, ...]
    traced_parts: tuple[Part, ...]


# --- Non-overlapping pieces (R4) --------------------------------------------------------

type _Span = tuple[float, float, Point, Point]
"""A piece on a line: where it starts and ends along the line, and its two ends in that order."""


def _off_line(point: Point, line: Piece, size: float) -> float:
    """The distance from `point` to the whole line through `line`, which is `size` long."""
    cross = (line.b.x - line.a.x) * (point.y - line.a.y) - (line.b.y - line.a.y) * (
        point.x - line.a.x
    )
    return abs(cross) / size


def non_overlapping(pieces: Sequence[Piece], tolerance: float) -> tuple[Piece, ...]:
    """The pieces with those on one line united along it; pieces of no length dropped.

    A piece is on the line of an earlier one when both its ends are within `tolerance` of
    that line. The lines are kept in the order their first pieces come, and the pieces of a
    line in order along it, so the result depends only on the pieces and their order. A
    united piece runs between two ends that were given, never a computed point.
    """
    lines: list[tuple[Piece, float, list[_Span]]] = []
    for piece in pieces:
        if length(piece) == 0:
            continue
        for line, size, spans in lines:
            if (
                _off_line(piece.a, line, size) <= tolerance
                and _off_line(piece.b, line, size) <= tolerance
            ):
                start, end = project(piece.a, line), project(piece.b, line)
                spans.append(
                    (start, end, piece.a, piece.b)
                    if start <= end
                    else (end, start, piece.b, piece.a)
                )
                break
        else:
            lines.append((piece, length(piece), [(0.0, length(piece), piece.a, piece.b)]))

    united: list[Piece] = []
    for _, _, spans in lines:
        spans.sort(key=lambda span: (span[0], span[1]))
        start, end, first, last = spans[0]
        for next_start, next_end, next_first, next_last in spans[1:]:
            if next_start > end:
                united.append(Piece(first, last))
                start, end, first, last = next_start, next_end, next_first, next_last
            elif next_end > end:
                end, last = next_end, next_last
        united.append(Piece(first, last))
    return tuple(united)


def total_length(pieces: Sequence[Piece]) -> float:
    return math.fsum(length(piece) for piece in pieces)


# --- Found and right (R3) ---------------------------------------------------------------


def unite(intervals: Sequence[Interval]) -> tuple[Interval, ...]:
    """The intervals as ones that neither overlap nor touch, in order."""
    united: list[Interval] = []
    for start, end in sorted(intervals):
        if united and start <= united[-1][1]:
            united[-1] = (united[-1][0], max(united[-1][1], end))
        else:
            united.append((start, end))
    return tuple(united)


def _rest(covered: Sequence[Interval], size: float) -> tuple[Interval, ...]:
    """What of a piece `size` long the united intervals `covered` leave."""
    rest: list[Interval] = []
    at = 0.0
    for start, end in covered:
        if start > at:
            rest.append((at, start))
        at = end
    if at < size:
        rest.append((at, size))
    return tuple(rest)


type _Box = tuple[float, float, float, float]


def _box(piece: Piece) -> _Box:
    return (
        min(piece.a.x, piece.b.x),
        min(piece.a.y, piece.b.y),
        max(piece.a.x, piece.b.x),
        max(piece.a.y, piece.b.y),
    )


def _parts(
    pieces: Sequence[Piece], others: Sequence[Piece], d: float
) -> tuple[tuple[Part, ...], tuple[tuple[Piece, ...], ...]]:
    """Each piece with what of it is within `d` of `others`, and the others that come so near."""
    boxes = [_box(other) for other in others]
    parts: list[Part] = []
    near: list[tuple[Piece, ...]] = []
    for piece in pieces:
        left, bottom, right, top = _box(piece)
        intervals: list[Interval] = []
        came_near: list[Piece] = []
        for other, box in zip(others, boxes, strict=True):
            # Boxes more than d apart: no point of one is within d of the other.
            if box[2] < left - d or box[0] > right + d or box[3] < bottom - d or box[1] > top + d:
                continue
            interval = within(piece, other, d)
            if interval is not None:
                intervals.append(interval)
                came_near.append(other)
        covered = unite(intervals)
        parts.append(Part(piece, covered, _rest(covered, length(piece))))
        near.append(tuple(came_near))
    return tuple(parts), tuple(near)


def _covered_length(parts: Sequence[Part]) -> float:
    return math.fsum(end - start for part in parts for start, end in part.within)


# --- Walls off (R5) ---------------------------------------------------------------------


def _off(
    parts: Sequence[Part], near: Sequence[Sequence[Piece]], step: float, found_length: float
) -> float | None:
    """The mean distance from the found length to the nearest traced piece.

    Each found interval is cut into equal steps no longer than `step`, and the distance is
    taken at the middle of each. The nearest traced piece of a found point is within the
    wall distance of it, so it is among those that gave the piece an interval: `near`.
    """
    if found_length == 0:
        return None
    weighed: list[float] = []
    for part, candidates in zip(parts, near, strict=True):
        a, size = part.piece.a, length(part.piece)
        ux, uy = (part.piece.b.x - a.x) / size, (part.piece.b.y - a.y) / size
        for start, end in part.within:
            steps = math.ceil((end - start) / step)
            if steps == 0:
                continue
            width = (end - start) / steps
            for k in range(steps):
                along = start + (k + 0.5) * width
                middle = Point(a.x + along * ux, a.y + along * uy)
                weighed.append(width * min(point_distance(middle, t) for t in candidates))
    return math.fsum(weighed) / found_length


# --- The score --------------------------------------------------------------------------


def score_walls(reference: Sequence[Piece], traced: Sequence[Piece], scoring: Scoring) -> WallScore:
    """The walls of a trace against its reference's."""
    d = scoring.wall_distance_cells
    reference_pieces = non_overlapping(reference, scoring.overlap_tolerance_cells)
    traced_pieces = non_overlapping(traced, scoring.overlap_tolerance_cells)
    reference_length = total_length(reference_pieces)
    traced_length = total_length(traced_pieces)

    reference_parts, near = _parts(reference_pieces, traced_pieces, d)
    traced_parts, _ = _parts(traced_pieces, reference_pieces, d)
    found_length = _covered_length(reference_parts)
    right_length = _covered_length(traced_parts)
    return WallScore(
        reference_length=reference_length,
        traced_length=traced_length,
        found_length=found_length,
        right_length=right_length,
        found=found_length / reference_length if reference_length > 0 else None,
        right=right_length / traced_length if traced_length > 0 else None,
        off=_off(reference_parts, near, scoring.walls_off_step_cells, found_length),
        pieces=len(traced),
        reference_parts=reference_parts,
        traced_parts=traced_parts,
    )
