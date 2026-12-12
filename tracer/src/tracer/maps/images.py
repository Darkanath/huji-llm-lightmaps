"""Checking a map file, cutting the working image from it and reducing it for a model.

Task T009; data-model.md section 2 ("Map": ``format``, ``width_px``, ``height_px``), the
workspace contract's "Refusals" and rule CR-004, FR-009, FR-015, FR-016 and research R8.

Every function is pure and takes its limits as parameters: nothing here reads a setting.

``check_image`` refuses in this order, and the first refusal that applies is the one given:

1. ``file_too_large``: the byte count is above the largest file (checked before the content is
   looked at, so a huge file is never decoded). A file of exactly the largest size is accepted.
2. ``not_an_image``: the content cannot be decoded whole (not an image, empty, truncated,
   corrupt), or Pillow flags it as a decompression bomb (that is ``dimension_too_large``, below).
3. ``format_not_accepted``: it is an image, but not in one of the accepted formats.
4. ``dimension_too_large``: the longer side is above the largest dimension. A side of exactly
   the largest is accepted.

The ``limit`` a refusal carries is named as the contract's ``Limit`` is: ``max_file_size_bytes``
(a number of bytes), ``accepted_formats`` (the labels of the accepted formats) and
``max_image_dimension_px`` (a number of pixels). ``not_an_image`` has no limit.

The working image (FR-015) is always cut from the original's bytes, in the original's format;
when nothing is cut, the original's bytes are returned as they are (FR-016).
"""

import io
import warnings
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Literal

from PIL import Image, JpegImagePlugin

from tracer.config import AcceptedFormat

type RefusalKind = Literal[
    "not_an_image", "format_not_accepted", "file_too_large", "dimension_too_large"
]

LIMIT_FILE_SIZE: Final = "max_file_size_bytes"
LIMIT_DIMENSION: Final = "max_image_dimension_px"
LIMIT_FORMATS: Final = "accepted_formats"
"""The names of the contract's ``Limit``: those of the same values in ``Settings``."""


class ImageRefused(Exception):
    """A map file the contract refuses. ``kind`` is the contract's Problem kind."""

    def __init__(
        self,
        kind: RefusalKind,
        message: str,
        limit_name: str | None = None,
        limit_value: int | list[str] | None = None,
    ) -> None:
        super().__init__(message)
        self.kind: RefusalKind = kind
        self.message = message
        self.limit_name = limit_name
        """The ``Limit.name`` of the Problem, or None when the kind has no limit."""
        self.limit_value = limit_value
        """The ``Limit.value``: a number, or the format labels for ``accepted_formats``."""


@dataclass(frozen=True, slots=True)
class CheckedImage:
    """What a map file is, once accepted: ``Map.format``, ``Map.width_px``, ``Map.height_px``."""

    format: str
    """The id of the accepted format, as Pillow names it, in lower case."""
    width_px: int
    height_px: int


def _not_an_image() -> ImageRefused:
    return ImageRefused("not_an_image", "The file is not an image that can be read.")


def _too_many_pixels(max_dimension_px: int | None) -> ImageRefused:
    if max_dimension_px is None:
        return ImageRefused(
            "dimension_too_large", "The image has more pixels than can be handled safely."
        )
    return ImageRefused(
        "dimension_too_large",
        "The image has more pixels than can be handled safely.",
        LIMIT_DIMENSION,
        max_dimension_px,
    )


def _decode(data: bytes, max_dimension_px: int | None) -> Image.Image:
    """Decode the whole image. A decompression bomb, as Pillow flags it (a warning above its
    pixel limit, an error above twice that), is refused, never allowed to crash or to pass."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(io.BytesIO(data))
            image.load()
    except (Image.DecompressionBombWarning, Image.DecompressionBombError):
        raise _too_many_pixels(max_dimension_px) from None
    except Exception:  # decoders raise OSError, ValueError, SyntaxError, struct.error, ...
        raise _not_an_image() from None
    return image


def check_image(
    data: bytes,
    accepted_formats: Sequence[AcceptedFormat],
    max_file_size_bytes: int,
    max_dimension_px: int,
) -> CheckedImage:
    """Check a map file and say what it is, or raise ``ImageRefused`` (order: module docstring)."""
    if len(data) > max_file_size_bytes:
        raise ImageRefused(
            "file_too_large",
            "The file is larger than the largest map file allowed.",
            LIMIT_FILE_SIZE,
            max_file_size_bytes,
        )
    image = _decode(data, max_dimension_px)
    format_id = (image.format or "").lower()
    if format_id not in {accepted.id for accepted in accepted_formats}:
        raise ImageRefused(
            "format_not_accepted",
            "The image is not in a format that can be loaded.",
            LIMIT_FORMATS,
            [accepted.label for accepted in accepted_formats],
        )
    width_px, height_px = image.size
    if max(width_px, height_px) > max_dimension_px:
        raise _too_many_pixels(max_dimension_px)
    return CheckedImage(format=format_id, width_px=width_px, height_px=height_px)


def crop_to_working_image(
    data: bytes, format: str, crop_right_px: int, crop_bottom_px: int
) -> bytes:
    """The working image: the original with ``crop_right_px`` removed from the right and
    ``crop_bottom_px`` from the bottom, so the pixels left are the original's top-left.

    ``data`` is always the original's bytes, never an earlier working image. The result is
    encoded in ``format`` (the original's, as ``CheckedImage.format``): a PNG or WebP is kept
    exactly, a JPEG is written again with the quantization tables and subsampling it was read
    with. With no crop the original's bytes are returned unchanged. A crop that is negative or
    leaves nothing is a ``ValueError``: the grid rule never asks for one.
    """
    if crop_right_px < 0 or crop_bottom_px < 0:
        raise ValueError("a crop cannot be negative")
    if crop_right_px == 0 and crop_bottom_px == 0:
        return data
    image = _decode(data, None)
    width_px, height_px = image.size
    if crop_right_px >= width_px or crop_bottom_px >= height_px:
        raise ValueError("the crop would leave no pixels of the image")
    cropped = image.crop((0, 0, width_px - crop_right_px, height_px - crop_bottom_px))
    out = io.BytesIO()
    if format == "jpeg" and isinstance(image, JpegImagePlugin.JpegImageFile):
        cropped.save(
            out,
            format="JPEG",
            qtables=image.quantization,  # pyright: ignore[reportUnknownMemberType]
            subsampling=JpegImagePlugin.get_sampling(image),
            quality=0,
        )
    elif format == "webp":
        cropped.save(out, format="WEBP", lossless=True)
    else:
        cropped.save(out, format=format.upper())
    return out.getvalue()


def reduce_for_model(image: Image.Image, max_px: int) -> Image.Image:
    """The image reduced so that its longest side is at most ``max_px`` (research R8).

    The whole image is kept, the aspect ratio is kept (to the nearest pixel, never below one),
    an image already within ``max_px`` is not enlarged, and the argument is not changed.
    """
    if max_px < 1:
        raise ValueError("max_px must be at least 1")
    width_px, height_px = image.size
    longest = max(width_px, height_px)
    if longest <= max_px:
        return image.copy()
    scale = max_px / longest
    size = (max(1, round(width_px * scale)), max(1, round(height_px * scale)))
    # Pillow's stub leaves the type of ``resize`` partly unknown.
    return image.resize(size, resample=Image.Resampling.LANCZOS)  # pyright: ignore[reportUnknownMemberType]
