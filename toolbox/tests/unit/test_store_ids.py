"""Identifiers are derived from bytes (store-layout.md "Identifiers")."""

import hashlib
import re

import pytest
from pydantic import TypeAdapter

from toolbox.models import DocumentId, ImageId
from toolbox.store import ids

IMAGE_PATTERN: str = TypeAdapter(ImageId).json_schema()["pattern"]
DOCUMENT_PATTERN: str = TypeAdapter(DocumentId).json_schema()["pattern"]


def test_prefixes() -> None:
    assert ids.IMAGE_PREFIX == "img-"
    assert ids.DOCUMENT_PREFIX == "doc-"


def test_known_values() -> None:
    # SHA-256 of no bytes is e3b0c44298fc1c149afbf4c8996fb924...
    assert ids.image_id(b"") == "img-e3b0c44298fc1c14"
    assert ids.document_id(b"") == "doc-e3b0c44298fc1c14"
    # SHA-256 of "abc" is ba7816bf8f01cfea414140de5dae2223...
    assert ids.image_id(b"abc") == "img-ba7816bf8f01cfea"


@pytest.mark.parametrize("data", [b"", b"abc", bytes(range(256)) * 1000])
def test_identifier_is_prefix_and_first_16_hex_digits_of_sha256(data: bytes) -> None:
    digest = hashlib.sha256(data).hexdigest()
    assert ids.image_id(data) == "img-" + digest[:16]
    assert ids.document_id(data) == "doc-" + digest[:16]


@pytest.mark.parametrize("data", [b"", b"abc", b"\x89PNG\r\n\x1a\n" + b"\x00" * 100])
def test_identifiers_match_the_model_patterns(data: bytes) -> None:
    assert re.fullmatch(IMAGE_PATTERN, ids.image_id(data))
    assert re.fullmatch(DOCUMENT_PATTERN, ids.document_id(data))


def test_same_bytes_same_identifier_and_different_bytes_differ() -> None:
    assert ids.image_id(b"map") == ids.image_id(b"map")
    assert ids.image_id(b"map") != ids.image_id(b"map ")


@pytest.mark.parametrize(
    ("value", "is_image", "is_document"),
    [
        ("img-0123456789abcdef", True, False),
        ("doc-0123456789abcdef", False, True),
        ("img-0123456789ABCDEF", False, False),
        ("img-0123456789abcde", False, False),
        ("img-0123456789abcdef0", False, False),
        ("img-0123456789abcdef.png", False, False),
        ("img-../../etc/passwd00", False, False),
        ("", False, False),
    ],
)
def test_recognises_identifiers(value: str, is_image: bool, is_document: bool) -> None:
    assert ids.is_image_id(value) is is_image
    assert ids.is_document_id(value) is is_document


def test_matches_checks_bytes_against_identifier() -> None:
    assert ids.matches(ids.image_id(b"abc"), b"abc")
    assert ids.matches(ids.document_id(b"abc"), b"abc")
    assert not ids.matches(ids.image_id(b"abc"), b"abd")
