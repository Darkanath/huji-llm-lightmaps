"""The ``assemble_uvtt`` tool: its agent-facing description and its ``run`` function."""

from pathlib import Path
from typing import Final

from toolbox.core import export as core
from toolbox.models import AssembleUvttInput, AssembleUvttOutput, ErrorCode
from toolbox.store.documents import DocumentStore
from toolbox.store.images import ImageStore
from toolbox.tools.validate_uvtt import uvtt_schema

DESCRIPTION: Final = (
    "Build the Universal VTT file from the grid, the final geometry and the original map "
    "image. Use it once, at the end, after geometry has been merged and joined; to check an "
    "existing file, use `validate_uvtt`. A returned document is always valid. Geometry is "
    "in grid cells; the grid's cell size and origin are in pixels. Returns the document's "
    "identifier, a summary, and the grid's source, confidence and whether it was confirmed. "
    "A grid the user has not confirmed is refused, whatever its source: ask the user to "
    "confirm it, showing its cell size, origin and source. `allow_unconfirmed_grid` comes "
    "only from the user's explicit request or the run configuration, never from your own "
    "judgment: never set it yourself in response to the refusal."
)
ERRORS: Final[tuple[ErrorCode, ...]] = (
    "invalid_input",
    "image_not_found",
    "image_unreadable",
    "image_too_large",
    "grid_unconfirmed",
    "grid_not_exportable",
    "geometry_out_of_bounds",
)
INPUT: Final = AssembleUvttInput
OUTPUT: Final = AssembleUvttOutput
WRITES_TO_STORE: Final = True


def run(request: AssembleUvttInput, root: Path) -> AssembleUvttOutput:
    """Load the image from the store under ``root``, build and validate the document, then
    store it. Core returns only a document that passed validation, so nothing is stored
    unless it is valid."""
    image = ImageStore(root).get(request.image_id)
    assembled = core.assemble_uvtt(
        image.data,
        request.grid,
        request.geometry,
        uvtt_schema(),
        grid_confidence=request.grid_confidence,
        allow_unconfirmed_grid=request.allow_unconfirmed_grid,
        checked_size=(image.width_px, image.height_px),
    )
    document_id = DocumentStore(root).put(assembled.data)
    return assembled.output(document_id)
