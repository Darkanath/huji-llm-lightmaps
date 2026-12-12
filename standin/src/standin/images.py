"""Recognising, measuring and cropping a map file, with the image library (FR-079).

Everything is decided from the file's content. ``recognise`` is given the bytes and nothing
else: no file name and no declared type, so neither can be trusted by mistake. The format is
the one the image library finds in the content, and it is accepted when its name, in small
letters, is one of the configured ids it is given. No format is named in this module.

The decompression bomb guard. A few bytes can state a huge image, so the order of the steps
of ``recognise`` is the guard:

1. the image library opens the file, which reads its header and decodes no pixel;
2. the format found is compared with the accepted ids;
3. the size the header states is compared with the configured limit on the longer side;
4. only then are the pixels decoded, which shows whether the file is a whole image. What is
   decoded is therefore never larger than the configuration allows: the limit squared.

The image library has a limit of its own on the number of pixels, a fixed number that is not
a setting of this service. It is switched off below, for the whole process, so that the
configured limit is the only one and is applied exactly: with it on, a file over it would be
refused before its format and size could be read, and a configured limit above it could not
be honoured. Nothing else in this package decodes an image.
"""

import io
from collections.abc import Collection
from dataclasses import dataclass
from typing import Literal

from PIL import Image

Image.MAX_IMAGE_PIXELS = None  # See "The decompression bomb guard" above.

type Rejection = Literal["not_an_image", "format_not_accepted", "dimension_too_large"]
"""The kinds of the contract with which a file is rejected for its content."""


class Rejected(Exception):
    """The file is not a map this configuration accepts."""

    def __init__(self, kind: Rejection) -> None:
        super().__init__(kind)
        self.kind: Rejection = kind


@dataclass(frozen=True, slots=True)
class Recognised:
    """What the content of an accepted file says it is."""

    format: str
    """The id of the accepted format: the image library's name of it, in small letters."""
    width: int
    height: int
    """The image's size, in pixels."""


def recognise(data: bytes, accepted_ids: Collection[str], max_side_px: int) -> Recognised:
    """The format and size of the image in ``data``, or ``Rejected``.

    ``accepted_ids`` are the ids of the configured accepted formats, and ``max_side_px`` the
    largest longer side, inclusive. The first rejection that applies is the one given:
    ``not_an_image`` when the image library finds no image, ``format_not_accepted``,
    ``dimension_too_large``, and ``not_an_image`` again when the pixels cannot be decoded.
    """
    try:
        image = Image.open(io.BytesIO(data))
    except Exception as exc:  # Whatever a reader of the image library raises on bad content.
        raise Rejected("not_an_image") from exc
    with image:
        format_id = (image.format or "").lower()
        if format_id not in accepted_ids:
            raise Rejected("format_not_accepted")
        width, height = image.size
        if max(width, height) > max_side_px:
            raise Rejected("dimension_too_large")
        try:
            image.load()  # Within the limit, so safe to decode: see the module's note.
        except Exception as exc:
            raise Rejected("not_an_image") from exc
    return Recognised(format=format_id, width=width, height=height)


def crop(data: bytes, *, right: int, bottom: int) -> bytes:
    """The image with this many pixels removed from its right and from its bottom.

    The left and the top are untouched and the format is kept. ``data`` is a file that
    ``recognise`` accepted. A format that does not store pixels exactly is encoded again.
    """
    with Image.open(io.BytesIO(data)) as image:
        width, height = image.size
        if right < 0 or bottom < 0 or right >= width or bottom >= height:
            raise ValueError(
                f"a crop of {right} from the right and {bottom} from the bottom "
                f"leaves nothing of an image of {width} by {height} pixels, or is negative"
            )
        cropped = io.BytesIO()
        image.crop((0, 0, width - right, height - bottom)).save(cropped, format=image.format)
    return cropped.getvalue()
