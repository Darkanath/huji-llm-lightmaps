"""The grid proposal (task T021; FR-011 to FR-014; data-model.md "Grid measurement").

The proposal is the toolbox's first measurement of the original image, turned into a number of
columns the grid rule accepts. No model is called and nothing is confirmed.
"""

from pathlib import Path

import pytest

from tests.replay.clock import HandClock
from tests.replay.service import image_bytes
from tests.replay.toolbox import FakeToolbox
from tracer.maps.grid import GridRefusal, confirm_grid
from tracer.maps.proposal import (
    GridMeasurement,
    Proposal,
    measure_grid,
    proposal_for,
    proposed_columns,
)
from tracer.store import Store
from tracer.toolbox import (
    InvalidToolboxReply,
    ToolboxError,
    ToolboxTimedOut,
    ToolboxUnreachable,
    ToolFailed,
    ToolSucceeded,
)

MAX_COLUMNS = 60
TOLERANCE = 0.25


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path)


@pytest.fixture
def toolbox(store: Store) -> FakeToolbox:
    return FakeToolbox(store, HandClock())


@pytest.fixture
def image_id(store: Store) -> str:
    return store.write_image(image_bytes(400, 300))


def measured(
    cell: float,
    origin: tuple[float, float] = (0.0, 0.0),
    source: str = "detected",
    confidence: float = 0.8,
    more: int = 0,
) -> ToolSucceeded:
    def one(size: float, sure: float) -> dict[str, object]:
        return {
            "grid": {
                "cell_size_px": size,
                "origin_px": {"x_px": origin[0], "y_px": origin[1]},
                "source": source,
                "confirmed": False,
            },
            "confidence": sure,
        }

    proposals = [one(cell, confidence)] + [one(cell * 2, 0.1) for _ in range(more)]
    return ToolSucceeded(
        {"found": True, "proposals": proposals, "image_width_px": 400, "image_height_px": 300}
    )


# --- the measurement --------------------------------------------------------------------------


async def test_the_first_proposal_of_the_toolbox_is_the_measurement(
    toolbox: FakeToolbox, image_id: str
) -> None:
    toolbox.answer_next("propose_grids", measured(66.5, (3.0, 70.5), "estimated", 0.4, more=2))

    measurement = await measure_grid(toolbox, image_id, TOLERANCE)

    assert measurement.status == "found"
    assert measurement.source == "estimated"
    assert measurement.cell_size_px == 66.5
    assert measurement.origin_px == (3.0, 70.5)
    assert measurement.confidence == 0.4
    assert [(call.tool, call.arguments) for call in toolbox.calls] == [
        ("propose_grids", {"image_id": image_id})
    ]


@pytest.mark.parametrize(
    ("origin", "offset", "from_corner"),
    [
        ((0.0, 0.0), (0.0, 0.0), False),
        ((100.0, 200.0), (0.0, 0.0), False),  # whole cells in from the corner: aligned
        ((10.0, 0.0), (10.0, 0.0), False),
        ((90.0, 0.0), (-10.0, 0.0), False),  # nearer the next line: taken to that side
        ((25.0, 0.0), (25.0, 0.0), False),  # exactly the tolerance is not above it
        ((0.0, 26.0), (0.0, 26.0), True),
        ((0.0, 174.0), (0.0, -26.0), True),
        ((50.0, 50.0), (50.0, 50.0), True),  # half a cell: as far as it can be
        ((-10.0, 310.0), (-10.0, 10.0), False),
    ],
)
async def test_the_offset_is_the_origin_modulo_the_cell_taken_to_the_nearer_side(
    toolbox: FakeToolbox,
    image_id: str,
    origin: tuple[float, float],
    offset: tuple[float, float],
    from_corner: bool,
) -> None:
    """FR-083: a grid measured a whole cell in from the corner is aligned with the corner."""
    toolbox.answer_next("propose_grids", measured(100.0, origin))

    measurement = await measure_grid(toolbox, image_id, TOLERANCE)

    assert measurement.offset_px == pytest.approx(offset)
    assert measurement.offset_from_corner is from_corner


async def test_nothing_found_is_not_found(toolbox: FakeToolbox, image_id: str) -> None:
    nothing: dict[str, object] = {
        "found": False,
        "proposals": [],
        "image_width_px": 400,
        "image_height_px": 300,
    }
    toolbox.answer_next("propose_grids", ToolSucceeded(nothing))

    assert await measure_grid(toolbox, image_id, TOLERANCE) == GridMeasurement("not_found")


