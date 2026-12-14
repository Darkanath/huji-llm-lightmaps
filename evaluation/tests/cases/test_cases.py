"""The hand-worked cases (spec FR-040, SC-003; acceptance scenarios 1.2 to 1.5).

One table. Each row is a made-up map, a trace of it, and the score worked out by hand from
the geometry, with the working in the comment above the row. The code's score must equal it
to 1e-9, the data file's precision.

Everything is in cells. The settings are the starting values of data-model.md section 1:
wall distance 0.25, portal distance 0.25, portal length tolerance 0.25, light distance 1,
blocked share 0.5, step of walls off 0.01.

How the working reads:

- "Within 0.25" is measured in every direction, so a wall also reaches 0.25 past each of
  its ends along a line it lies on (research R3).
- A wall is (ax, ay, bx, by), a portal the same between its two bounds, a light source
  (x, y).
- A share that is not a number is None: "nothing placed" for right, "nothing to find" for
  found, blank for the combined figure and for walls off.
- The combined figure is the harmonic mean 2 x found x right / (found + right).
"""

import math
from dataclasses import dataclass, field

import pytest

from evaluation.geometry import Piece, Point
from evaluation.items import Items, Light, Portal, Wall
from evaluation.score import Score, score
from tests.support import piece, scoring

PRECISION = 1e-9

type Line = tuple[float, float, float, float]
type XY = tuple[float, float]
type Number = float | None


def items(
    walls: list[Line] | None = None,
    portals: list[Line] | None = None,
    lights: list[XY] | None = None,
) -> Items:
    """Items in file order, with the ids a record would give them."""
    return Items(
        walls=tuple(Wall(piece(*w), f"w{i}") for i, w in enumerate(walls or [], 1)),
        portals=tuple(Portal(piece(*p), f"p{i}") for i, p in enumerate(portals or [], 1)),
        lights=tuple(Light(Point(*xy), f"l{i}") for i, xy in enumerate(lights or [], 1)),
    )


@dataclass(frozen=True)
class Walls:
    reference_length: float
    traced_length: float
    found_length: float
    right_length: float
    found: Number
    right: Number
    combined: Number
    off: Number


@dataclass(frozen=True)
class Matched:
    """Portals or light sources: the counts, the shares, and the items left over. A portal's
    shares are by length, a light source's by count."""

    reference: int
    traced: int
    matched: int
    found: Number
    right: Number
    combined: Number
    missing: list[Line] | list[XY] = field(default_factory=list[Line])
    extra: list[Line] | list[XY] = field(default_factory=list[Line])
    blocked: list[tuple[Line, float]] = field(default_factory=list[tuple[Line, float]])
    """Portals only: each blocked portal and the share of it that is covered."""


NONE_OF_A_KIND = Matched(0, 0, 0, None, None, None)
"""Neither side has any: nothing to find, nothing placed, the combined figure blank."""


@dataclass(frozen=True)
class Case:
    reference: Items
    trace: Items
    walls: Walls
    portals: Matched
    lights: Matched


# A doorway, used by several rows: walls on y = 0 from 0 to 2 and from 3 to 5, and a door
# between the jambs at (2, 0) and (3, 0). Reference wall length 2 + 2 = 4.
DOOR: Line = (2, 0, 3, 0)
DOORWAY = items(walls=[(0, 0, 2, 0), (3, 0, 5, 0)], portals=[DOOR])

