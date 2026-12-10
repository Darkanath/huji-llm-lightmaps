"""The ``combine_areas`` tool: its agent-facing description and its ``run`` function."""

from pathlib import Path
from typing import Final

from toolbox.core import geometry as core
from toolbox.models import CombineAreasInput, CombineAreasOutput, ErrorCode

DESCRIPTION: Final = (
    "Merge the geometry of several areas into one set for the whole map. Walls that "
    "continue across a shared border become single walls, and items found twice where "
    "areas overlap are kept once. Endpoints are then joined as `join_endpoints` joins "
    "them, so the result can report moved ends and items removed because no length was "
    "left. Known limit: two items of the same kind that lie within the tolerance of each "
    "other in different areas are taken for one item and only one is kept, even when the "
    "map has two. Use it once, after every area has been traced and translated to map "
    "coordinates. Identifiers must be unique across all areas, for example by prefixing "
    "them with the area's name. Returns the combined geometry and which items were "
    "merged, moved or removed."
)
ERRORS: Final[tuple[ErrorCode, ...]] = ("duplicate_id",)
INPUT: Final = CombineAreasInput
OUTPUT: Final = CombineAreasOutput
WRITES_TO_STORE: Final = False


def run(request: CombineAreasInput, root: Path) -> CombineAreasOutput:
    """Combine the request's areas. Nothing is read from or written to the store at
    ``root``."""
    return core.combine_areas(request.areas, tolerance=request.tolerance)
