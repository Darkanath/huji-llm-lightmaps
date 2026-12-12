"""The image checks, the crop to the working image and the reduction (task T009; DM "Map",
contracts/workspace/v1 "Refusals", FR-009, FR-015, FR-016, research R8)."""

import io

import pytest
from PIL import Image

from tracer.config import AcceptedFormat
from tracer.maps import images
from tracer.maps.images import CheckedImage, ImageRefused

FORMATS = (
    AcceptedFormat(id="png", label="PNG", extensions=(".png",)),
    AcceptedFormat(id="jpeg", label="JPG", extensions=(".jpg", ".jpeg")),
    AcceptedFormat(id="webp", label="WebP", extensions=(".webp",)),
)
MAX_BYTES = 10_000
MAX_SIDE = 64
LIBRARY = {"png": "PNG", "jpeg": "JPEG", "webp": "WEBP", "gif": "GIF", "bmp": "BMP"}


def make(fmt: str, width: int, height: int) -> bytes:
    """A small picture whose pixel at (x, y) is told apart by its place."""
    raw = bytes(
        value
        for y in range(height)
        for x in range(width)
        for value in (x * 7 % 256, y * 13 % 256, 90)
    )
    image = Image.frombytes("RGB", (width, height), raw)
    out = io.BytesIO()
    if fmt == "webp":
        image.save(out, format="WEBP", lossless=True)
    else:
        image.save(out, format=LIBRARY[fmt])
    return out.getvalue()


def check(data: bytes, *, max_bytes: int = MAX_BYTES, max_side: int = MAX_SIDE) -> CheckedImage:
    return images.check_image(data, FORMATS, max_bytes, max_side)


def refusal(data: bytes, **kw: int) -> ImageRefused:
    with pytest.raises(ImageRefused) as caught:
        check(data, **kw)
    return caught.value


@pytest.mark.parametrize("fmt", ["png", "jpeg", "webp"])
def test_accepted_formats_give_id_and_size(fmt: str) -> None:
    assert check(make(fmt, 30, 20)) == CheckedImage(format=fmt, width_px=30, height_px=20)


def test_not_an_image_for_random_bytes() -> None:
    refused = refusal(b"this is not a picture at all")
    assert refused.kind == "not_an_image"
    assert refused.limit_name is None


def test_not_an_image_for_empty_data() -> None:
    assert refusal(b"").kind == "not_an_image"


