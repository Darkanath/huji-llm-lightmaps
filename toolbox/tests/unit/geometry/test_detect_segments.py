"""detect_segments: core.geometry.detect_segments and tools.detect_segments.run.

Written from the spec (FR-025 to FR-027, FR-046 to FR-048, FR-051, FR-053, FR-054, SC-006,
SC-014, the acceptance scenarios and edge cases of user story 5), data-model.md and research.md
R6. Every image is generated, so every line and curve in it is known exactly.
"""

import itertools
import math
import re
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np
import pytest
from numpy.typing import NDArray
from pydantic import ValidationError

from tests.support import synth
from tests.unit.geometry.conftest import (
    SAMPLE_MAPS_DIR,
    along,
    arc_ends,
    arc_length,
    chain_length_px,
    chain_points,
    chains_following,
    disc,
    distance,
    distance_to_arc,
    length_cells,
    load_request,
    make_grid,
    matching,
    members,
    px,
    units,
)
from toolbox import config
from toolbox.core import geometry as core
from toolbox.core.errors import (
    CellSizeMissing,
    ImageNotFound,
    ImageTooLarge,
    ImageUnreadable,
    RegionOutOfBounds,
)
from toolbox.models import DetectSegmentsInput, DetectSegmentsOutput, PixelRect
from toolbox.store import ids
from toolbox.store.images import ImageStore
from toolbox.tools import detect_segments

CANDIDATE_ID = re.compile(r"c-[0-9a-f]{8}")
CHAIN_ID = re.compile(r"ch-[0-9a-f]{8}")

GRID = make_grid(50)

# Straight lines, each at least one cell (50 pixels) long, none touching another.
AXIS_LINES = [
    synth.Segment(40, 40, 240, 40),
    synth.Segment(300, 60, 360, 60),
    synth.Segment(40, 90, 40, 300),
    synth.Segment(560, 40, 560, 140),
    synth.Segment(380, 400, 560, 400),
]
DIAGONAL_LINES = [
    synth.Segment(100, 100, 250, 250),
    synth.Segment(300, 120, 520, 180),
    synth.Segment(120, 420, 200, 300),
    synth.Segment(300, 250, 350, 380),
    synth.Segment(420, 370, 540, 230),
]
LINES = AXIS_LINES + DIAGONAL_LINES
LINES_IMAGE = synth.lines_image(600, 450, LINES)

# Curves on a grid of 70 pixels a cell, the cell size of the sample maps. Radii are 2 to 3
# cells. None touches another.
CURVE_GRID = make_grid(70)
CIRCLES = [synth.Arc(200, 200, 140, 0, 360), synth.Arc(640, 220, 175, 0, 360)]
ARCS = [
    synth.Arc(120, 640, 140, 270, 360),
    synth.Arc(480, 680, 150, 180, 360),
    synth.Arc(800, 850, 210, 240, 300),
]
CURVES = CIRCLES + ARCS
CURVES_IMAGE = synth.arcs_image(1000, 720, CURVES)


def rect(x: float, y: float, w: float, h: float) -> PixelRect:
    return PixelRect(x_px=x, y_px=y, width_px=w, height_px=h)


def detect(
    image: NDArray[np.uint8], grid: object = GRID, region: PixelRect | None = None, **options: float
) -> DetectSegmentsOutput:
    return core.detect_segments(image, grid, region, **options)  # pyright: ignore[reportArgumentType]


# ------------------------------------------------------------------- straight candidates


@pytest.mark.parametrize("lines", [AXIS_LINES, DIAGONAL_LINES, LINES], ids=["axis", "diag", "all"])
def test_known_lines_are_found_with_ends_within_three_pixels(lines: list[synth.Segment]) -> None:
    # SC-006: at least 95% of known lines, ends within 3 pixels, diagonal as well as not.
    output = detect(synth.lines_image(600, 450, lines))
    found = [line for line in lines if matching(output, line, GRID, 3.0)]
    assert len(found) >= 0.95 * len(lines), [line for line in lines if line not in found]


