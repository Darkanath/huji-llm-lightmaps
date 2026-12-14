"""A picture as a model of the team is shown it (orchestrated trace; research R8).

Every picture a model of the team is given, handed over or asked for, has the whole map's
cell numbers in a margin along its edges. ``numbered`` adds them to a picture the toolbox
stored, from the region the tool reported it drew.

**A picture beyond the toolbox's largest.** The toolbox draws at the map's own size or larger,
never smaller, and refuses a picture beyond its largest (``[toolbox].max_output_image_px``).
Such a picture is asked for in parts: ``spans`` cuts each side into the fewest parts of one
size within the bound, neighbours sharing at least an overlap. ``joined`` puts the parts
together. Two neighbours show the same wherever both drew the same, which is everywhere but
at a label: the toolbox writes an item's identifier beside the middle of what a part shows of
the item, so an item that reaches beyond a part is labelled elsewhere in the next. The join
is the middle line of the overlap, and where the two differ across it the whole rectangle of
the difference is taken from one of them. Every pixel of the result is one a part drew for
that place of the map, no label is cut in two, and an item that reaches beyond a part may
carry a label on each side of a join. Parts that differ from the first shared line to the
last do not show one map and are not joined.
The cell numbers are added after joining (``joined_and_numbered``).
"""

import io
from collections.abc import Mapping, Sequence

from PIL import Image

from tracer.maps.images import CellRange, numbered_picture


def shown_range(region_px: object, cell_size_px: int) -> CellRange:
    """The range of cells a tool's picture shows, from the region the tool reported, in
    pixels of the map. ``ValueError`` when the tool reported none that can be read."""
    if not isinstance(region_px, Mapping):
        raise ValueError("the tool reported no region for its picture")
    numbers: list[float] = []
    for key in ("x_px", "y_px", "width_px", "height_px"):
        value: object = region_px.get(key)  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ValueError(f"the tool reported no {key} for its picture")
        numbers.append(value / cell_size_px)
    return CellRange(*numbers)


def cut_and_numbered(
    data: bytes, region_px: Mapping[str, int], cell_size_px: int, *, max_px: int
) -> bytes:
    """The part ``region_px`` of the stored map ``data``, reduced to ``max_px`` with the grid
    drawn and the whole map's cell numbers along its edges, as a PNG: a tile too large for
    the toolbox to cut, which enlarges and never reduces (research R8)."""
    left, top = region_px["x_px"], region_px["y_px"]
    box = (left, top, left + region_px["width_px"], top + region_px["height_px"])
    with Image.open(io.BytesIO(data)) as image:
        image.load()
        part = image.crop(box)
    picture = numbered_picture(part, shown_range(region_px, cell_size_px), grid=True, max_px=max_px)
    out = io.BytesIO()
    picture.save(out, format="PNG")
    return out.getvalue()


def numbered(
    data: bytes, region_px: object, cell_size_px: int, *, grid: bool, max_px: int
) -> bytes:
    """The stored picture ``data`` with the whole map's cell numbers along its edges, as a
    PNG. ``grid`` draws every line between cells over it, for a plain picture of the map;
    without it only ticks mark the lines, so that nothing drawn on the picture is hidden."""
    shown = shown_range(region_px, cell_size_px)
    with Image.open(io.BytesIO(data)) as image:
        image.load()
        picture = numbered_picture(image, shown, grid=grid, max_px=max_px)
    out = io.BytesIO()
    picture.save(out, format="PNG")
    return out.getvalue()


# --- a picture drawn in parts -----------------------------------------------------------------


class NotJoined(ValueError):
    """The parts of a picture cannot be put together."""


type PartPlace = tuple[int, int, int, int]
"""Where a part lies in the picture it is a part of: left, top, width and height, in pixels."""


