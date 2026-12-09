"""Universal VTT documents in the store (store-layout.md)."""

import os
from pathlib import Path

import pytest

from toolbox.core.errors import DocumentNotFound
from toolbox.store import ids
from toolbox.store.documents import DocumentStore

DOCUMENT = b'{"format": 0.3, "resolution": {}, "image": ""}'


@pytest.fixture
def store(tmp_path: Path) -> DocumentStore:
    return DocumentStore(tmp_path)


def files(root: Path) -> list[Path]:
    return sorted(path for path in root.rglob("*") if path.is_file())


def test_write_then_read(store: DocumentStore, tmp_path: Path) -> None:
    identifier = store.put(DOCUMENT)
    assert identifier == ids.document_id(DOCUMENT)
    assert files(tmp_path) == [tmp_path / "documents" / f"{identifier}.dd2vtt"]
    assert store.get(identifier) == DOCUMENT


def test_write_is_idempotent(store: DocumentStore, tmp_path: Path) -> None:
    identifier = store.put(DOCUMENT)
    (path,) = files(tmp_path)
    os.utime(path, ns=(1_000_000_000, 1_000_000_000))
    assert store.put(DOCUMENT) == identifier
    assert files(tmp_path) == [path]
    assert path.stat().st_mtime_ns == 1_000_000_000


def test_bytes_are_kept_exactly_and_not_parsed(store: DocumentStore) -> None:
    # The store does not judge content: validation is validate_uvtt's job.
    data = b"\x00not json\xff"
    assert store.get(store.put(data)) == data


def test_write_is_atomic(
    store: DocumentStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(source: object, target: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError, match="disk full"):
        store.put(DOCUMENT)
    assert files(tmp_path) == []


@pytest.mark.parametrize(
    "identifier",
    ["doc-0123456789abcdef", "img-0123456789abcdef", "doc-../../secrets", "doc-0123", ""],
)
def test_document_not_found(store: DocumentStore, identifier: str) -> None:
    with pytest.raises(DocumentNotFound) as caught:
        store.get(identifier)
    body = caught.value.body()
    assert body.code == "document_not_found"
    assert body.field == "document_id"
    assert identifier in body.message


def test_document_whose_bytes_do_not_match_is_not_found(
    store: DocumentStore, tmp_path: Path
) -> None:
    identifier = store.put(DOCUMENT)
    (path,) = files(tmp_path)
    path.write_bytes(DOCUMENT + b" ")
    with pytest.raises(DocumentNotFound):
        store.get(identifier)


def test_documents_and_images_do_not_share_a_directory(tmp_path: Path) -> None:
    identifier = DocumentStore(tmp_path).put(DOCUMENT)
    assert not (tmp_path / "images").exists()
    assert (tmp_path / "documents" / f"{identifier}.dd2vtt").is_file()


def test_sample_export_round_trips(store: DocumentStore) -> None:
    sample = Path(__file__).resolve().parents[2] / "samples/maps/castle_map.dd2vtt"
    data = sample.read_bytes()
    assert store.get(store.put(data)) == data
