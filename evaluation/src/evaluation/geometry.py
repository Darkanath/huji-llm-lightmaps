"""Points and straight pieces, in cells, and the one hard function: the interval of a piece
R within a distance d of a piece T (research R3).

The distance from a point of R to T is convex along R, so the points of R within d of T are
one interval of R, or none. That interval is the union of three: the points within d of each
end of T (a circle), and the points beside T within d of its line (a band). Each is found
exactly, from a quadratic or from two linear conditions, and since their union is known to
be one interval, it runs from the least start to the greatest end.
"""

import math
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Point:
    x: float
    y: float


@dataclass(frozen=True, slots=True)
class Piece:
    """A straight piece from `a` to `b`. It may have no length."""

    a: Point
    b: Point


type Interval = tuple[float, float]
"""Distances along a piece from its first end, start no greater than end."""


def length(piece: Piece) -> float:
    return math.hypot(piece.b.x - piece.a.x, piece.b.y - piece.a.y)


def point_distance(point: Point, piece: Piece) -> float:
    """The distance from `point` to the nearest point of `piece`."""
    dx, dy = piece.b.x - piece.a.x, piece.b.y - piece.a.y
    squared = dx * dx + dy * dy
    if squared == 0:
        return math.hypot(point.x - piece.a.x, point.y - piece.a.y)
    along = ((point.x - piece.a.x) * dx + (point.y - piece.a.y) * dy) / squared
    along = min(1.0, max(0.0, along))
    return math.hypot(point.x - (piece.a.x + along * dx), point.y - (piece.a.y + along * dy))


def _cross(o: Point, p: Point, q: Point) -> float:
    return (p.x - o.x) * (q.y - o.y) - (p.y - o.y) * (q.x - o.x)


def piece_distance(first: Piece, second: Piece) -> float:
    """The least distance between a point of `first` and a point of `second`."""
    if (_cross(second.a, second.b, first.a) * _cross(second.a, second.b, first.b) < 0) and (
        _cross(first.a, first.b, second.a) * _cross(first.a, first.b, second.b) < 0
    ):
        return 0.0
    # Not crossing: the nearest points include an end of one of the two. Touching and
    # overlapping on one line are found here too, as an end at distance 0.
    return min(
        point_distance(first.a, second),
        point_distance(first.b, second),
        point_distance(second.a, first),
        point_distance(second.b, first),
    )


def project(point: Point, piece: Piece) -> float:
    """How far along the line of `piece`, from its first end, `point` falls, signed."""
    size = length(piece)
    if size == 0:
        raise ValueError("cannot project onto a piece of no length: it has no line")
    return ((point.x - piece.a.x) * (piece.b.x - piece.a.x)) / size + (
        (point.y - piece.a.y) * (piece.b.y - piece.a.y)
    ) / size


def within(r: Piece, t: Piece, d: float) -> Interval | None:
    """The part of `r` within `d` of `t`, as distances along `r`, or None.

    A point at exactly `d` is within. A part that is a single point is `(s, s)`.
    """
    size = length(r)
    if size == 0:
        return (0.0, 0.0) if point_distance(r.a, t) <= d else None
    ux, uy = (r.b.x - r.a.x) / size, (r.b.y - r.a.y) / size
    parts = [
        _circle(r.a, ux, uy, size, t.a, d),
        _circle(r.a, ux, uy, size, t.b, d),
        _band(r.a, ux, uy, size, t, d),
    ]
    found = [part for part in parts if part is not None]
    if not found:
        return None
    return (min(start for start, _ in found), max(end for _, end in found))


def _clip(start: float, end: float, size: float) -> Interval | None:
    start, end = max(start, 0.0), min(end, size)
    return (start, end) if start <= end else None


def _circle(
    a: Point, ux: float, uy: float, size: float, centre: Point, d: float
) -> Interval | None:
    """Where `a + s u` lies within `d` of `centre`: s^2 + 2 s b + c <= 0."""
    ox, oy = a.x - centre.x, a.y - centre.y
    b = ux * ox + uy * oy
    c = ox * ox + oy * oy - d * d
    disc = b * b - c
    if disc < 0:
        return None
    root = math.sqrt(disc)
    return _clip(-b - root, -b + root, size)


def _linear(first: float, rate: float, low: float, high: float) -> Interval | None:
    """Where `low <= first + s rate <= high`, over all s; None when nowhere."""
    if rate == 0:
        return (-math.inf, math.inf) if low <= first <= high else None
    start, end = (low - first) / rate, (high - first) / rate
    return (start, end) if start <= end else (end, start)


def _band(a: Point, ux: float, uy: float, size: float, t: Piece, d: float) -> Interval | None:
    """Where `a + s u` lies beside `t` (its foot between t's ends) within `d` of t's line."""
    t_size = length(t)
    if t_size == 0:
        return None
    vx, vy = (t.b.x - t.a.x) / t_size, (t.b.y - t.a.y) / t_size
    ox, oy = a.x - t.a.x, a.y - t.a.y
    beside = _linear(vx * ox + vy * oy, vx * ux + vy * uy, 0.0, t_size)
    near = _linear(-vy * ox + vx * oy, -vy * ux + vx * uy, -d, d)
    if beside is None or near is None:
        return None
    return _clip(max(beside[0], near[0]), min(beside[1], near[1]), size)
