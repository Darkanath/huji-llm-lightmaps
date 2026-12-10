"""Image tools' pure functions: crop, grid overlay, geometry overlay.

Images are ``uint8`` arrays of shape ``(height, width, channels)``, RGB or RGBA. Nothing here
reads or writes a file: the tool modules load bytes from the store and save the result.

Every returned image shows a region of the map at a scale. Output pixel ``(u, v)`` shows map
pixel ``(floor(region.x_px + u / scale), floor(region.y_px + v / scale))`` (data-model.md
"Results and errors"): enlargement repeats map pixels, so a crop at scale 1 is exactly the
region. Overlays draw in output pixels, so their lines stay thin at any scale.
"""

import io
import math
from dataclasses import dataclass
from typing import Final

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageDraw, ImageFont

from toolbox import config
from toolbox.core import coords
from toolbox.core.errors import DuplicateId, OutputTooLarge, RegionOutOfBounds
from toolbox.models import GeometrySet, Grid, GridPoint, OverlayLegend, PixelRect

type ImageArray = NDArray[np.uint8]

# Guards floor() against u / scale landing a hair below a whole number.
_EPSILON: Final = 1e-9
_PNG_COMPRESS_LEVEL: Final = 1


# ---------------------------------------------------------------------- encode, decode


def decode(data: bytes) -> ImageArray:
    """Decode image bytes to RGB, or RGBA when the image has transparency."""
    with Image.open(io.BytesIO(data)) as image:
        return to_array(image)


def to_array(image: Image.Image) -> ImageArray:
    """A decoded image as RGB, or RGBA when it has transparency: what ``decode`` returns."""
    has_alpha = image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info
    converted = image.convert("RGBA" if has_alpha else "RGB")
    return np.asarray(converted, dtype=np.uint8).copy()


def encode_png(image: ImageArray) -> bytes:
    """PNG bytes with fixed encoder settings and no metadata: the same array always gives
    the same bytes, and so the same image identifier (research.md R10)."""
    mode = "RGBA" if image.shape[2] == 4 else "RGB"
    buffer = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(image), mode).save(
        buffer, format="PNG", compress_level=_PNG_COMPRESS_LEVEL, optimize=False
    )
    return buffer.getvalue()


# ------------------------------------------------------------------- region and scale


def full_region(image: ImageArray) -> PixelRect:
    height, width = image.shape[:2]
    return PixelRect(x_px=0, y_px=0, width_px=width, height_px=height)


def check_region(region: PixelRect, image: ImageArray) -> None:
    """Raise ``region_out_of_bounds`` unless the region lies wholly inside the image."""
    height, width = image.shape[:2]
    right = region.x_px + region.width_px
    bottom = region.y_px + region.height_px
    if right > width or bottom > height:
        raise RegionOutOfBounds(
            f"the region runs from ({_n(region.x_px)}, {_n(region.y_px)}) to "
            f"({_n(right)}, {_n(bottom)}), beyond the image, which is {width} by {height} pixels",
            field="region",
            accepted=f"a region with x_px + width_px at most {width} and "
            f"y_px + height_px at most {height}",
        )


def output_size(region: PixelRect, scale: float) -> tuple[int, int]:
    """Width and height of the returned image; ``output_too_large`` above the limit."""
    width = math.ceil(region.width_px * scale - _EPSILON)
    height = math.ceil(region.height_px * scale - _EPSILON)
    limit = config.MAX_OUTPUT_IMAGE_PX
    if max(width, height) > limit:
        longer = max(region.width_px, region.height_px)
        largest = math.floor(limit / longer * 1000) / 1000
        if largest >= 1:
            accepted = f"scale at most {_n(min(largest, config.MAX_SCALE))} for this region"
        else:
            accepted = f"a region at most {limit} pixels on its longer side at scale 1"
        raise OutputTooLarge(
            f"the image would be {width} by {height} pixels, more than {limit} on its longer side",
            field="scale",
            accepted=accepted,
        )
    return width, height


def _n(value: float) -> str:
    """A number as text: whole numbers without a decimal point."""
    return str(int(value)) if float(value).is_integer() else str(value)


