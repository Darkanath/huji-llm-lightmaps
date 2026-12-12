"""The ``merge_segments`` tool: its agent-facing description and its ``run`` function."""

from pathlib import Path
from typing import Final

from toolbox import config
from toolbox.core import geometry as core
from toolbox.models import ErrorCode, MergeSegmentsInput, MergeSegmentsOutput
from toolbox.models.common import cells_text

DESCRIPTION: Final = (
    "Combine pieces of the same wall into one: walls on the same line that overlap or "
    "nearly touch end to end become single walls. Use it after choosing candidates, because "
    "one real wall is often detected as several pieces. To make different walls meet at a "
    "corner, use `join_endpoints` instead. Doors and lights pass through unchanged. "
    "Tolerances and their defaults: `gap_tolerance`, the largest gap bridged, "
    f"{cells_text(config.MERGE_GAP_TOLERANCE)} of a grid cell; `offset_tolerance`, the largest "
    f"sideways distance, {cells_text(config.MERGE_OFFSET_TOLERANCE)} of a cell; "
    "`angle_tolerance_deg`, the largest difference in direction, "
    f"{config.MERGE_ANGLE_TOLERANCE_DEG:g} degrees. An explicit "
    "value is a deliberate override, never a substitute for a grid. Geometry is in grid "
    "cells. Returns the merged geometry and, for every item, which input items it came "
    "from."
)
ERRORS: Final[tuple[ErrorCode, ...]] = ()
INPUT: Final = MergeSegmentsInput
OUTPUT: Final = MergeSegmentsOutput
WRITES_TO_STORE: Final = False


def run(request: MergeSegmentsInput, root: Path) -> MergeSegmentsOutput:
    """Merge the request's walls. Nothing is read from or written to the store at ``root``."""
    return core.merge_segments(
        request.geometry,
        gap_tolerance=request.gap_tolerance,
        offset_tolerance=request.offset_tolerance,
        angle_tolerance_deg=request.angle_tolerance_deg,
    )
