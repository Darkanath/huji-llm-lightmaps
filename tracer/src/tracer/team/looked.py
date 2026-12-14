"""What an ending skipped, measured (orchestrated trace, task T037a; spec FR-019a; the
team's actions contract, "An ending that skipped something").

Pure measuring: nothing here reads the map's store, sends an event or changes an item. The
conversation asks, when its model ends its turn for the first time, and tells the model what
these functions found.

- **Looked closely.** ``pixels_per_cell`` measures a picture as a model receives it.
  ``cells_touched`` gives the cells an item holds or touches, ``not_seen`` those of them no
  close picture showed, and ``areas`` puts them into rectangles no larger than one close
  picture shows (``close_scale``, ``close_side``), those with the most items first.
- **Ends that nearly meet.** ``near_misses`` gives the ends of a role's own walls that lie
  close to another wall without touching it.
- **Ends left open at a seam.** ``unconnected_ends`` gives the ends of earlier tiles' walls
  inside a tile that have nothing connected to them (spec FR-019).
- **Doubles.** ``doubles`` gives the walls, and the portals, that overlap along their
  length, and the portals that lie along a wall, which was then not opened there.

Positions are in cells of the whole map. A cell is named by its column and its row.
"""

import math
import struct
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from tracer.fixed import VIEW_MARGIN_PX
from tracer.maps.images import CellRange
from tracer.team.checks import Bounds

type Cell = tuple[int, int]
"""A cell of the map: its column and its row, from 0."""
type Point = tuple[float, float]
type Line = tuple[str, Point, Point]
"""A wall or a portal: its identifier and its two ends."""

_PNG: bytes = b"\x89PNG\r\n\x1a\n"


# --- how closely a picture shows its cells ----------------------------------------------------


def pixels_per_cell(png: bytes, shown: CellRange) -> float:
    """How many pixels a cell has on a numbered picture (``tracer.maps.images
    .numbered_picture``) that shows ``shown``: the picture between its margins, divided by
    the cells it shows, in the coarser of the two directions. ``ValueError`` when the data
    is no PNG or the range holds no cell."""
    if len(png) < 24 or png[:8] != _PNG or png[12:16] != b"IHDR":
        raise ValueError("not a PNG picture")
    if shown.columns <= 0 or shown.rows <= 0:
        raise ValueError(f"not a range of cells of the map: {shown}")
    width, height = struct.unpack(">II", png[16:24])
    inside = 2 * VIEW_MARGIN_PX
    return min((width - inside) / shown.columns, (height - inside) / shown.rows)


# --- the cells an item holds or touches -------------------------------------------------------


def _beside(low: float, high: float) -> range:
    """The cells along one direction whose closed side meets the stretch from ``low`` to
    ``high``: a value on a line belongs to the cells on both sides of it."""
    return range(math.ceil(low) - 1, math.floor(high) + 1)


def cells_touched(points: Sequence[Point]) -> set[Cell]:
    """The cells an item holds or touches: of a light source, the cell of its position; of a
    wall or a portal, every cell its line passes through. A point or a line on a line of the
    grid touches the cells on both sides, and one through a corner touches all four."""
    if len(points) == 1:
        ((x, y),) = points
        return {(column, row) for column in _beside(x, x) for row in _beside(y, y)}
    (ax, ay), (bx, by) = points
    if ax > bx:
        ax, ay, bx, by = bx, by, ax, ay
    cells: set[Cell] = set()
    for column in _beside(ax, bx):
        # The part of the line inside this column, edges included.
        left, right = max(ax, float(column)), min(bx, float(column + 1))
        if bx == ax:
            low, high = min(ay, by), max(ay, by)
        else:
            at_left = ay + (left - ax) * (by - ay) / (bx - ax)
            at_right = ay + (right - ax) * (by - ay) / (bx - ax)
            low, high = min(at_left, at_right), max(at_left, at_right)
        cells.update((column, row) for row in _beside(low, high))
    return cells


# --- seen closely -----------------------------------------------------------------------------


