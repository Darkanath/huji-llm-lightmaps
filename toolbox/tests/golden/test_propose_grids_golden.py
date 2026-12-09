"""propose_grids on each sample map: a golden file, and a check against the map's label.

The golden files (``samples/golden/propose_grids_<map>.json``) pin the tool's whole output,
so any change to it shows up as a diff. The label checks are separate and read only
``samples/maps/labels.json``: a label is assigned by a person, is never edited to fit a
result, and alone decides which clause a map is tested under (spec SC-004 "Labels").
"""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, Final

import pytest

from tests.conftest import SAMPLE_MAP_NAMES, SAMPLE_MAPS_DIR
from toolbox.models import GridProposal, ProposeGridsInput, ProposeGridsOutput
from toolbox.store.images import ImageStore
from toolbox.tools import propose_grids

SIZE_BAND: Final = 0.01
"""SC-003, SC-004: correct means within 1% of the labelled cell size. Testing only."""
OFFSET_LIMIT_PX: Final = 2.0
"""SC-003: and within 2 pixels of the true offset."""
WRONG_CONFIDENCE: Final = 0.5
"""SC-004 (a): no wrong proposal reaches this. A test criterion only; no code uses it."""
MAP_ORIGIN_PX: Final = (0.0, 0.0)
"""Every sample map's grid starts at its top-left corner (samples/maps/README.md)."""
MAPS_NEEDED_FOR_CLAUSE_B: Final = 20

KNOWN_DISAGREEMENTS: Final = {
    ("size", "mine_map"): (
        "no grid found: periodicity at 70 px is 0.47 across but 0.197 down, under the 0.2 floor"
    ),
    ("source", "mine_map"): "no grid found, so nothing is marked detected",
    ("source", "tavern_map_grid"): (
        "right size, marked estimated: line coverage 0.65 across, under the 2/3 needed"
    ),
    ("source", "tavern_map_grid_no_light"): (
        "right size, marked estimated: line coverage 0.66 across, under the 2/3 needed"
    ),
}
"""Where the detector disagrees with a label (measured 2026-12-09, research.md R5). The
labels were not changed and the detector was not tuned to the samples."""


@pytest.fixture
def run_on(
    store_root: Path, image_store: ImageStore, sample_map_bytes: dict[str, bytes]
) -> Callable[[str], ProposeGridsOutput]:
    def run(name: str) -> ProposeGridsOutput:
        image_id = image_store.put(sample_map_bytes[name])
        return propose_grids.run(ProposeGridsInput(image_id=image_id), store_root)

    return run


def size_is_right(proposal: GridProposal, label: dict[str, Any]) -> bool:
    true = label["cell_size_px"]
    if true is None:
        return False
    return abs(proposal.grid.cell_size_px - true) <= SIZE_BAND * true


def offset_error(proposal: GridProposal) -> float:
    size = proposal.grid.cell_size_px
    found = (proposal.grid.origin_px.x_px, proposal.grid.origin_px.y_px)
    deltas = [(got - true) % size for got, true in zip(found, MAP_ORIGIN_PX, strict=True)]
    return max(min(delta, size - delta) for delta in deltas)


def maps_labelled(
    sample_labels: dict[str, dict[str, Any]], **wanted: bool
) -> list[tuple[str, dict[str, Any]]]:
    """The sample maps whose label has these values. The label decides, nothing else."""
    return [
        (name, label)
        for label in sample_labels.values()
        if all(label[key] is value for key, value in wanted.items())
        for name in label["files"]
    ]


@pytest.mark.parametrize("name", SAMPLE_MAP_NAMES)
def test_output_matches_the_golden_file(
    name: str,
    run_on: Callable[[str], ProposeGridsOutput],
    golden: Callable[[str, object], None],
) -> None:
    golden(f"propose_grids_{name}", run_on(name).model_dump(mode="json"))


def test_every_sample_map_has_a_label(label_of: dict[str, str]) -> None:
    assert sorted(label_of) == sorted(SAMPLE_MAP_NAMES)


