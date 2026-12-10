"""Test images with exactly known content.

Every image is an RGB ``uint8`` array of shape ``(height, width, 3)`` and is the same bytes on
every run: drawing follows an exact rule and is not antialiased, and the texture comes from a
seeded generator. These images carry the success criteria that need an exactly known answer
(SC-003, SC-005, SC-006, SC-014). They are test data only, never used to train anything.
"""

import io
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Final

import cv2
import numpy as np
from numpy.typing import NDArray
from PIL import Image

type Rgb = tuple[int, int, int]
type ImageArray = NDArray[np.uint8]

BACKGROUND: Final[Rgb] = (235, 225, 200)
INK: Final[Rgb] = (40, 40, 40)

# Guards floor() against a product such as 3 x 95.9 landing a hair below a whole number.
_EPSILON: Final = 1e-9


@dataclass(frozen=True)
class Segment:
    """A straight line from (x0, y0) to (x1, y1), in pixels."""

    x0: float
    y0: float
    x1: float
    y1: float


@dataclass(frozen=True)
class Arc:
    """Part of a circle, in pixels. Angles in degrees, clockwise from +x (y points down).

    ``Arc(cx, cy, r, 0, 360)`` is a full circle.
    """

    cx: float
    cy: float
    radius: float
    start_deg: float
    end_deg: float


def blank(width: int, height: int, colour: Rgb = BACKGROUND) -> ImageArray:
    image = np.empty((height, width, 3), dtype=np.uint8)
    image[:, :] = colour
    return image


def grid_line_positions(length: int, cell_size_px: float, origin_px: float) -> list[int]:
    """Pixel index of each grid line along one axis of ``length`` pixels.

    Line ``n`` lies at ``floor(o + n * cell_size_px)``, where ``o`` is the origin moved by
    whole cells into ``[0, cell_size_px)``. Any intersection may be given as the origin.
    """
    first = origin_px % cell_size_px
    positions: list[int] = []
    n = 0
    while (position := math.floor(first + n * cell_size_px + _EPSILON)) < length:
        positions.append(position)
        n += 1
    return positions


def grid_image(
    width: int,
    height: int,
    cell_size_px: float,
    origin_px: tuple[float, float] = (0.0, 0.0),
    *,
    line_px: int = 1,
    base: ImageArray | None = None,
) -> ImageArray:
    """Grid lines in ``INK``, ``line_px`` wide, starting at each position of
    ``grid_line_positions``, over ``base`` (default: plain ``BACKGROUND``)."""
    image = blank(width, height) if base is None else base.copy()
    for x in grid_line_positions(width, cell_size_px, origin_px[0]):
        image[:, x : x + line_px] = INK
    for y in grid_line_positions(height, cell_size_px, origin_px[1]):
        image[y : y + line_px, :] = INK
    return image


def lines_image(
    width: int,
    height: int,
    segments: Iterable[Segment],
    *,
    thickness: float = 3,
    base: ImageArray | None = None,
) -> ImageArray:
    """Straight lines in ``INK``: a pixel is ink when its centre lies within
    ``thickness / 2`` of a segment. Ends are round; nothing is antialiased."""
    image = blank(width, height) if base is None else base.copy()
    ys, xs = _pixel_centres(width, height)
    for s in segments:
        dx, dy = s.x1 - s.x0, s.y1 - s.y0
        length_sq = dx * dx + dy * dy
        if length_sq == 0:
            t = np.zeros_like(xs)
        else:
            t = np.clip(((xs - s.x0) * dx + (ys - s.y0) * dy) / length_sq, 0.0, 1.0)
        distance = np.hypot(xs - (s.x0 + t * dx), ys - (s.y0 + t * dy))
        image[distance <= thickness / 2 + _EPSILON] = INK
    return image


def arcs_image(
    width: int,
    height: int,
    arcs: Iterable[Arc],
    *,
    thickness: float = 3,
    base: ImageArray | None = None,
) -> ImageArray:
    """Arcs and circles in ``INK``: a pixel is ink when its centre lies within
    ``thickness / 2`` of the circle and its angle from the centre lies within the arc."""
    image = blank(width, height) if base is None else base.copy()
    ys, xs = _pixel_centres(width, height)
    for arc in arcs:
        near = np.abs(np.hypot(xs - arc.cx, ys - arc.cy) - arc.radius) <= thickness / 2 + _EPSILON
        sweep = arc.end_deg - arc.start_deg
        if sweep < 360:
            angle = np.degrees(np.arctan2(ys - arc.cy, xs - arc.cx))
            near &= np.mod(angle - arc.start_deg, 360.0) <= sweep
        image[near] = INK
    return image


def _pixel_centres(width: int, height: int) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    # Pixel (x, y) is the point (x, y): the convention of the grid lines above.
    ys, xs = np.mgrid[0:height, 0:width]
    return ys.astype(np.float64), xs.astype(np.float64)


def textured_image(width: int, height: int, *, seed: int = 0) -> ImageArray:
    """A gridless texture: smooth sand-coloured noise that repeats at no cell size."""
    rng = np.random.default_rng(seed)
    noise = cv2.GaussianBlur(rng.standard_normal((height, width)), (0, 0), sigmaX=2.0)
    noise = (noise - noise.mean()) / noise.std()
    tone = np.array([175.0, 150.0, 110.0])
    image = tone + 28.0 * noise[:, :, np.newaxis] * np.array([1.0, 0.95, 0.85])
    return np.clip(np.rint(image), 0, 255).astype(np.uint8)


def encode_png(image: ImageArray) -> bytes:
    """PNG bytes with fixed encoder settings, so the same image gives the same bytes."""
    buffer = io.BytesIO()
    Image.fromarray(image, "RGB").save(buffer, format="PNG", compress_level=6, optimize=False)
    return buffer.getvalue()


def stack(images: Sequence[ImageArray]) -> ImageArray:
    """Draw each image's ink over the first, for combining a grid with lines or arcs."""
    result = images[0].copy()
    for image in images[1:]:
        mask = np.all(image == INK, axis=2)
        result[mask] = INK
    return result