def test_result_is_in_grid_units() -> None:
    grid = make_grid(50, origin=(15, 20))
    line = synth.Segment(115, 120, 315, 120)
    output = detect(synth.lines_image(400, 300, [line]), grid)
    assert output.unit == "grid"
    (candidate,) = matching(output, line, grid)
    low, high = sorted((candidate.a.x, candidate.b.x))
    # (115 - 15) / 50 = 2 and (315 - 15) / 50 = 6; (120 - 20) / 50 = 2.
    assert low == pytest.approx(2.0, abs=3 / 50)
    assert high == pytest.approx(6.0, abs=3 / 50)
    assert candidate.a.y == pytest.approx(2.0, abs=3 / 50)


def test_a_fractional_cell_size_is_used_as_given() -> None:
    grid = make_grid(47.5, origin=(3.25, 11.5))
    line = synth.Segment(60, 80, 300, 200)
    output = detect(synth.lines_image(400, 300, [line]), grid)
    assert matching(output, line, grid)


def test_a_diagonal_edge_is_one_candidate_at_its_true_angle() -> None:
    # Acceptance scenario 3.
    line = synth.Segment(80, 60, 420, 250)
    output = detect(synth.lines_image(500, 320, [line]))
    on_line = along(output, line, GRID)
    assert len(on_line) == 1, on_line
    (candidate,) = on_line
    a, b = px(candidate.a, GRID), px(candidate.b, GRID)
    angle = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180
    assert angle == pytest.approx(math.degrees(math.atan2(190, 340)), abs=1.0)


@pytest.mark.parametrize("thickness", [1, 3, 5])
def test_the_two_sides_of_a_drawn_line_are_one_candidate(thickness: float) -> None:
    # research.md R6 step 5: candidates describing the same edge are merged before ranking.
    line = synth.Segment(60, 150, 440, 150)
    output = detect(synth.lines_image(500, 300, [line], thickness=thickness))
    assert len(output.candidates) == 1
    assert matching(output, line, GRID)


def test_fragments_of_one_line_are_one_candidate() -> None:
    # research.md R6 step 5: a line broken by a hairline gap is still one line.
    line = synth.Segment(50, 100, 450, 100)
    image = synth.lines_image(500, 200, [line])
    image[:, 250:252] = synth.BACKGROUND
    output = detect(image)
    assert len(matching(output, line, GRID)) == 1
    assert len(output.candidates) == 1


def test_the_boundary_of_a_filled_shape_is_found() -> None:
    # A wall seen as the border between two surfaces, not as a drawn line.
    image = synth.blank(500, 400)
    image[100:300, 150:400] = (120, 90, 60)
    output = detect(image)
    for side in (
        synth.Segment(150, 100, 399, 100),
        synth.Segment(150, 299, 399, 299),
        synth.Segment(150, 100, 150, 299),
        synth.Segment(399, 100, 399, 299),
    ):
        assert matching(output, side, GRID), side
    assert all(c.chain_id is None for c in output.candidates)


def test_no_edges_gives_an_empty_list() -> None:
    # Acceptance scenario 2.
    output = detect(synth.blank(300, 200))
    assert output.candidates == []
    assert output.chains == []
    assert output.truncated is False
    assert output.total_found == 0


def test_a_region_without_edges_gives_an_empty_list() -> None:
    output = detect(LINES_IMAGE, GRID, rect(60, 180, 30, 90))
    assert output.candidates == []
    assert output.chains == []
    assert output.total_found == 0


# ---------------------------------------------------------------------------- strength


def test_strength_is_between_zero_and_one_and_strongest_comes_first() -> None:
    # FR-025, FR-048: free candidates by their strength, chains by the chain's strength.
    for image, grid in ((LINES_IMAGE, GRID), (CURVES_IMAGE, CURVE_GRID)):
        output = detect(image, grid)
        assert output.candidates
        assert all(0 <= c.strength <= 1 for c in output.candidates)
        assert all(0 <= chain.strength <= 1 for chain in output.chains)
        strengths = [strength for strength, _ in units(output)]
        assert strengths == sorted(strengths, reverse=True)


def test_a_boundary_between_two_surfaces_outranks_a_line_on_one_surface() -> None:
    # research.md R6: walls separate two different surfaces; grid lines and texture do not.
    # The line is drawn in the second surface's colour, so both have the same local contrast
    # and the same length.
    other = (120, 90, 60)
    image = synth.blank(600, 400)
    image[:, 450:] = other
    image[:, 149:152] = other
    output = detect(image)
    boundary = [c for c in output.candidates if abs(px(c.a, GRID)[0] - 449.5) <= 3]
    line = [c for c in output.candidates if abs(px(c.a, GRID)[0] - 150) <= 3]
    assert len(boundary) == 1
    assert len(line) == 1
    assert boundary[0].strength > line[0].strength
    assert output.candidates[0] == boundary[0]


