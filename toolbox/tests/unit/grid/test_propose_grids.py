"""propose_grids: core.grid.propose_grids and tools.propose_grids.run.

Written from the spec (FR-019, FR-020, FR-052, FR-060, FR-061, SC-002, SC-003, SC-004, the
acceptance scenarios and edge cases of user story 1), data-model.md "Grid" and "Defaults and
limits", and research.md R5 and R10. Every image is generated and labelled in ``conftest.py``,
so its grid is known exactly. An image is tested under the clause its label names, never
under what the detector returned for it.
"""

import ast
import inspect
from collections.abc import Callable, Sequence
from pathlib import Path

import cv2
import numpy as np
import pytest
from numpy.typing import NDArray
from pydantic import ValidationError

from tests.support import synth
from tests.unit.grid.conftest import (
    GRIDDED,
    HEAVY_LINES,
    NO_PATTERN,
    PATTERN,
    SAMPLE_MAPS_DIR,
    Labelled,
    checkerboard,
    faint_grid,
    load_request,
)
from toolbox import config
from toolbox.core import grid as core
from toolbox.core.errors import ImageNotFound, ImageTooLarge, ImageUnreadable
from toolbox.models import GridProposal, ProposeGridsInput, ProposeGridsOutput
from toolbox.store import ids
from toolbox.store.images import ImageStore
from toolbox.tools import propose_grids

SIZE_BAND = 0.01
"""SC-003, SC-004: a proposal is correct within 1% of the true cell size. Testing only."""
OFFSET_LIMIT_PX = 2.0
"""SC-003: and within 2 pixels of the true offset."""
SHARE = 0.9
"""SC-003 and SC-004 (b): the share of maps that must pass."""
WRONG_CONFIDENCE = 0.5
"""SC-004 (a): no wrong proposal reaches this. A test criterion only; no code uses it."""

PLAIN_70 = synth.grid_image(700, 560, 70, (35.0, 20.0), line_px=2)
TEXTURE = synth.textured_image(800, 600, seed=7)


def propose(image: NDArray[np.uint8], max_proposals: int | None = None) -> ProposeGridsOutput:
    if max_proposals is None:
        return core.propose_grids(image)
    return core.propose_grids(image, max_proposals=max_proposals)


def size_is_right(proposal: GridProposal, case: Labelled) -> bool:
    """Within 1% of the label's cell size. A half, a double or any other multiple is wrong,
    and so is every proposal on an image labelled as having no cell size."""
    if case.cell_size_px is None:
        return False
    return abs(proposal.grid.cell_size_px - case.cell_size_px) <= SIZE_BAND * case.cell_size_px


def offset_error(proposal: GridProposal, case: Labelled) -> float:
    """Largest distance on either axis from the proposal's origin to the nearest true line."""
    assert case.cell_size_px is not None
    assert case.origin_px is not None
    size = case.cell_size_px
    found = (proposal.grid.origin_px.x_px, proposal.grid.origin_px.y_px)
    errors: list[float] = []
    for got, true in zip(found, case.origin_px, strict=True):
        delta = (got - true) % size
        errors.append(min(delta, size - delta))
    return max(errors)


def top_is_right(case: Labelled) -> bool:
    output = propose(case.image)
    if not output.found:
        return False
    top = output.proposals[0]
    return size_is_right(top, case) and offset_error(top, case) <= OFFSET_LIMIT_PX


def describe(case: Labelled) -> str:
    output = propose(case.image)
    listed = ", ".join(
        f"{p.grid.cell_size_px}@({p.grid.origin_px.x_px},{p.grid.origin_px.y_px})"
        f" {p.grid.source} {p.confidence}"
        for p in output.proposals
    )
    return f"{case.name} [true {case.cell_size_px} @ {case.origin_px}]: {listed or 'not found'}"


def share_passing(cases: Sequence[Labelled], passes: Callable[[Labelled], bool]) -> float:
    return sum(1 for case in cases if passes(case)) / len(cases)


def failures(cases: Sequence[Labelled], passes: Callable[[Labelled], bool]) -> str:
    return "\n".join(describe(case) for case in cases if not passes(case))


# ------------------------------------------------------------------- the shape of a result


