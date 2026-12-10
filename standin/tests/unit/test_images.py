"""Recognising, measuring and cropping a map file (FR-079): everything is decided from the
file's content, the limit on the longer side is inclusive and is applied before any pixel is
decoded, and a crop takes pixels from the right and the bottom only."""

import io
import struct
import zlib

import pytest
from PIL import Image

from standin import images
from standin.images import Recognised, Rejected

ACCEPTED = ("png", "jpeg", "webp")
"""The ids of a configuration that accepts three formats: the image library's names."""
MAX_SIDE = 64
"""A small limit on the longer side, so that the images at and over it are small."""
LIBRARY_FORMATS = {"png": "PNG", "jpeg": "JPEG", "webp": "WEBP"}

RED = (200, 30, 30)
GREEN = (30, 160, 30)
BLUE = (30, 30, 200)
WHITE = (240, 240, 240)
TOLERANCE = 40
"""How far a colour may move in a format that does not keep every pixel exactly."""


def image_bytes(library_format: str, width: int, height: int) -> bytes:
    """A plain image of this size, in this format of the image library."""
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), RED).save(buffer, format=library_format)
    return buffer.getvalue()


def quadrants(library_format: str, width: int, height: int) -> bytes:
    """Red at the top left, green at the top right, blue at the bottom left, white beyond."""
    image = Image.new("RGB", (width, height), WHITE)
    image.paste(RED, (0, 0, width // 2, height // 2))
    image.paste(GREEN, (width // 2, 0, width, height // 2))
    image.paste(BLUE, (0, height // 2, width // 2, height))
    buffer = io.BytesIO()
    image.save(buffer, format=library_format, lossless=True, quality=95)
    return buffer.getvalue()


def png_header_claiming(width: int, height: int) -> bytes:
    """The start of a PNG file whose header states this size, with no pixel behind it."""

    def chunk(name: bytes, content: bytes) -> bytes:
        checksum = zlib.crc32(name + content)
        return struct.pack(">I", len(content)) + name + content + struct.pack(">I", checksum)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", b"") + chunk(b"IEND", b"")


def rejection(data: bytes, accepted: tuple[str, ...] = ACCEPTED, max_side: int = MAX_SIDE) -> str:
    with pytest.raises(Rejected) as refused:
        images.recognise(data, accepted, max_side)
    return refused.value.kind


def near(pixel: float | tuple[int, ...] | None, colour: tuple[int, int, int]) -> bool:
    assert isinstance(pixel, tuple)
    return all(abs(got - want) <= TOLERANCE for got, want in zip(pixel, colour, strict=True))


# Recognising and measuring


@pytest.mark.parametrize("format_id", ACCEPTED)
def test_the_format_and_the_size_are_read_from_the_content(format_id: str) -> None:
    data = image_bytes(LIBRARY_FORMATS[format_id], 40, 30)

    assert images.recognise(data, ACCEPTED, MAX_SIDE) == Recognised(
        format=format_id, width=40, height=30
    )


def test_no_file_name_and_no_declared_type_is_asked_for() -> None:
    """The content is all ``recognise`` is given, so a name or a type cannot mislead it: a
    JPEG file is a JPEG file whatever it was called."""
    data = image_bytes("JPEG", 20, 10)

    assert images.recognise(data, ACCEPTED, MAX_SIDE).format == "jpeg"


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b"a text file that was named hall.png\n", id="text"),
        pytest.param(b"", id="empty"),
        pytest.param(b"\x89PNG\r\n\x1a\n", id="only the first bytes of a format"),
        pytest.param(bytes(range(256)) * 8, id="arbitrary bytes"),
    ],
)
def test_content_that_is_no_image_is_not_an_image(data: bytes) -> None:
    assert rejection(data) == "not_an_image"


@pytest.mark.parametrize("format_id", ACCEPTED)
def test_an_image_cut_short_is_not_an_image(format_id: str) -> None:
    whole = quadrants(LIBRARY_FORMATS[format_id], 60, 60)

    assert rejection(whole[: len(whole) // 2]) == "not_an_image"


@pytest.mark.parametrize("library_format", ["GIF", "BMP", "TIFF"])
def test_a_format_that_is_not_accepted_is_refused(library_format: str) -> None:
    assert rejection(image_bytes(library_format, 20, 10)) == "format_not_accepted"


def test_the_accepted_formats_are_those_given_and_no_others() -> None:
    """The same file is accepted or not by the configuration alone."""
    data = image_bytes("WEBP", 20, 10)

    assert rejection(data, accepted=("png", "jpeg")) == "format_not_accepted"
    assert images.recognise(data, ("webp",), MAX_SIDE).format == "webp"
    assert images.recognise(image_bytes("GIF", 20, 10), ("gif",), MAX_SIDE).format == "gif"


def test_a_format_that_is_not_accepted_is_refused_whatever_its_size() -> None:
    assert rejection(image_bytes("GIF", MAX_SIDE + 1, 10)) == "format_not_accepted"


# The limit on the longer side


@pytest.mark.parametrize("format_id", ACCEPTED)
@pytest.mark.parametrize("size", [(MAX_SIDE, 10), (10, MAX_SIDE), (MAX_SIDE, MAX_SIDE)])
def test_the_longer_side_exactly_at_the_limit_is_accepted(
    format_id: str, size: tuple[int, int]
) -> None:
    data = image_bytes(LIBRARY_FORMATS[format_id], *size)

    recognised = images.recognise(data, ACCEPTED, MAX_SIDE)

    assert (recognised.width, recognised.height) == size


@pytest.mark.parametrize("format_id", ACCEPTED)
@pytest.mark.parametrize("size", [(MAX_SIDE + 1, 10), (10, MAX_SIDE + 1)])
def test_one_pixel_above_the_limit_is_too_large(format_id: str, size: tuple[int, int]) -> None:
    data = image_bytes(LIBRARY_FORMATS[format_id], *size)

    assert rejection(data) == "dimension_too_large"


def test_the_limit_is_the_one_given() -> None:
    data = image_bytes("PNG", 100, 50)

    assert rejection(data, max_side=99) == "dimension_too_large"
    assert images.recognise(data, ACCEPTED, 100).width == 100


@pytest.mark.parametrize("size", [(60_000, 60_000), (2_000_000_000, 2_000_000_000), (65, 1)])
def test_the_size_is_refused_from_the_header_before_any_pixel_is_decoded(
    size: tuple[int, int],
) -> None:
    """A decompression bomb: a few bytes that state a huge size. There are no pixels in this
    file, so decoding it first would have found it to be no image; and the image library's
    own limit on pixels, which is not the configured one, is not what refuses it."""
    data = png_header_claiming(*size)

    assert len(data) < 100
    assert rejection(data) == "dimension_too_large"


def test_a_size_the_image_librarys_own_limit_would_refuse_is_accepted_when_configured() -> None:
    """The configured limit is the only one: 20,000 by 20,000 pixels is over the image
    library's own limit, and is still within a configured limit of 20,000. (The file has no
    pixels, so it is then found to be no image; it is not found to be too large.)"""
    assert rejection(png_header_claiming(20_000, 20_000), max_side=20_000) == "not_an_image"


# Cropping


@pytest.mark.parametrize("format_id", ACCEPTED)
def test_a_crop_keeps_the_format_and_removes_the_pixels_asked_for(format_id: str) -> None:
    data = quadrants(LIBRARY_FORMATS[format_id], 60, 40)

    cropped = images.crop(data, right=7, bottom=3)

    assert images.recognise(cropped, ACCEPTED, MAX_SIDE) == Recognised(
        format=format_id, width=53, height=37
    )


def test_a_crop_removes_pixels_from_the_right_and_the_bottom_only() -> None:
    """Every pixel kept is the pixel that was at the same place: nothing moved, nothing was
    taken from the left or the top."""
    buffer = io.BytesIO()
    original = Image.new("RGB", (9, 7))
    for x in range(9):
        for y in range(7):
            original.putpixel((x, y), (x * 20, y * 30, x + y))
    original.save(buffer, format="PNG")

    with Image.open(io.BytesIO(images.crop(buffer.getvalue(), right=4, bottom=2))) as cropped:
        assert cropped.size == (5, 5)
        for x in range(5):
            for y in range(5):
                assert cropped.getpixel((x, y)) == original.getpixel((x, y))


@pytest.mark.parametrize("format_id", ACCEPTED)
def test_a_crop_keeps_the_top_left_in_every_format(format_id: str) -> None:
    """With a quarter of the width and of the height removed, the red top left quadrant is
    still two thirds of each side, in a format that does not keep pixels exactly too."""
    data = quadrants(LIBRARY_FORMATS[format_id], 60, 60)

    with Image.open(io.BytesIO(images.crop(data, right=15, bottom=15))) as cropped:
        picture = cropped.convert("RGB")
        assert picture.size == (45, 45)
        assert near(picture.getpixel((2, 2)), RED)
        assert near(picture.getpixel((25, 25)), RED)
        assert near(picture.getpixel((42, 2)), GREEN)
        assert near(picture.getpixel((2, 42)), BLUE)
        assert near(picture.getpixel((42, 42)), WHITE)


@pytest.mark.parametrize("format_id", ACCEPTED)
def test_a_crop_of_nothing_keeps_the_size(format_id: str) -> None:
    data = image_bytes(LIBRARY_FORMATS[format_id], 30, 20)

    cropped = images.crop(data, right=0, bottom=0)

    assert images.recognise(cropped, ACCEPTED, MAX_SIDE) == Recognised(
        format=format_id, width=30, height=20
    )


@pytest.mark.parametrize(
    ("right", "bottom"), [(-1, 0), (0, -1), (30, 0), (0, 20), (31, 0), (0, 400)]
)
def test_a_crop_that_is_negative_or_leaves_no_pixel_is_an_error(right: int, bottom: int) -> None:
    data = image_bytes("PNG", 30, 20)

    with pytest.raises(ValueError, match="crop"):
        images.crop(data, right=right, bottom=bottom)
