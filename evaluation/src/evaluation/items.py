"""What the readers give: a grid, the items of a map, and a trace that is not scored.

A reference, a record and an export all hold the same three kinds of item, in cells
(data-model.md, sections 2 and 3). An item keeps the id a record gives it; a reference's and
an export's items have none.
"""

from dataclasses import dataclass
from typing import Literal

from evaluation.geometry import Piece, Point


@dataclass(frozen=True, slots=True)
class Grid:
    """Columns and rows of the map, pixels a cell, and where the grid starts.

    A record does not say where its grid starts: `origin` is then None, and the grid is
    taken to start at its reference's (research R10).
    """

    columns: float
    rows: float
    cell_size_px: int
    origin: Point | None


@dataclass(frozen=True, slots=True)
class Wall:
    piece: Piece
    id: str | None


@dataclass(frozen=True, slots=True)
class Portal:
    """The line between a portal's two bounds."""

    piece: Piece
    id: str | None


@dataclass(frozen=True, slots=True)
class Light:
    position: Point
    id: str | None


@dataclass(frozen=True, slots=True)
class Items:
    walls: tuple[Wall, ...]
    portals: tuple[Portal, ...]
    lights: tuple[Light, ...]


type Reason = Literal[
    "not scorable from the record",
    "record version not known",
    "no reference",
    "grid differs from the reference's",
    "cannot be read",
]
"""Why a trace is not scored (data-model.md, section 3, "Not scored")."""


@dataclass(frozen=True, slots=True)
class NotScored:
    """A trace listed with its reason instead of scored (spec FR-007, FR-009)."""

    trace: str
    """The trace id where it is known, else the file's name."""
    file: str
    reason: Reason
    detail: str | None
    """What exactly was found, where there is more to say than the reason."""