CASES: dict[str, Case] = {
    # Each score at once, on one small map.
    #
    # Walls. Reference: one wall on y = 0 from 0 to 4, length 4. Trace: A from (0, 0) to
    # (2, 0), on the reference; B from (0, 3) to (2, 3), 3 cells from it. Traced length
    # 2 + 2 = 4.
    #   found: A covers the reference under it, [0, 2], and 0.25 past its end at (2, 0):
    #     [0, 2.25]. B covers nothing. Found length 2.25; 2.25 / 4 = 0.5625.
    #   right: all of A is on the reference, 2; nothing of B. 2 / 4 = 0.5.
    #   combined: 2 x 0.5625 x 0.5 / 1.0625 = 0.5625 / 1.0625 = 9/17.
    #   off: over the found [0, 2.25] the nearest traced wall is A: distance 0 up to x = 2,
    #     then x - 2, up to 0.25. Its integral is 0.25^2 / 2 = 0.03125; over 2.25 that is
    #     0.03125 / 2.25 = 1/72.
    # Portals. Reference: P1 (1, 2)-(2, 2) and P2 (3, 2)-(4, 2). Trace: T1 (1, 2.1)-(2, 2.1),
    # the same length as P1 and 0.1 beside it, all four ends 0.1 from the other's line: a
    # match. T2 (3, 3.5)-(3.5, 3.5) is 1.5 from P2 and farther from P1: no match.
    #   Matched 1 of 2: missing P2, extra T2.
    #   By length: of P1 and P2's 2 cells, P1's 1 lies within 0.1 of T1: found 1 / 2 = 0.5.
    #   Of T1 and T2's 1.5 cells, T1's 1 lies within 0.1 of P1: right 1 / 1.5 = 2/3.
    #   combined 2 x 0.5 x 2/3 / (0.5 + 2/3) = 4/7.
    #   blocked: P2 has no traced portal within 0.25 (T1's end (2, 2.1) is 1.005 away, T2
    #     1.5), but also no traced wall within 0.25 (A is 2 below, B at least 1.4 away):
    #     nothing covers it. Not blocked.
    # Light sources. Reference (1, 1) and (3, 1). Trace (1, 1.5): 0.5 from the first, a
    # match; sqrt(2^2 + 0.5^2) = 2.06 from the second.
    #   1 of 2 found = 0.5; 1 of 1 right = 1; combined 2 x 0.5 x 1 / 1.5 = 2/3.
    "each score on one small map": Case(
        reference=items(
            walls=[(0, 0, 4, 0)],
            portals=[(1, 2, 2, 2), (3, 2, 4, 2)],
            lights=[(1, 1), (3, 1)],
        ),
        trace=items(
            walls=[(0, 0, 2, 0), (0, 3, 2, 3)],
            portals=[(1, 2.1, 2, 2.1), (3, 3.5, 3.5, 3.5)],
            lights=[(1, 1.5)],
        ),
        walls=Walls(4, 4, 2.25, 2, found=0.5625, right=0.5, combined=9 / 17, off=1 / 72),
        portals=Matched(
            2, 2, 1, 0.5, 2 / 3, 4 / 7, missing=[(3, 2, 4, 2)], extra=[(3, 3.5, 3.5, 3.5)]
        ),
        lights=Matched(2, 1, 1, 0.5, 1.0, 2 / 3, missing=[(3, 1)]),
    ),
    # Acceptance scenario 1.3: length counts, not pieces.
    # The reference wall from (0, 0) to (4, 0), drawn by the trace as two pieces that meet
    # at (1.5, 0). Together they are the same 4 cells of the same line: every point of
    # each side lies on the other. Found 4 / 4, right 4 / 4, 0 off.
    "a wall cut differently": Case(
        reference=items(walls=[(0, 0, 4, 0)]),
        trace=items(walls=[(0, 0, 1.5, 0), (1.5, 0, 4, 0)]),
        walls=Walls(4, 4, 4, 4, found=1, right=1, combined=1, off=0),
        portals=NONE_OF_A_KIND,
        lights=NONE_OF_A_KIND,
    ),
    # Acceptance scenario 1.4, inside the distance.
    # The trace is the reference wall moved up by 0.24. Every point (x, 0) of the reference
    # has the traced point (x, 0.24) straight above it, 0.24 away, which is within 0.25,
    # and the other way round: found 4 / 4, right 4 / 4. The nearest traced point is that
    # one everywhere, so walls off is 0.24.
    "a wall at 0.24": Case(
        reference=items(walls=[(0, 0, 4, 0)]),
        trace=items(walls=[(0, 0.24, 4, 0.24)]),
        walls=Walls(4, 4, 4, 4, found=1, right=1, combined=1, off=0.24),
        portals=NONE_OF_A_KIND,
        lights=NONE_OF_A_KIND,
    ),
    # Acceptance scenario 1.4, outside the distance.
    # Moved up by 0.26: the two lines are parallel and 0.26 apart, so no point of either
    # is within 0.25 of the other. Found 0 / 4, right 0 / 4, the combined figure 0, and
    # walls off blank, since nothing is found.
    "a wall at 0.26": Case(
        reference=items(walls=[(0, 0, 4, 0)]),
        trace=items(walls=[(0, 0.26, 4, 0.26)]),
        walls=Walls(4, 4, 0, 0, found=0, right=0, combined=0, off=None),
        portals=NONE_OF_A_KIND,
        lights=NONE_OF_A_KIND,
    ),
    # Acceptance scenario 1.5: a portal walled over.
    # The doorway; the trace draws one wall from (0, 0) to (5, 0), through the door, and
    # no portal.
    #   found: both reference walls lie on the traced wall: 4 / 4, 0 off.
    #   right: of the traced 5 cells, [0, 2] is on the first wall and 0.25 more is within
    #     0.25 of its end at the jamb (2, 0): [0, 2.25]. Likewise [2.75, 5] for the second.
    #     The middle of the doorway, (2.25, 2.75), is farther than 0.25 from both jambs.
    #     2.25 + 2.25 = 4.5; 4.5 / 5 = 0.9.
    #   combined: 2 x 1 x 0.9 / 1.9 = 18/19.
    # The door: 0 of 1 found, nothing placed, combined 0; it is missing. No traced portal
    # is anywhere. The traced wall's part within 0.25 of the door is x in [1.75, 3.25],
    # which on the door's line, between its ends, is all of [2, 3]: covered 1.0, at least
    # 0.5. Blocked.
    "a portal walled over": Case(
        reference=DOORWAY,
        trace=items(walls=[(0, 0, 5, 0)]),
        walls=Walls(4, 5, 4, 4.5, found=1, right=0.9, combined=18 / 19, off=0),
        portals=Matched(1, 0, 0, 0, None, 0, missing=[DOOR], blocked=[(DOOR, 1.0)]),
        lights=NONE_OF_A_KIND,
    ),
    # A doorway left open between two jambs is not blocked.
    # The doorway; the trace draws both walls as they are and no portal. Walls: found
    # 4 / 4, right 4 / 4, 0 off. The door is missing, and no traced portal is near it. Each
    # wall's last 0.25 is within 0.25 of the door, but projected onto the door's line it
    # falls outside the door's ends: x in [1.75, 2] and [3, 3.25]. Covered 0. Not blocked.
    "a doorway left open": Case(
        reference=DOORWAY,
        trace=items(walls=[(0, 0, 2, 0), (3, 0, 5, 0)]),
        walls=Walls(4, 4, 4, 4, found=1, right=1, combined=1, off=0),
        portals=Matched(1, 0, 0, 0, None, 0, missing=[DOOR]),
        lights=NONE_OF_A_KIND,
    ),
    # Wall length on a portal is not right, except near the jambs.
    # Reference walls on y = 0 from 0 to 1 and from 3 to 4 (length 1 + 1 = 2), and a door
    # 2 cells wide from (1, 0) to (3, 0). The trace draws one wall from 0 to 4 and the door.
    #   found: both reference walls lie on the traced wall: 2 / 2, 0 off.
    #   right: [0, 1] and 0.25 past the jamb (1, 0), and 0.25 before the jamb (3, 0) and
    #     [3, 4]: 1.25 + 1.25 = 2.5 of the traced 4. 2.5 / 4 = 0.625. The 1.5 cells in the
    #     middle of the doorway are not right.
    #   combined: 2 x 1 x 0.625 / 1.625 = 10/13.
    # The door is traced exactly: matched, 1 / 1 and 1 / 1. A matched portal is not blocked,
    # whatever wall lies on it.
    "wall length on a portal": Case(
        reference=items(walls=[(0, 0, 1, 0), (3, 0, 4, 0)], portals=[(1, 0, 3, 0)]),
        trace=items(walls=[(0, 0, 4, 0)], portals=[(1, 0, 3, 0)]),
        walls=Walls(2, 4, 2, 2.5, found=1, right=0.625, combined=10 / 13, off=0),
        portals=Matched(1, 1, 1, 1, 1, 1),
        lights=NONE_OF_A_KIND,
    ),
    # Acceptance scenario 1.2: an empty trace.
    # A wall of 4 cells, a portal and a light source; the trace has nothing. Every kind is
    # found 0, right is "nothing placed", the combined figure 0; walls off is blank. The
    # portal and the light source are missing. With no traced wall nothing covers the
    # portal: not blocked.
    "an empty trace": Case(
        reference=items(walls=[(0, 0, 4, 0)], portals=[(1, 2, 2, 2)], lights=[(1, 1)]),
        trace=items(),
        walls=Walls(4, 0, 0, 0, found=0, right=None, combined=0, off=None),
        portals=Matched(1, 0, 0, 0, None, 0, missing=[(1, 2, 2, 2)]),
        lights=Matched(1, 0, 0, 0, None, 0, missing=[(1, 1)]),
    ),
    # A door in two pieces: at most one matches, the other is extra; by length it is whole.
    # The doorway, its walls traced as they are (found 4 / 4, right 4 / 4, 0 off), and the
    # door, 1 cell, traced as (2, 0)-(2.8, 0) and (2.8, 0)-(3, 0).
    #   The first piece: its ends are on the door (0 and 0); the door's end (2, 0) is on it
    #     (0) and the door's end (3, 0) is 0.2 from its end (2.8, 0), within 0.25. Lengths
    #     0.8 and 1 differ by 0.2, within 0.25 x 1. It may match.
    #   The second piece: lengths 0.2 and 1 differ by 0.8. It may not.
    #   The second piece is extra. Nothing is missing, so nothing is blocked.
    #   By length the two pieces are one line and meet at (2.8, 0): made non-overlapping
    #   they are (2, 0)-(3, 0), the door itself. Found 1 / 1, right 1 / 1, combined 1.
    "a door in two pieces": Case(
        reference=DOORWAY,
        trace=items(walls=[(0, 0, 2, 0), (3, 0, 5, 0)], portals=[(2, 0, 2.8, 0), (2.8, 0, 3, 0)]),
        walls=Walls(4, 4, 4, 4, found=1, right=1, combined=1, off=0),
        portals=Matched(1, 2, 1, 1, 1, 1, extra=[(2.8, 0, 3, 0)]),
        lights=NONE_OF_A_KIND,
    ),
    # A tie: two traced light sources equally near one reference light source.
    # Reference (2, 2); traced (1.5, 2) and (2.5, 2), each 0.5 from it, within 1. Only one
    # can match; the distances are equal, so the one earlier in the file, (1.5, 2), is
    # matched and (2.5, 2) is extra. 1 of 1 found = 1; 1 of 2 right = 0.5; combined 2/3.
    # There are no walls on either side: nothing to find, nothing placed, all blank.
    "a tie": Case(
        reference=items(lights=[(2, 2)]),
        trace=items(lights=[(1.5, 2), (2.5, 2)]),
        walls=Walls(0, 0, 0, 0, found=None, right=None, combined=None, off=None),
        portals=NONE_OF_A_KIND,
        lights=Matched(1, 2, 1, 1, 0.5, 2 / 3, extra=[(2.5, 2)]),
    ),
    # A doubled wall is not more right.
    # The trace draws the reference wall twice, and 1 cell of wall from (0, 2) to (1, 2),
    # 2 cells from the reference. Length on top of length counts once: the traced length is
    # 4 + 1 = 5, not 9. Right: the 4 on the reference, 4 / 5 = 0.8 (counted twice it would
    # be 8 / 9). Found 4 / 4, 0 off. Combined 2 x 1 x 0.8 / 1.8 = 8/9.
    "a doubled wall": Case(
        reference=items(walls=[(0, 0, 4, 0)]),
        trace=items(walls=[(0, 0, 4, 0), (0, 0, 4, 0), (0, 2, 1, 2)]),
        walls=Walls(4, 5, 4, 4, found=1, right=0.8, combined=8 / 9, off=0),
        portals=NONE_OF_A_KIND,
        lights=NONE_OF_A_KIND,
    ),
    # A reference against itself.
    # Walls (0, 0)-(4, 0) and (4, 0)-(4, 3), 4 + 3 = 7 cells, and a piece of no length at
    # (1, 1), which adds no length and is never found, missed or invented. A portal, and
    # two light sources sqrt(2^2 + 1^2) = 2.24 apart, so each can match only itself.
    # Everything is found and right, 0 off, nothing missing, extra or blocked.
    "a reference against itself": Case(
        reference=items(
            walls=[(0, 0, 4, 0), (4, 0, 4, 3), (1, 1, 1, 1)],
            portals=[(1, 3, 2, 3)],
            lights=[(2.5, 1.5), (0.5, 0.5)],
        ),
        trace=items(
            walls=[(0, 0, 4, 0), (4, 0, 4, 3), (1, 1, 1, 1)],
            portals=[(1, 3, 2, 3)],
            lights=[(2.5, 1.5), (0.5, 0.5)],
        ),
        walls=Walls(7, 7, 7, 7, found=1, right=1, combined=1, off=0),
        portals=Matched(1, 1, 1, 1, 1, 1),
        lights=Matched(2, 2, 2, 1, 1, 1),
    ),
}