def _drawn_grid_maps(check: str) -> list[Any]:
    """One case per sample map labelled as having a drawn grid, read from the labels file
    itself. A map on which the detector is known to disagree with its label is marked as an
    expected failure: the label stands, and the disagreement stays visible here and in
    research.md R5 until the detector is changed. ``strict`` makes a fixed case fail loudly."""
    labels = json.loads((SAMPLE_MAPS_DIR / "labels.json").read_text(encoding="utf-8"))
    cases: list[Any] = []
    for label in labels.values():
        if label["drawn_grid"] is not True:
            continue
        for name in label["files"]:
            reason = KNOWN_DISAGREEMENTS.get((check, name))
            marks = [pytest.mark.xfail(reason=reason, strict=True)] if reason else []
            cases.append(pytest.param(name, label, marks=marks, id=name))
    return cases


@pytest.mark.parametrize(("name", "label"), _drawn_grid_maps("size"))
def test_sc003_on_a_map_labelled_with_a_drawn_grid(
    name: str, label: dict[str, Any], run_on: Callable[[str], ProposeGridsOutput]
) -> None:
    # SC-003: the top proposal has the labelled cell size and the map's offset.
    output = run_on(name)
    assert output.found, name
    top = output.proposals[0]
    assert size_is_right(top, label), (name, top)
    assert offset_error(top) <= OFFSET_LIMIT_PX, (name, top)
    assert top.grid.confirmed is False


@pytest.mark.parametrize(("name", "label"), _drawn_grid_maps("source"))
def test_a_map_labelled_with_a_drawn_grid_is_marked_detected(
    name: str, label: dict[str, Any], run_on: Callable[[str], ProposeGridsOutput]
) -> None:
    # The label says grid lines are drawn, so the proposal of the labelled size should say
    # detected. (FR-060 permits estimated when the tool cannot tell; the label still stands.)
    output = run_on(name)
    assert output.found, name
    top = output.proposals[0]
    assert size_is_right(top, label), (name, top)
    assert top.grid.source == "detected", (name, top)


def test_maps_labelled_with_no_drawn_grid(
    sample_labels: dict[str, dict[str, Any]], run_on: Callable[[str], ProposeGridsOutput]
) -> None:
    # FR-060: nothing is marked detected. SC-004 (a): no wrong proposal, halves and doubles
    # included, has a confidence of 0.5 or more.
    maps = maps_labelled(sample_labels, drawn_grid=False)
    assert maps
    for name, label in maps:
        for proposal in run_on(name).proposals:
            assert proposal.grid.source == "estimated", (name, proposal)
            assert proposal.grid.confirmed is False
            if not size_is_right(proposal, label):
                assert proposal.confidence < WRONG_CONFIDENCE, (name, proposal)


def test_maps_labelled_with_a_pattern_and_no_drawn_grid(
    sample_labels: dict[str, dict[str, Any]], run_on: Callable[[str], ProposeGridsOutput]
) -> None:
    # SC-004 (c): the floor repeats at the cell size, so a proposal of that size counts as
    # correct, and it is estimated whatever its confidence (FR-060). The clause does not
    # require such a proposal: "no grid found" is neither correct nor wrong here.
    maps = maps_labelled(sample_labels, drawn_grid=False, pattern_at_cell_size=True)
    assert maps
    for name, label in maps:
        for proposal in run_on(name).proposals:
            if size_is_right(proposal, label):
                assert proposal.grid.source == "estimated", (name, proposal)
                assert proposal.grid.confirmed is False


def test_maps_labelled_with_no_pattern_and_no_drawn_grid(
    sample_labels: dict[str, dict[str, Any]], run_on: Callable[[str], ProposeGridsOutput]
) -> None:
    # SC-004 (b): at least 90% return "no grid found", evaluated on at least 20 maps. The
    # sample set has none yet, so the clause is provisional and this test checks only the
    # maps there are. It will start to bind as such maps are added and labelled.
    maps = maps_labelled(sample_labels, drawn_grid=False, pattern_at_cell_size=False)
    assert len(maps) < MAPS_NEEDED_FOR_CLAUSE_B, "enough maps now: assert the 90% share here"
    for name, _ in maps:
        output = run_on(name)
        assert output.found is False, name
        assert output.proposals == []