# ------------------------------------------------------------------------------- crop


def crop(image: ImageArray, region: PixelRect, scale: float) -> ImageArray:
    """The region of the map, enlarged by ``scale``. The input is never changed (FR-009)."""
    check_region(region, image)
    width, height = output_size(region, scale)
    image_height, image_width = image.shape[:2]
    columns = _source_indices(region.x_px, scale, width, image_width)
    rows = _source_indices(region.y_px, scale, height, image_height)
    return image[np.ix_(rows, columns)].copy()


def _source_indices(start: float, scale: float, count: int, limit: int) -> NDArray[np.intp]:
    positions = start + np.arange(count, dtype=np.float64) / scale
    return np.clip(np.floor(positions + _EPSILON), 0, limit - 1).astype(np.intp)


def to_rgb(image: ImageArray) -> ImageArray:
    """RGB, with any transparency composited over white. Overlays draw on RGB."""
    if image.shape[2] == 3:
        return image
    rgb = image[:, :, :3].astype(np.uint32)
    alpha = image[:, :, 3:4].astype(np.uint32)
    return ((rgb * alpha + 255 * (255 - alpha) + 127) // 255).astype(np.uint8)


def _output_position(position: float, start: float, scale: float) -> float:
    """Where a map position appears in the output: the centre of the block of output
    pixels that shows that map pixel."""
    return (position - start) * scale + (scale - 1) / 2


def _nearest_pixel(value: float) -> int:
    """The nearest whole pixel, halves rounding up."""
    return math.floor(value + 0.5)


# ----------------------------------------------------------------------- grid overlay

GRID_LINE_LIGHT: Final = (255, 255, 0)
"""Centre of every grid line: bright, for dark maps."""
GRID_LINE_DARK: Final = (0, 0, 0)
"""Edge on each side of every grid line: dark, for light maps."""


@dataclass(frozen=True)
class GridOverlay:
    image: ImageArray
    lines_drawn: int


def overlay_grid(image: ImageArray, grid: Grid, region: PixelRect, scale: float) -> GridOverlay:
    """The region with the grid's lines drawn over it (FR-015, FR-018).

    Lines lie at ``origin + n x cell_size_px`` on each axis, whatever intersection the origin
    names and whatever the grid's source (FR-051). Each is one bright pixel wide with a dark
    pixel on each side, so it shows on light and dark maps alike.
    """
    out = crop(to_rgb(image), region, scale)
    height, width = out.shape[:2]
    size = grid.cell_size_px
    columns = _line_pixels(region.x_px, region.width_px, scale, size, grid.origin_px.x_px, width)
    rows = _line_pixels(region.y_px, region.height_px, scale, size, grid.origin_px.y_px, height)
    for u in columns:
        out[:, max(u - 1, 0) : u + 2] = GRID_LINE_DARK
    for v in rows:
        out[max(v - 1, 0) : v + 2, :] = GRID_LINE_DARK
    for u in columns:
        out[:, u] = GRID_LINE_LIGHT
    for v in rows:
        out[v, :] = GRID_LINE_LIGHT
    return GridOverlay(out, len(columns) + len(rows))


def _line_pixels(
    start: float, length: float, scale: float, size: float, origin: float, count: int
) -> list[int]:
    """Output pixel of each grid line along one axis of the region, in order."""
    found: list[int] = []
    n = math.floor((start - origin) / size) - 2
    while (position := origin + n * size) < start + length + size:
        u = _nearest_pixel(_output_position(position, start, scale))
        if 0 <= u < count and (not found or found[-1] != u):
            found.append(u)
        n += 1
    return found


# ------------------------------------------------------------------- geometry overlay

# Okabe-Ito colours: distinct for viewers with any common colour-vision deficiency.
WALL_COLOUR: Final = (0x00, 0x72, 0xB2)
"""Blue."""
DOOR_COLOUR: Final = (0xE6, 0x9F, 0x00)
"""Orange."""
LIGHT_COLOUR: Final = (0xCC, 0x79, 0xA7)
"""Reddish purple."""
OUTLINE_COLOUR: Final = (0, 0, 0)
LEGEND: Final = OverlayLegend(
    walls="#{:02x}{:02x}{:02x}".format(*WALL_COLOUR),
    doors="#{:02x}{:02x}{:02x}".format(*DOOR_COLOUR),
    lights="#{:02x}{:02x}{:02x}".format(*LIGHT_COLOUR),
)

# Widths in output pixels. Doors are wider than walls, so the two differ in more than colour.
_WALL_WIDTH: Final = 3
_DOOR_WIDTH: Final = 5
_LIGHT_RADIUS: Final = 5
_LABEL_GAP: Final = 6
_LABEL_PADDING: Final = 2
# A bitmap font: not antialiased, so labels are the same pixels on every run.
_FONT: Final = ImageFont.load_default_imagefont()
_LINE_HEIGHT: Final = _FONT.getbbox("Ag|")[3]


@dataclass(frozen=True)
class Label:
    """Where one item's identifier was drawn, in output pixels."""

    item_id: str
    left: int
    top: int
    width_px: int
    height_px: int


@dataclass(frozen=True)
class GeometryOverlay:
    image: ImageArray
    drawn_ids: list[str]
    """Items inside the region, by identifier."""
    labels: list[Label]
    """One per drawn item, in the same order."""


def render_label(text: str) -> ImageArray:
    """An identifier as drawn on an overlay: black text on white, with a black border."""
    width = _FONT.getbbox(text)[2] if text else 0
    label = Image.new(
        "RGB",
        (width + 2 * _LABEL_PADDING + 2, _LINE_HEIGHT + 2 * _LABEL_PADDING + 2),
        (255, 255, 255),
    )
    draw = ImageDraw.Draw(label)
    draw.rectangle((0, 0, label.width - 1, label.height - 1), outline=OUTLINE_COLOUR)
    draw.text((1 + _LABEL_PADDING, 1 + _LABEL_PADDING), text, fill=(0, 0, 0), font=_FONT)
    return np.asarray(label, dtype=np.uint8).copy()


type _Point = tuple[float, float]


def overlay_geometry(
    image: ImageArray, grid: Grid, geometry: GeometrySet, region: PixelRect, scale: float
) -> GeometryOverlay:
    """The region with every wall, door and light inside it drawn and labelled.

    Each kind has its own colour (``LEGEND``). Every item with any part inside the region is
    drawn, and its identifier is drawn beside it exactly as supplied (FR-016, FR-017). Items
    are drawn in identifier order, walls and doors under lights, labels on top.
    """
    _require_unique_ids(geometry)
    out = crop(to_rgb(image), region, scale)
    height, width = out.shape[:2]

    def to_output(point_px: _Point) -> _Point:
        return (
            _output_position(point_px[0], region.x_px, scale),
            _output_position(point_px[1], region.y_px, scale),
        )

    def px(point: GridPoint) -> _Point:
        return coords.cells_to_px((point.x, point.y), grid)

    segments: list[tuple[str, str, _Point, _Point]] = []  # kind, id, a, b in output pixels
    anchors: dict[str, tuple[_Point, _Point | None]] = {}  # id: anchor, direction
    for kind, items in (("wall", geometry.walls), ("door", geometry.doors)):
        for item in sorted(items, key=lambda item: item.id):
            a, b = px(item.a), px(item.b)
            visible = _clip(a, b, region)
            if visible is None:
                continue
            out_a, out_b = to_output(a), to_output(b)
            segments.append((kind, item.id, out_a, out_b))
            middle = to_output(
                ((visible[0][0] + visible[1][0]) / 2, (visible[0][1] + visible[1][1]) / 2)
            )
            anchors[item.id] = (middle, (out_b[0] - out_a[0], out_b[1] - out_a[1]))
    lights: list[_Point] = []
    for light in sorted(geometry.lights, key=lambda item: item.id):
        position = px(light.position)
        if _inside(position, region):
            lights.append(to_output(position))
            anchors[light.id] = (to_output(position), None)

    canvas = Image.fromarray(out, "RGB")
    draw = ImageDraw.Draw(canvas)
    widths = {"wall": _WALL_WIDTH, "door": _DOOR_WIDTH}
    colours = {"wall": WALL_COLOUR, "door": DOOR_COLOUR}
    for kind, _, a, b in segments:
        draw.line([_pixel(a), _pixel(b)], fill=OUTLINE_COLOUR, width=widths[kind] + 2)
    for kind, _, a, b in segments:
        draw.line([_pixel(a), _pixel(b)], fill=colours[kind], width=widths[kind])
    for centre in lights:
        x, y = _pixel(centre)
        r = _LIGHT_RADIUS
        draw.ellipse((x - r, y - r, x + r, y + r), fill=LIGHT_COLOUR, outline=OUTLINE_COLOUR)
    result = np.asarray(canvas, dtype=np.uint8).copy()

    drawn_ids = sorted(anchors)
    labels: list[Label] = []
    for item_id in drawn_ids:
        text = render_label(item_id)
        anchor, direction = anchors[item_id]
        left, top = _label_position(anchor, direction, text.shape[1], text.shape[0], width, height)
        visible_h = min(text.shape[0], height - top)
        visible_w = min(text.shape[1], width - left)
        result[top : top + visible_h, left : left + visible_w] = text[:visible_h, :visible_w]
        labels.append(Label(item_id, left, top, text.shape[1], text.shape[0]))
    return GeometryOverlay(result, drawn_ids, labels)


def _require_unique_ids(geometry: GeometrySet) -> None:
    seen: set[str] = set()
    for item in (*geometry.walls, *geometry.doors, *geometry.lights):
        if item.id in seen:
            raise DuplicateId(
                f"identifier '{item.id}' is used by more than one wall, door or light",
                field="geometry",
                accepted="identifiers unique across walls, doors and lights",
            )
        seen.add(item.id)


def _pixel(point: _Point) -> tuple[int, int]:
    return _nearest_pixel(point[0]), _nearest_pixel(point[1])


def _inside(point: _Point, region: PixelRect) -> bool:
    return (
        region.x_px <= point[0] <= region.x_px + region.width_px
        and region.y_px <= point[1] <= region.y_px + region.height_px
    )


def _clip(a: _Point, b: _Point, region: PixelRect) -> tuple[_Point, _Point] | None:
    """The part of segment ab inside the closed region (Liang-Barsky), or None."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    low, high = 0.0, 1.0
    for p, q in (
        (-dx, a[0] - region.x_px),
        (dx, region.x_px + region.width_px - a[0]),
        (-dy, a[1] - region.y_px),
        (dy, region.y_px + region.height_px - a[1]),
    ):
        if p == 0:
            if q < 0:
                return None
            continue
        t = q / p
        if p < 0:
            low = max(low, t)
        else:
            high = min(high, t)
        if low > high:
            return None
    return (a[0] + low * dx, a[1] + low * dy), (a[0] + high * dx, a[1] + high * dy)


def _label_position(
    anchor: _Point,
    direction: _Point | None,
    label_width: int,
    label_height: int,
    image_width: int,
    image_height: int,
) -> tuple[int, int]:
    """Top-left of a label beside its item, kept inside the image.

    A segment's label goes beside its middle, on the side its normal points (upward, or right
    for a vertical segment), clear of the line. A light's label goes to the right of it.
    """
    if direction is None or (direction[0] == 0 and direction[1] == 0):
        offset = _LIGHT_RADIUS + _LABEL_GAP + label_width / 2
        centre = (anchor[0] + offset, anchor[1])
    else:
        length = math.hypot(*direction)
        nx, ny = -direction[1] / length, direction[0] / length
        if ny > 0 or (ny == 0 and nx < 0):
            nx, ny = -nx, -ny
        reach = _LABEL_GAP + _DOOR_WIDTH / 2 + (abs(nx) * label_width + abs(ny) * label_height) / 2
        centre = (anchor[0] + nx * reach, anchor[1] + ny * reach)
    left = _nearest_pixel(centre[0] - label_width / 2)
    top = _nearest_pixel(centre[1] - label_height / 2)
    left = max(0, min(left, image_width - label_width))
    top = max(0, min(top, image_height - label_height))
    return left, top