def same(got: Number, expected: Number) -> bool:
    if got is None or expected is None:
        return got is None and expected is None
    return math.isclose(got, expected, rel_tol=0, abs_tol=PRECISION)


def pieces(lines: list[Line] | list[XY]) -> list[Piece]:
    return [piece(*line) for line in lines]  # type: ignore[misc]


def points(positions: list[Line] | list[XY]) -> list[Point]:
    return [Point(*xy) for xy in positions]  # type: ignore[misc]


@pytest.mark.parametrize("name", list(CASES))
def test_the_score_worked_out_by_hand(name: str) -> None:
    case = CASES[name]
    got: Score = score(case.reference, case.trace, scoring())

    walls = case.walls
    for field_name in ("reference_length", "traced_length", "found_length", "right_length"):
        assert same(getattr(got.walls, field_name), getattr(walls, field_name)), field_name
    assert same(got.walls.found, walls.found), f"walls found {got.walls.found}"
    assert same(got.walls.right, walls.right), f"walls right {got.walls.right}"
    assert same(got.walls.off, walls.off), f"walls off {got.walls.off}"
    assert same(got.combined.walls, walls.combined), f"walls combined {got.combined.walls}"

    portals = case.portals
    assert (got.portals.reference, got.portals.traced, got.portals.matched) == (
        portals.reference,
        portals.traced,
        portals.matched,
    )
    assert same(got.portals.found, portals.found), f"portals found {got.portals.found}"
    assert same(got.portals.right, portals.right), f"portals right {got.portals.right}"
    assert same(got.combined.portals, portals.combined), got.combined.portals
    assert list(got.portals.missing) == pieces(portals.missing)
    assert [p.piece for p in got.portals.extra] == pieces(portals.extra)
    assert [b.piece for b in got.portals.blocked] == pieces([b for b, _ in portals.blocked])
    for blocked, (_, covered) in zip(got.portals.blocked, portals.blocked, strict=True):
        assert same(blocked.covered, covered), f"covered {blocked.covered}"

    lights = case.lights
    assert (got.lights.reference, got.lights.traced, got.lights.matched) == (
        lights.reference,
        lights.traced,
        lights.matched,
    )
    assert same(got.lights.found, lights.found), f"lights found {got.lights.found}"
    assert same(got.lights.right, lights.right), f"lights right {got.lights.right}"
    assert same(got.combined.lights, lights.combined), got.combined.lights
    assert list(got.lights.missing) == points(lights.missing)
    assert [light.position for light in got.lights.extra] == points(lights.extra)
