"""The ``detect_segments`` tool: its agent-facing description and its ``run`` function."""

from pathlib import Path
from typing import Final

from toolbox.core import geometry as core
from toolbox.core import image as images
from toolbox.models import DetectSegmentsInput, DetectSegmentsOutput, ErrorCode
from toolbox.store.images import ImageStore

DESCRIPTION: Final = (
    "Find straight edges in a region of the map and return them as candidate segments, "
    "strongest first. Candidates are unclassified hints: none is a wall or a door until you "
    "place one, and this tool adds nothing to any document. Use it to place walls and doors "
    "from exact detected endpoints instead of inventing coordinates: decide what each "
    "candidate is, and copy the endpoints of those you keep into your geometry. Curved edges, "
    "such as cave walls and round towers, come back as chains: runs of short candidates "
    "linked end to end that you can take or leave as a whole. Returns candidates with "
    "identifier, endpoints in cells and strength, the chains, and whether the list was cut "
    "short. Many candidates are floor texture or furniture, so judge each one."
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
    source = images.decode(ImageStore(root).get(request.image_id).data)
    return core.detect_segments(
        source,
        request.grid,
        request.region,
        min_length=request.min_length,
        max_candidates=request.max_candidates,
        max_deviation=request.max_deviation,
    )
