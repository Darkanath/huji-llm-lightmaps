"""One score: a reference's items, a trace's items and the settings in, a score out
(data-model.md section 5). The hand-worked maps are in tests/cases/.
"""

import dataclasses

import pytest

from evaluation.geometry import Point
from evaluation.items import Items, Light, Portal, Wall
from evaluation.lights import score_lights
from evaluation.portals import Blocked, score_portals
from evaluation.score import Combined, Score, combined, score
from evaluation.walls import score_walls
from tests.support import piece, scoring

DOOR = piece(2, 0, 3, 0)
REFERENCE = Items(
    walls=(Wall(piece(0, 0, 2, 0), None), Wall(piece(3, 0, 5, 0), None)),
    portals=(Portal(DOOR, None),),
    lights=(Light(Point(1, 1), None),),
)
NOTHING = Items((), (), ())


@pytest.mark.parametrize(
    ("found", "right", "expected"),
    [
        (0.5, 1.0, 2 / 3),  # the harmonic mean: 2 x 0.5 x 1 / (0.5 + 1)
        (1.0, 1.0, 1.0),
        (0.0, 0.5, 0.0),  # 0 when either is 0
        (0.5, 0.0, 0.0),
        (0.0, 0.0, 0.0),
        (0.0, None, 0.0),  # nothing placed: found is then 0
        (None, 0.0, None),  # nothing to find: blank
        (None, None, None),
    ],
)
def test_the_combined_figure(
    found: float | None, right: float | None, expected: float | None
) -> None:
    assert combined(found, right) == expected


def test_a_score_is_the_three_kinds_each_with_its_combined_figure() -> None:
    trace = Items(
        walls=(Wall(piece(0, 0, 5, 0), "w1"),),
        portals=(Portal(piece(7, 7, 8, 7), "p1"),),
        lights=(Light(Point(1, 1.5), "l1"), Light(Point(4, 4), "l2")),
    )
    got = score(REFERENCE, trace, scoring())
    reference_walls = [w.piece for w in REFERENCE.walls]
    assert got.walls == score_walls(reference_walls, [piece(0, 0, 5, 0)], scoring())
    assert got.portals == score_portals(
        REFERENCE.portals, trace.portals, [piece(0, 0, 5, 0)], scoring()
    )
    assert got.lights == score_lights(REFERENCE.lights, trace.lights, scoring())
    assert got.combined == Combined(
        walls=combined(got.walls.found, got.walls.right),
        portals=combined(got.portals.found, got.portals.right),
        lights=combined(got.lights.found, got.lights.right),
    )
    # The trace's own wall, drawn across the doorway, is what blocks the missing door.
    assert got.portals.blocked == (Blocked(DOOR, 1.0),)


def test_an_empty_trace_has_placed_nothing() -> None:
    got = score(REFERENCE, NOTHING, scoring())
    assert (got.walls.found, got.portals.found, got.lights.found) == (0, 0, 0)
    assert (got.walls.right, got.portals.right, got.lights.right) == (None, None, None)
    assert got.walls.off is None
    assert got.combined == Combined(0, 0, 0)


def test_a_reference_with_nothing_has_nothing_to_find() -> None:
    got = score(NOTHING, REFERENCE, scoring())
    assert (got.walls.found, got.portals.found, got.lights.found) == (None, None, None)
    assert (got.walls.right, got.portals.right, got.lights.right) == (0, 0, 0)
    assert got.combined == Combined(None, None, None)


def test_there_is_no_figure_across_the_kinds() -> None:
    # Spec FR-021: a score holds each kind and nothing that joins them.
    assert [f.name for f in dataclasses.fields(Score)] == ["walls", "portals", "lights", "combined"]
    assert [f.name for f in dataclasses.fields(Combined)] == ["walls", "portals", "lights"]
