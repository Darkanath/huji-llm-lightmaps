"""The ``crop_region`` tool: its agent-facing description and its ``run`` function."""

from pathlib import Path
from typing import Final

from toolbox.core import image as core
from toolbox.models import CropRegionInput, CropRegionOutput, ErrorCode
from toolbox.store.images import ImageStore

DESCRIPTION: Final = (
    "Cut a rectangle out of the map image and return it as a new image, optionally enlarged "
    "up to 8 times; the map is never changed. Use it to look closely at one part of the map "
    "when detail is too small to judge on the whole image. It cuts pixels only: to limit "
    "walls, doors and lights to a rectangle, use `clip_geometry`. The region is in map "
    "pixels. Returns the new image's identifier, its size in pixels, the map region it "
    "shows and its scale, so a position in the crop can be related back to the map."
)
ERRORS: Final[tuple[ErrorCode, ...]] = (
    "image_not_found",
    "image_unreadable",
    "image_too_large",
    "region_out_of_bounds",
    "output_too_large",
)
INPUT: Final = CropRegionInput
OUTPUT: Final = CropRegionOutput
WRITES_TO_STORE: Final = True


def run(request: CropRegionInput, root: Path) -> CropRegionOutput:
    """Load the map from the store under ``root``, crop it, store the crop."""
    store = ImageStore(root)
    source = core.to_array(store.load(request.image_id)[1])
    cropped = core.crop(source, request.region, request.scale)
    height, width = cropped.shape[:2]
    return CropRegionOutput(
        image_id=store.put(core.encode_png(cropped)),
        width_px=width,
        height_px=height,
        region=request.region,
        scale=request.scale,
    )