def test_a_faint_line_is_weaker_than_a_bold_one() -> None:
    faint = synth.lines_image(500, 300, [synth.Segment(50, 80, 450, 80)])
    faint[faint[:, :, 0] == synth.INK[0]] = (200, 190, 165)
    image = synth.lines_image(500, 300, [synth.Segment(50, 220, 450, 220)], base=faint)
    output = detect(image)
    assert len(output.candidates) == 2
    assert px(output.candidates[0].a, GRID)[1] == pytest.approx(220, abs=3)
    assert output.candidates[0].strength > output.candidates[1].strength


# -------------------------------------------------------------------------- min_length

# 0.3, 0.8 and 2 cells long.
SHORT, MEDIUM, LONG = (
    synth.Segment(50, 50, 65, 50),
    synth.Segment(50, 120, 90, 120),
    synth.Segment(50, 190, 150, 190),
)
LENGTHS_IMAGE = synth.lines_image(250, 250, [SHORT, MEDIUM, LONG])


def test_min_length_defaults_to_half_a_cell() -> None:
    assert config.MIN_CANDIDATE_LENGTH == 0.5
    output = detect(LENGTHS_IMAGE)
    assert not along(output, SHORT, GRID)
    assert matching(output, MEDIUM, GRID)
    assert matching(output, LONG, GRID)
    assert all(length_cells(c) >= 0.5 for c in output.candidates)
    assert output == detect(LENGTHS_IMAGE, min_length=config.MIN_CANDIDATE_LENGTH)


def test_min_length_is_settable() -> None:
    # FR-027.
    longer = detect(LENGTHS_IMAGE, min_length=1.0)
    assert not along(longer, MEDIUM, GRID)
    assert matching(longer, LONG, GRID)
    assert all(length_cells(c) >= 1.0 for c in longer.candidates)
    shorter = detect(LENGTHS_IMAGE, min_length=0.2)
    assert along(shorter, SHORT, GRID)


def test_min_length_applies_to_a_chain_as_a_whole_not_to_its_members() -> None:
    # Edge case "Short chain members".
    image = synth.arcs_image(500, 500, [synth.Arc(250, 250, 140, 0, 360)])
    output = detect(image, CURVE_GRID, min_length=2.0)
    assert len(output.chains) == 1
    assert any(length_cells(m) < 2.0 for m in members(output, output.chains[0]))
    # A ring 0.63 cell round is shorter than one cell in all.
    small = synth.arcs_image(200, 200, [synth.Arc(100, 100, 7, 0, 360)], thickness=1)
    assert detect(small, CURVE_GRID, min_length=1.0).candidates == []


# ---------------------------------------------------------------------- max_candidates

MANY = [
    synth.Segment(20 + 60 * column, 20 + 30 * row, 68 + 60 * column, 20 + 30 * row)
    for row in range(7)
    for column in range(10)
]
MANY_IMAGE = synth.lines_image(640, 230, MANY)
MANY_GRID = make_grid(40)


def test_max_candidates_defaults_to_sixty_and_reports_the_cut() -> None:
    # Edge case "Too many candidates".
    assert config.MAX_CANDIDATES == 60
    everything = detect(MANY_IMAGE, MANY_GRID, max_candidates=500)
    assert everything.truncated is False
    assert everything.total_found == len(everything.candidates) == len(MANY)
    output = detect(MANY_IMAGE, MANY_GRID)
    assert len(output.candidates) == 60
    assert output.truncated is True
    assert output.total_found == len(MANY)
    assert output == detect(MANY_IMAGE, MANY_GRID, max_candidates=config.MAX_CANDIDATES)


def test_max_candidates_keeps_the_strongest() -> None:
    # FR-027.
    everything = detect(LINES_IMAGE, max_candidates=500)
    assert everything.truncated is False
    assert everything.total_found == len(everything.candidates)
    cut = detect(LINES_IMAGE, max_candidates=4)
    assert cut.candidates == everything.candidates[:4]
    assert cut.truncated is True
    assert cut.total_found == everything.total_found