def test_a_visible_grid_gives_ranked_proposals_with_size_offset_and_confidence() -> None:
    # Acceptance scenario 1, FR-019.
    output = propose(PLAIN_70)
    assert output.found is True
    assert output.proposals
    top = output.proposals[0]
    assert top.grid.cell_size_px == pytest.approx(70, abs=0.7)
    assert abs(top.grid.origin_px.x_px - 35.5) <= OFFSET_LIMIT_PX
    assert abs(top.grid.origin_px.y_px - 20.5) <= OFFSET_LIMIT_PX
    assert 0 <= top.confidence <= 1


def test_no_grid_is_an_answer_and_not_an_error() -> None:
    # Acceptance scenario 2, FR-020.
    output = propose(TEXTURE)
    assert output.found is False
    assert output.proposals == []
    assert (output.image_width_px, output.image_height_px) == (800, 600)


@pytest.mark.parametrize(
    "image",
    [
        synth.blank(800, 600),
        synth.blank(1, 1),
        synth.blank(3, 700),
        synth.blank(40, 30),
        synth.grid_image(30, 30, 20),
        synth.blank(600, 400, (0, 0, 0)),
        synth.blank(600, 400, (255, 255, 255)),
    ],
    ids=["blank", "one-pixel", "sliver", "small", "smaller-than-two-cells", "black", "white"],
)
def test_an_image_with_nothing_to_measure_gives_no_grid_found(image: NDArray[np.uint8]) -> None:
    output = propose(image)
    assert output.found is False
    assert output.proposals == []
    assert (output.image_width_px, output.image_height_px) == (image.shape[1], image.shape[0])


def test_the_image_size_is_reported() -> None:
    for image in (PLAIN_70, TEXTURE, synth.grid_image(333, 517, 40)):
        output = propose(image)
        assert output.image_width_px == image.shape[1]
        assert output.image_height_px == image.shape[0]


def test_found_says_whether_there_are_proposals() -> None:
    for case in [*GRIDDED[:6], *NO_PATTERN[:6], *PATTERN]:
        output = propose(case.image)
        assert output.found is bool(output.proposals), case.name


def test_proposals_are_ranked_most_confident_first() -> None:
    for case in [*GRIDDED, *HEAVY_LINES, *PATTERN]:
        confidences = [p.confidence for p in propose(case.image, 10).proposals]
        assert confidences == sorted(confidences, reverse=True), case.name
        assert all(0 <= c <= 1 for c in confidences), case.name


def test_every_proposal_is_unconfirmed() -> None:
    # FR-060, data-model.md Grid.confirmed: propose_grids only ever emits confirmed false.
    for case in [*GRIDDED, *HEAVY_LINES, *NO_PATTERN, *PATTERN]:
        for proposal in propose(case.image, 10).proposals:
            assert proposal.grid.confirmed is False, case.name


def test_the_origin_is_normalised_and_values_are_rounded() -> None:
    # data-model.md Grid.origin_px and "Output rounding".
    for case in [*GRIDDED, *PATTERN]:
        for proposal in propose(case.image, 10).proposals:
            grid = proposal.grid
            assert 0 <= grid.origin_px.x_px < grid.cell_size_px, case.name
            assert 0 <= grid.origin_px.y_px < grid.cell_size_px, case.name
            for value in (grid.cell_size_px, grid.origin_px.x_px, grid.origin_px.y_px):
                assert round(value, config.ROUND_PX_DECIMALS) == value, case.name
            assert round(proposal.confidence, config.ROUND_CELLS_DECIMALS) == proposal.confidence


def test_no_two_proposals_are_the_same_grid() -> None:
    for case in [*GRIDDED, *PATTERN]:
        sizes = [p.grid.cell_size_px for p in propose(case.image, 10).proposals]
        for i, a in enumerate(sizes):
            for b in sizes[i + 1 :]:
                assert abs(a - b) > SIZE_BAND * min(a, b) / 2, (case.name, sizes)


# --------------------------------------------------------------------------------- SC-003


def test_sc003_top_proposal_matches_the_drawn_grid() -> None:
    # Cell sizes 20 to 200, whole and fractional, with offsets, on plain and textured ground,
    # under walls, faint, and partly covered.
    assert len(GRIDDED) >= 30
    assert {case.cell_size_px for case in GRIDDED} >= {20, 33.25, 48.5, 95.9, 98.64, 150.25, 200}
    share = share_passing(GRIDDED, top_is_right)
    assert share >= SHARE, f"{share:.0%} correct. Wrong:\n{failures(GRIDDED, top_is_right)}"


