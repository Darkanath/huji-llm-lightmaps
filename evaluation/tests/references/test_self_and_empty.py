"""Each committed reference against itself (spec SC-001) and against a trace with nothing
on it (spec SC-002), at the settings of the committed configuration.
"""

import dataclasses

import pytest

from evaluation.config import CONFIG_VARIABLE, load
from evaluation.items import Items
from evaluation.score import Combined, score
from evaluation.uvtt import read_references

from .test_counts import ROOT

SETTINGS = load({CONFIG_VARIABLE: str(ROOT / "config" / "lightmaps.toml")})
REFERENCES = {
    r.map: r
    for r in read_references(
        dataclasses.replace(SETTINGS, references_dir=ROOT / SETTINGS.references_dir)
    )
}
PRECISION = 1e-9


@pytest.mark.parametrize("name", ["castle", "mine", "tavern"])
def test_a_reference_against_itself(name: str) -> None:
    items = REFERENCES[name].items
    got = score(items, items, SETTINGS.scoring)
    for kind in (got.walls, got.portals, got.lights):
        assert kind.found == pytest.approx(1, abs=PRECISION)
        assert kind.right == pytest.approx(1, abs=PRECISION)
    assert got.walls.off == pytest.approx(0, abs=PRECISION)
    assert got.walls.found_length == pytest.approx(REFERENCES[name].counts.wall_length)
    assert (got.portals.missing, got.portals.extra, got.portals.blocked) == ((), (), ())
    assert (got.lights.missing, got.lights.extra) == ((), ())
    assert got.combined == pytest.approx(Combined(1, 1, 1), abs=PRECISION)


@pytest.mark.parametrize("name", ["castle", "mine", "tavern"])
def test_a_reference_against_an_empty_trace(name: str) -> None:
    reference = REFERENCES[name]
    got = score(reference.items, Items((), (), ()), SETTINGS.scoring)
    assert (got.walls.found, got.portals.found, got.lights.found) == (0, 0, 0)
    assert (got.walls.right, got.portals.right, got.lights.right) == (None, None, None)
    assert got.walls.off is None
    assert got.combined == Combined(0, 0, 0)
    assert len(got.portals.missing) == reference.counts.portals
    assert len(got.lights.missing) == reference.counts.lights
    assert got.portals.blocked == ()
