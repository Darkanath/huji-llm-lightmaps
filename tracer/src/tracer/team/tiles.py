"""A tile of the map (orchestrated trace; its data-model.md section 2; research R8, R11).

A tile is derived from the confirmed grid and the settings, never stored by the user. An
unsegmented trace has one tile, the whole map (``whole_map``). ``cut`` cuts a map into
several by the rule of research R11.
"""

from dataclasses import dataclass

from tracer.fixed import LARGEST_ENLARGEMENT, VIEW_MARGIN_PX
from tracer.team.checks import Bounds


@dataclass(frozen=True, slots=True)
class Tile:
    """A rectangle of whole cells of the map, and how much its picture is enlarged."""

    number: int
    """Its place in the order, from 1."""
    x: int
    y: int
    width: int
    height: int
    scale: float
    """From 1 to the largest enlargement (research R8)."""

    @property
    def bounds(self) -> Bounds:
        """The tile's rectangle in cells of the whole map; its edges are inside it."""
        return Bounds(self.x, self.y, self.width, self.height)


def enlargement(width: int, height: int, cell_size_px: int, max_px: int) -> float:
    """How much a tile of this size in cells is enlarged for a model (research R8): so that
    its longer side fills a picture of ``max_px`` between the numbered margins, at most the
    largest enlargement and at least 1. A tile larger than that is cut at 1 and reduced by
    the backend."""
    longer = max(width, height) * cell_size_px
    room = max_px - 2 * VIEW_MARGIN_PX
    return max(1.0, min(float(LARGEST_ENLARGEMENT), room / longer))


def whole_map(columns: int, rows: int, cell_size_px: int, max_px: int) -> Tile:
    """The one tile of an unsegmented trace."""
    return Tile(1, 0, 0, columns, rows, enlargement(columns, rows, cell_size_px, max_px))


def starts(length: int, *, size: int, overlap: int) -> tuple[int, ...]:
    """Where the tiles start along one direction of a map ``length`` cells long, for tiles
    of ``size`` cells that share at least ``overlap`` with their neighbours (research R11).

    One tile when the map is no longer than a tile. Otherwise the fewest tiles that cover
    it, ``n = ceil((length - overlap) / (size - overlap))``, the ``i``-th starting at
    ``i * (length - size) / (n - 1)`` rounded to the nearest cell, a half going to the
    higher one: the first starts at 0, the last ends at the map's edge, and neighbours
    overlap by at least ``overlap``, because two starts are at most ``size - overlap`` apart.

    ``ValueError`` for a tile of no cell, an overlap below 0 or not below the tile's size,
    and a map of no cell: the settings are refused at start (``tracer.config``)."""
    if size < 1 or overlap < 0 or overlap >= size:
        raise ValueError(f"tiles of {size} cells cannot overlap by {overlap}")
    if length < 1:
        raise ValueError("a map is at least one cell long")
    if length <= size:
        return (0,)
    count = -(-(length - overlap) // (size - overlap))
    gaps = count - 1
    # Whole numbers only: (2 * i * span + gaps) // (2 * gaps) is i * span / gaps, rounded.
    span = length - size
    return tuple((2 * index * span + gaps) // (2 * gaps) for index in range(count))


def cut(
    columns: int, rows: int, *, size: int, overlap: int, cell_size_px: int, max_px: int
) -> tuple[Tile, ...]:
    """The tiles of a map of ``columns`` by ``rows`` cells (research R11; spec SC-006):
    numbered row by row from the top, each row from the left. A direction in which the map
    is no longer than a tile is not cut, and the tiles are as long as the map there. A map
    no larger than one tile is one tile, the whole map."""
    across = starts(columns, size=size, overlap=overlap)
    down = starts(rows, size=size, overlap=overlap)
    width, height = min(size, columns), min(size, rows)
    scale = enlargement(width, height, cell_size_px, max_px)
    return tuple(
        Tile(row * len(across) + column + 1, x, y, width, height, scale)
        for row, y in enumerate(down)
        for column, x in enumerate(across)
    )