@pytest.mark.parametrize("fmt", ["png", "jpeg", "webp"])
def test_truncated_file_is_not_an_image(fmt: str) -> None:
    data = make(fmt, 40, 40)
    assert refusal(data[: len(data) // 2]).kind == "not_an_image"


def test_corrupt_png_body_is_not_an_image() -> None:
    data = bytearray(make("png", 40, 40))
    data[40:80] = bytes(40)
    assert refusal(bytes(data)).kind == "not_an_image"


@pytest.mark.parametrize("fmt", ["gif", "bmp"])
def test_valid_but_unaccepted_format(fmt: str) -> None:
    refused = refusal(make(fmt, 10, 10))
    assert refused.kind == "format_not_accepted"
    assert refused.limit_name == "accepted_formats"
    assert refused.limit_value == ["PNG", "JPG", "WebP"]


def test_file_too_large_carries_bytes_limit() -> None:
    data = make("png", 60, 60)
    refused = refusal(data, max_bytes=len(data) - 1)
    assert (refused.kind, refused.limit_name, refused.limit_value) == (
        "file_too_large",
        "max_file_size_bytes",
        len(data) - 1,
    )


def test_file_of_exactly_the_maximum_size_is_accepted() -> None:
    data = make("png", 60, 60)
    assert check(data, max_bytes=len(data)).width_px == 60


def test_file_size_is_checked_before_content() -> None:
    assert refusal(b"x" * 50, max_bytes=10).kind == "file_too_large"


def test_dimension_too_large_on_width() -> None:
    refused = refusal(make("png", MAX_SIDE + 1, 10))
    assert (refused.kind, refused.limit_name, refused.limit_value) == (
        "dimension_too_large",
        "max_image_dimension_px",
        MAX_SIDE,
    )


def test_dimension_too_large_on_height() -> None:
    assert refusal(make("png", 10, MAX_SIDE + 1)).kind == "dimension_too_large"


def test_a_side_of_exactly_the_maximum_is_accepted() -> None:
    assert check(make("png", MAX_SIDE, MAX_SIDE)).height_px == MAX_SIDE


def test_format_is_checked_before_dimension() -> None:
    assert refusal(make("gif", MAX_SIDE + 5, 10)).kind == "format_not_accepted"


def test_decoding_is_checked_before_format() -> None:
    data = make("gif", 40, 40)
    assert refusal(data[: len(data) // 2]).kind == "not_an_image"


@pytest.mark.parametrize("side", [11, 20])
def test_decompression_bomb_is_refused_as_dimension(
    monkeypatch: pytest.MonkeyPatch, side: int
) -> None:
    """11x11 is above Pillow's pixel limit (a warning), 20x20 above twice it (an error)."""
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 100)
    refused = refusal(make("png", side, side), max_side=1000)
    assert (refused.kind, refused.limit_name) == ("dimension_too_large", "max_image_dimension_px")


def pixels(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data)).convert("RGB")


@pytest.mark.parametrize("fmt", ["png", "jpeg", "webp"])
def test_no_crop_returns_the_original_bytes(fmt: str) -> None:
    data = make(fmt, 30, 20)
    assert images.crop_to_working_image(data, fmt, 0, 0) is data


@pytest.mark.parametrize("fmt", ["png", "webp"])
def test_crop_removes_from_right_and_bottom(fmt: str) -> None:
    data = make(fmt, 30, 20)
    cropped = images.crop_to_working_image(data, fmt, 4, 3)
    original, result = pixels(data), pixels(cropped)
    assert result.size == (26, 17)
    assert result.tobytes() == original.crop((0, 0, 26, 17)).tobytes()
    assert (Image.open(io.BytesIO(cropped)).format or "").lower() == fmt


def test_crop_of_a_jpeg_stays_a_jpeg_of_the_right_size() -> None:
    cropped = images.crop_to_working_image(make("jpeg", 32, 24), "jpeg", 5, 0)
    decoded = Image.open(io.BytesIO(cropped))
    assert (decoded.format, decoded.size) == ("JPEG", (27, 24))


def test_crop_on_one_side_only() -> None:
    result = pixels(images.crop_to_working_image(make("png", 30, 20), "png", 0, 6))
    assert result.size == (30, 14)


def test_crop_is_always_from_the_original() -> None:
    data = make("png", 30, 20)
    first = images.crop_to_working_image(data, "png", 4, 3)
    again = images.crop_to_working_image(data, "png", 4, 3)
    assert first == again


@pytest.mark.parametrize(("right", "bottom"), [(30, 0), (0, 20), (31, 0), (-1, 0)])
def test_crop_that_leaves_nothing_or_is_negative_is_a_value_error(right: int, bottom: int) -> None:
    with pytest.raises(ValueError, match="crop"):
        images.crop_to_working_image(make("png", 30, 20), "png", right, bottom)


def test_crop_of_something_that_is_not_an_image_is_refused() -> None:
    with pytest.raises(ImageRefused) as caught:
        images.crop_to_working_image(b"garbage", "png", 1, 1)
    assert caught.value.kind == "not_an_image"


def reduced(width: int, height: int, max_px: int) -> tuple[int, int]:
    return images.reduce_for_model(Image.new("RGB", (width, height)), max_px).size


@pytest.mark.parametrize(
    ("size", "expected"),
    [
        ((400, 200), (100, 50)),
        ((200, 400), (50, 100)),
        ((300, 300), (100, 100)),
        ((1000, 7), (100, 1)),
    ],
)
def test_reduction_fits_the_longest_side_and_keeps_aspect(
    size: tuple[int, int], expected: tuple[int, int]
) -> None:
    assert reduced(*size, 100) == expected


@pytest.mark.parametrize("size", [(100, 50), (60, 40), (1, 1)])
def test_reduction_never_enlarges(size: tuple[int, int]) -> None:
    assert reduced(*size, 100) == size


def test_reduction_does_not_touch_its_input() -> None:
    source = Image.new("RGB", (400, 200))
    images.reduce_for_model(source, 100)
    assert source.size == (400, 200)


def test_reduction_to_nothing_is_a_value_error() -> None:
    with pytest.raises(ValueError, match="max_px"):
        reduced(10, 10, 0)
