"""Portals: found and right by length, as walls are; matched one to one for the lists of
missing and extra portals and for the picture; and the missing ones that are blocked
(research R6, R7; data-model.md section 5, "Portals"; the owner's decision of T031).

A portal is the line between its two bounds. Doors and windows are one kind (spec FR-004).
"""

from collections.abc import Sequence
from dataclasses import dataclass

from evaluation.config import Scoring
from evaluation.geometry import (
    Interval,
    Piece,
    Point,
    length,
    piece_distance,
    point_distance,
    project,
    within,
)
from evaluation.items import Portal
from evaluation.matching import assign
from evaluation.walls import by_length, unite


@dataclass(frozen=True, slots=True)
class Blocked:
    """A missing reference portal the trace has a wall across (spec FR-017)."""

    piece: Piece
    covered: float
    """The share of the portal's line that traced walls cover."""


@dataclass(frozen=True, slots=True)
class PortalScore:
    reference: int
    traced: int
    matched: int
    """Pairs matched one to one (R6)."""
    reference_length: float
    traced_length: float
    """Both after the portals were made non-overlapping, as walls are (R4)."""
    found_length: float
    """Of the reference portals' length, what has a traced portal within the portal distance."""
    right_length: float
    """Of the traced portals' length, what has a reference portal within the portal distance."""
    found: float | None
    """`found_length / reference_length`; None is "nothing to find": no reference length."""
    right: float | None
    """`right_length / traced_length`; None is "nothing placed": no traced length."""
    missing: tuple[Piece, ...]
    """The reference portals not matched, in the reference's order."""
    extra: tuple[Portal, ...]
    """The traced portals not matched, in the trace's order, each with its id if it has one."""
    blocked: tuple[Blocked, ...]
    """Those of `missing` that are blocked."""


def pair_distance(reference: Piece, traced: Piece, scoring: Scoring) -> float | None:
    """The distance of a pair that may match: the mean of its four end distances. Else None.

    The two may match when each end of either lies within the portal distance of the other
    portal's line, the straight piece between its ends, and their lengths differ by no more
    than the tolerance times the reference portal's length (spec FR-015).
    """
    ends = (
        point_distance(traced.a, reference),
        point_distance(traced.b, reference),
        point_distance(reference.a, traced),
        point_distance(reference.b, traced),
    )
    if max(ends) > scoring.portal_distance_cells:
        return None
    size = length(reference)
    if abs(length(traced) - size) > scoring.portal_length_tolerance * size:
        return None
    return sum(ends) / 4


def _at(piece: Piece, along: float) -> Point:
    """The point of `piece`, which has length, `along` from its first end."""
    size = length(piece)
    return Point(
        piece.a.x + along * (piece.b.x - piece.a.x) / size,
        piece.a.y + along * (piece.b.y - piece.a.y) / size,
    )


def covered_share(portal: Piece, walls: Sequence[Piece], wall_distance: float) -> float:
    """The share of `portal`'s line, between its ends, that `walls` cover (research R7).

    The part of each wall within the wall distance of the portal is projected onto the
    portal's line; what the projections cover between the portal's ends is the covered
    length. `portal` has length.
    """
    size = length(portal)
    shadows: list[Interval] = []
    for wall in walls:
        near = within(wall, portal, wall_distance)
        if near is None:
            continue
        first, last = (
            (wall.a, wall.a) if length(wall) == 0 else (_at(wall, near[0]), _at(wall, near[1]))
        )
        start, end = sorted((project(first, portal), project(last, portal)))
        start, end = max(start, 0.0), min(end, size)
        if start < end:
            shadows.append((start, end))
    return sum(end - start for start, end in unite(shadows)) / size


def _blocked(
    portal: Piece, traced: Sequence[Portal], walls: Sequence[Piece], scoring: Scoring
) -> Blocked | None:
    if length(portal) == 0:
        return None
    if any(piece_distance(portal, t.piece) <= scoring.portal_distance_cells for t in traced):
        return None
    covered = covered_share(portal, walls, scoring.wall_distance_cells)
    return Blocked(portal, covered) if covered >= scoring.blocked_share else None


def score_portals(
    reference: Sequence[Portal],
    traced: Sequence[Portal],
    traced_walls: Sequence[Piece],
    scoring: Scoring,
) -> PortalScore:
    """The portals of a trace against its reference's; `traced_walls` are for blocked."""
    pairs = assign([[pair_distance(r.piece, t.piece, scoring) for t in traced] for r in reference])
    matched_reference = {i for i, _ in pairs}
    matched_traced = {j for _, j in pairs}
    missing = tuple(r.piece for i, r in enumerate(reference) if i not in matched_reference)
    blocked = (_blocked(portal, traced, traced_walls, scoring) for portal in missing)
    lengths = by_length(
        [r.piece for r in reference],
        [t.piece for t in traced],
        scoring.portal_distance_cells,
        scoring.overlap_tolerance_cells,
    )
    return PortalScore(
        reference=len(reference),
        traced=len(traced),
        matched=len(pairs),
        reference_length=lengths.reference_length,
        traced_length=lengths.traced_length,
        found_length=lengths.found_length,
        right_length=lengths.right_length,
        found=lengths.found,
        right=lengths.right,
        missing=missing,
        extra=tuple(t for j, t in enumerate(traced) if j not in matched_traced),
        blocked=tuple(b for b in blocked if b is not None),
    )
