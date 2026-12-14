"""Opening a wall (orchestrated trace, task T024; research R10; spec FR-027 to FR-029).

The agent decides that a wall is opened and where: it names the wall and the two ends of the
opening. This code decides nothing else. Given the wall ``a``-``b``, the two named points and
the tolerance:

1. each named point is put onto the line through ``a`` and ``b`` (its foot on the line);
2. the opening is refused when a named point is farther from the line than the tolerance, or
   lies beyond an end of the wall by more than the tolerance;
3. a point beyond an end is brought back to that end;
4. the opening is refused when the two points then coincide;
5. the portal runs between the two cut points; a piece from ``a`` to the nearer cut point and
   one from the farther cut point to ``b`` is made when its length is above zero.

Every coordinate of the result is one of ``a``, ``b`` or a cut point, the very same numbers,
so pieces and portal share their ends exactly, bit for bit (spec SC-005).

Pure functions; nothing here touches the map. Distances are in grid cells.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass

from tracer.fixed import ITEM_ID_MAX_LENGTH, PIECE_SUFFIXES
from tracer.trace.committed import Point

type Segment = tuple[Point, Point]


@dataclass(frozen=True, slots=True)
class Opening:
    """A wall cut for a portal."""

    pieces: tuple[Segment, ...]
    """What is left of the wall, in its own direction: none, one or two pieces."""
    portal: Segment
    """The portal in the opening, in the wall's direction."""


@dataclass(frozen=True, slots=True)
class Refused:
    """Why the wall was not opened, for the model."""

    cause: str


def _shown(number: float) -> str:
    """A distance for a message: rounded so that 0.30000000000000004 reads 0.3."""
    return f"{round(number, 3):g}"


def open_wall(a: Point, b: Point, p: Point, q: Point, tolerance: float) -> Opening | Refused:
    """Cut the wall ``a``-``b`` for an opening whose ends were named as ``p`` and ``q``."""
    if not all(math.isfinite(value) for point in (p, q) for value in point):
        return Refused("An end of the opening has a coordinate that is not a finite number.")
    along = (b[0] - a[0], b[1] - a[1])
    length = math.hypot(*along)
    if length == 0:
        return Refused("The wall has no length, so it cannot be opened.")

    cuts: list[tuple[float, Point]] = []
    for named in (p, q):
        offset = (named[0] - a[0], named[1] - a[1])
        away = abs(along[0] * offset[1] - along[1] * offset[0]) / length
        if away > tolerance:
            return Refused(
                f"The end ({named[0]}, {named[1]}) of the opening lies {_shown(away)} cells "
                f"from the wall, more than the {_shown(tolerance)} cells allowed: name ends "
                "that lie on the wall."
            )
        share = (offset[0] * along[0] + offset[1] * along[1]) / (length * length)
        beyond = max(-share, share - 1.0) * length
        if beyond > tolerance:
            end = a if share < 0 else b
            return Refused(
                f"The end ({named[0]}, {named[1]}) of the opening lies {_shown(beyond)} "
                f"cells beyond the end ({end[0]}, {end[1]}) of the wall, more than the "
                f"{_shown(tolerance)} cells allowed: an opening lies within its wall."
            )
        if share <= 0:
            cuts.append((0.0, a))
        elif share >= 1:
            cuts.append((1.0, b))
        else:
            cuts.append((share, (a[0] + share * along[0], a[1] + share * along[1])))

    (_, near), (_, far) = sorted(cuts, key=lambda cut: cut[0])
    if near == far:
        return Refused(
            "The two ends of the opening come to the same point on the wall "
            f"({near[0]}, {near[1]}): an opening needs two different ends."
        )
    pieces = tuple(piece for piece in ((a, near), (far, b)) if piece[0] != piece[1])
    return Opening(pieces, (near, far))


def piece_ids(wall_id: str, count: int, used: Callable[[str], bool]) -> tuple[str, ...] | None:
    """The identifiers of the ``count`` pieces an opening leaves of the wall ``wall_id``:
    ``<wall>.1`` and ``<wall>.2``, each with a further ``.1`` for as long as the name was
    already used in the trace. None when a name would be longer than an identifier may be."""
    first = PIECE_SUFFIXES[0]
    names: list[str] = []
    for suffix in PIECE_SUFFIXES[:count]:
        name = wall_id + suffix
        while used(name) or name in names:
            name += first
        if len(name) > ITEM_ID_MAX_LENGTH:
            return None
        names.append(name)
    return tuple(names)