@pytest.mark.parametrize(
    "answer",
    [
        ToolFailed("image_unreadable", "image_id", "the file is not readable", None, None),
        ToolboxUnreachable("propose_grids: the toolbox could not be reached"),
        ToolboxTimedOut("propose_grids: no answer"),
        InvalidToolboxReply("propose_grids: the result holds no output object"),
        ToolSucceeded({"found": True, "proposals": []}),
        ToolSucceeded({"found": True, "proposals": [{"grid": {"cell_size_px": "wide"}}]}),
        ToolSucceeded({"found": True, "proposals": [{"grid": {"cell_size_px": 0}}]}),
        ToolSucceeded({}),
    ],
    ids=[
        "the tool's own error",
        "unreachable",
        "timed out",
        "not the contract",
        "found without a proposal",
        "a cell that is no number",
        "a cell of no size",
        "an empty output",
    ],
)
async def test_a_measurement_that_could_not_be_made_is_unavailable(
    toolbox: FakeToolbox, image_id: str, answer: ToolSucceeded | ToolFailed | ToolboxError
) -> None:
    toolbox.answer_next("propose_grids", answer)

    assert await measure_grid(toolbox, image_id, TOLERANCE) == GridMeasurement("unavailable")


# --- the columns ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("width", "height", "cell", "columns"),
    [
        (400, 300, 100.0, 4),
        (2800, 2100, 70.0, 40),
        (400, 300, 99.2, 4),
        (400, 300, 66.4, 6),
        # A cell wider than the map: the widest cell the rule accepts (one column of 400 px
        # leaves no complete row on a map 300 px high).
        (400, 300, 1000.0, 2),
        # More cells than allowed: the narrowest cell the rule accepts (58 to 60 columns of
        # 6 px would crop too much).
        (400, 300, 0.5, 57),
        # 1000 wide at 16 px would be 62 or 60 columns; 60 crops 40 px, which the rule refuses.
        (1000, 800, 16.0, 58),
    ],
)
def test_the_columns_are_the_usable_number_whose_cell_is_nearest_the_measured_one(
    width: int, height: int, cell: float, columns: int
) -> None:
    proposed = proposed_columns(cell, width, height, MAX_COLUMNS)

    assert proposed == columns
    confirm_grid(width, height, columns, MAX_COLUMNS, crop_consent=True)  # the rule accepts it


def test_of_two_numbers_equally_near_the_smaller_is_proposed() -> None:
    # 420 wide: 4 columns give 105 px, 5 give 84 px; 94.5 px is as far from both.
    assert proposed_columns(94.5, 420, 420, MAX_COLUMNS) == 4


def test_a_map_no_number_of_columns_fits_has_none() -> None:
    # One pixel high and two wide: one column gives a cell of 2 and no complete row; two give
    # a cell of 1 and one row, so with the most columns at 1 nothing is usable.
    with pytest.raises(GridRefusal):
        confirm_grid(2, 1, 1, 1, crop_consent=True)

    assert proposed_columns(2.0, 2, 1, 1) is None


# --- the proposal -----------------------------------------------------------------------------


def test_a_found_grid_is_proposed_with_its_source() -> None:
    detected = GridMeasurement("found", "detected", 100.0, (0.0, 0.0), (0.0, 0.0), False, 0.9)
    estimated = GridMeasurement("found", "estimated", 66.4, (0.0, 0.0), (0.0, 0.0), False, 0.2)

    assert proposal_for(detected, 400, 300, MAX_COLUMNS) == Proposal(4, "detected", None)
    assert proposal_for(estimated, 400, 300, MAX_COLUMNS) == Proposal(6, "estimated", None)


def test_the_confidence_and_the_offset_change_nothing_of_the_proposal() -> None:
    """Recorded only: no code branches on either."""
    sure = GridMeasurement("found", "detected", 100.0, (0.0, 0.0), (0.0, 0.0), False, 1.0)
    unsure = GridMeasurement("found", "detected", 100.0, (50.0, 50.0), (50.0, 50.0), True, 0.0)

    assert proposal_for(sure, 400, 300, MAX_COLUMNS) == proposal_for(unsure, 400, 300, MAX_COLUMNS)


@pytest.mark.parametrize(
    ("measurement", "said"),
    [
        (GridMeasurement("not_found"), "No grid could be found on this map."),
        (GridMeasurement("unavailable"), "The grid could not be measured just now."),
    ],
)
def test_no_measurement_is_not_available_with_a_plain_reason(
    measurement: GridMeasurement, said: str
) -> None:
    assert proposal_for(measurement, 400, 300, MAX_COLUMNS) == Proposal(None, None, said)


def test_a_grid_no_number_of_columns_fits_is_not_available() -> None:
    found = GridMeasurement("found", "detected", 2.0, (0.0, 0.0), (0.0, 0.0), False, 0.9)

    assert proposal_for(found, 2, 1, 1) == Proposal(
        None, None, "No number of columns fits this map."
    )


async def test_the_tolerance_is_the_one_given(toolbox: FakeToolbox, image_id: str) -> None:
    toolbox.answer_next("propose_grids", measured(100.0, (30.0, 0.0)))
    toolbox.answer_next("propose_grids", measured(100.0, (30.0, 0.0)))

    assert (await measure_grid(toolbox, image_id, 0.25)).offset_from_corner is True
    assert (await measure_grid(toolbox, image_id, 0.4)).offset_from_corner is False
