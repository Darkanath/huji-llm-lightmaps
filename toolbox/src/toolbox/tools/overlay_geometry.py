"""The ``overlay_geometry`` tool: its agent-facing description and its ``run`` function."""

from pathlib import Path
from typing import Final

from toolbox.core import image as core
from toolbox.models import ErrorCode, OverlayGeometryInput, OverlayGeometryOutput
from toolbox.store.images import ImageStore

DESCRIPTION: Final = (
    "Draw walls, doors and lights over the map, each kind in its own colour and each item "
    "labelled with its identifier, and return the result as a new image; the map is never "
    "changed. Use it after proposing or changing geometry, to see whether each item sits "
    "where it should and to refer to items by identifier when correcting them. To check a "
    "grid alone, use `overlay_grid` instead. Geometry is in grid cells; the optional region "
    "is in map pixels. Returns the new image's identifier, its size in pixels, the region "
    "and scale, the colour used for each kind and the identifiers that were drawn."
)
ERRORS: Final[tuple[ErrorCode, ...]] = (
    "image_not_found",
    "image_unreadable",
    "image_too_large",
    "region_out_of_bounds",
    "output_too_large",
)
INPUT: Final = OverlayGeometryInput
OUTPUT: Final = OverlayGeometryOutput
WRITES_TO_STORE: Final = True


def run(request: OverlayGeometryInput, root: Path) -> OverlayGeometryOutput:
    """Load the map from the store under ``root``, draw the geometry, store the result."""
    store = ImageStore(root)
    source = core.to_array(store.load(request.image_id)[1])
    region = request.region or core.full_region(source)
    result = core.overlay_geometry(source, request.grid, request.geometry, region, request.scale)
    height, width = result.image.shape[:2]
    return OverlayGeometryOutput(
        image_id=store.put(core.encode_png(result.image)),
        width_px=width,
        height_px=height,
        region=region,
        scale=request.scale,
        legend=core.LEGEND,
        drawn_ids=result.drawn_ids,
    )