def test_a_limit_equal_to_the_number_found_is_not_a_cut() -> None:
    everything = detect(LINES_IMAGE, max_candidates=500)
    exact = detect(LINES_IMAGE, max_candidates=len(everything.candidates))
    assert exact == everything


# ------------------------------------------------------------------------- identifiers


def test_identifiers_follow_the_identifier_rules() -> None:
    # data-model.md "Identifier rules"; FR-026.
    for image, grid in ((LINES_IMAGE, GRID), (CURVES_IMAGE, CURVE_GRID)):
        output = detect(image, grid)
        candidate_ids = [c.id for c in output.candidates]
        chain_ids = [chain.id for chain in output.chains]
        assert all(CANDIDATE_ID.fullmatch(i) for i in candidate_ids)
        assert all(CHAIN_ID.fullmatch(i) for i in chain_ids)
        assert len(set(candidate_ids + chain_ids)) == len(candidate_ids) + len(chain_ids)


def test_a_repeated_request_gives_identical_output() -> None:
    for image, grid in ((LINES_IMAGE, GRID), (CURVES_IMAGE, CURVE_GRID)):
        first = detect(image, grid)
        detect(MANY_IMAGE, MANY_GRID)  # an unrelated call in between changes nothing
        second = detect(image.copy(), grid)
        assert first == second
        assert first.model_dump_json() == second.model_dump_json()


def test_a_candidate_identifier_depends_only_on_its_endpoints() -> None:
    seen: dict[tuple[float, float, float, float], str] = {}
    outputs = [detect(LINES_IMAGE, max_candidates=n) for n in (3, 7, 500)]
    outputs.append(detect(synth.lines_image(600, 450, AXIS_LINES)))
    for output in outputs:
        for c in output.candidates:
            key = (c.a.x, c.a.y, c.b.x, c.b.y)
            assert seen.setdefault(key, c.id) == c.id


def test_a_chain_identifier_depends_only_on_its_members() -> None:
    alone = detect(synth.arcs_image(1000, 720, CIRCLES[:1]), CURVE_GRID)
    together = detect(CURVES_IMAGE, CURVE_GRID, max_candidates=500)
    (chain,) = alone.chains
    same = [c for c in together.chains if c.candidate_ids == chain.candidate_ids]
    assert [c.id for c in same] == [chain.id]


def test_coordinates_are_rounded_to_six_decimals() -> None:
    output = detect(LINES_IMAGE, make_grid(47.3, origin=(1.7, 2.9)))
    for c in output.candidates:
        for value in (c.a.x, c.a.y, c.b.x, c.b.y, c.strength):
            assert value == round(value, config.ROUND_CELLS_DECIMALS)


# ------------------------------------------------------------------------------ chains


def test_circles_and_arcs_come_back_as_chains_within_the_deviation() -> None:
    # SC-014: at least 90% returned as chains; no point of any returned chain further from
    # the true curve than the permitted deviation (default 0.05 cell).
    assert config.CURVE_DEVIATION == 0.05
    # The limit is raised so that every curve can be returned: this is about finding them.
    output = detect(CURVES_IMAGE, CURVE_GRID, max_candidates=500)
    assert output.truncated is False
    limit = config.CURVE_DEVIATION * CURVE_GRID.cell_size_px + 1e-6
    assert output.chains
    for chain in output.chains:
        for point in chain_points(output, chain, CURVE_GRID):
            assert min(distance_to_arc(point, curve) for curve in CURVES) <= limit, chain.id
    returned = [
        curve
        for curve in CURVES
        if any(
            chain_length_px(output, chain, CURVE_GRID) >= 0.9 * arc_length(curve)
            for chain in chains_following(output, curve, CURVE_GRID, config.CURVE_DEVIATION)
        )
    ]
    assert len(returned) >= 0.9 * len(CURVES), [c for c in CURVES if c not in returned]
    assert output == detect(
        CURVES_IMAGE, CURVE_GRID, max_candidates=500, max_deviation=config.CURVE_DEVIATION
    )


