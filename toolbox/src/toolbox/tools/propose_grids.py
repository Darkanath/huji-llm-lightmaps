"""The ``propose_grids`` tool: its agent-facing description and its ``run`` function."""

from pathlib import Path
from typing import Final

from toolbox.core import grid as core
from toolbox.core import image as images
from toolbox.models import ErrorCode, ProposeGridsInput, ProposeGridsOutput
from toolbox.store.images import ImageStore

DESCRIPTION: Final = (
    "Measure the map for a regular square grid and return candidate grids, most confident "
    "first. Use it once at the start of work on a map, before any geometry. Returns up to "
    "five proposals, each with a cell size and offset in pixels and a confidence from 0 to 1, "
    "or `found: false` when the map shows no grid. No grid found is a normal answer, not an "
    "error: the map can still be processed once a cell size is given or estimated. Every "
    "proposal is unconfirmed. Its source is `detected` when drawn grid lines were found and "
    "`estimated` when it was inferred from a repeating pattern such as floor tiles; an "
    "estimated grid needs the user's confirmation before export. Confidence only orders the "
    "proposals: do not treat any value as a threshold."
)
ERRORS: Final[tuple[ErrorCode, ...]] = ("image_not_found", "image_unreadable", "image_too_large")
INPUT: Final = ProposeGridsInput
OUTPUT: Final = ProposeGridsOutput
WRITES_TO_STORE: Final = False


def run(request: ProposeGridsInput, root: Path) -> ProposeGridsOutput:
    """Load the map from the store under ``root`` and measure it for a grid."""
    source = images.decode(ImageStore(root).get(request.image_id).data)
    return core.propose_grids(source, max_proposals=request.max_proposals)
