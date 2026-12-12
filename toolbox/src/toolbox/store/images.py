"""Images in the store, by identifier (data-model.md "Stored objects" Image).

An image is PNG, JPEG or WebP, at most ``config.MAX_INPUT_IMAGE_PX`` pixels on its longer
side, and stored with the extension of its real type. Its bytes are kept exactly as given.
"""

import io
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

from PIL import Image, UnidentifiedImageError

from toolbox import config
from toolbox.core.errors import ImageNotFound, ImageTooLarge, ImageUnreadable
from toolbox.store import ids
from toolbox.store.files import find, write_once

type ImageFormat = Literal["png", "jpeg", "webp"]

_FORMATS: Final[dict[str, ImageFormat]] = {"PNG": "png", "JPEG": "jpeg", "WEBP": "webp"}
_EXTENSIONS: Final[dict[ImageFormat, str]] = {"png": "png", "jpeg": "jpg", "webp": "webp"}
_ACCEPTED: Final = "a PNG, JPEG or WebP image"
_LARGEST: Final = f"at most {config.MAX_INPUT_IMAGE_PX} pixels on the longer side"


@dataclass(frozen=True)
class StoredImage:
    image_id: str
    data: bytes
    format: ImageFormat
    width_px: int
    height_px: int


class ImageStore:
    """The ``images/`` directory under the store root."""

    def __init__(self, root: Path) -> None:
        self._directory = root / "images"

    def put(self, data: bytes) -> str:
        """Store an image and return its identifier. Storing it again changes nothing."""
        image_format, _, _, _ = _inspect(data)
        identifier = ids.image_id(data)
        write_once(self._directory, identifier, _EXTENSIONS[image_format], data)
        return identifier

    def get(self, image_id: str) -> StoredImage:
        return self.load(image_id)[0]

    def load(self, image_id: str) -> tuple[StoredImage, Image.Image]:
        """The stored image and its pixels, after every check ``get`` makes.

        The pixels are the image as the integrity check decoded it in full, so a tool that
        needs them does not decode the file a second time.
        """
        path = find(self._directory, image_id) if ids.is_image_id(image_id) else None
        if path is None:
            raise _not_found(image_id)
        data = path.read_bytes()
        if not ids.matches(image_id, data):
            # store-layout.md: a mismatch is treated as a missing file.
            raise _not_found(image_id)
        image_format, width, height, pixels = _inspect(data)
        expected = _EXTENSIONS[image_format]
        if path.suffix != f".{expected}":
            raise ImageUnreadable(
                f"image {image_id} is stored as {path.suffix or 'no extension'} but is "
                f"really {image_format}, which is stored as .{expected}",
                field="image_id",
                accepted=_ACCEPTED + ", stored with the extension of its real type",
            )
        return StoredImage(image_id, data, image_format, width, height), pixels


def _not_found(image_id: str) -> ImageNotFound:
    return ImageNotFound(f"no image has the identifier '{image_id}'", field="image_id")


def _inspect(data: bytes) -> tuple[ImageFormat, int, int, Image.Image]:
    """The real type and size of an image, after checking that it decodes in full, and the
    image so decoded."""
    try:
        with warnings.catch_warnings():
            # The size is checked below, against the toolbox's own limit.
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                image_format = _FORMATS.get(image.format or "")
                if image_format is None:
                    raise ImageUnreadable(
                        f"the image is {image.format or 'of an unknown type'}, "
                        "which the toolbox does not accept",
                        field="image_id",
                        accepted=_ACCEPTED,
                    )
                width, height = image.size
                if max(width, height) > config.MAX_INPUT_IMAGE_PX:
                    raise ImageTooLarge(
                        f"the image is {width} by {height} pixels",
                        field="image_id",
                        accepted=_LARGEST,
                    )
                image.load()
                # Loaded, the pixels stay in memory after the file object is closed.
                decoded = image
    except Image.DecompressionBombError as error:
        raise ImageTooLarge(
            "the image declares a size too large to open", field="image_id", accepted=_LARGEST
        ) from error
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as error:
        raise ImageUnreadable(
            "the file is not a readable image", field="image_id", accepted=_ACCEPTED
        ) from error
    return image_format, width, height, decoded