def test_a_drawn_circle_is_one_closed_chain() -> None:
    # Edge case "Closed curve"; the two sides of the drawn line are one chain, not two.
    circle = CIRCLES[0]
    output = detect(synth.arcs_image(420, 420, [circle]), CURVE_GRID)
    assert len(output.chains) == 1
    (chain,) = output.chains
    assert chain.closed is True
    ring = members(output, chain)
    assert ring[-1].b == ring[0].a
    assert len(output.candidates) == len(ring)
    assert chain_length_px(output, chain, CURVE_GRID) == pytest.approx(arc_length(circle), rel=0.03)


def test_a_round_tower_is_a_closed_chain_on_its_edge() -> None:
    # A filled disc: the curve is the border between two surfaces.
    tower = synth.Arc(250, 240, 150, 0, 360)
    output = detect(disc(synth.blank(500, 480), 250, 240, 150), CURVE_GRID)
    assert len(output.chains) == 1
    (chain,) = output.chains
    assert chain.closed is True
    # The disc's last ink pixel is at the radius and the first clear one a pixel further,
    # so the border lies between them.
    limit = config.CURVE_DEVIATION * CURVE_GRID.cell_size_px + 0.5
    assert all(distance_to_arc(p, tower) <= limit for p in chain_points(output, chain, CURVE_GRID))


def test_an_arc_is_an_open_chain_from_end_to_end() -> None:
    arc = ARCS[1]
    output = detect(synth.arcs_image(1000, 720, [arc]), CURVE_GRID)
    assert len(output.chains) == 1
    (chain,) = output.chains
    assert chain.closed is False
    run = members(output, chain)
    assert run[-1].b != run[0].a
    tips = (px(run[0].a, CURVE_GRID), px(run[-1].b, CURVE_GRID))
    start, end = arc_ends(arc)
    assert (
        min(
            max(distance(tips[0], start), distance(tips[1], end)),
            max(distance(tips[0], end), distance(tips[1], start)),
        )
        <= 0.1 * CURVE_GRID.cell_size_px
    )


def test_chain_members_are_linked_end_to_end_and_carry_their_position() -> None:
    # FR-046, acceptance scenario 4, data-model.md Candidate and Chain.
    output = detect(CURVES_IMAGE, CURVE_GRID)
    assert len(output.chains) >= 4
    listed = [c.id for c in output.candidates]
    for chain in output.chains:
        run = members(output, chain)
        assert len(run) >= 2
        assert [m.chain_id for m in run] == [chain.id] * len(run)
        assert [m.chain_index for m in run] == list(range(len(run)))
        for previous, following in itertools.pairwise(run):
            assert following.a == previous.b
        assert chain.closed == (run[-1].b == run[0].a)
        # Members are listed together, in chain order (FR-048).
        first = listed.index(run[0].id)
        assert listed[first : first + len(run)] == chain.candidate_ids
    in_chains = {i for chain in output.chains for i in chain.candidate_ids}
    for candidate in output.candidates:
        assert (candidate.chain_id is None) == (candidate.chain_index is None)
        assert (candidate.id in in_chains) == (candidate.chain_id is not None)
    assert {c.chain_id for c in output.candidates if c.chain_id} == {c.id for c in output.chains}


def test_straight_lines_carry_no_chain_identifier() -> None:
    output = detect(LINES_IMAGE)
    assert output.chains == []
    assert all(c.chain_id is None and c.chain_index is None for c in output.candidates)


def test_lines_and_curves_together_are_each_returned_as_what_they_are() -> None:
    line = synth.Segment(380, 60, 380, 380)
    circle = synth.Arc(190, 210, 140, 0, 360)
    image = synth.arcs_image(450, 420, [circle], base=synth.lines_image(450, 420, [line]))
    output = detect(image, CURVE_GRID)
    (straight,) = matching(output, line, CURVE_GRID)
    assert straight.chain_id is None
    assert len(output.chains) == 1
    assert chains_following(output, circle, CURVE_GRID, config.CURVE_DEVIATION) == output.chains


@pytest.mark.parametrize("max_deviation", [0.03, 0.05, 0.1, 0.2])
def test_max_deviation_is_settable_and_respected(max_deviation: float) -> None:
    # FR-047, acceptance scenario 5. 100 pixels a cell, so 0.03 cell is 3 pixels.
    grid = make_grid(100)
    circle = synth.Arc(300, 300, 250, 0, 360)
    output = detect(synth.arcs_image(600, 600, [circle]), grid, max_deviation=max_deviation)
    assert len(output.chains) == 1
    assert chains_following(output, circle, grid, max_deviation) == output.chains
    # No more members than needed: the fewest chords that stay within the deviation of this
    # circle, with allowance for the method not being optimal.
    fewest = math.ceil(math.pi / math.acos(1 - max_deviation * 100 / circle.radius))
    assert len(output.chains[0].candidate_ids) <= 3 * fewest


