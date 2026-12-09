"""Tolerances, limits, rounding precision and the OpenCV thread count.

The single home of the values in data-model.md "Defaults and limits". Tolerances are distances
in grid cells (FR-049, FR-050), except ``MERGE_ANGLE_TOLERANCE_DEG``. Nothing here reads the
environment: a value changes only by changing this file.

The input models repeat the tolerance defaults in their schemas, because the models layer may
import nothing else from the package; a test keeps the two in step.
"""

from typing import Final

# Tolerances, in cells.
SNAP_TOLERANCE: Final = 0.25
"""``snap_points``: farthest a point moves to a target."""
JOIN_TOLERANCE: Final = 0.10
"""``join_endpoints``: farthest apart two ends may be and still be joined."""
MERGE_GAP_TOLERANCE: Final = 0.10
"""``merge_segments``: largest gap bridged between collinear walls."""
DUPLICATE_TOLERANCE: Final = 0.10
"""``combine_areas``: how close two items must be to count as one."""
MERGE_OFFSET_TOLERANCE: Final = 0.05
"""``merge_segments``: largest sideways distance still treated as collinear."""
CURVE_DEVIATION: Final = 0.05
"""``detect_segments``: how far a chain may stray from the curve it follows."""
MIN_CANDIDATE_LENGTH: Final = 0.5
"""``detect_segments``: shortest straight candidate."""

MERGE_ANGLE_TOLERANCE_DEG: Final = 2.0
"""``merge_segments``: largest difference in direction still treated as collinear, in degrees."""

# Counts.
MAX_CANDIDATES: Final = 60
"""``detect_segments``: candidates returned by default."""
MAX_PROPOSALS: Final = 5
"""``propose_grids``: proposals returned by default."""

# Output rounding (research.md R10): floats are rounded once, at the output boundary.
ROUND_CELLS_DECIMALS: Final = 6
ROUND_PX_DECIMALS: Final = 3

# Image limits.
MAX_INPUT_IMAGE_PX: Final = 8192
"""Largest image any tool reads, in pixels on the longer side."""
MAX_OUTPUT_IMAGE_PX: Final = 4096
"""Largest image an image tool returns, in pixels on the longer side."""
MAX_SCALE: Final = 8
"""Largest enlargement an image tool applies."""

# The two export checks stated in pixels (data-model.md "Coordinate systems").
EXPORT_CELL_SIZE_TOLERANCE_PX: Final = 0.01
"""Farthest a cell size may be from a whole number and still be exported (FR-059)."""
EXPORT_MAP_SIZE_TOLERANCE_PX: Final = 1.0
"""Largest disagreement between ``map_size * pixels_per_grid`` and the image size."""

# Determinism (research.md R10).
OPENCV_THREADS: Final = 1
"""Fixed, so results do not depend on the number of processor cores."""