@pytest.mark.parametrize(
    ("cell", "origin"),
    [(20, (3.0, 4.0)), (70, (0.0, 0.0)), (95.9, (40.3, 7.7)), (200, (150.0, 60.0))],
)
def test_a_clean_grid_is_found_exactly(cell: float, origin: tuple[float, float]) -> None:
    case = Labelled(
        "clean", lambda: synth.grid_image(1000, 800, cell, origin), cell, origin, True, False
    )
    assert top_is_right(case), describe(case)
    assert propose(case.image).proposals[0].grid.source == "detected"


def test_fractional_cell_sizes_are_not_rounded() -> None:
    # Edge case "Grid that is not whole pixels": detection stays exact for them.
    for cell in (33.25, 48.5, 95.9, 98.64, 150.25):
        image = synth.grid_image(1600, 1200, cell, (5.0, 9.0))
        top = propose(image).proposals[0]
        assert abs(top.grid.cell_size_px - cell) <= 0.1, (cell, top.grid.cell_size_px)


# ------------------------------------------------------------------- halves and doubles


def test_a_size_is_told_from_its_half_and_its_double() -> None:
    # research.md R5: 42 came back as 84 and 98.64 as 197. Each must now come back as itself.
    for case in [*GRIDDED, *HEAVY_LINES]:
        if case.name.startswith(("plain", "textured", "heavy")):
            output = propose(case.image, 10)
            assert output.found, case.name
            assert size_is_right(output.proposals[0], case), describe(case)


def test_heavier_lines_every_few_cells_do_not_change_the_cell_size() -> None:
    for case in HEAVY_LINES:
        assert top_is_right(case), describe(case)


def test_a_multiple_never_outranks_the_true_size() -> None:
    for case in [*GRIDDED, *HEAVY_LINES]:
        proposals = propose(case.image, 10).proposals
        right = [i for i, p in enumerate(proposals) if size_is_right(p, case)]
        if not right:
            continue  # counted by SC-003 above
        assert case.cell_size_px is not None
        for index, proposal in enumerate(proposals):
            ratio = proposal.grid.cell_size_px / case.cell_size_px
            multiple = any(abs(ratio - m) <= SIZE_BAND * m for m in (0.5, 2, 3, 4, 5))
            if multiple:
                assert index > right[0], describe(case)


# -------------------------------------------------------------------- FR-060: the source


def test_a_drawn_grid_is_marked_detected() -> None:
    # data-model.md Grid.source: detected when the tool found drawn grid lines.
    plain = [case for case in GRIDDED if case.name.startswith(("plain", "textured", "walls"))]
    assert len(plain) >= 20
    for case in plain:
        output = propose(case.image)
        assert output.found, case.name
        top = output.proposals[0]
        if size_is_right(top, case):  # a wrong size is counted by SC-003, not here
            assert top.grid.source == "detected", describe(case)


def test_a_repeating_pattern_is_marked_estimated() -> None:
    # FR-060: found from a repeating pattern, not from drawn lines: estimated, every proposal.
    for case in PATTERN:
        for proposal in propose(case.image, 10).proposals:
            assert proposal.grid.source == "estimated", describe(case)


def test_a_pattern_at_the_cell_size_is_proposed() -> None:
    # SC-004 (c): a proposal within 1% of the true cell size, found from a pattern, is
    # correct. These tiles fill the image, so there is something to find.
    for case in PATTERN:
        if case.name.startswith(("checker", "tiles")):
            output = propose(case.image)
            assert output.found, case.name
            assert size_is_right(output.proposals[0], case), describe(case)
            assert output.proposals[0].grid.source == "estimated"


def test_the_source_does_not_follow_the_confidence() -> None:
    # FR-060 "whatever its confidence": a strong pattern stays estimated and a faint drawn
    # grid stays detected, whichever of the two is the more confident.
    strong_pattern = checkerboard(980, 700, 70, (0.0, 0.0), step=120)
    faint_lines = faint_grid(synth.textured_image(980, 700, seed=2), 70, (0.0, 0.0), alpha=0.3)
    pattern = propose(strong_pattern).proposals[0]
    lines = propose(faint_lines).proposals[0]
    assert pattern.grid.cell_size_px == pytest.approx(70, abs=0.7)
    assert lines.grid.cell_size_px == pytest.approx(70, abs=0.7)
    assert pattern.grid.source == "estimated"
    assert lines.grid.source == "detected"


