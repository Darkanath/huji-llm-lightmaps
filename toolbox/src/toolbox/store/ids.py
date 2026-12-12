"""Identifiers derived from a file's bytes (store-layout.md "Identifiers").

An identifier is a prefix followed by the first 16 hexadecimal digits, in lower case, of the
SHA-256 of the bytes. The same bytes always have the same identifier.
"""

import hashlib
import re
from typing import Final

IMAGE_PREFIX: Final = "img-"
DOCUMENT_PREFIX: Final = "doc-"
_DIGITS: Final = 16
_IMAGE: Final = re.compile(rf"{IMAGE_PREFIX}[0-9a-f]{{{_DIGITS}}}")
_DOCUMENT: Final = re.compile(rf"{DOCUMENT_PREFIX}[0-9a-f]{{{_DIGITS}}}")


def _identifier(prefix: str, data: bytes) -> str:
    return prefix + hashlib.sha256(data).hexdigest()[:_DIGITS]


def image_id(data: bytes) -> str:
    return _identifier(IMAGE_PREFIX, data)


def document_id(data: bytes) -> str:
    return _identifier(DOCUMENT_PREFIX, data)


def is_image_id(value: str) -> bool:
    return _IMAGE.fullmatch(value) is not None


def is_document_id(value: str) -> bool:
    return _DOCUMENT.fullmatch(value) is not None


def matches(identifier: str, data: bytes) -> bool:
    """Whether ``data`` has this identifier. A reader treats a mismatch as a missing file."""
    prefix = identifier[: len(IMAGE_PREFIX)]
    return _identifier(prefix, data) == identifier
