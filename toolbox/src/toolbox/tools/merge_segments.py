"""The ``merge_segments`` tool: its agent-facing description and its ``run`` function."""

from pathlib import Path
from typing import Final

from toolbox.core import geometry as core
from toolbox.models import ErrorCode, MergeSegmentsInput, MergeSegmentsOutput

DESCRIPTION: Final = (
    "Combine walls that lie on the same line and overlap or nearly touch into single walls. "
    "Use it after choosing candidates, because one real wall is often detected as several "
    "pieces. Doors and lights pass through unchanged, and a door is never merged into a wall. "
    "Returns the cleaned geometry and, for every item, which input items it came from."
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