def test_no_proposal_is_ever_marked_given() -> None:
    for case in [*GRIDDED, *HEAVY_LINES, *NO_PATTERN, *PATTERN]:
        for proposal in propose(case.image, 10).proposals:
            assert proposal.grid.source in ("detected", "estimated"), case.name


def test_nothing_without_a_drawn_grid_is_marked_detected() -> None:
    # FR-060: when the tool cannot tell, estimated. Grouped by label: no drawn grid.
    for case in [*NO_PATTERN, *PATTERN]:
        assert case.drawn_grid is False
        for proposal in propose(case.image, 10).proposals:
            assert proposal.grid.source == "estimated", describe(case)


# --------------------------------------------------------------------------------- SC-004


def test_sc004_a_no_wrong_proposal_is_confident_without_a_drawn_grid() -> None:
    # Every image labelled as having no drawn grid. Wrong means more than 1% from the true
    # cell size: halves, doubles and other multiples are wrong, and on an image labelled as
    # having no cell size every proposal is wrong.
    cases = [*NO_PATTERN, *PATTERN]
    assert all(not case.drawn_grid for case in cases)
    for case in cases:
        for proposal in propose(case.image, 10).proposals:
            if not size_is_right(proposal, case):
                assert proposal.confidence < WRONG_CONFIDENCE, describe(case)


def test_sc004_b_no_grid_found_where_nothing_repeats() -> None:
    # Every image labelled as having no drawn grid and no pattern at the cell size.
    cases = [case for case in NO_PATTERN if not case.pattern_at_cell_size]
    assert len(cases) >= 20
    assert all(not case.drawn_grid for case in cases)

    def not_found(case: Labelled) -> bool:
        output = propose(case.image)
        return output.found is False and output.proposals == []

    share = share_passing(cases, not_found)
    assert share >= SHARE, f"{share:.0%} not found. Found:\n{failures(cases, not_found)}"


def test_sc004_c_a_right_size_from_a_pattern_counts_as_correct() -> None:
    # Every image labelled as having a pattern at the cell size and no drawn grid: a proposal
    # of the right size is accepted as correct, is estimated and is unconfirmed.
    cases = [case for case in PATTERN if case.pattern_at_cell_size and not case.drawn_grid]
    right = 0
    for case in cases:
        for proposal in propose(case.image, 10).proposals:
            if size_is_right(proposal, case):
                right += 1
                assert proposal.grid.source == "estimated"
                assert proposal.grid.confirmed is False
    assert right >= 5


# ------------------------------------------------------- FR-061: confidence only orders


def _confidence_names(node: ast.AST) -> list[str]:
    names: list[str] = []
    for child in ast.walk(node):
        if isinstance(child, ast.Name) and "confidence" in child.id.lower():
            names.append(child.id)
        elif isinstance(child, ast.Attribute) and "confidence" in child.attr.lower():
            names.append(child.attr)
    return names


@pytest.mark.parametrize("module", [core, propose_grids], ids=["core", "tool"])
def test_no_code_path_branches_on_a_confidence_value(module: object) -> None:
    # No condition, comparison, assertion, filter or match in either module reads a value
    # whose name holds "confidence". Sorting by it is the one permitted use.
    tree = ast.parse(inspect.getsource(module))  # type: ignore[arg-type]
    offending: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        tests: list[ast.AST] = []
        if isinstance(node, ast.If | ast.While | ast.IfExp | ast.Assert):
            tests.append(node.test)
        elif isinstance(node, ast.Compare | ast.BoolOp | ast.Match):
            tests.append(node)
        elif isinstance(node, ast.comprehension):
            tests.extend(node.ifs)
        elif isinstance(node, ast.Call):
            called = node.func
            name = called.id if isinstance(called, ast.Name) else getattr(called, "attr", "")
            if name in ("min", "max", "filter", "clip", "where", "minimum", "maximum"):
                tests.extend(node.args)
        for test in tests:
            for name in _confidence_names(test):
                offending.append((getattr(node, "lineno", 0), name))
    assert offending == []


def _grids(output: ProposeGridsOutput) -> list[str]:
    return sorted(p.grid.model_dump_json() for p in output.proposals)


