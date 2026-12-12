"""The shared store (task T011; research R7, store layout contract 0.1.0).

Identifier from the bytes, a temporary file then a rename, a skip when the file is present,
and a read that checks the bytes against the identifier.
"""

import hashlib
import os
import threading
from pathlib import Path

import pytest

from tracer import fixed
from tracer.store import (
    CorruptFile,
    InvalidId,
    MissingFile,
    Store,
    StoreError,
    UnknownImageType,
    WriteFailed,
)

PNG = b"\x89PNG\r\n\x1a\n" + b"png body"
JPG = b"\xff\xd8\xff\xe0" + b"jpg body"
WEBP = b"RIFF\x10\x00\x00\x00WEBP" + b"webp body"


def expected_id(prefix: str, data: bytes) -> str:
    return prefix + hashlib.sha256(data).hexdigest()[:16]


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "data")


def images(store: Store) -> Path:
    return store.root / fixed.STORE_IMAGES_DIR


def test_the_identifier_is_the_prefix_and_sixteen_digits_of_the_sha256(store: Store) -> None:
    assert store.write_image(PNG) == expected_id("img-", PNG)


def test_the_identifier_is_stable(store: Store) -> None:
    assert store.write_image(PNG) == store.write_image(PNG)


@pytest.mark.parametrize(("data", "extension"), [(PNG, "png"), (JPG, "jpg"), (WEBP, "webp")])
def test_the_extension_is_that_of_the_real_type(store: Store, data: bytes, extension: str) -> None:
    image_id = store.write_image(data)
    assert (images(store) / f"{image_id}.{extension}").read_bytes() == data


def test_bytes_of_an_unknown_type_are_refused_and_nothing_is_written(store: Store) -> None:
    with pytest.raises(UnknownImageType):
        store.write_image(b"GIF89a not accepted")
    assert not images(store).exists()


def test_empty_bytes_are_refused(store: Store) -> None:
    with pytest.raises(UnknownImageType):
        store.write_image(b"")


def test_the_folders_are_created_when_absent(tmp_path: Path) -> None:
    root = tmp_path / "a" / "b"
    Store(root).write_image(PNG)
    assert (root / fixed.STORE_IMAGES_DIR).is_dir()


def test_writing_twice_changes_nothing(store: Store) -> None:
    image_id = store.write_image(PNG)
    path = images(store) / f"{image_id}.png"
    before = path.stat()
    os.utime(path, ns=(1_000_000_000, 1_000_000_000))
    before = path.stat()
    assert store.write_image(PNG) == image_id
    after = path.stat()
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)
    assert len(list(images(store).iterdir())) == 1


def test_a_file_present_under_another_extension_is_a_skip(store: Store) -> None:
    image_id = expected_id("img-", PNG)
    images(store).mkdir(parents=True)
    (images(store) / f"{image_id}.jpg").write_bytes(b"already there")
    assert store.write_image(PNG) == image_id
    assert [p.name for p in images(store).iterdir()] == [f"{image_id}.jpg"]


def test_no_temporary_file_is_left_after_a_write(store: Store) -> None:
    store.write_image(PNG)
    names = [p.name for p in images(store).iterdir()]
    assert not [n for n in names if n.startswith(fixed.TEMPORARY_FILE_PREFIX)]
    assert len(names) == 1


