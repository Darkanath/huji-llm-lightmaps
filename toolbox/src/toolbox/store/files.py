"""Writing and finding files by identifier (store-layout.md "Writing a file", "Reading a file").

Shared by the image and document stores. Files are never modified after they are written.
"""

import os
import secrets
from pathlib import Path


def find(directory: Path, identifier: str) -> Path | None:
    """The file ``<identifier>.*`` in ``directory``, or None.

    ``identifier`` must already be checked against its pattern, so it holds no glob
    characters. Temporary files start with ``.tmp-`` and never match.
    """
    if not directory.is_dir():
        return None
    found = sorted(directory.glob(f"{identifier}.*"))
    return found[0] if found else None


def write_once(directory: Path, identifier: str, extension: str, data: bytes) -> None:
    """Store ``data`` as ``<identifier>.<extension>`` unless a file with that identifier exists.

    The bytes go to a temporary file in the same directory, which is then renamed, so a
    reader never sees half a file. On failure the temporary file is removed.
    """
    if find(directory, identifier) is not None:
        return
    directory.mkdir(parents=True, exist_ok=True)
    temporary = directory / f".tmp-{secrets.token_hex(8)}"
    try:
        with temporary.open("xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, directory / f"{identifier}.{extension}")
    finally:
        temporary.unlink(missing_ok=True)
