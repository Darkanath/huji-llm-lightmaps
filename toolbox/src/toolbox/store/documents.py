"""Universal VTT documents in the store, by identifier.

Documents go through the store because each embeds a whole image (research.md R8). The store
keeps their bytes exactly and does not parse them; ``validate_uvtt`` judges their content.
"""

from pathlib import Path
from typing import Final

from toolbox.core.errors import DocumentNotFound
from toolbox.store import ids
from toolbox.store.files import find, write_once

_EXTENSION: Final = "dd2vtt"


class DocumentStore:
    """The ``documents/`` directory under the store root."""

    def __init__(self, root: Path) -> None:
        self._directory = root / "documents"

    def put(self, data: bytes) -> str:
        """Store a document and return its identifier. Storing it again changes nothing."""
        identifier = ids.document_id(data)
        write_once(self._directory, identifier, _EXTENSION, data)
        return identifier

    def get(self, document_id: str) -> bytes:
        path = find(self._directory, document_id) if ids.is_document_id(document_id) else None
        data = path.read_bytes() if path is not None else None
        if data is None or not ids.matches(document_id, data):
            raise DocumentNotFound(
                f"no document has the identifier '{document_id}'", field="document_id"
            )
        return data