@pytest.mark.parametrize("value", [0.0, 0.5, 1.0])
def test_changing_every_confidence_changes_only_the_confidence(
    monkeypatch: pytest.MonkeyPatch, value: float
) -> None:
    # FR-061, behaviourally. ``core.rank_confidence`` is the one place a confidence is made.
    # Whatever it returns, the same grids come back with the same sources, and "found" is the
    # same: nothing but the order and the reported number can depend on it.
    cases = [*GRIDDED[:8], *HEAVY_LINES, *NO_PATTERN[:8], *PATTERN]
    before = [propose(case.image, 10) for case in cases]
    monkeypatch.setattr(core, "rank_confidence", lambda *args, **kwargs: value)  # type: ignore[reportUnknownLambdaType]
    for case, original in zip(cases, before, strict=True):
        changed = propose(case.image, 10)
        assert changed.found is original.found, case.name
        assert [p.confidence for p in changed.proposals] == [value] * len(changed.proposals)
        if len(original.proposals) < 10:
            assert _grids(changed) == _grids(original), case.name


def test_equal_confidence_is_ordered_the_same_on_every_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Edge case "Ambiguous grid": equally confident proposals are all returned, in an order
    # that is the same on every run: smaller cell size first.
    monkeypatch.setattr(core, "rank_confidence", lambda *args, **kwargs: 0.25)  # type: ignore[reportUnknownLambdaType]
    seen = 0
    for case in [*GRIDDED[:10], *HEAVY_LINES, *PATTERN]:
        first = propose(case.image, 10)
        second = propose(case.image.copy(), 10)
        assert first.model_dump_json() == second.model_dump_json()
        sizes = [p.grid.cell_size_px for p in first.proposals]
        assert sizes == sorted(sizes), case.name
        seen += len(sizes) > 1
    assert seen > 0, "no image gave two proposals, so the order was not exercised"


# ------------------------------------------------------------------- limits and defaults


def test_the_default_number_of_proposals_comes_from_the_configuration() -> None:
    assert config.MAX_PROPOSALS == 5
    assert ProposeGridsInput(image_id="img-0123456789abcdef").max_proposals == config.MAX_PROPOSALS
    assert inspect.signature(core.propose_grids).parameters["max_proposals"].default == (
        config.MAX_PROPOSALS
    )


def test_max_proposals_cuts_the_ranked_list() -> None:
    for case in [*HEAVY_LINES, *GRIDDED[:6]]:
        everything = propose(case.image, 10).proposals
        assert len(propose(case.image).proposals) <= config.MAX_PROPOSALS
        for limit in (1, 2, 5):
            assert propose(case.image, limit).proposals == everything[:limit], case.name


@pytest.mark.parametrize("limit", [0, 11, -1])
def test_max_proposals_outside_one_to_ten_is_refused(limit: int) -> None:
    with pytest.raises(ValidationError):
        ProposeGridsInput(image_id="img-0123456789abcdef", max_proposals=limit)


# ----------------------------------------------------------------------- determinism


def test_a_repeated_request_gives_identical_output() -> None:
    # SC-002.
    for case in [GRIDDED[3], GRIDDED[10], NO_PATTERN[0], PATTERN[0], PATTERN[5]]:
        first = propose(case.image, 10)
        runs: list[ProposeGridsOutput] = []
        for _ in range(9):
            propose(TEXTURE)  # an unrelated call in between changes nothing
            runs.append(propose(case.image.copy(), 10))
        assert all(run.model_dump_json() == first.model_dump_json() for run in runs), case.name


def test_the_result_does_not_depend_on_the_thread_count() -> None:
    # research.md R10: OpenCV's thread count is fixed from the configuration.
    image = GRIDDED[5].image
    before = cv2.getNumThreads()
    try:
        cv2.setNumThreads(4)
        four = propose(image)
        assert cv2.getNumThreads() == config.OPENCV_THREADS
        cv2.setNumThreads(2)
        two = propose(image)
        assert four == two
    finally:
        cv2.setNumThreads(before)


def test_the_image_is_not_changed() -> None:
    image = PLAIN_70.copy()
    propose(image)
    assert np.array_equal(image, PLAIN_70)


def test_an_image_with_transparency_is_read_over_white() -> None:
    white = synth.grid_image(
        700, 560, 70, (35.0, 20.0), line_px=2, base=synth.blank(700, 560, (255, 255, 255))
    )
    opaque = np.all(white == synth.INK, axis=2)
    rgba = np.dstack([np.full_like(white, 40), np.where(opaque, 255, 0).astype(np.uint8)])
    assert propose(rgba) == propose(white)


# ----------------------------------------------------------------------- the tool module


