"""Images in the store (data-model.md "Stored objects" Image; store-layout.md)."""

import io
import os
from pathlib import Path

import pytest
from PIL import Image

from toolbox import config
from toolbox.core.errors import ImageNotFound, ImageTooLarge, ImageUnreadable
from toolbox.store import ids
from toolbox.store.images import ImageFormat, ImageStore, StoredImage


def encode(fmt: str, size: tuple[int, int] = (4, 3), mode: str = "RGB") -> bytes:
    buffer = io.BytesIO()
    Image.new(mode, size, 128).save(buffer, format=fmt)
    return buffer.getvalue()


@pytest.fixture
def store(tmp_path: Path) -> ImageStore:
    return ImageStore(tmp_path)


def files(root: Path) -> list[Path]:
    return sorted(path for path in root.rglob("*") if path.is_file())


# ------------------------------------------------------------------------ write, read


@pytest.mark.parametrize(
    ("fmt", "ext", "kind"),
    [("PNG", "png", "png"), ("JPEG", "jpg", "jpeg"), ("WEBP", "webp", "webp")],
)
def test_write_then_read_by_identifier(
    store: ImageStore, tmp_path: Path, fmt: str, ext: str, kind: ImageFormat
) -> None:
    data = encode(fmt, (7, 5))
    identifier = store.put(data)
    assert identifier == ids.image_id(data)
    assert files(tmp_path) == [tmp_path / "images" / f"{identifier}.{ext}"]
    assert store.get(identifier) == StoredImage(
        image_id=identifier, data=data, format=kind, width_px=7, height_px=5
    )


def test_extension_follows_the_real_type_not_a_guess(store: ImageStore, tmp_path: Path) -> None:
    # A PNG whose first bytes do not say "JPEG" is still stored as .png, and vice versa.
    for fmt, ext in [("PNG", ".png"), ("JPEG", ".jpg"), ("WEBP", ".webp")]:
        identifier = store.put(encode(fmt, (2, 2), "L" if fmt != "WEBP" else "RGB"))
        (path,) = (tmp_path / "images").glob(f"{identifier}.*")
        assert path.suffix == ext


def test_write_is_idempotent(store: ImageStore, tmp_path: Path) -> None:
    data = encode("PNG")
    first = store.put(data)
    (path,) = files(tmp_path)
    os.utime(path, ns=(1_000_000_000, 1_000_000_000))
    assert store.put(data) == first
    assert files(tmp_path) == [path]
    assert path.stat().st_mtime_ns == 1_000_000_000


def test_write_is_atomic(
    store: ImageStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # If the final rename fails, no file appears under its final name and no temporary
    # file is left behind.
    def fail(source: object, target: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError, match="disk full"):
        store.put(encode("PNG"))
    assert files(tmp_path) == []


def test_write_goes_through_a_temporary_file_in_the_same_directory(
    store: ImageStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[Path, Path]] = []
    real_replace = os.replace

    def spy(source: str | os.PathLike[str], target: str | os.PathLike[str]) -> None:
        seen.append((Path(source), Path(target)))
        real_replace(source, target)

    monkeypatch.setattr(os, "replace", spy)
    identifier = store.put(encode("PNG"))
    ((source, target),) = seen
    assert source.parent == target.parent == tmp_path / "images"
    assert source.name.startswith(".tmp-")
    assert target.name == f"{identifier}.png"


def test_original_bytes_are_kept_exactly(store: ImageStore) -> None:
    # Stored unchanged, never re-encoded: metadata and all.
    image = Image.new("RGB", (3, 3), (1, 2, 3))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", pnginfo=None, compress_level=0)
    data = buffer.getvalue()
    assert store.get(store.put(data)).data == data


# -------------------------------------------------------------------------- not found


@pytest.mark.parametrize(
    "identifier",
    [
        "img-0123456789abcdef",  # well formed, absent
        "img-../../../etc/pas",  # not an identifier
        "doc-0123456789abcdef",  # a document identifier
        "img-0123456789ABCDEF",
        "",
    ],
)
def test_image_not_found(store: ImageStore, identifier: str) -> None:
    with pytest.raises(ImageNotFound) as caught:
        store.get(identifier)
    body = caught.value.body()
    assert body.code == "image_not_found"
    assert body.field == "image_id"
    assert identifier in body.message


def test_file_whose_bytes_do_not_match_its_identifier_is_not_found(
    store: ImageStore, tmp_path: Path
) -> None:
    identifier = store.put(encode("PNG"))
    (path,) = files(tmp_path)
    path.write_bytes(encode("PNG", (9, 9)))
    with pytest.raises(ImageNotFound):
        store.get(identifier)


def test_temporary_files_are_never_read(store: ImageStore, tmp_path: Path) -> None:
    data = encode("PNG")
    identifier = ids.image_id(data)
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / f".tmp-{identifier}.png").write_bytes(data)
    with pytest.raises(ImageNotFound):
        store.get(identifier)


