"""The ``join_endpoints`` tool: its agent-facing description and its ``run`` function."""

from pathlib import Path
from typing import Final

from toolbox import config
from toolbox.core import geometry as core
from toolbox.models import ErrorCode, JoinEndpointsInput, JoinEndpointsOutput
from toolbox.models.common import cells_text

DESCRIPTION: Final = (
    "Make separate walls and doors meet: close small gaps between their ends so that walls "
    "meet exactly at corners and where one wall ends against another. Use it before export, "
    "after `merge_segments`: any gap, however small, lets light through. It moves ends; to "
    "turn pieces of one wall into a single wall, use `merge_segments`. Two ends meet where "
    "their lines cross, so each wall keeps its direction. The tolerance, the largest gap "
    f"closed, is a fraction of a grid cell, default {cells_text(config.JOIN_TOLERANCE)}; an "
    "explicit value is a deliberate "
    "override, never a substitute for a grid. Geometry is in grid cells. Returns the "
    "adjusted geometry, which items moved and any removed because no length was left."
)
ERRORS: Final[tuple[ErrorCode, ...]] = ()
INPUT: Final = JoinEndpointsInput
OUTPUT: Final = JoinEndpointsOutput
WRITES_TO_STORE: Final = False


def run(request: JoinEndpointsInput, root: Path) -> JoinEndpointsOutput:
    """Join the request's ends. Nothing is read from or written to the store at ``root``."""
    return core.join_endpoints(request.geometry, request.tolerance)
