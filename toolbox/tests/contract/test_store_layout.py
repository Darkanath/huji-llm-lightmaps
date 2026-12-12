"""The store follows specs/001-agent-toolbox/contracts/store-layout.md, in both directions.

The agent service implements the layout itself (no shared code), so this test writes files by
hand exactly as the contract describes, never through the store's own helpers.
"""

import hashlib
import io
import os
import re
from pathlib import Path

from PIL import Image

from toolbox.store.documents import DocumentStore
from toolbox.store.images import ImageStore


def _encode(fmt: str) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (5, 3), (200, 100, 50)).save(buffer, format=fmt)
    return buffer.getvalue()


def _hand_identifier(prefix: str, data: bytes) -> str:
    return prefix + hashlib.sha256(data).hexdigest()[:16]


def _hand_write(directory: Path, name: str, data: bytes) -> None:
    # The contract's write: temporary name in the same directory, then rename.
    directory.mkdir(parents=True, exist_ok=True)
    temporary = directory / ".tmp-handwritten"
    temporary.write_bytes(data)
    os.replace(temporary, directory / name)


def test_hand_written_images_are_readable_through_the_store(tmp_path: Path) -> None:
    for fmt, ext in [("PNG", "png"), ("JPEG", "jpg"), ("WEBP", "webp")]:
        data = _encode(fmt)
        identifier = _hand_identifier("img-", data)
        _hand_write(tmp_path / "images", f"{identifier}.{ext}", data)
        stored = ImageStore(tmp_path).get(identifier)
        assert stored.data == data
        assert (stored.width_px, stored.height_px) == (5, 3)


def test_hand_written_document_is_readable_through_the_store(tmp_path: Path) -> None:
    data = b'{"format": 0.3}'
    identifier = _hand_identifier("doc-", data)
    _hand_write(tmp_path / "documents", f"{identifier}.dd2vtt", data)
    assert DocumentStore(tmp_path).get(identifier) == data


def test_images_written_by_the_store_follow_the_layout(tmp_path: Path) -> None:
    store = ImageStore(tmp_path)
    for fmt, ext in [("PNG", "png"), ("JPEG", "jpg"), ("WEBP", "webp")]:
        data = _encode(fmt)
        identifier = store.put(data)
        assert identifier == _hand_identifier("img-", data)
        path = tmp_path / "images" / f"{identifier}.{ext}"
        assert path.read_bytes() == data
    names = sorted(path.name for path in tmp_path.rglob("*") if path.is_file())
    assert len(names) == 3
    assert all(re.fullmatch(r"img-[0-9a-f]{16}\.(png|jpg|webp)", name) for name in names)
    assert {path.name for path in tmp_path.iterdir()} == {"images"}


def test_documents_written_by_the_store_follow_the_layout(tmp_path: Path) -> None:
    data = b'{"format": 0.3, "image": ""}'
    identifier = DocumentStore(tmp_path).put(data)
    assert identifier == _hand_identifier("doc-", data)
    files = [path for path in tmp_path.rglob("*") if path.is_file()]
    assert files == [tmp_path / "documents" / f"{identifier}.dd2vtt"]
    assert files[0].read_bytes() == data


def test_a_file_already_present_is_not_rewritten(tmp_path: Path) -> None:
    data = _encode("PNG")
    identifier = _hand_identifier("img-", data)
    _hand_write(tmp_path / "images", f"{identifier}.png", data)
    path = tmp_path / "images" / f"{identifier}.png"
    os.utime(path, ns=(1_000_000_000, 1_000_000_000))
    assert ImageStore(tmp_path).put(data) == identifier
    assert path.stat().st_mtime_ns == 1_000_000_000


def test_a_file_whose_bytes_do_not_match_its_name_is_treated_as_missing(tmp_path: Path) -> None:
    data = _encode("PNG")
    identifier = _hand_identifier("img-", b"something else")
    _hand_write(tmp_path / "images", f"{identifier}.png", data)
    try:
        ImageStore(tmp_path).get(identifier)
    except Exception as error:
        assert getattr(error, "code", None) == "image_not_found"
    else:
        raise AssertionError("a mismatched file was read")