def test_a_larger_deviation_uses_fewer_candidates() -> None:
    grid = make_grid(100)
    image = synth.arcs_image(600, 600, [synth.Arc(300, 300, 250, 0, 360)])
    counts = [
        len(detect(image, grid, max_deviation=d).chains[0].candidate_ids)
        for d in (0.03, 0.05, 0.1, 0.2)
    ]
    assert counts == sorted(counts, reverse=True)
    assert counts[0] > counts[-1]


def test_a_chain_is_returned_whole_or_not_at_all() -> None:
    # FR-048: the limit never cuts a chain part-way.
    lines = [synth.Segment(380, 40 + 60 * i, 520, 40 + 60 * i) for i in range(6)]
    circle = synth.Arc(190, 210, 140, 0, 360)
    image = synth.arcs_image(560, 420, [circle], base=synth.lines_image(560, 420, lines))
    everything = detect(image, CURVE_GRID, max_candidates=500)
    assert len(everything.chains) == 1
    size = len(everything.chains[0].candidate_ids)
    total = len(everything.candidates)
    assert total == size + len(lines)
    whole_seen = False
    for limit in range(1, total + 1):
        output = detect(image, CURVE_GRID, max_candidates=limit)
        assert len(output.candidates) <= limit
        assert output.total_found == total
        assert output.truncated == (len(output.candidates) < total)
        in_chain = [c for c in output.candidates if c.chain_id is not None]
        if in_chain:
            whole_seen = True
            assert output.chains == everything.chains
            assert [c.id for c in in_chain] == everything.chains[0].candidate_ids
        else:
            assert output.chains == []
        if limit < size:
            assert not in_chain
    assert whole_seen


# ------------------------------------------------------------------------------ region


def test_region_limits_detection_and_keeps_map_coordinates() -> None:
    grid = make_grid(50, origin=(10, 5))
    region = rect(260, 80, 320, 140)
    output = detect(LINES_IMAGE, grid, region)
    assert matching(output, synth.Segment(300, 120, 520, 180), grid)
    assert output.candidates
    for c in output.candidates:
        for end in (px(c.a, grid), px(c.b, grid)):
            assert region.x_px <= end[0] <= region.x_px + region.width_px
            assert region.y_px <= end[1] <= region.y_px + region.height_px


def test_omitting_the_region_means_the_whole_map() -> None:
    assert detect(LINES_IMAGE) == detect(LINES_IMAGE, GRID, rect(0, 0, 600, 450))


def test_a_line_leaving_the_region_stops_at_the_boundary() -> None:
    line = synth.Segment(50, 100, 450, 100)
    image = synth.lines_image(500, 200, [line])
    output = detect(image, GRID, rect(0, 0, 300, 200))
    assert matching(output, synth.Segment(50, 100, 299, 100), GRID)


def test_a_curve_leaving_the_region_is_a_chain_that_stops_at_the_boundary() -> None:
    # Edge case "Curve leaving the region".
    circle = synth.Arc(300, 250, 175, 0, 360)
    image = synth.arcs_image(600, 500, [circle])
    region = rect(0, 0, 300, 500)
    output = detect(image, CURVE_GRID, region)
    assert len(output.chains) == 1
    (chain,) = output.chains
    assert chain.closed is False
    assert chains_following(output, circle, CURVE_GRID, config.CURVE_DEVIATION) == [chain]
    points = chain_points(output, chain, CURVE_GRID)
    assert all(0 <= x <= 300 and 0 <= y <= 500 for x, y in points)
    run = members(output, chain)
    for tip in (px(run[0].a, CURVE_GRID), px(run[-1].b, CURVE_GRID)):
        assert 300 - tip[0] <= 3
    assert chain_length_px(output, chain, CURVE_GRID) == pytest.approx(
        arc_length(circle) / 2, rel=0.05
    )


