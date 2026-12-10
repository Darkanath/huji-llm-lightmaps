"""The ``clip_geometry`` tool: its agent-facing description and its ``run`` function."""

from pathlib import Path
from typing import Final

from toolbox.core import geometry as core
from toolbox.models import ClipGeometryInput, ClipGeometryOutput, ErrorCode

DESCRIPTION: Final = (
    "Keep only the geometry inside a rectangle, cutting walls and doors that cross its edge "
    "and dropping lights outside it. Use it to limit geometry to the area you are "
    "responsible for, or to the map before export. It works on walls, doors and lights, not "
    "on the image: to cut out part of the image, use `crop_region`. Nothing is shifted: to "
    "change coordinates, use `translate_geometry`. The rectangle is in grid cells, not "
    "pixels, in the same coordinates as the geometry. Returns the clipped geometry and "
    "which items were cut or removed."
)
ERRORS: Final[tuple[ErrorCode, ...]] = ()
INPUT: Final = ClipGeometryInput
OUTPUT: Final = ClipGeometryOutput
WRITES_TO_STORE: Final = False


def run(request: ClipGeometryInput, root: Path) -> ClipGeometryOutput:
    """Clip the request's geometry. Nothing is read from or written to the store at ``root``."""
    return core.clip_geometry(request.geometry, request.area)