def spans(length: int, *, largest: int, overlap: int) -> tuple[tuple[int, int], ...]:
    """One side of a picture cut into parts: the start and the size of each, in pixels.

    A side within ``largest`` is one part. A longer one is cut into the fewest parts of one
    size, at most ``largest``, each sharing at least ``overlap`` pixels with the next.
    ``NotJoined`` when ``largest`` leaves no room beside the overlap."""
    if length <= largest:
        return ((0, length),)
    room = largest - overlap
    if room < 1 or overlap < 1:
        raise NotJoined(f"parts of {largest} pixels cannot share {overlap} with the next")
    count = -(-(length - overlap) // room)
    size = -(-(length + (count - 1) * overlap) // count)
    return tuple((index * (length - size) // (count - 1), size) for index in range(count))


def _differing(first: Image.Image, second: Image.Image) -> list[tuple[int, int]]:
    """The stretches of rows on which two pictures of one size differ: for each, its first
    row and the row after its last."""
    width, height = first.size
    stride = width * 3
    one, other = first.tobytes(), second.tobytes()
    stretches: list[tuple[int, int]] = []
    start: int | None = None
    for row in range(height + 1):
        at = row * stride
        differs = row < height and one[at : at + stride] != other[at : at + stride]
        if differs and start is None:
            start = row
        elif not differs and start is not None:
            stretches.append((start, row))
            start = None
    return stretches


type _Box = tuple[int, int, int, int]
"""Left, top, right and bottom, the last two not included."""


def _blocks(first: Image.Image, second: Image.Image) -> list[_Box]:
    """Where two pictures of one size differ, as rectangles that hold every differing pixel:
    the pictures are cut along the rows and then the columns on which they are alike, again
    and again, until a rectangle cannot be cut further. Two labels that touch are one
    rectangle; a label has a border, so no row or column on which the pictures are alike
    runs through it."""
    width, height = first.size
    turn = Image.Transpose.TRANSPOSE
    found: list[_Box] = []
    for top, bottom in _differing(first, second):
        band = (0, top, width, bottom)
        one, other = first.crop(band), second.crop(band)
        for left, right in _differing(one.transpose(turn), other.transpose(turn)):
            if (left, top, right, bottom) == (0, 0, width, height):
                return [(0, 0, width, height)]
            within = (left, 0, right, bottom - top)
            for box in _blocks(one.crop(within), other.crop(within)):
                found.append((left + box[0], top + box[1], left + box[2], top + box[3]))
    return found


def _below(above: Image.Image, top: int, below: Image.Image, below_top: int) -> Image.Image:
    """``above``, whose first row is row ``top`` of the picture, with ``below`` joined under
    it, whose first row is ``below_top``. The two must share rows and be of one width.

    The join is the middle row of what they share: above it the result is ``above``, from
    it on ``below``. Where the two differ across that row, the whole rectangle of the
    difference is taken from one of them, so that nothing drawn there is cut in two: from
    ``above``, unless the rectangle reaches its last row, where a part may lack the few
    pixels of a line drawn just beyond it; then from ``below``."""
    width, height = above.size
    shared = top + height - below_top
    if below.size[0] != width or not 0 < shared <= min(height, below.size[1]):
        raise NotJoined("two neighbouring parts do not overlap")
    offset = below_top - top
    blocks = _blocks(above.crop((0, offset, width, height)), below.crop((0, 0, width, shared)))
    if any(first == 0 and last == shared for _, first, _, last in blocks):
        raise NotJoined("two neighbouring parts differ all the way down what both show")
    cut = shared // 2
    made = Image.new("RGB", (width, offset + below.size[1]))
    made.paste(above.crop((0, 0, width, offset + cut)), (0, 0))
    made.paste(below.crop((0, cut, width, below.size[1])), (0, offset + cut))
    for left, first, right, last in blocks:
        if not first < cut < last:
            continue
        if last == shared:
            made.paste(below.crop((left, first, right, cut)), (left, offset + first))
        else:
            across = (left, offset + cut, right, offset + last)
            made.paste(above.crop(across), across[:2])
    return made


def _in_a_line(parts: Sequence[tuple[int, Image.Image]], length: int) -> Image.Image:
    """Parts one under the other, each with its first row, joined from row 0 to ``length``."""
    ordered = sorted(parts, key=lambda part: part[0])
    top, made = ordered[0]
    if top != 0:
        raise NotJoined("no part starts at the picture's edge")
    for below_top, below in ordered[1:]:
        made = _below(made, 0, below, below_top)
    if made.size[1] != length:
        raise NotJoined("the parts do not reach the picture's far edge")
    return made


def joined(parts: Sequence[tuple[PartPlace, bytes]], size: tuple[int, int]) -> Image.Image:
    """The picture of ``size`` that the parts make up: each a stored picture with where it
    lies. The parts are rows of one height, each row reaching across the picture, as
    ``spans`` of both sides give them; their order does not matter.

    ``NotJoined`` when a part is no picture or not of the size of its place, when the parts
    do not cover the picture, or when two neighbours differ all the way across what both show."""
    rows: dict[tuple[int, int], list[tuple[int, Image.Image]]] = {}
    for (left, top, width, height), data in parts:
        try:
            with Image.open(io.BytesIO(data)) as image:
                picture = image.convert("RGB")
        except OSError as error:
            raise NotJoined("a part is not a picture") from error
        if picture.size != (width, height):
            raise NotJoined(
                f"a part of {width} by {height} pixels came as {picture.size[0]} by "
                f"{picture.size[1]}"
            )
        # A row is joined as a column is: turned so that its parts lie one under the other.
        turned = picture.transpose(Image.Transpose.TRANSPOSE)
        rows.setdefault((top, height), []).append((left, turned))
    if not rows or len({top for top, _ in rows}) != len(rows):
        raise NotJoined("the parts are not rows of one height")
    bands = [
        (top, _in_a_line(row, size[0]).transpose(Image.Transpose.TRANSPOSE))
        for (top, _), row in rows.items()
    ]
    return _in_a_line(bands, size[1])


def joined_and_numbered(
    parts: Sequence[tuple[PartPlace, bytes]],
    region_px: Mapping[str, int],
    cell_size_px: int,
    *,
    max_px: int,
) -> bytes:
    """The parts of a picture of ``region_px`` of the map, joined, then given the whole map's
    cell numbers along the edges and reduced to ``max_px``, as a PNG. ``NotJoined`` as
    ``joined``. Each part's place is counted from the region's corner."""
    whole = joined(parts, (region_px["width_px"], region_px["height_px"]))
    picture = numbered_picture(
        whole, shown_range(region_px, cell_size_px), grid=False, max_px=max_px
    )
    out = io.BytesIO()
    picture.save(out, format="PNG")
    return out.getvalue()