@pytest.mark.parametrize(
    "region",
    [rect(551, 0, 50, 10), rect(0, 441, 10, 10), rect(0, 0, 600.5, 450), rect(600, 0, 1, 1)],
)
def test_region_out_of_bounds_states_the_image_size(region: PixelRect) -> None:
    with pytest.raises(RegionOutOfBounds) as caught:
        detect(LINES_IMAGE, GRID, region)
    body = caught.value.body()
    assert body.code == "region_out_of_bounds"
    assert body.field == "region"
    assert "600 by 450 pixels" in body.message


def test_region_touching_the_far_edges_is_inside() -> None:
    output = detect(LINES_IMAGE, GRID, rect(300, 200, 300, 250))
    assert output.candidates


# -------------------------------------------------------------------------------- grid


@pytest.mark.parametrize("source", ["given", "detected", "estimated"])
@pytest.mark.parametrize("confirmed", [True, False])
def test_a_gridless_image_is_processed_normally_whatever_the_grid_source(
    source: str, confirmed: bool
) -> None:
    # FR-051: no grid is drawn on this image; the cell size was given or estimated.
    texture = synth.textured_image(600, 450)
    image = synth.lines_image(600, 450, LINES, base=texture)
    grid = make_grid(50, source=source, confirmed=confirmed)
    output = detect(image, grid, max_candidates=500)
    found = [line for line in LINES if matching(output, line, grid)]
    assert len(found) >= 0.95 * len(LINES)
    assert output == detect(image, make_grid(50), max_candidates=500)


def test_no_grid_is_refused_with_cell_size_missing() -> None:
    # FR-053, FR-054, acceptance scenario 13.
    with pytest.raises(CellSizeMissing) as caught:
        detect(LINES_IMAGE, None)
    body = caught.value.body()
    assert body.code == "cell_size_missing"
    assert body.field == "grid"
    assert body.remedy == (
        "Resolve a cell size first (detect it with propose_grids, estimate it, or ask the "
        "user), then call again."
    )
    text = body.model_dump_json().lower()
    assert "pixel" not in text
    assert "px" not in text
    assert "tolerance" not in text


def test_the_input_model_requires_a_grid() -> None:
    with pytest.raises(ValidationError) as caught:
        DetectSegmentsInput.model_validate({"image_id": "img-0123456789abcdef"})
    assert [error["loc"] for error in caught.value.errors()] == [("grid",)]


def test_input_defaults_are_those_of_the_configuration() -> None:
    request = DetectSegmentsInput(image_id="img-0123456789abcdef", grid=GRID)
    assert request.region is None
    assert request.min_length == config.MIN_CANDIDATE_LENGTH
    assert request.max_candidates == config.MAX_CANDIDATES
    assert request.max_deviation == config.CURVE_DEVIATION


# ------------------------------------------------------------------------- determinism


def test_the_opencv_thread_count_comes_from_the_configuration() -> None:
    # research.md R6, R10: results do not depend on the number of processor cores.
    before = cv2.getNumThreads()
    try:
        cv2.setNumThreads(4)
        four = detect(CURVES_IMAGE, CURVE_GRID)
        assert cv2.getNumThreads() == config.OPENCV_THREADS
        cv2.setNumThreads(2)
        two = detect(CURVES_IMAGE, CURVE_GRID)
        assert four == two
    finally:
        cv2.setNumThreads(before)


def test_the_image_is_not_changed() -> None:
    image = CURVES_IMAGE.copy()
    detect(image, CURVE_GRID)
    assert np.array_equal(image, CURVES_IMAGE)


def test_an_image_with_transparency_is_read_over_white() -> None:
    white = synth.lines_image(
        300, 200, [synth.Segment(40, 100, 260, 100)], base=synth.blank(300, 200, (255, 255, 255))
    )
    rgba = np.dstack([white, np.full((200, 300), 255, dtype=np.uint8)])
    assert detect(rgba) == detect(white)


# --------------------------------------------------------------------------------- run


def request_for(image_id: str, **fields: object) -> DetectSegmentsInput:
    return DetectSegmentsInput.model_validate({"image_id": image_id, "grid": GRID, **fields})


