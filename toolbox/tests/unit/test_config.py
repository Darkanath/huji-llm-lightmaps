"""Every value in data-model.md "Defaults and limits" lives in ``toolbox.config``."""

import pytest

from toolbox import config


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        # Tolerances, in cells (FR-049, FR-050).
        ("SNAP_TOLERANCE", 0.25),
        ("JOIN_TOLERANCE", 0.10),
        ("MERGE_GAP_TOLERANCE", 0.10),
        ("DUPLICATE_TOLERANCE", 0.10),
        ("MERGE_OFFSET_TOLERANCE", 0.05),
        ("CURVE_DEVIATION", 0.05),
        ("MIN_CANDIDATE_LENGTH", 0.5),
        # The one tolerance that is an angle, in degrees.
        ("MERGE_ANGLE_TOLERANCE_DEG", 2.0),
        # Counts.
        ("MAX_CANDIDATES", 60),
        ("MAX_PROPOSALS", 5),
        # Output rounding, in decimal places.
        ("ROUND_CELLS_DECIMALS", 6),
        ("ROUND_PX_DECIMALS", 3),
        # Image limits, in pixels on the longer side, and enlargement.
        ("MAX_INPUT_IMAGE_PX", 8192),
        ("MAX_OUTPUT_IMAGE_PX", 4096),
        ("MAX_SCALE", 8),
        # The two export checks stated in pixels (data-model.md "Coordinate systems").
        ("EXPORT_CELL_SIZE_TOLERANCE_PX", 0.01),
        ("EXPORT_MAP_SIZE_TOLERANCE_PX", 1.0),
    ],
)
def test_default_matches_data_model(name: str, expected: float) -> None:
    value = getattr(config, name)
    assert value == expected
    assert type(value) is type(expected)


def test_opencv_thread_count_is_fixed_and_independent_of_the_machine() -> None:
    # research.md R10: a fixed count, so results do not depend on the number of cores.
    assert config.OPENCV_THREADS == 1


def test_rounding_in_cells_is_inside_sc005_at_the_largest_tested_cell_size() -> None:
    # research.md R10: 6 decimals of a cell is well inside 0.01 pixel at 200 pixels per cell.
    assert 0.5 * 10.0**-config.ROUND_CELLS_DECIMALS * 200 < 0.01
