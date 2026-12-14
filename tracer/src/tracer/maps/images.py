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

Task T010 adds ``numbered_view``: the first view the model is given, the whole working image
reduced to fit with the confirmed grid and the numbers of its lines in a margin (research R8,
model-actions.md "Reading coordinates off a picture"). A line is on the boundary between cells,
numbered from 0, and the line at ``columns`` (or ``rows``) is numbered when it is on a step.
"""

import io
import math
import warnings
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Literal

from PIL import Image, ImageDraw, ImageFont, JpegImagePlugin

from tracer.config import AcceptedFormat
from tracer.fixed import (
    GRID_LINE_WIDTH_PX,
    GRID_NUMBERED_LINE_WIDTH_PX,
    NUMBER_LEAST_SIZE_PX,
    NUMBER_SIZE_PX,
    NUMBER_STEPS,
    VIEW_BACKGROUND,
    VIEW_LABEL_GAP_PX,
    VIEW_LINE_DARK,
    VIEW_LINE_LIGHT,
    VIEW_MARGIN_PX,
    VIEW_NUMBER_COLOUR,
    VIEW_ORIENTATION_CELL_PX,
)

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


@dataclass(frozen=True, slots=True)
class NumberedView:
    """The first view of the map: the picture and the sentence that goes with it."""

    image: Image.Image
    """The whole picture, margins included, within ``max_px`` on both sides."""
    text: str
    orientation_only: bool
    """True when the cells are drawn too small to tell apart (or numbers cannot all be kept
    apart even at every 10th line): positions are to be read from closer views."""
    step: int
    """Every ``step``-th line is numbered, counted from line 0."""


def _choose_step_and_size(
    columns: int, rows: int, cell_w: float, cell_h: float, margin_px: int
) -> tuple[int, int, bool]:
    """The smallest step for which neighbouring numbers keep apart, the numbers shrinking
    toward their least size before the step grows. The third value is False when even every
    10th line at the least size does not fit (then step and size are the largest and least)."""
    for step in NUMBER_STEPS:
        for size in range(NUMBER_SIZE_PX, NUMBER_LEAST_SIZE_PX - 1, -1):
            font = ImageFont.load_default(size)
            widest = font.getbbox("0" * len(str(columns)))[2]
            tall = font.getbbox("0")[3] - font.getbbox("0")[1]
            fits = (
                step * cell_w >= widest + VIEW_LABEL_GAP_PX
                and step * cell_h >= tall + VIEW_LABEL_GAP_PX
                and font.getbbox("0" * len(str(rows)))[2] + 2 * VIEW_LABEL_GAP_PX <= margin_px
            )
            if fits:
                return step, size, True
    return NUMBER_STEPS[-1], NUMBER_LEAST_SIZE_PX, False


def _line(
    draw: ImageDraw.ImageDraw,
    colour: tuple[int, int, int, int],
    vertical: bool,
    at: int,
    low: int,
    high: int,
    width: int,
    start: int,
    end: int,
) -> None:
    """A grid line ``width`` thick centred on ``at``, kept inside the map (``start``..``end``)."""
    first = min(max(at - width // 2, start), max(start, end - width + 1))
    if vertical:
        draw.rectangle((first, low, first + width - 1, high), fill=colour)
    else:
        draw.rectangle((low, first, high, first + width - 1), fill=colour)


def numbered_view(
    working_image: Image.Image, columns: int, rows: int, cell_size_px: int, max_px: int
) -> NumberedView:
    """The numbered view of the whole working image (research R8).

    The image is reduced (never enlarged) so that the picture, a margin of ``VIEW_MARGIN_PX`` on
    all four edges included, is at most ``max_px`` on each side; the grid is drawn on every
    boundary between cells and numbers from 0 stand at the lines along all four edges. The
    argument is not changed and nothing is stored. ``ValueError`` when ``columns``, ``rows`` or
    ``cell_size_px`` is below 1, when the image is not ``columns * cell_size_px`` by
    ``rows * cell_size_px``, or when ``max_px`` leaves no room for the map inside the margins.
    """
    if columns < 1 or rows < 1 or cell_size_px < 1:
        raise ValueError("columns, rows and cell_size_px must be at least 1")
    if working_image.size != (columns * cell_size_px, rows * cell_size_px):
        raise ValueError("the image size is not columns * cell_size_px by rows * cell_size_px")
    margin = VIEW_MARGIN_PX
    room = max_px - 2 * margin
    if room < 1:
        raise ValueError("max_px leaves no room for the map inside the margins")
    reduced = reduce_for_model(working_image.convert("RGB"), room)
    map_w, map_h = reduced.size
    cell_w, cell_h = map_w / columns, map_h / rows
    step, size, kept_apart = _choose_step_and_size(columns, rows, cell_w, cell_h, margin)
    orientation_only = not kept_apart or min(cell_w, cell_h) < VIEW_ORIENTATION_CELL_PX

    overlay = Image.new("RGBA", reduced.size, (0, 0, 0, 0))
    lines = ImageDraw.Draw(overlay)
    for count, length, cell, vertical in (
        (columns, map_h, cell_w, True),
        (rows, map_w, cell_h, False),
    ):
        extent = map_w if vertical else map_h
        for i in range(count + 1):
            numbered = i % step == 0
            skipping = step > 1
            colour = VIEW_LINE_DARK if numbered else VIEW_LINE_LIGHT
            width = GRID_NUMBERED_LINE_WIDTH_PX if numbered and skipping else GRID_LINE_WIDTH_PX
            _line(lines, colour, vertical, round(i * cell), 0, length - 1, width, 0, extent - 1)
    drawn = Image.alpha_composite(reduced.convert("RGBA"), overlay).convert("RGB")

    picture = Image.new("RGB", (map_w + 2 * margin, map_h + 2 * margin), VIEW_BACKGROUND)
    picture.paste(drawn, (margin, margin))
    draw = ImageDraw.Draw(picture)
    font = ImageFont.load_default(size)
    gap = VIEW_LABEL_GAP_PX
    for i in range(0, columns + 1, step):
        x = margin + round(i * cell_w)
        for y, anchor in ((margin - gap, "md"), (margin + map_h + gap, "mt")):
            draw.text((x, y), str(i), fill=VIEW_NUMBER_COLOUR, font=font, anchor=anchor)
    for i in range(0, rows + 1, step):
        y = margin + round(i * cell_h)
        for x, anchor in ((margin - gap, "rm"), (margin + map_w + gap, "lm")):
            draw.text((x, y), str(i), fill=VIEW_NUMBER_COLOUR, font=font, anchor=anchor)

    text = (
        f"The map is {columns} columns by {rows} rows. "
        "Lines are numbered from 0 at the top-left corner."
    )
    if orientation_only:
        text += (
            " This view is for orientation only: the cells are drawn too small to tell apart,"
            " so positions should be read from closer views."
        )
    return NumberedView(image=picture, text=text, orientation_only=orientation_only, step=step)


@dataclass(frozen=True, slots=True)
class CellRange:
    """The part of the map a picture shows, in cells of the whole map: from ``x``, ``y`` at
    its top-left corner, ``columns`` cells across and ``rows`` down. Any of them may be a
    fraction: a picture need not start or end on a line."""

    x: float
    y: float
    columns: float
    rows: float


def numbered_picture(
    picture: Image.Image, shown: CellRange, *, grid: bool, max_px: int
) -> Image.Image:
    """``picture`` with the whole map's cell numbers in a margin along its four edges
    (orchestrated trace, research R8): what every picture a model of the team is given
    looks like, whatever part of the map it shows.

    A line between cells is numbered as in the whole map, so a tile that starts at column 9
    is numbered from 9; a line the picture does not show gets no number. With ``grid`` every
    line between cells is drawn over the picture, as on the first view of the map; without
    it the picture is left as it is and a tick in the margin marks each numbered line, so
    that no line hides geometry drawn on it. The picture is reduced (never enlarged) so that
    the result is at most ``max_px`` on each side. The argument is not changed.

    ``ValueError`` when the range holds no cell or starts before the map's corner, or when
    ``max_px`` leaves no room for the picture inside the margins.
    """
    if shown.columns <= 0 or shown.rows <= 0 or shown.x < 0 or shown.y < 0:
        raise ValueError(f"not a range of cells of the map: {shown}")
    margin = VIEW_MARGIN_PX
    room = max_px - 2 * margin
    if room < 1:
        raise ValueError("max_px leaves no room for the picture inside the margins")
    reduced = reduce_for_model(picture.convert("RGB"), room)
    width, height = reduced.size
    cell_w, cell_h = width / shown.columns, height / shown.rows
    last_column, last_row = shown.x + shown.columns, shown.y + shown.rows
    step, size, _ = _choose_step_and_size(
        math.floor(last_column), math.floor(last_row), cell_w, cell_h, margin
    )
    across = [(i, round((i - shown.x) * cell_w)) for i in _lines(shown.x, last_column)]
    down = [(i, round((i - shown.y) * cell_h)) for i in _lines(shown.y, last_row)]

    drawn = reduced
    if grid:
        overlay = Image.new("RGBA", reduced.size, (0, 0, 0, 0))
        lines = ImageDraw.Draw(overlay)
        for places, length, extent, vertical in (
            (across, height, width, True),
            (down, width, height, False),
        ):
            for i, at in places:
                numbered = i % step == 0
                colour = VIEW_LINE_DARK if numbered else VIEW_LINE_LIGHT
                thick = GRID_NUMBERED_LINE_WIDTH_PX if numbered and step > 1 else GRID_LINE_WIDTH_PX
                _line(lines, colour, vertical, at, 0, length - 1, thick, 0, extent - 1)
        drawn = Image.alpha_composite(reduced.convert("RGBA"), overlay).convert("RGB")

    result = Image.new("RGB", (width + 2 * margin, height + 2 * margin), VIEW_BACKGROUND)
    result.paste(drawn, (margin, margin))
    draw = ImageDraw.Draw(result)
    font = ImageFont.load_default(size)
    gap = VIEW_LABEL_GAP_PX
    tick = VIEW_LINE_DARK[:3]
    for i, at in across:
        if i % step:
            continue
        x = margin + at
        for y, anchor in ((margin - gap, "md"), (margin + height + gap, "mt")):
            draw.text((x, y), str(i), fill=VIEW_NUMBER_COLOUR, font=font, anchor=anchor)
        if not grid:
            draw.line((x, margin - gap, x, margin - 1), fill=tick)
            draw.line((x, margin + height, x, margin + height + gap - 1), fill=tick)
    for i, at in down:
        if i % step:
            continue
        y = margin + at
        for x, anchor in ((margin - gap, "rm"), (margin + width + gap, "lm")):
            draw.text((x, y), str(i), fill=VIEW_NUMBER_COLOUR, font=font, anchor=anchor)
        if not grid:
            draw.line((margin - gap, y, margin - 1, y), fill=tick)
            draw.line((margin + width, y, margin + width + gap - 1, y), fill=tick)
    return result


def _lines(first: float, last: float) -> range:
    """The whole-numbered lines from ``first`` to ``last``, both included when on a line."""
    return range(math.ceil(first), math.floor(last) + 1)
