"""The ``snap_points`` tool: its agent-facing description and its ``run`` function."""

from pathlib import Path
from typing import Final

from toolbox.core import grid as core
from toolbox.models import ErrorCode, SnapPointsInput, SnapPointsOutput

DESCRIPTION: Final = (
    "Move points onto the nearest grid intersection, cell edge or cell centre, when one is "
    "within the tolerance. Use it to clean up positions you estimated by eye, since most walls "
    "follow the grid. Returns, for each point, whether it snapped, its final position, what it "
    "snapped to and how far it moved. A point with nothing in range is returned unchanged with "
    "`snapped: false`."
)
ERRORS: Final[tuple[ErrorCode, ...]] = ()
INPUT: Final = SnapPointsInput
OUTPUT: Final = SnapPointsOutput
WRITES_TO_STORE: Final = False


def run(request: SnapPointsInput, root: Path) -> SnapPointsOutput:
    """Snap the request's points. Nothing is read from or written to the store at ``root``."""
    return core.snap_points(request.points, request.targets, request.tolerance)
