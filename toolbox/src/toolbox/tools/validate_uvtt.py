"""The ``validate_uvtt`` tool: its agent-facing description and its ``run`` function.

It also loads the Universal VTT schema for both export tools: core receives the schema as a
parsed value and reads no file (plan.md "Layers").
"""

import functools
import json
from pathlib import Path
from typing import Any, Final

from toolbox.core import export as core
from toolbox.models import ErrorCode, ValidateUvttInput, ValidateUvttOutput
from toolbox.store.documents import DocumentStore

DESCRIPTION: Final = (
    "Check a Universal VTT file and list everything wrong with it. Use it on any document "
    "before offering it for download, including one that was edited after assembly. It only "
    "reports: it repairs nothing and builds nothing, which is what `assemble_uvtt` is for. "
    "Returns `valid: true`, or every problem found with its place in the document and a "
    "description, and whether the document was built from an unconfirmed grid. An invalid "
    "document is a normal answer, not an error."
)
ERRORS: Final[tuple[ErrorCode, ...]] = ("document_not_found",)
INPUT: Final = ValidateUvttInput
OUTPUT: Final = ValidateUvttOutput
WRITES_TO_STORE: Final = False

UVTT_SCHEMA_PATH: Final = Path(__file__).resolve().parents[3] / "contracts" / "uvtt.schema.json"
"""``toolbox/contracts/uvtt.schema.json``, the one copy of the format the toolbox uses."""


@functools.cache
def uvtt_schema() -> dict[str, Any]:
    """The Universal VTT schema, parsed once."""
    return json.loads(UVTT_SCHEMA_PATH.read_text(encoding="utf-8"))


def run(request: ValidateUvttInput, root: Path) -> ValidateUvttOutput:
    """Load the document from the store under ``root`` and check it. Nothing is written."""
    data = DocumentStore(root).get(request.document_id)
    return core.validate_uvtt(data, uvtt_schema())
