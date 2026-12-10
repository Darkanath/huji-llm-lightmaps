"""The ``detect_segments`` tool: its agent-facing description and its ``run`` function."""

from pathlib import Path
from typing import Final

from toolbox.core import geometry as core
from toolbox.core import image as images
from toolbox.models import DetectSegmentsInput, DetectSegmentsOutput, ErrorCode
from toolbox.store.images import ImageStore

DESCRIPTION: Final = (
    "Find straight edges in a region of the map and return them as candidate segments, "
    "strongest first. Use it to take wall and door endpoints from the image instead of "
    "inventing coordinates. Candidates are aids, not the answer: they can be incomplete or "
    "noisy, especially on painted or textured maps. Reject candidates that are not walls, "
    "add walls you can see that have no candidate, then check the result with "
    "`overlay_geometry`. A grid is required: without one the call is refused with "
    "`cell_size_missing`, and the remedy is to resolve a cell size first. Curved edges come "
    "back as chains of short candidates, to take or leave whole. The region is in map "
    "pixels; endpoints are in grid cells. Returns candidates with identifier, endpoints and "
    "strength, the chains, and whether the list was cut short."
)
ERRORS: Final[tuple[ErrorCode, ...]] = (
    "image_not_found",
    "image_unreadable",
    "image_too_large",
    "region_out_of_bounds",
)
INPUT: Final = DetectSegmentsInput
OUTPUT: Final = DetectSegmentsOutput
WRITES_TO_STORE: Final = False
"""Detection reads one image and stores nothing: no image, and no document (FR-066)."""


def run(request: DetectSegmentsInput, root: Path) -> DetectSegmentsOutput:
    """Load the map from the store under ``root`` and detect candidates in it."""
    source = images.to_array(ImageStore(root).load(request.image_id)[1])
    return core.detect_segments(
        source,
        request.grid,
        request.region,
        min_length=request.min_length,
        max_candidates=request.max_candidates,
        max_deviation=request.max_deviation,
    )