def seen_closely(cell: Cell, looks: Sequence[CellRange]) -> bool:
    """Whether one of the close pictures shows the middle of the cell."""
    x, y = cell[0] + 0.5, cell[1] + 0.5
    return any(
        look.x <= x <= look.x + look.columns and look.y <= y <= look.y + look.rows for look in looks
    )


def not_seen(
    items: Iterable[Sequence[Point]], looks: Sequence[CellRange], within: Bounds
) -> set[Cell]:
    """The cells inside ``within`` that hold or touch one of ``items`` and that none of the
    close pictures ``looks`` showed."""
    first_column, first_row = math.floor(within.x), math.floor(within.y)
    last_column = math.ceil(within.x + within.width) - 1
    last_row = math.ceil(within.y + within.height) - 1
    found: set[Cell] = set()
    for points in items:
        for cell in cells_touched(points):
            if (
                first_column <= cell[0] <= last_column
                and first_row <= cell[1] <= last_row
                and cell not in found
                and not seen_closely(cell, looks)
            ):
                found.add(cell)
    return found


# --- the areas, as a short list ---------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Area:
    """A rectangle of whole cells: from column ``x`` and row ``y``, so many across and down."""

    x: int
    y: int
    columns: int
    rows: int

    @property
    def text(self) -> str:
        """Its range as a picture's is stated: from its first edge to its last."""
        return f"columns {self.x} to {self.x + self.columns}, rows {self.y} to {self.y + self.rows}"


def close_scale(cell_size_px: float, closeness: float, *, largest: float) -> float:
    """The enlargement to ask for so that a picture shows its cells closely: the least at
    which a cell of ``cell_size_px`` has ``closeness`` pixels, rounded up to one decimal
    place, at least 1 and at most ``largest``."""
    return max(1.0, min(float(largest), math.ceil(closeness * 10 / cell_size_px) / 10))