def test_a_failed_rename_leaves_no_file_and_removes_the_temporary(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(src: object, dst: object) -> None:
        raise OSError("no rename")

    monkeypatch.setattr(os, "replace", refuse)
    with pytest.raises(WriteFailed):
        store.write_image(PNG)
    assert list(images(store).iterdir()) == []


def test_a_failed_write_of_the_bytes_leaves_nothing(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(fd: int) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "fsync", refuse)
    with pytest.raises(WriteFailed):
        store.write_image(PNG)
    assert list(images(store).iterdir()) == []


def test_a_folder_that_cannot_be_made_is_a_write_failure(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_bytes(b"x")
    with pytest.raises(WriteFailed):
        Store(blocker / "data").write_image(PNG)


def test_concurrent_writers_of_the_same_bytes_agree(store: Store) -> None:
    ids: list[str] = []
    errors: list[BaseException] = []
    barrier = threading.Barrier(8)

    def work() -> None:
        try:
            barrier.wait()
            ids.append(store.write_image(PNG))
        except BaseException as error:  # reported by the assertion below
            errors.append(error)

    threads = [threading.Thread(target=work) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert set(ids) == {expected_id("img-", PNG)}
    assert [p.name for p in images(store).iterdir()] == [f"{ids[0]}.png"]
    assert store.read_image(ids[0]) == PNG


def test_read_image_returns_the_bytes(store: Store) -> None:
    assert store.read_image(store.write_image(JPG)) == JPG


def test_read_image_of_a_tampered_file_is_corrupt(store: Store) -> None:
    image_id = store.write_image(PNG)
    (images(store) / f"{image_id}.png").write_bytes(PNG + b"x")
    with pytest.raises(CorruptFile):
        store.read_image(image_id)


def test_read_image_of_a_missing_file_is_missing(store: Store) -> None:
    with pytest.raises(MissingFile):
        store.read_image(expected_id("img-", PNG))


def test_read_image_with_an_absent_folder_is_missing(tmp_path: Path) -> None:
    with pytest.raises(MissingFile):
        Store(tmp_path / "nothing").read_image(expected_id("img-", PNG))


def test_corrupt_and_missing_are_store_errors_with_a_kind() -> None:
    assert issubclass(CorruptFile, StoreError)
    assert issubclass(MissingFile, StoreError)
    assert CorruptFile.kind != MissingFile.kind


@pytest.mark.parametrize(
    "bad",
    [
        "../x",
        "img-../../etc/passwd",
        "img-0123456789abcdef/../x",
        "img-0123456789ABCDEF",
        "img-0123456789abcde",
        "img-0123456789abcdef0",
        "img-0123456789abcdef\n",
        "doc-0123456789abcdef",
        "",
        "img-0123456789abcdef.png",
    ],
)
def test_read_image_refuses_a_bad_id_before_touching_the_disk(
    store: Store, monkeypatch: pytest.MonkeyPatch, bad: str
) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("the disk was touched")

    monkeypatch.setattr(Path, "iterdir", forbidden)
    monkeypatch.setattr(Path, "glob", forbidden)
    monkeypatch.setattr(Path, "read_bytes", forbidden)
    with pytest.raises(InvalidId):
        store.read_image(bad)


def write_document(store: Store, data: bytes, name: str | None = None) -> str:
    document_id = expected_id("doc-", data)
    folder = store.root / fixed.STORE_DOCUMENTS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name or document_id}.dd2vtt").write_bytes(data)
    return document_id


def test_read_document_returns_the_bytes(store: Store) -> None:
    data = b'{"format": 0.3}'
    assert store.read_document(write_document(store, data)) == data


def test_read_document_of_a_tampered_file_is_corrupt(store: Store) -> None:
    document_id = write_document(store, b"original")
    (store.root / fixed.STORE_DOCUMENTS_DIR / f"{document_id}.dd2vtt").write_bytes(b"changed")
    with pytest.raises(CorruptFile):
        store.read_document(document_id)


def test_read_document_of_a_missing_file_is_missing(store: Store) -> None:
    with pytest.raises(MissingFile):
        store.read_document(expected_id("doc-", b"nothing"))


@pytest.mark.parametrize(
    "bad", ["../x", "img-0123456789abcdef", "doc-xyz", "doc-0123456789abcdef/.."]
)
def test_read_document_refuses_a_bad_id(store: Store, bad: str) -> None:
    with pytest.raises(InvalidId):
        store.read_document(bad)
