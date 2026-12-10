"""The ``overlay_grid`` tool: its agent-facing description and its ``run`` function."""

from pathlib import Path
from typing import Final

from toolbox.core import image as core
from toolbox.models import ErrorCode, OverlayGridInput, OverlayGridOutput
from toolbox.store.images import ImageStore

DESCRIPTION: Final = (
    "Draw a grid over the map and return the result as a new image; the map is never "
    "changed. Use it to check whether a proposed cell size and offset line up with the "
    "squares drawn on the map, before relying on that grid. To check walls, doors and "
    "lights, use `overlay_geometry` instead. The grid's cell size and offset, and the "
    "optional region, are in map pixels. Returns the new image's identifier, its size in "
    "pixels, the map region it shows, its scale and the number of grid lines drawn."
)
ERRORS: Final[tuple[ErrorCode, ...]] = (
    "image_not_found",
    "image_unreadable",
    "image_too_large",
    "region_out_of_bounds",
    "output_too_large",
)
INPUT: Final = OverlayGridInput
OUTPUT: Final = OverlayGridOutput
WRITES_TO_STORE: Final = True


def run(request: OverlayGridInput, root: Path) -> OverlayGridOutput:
    """Load the map from the store under ``root``, draw the grid, store the result."""
    store = ImageStore(root)
    source = core.to_array(store.load(request.image_id)[1])
    region = request.region or core.full_region(source)
    result = core.overlay_grid(source, request.grid, region, request.scale)
    height, width = result.image.shape[:2]
    return OverlayGridOutput(
        image_id=store.put(core.encode_png(result.image)),
        width_px=width,
        height_px=height,
        region=region,
        scale=request.scale,
        lines_drawn=result.lines_drawn,
    )