def close_side(
    cell_size_px: float, scale: float, closeness: float, *, room_px: int, largest_px: int
) -> int:
    """How many cells, across or down, one picture at ``scale`` can show closely: those
    that fit ``room_px``, the largest picture a model is given between its margins, at
    ``closeness`` pixels each, and that fit the toolbox's largest picture, ``largest_px``,
    at the scale. At least one."""
    return max(1, min(int(room_px // closeness), int(largest_px // (cell_size_px * scale))))


def _bands(first: int, length: int, side: int) -> list[range]:
    """A stretch of ``length`` cells from ``first`` as the fewest stretches of at most
    ``side``, of one size or the earlier ones a cell longer."""
    count = -(-length // side)
    size, longer = divmod(length, count)
    bands: list[range] = []
    for index in range(count):
        width = size + (1 if index < longer else 0)
        bands.append(range(first, first + width))
        first += width
    return bands


def _around(cells: Iterable[Cell]) -> Area:
    columns, rows = zip(*cells, strict=True)
    return Area(min(columns), min(rows), max(columns) - min(columns) + 1, max(rows) - min(rows) + 1)


def areas(cells: set[Cell], items: Iterable[Sequence[Point]], *, side: int) -> list[Area]:
    """The cells as areas. Cells that touch one another, by a side or a corner, are one
    area, the rectangle around them. A rectangle more than ``side`` cells across or down,
    which is more than one close picture shows, is cut into the fewest of that size or
    less, each the rectangle around the cells it holds.

    Those that hold or touch the most of ``items`` come first, an item counting for an area
    by the cells of ``cells`` there; then from the top, then from the left."""
    left = set(cells)
    found: dict[Area, set[Cell]] = {}
    while left:
        group = [left.pop()]
        for column, row in group:  # Grows while it is walked.
            for beside in (
                (column + dx, row + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy
            ):
                if beside in left:
                    left.discard(beside)
                    group.append(beside)
        whole = _around(group)
        for columns in _bands(whole.x, whole.columns, side):
            for rows in _bands(whole.y, whole.rows, side):
                part = {cell for cell in group if cell[0] in columns and cell[1] in rows}
                if part:
                    found[_around(part)] = part
    touched = [cells_touched(points) for points in items]
    holds = {area: sum(1 for item in touched if item & part) for area, part in found.items()}
    return sorted(found, key=lambda area: (-holds[area], area.y, area.x))


# --- ends that nearly meet --------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class NearMiss:
    """An end of a wall that lies close to another wall without touching it."""

    wall: str
    end: Point
    near: str
    """The other wall, the nearest."""
    distance: float
    """In cells."""


def _distance(point: Point, a: Point, b: Point) -> float:
    """From a point to the nearest point of the line from ``a`` to ``b``."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = dx * dx + dy * dy
    along = 0.0
    if length > 0:
        along = max(0.0, min(1.0, ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / length))
    return math.hypot(point[0] - (a[0] + along * dx), point[1] - (a[1] + along * dy))


def near_misses(
    own: Sequence[Line],
    walls: Sequence[Line],
    portals: Sequence[Line],
    *,
    within: float,
    touching: float,
) -> list[NearMiss]:
    """The ends of the walls ``own`` that lie within ``within`` of another of ``walls``
    without touching it, each with the nearest such wall, in the order of ``own``.

    An end nearer than ``touching`` to any other wall or to a portal is connected, and is
    no near miss whatever else lies close to it."""
    found: list[NearMiss] = []
    for wall_id, *ends in own:
        for end in ends:
            others = [(_distance(end, a, b), other) for other, a, b in walls if other != wall_id]
            beside = [_distance(end, a, b) for _, a, b in portals]
            if not others or min([*beside, *(d for d, _ in others)]) <= touching:
                continue
            distance, nearest = min(others)
            if distance <= within:
                found.append(NearMiss(wall_id, end, nearest, distance))
    return found


# --- ends left open at a seam -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Unconnected:
    """An end of a wall that has nothing connected to it."""

    wall: str
    """The item's identifier: a wall's, or with ``kind`` a portal's."""
    end: Point
    kind: Literal["wall", "portal"] = "wall"


def unconnected_ends(
    earlier: Sequence[Line],
    walls: Sequence[Line],
    portals: Sequence[Line],
    *,
    within: Bounds,
    touching: float,
    earlier_portals: Sequence[Line] = (),
) -> list[Unconnected]:
    """The ends of the walls ``earlier`` that lie inside ``within``, its edges included, and
    have nothing connected: no other of ``walls`` ends there or passes through, and none of
    ``portals`` ends there (the team's actions contract). In the order of ``earlier``, the
    first end of a wall before its second. Nearer than ``touching`` is at the point."""
    found: list[Unconnected] = []
    for wall_id, *ends in earlier:
        for end in ends:
            if not within.holds(end):
                continue
            met = any(
                _distance(end, a, b) <= touching for other, a, b in walls if other != wall_id
            ) or any(
                math.hypot(end[0] - point[0], end[1] - point[1]) <= touching
                for _, *points in portals
                for point in points
            )
            if not met:
                found.append(Unconnected(wall_id, end))
    # The free ends of earlier tiles' portals: where a wall ended at a door, the door's far
    # end is where the wall is to go on (spec FR-019).
    for portal_id, *ends in earlier_portals:
        for end in ends:
            if not within.holds(end):
                continue
            met = any(_distance(end, a, b) <= touching for _, a, b in walls) or any(
                math.hypot(end[0] - point[0], end[1] - point[1]) <= touching
                for other, *points in portals
                if other != portal_id
                for point in points
            )
            if not met:
                found.append(Unconnected(portal_id, end, "portal"))
    return found


# --- doubles ----------------------------------------------------------------------------------

type DoubleKind = Literal["walls", "portals", "portal_on_wall", "portals_end_to_end"]

_PLACES: int = 6
"""A stretch's ends and its length are rounded to this many decimal places of a cell, so
that two computed to the same point are the same."""


@dataclass(frozen=True, slots=True)
class Double:
    """Two items that overlap along their length: two walls, two portals, or a portal lying
    along a wall, which was then not opened there. Or two portals that touch end to end on
    one line, one door in two pieces: then ``a`` and ``b`` are the two ends that touch, of
    the first and of the second, and the length is 0."""

    kind: DoubleKind
    first: str
    second: str
    """The two items; of a portal on a wall, the portal and then the wall."""
    a: Point
    b: Point
    """The stretch they share, on the first."""
    length: float
    """In cells."""


def _shared(first: Line, second: Line, within: float) -> tuple[Point, Point, float] | None:
    """The stretch of ``first`` that ``second`` runs along: the part of ``first`` beside
    ``second``, when at both its ends the two lie within ``within`` of one another and it
    is longer than ``within``. Lines that cross, meet at a corner or go on end to end have
    no such stretch."""
    _, a, b = first
    dx, dy = b[0] - a[0], b[1] - a[1]
    squared = dx * dx + dy * dy
    if squared == 0:
        return None
    along = sorted(((x - a[0]) * dx + (y - a[1]) * dy) / squared for x, y in second[1:])
    low, high = max(0.0, along[0]), min(1.0, along[1])
    if high <= low:
        return None
    start = (a[0] + low * dx, a[1] + low * dy)
    end = (a[0] + high * dx, a[1] + high * dy)
    if max(_distance(start, *second[1:]), _distance(end, *second[1:])) > within:
        return None
    length = round(math.hypot(end[0] - start[0], end[1] - start[1]), _PLACES)
    if length <= within:
        return None
    return (
        (round(start[0], _PLACES), round(start[1], _PLACES)),
        (round(end[0], _PLACES), round(end[1], _PLACES)),
        length,
    )


def doubles(walls: Sequence[Line], portals: Sequence[Line], *, within: float) -> list[Double]:
    """The doubles among ``walls`` and ``portals``: each pair of walls, then each pair of
    portals, in their order, the earlier first; then each portal with each wall it lies
    along. ``within`` is both how far apart two items may run and the least they run
    together (``_shared``). Nothing is changed: the list is for telling a model."""
    found: list[Double] = []
    same: tuple[tuple[DoubleKind, Sequence[Line]], ...] = (("walls", walls), ("portals", portals))
    for kind, lines in same:
        for index, first in enumerate(lines):
            for second in lines[index + 1 :]:
                shared = _shared(first, second, within)
                if shared is not None:
                    found.append(Double(kind, first[0], second[0], *shared))
    for portal in portals:
        for wall in walls:
            shared = _shared(portal, wall, within)
            if shared is not None:
                found.append(Double("portal_on_wall", portal[0], wall[0], *shared))
    for index, first in enumerate(portals):
        for second in portals[index + 1 :]:
            if _shared(first, second, within) is None:
                touch = _end_to_end(first, second, within)
                if touch is not None:
                    found.append(Double("portals_end_to_end", first[0], second[0], *touch, 0.0))
    return found


def _off_line(point: Point, a: Point, b: Point) -> float:
    """From a point to the whole line through ``a`` and ``b``."""
    length = math.hypot(b[0] - a[0], b[1] - a[1])
    if length == 0:
        return math.hypot(point[0] - a[0], point[1] - a[1])
    return abs((b[0] - a[0]) * (point[1] - a[1]) - (b[1] - a[1]) * (point[0] - a[0])) / length


def _end_to_end(first: Line, second: Line, within: float) -> tuple[Point, Point] | None:
    """The ends at which two lines touch end to end on one line: an end of each within
    ``within`` of the other's, the far end of each within ``within`` of the other's line,
    and the two going on in opposite directions from where they touch."""
    ways: list[tuple[tuple[Point, Point], tuple[Point, Point]]] = [
        ((a, b), (c, d))
        for a, b in ((first[1], first[2]), (first[2], first[1]))
        for c, d in ((second[1], second[2]), (second[2], second[1]))
    ]
    for (near, far), (other_near, other_far) in ways:
        if math.hypot(near[0] - other_near[0], near[1] - other_near[1]) > within:
            continue
        onward = (far[0] - near[0]) * (other_far[0] - other_near[0]) + (far[1] - near[1]) * (
            other_far[1] - other_near[1]
        )
        if (
            onward < 0
            and _off_line(other_far, near, far) <= within
            and _off_line(far, other_near, other_far) <= within
        ):
            return near, other_near
    return None