def request_for(image_id: str, **fields: object) -> ProposeGridsInput:
    return ProposeGridsInput.model_validate({"image_id": image_id, **fields})


def files_in(root: Path) -> list[str]:
    return sorted(str(path.relative_to(root)) for path in root.rglob("*") if path.is_file())


def test_run_reads_the_image_by_identifier(
    store_root: Path, put_array: Callable[[NDArray[np.uint8]], str]
) -> None:
    image_id = put_array(PLAIN_70)
    result = propose_grids.run(request_for(image_id), store_root)
    assert result == propose(PLAIN_70)
    assert result.found is True
    assert (result.image_width_px, result.image_height_px) == (700, 560)


def test_run_passes_max_proposals_on(
    store_root: Path, put_array: Callable[[NDArray[np.uint8]], str]
) -> None:
    image = HEAVY_LINES[0].image
    image_id = put_array(image)
    assert propose_grids.run(request_for(image_id), store_root) == propose(
        image, config.MAX_PROPOSALS
    )
    one = propose_grids.run(request_for(image_id, max_proposals=1), store_root)
    assert one == propose(image, 1)
    assert len(one.proposals) == 1


def test_run_reports_no_grid_found_without_an_error(
    store_root: Path, put_array: Callable[[NDArray[np.uint8]], str]
) -> None:
    result = propose_grids.run(request_for(put_array(TEXTURE)), store_root)
    assert result.found is False
    assert result.proposals == []
    assert (result.image_width_px, result.image_height_px) == (800, 600)


def test_run_stores_nothing_and_repeats_exactly(
    store_root: Path, put_array: Callable[[NDArray[np.uint8]], str]
) -> None:
    request = request_for(put_array(GRIDDED[9].image))
    before = files_in(store_root)
    first = propose_grids.run(request, store_root)
    second = propose_grids.run(request, store_root)
    assert first.model_dump_json() == second.model_dump_json()
    assert files_in(store_root) == before
    assert propose_grids.WRITES_TO_STORE is False


def test_run_image_not_found(store_root: Path) -> None:
    with pytest.raises(ImageNotFound):
        propose_grids.run(request_for("img-0123456789abcdef"), store_root)


def test_run_image_unreadable(store_root: Path) -> None:
    damaged = synth.encode_png(PLAIN_70)[:100]
    identifier = ids.image_id(damaged)
    (store_root / "images").mkdir()
    (store_root / "images" / f"{identifier}.png").write_bytes(damaged)
    with pytest.raises(ImageUnreadable):
        propose_grids.run(request_for(identifier), store_root)


def test_run_image_too_large(store_root: Path) -> None:
    data = synth.encode_png(synth.blank(config.MAX_INPUT_IMAGE_PX + 1, 1))
    identifier = ids.image_id(data)
    (store_root / "images").mkdir()
    (store_root / "images" / f"{identifier}.png").write_bytes(data)
    with pytest.raises(ImageTooLarge):
        propose_grids.run(request_for(identifier), store_root)


def test_example_request_runs_on_the_sample_map(store_root: Path, image_store: ImageStore) -> None:
    # That it runs and repeats. What it finds is checked against the map's label by the
    # golden test, not here.
    sample_id = image_store.put((SAMPLE_MAPS_DIR / "tavern_map_grid.png").read_bytes())
    request = ProposeGridsInput.model_validate(load_request("propose_grids"))
    assert request.image_id == sample_id
    result = propose_grids.run(request, store_root)
    assert (result.image_width_px, result.image_height_px) == (1750, 1750)
    assert len(result.proposals) <= request.max_proposals
    assert all(p.grid.confirmed is False for p in result.proposals)
    assert result == propose_grids.run(request, store_root)


def test_tool_module_describes_itself() -> None:
    assert propose_grids.INPUT is ProposeGridsInput
    assert propose_grids.OUTPUT is ProposeGridsOutput
    assert propose_grids.WRITES_TO_STORE is False
    assert propose_grids.DESCRIPTION.startswith("Measure the map for a regular square grid")
    # FR-060: every proposal is unconfirmed, whatever its source.
    assert (
        "Every proposal is unconfirmed, whatever its source: the user must confirm it "
        "before export." in propose_grids.DESCRIPTION
    )
    assert "never a licence to skip confirmation" in propose_grids.DESCRIPTION
    assert "do not treat any value as a threshold" in propose_grids.DESCRIPTION
