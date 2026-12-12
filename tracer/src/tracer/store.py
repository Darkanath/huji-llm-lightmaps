"""The store shared with the toolbox (task T011; research R7; store layout contract 0.1.0).

This module implements the documented layout itself and shares no code with the toolbox. An
identifier is a prefix and the first 16 hexadecimal digits of the SHA-256 of the file's bytes.
A file is written to a temporary name in its own folder, flushed, then renamed whole, and is
never changed afterwards. A read checks the bytes against the identifier and treats a mismatch
as a corrupt (unusable) file. Documents are written by the toolbox, so this module only reads
them; the identifier of a document is checked against its bytes in the same way as an image's.
"""

import contextlib
import hashlib
import os
import re
import secrets
from pathlib import Path
from typing import ClassVar

from tracer import fixed

# The leading bytes that identify each type the store accepts: facts of the file formats.
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_JPEG_SIGNATURE = b"\xff\xd8\xff"
_RIFF = b"RIFF"
_WEBP = b"WEBP"
_RIFF_FORM_AT = 8

_FILE_MODE = 0o644  # readable by all, writable by the owner: the toolbox's files are the same


class StoreError(Exception):
    """Base of every error of the store; ``kind`` tells which one without the class."""

    kind: ClassVar[str] = "store_error"


class InvalidId(StoreError):
    """The identifier is not of the form prefix plus 16 lower-case hex digits."""

    kind: ClassVar[str] = "invalid_id"


class MissingFile(StoreError):
    """No file of that identifier is stored."""

    kind: ClassVar[str] = "missing_file"


class CorruptFile(StoreError):
    """A file is stored under the identifier but its bytes do not hash to it."""

    kind: ClassVar[str] = "corrupt_file"


class UnknownImageType(StoreError):
    """The bytes are not a PNG, JPEG or WebP image."""

    kind: ClassVar[str] = "unknown_image_type"


class WriteFailed(StoreError):
    """The file could not be written; nothing is left under its final or temporary name."""

    kind: ClassVar[str] = "write_failed"


def _id_pattern(prefix: str) -> re.Pattern[str]:
    return re.compile(re.escape(prefix) + f"[0-9a-f]{{{fixed.ID_HEX_DIGITS}}}")


_IMAGE_ID = _id_pattern(fixed.IMAGE_ID_PREFIX)
_DOCUMENT_ID = _id_pattern(fixed.DOCUMENT_ID_PREFIX)


def identifier(prefix: str, data: bytes) -> str:
    """The identifier of ``data``: the prefix and 16 hex digits of its SHA-256."""
    return prefix + hashlib.sha256(data).hexdigest()[: fixed.ID_HEX_DIGITS]


def image_extension(data: bytes) -> str:
    """The extension of an image by the real type of its bytes, never by a name."""
    extension: str | None = None
    if data.startswith(_PNG_SIGNATURE):
        extension = "png"
    elif data.startswith(_JPEG_SIGNATURE):
        extension = "jpg"
    elif data.startswith(_RIFF) and data[_RIFF_FORM_AT : _RIFF_FORM_AT + len(_WEBP)] == _WEBP:
        extension = "webp"
    if extension is None or extension not in fixed.IMAGE_EXTENSIONS:
        raise UnknownImageType("the bytes are not a PNG, JPEG or WebP image")
    return extension


class Store:
    """The shared store under ``root`` (the volume's mount point in production)."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)

    def write_image(self, data: bytes) -> str:
        """Store ``data`` as an image and return its identifier; present already is a skip."""
        extension = image_extension(data)
        image_id = identifier(fixed.IMAGE_ID_PREFIX, data)
        folder = self.root / fixed.STORE_IMAGES_DIR
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if any(folder.glob(f"{image_id}.*")):
                return image_id
            self._write_whole(folder, f"{image_id}.{extension}", data)
        except OSError as error:
            raise WriteFailed(f"could not store {image_id}: {error.strerror}") from error
        return image_id

    def read_image(self, image_id: str) -> bytes:
        """The bytes of a stored image, checked against its identifier."""
        return self._read(_IMAGE_ID, image_id, fixed.IMAGE_ID_PREFIX, fixed.STORE_IMAGES_DIR)

    def read_document(self, document_id: str) -> bytes:
        """The bytes of a stored document, checked against its identifier."""
        return self._read(
            _DOCUMENT_ID, document_id, fixed.DOCUMENT_ID_PREFIX, fixed.STORE_DOCUMENTS_DIR
        )

    def _read(self, pattern: re.Pattern[str], item_id: str, prefix: str, folder: str) -> bytes:
        if not pattern.fullmatch(item_id):
            raise InvalidId("not an identifier of the store")
        try:
            matches = sorted((self.root / folder).glob(f"{item_id}.*"))
            if not matches:
                raise MissingFile(f"{item_id} is not stored")
            data = matches[0].read_bytes()
        except FileNotFoundError as error:
            raise MissingFile(f"{item_id} is not stored") from error
        except OSError as error:
            raise MissingFile(f"{item_id} could not be read") from error
        if identifier(prefix, data) != item_id:
            raise CorruptFile(f"the bytes of {item_id} do not match its identifier")
        return data

    @staticmethod
    def _write_whole(folder: Path, name: str, data: bytes) -> None:
        """Write to a temporary name in ``folder``, flush, rename; remove it on any failure."""
        temporary = folder / f"{fixed.TEMPORARY_FILE_PREFIX}{secrets.token_hex(8)}"
        try:
            descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, _FILE_MODE)
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temporary, _FILE_MODE)
            os.replace(temporary, folder / name)
        except BaseException:
            with contextlib.suppress(OSError):
                temporary.unlink(missing_ok=True)
            raise
