"""The three committed references, as the command reads them.

The counts of spec SC-006, and the lengths and pieces of no length of research.md, "What
was read, 2026-12-14".
"""

import math
from pathlib import Path

import pytest

from evaluation.config import CONFIG_VARIABLE, load
from evaluation.geometry import length
from evaluation.uvtt import Reference, read_reference

ROOT = Path(__file__).resolve().parents[3]
SETTINGS = load({CONFIG_VARIABLE: str(ROOT / "config" / "lightmaps.toml")})


def reference(name: str) -> Reference:
    found = next(m for m in SETTINGS.maps if m.name == name)
    return read_reference(
        ROOT / SETTINGS.references_dir, found, SETTINGS.scoring.overlap_tolerance_cells
    )


# map: polylines, pieces, pieces of no length, wall length, portals, light sources,
# shortest and longest portal. The wall length is the reference's total, with length drawn
# twice counted once (research R4): what walls found is a share of.
EXPECTED = {
    "castle": (8, 168, 1, 193.511, 17, 6, 0.79, 1.02),
    "mine": (11, 832, 0, 188.474, 4, 6, 1.00, 1.99),
    "tavern": (35, 50, 4, 87.832, 23, 6, 0.76, 2.98),
}

# The plain sum of every piece's length. Only the mine's differs from its total: four of
# its pieces are drawn twice, 0.151 cell in all.
PLAIN_SUM = {"castle": 193.511, "mine": 188.625, "tavern": 87.832}


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_the_counts_of_each_reference(name: str) -> None:
    polylines, pieces, no_length, wall_length, portals, lights, shortest, longest = EXPECTED[name]
    found = reference(name)
    counts = found.counts
    assert (counts.polylines, counts.pieces, counts.pieces_of_no_length) == (
        polylines,
        pieces,
        no_length,
    )
    assert round(counts.wall_length, 3) == wall_length
    assert round(math.fsum(length(w.piece) for w in found.items.walls), 3) == PLAIN_SUM[name]
    assert (counts.portals, counts.lights) == (portals, lights)
    portal_lengths = [length(p.piece) for p in found.items.portals]
    assert round(min(portal_lengths), 2) == shortest
    assert round(max(portal_lengths), 2) == longest


def test_the_castle_piece_of_no_length_is_the_repeated_point_at_11_20() -> None:
    empty = [w.piece for w in reference("castle").items.walls if length(w.piece) == 0]
    assert len(empty) == 1
    assert math.isclose(empty[0].a.x, 11) and math.isclose(empty[0].a.y, 20)


def test_the_shortest_wall_piece_of_the_mine() -> None:
    lengths = [length(w.piece) for w in reference("mine").items.walls]
    assert round(min(lengths), 3) == 0.011
