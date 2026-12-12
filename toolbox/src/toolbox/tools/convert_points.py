"""The ``convert_points`` tool: its agent-facing description and its ``run`` function."""

from pathlib import Path
from typing import Final

from toolbox.core import grid as core
from toolbox.models import ConvertPointsInput, ConvertPointsOutput, ErrorCode

DESCRIPTION: Final = (
    "Convert points between map pixels and grid cells, in either direction, for a given "
    "grid. Use it whenever a position read from an image has to become grid coordinates, or "
    "the reverse. Never do this arithmetic yourself. The conversion is exact and moves "
    "nothing onto the grid: use `snap_points` for that. Returns the converted points in the "
    "same order, labelled with their unit, `px` or `grid`."
)
ERRORS: Final[tuple[ErrorCode, ...]] = ()
INPUT: Final = ConvertPointsInput
OUTPUT: Final = ConvertPointsOutput
WRITES_TO_STORE: Final = False


def run(request: ConvertPointsInput, root: Path) -> ConvertPointsOutput:
    """Convert the request's points. Nothing is read from or written to the store at ``root``."""
    return core.convert_points(request.grid, request.from_unit, request.points)
