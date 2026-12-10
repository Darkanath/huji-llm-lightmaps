"""The ``propose_grids`` tool: its agent-facing description and its ``run`` function."""

from pathlib import Path
from typing import Final

from toolbox.core import grid as core
from toolbox.core import image as images
from toolbox.models import ErrorCode, ProposeGridsInput, ProposeGridsOutput
from toolbox.store.images import ImageStore

DESCRIPTION: Final = (
    "Measure the map for a regular square grid and return candidate grids, most confident "
    "first. Use it once, before any geometry. Returns up to five proposals, each with a "
    "cell size and offset in pixels and a confidence from 0 to 1, or `found: false` when "
    "the map shows no grid: a normal answer, not an error, since a cell size can still be "
    "given or estimated. Source `detected` means drawn grid lines were found; `estimated` "
    "means the grid was inferred from a repeating pattern such as floor tiles. Every "
    "proposal is unconfirmed, whatever its source: the user must confirm it before export. "
    "Confidence orders the proposals and informs the user. It is never a licence to skip "
    "confirmation: do not treat any value as a threshold."
)
ERRORS: Final[tuple[ErrorCode, ...]] = ("image_not_found", "image_unreadable", "image_too_large")
INPUT: Final = ProposeGridsInput
OUTPUT: Final = ProposeGridsOutput
WRITES_TO_STORE: Final = False


def run(request: ProposeGridsInput, root: Path) -> ProposeGridsOutput:
    """Load the map from the store under ``root`` and measure it for a grid."""
    source = images.to_array(ImageStore(root).load(request.image_id)[1])
    return core.propose_grids(source, max_proposals=request.max_proposals)
