"""The ``join_endpoints`` tool: its agent-facing description and its ``run`` function."""

from pathlib import Path
from typing import Final

from toolbox.core import geometry as core
from toolbox.models import ErrorCode, JoinEndpointsInput, JoinEndpointsOutput

DESCRIPTION: Final = (
    "Close small gaps between wall and door ends so that walls meet exactly at corners and "
    "where one wall ends against another. Use it before export: any gap, however small, lets "
    "light through. Two ends meet where their lines cross, so each wall keeps its direction. "
    "Returns the adjusted geometry and which items moved."
)
ERRORS: Final[tuple[ErrorCode, ...]] = ()
INPUT: Final = JoinEndpointsInput
OUTPUT: Final = JoinEndpointsOutput
WRITES_TO_STORE: Final = False


def run(request: JoinEndpointsInput, root: Path) -> JoinEndpointsOutput:
    """Join the request's ends. Nothing is read from or written to the store at ``root``."""
    return core.join_endpoints(request.geometry, request.tolerance)