def test_load_returns_what_get_returns_and_the_pixels_its_check_decoded(
    store: ImageStore,
) -> None:
    buffer = io.BytesIO()
    Image.new("RGB", (5, 4), (10, 20, 30)).save(buffer, format="PNG")
    identifier = store.put(buffer.getvalue())

    stored, pixels = store.load(identifier)

    assert stored == store.get(identifier)
    assert pixels.size == (5, 4)
    assert pixels.convert("RGB").getpixel((4, 3)) == (10, 20, 30)


def test_load_makes_every_check_get_makes(store: ImageStore, tmp_path: Path) -> None:
    # Bytes that do not match the identifier, a damaged file, and a wrong extension.
    identifier = store.put(encode("PNG"))
    (path,) = files(tmp_path)
    path.write_bytes(encode("PNG", (9, 9)))
    with pytest.raises(ImageNotFound):
        store.load(identifier)

    damaged = encode("PNG", (40, 40))[:60]
    (tmp_path / "images" / f"{ids.image_id(damaged)}.png").write_bytes(damaged)
    with pytest.raises(ImageUnreadable):
        store.load(ids.image_id(damaged))

    jpeg = encode("JPEG")
    (tmp_path / "images" / f"{ids.image_id(jpeg)}.png").write_bytes(jpeg)
    with pytest.raises(ImageUnreadable):
        store.load(ids.image_id(jpeg))


# ------------------------------------------------------------------------- unreadable


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"not an image at all",
        encode("PNG")[:40],  # truncated
        encode("GIF"),  # a real image, of a type the toolbox does not accept
        encode("BMP"),
        encode("TIFF"),
    ],
    ids=["empty", "text", "truncated-png", "gif", "bmp", "tiff"],
)
def test_image_unreadable_on_write(store: ImageStore, tmp_path: Path, data: bytes) -> None:
    with pytest.raises(ImageUnreadable) as caught:
        store.put(data)
    assert caught.value.body().code == "image_unreadable"
    assert files(tmp_path) == []


def test_image_unreadable_on_read_of_a_damaged_file(store: ImageStore, tmp_path: Path) -> None:
    data = encode("PNG", (40, 40))
    damaged = data[:60]
    identifier = ids.image_id(damaged)
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / f"{identifier}.png").write_bytes(damaged)
    with pytest.raises(ImageUnreadable):
        store.get(identifier)


def test_image_unreadable_when_extension_disagrees_with_real_type(
    store: ImageStore, tmp_path: Path
) -> None:
    # Written by another container against the contract, but with the wrong extension.
    data = encode("JPEG")
    identifier = ids.image_id(data)
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / f"{identifier}.png").write_bytes(data)
    with pytest.raises(ImageUnreadable) as caught:
        store.get(identifier)
    assert "jpeg" in caught.value.message.lower()


# -------------------------------------------------------------------------- too large


@pytest.mark.parametrize("size", [(config.MAX_INPUT_IMAGE_PX, 1), (1, config.MAX_INPUT_IMAGE_PX)])
def test_largest_accepted_image(store: ImageStore, size: tuple[int, int]) -> None:
    stored = store.get(store.put(encode("PNG", size, "L")))
    assert (stored.width_px, stored.height_px) == size


@pytest.mark.parametrize(
    "size", [(config.MAX_INPUT_IMAGE_PX + 1, 1), (1, config.MAX_INPUT_IMAGE_PX + 1)]
)
def test_image_too_large_on_write(store: ImageStore, tmp_path: Path, size: tuple[int, int]) -> None:
    with pytest.raises(ImageTooLarge) as caught:
        store.put(encode("PNG", size, "L"))
    body = caught.value.body()
    assert body.code == "image_too_large"
    assert "8193" in body.message
    assert body.accepted is not None
    assert "8192" in body.accepted
    assert files(tmp_path) == []


def test_image_too_large_on_read(store: ImageStore, tmp_path: Path) -> None:
    data = encode("PNG", (config.MAX_INPUT_IMAGE_PX + 1, 2), "L")
    identifier = ids.image_id(data)
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / f"{identifier}.png").write_bytes(data)
    with pytest.raises(ImageTooLarge):
        store.get(identifier)


def test_sample_map_round_trips(store: ImageStore) -> None:
    sample = Path(__file__).resolve().parents[2] / "samples/maps/tavern_map_grid.png"
    data = sample.read_bytes()
    stored = store.get(store.put(data))
    assert (stored.format, stored.width_px, stored.height_px) == ("png", 1750, 1750)
    assert stored.data == data