def test_run_reads_the_image_by_identifier_and_returns_the_core_result(
    store_root: Path, put_array: Callable[[NDArray[np.uint8]], str]
) -> None:
    result = detect_segments.run(request_for(put_array(LINES_IMAGE)), store_root)
    assert isinstance(result, DetectSegmentsOutput)
    assert result == detect(LINES_IMAGE)
    assert result.candidates


def test_run_passes_every_option_on(
    store_root: Path, put_array: Callable[[NDArray[np.uint8]], str]
) -> None:
    request = DetectSegmentsInput(
        image_id=put_array(CURVES_IMAGE),
        grid=CURVE_GRID,
        region=rect(0, 0, 500, 720),
        min_length=1.0,
        max_candidates=25,
        max_deviation=0.1,
    )
    result = detect_segments.run(request, store_root)
    expected = detect(
        CURVES_IMAGE,
        CURVE_GRID,
        rect(0, 0, 500, 720),
        min_length=1.0,
        max_candidates=25,
        max_deviation=0.1,
    )
    assert result == expected
    assert result.chains


def test_run_gives_the_same_identifiers_for_the_same_request(
    store_root: Path, put_array: Callable[[NDArray[np.uint8]], str]
) -> None:
    request = request_for(put_array(LINES_IMAGE), max_candidates=6)
    first = detect_segments.run(request, store_root)
    second = detect_segments.run(request, store_root)
    assert first == second
    assert [c.id for c in first.candidates] == [c.id for c in second.candidates]


def test_run_stores_nothing(
    store_root: Path, put_array: Callable[[NDArray[np.uint8]], str]
) -> None:
    request = request_for(put_array(LINES_IMAGE))
    before = sorted(p.relative_to(store_root) for p in store_root.rglob("*"))
    detect_segments.run(request, store_root)
    assert sorted(p.relative_to(store_root) for p in store_root.rglob("*")) == before


def test_run_region_out_of_bounds_states_the_stored_image_size(
    store_root: Path, put_array: Callable[[NDArray[np.uint8]], str]
) -> None:
    request = request_for(put_array(LINES_IMAGE), region=rect(0, 0, 601, 10))
    with pytest.raises(RegionOutOfBounds, match="600 by 450 pixels"):
        detect_segments.run(request, store_root)


def test_run_image_not_found(store_root: Path) -> None:
    with pytest.raises(ImageNotFound):
        detect_segments.run(request_for("img-0123456789abcdef"), store_root)


def test_run_image_unreadable(store_root: Path) -> None:
    damaged = synth.encode_png(LINES_IMAGE)[:100]
    identifier = ids.image_id(damaged)
    (store_root / "images").mkdir()
    (store_root / "images" / f"{identifier}.png").write_bytes(damaged)
    with pytest.raises(ImageUnreadable):
        detect_segments.run(request_for(identifier), store_root)


def test_run_image_too_large(store_root: Path) -> None:
    data = synth.encode_png(synth.blank(config.MAX_INPUT_IMAGE_PX + 1, 1))
    identifier = ids.image_id(data)
    (store_root / "images").mkdir()
    (store_root / "images" / f"{identifier}.png").write_bytes(data)
    with pytest.raises(ImageTooLarge):
        detect_segments.run(request_for(identifier), store_root)


def test_example_request_runs_on_the_sample_map(store_root: Path, image_store: ImageStore) -> None:
    sample_id = image_store.put((SAMPLE_MAPS_DIR / "tavern_map_grid.png").read_bytes())
    request = DetectSegmentsInput.model_validate(load_request("detect_segments"))
    assert request.image_id == sample_id
    result = detect_segments.run(request, store_root)
    assert result.unit == "grid"
    assert 0 < len(result.candidates) <= request.max_candidates
    assert result == detect_segments.run(request, store_root)


def test_tool_module_describes_itself() -> None:
    assert detect_segments.INPUT is DetectSegmentsInput
    assert detect_segments.OUTPUT is DetectSegmentsOutput
    assert detect_segments.WRITES_TO_STORE is False
    assert detect_segments.DESCRIPTION.startswith("Find straight edges in a region of the map")
    assert "Candidates are aids, not the answer" in detect_segments.DESCRIPTION
    # FR-053: a grid is required, and the description names the refusal and its remedy.
    assert (
        "without one the call is refused with `cell_size_missing`, and the remedy is to "
        "resolve a cell size first" in detect_segments.DESCRIPTION
    )
