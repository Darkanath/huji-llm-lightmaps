"""Geometry tools' pure functions.

Each tool is one public function in its own section, built from private stage functions, and
shares nothing with the others but the small helpers at the top. Nothing here reads or writes
a file.

``detect_segments`` is the only function that touches pixels (research.md R6). It works in
pixels of a window cut from the map and converts to cells once, at the end. It uses no
randomised step, and it fixes OpenCV's thread count from the configuration, so the same image
and request always give the same result (research.md R10).
"""

import hashlib
import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final, Literal

import cv2
import numpy as np
import shapely
from numpy.typing import NDArray

from toolbox import config
from toolbox.core import coords
from toolbox.core import image as images
from toolbox.core.errors import CellSizeMissing, DuplicateId, InvalidInput
from toolbox.models import (
    AreaGeometry,
    Candidate,
    Chain,
    ClipGeometryOutput,
    CombineAreasOutput,
    Derivation,
    DetectSegmentsOutput,
    Door,
    GeometrySet,
    Grid,
    GridPoint,
    GridRect,
    JoinEndpointsOutput,
    Light,
    MergeSegmentsOutput,
    PixelRect,
    Provenance,
    Removal,
    Wall,
)

type _Floats = NDArray[np.float64]
type _Mask = NDArray[np.bool_]
type _Bytes = NDArray[np.uint8]
type _Point = tuple[float, float]

_EPSILON: Final = 1e-9

# ============================================================================ detection
#
# The stages, in the order of research.md R6:
#
#   1. _find_edges         blur, then Canny
#   5a. _collapse_strokes  the two sides of a thin drawn line become its centre line
#   2. _link_paths         edge pixels linked into ordered paths
#   3. _simplify           Douglas-Peucker, within the permitted deviation
#   4. _split_runs         straight pieces and chains
#   5b. _merge_collinear   fragments of one line become one candidate
#       _drop_covered_chains
#   6. _measure_contrast, _rank, _cut, _identify
#
# Step 5 is in two parts. The two sides of a drawn line are merged while they are still
# pixels, before linking, because that is the only point at which a drawn curve can be given
# one centre line; fragments are merged after step 4, when they are segments.

# Detection constants. Distances are in cells, so they mean the same at any resolution.
_BLUR_SIGMA: Final = 0.02
"""Gaussian blur before edge detection, in cells; kept between 1 and 3 pixels."""
_EDGE_CONTRAST_STRONG: Final = 20.0
"""A step of this many levels (of 255) between two surfaces starts an edge."""
_EDGE_CONTRAST_WEAK: Final = 8.0
"""A step of this many levels continues an edge that has started."""
_NOISE_STRONG: Final = 4.5
_NOISE_WEAK: Final = 3.0
"""Nor does an edge start, or continue, below these multiples of the median gradient of the
window: where the whole surface is textured, only what stands out from the texture counts."""
_STROKE_WIDTH: Final = config.DUPLICATE_TOLERANCE
"""Two opposite edges closer than this are the two sides of one drawn line."""
_LOCALISATION_PX: Final = 1.0
"""How far a linked path may lie from the true edge, in pixels; taken off the deviation given
to the simplification so that a chain stays within the caller's deviation of the edge."""
_SMOOTH_TURN: Final = 12.0
"""A vertex is part of a curve when (longer adjacent piece x turn in radians) is at most this
many times the permitted deviation. A circle simplified to deviation d gives at most 8 d; a
corner between long pieces gives far more."""
_MIN_CHAIN_TURN: Final = math.radians(15.0)
"""A run that turns less than this in all is a bent line, returned as straight candidates."""
_BAND_NEAR: Final = 0.05
"""Strength: the band sampled on each side of a candidate starts this far from it."""
_BAND_WIDTH: Final = 0.25
"""Strength: and is this wide."""
_RIDGE_WEIGHT: Final = 0.5
"""Strength: weight of a line standing out from one surface, against a border between two."""
_LENGTH_SCALE: Final = 1.0
"""Strength: a candidate this many cells long has half the strength of a very long one."""
_SAMPLE_STEP_PX: Final = 2.0
_COLOUR_RANGE: Final = 255.0 * math.sqrt(3.0)

_CELL_SIZE_REMEDY: Final = (
    "Resolve a cell size first (detect it with propose_grids, estimate it, or ask the user), "
    "then call again."
)


def detect_segments(
    image: images.ImageArray,
    grid: Grid | None,
    region: PixelRect | None = None,
    *,
    min_length: float = config.MIN_CANDIDATE_LENGTH,
    max_candidates: int = config.MAX_CANDIDATES,
    max_deviation: float = config.CURVE_DEVIATION,
) -> DetectSegmentsOutput:
    """Candidate segments and chains in a region of the map, strongest first, in cells.

    Candidates are unclassified hints (FR-066): nothing here says what one is. A straight edge
    is one candidate; a curved edge is a chain of candidates sharing endpoints, no point of
    which lies further than ``max_deviation`` cells from the edge (FR-046, FR-047).
    ``min_length`` applies to a straight candidate and to a chain's total length. A chain is
    returned whole or not at all (FR-048). Without a grid nothing is detected (FR-053).
    """
    if grid is None:
        raise CellSizeMissing(
            "no grid was given, and candidates are returned in grid units",
            field="grid",
            accepted="a grid with a cell size and an origin",
            remedy=_CELL_SIZE_REMEDY,
        )
    cv2.setNumThreads(config.OPENCV_THREADS)
    whole = region or images.full_region(image)
    images.check_region(whole, image)
    cell = grid.cell_size_px
    window = _cut_window(images.to_rgb(image), whole, cell)
    if window is None:
        return _output([], 0)

    deviation_px = max_deviation * cell
    edges = _find_edges(window.pixels, cell)
    lines, strokes = _collapse_strokes(edges, cell)
    lines &= window.inside
    strokes &= window.inside
    shortest_path = max(2.0, 0.5 * min_length * cell)
    fine = max(deviation_px - _LOCALISATION_PX, 0.5 * deviation_px)

    straight: list[_Floats] = []
    curves: list[_Curve] = []
    for path in _link_paths(lines):
        path = _extend_ends(path, lines, strokes, _stroke_reach(cell))
        if len(path.points) < shortest_path:
            continue
        vertices, closed = _simplify(path.points, deviation_px, path.closed)
        pieces, runs = _split_runs(vertices, closed, _SMOOTH_TURN * deviation_px)
        straight.extend(pieces)
        curves.extend(_refine(run, path, fine) for run in runs)

    segments = _merge_collinear(
        _as_segments(straight),
        offset=config.MERGE_OFFSET_TOLERANCE * cell,
        gap=config.MERGE_GAP_TOLERANCE * cell,
        angle=math.radians(config.MERGE_ANGLE_TOLERANCE_DEG),
    )

    sampler = _Sampler(window.pixels, cell)
    units = [
        *_straight_units(segments, sampler, window, grid, min_length),
        *_chain_units(curves, sampler, window, grid, min_length, config.DUPLICATE_TOLERANCE * cell),
    ]
    ranked = _rank(units)
    return _output(_cut(ranked, max_candidates), sum(len(unit.members) for unit in ranked))


# ------------------------------------------------------------------------------ window


@dataclass(frozen=True)
class _Window:
    """The part of the map detection reads: the region and a margin round it, so that edges
    and strengths at the region's boundary are those of the map, not of the cut."""

    pixels: _Bytes
    """RGB, shape (height, width, 3)."""
    x0: int
    y0: int
    """Map pixel of the window's pixel (0, 0). A pixel's index is its position."""
    inside: _Mask
    """True for the window's pixels that lie in the region."""


def _cut_window(rgb: _Bytes, region: PixelRect, cell: float) -> _Window | None:
    height, width = rgb.shape[:2]
    left = math.ceil(region.x_px - _EPSILON)
    top = math.ceil(region.y_px - _EPSILON)
    right = min(width, math.ceil(region.x_px + region.width_px - _EPSILON))
    bottom = min(height, math.ceil(region.y_px + region.height_px - _EPSILON))
    if right <= left or bottom <= top:
        return None
    margin = math.ceil((_BAND_NEAR + _BAND_WIDTH + _STROKE_WIDTH) * cell) + 8
    x0, y0 = max(0, left - margin), max(0, top - margin)
    x1, y1 = min(width, right + margin), min(height, bottom + margin)
    inside = np.zeros((y1 - y0, x1 - x0), dtype=np.bool_)
    inside[top - y0 : bottom - y0, left - x0 : right - x0] = True
    return _Window(np.ascontiguousarray(rgb[y0:y1, x0:x1]), x0, y0, inside)


# ----------------------------------------------------------------------- step 1: edges


@dataclass(frozen=True)
class _Edges:
    mask: _Mask
    dx: NDArray[np.int32]
    dy: NDArray[np.int32]
    """The image gradient at every pixel, pointing from dark to light, taken from whichever
    colour channel changes most there."""


def _blur_sigma(cell: float) -> float:
    return min(3.0, max(1.0, _BLUR_SIGMA * cell))


def _find_edges(pixels: _Bytes, cell: float) -> _Edges:
    """Blur, then Canny on the gradient of the strongest colour channel."""
    sigma = _blur_sigma(cell)
    blurred = cv2.GaussianBlur(pixels, (0, 0), sigmaX=sigma, sigmaY=sigma)
    dx3 = cv2.Sobel(blurred, cv2.CV_16S, 1, 0, ksize=3).astype(np.int32)
    dy3 = cv2.Sobel(blurred, cv2.CV_16S, 0, 1, ksize=3).astype(np.int32)
    strongest = np.argmax(dx3 * dx3 + dy3 * dy3, axis=2)[:, :, np.newaxis]
    dx = np.take_along_axis(dx3, strongest, axis=2)[:, :, 0]
    dy = np.take_along_axis(dy3, strongest, axis=2)[:, :, 0]
    # What the 3 by 3 Sobel operator returns on a step of one level blurred this much.
    response = 8.0 / math.sqrt(2.0 * math.pi * (sigma * sigma + 0.5))
    noise = float(np.median(np.hypot(dx, dy)))
    edges = cv2.Canny(
        dx.astype(np.int16),
        dy.astype(np.int16),
        max(_EDGE_CONTRAST_WEAK * response, _NOISE_WEAK * noise),
        max(_EDGE_CONTRAST_STRONG * response, _NOISE_STRONG * noise),
        L2gradient=True,
    )
    return _Edges(np.asarray(edges, dtype=np.uint8) > 0, dx, dy)


# ---------------------------------------------- step 5a: the two sides of a drawn line


def _stroke_reach(cell: float) -> int:
    """The widest stroke treated as one drawn line, in pixels."""
    return max(2, math.ceil(_STROKE_WIDTH * cell))


def _collapse_strokes(edges: _Edges, cell: float) -> tuple[_Mask, _Mask]:
    """Edge pixels, with every thin stroke reduced to its centre line; and the strokes.

    A drawn line gives two edges with opposite gradients, a stroke's width apart. From each
    edge pixel this looks along its gradient, both ways, for such a partner no further than
    the stroke width, fills the pixels between the two, and thins the result to lines one
    pixel wide. An edge with no partner, the border between two surfaces, stays where it is.
    The second mask returned is the filled strokes, before thinning.
    """
    mask = edges.mask
    height, width = mask.shape
    ys, xs = np.nonzero(mask)
    if len(ys) == 0:
        return mask.copy(), np.zeros_like(mask)
    gx = edges.dx[ys, xs].astype(np.float64)
    gy = edges.dy[ys, xs].astype(np.float64)
    norm = np.maximum(np.hypot(gx, gy), _EPSILON)
    ux, uy = gx / norm, gy / norm
    reach = _stroke_reach(cell)

    fill = np.zeros_like(mask)
    for sign in (1.0, -1.0):
        partner_at = np.zeros(len(ys), dtype=np.int64)
        for step in range(1, reach + 1):
            qx = np.rint(xs + sign * step * ux).astype(np.int64)
            qy = np.rint(ys + sign * step * uy).astype(np.int64)
            open_ = (partner_at == 0) & (qx >= 0) & (qx < width) & (qy >= 0) & (qy < height)
            index = np.nonzero(open_)[0]
            px, py = qx[index], qy[index]
            facing = edges.dx[py, px] * gx[index] + edges.dy[py, px] * gy[index]
            other = np.hypot(edges.dx[py, px], edges.dy[py, px])
            alike = (other >= 0.5 * norm[index]) & (other <= 2.0 * norm[index])
            opposite = mask[py, px] & alike & (facing < -0.5 * norm[index] * other)
            partner_at[index[opposite]] = step
        for step in range(reach + 1):
            between = np.nonzero(partner_at >= max(step, 1))[0]
            fill[
                np.rint(ys[between] + sign * step * uy[between]).astype(np.int64),
                np.rint(xs[between] + sign * step * ux[between]).astype(np.int64),
            ] = True
    closed = cv2.morphologyEx(
        fill.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), dtype=np.uint8)
    )
    strokes = np.asarray(closed, dtype=np.uint8) > 0
    return _thin(mask | strokes), strokes


def _thinning_tables() -> tuple[_Mask, _Mask]:
    """For each arrangement of a pixel's eight neighbours, whether the pixel is removed in
    the first and in the second half of a Zhang-Suen pass. Bit ``i`` is neighbour ``i`` of
    ``_NEIGHBOURS``: north first, then clockwise."""
    first = np.zeros(256, dtype=np.bool_)
    second = np.zeros(256, dtype=np.bool_)
    for code in range(256):
        p = [(code >> bit) & 1 for bit in range(8)]
        count = sum(p)
        transitions = sum(p[i] == 0 and p[(i + 1) % 8] == 1 for i in range(8))
        if 2 <= count <= 6 and transitions == 1:
            north, east, south, west = p[0], p[2], p[4], p[6]
            first[code] = north * east * south == 0 and east * south * west == 0
            second[code] = north * east * west == 0 and north * south * west == 0
    return first, second


_NEIGHBOURS: Final = ((-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1))
_THINNING_TABLES: Final = _thinning_tables()


def _thin(mask: _Mask) -> _Mask:
    """The mask thinned to lines one pixel wide (Zhang and Suen, 1984). Connected shapes
    stay connected, and line ends stay where they are."""
    result = mask.copy()
    height, width = result.shape
    changed = True
    while changed:
        changed = False
        for table in _THINNING_TABLES:
            padded = np.pad(result, 1).astype(np.uint8)
            code = np.zeros((height, width), dtype=np.uint8)
            for bit, (dy, dx) in enumerate(_NEIGHBOURS):
                code |= padded[1 + dy : 1 + dy + height, 1 + dx : 1 + dx + width] << bit
            remove = result & table[code]
            if remove.any():
                result &= ~remove
                changed = True
    return result


# --------------------------------------------------------------------- step 2: linking


@dataclass(frozen=True)
class _Path:
    points: NDArray[np.int32]
    """Pixels in order, shape (n, 2) as (x, y); each next to the one before."""
    closed: bool
    """True when the last pixel is next to the first: a loop."""


def _link_paths(lines: _Mask) -> list[_Path]:
    """Line pixels linked into ordered paths, each pixel in exactly one path.

    A contour of a line one pixel wide runs out along it and back, visiting every pixel
    twice. Starting from a line end, the pixels a contour visits for the first time are the
    line itself, in order, split where it branches.
    """
    # RETR_CCOMP, not RETR_LIST: OpenCV documents the sequential algorithm for it, so the
    # order of contours, which decides which path a shared pixel joins, is fixed.
    contours, _ = cv2.findContours(lines.astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    visited = np.zeros_like(lines)
    width = lines.shape[1]
    paths: list[_Path] = []
    for contour in contours:
        points = np.asarray(contour, dtype=np.int32).reshape(-1, 2)
        count = len(points)
        if count < 2:
            continue
        tips = np.nonzero(np.all(np.roll(points, 1, axis=0) == np.roll(points, -1, axis=0), axis=1))
        if len(tips[0]) > 0:
            points = np.roll(points, -int(tips[0][0]), axis=0)
        xs, ys = points[:, 0], points[:, 1]
        fresh = np.zeros(count, dtype=np.bool_)
        fresh[np.unique(ys.astype(np.int64) * width + xs, return_index=True)[1]] = True
        fresh &= ~visited[ys, xs]
        visited[ys, xs] = True
        if not fresh.all() and fresh[0] and fresh[-1]:
            shift = int(np.argmin(fresh))
            points, fresh = np.roll(points, -shift, axis=0), np.roll(fresh, -shift)
        bounds = np.flatnonzero(np.diff(np.concatenate(([False], fresh, [False])).astype(np.int8)))
        for start, stop in zip(bounds[0::2].tolist(), bounds[1::2].tolist(), strict=True):
            run = points[start:stop]
            if len(run) < 2:
                continue
            loop = len(run) > 4 and int(np.abs(run[0] - run[-1]).max()) <= 1
            paths.append(_Path(run, loop))
    return paths


def _extend_ends(path: _Path, lines: _Mask, strokes: _Mask, limit: int) -> _Path:
    """The path with each end carried on, straight, through the stroke it was thinned from.

    Thinning a stroke to its centre line also eats into its two ends, by about half its
    width. This puts back what was lost, so a drawn line's candidate ends where the line
    does. It stops at any other line, and the border between two surfaces has no stroke to
    extend into.
    """
    if path.closed:
        return path
    head = _extension(path.points[::-1], lines, strokes, limit)
    tail = _extension(path.points, lines, strokes, limit)
    if not head and not tail:
        return path
    points = np.vstack(
        [
            np.asarray(head[::-1], dtype=np.int32).reshape(-1, 2),
            path.points,
            np.asarray(tail, dtype=np.int32).reshape(-1, 2),
        ]
    )
    return _Path(points, False)


def _extension(
    points: NDArray[np.int32], lines: _Mask, strokes: _Mask, limit: int
) -> list[tuple[int, int]]:
    """Pixels beyond the last point, continuing the way the path was going."""
    height, width = lines.shape
    end = points[-1].astype(np.float64)
    heading = end - points[max(0, len(points) - 1 - limit)]
    size = float(np.hypot(heading[0], heading[1]))
    if size == 0:
        return []
    heading /= size
    extra: list[tuple[int, int]] = []
    last = (int(points[-1][0]), int(points[-1][1]))
    for step in range(1, limit + 1):
        x = round(float(end[0] + step * heading[0]))
        y = round(float(end[1] + step * heading[1]))
        if (x, y) == last:
            continue
        if not (0 <= x < width and 0 <= y < height) or not strokes[y, x] or lines[y, x]:
            break
        extra.append((x, y))
        last = (x, y)
    return extra


# ---------------------------------------------------------------- step 3: simplifying


def _simplify(points: NDArray[np.int32], tolerance: float, closed: bool) -> tuple[_Floats, bool]:
    """The path as a polyline no further than ``tolerance`` pixels from it (Douglas-Peucker).
    Returns the vertices, shape (n, 2), and whether the polyline is closed."""
    approx = cv2.approxPolyDP(points.reshape(-1, 1, 2), tolerance, closed)
    vertices = np.asarray(approx, dtype=np.float64).reshape(-1, 2)
    if closed and len(vertices) < 3:
        return vertices, False
    return vertices, closed


def _refine(curve: "_Curve", path: _Path, tolerance: float) -> "_Curve":
    """The curve, simplified again from the path's own pixels to a finer tolerance.

    Straight pieces and curves are told apart on a polyline simplified to the whole
    permitted deviation, so that a pixel's wobble does not break a straight line in two. A
    chain must stay within that deviation of the true edge, and the path is itself only
    known to about a pixel, so the chain is cut again, more finely, between the same ends.
    """
    points = path.points
    if curve.closed:
        vertices, closed = _simplify(points, tolerance, True)
        return _Curve(np.vstack([vertices, vertices[:1]]), True) if closed else curve
    index = {(int(x), int(y)): i for i, (x, y) in enumerate(points.tolist())}
    start = index.get((round(curve.vertices[0][0]), round(curve.vertices[0][1])))
    stop = index.get((round(curve.vertices[-1][0]), round(curve.vertices[-1][1])))
    if start is None or stop is None:
        return curve
    if start < stop:
        between = points[start : stop + 1]
    elif path.closed:
        between = np.vstack([points[start:], points[: stop + 1]])
    else:
        return curve
    vertices, _ = _simplify(between, tolerance, False)
    return _Curve(vertices, False) if len(vertices) >= 3 else curve


# ------------------------------------------------- step 4: straight pieces and chains


@dataclass(frozen=True)
class _Curve:
    vertices: _Floats
    """Shape (n, 2), in window pixels: member ``i`` runs from vertex ``i`` to vertex
    ``i + 1``, so neighbours share an end exactly. A closed curve repeats its first vertex
    as its last."""
    closed: bool


def _split_runs(
    vertices: _Floats, closed: bool, smooth_limit: float
) -> tuple[list[_Floats], list[_Curve]]:
    """Split a polyline into straight pieces, each shape (2, 2), and curves.

    A vertex is smooth when both pieces meeting there are short for the angle they turn
    through, as the chords of a simplified curve are and the sides of a corner are not. A
    run of pieces joined by smooth vertices that all turn the same way is a curve. Every
    other piece is straight.
    """
    count = len(vertices)
    if count < 2:
        return [], []
    ring = np.vstack([vertices, vertices[:1]]) if closed else vertices
    steps = np.diff(ring, axis=0)
    lengths = np.hypot(steps[:, 0], steps[:, 1])
    pieces = len(steps)

    # joint[i] describes the vertex where piece i ends and piece i + 1 begins.
    following = np.roll(steps, -1, axis=0)
    turn = np.arctan2(
        steps[:, 0] * following[:, 1] - steps[:, 1] * following[:, 0],
        steps[:, 0] * following[:, 0] + steps[:, 1] * following[:, 1],
    )
    longer = np.maximum(lengths, np.roll(lengths, -1))
    smooth = (longer * np.abs(turn) <= smooth_limit) & (
        np.abs(turn) >= math.radians(config.MERGE_ANGLE_TOLERANCE_DEG)
    )
    side = np.sign(turn)
    # A joint links its two pieces when it is smooth and turns the way the joint before it
    # did, or the joint before it is not smooth.
    before_smooth, before_side = np.roll(smooth, 1), np.roll(side, 1)
    if not closed:
        smooth[-1] = False
        before_smooth[0] = False
    links = smooth & (~before_smooth | (before_side == side))

    if closed and links.all():
        return _as_run(ring, lengths, turn[:-1] if pieces > 1 else turn, True)
    start = 0
    if closed:
        # Begin with the piece after a joint that does not link, so no run wraps round.
        start = (int(np.argmin(links)) + 1) % pieces
    order = [(start + i) % pieces for i in range(pieces)]

    straight: list[_Floats] = []
    curves: list[_Curve] = []
    run = [order[0]]
    for piece in order[1:]:
        if links[run[-1]]:
            run.append(piece)
            continue
        _close_run(run, ring, lengths, turn, straight, curves)
        run = [piece]
    _close_run(run, ring, lengths, turn, straight, curves)
    return straight, curves


def _close_run(
    run: list[int],
    ring: _Floats,
    lengths: _Floats,
    turn: _Floats,
    straight: list[_Floats],
    curves: list[_Curve],
) -> None:
    points = np.vstack([ring[run], ring[run[-1] + 1 : run[-1] + 2]])
    pieces, runs = _as_run(points, lengths[run], turn[run[:-1]], False)
    straight.extend(pieces)
    curves.extend(runs)


def _as_run(
    points: _Floats, lengths: _Floats, turns: _Floats, closed: bool
) -> tuple[list[_Floats], list[_Curve]]:
    """A run of linked pieces as one curve, or as straight pieces when it is a single piece
    or barely turns."""
    usable = lengths > 0
    if len(lengths) >= 2 and usable.all() and float(np.abs(turns).sum()) >= _MIN_CHAIN_TURN:
        return [], [_Curve(points, closed)]
    return [points[i : i + 2] for i in range(len(lengths)) if usable[i]], []


# -------------------------------------------------- step 5b: fragments of one line


def _as_segments(pieces: list[_Floats]) -> _Floats:
    """Straight pieces as rows (ax, ay, bx, by)."""
    if not pieces:
        return np.zeros((0, 4), dtype=np.float64)
    return np.asarray(pieces, dtype=np.float64).reshape(-1, 4)


def _orient(segments: _Floats) -> _Floats:
    """Each segment with its ends in order: the smaller x first, then the smaller y."""
    swap = (segments[:, 0] > segments[:, 2]) | (
        (segments[:, 0] == segments[:, 2]) & (segments[:, 1] > segments[:, 3])
    )
    result = segments.copy()
    result[swap] = segments[swap][:, [2, 3, 0, 1]]
    return result


def _merge_collinear(segments: _Floats, *, offset: float, gap: float, angle: float) -> _Floats:
    """Segments that lie on one line and overlap or nearly touch, as one segment each.

    Two segments are on one line when their directions differ by at most ``angle`` (radians,
    with allowance for a short segment's ends each being a pixel out), and both ends of the
    shorter lie within ``offset`` of the longer one's line. They join when the gap between
    them along that line is at most ``gap``. Repeated until nothing more joins, so a
    fragment that bridges two others brings all three together.
    """
    current = _orient(segments)
    while True:
        merged = _merge_pass(current, offset, gap, angle)
        if len(merged) == len(current):
            return merged
        current = merged


def _merge_pass(segments: _Floats, offset: float, gap: float, angle: float) -> _Floats:
    count = len(segments)
    if count < 2:
        return segments
    delta = segments[:, 2:] - segments[:, :2]
    lengths = np.hypot(delta[:, 0], delta[:, 1])
    # Longest first, so the longest piece of a line decides where the line is; ties by
    # position, so the result does not depend on the order found.
    order = np.lexsort(
        (segments[:, 3], segments[:, 2], segments[:, 1], segments[:, 0], -lengths)
    ).tolist()

    origin = np.zeros((count, 2))
    direction = np.zeros((count, 2))
    low = np.zeros(count)
    high = np.zeros(count)
    groups: list[list[int]] = []
    for index in order:
        a, b = segments[index, :2], segments[index, 2:]
        length = float(lengths[index])
        if length <= 0:
            continue
        unit = delta[index] / length
        n = len(groups)
        if n:
            d = direction[:n]
            from_a, from_b = a - origin[:n], b - origin[:n]
            limit = math.sin(min(math.pi / 2, angle + math.atan2(1.5, length)))
            parallel = np.abs(d[:, 0] * unit[1] - d[:, 1] * unit[0]) <= limit
            near = (np.abs(d[:, 0] * from_a[:, 1] - d[:, 1] * from_a[:, 0]) <= offset) & (
                np.abs(d[:, 0] * from_b[:, 1] - d[:, 1] * from_b[:, 0]) <= offset
            )
            along_a = d[:, 0] * from_a[:, 0] + d[:, 1] * from_a[:, 1]
            along_b = d[:, 0] * from_b[:, 0] + d[:, 1] * from_b[:, 1]
            first, last = np.minimum(along_a, along_b), np.maximum(along_a, along_b)
            touching = (first <= high[:n] + gap) & (last >= low[:n] - gap)
            found = np.flatnonzero(parallel & near & touching)
            if len(found):
                group = int(found[0])
                groups[group].append(index)
                low[group] = min(low[group], float(first[group]))
                high[group] = max(high[group], float(last[group]))
                continue
        origin[n], direction[n], low[n], high[n] = a, unit, 0.0, length
        groups.append([index])

    merged = [
        segments[group[0]] if len(group) == 1 else _fit_line(segments[group], lengths[group])
        for group in groups
    ]
    return _orient(np.asarray(merged, dtype=np.float64).reshape(-1, 4))


def _fit_line(segments: _Floats, lengths: _Floats) -> _Floats:
    """One segment through several on the same line: the line that best fits their ends,
    each weighted by its segment's length, as far as the outermost ends reach."""
    ends = segments.reshape(-1, 2)
    weights = np.repeat(lengths, 2)
    centre = (ends * weights[:, np.newaxis]).sum(axis=0) / weights.sum()
    offsets = ends - centre
    spread = (offsets * weights[:, np.newaxis]).T @ offsets
    axis = np.linalg.eigh(spread)[1][:, -1]
    along = offsets @ axis
    return np.concatenate([centre + along.min() * axis, centre + along.max() * axis])


# -------------------------------------------------------------------- step 6: strength


class _Sampler:
    """Measures how strongly segments stand out, by comparing the image on their two sides.

    A wall separates two different surfaces; a grid line or a mark in a texture has the same
    surface on both sides (research.md R6). So the main measure, ``step``, is the difference
    between the mean colour of a band on the left of the segment and of a band on its right.
    The difference is signed and averaged along the segment before its size is taken, so
    texture, whose differences point every way, cancels, and a real border does not.
    ``ridge`` is how far the colour on the segment itself is from the mean of its two sides:
    nothing on a border, large on a drawn line. It counts for less.
    """

    def __init__(self, pixels: _Bytes, cell: float) -> None:
        band = max(3, round(_BAND_WIDTH * cell) | 1)
        sigma = _blur_sigma(cell)
        self._sides = np.asarray(cv2.blur(pixels, (band, band)), dtype=np.float64)
        self._centre = np.asarray(
            cv2.GaussianBlur(pixels, (0, 0), sigmaX=sigma, sigmaY=sigma), dtype=np.float64
        )
        self._reach = (_BAND_NEAR + _BAND_WIDTH / 2) * cell
        self._height, self._width = pixels.shape[:2]

    def measure(self, segments: _Floats) -> tuple[_Floats, _Floats, _Floats]:
        """For each segment (ax, ay, bx, by): the sum over its samples of left minus right,
        the sum of centre minus the mean of the sides, each shape (n, 3), and the number of
        samples. Sums, so that a chain's members can be added together."""
        count = len(segments)
        if count == 0:
            return np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0)
        a, delta = segments[:, :2], segments[:, 2:] - segments[:, :2]
        lengths = np.maximum(np.hypot(delta[:, 0], delta[:, 1]), _EPSILON)
        samples = np.maximum(3, np.ceil(lengths / _SAMPLE_STEP_PX)).astype(np.int64)
        starts = np.concatenate(([0], np.cumsum(samples)[:-1]))
        owner = np.repeat(np.arange(count), samples)
        position = (np.arange(int(samples.sum())) - starts[owner] + 0.5) / samples[owner]
        points = a[owner] + position[:, np.newaxis] * delta[owner]
        normal = (np.stack([-delta[:, 1], delta[:, 0]], axis=1) / lengths[:, np.newaxis])[owner]
        left = self._read(self._sides, points + self._reach * normal)
        right = self._read(self._sides, points - self._reach * normal)
        centre = self._read(self._centre, points)
        step = np.add.reduceat(left - right, starts, axis=0)
        ridge = np.add.reduceat(centre - (left + right) / 2, starts, axis=0)
        return step, ridge, samples.astype(np.float64)

    def _read(self, source: _Floats, points: _Floats) -> _Floats:
        xs = np.clip(np.rint(points[:, 0]), 0, self._width - 1).astype(np.int64)
        ys = np.clip(np.rint(points[:, 1]), 0, self._height - 1).astype(np.int64)
        return source[ys, xs]


def _strength(step: _Floats, ridge: _Floats, samples: float, length_cells: float) -> float:
    """Between 0 and 1: how strongly the two sides differ, scaled so that a longer candidate
    outranks a shorter one of the same contrast."""
    border = float(np.hypot.reduce(step / samples)) / _COLOUR_RANGE
    line = float(np.hypot.reduce(ridge / samples)) / _COLOUR_RANGE
    contrast = min(1.0, max(border, _RIDGE_WEIGHT * line))
    return coords.round_cells(contrast * length_cells / (length_cells + _LENGTH_SCALE))


# ------------------------------------------------------------ step 6: units and ranking

type _Ends = tuple[float, float, float, float]


@dataclass(frozen=True)
class _Unit:
    """What is ranked and cut as a whole: one straight candidate, or one chain."""

    strength: float
    members: tuple[_Ends, ...]
    """Each member's ends in cells, rounded: (ax, ay, bx, by)."""
    member_strengths: tuple[float, ...]
    chain: bool
    closed: bool


def _to_cells(points: _Floats, window: _Window, grid: Grid) -> list[tuple[float, float]]:
    return [
        coords.round_cells_pair(
            coords.px_to_cells((float(x) + window.x0, float(y) + window.y0), grid)
        )
        for x, y in points.tolist()
    ]


def _length(ends: _Ends) -> float:
    return math.hypot(ends[2] - ends[0], ends[3] - ends[1])


def _straight_units(
    segments: _Floats, sampler: _Sampler, window: _Window, grid: Grid, min_length: float
) -> list[_Unit]:
    step, ridge, samples = sampler.measure(segments)
    units: dict[_Ends, _Unit] = {}
    for index in range(len(segments)):
        a, b = sorted(_to_cells(segments[index].reshape(2, 2), window, grid))
        ends = (*a, *b)
        length = _length(ends)
        if length < min_length or length == 0 or ends in units:
            continue
        strength = _strength(step[index], ridge[index], float(samples[index]), length)
        units[ends] = _Unit(strength, (ends,), (strength,), chain=False, closed=False)
    return list(units.values())


def _chain_units(
    curves: list[_Curve],
    sampler: _Sampler,
    window: _Window,
    grid: Grid,
    min_length: float,
    duplicate_px: float,
) -> list[_Unit]:
    scored: list[tuple[_Unit, _Curve]] = []
    for curve in curves:
        corners = _to_cells(curve.vertices, window, grid)
        members = tuple((*a, *b) for a, b in itertools.pairwise(corners) if a != b)
        total = sum(_length(ends) for ends in members)
        if len(members) < 2 or len(members) != len(corners) - 1 or total < min_length:
            continue
        segments = np.hstack([curve.vertices[:-1], curve.vertices[1:]])
        step, ridge, samples = sampler.measure(segments)
        strengths = tuple(
            _strength(step[i], ridge[i], float(samples[i]), _length(ends))
            for i, ends in enumerate(members)
        )
        strength = _strength(step.sum(axis=0), ridge.sum(axis=0), float(samples.sum()), total)
        scored.append((_Unit(strength, members, strengths, chain=True, closed=curve.closed), curve))
    return _drop_covered_chains(scored, window, duplicate_px)


def _drop_covered_chains(
    scored: list[tuple[_Unit, _Curve]], window: _Window, duplicate_px: float
) -> list[_Unit]:
    """Chains, without any that runs its whole length along a stronger one: the same edge
    found twice (step 5)."""
    covered = np.zeros(window.inside.shape, dtype=np.uint8)
    height, width = covered.shape
    thickness = 2 * max(1, round(duplicate_px)) + 1
    kept: list[_Unit] = []
    for unit, curve in sorted(scored, key=lambda pair: _rank_key(pair[0])):
        along = np.vstack([curve.vertices, (curve.vertices[:-1] + curve.vertices[1:]) / 2])
        xs = np.clip(np.rint(along[:, 0]), 0, width - 1).astype(np.int64)
        ys = np.clip(np.rint(along[:, 1]), 0, height - 1).astype(np.int64)
        if covered[ys, xs].all():
            continue
        outline = np.rint(curve.vertices).astype(np.int32).reshape(-1, 1, 2)
        cv2.polylines(covered, [outline], False, 1, thickness=thickness)
        kept.append(unit)
    return kept


def _rank_key(unit: _Unit) -> tuple[float, tuple[_Ends, ...]]:
    return (-unit.strength, unit.members)


def _rank(units: list[_Unit]) -> list[_Unit]:
    """Strongest first; equal strengths in order of position, so the order is always the
    same."""
    return sorted(units, key=_rank_key)


def _cut(ranked: list[_Unit], max_candidates: int) -> list[_Unit]:
    """The strongest units holding at most ``max_candidates`` candidates between them. A
    chain that does not fit in what is left is left out whole (FR-048), and weaker units
    that do fit follow."""
    kept: list[_Unit] = []
    used = 0
    for unit in ranked:
        if used + len(unit.members) <= max_candidates:
            kept.append(unit)
            used += len(unit.members)
    return kept


# --------------------------------------------------------------- identifiers and output


def _digest(prefix: str, text: str, taken: set[str]) -> str:
    """``prefix`` and 8 hexadecimal digits of the SHA-256 of ``text``. Should two texts in
    one result ever share those digits, the later one is hashed again with a counter, so
    identifiers stay unique within a result (FR-026)."""
    attempt = 0
    while True:
        salted = text if attempt == 0 else f"{text}#{attempt}"
        identifier = prefix + hashlib.sha256(salted.encode("ascii")).hexdigest()[:8]
        if identifier not in taken:
            taken.add(identifier)
            return identifier
        attempt += 1


def _output(units: list[_Unit], total_found: int) -> DetectSegmentsOutput:
    """Units as candidates and chains, with identifiers derived from their content
    (data-model.md "Identifier rules")."""
    decimals = config.ROUND_CELLS_DECIMALS
    taken: set[str] = set()
    candidates: list[Candidate] = []
    chains: list[Chain] = []
    for unit in units:
        member_ids = [
            _digest("c-", ",".join(f"{value:.{decimals}f}" for value in ends), taken)
            for ends in unit.members
        ]
        chain_id = _digest("ch-", ",".join(member_ids), taken) if unit.chain else None
        for index, (ends, strength, member_id) in enumerate(
            zip(unit.members, unit.member_strengths, member_ids, strict=True)
        ):
            candidates.append(
                Candidate(
                    id=member_id,
                    a=GridPoint(x=ends[0], y=ends[1]),
                    b=GridPoint(x=ends[2], y=ends[3]),
                    strength=strength,
                    chain_id=chain_id,
                    chain_index=index if unit.chain else None,
                )
            )
        if chain_id is not None:
            chains.append(
                Chain(
                    id=chain_id,
                    strength=unit.strength,
                    closed=unit.closed,
                    candidate_ids=member_ids,
                )
            )
    return DetectSegmentsOutput(
        candidates=candidates,
        chains=chains,
        truncated=total_found > len(candidates),
        total_found=total_found,
    )


# ============================================================================== merging
#
# Works on the walls' own coordinates and emits no coordinate of its own: a merged wall runs
# between two ends the caller supplied. Nothing is rounded, so there is nothing a second merge
# could see differently from the first.


type _Extent = tuple[float, float, float, float]
"""A bounding box: least x, least y, greatest x, greatest y, in cells."""

_NEAR_MARGIN: Final = 1e-6
"""Added to every distance asked of ``_Near``, in cells, so that rounding in the bounding
boxes can only add a candidate, never lose one."""


def _extent(a: _Point, b: _Point) -> _Extent:
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))


class _Near:
    """Which of a fixed list of segments or points may lie within a distance of a box, found
    with Shapely's STRtree over their bounding boxes.

    The answer is a superset: everything within the distance is in it, and so may a few
    things that are not. It only spares the exact test from looking at everything else: every
    decision is still made by that test, on the coordinates themselves, and so is the same as
    when every pair is tested. Indices are returned in increasing order.
    """

    def __init__(self, extents: Sequence[_Extent]) -> None:
        self._tree = shapely.STRtree(
            [
                shapely.Point(x0, y0)
                if (x0, y0) == (x1, y1)
                else shapely.LineString([(x0, y0), (x1, y1)])
                for x0, y0, x1, y1 in extents
            ]
        )
        self._extents = extents

    def around(self, extent: _Extent, distance: float) -> list[int]:
        """The indices of the items whose bounding box is within ``distance`` of ``extent``."""
        d = distance + _NEAR_MARGIN
        x0, y0, x1, y1 = extent
        found = self._tree.query(shapely.box(x0 - d, y0 - d, x1 + d, y1 + d))
        return sorted(int(index) for index in found)

    def pairs(self, distance: float) -> list[tuple[int, int]]:
        """Every pair ``(i, j)``, ``i < j``, of items whose bounding boxes are within
        ``distance`` of each other, in increasing order."""
        if not self._extents:
            return []
        d = distance + _NEAR_MARGIN
        bounds = np.asarray(self._extents, dtype=np.float64)
        boxes = shapely.box(bounds[:, 0] - d, bounds[:, 1] - d, bounds[:, 2] + d, bounds[:, 3] + d)
        queried, found = self._tree.query(boxes)
        return sorted({(int(i), int(j)) for i, j in zip(queried, found, strict=True) if i < j})


@dataclass
class _Piece:
    """A wall while it is being merged."""

    id: str
    a: _Point
    b: _Point
    sources: list[str]


def merge_segments(
    geometry: GeometrySet,
    gap_tolerance: float = config.MERGE_GAP_TOLERANCE,
    offset_tolerance: float = config.MERGE_OFFSET_TOLERANCE,
    angle_tolerance_deg: float = config.MERGE_ANGLE_TOLERANCE_DEG,
) -> MergeSegmentsOutput:
    """Walls that lie on one line and overlap or nearly touch, as one wall each (FR-028).

    Two walls are on one line when their directions differ by at most ``angle_tolerance_deg``
    and both ends of the shorter lie within ``offset_tolerance`` cells of the longer one's
    line. They merge when, along that line, they overlap or the gap between them is at most
    ``gap_tolerance`` cells. The merged wall runs between the two ends furthest apart, takes
    the smallest of its sources' identifiers, compared as text, and points the way that
    source did.

    Walls merge two at a time until no two qualify, so a piece that bridges two others brings
    all three together, while the pieces of a curve, each on one line with the next but not
    with the whole, are not flattened into one wall. Walls are taken in order of identifier,
    so the result does not depend on the order of the input, and merging a merged set changes
    nothing.

    Only walls merge, and only with walls: doors and lights are returned as given (FR-036).
    Every list in the result is ordered by identifier. Provenance names, for every output
    item, the input items it came from, and lists each wall merged away with the wall it went
    into (FR-037).
    """
    sine = math.sin(math.radians(angle_tolerance_deg))
    pieces = [
        _Piece(wall.id, (wall.a.x, wall.a.y), (wall.b.x, wall.b.y), [wall.id])
        for wall in sorted(geometry.walls, key=lambda wall: wall.id)
    ]
    # Two walls on one line that overlap or nearly touch are within this distance of each
    # other: a point of the shorter lies within the gap along, and the offset across, the
    # longer.
    reach = max(gap_tolerance, 0.0) + offset_tolerance + _EPSILON
    merged_any = True
    while merged_any:
        merged_any = False
        # Only a keeper changes during a pass, and a keeper only looks at later pieces, so
        # the index, built from the pieces as the pass begins, holds every later piece as it
        # is.
        near = _Near([_extent(piece.a, piece.b) for piece in pieces])
        alive = [True] * len(pieces)
        for first, keeper in enumerate(pieces):
            if not alive[first]:
                continue
            # `pieces` is in identifier order, so `keeper` has the smallest identifier of
            # any pair it forms with a later piece. It merges with the first later piece on
            # its line, then looks again from the start, as it has grown.
            while True:
                partner = next(
                    (
                        index
                        for index in near.around(_extent(keeper.a, keeper.b), reach)
                        if index > first
                        and alive[index]
                        and _on_one_line(
                            keeper, pieces[index], gap_tolerance, offset_tolerance, sine
                        )
                    ),
                    None,
                )
                if partner is None:
                    break
                other = pieces[partner]
                keeper.a, keeper.b = _span(keeper, other)
                keeper.sources.extend(other.sources)
                alive[partner] = False
                merged_any = True
        pieces = [piece for piece, live in zip(pieces, alive, strict=True) if live]

    given = {wall.id: wall for wall in geometry.walls}
    walls = [
        given[piece.id]
        if len(piece.sources) == 1
        else Wall(id=piece.id, a=_grid_point(piece.a), b=_grid_point(piece.b))
        for piece in pieces
    ]
    sources = {piece.id: sorted(piece.sources) for piece in pieces}
    removed = [
        Removal(id=source, kind="wall", reason="merged_into", into=piece.id)
        for piece in pieces
        for source in piece.sources
        if source != piece.id
    ]
    return MergeSegmentsOutput(
        geometry=_geometry_set(walls, geometry.doors, geometry.lights),
        provenance=_provenance(
            [
                Derivation(
                    id=wall.id,
                    kind="wall",
                    sources=sources[wall.id],
                    change="merged" if len(sources[wall.id]) > 1 else "unchanged",
                )
                for wall in walls
            ]
            + [_unchanged(door.id, "door") for door in geometry.doors]
            + [_unchanged(light.id, "light") for light in geometry.lights],
            removed,
        ),
    )


def _on_one_line(p: _Piece, q: _Piece, gap: float, offset: float, sine: float) -> bool:
    """Whether two walls lie on one line and overlap or nearly touch. The answer is the same
    whichever is given first: the longer decides where the line is, ties going by position."""
    longer, shorter = sorted((p, q), key=_longest_first)
    ax, ay = longer.a
    dx, dy = longer.b[0] - ax, longer.b[1] - ay
    length = math.hypot(dx, dy)
    ux, uy = dx / length, dy / length
    ex, ey = shorter.b[0] - shorter.a[0], shorter.b[1] - shorter.a[1]
    if abs(ux * ey - uy * ex) > (sine + _EPSILON) * math.hypot(ex, ey):
        return False
    along: list[float] = []
    for x, y in (shorter.a, shorter.b):
        if abs(ux * (y - ay) - uy * (x - ax)) > offset + _EPSILON:
            return False
        along.append(ux * (x - ax) + uy * (y - ay))
    return min(along) <= length + gap + _EPSILON and max(along) >= -gap - _EPSILON


def _longest_first(piece: _Piece) -> tuple[float, _Point, _Point]:
    length = math.hypot(piece.b[0] - piece.a[0], piece.b[1] - piece.a[1])
    return (-length, min(piece.a, piece.b), max(piece.a, piece.b))


def _span(keeper: _Piece, other: _Piece) -> tuple[_Point, _Point]:
    """The two of the walls' four ends that are furthest apart, pointing the way ``keeper``
    does. Ties go to the pair that comes first by position."""
    ends = sorted({keeper.a, keeper.b, other.a, other.b})
    a, b = max(
        itertools.combinations(ends, 2),
        key=lambda pair: math.hypot(pair[1][0] - pair[0][0], pair[1][1] - pair[0][1]),
    )
    forward = (b[0] - a[0]) * (keeper.b[0] - keeper.a[0]) + (b[1] - a[1]) * (
        keeper.b[1] - keeper.a[1]
    )
    return (b, a) if forward < 0 else (a, b)


# ============================================================================== joining
#
# Two steps, repeated until neither has anything to do:
#
#   1. _join_groups          ends within the tolerance of each other, grouped transitively,
#                            all moved to one point
#   2. _move_onto_segments   an end within the tolerance of the length of another segment,
#                            moved onto it
#
# Both steps take items in order of identifier, never in the order of the input, and step 1
# reads every position before it moves anything, so the result is the same whichever end
# comes first in the input. Step 1 runs
# until it finds nothing, and every time it finds something there are fewer distinct end
# positions than before, so it ends, and when it ends no two ends are within the tolerance of
# each other without coinciding (SC-007). Step 2 can bring an end within reach of another, so
# step 1 always runs again after it.
#
# A position the tool computes is rounded to output precision when it is computed
# (research.md R10); a coordinate that does not change is passed on exactly as given, which
# is what keeps a horizontal or vertical wall exactly horizontal or vertical.

_MAX_ONTO_ROUNDS: Final = 64
"""Step 2 runs at most this many times: a backstop, since step 2 refuses the moves that would
make items chase each other. Step 1 still finishes after the last round, so SC-007 holds
regardless."""
_ON_SEGMENT: Final = 10.0**-config.ROUND_CELLS_DECIMALS
"""An end this close to a segment, in cells, is on it: the precision of an output position."""

type _End = tuple[str, int]
"""One end of a wall or door: the item's identifier, and 0 for ``a`` or 1 for ``b``."""


def join_endpoints(
    geometry: GeometrySet, tolerance: float = config.JOIN_TOLERANCE
) -> JoinEndpointsOutput:
    """Wall and door ends within ``tolerance`` cells of each other, moved to one shared
    position, and ends within ``tolerance`` of another wall or door, moved onto it.

    Ends are grouped transitively: when A is near B and B near C, all three join, whether or
    not A is near C (FR-029). Where a group meets (FR-057):

    - two ends: where the lines of their two items cross, if that point is within the
      tolerance of both ends, so that each item keeps its direction; otherwise, and when the
      lines are parallel, the midpoint between the two ends;
    - three or more ends: their average position.

    An end still within the tolerance of another item's length is then moved to the nearest
    point on that item (FR-030). Both steps repeat until neither applies. Afterwards no two
    ends are closer than the tolerance without being at exactly the same position (SC-007).
    That holds for the two ends of one item as well, so an item shorter than the tolerance
    collapses. An item left with no length is removed and reported in ``removed`` as
    ``zero_length``.

    Walls stay walls and doors stay doors; lights are returned as given (FR-036). An item no
    end of which moved is returned exactly as given. Every list in the result is ordered by
    identifier, and the result does not depend on the order of the input. Provenance says,
    for every output item, whether it moved (FR-037).
    """
    reach = tolerance + _EPSILON
    segments = sorted([*geometry.walls, *geometry.doors], key=lambda item: item.id)
    ends: dict[str, list[_Point]] = {
        item.id: [(item.a.x, item.a.y), (item.b.x, item.b.y)] for item in segments
    }
    rests_on: dict[str, set[str]] = {}
    rounds = 0
    while True:
        while _join_groups(ends, reach):
            pass
        if rounds == _MAX_ONTO_ROUNDS or not _move_onto_segments(ends, reach, rests_on):
            break
        rounds += 1

    walls: list[Wall] = []
    doors: list[Door] = []
    derived = [_unchanged(light.id, "light") for light in geometry.lights]
    removed: list[Removal] = []
    for item in segments:
        kind: Literal["wall", "door"] = "wall" if isinstance(item, Wall) else "door"
        if item.id not in ends:
            removed.append(Removal(id=item.id, kind=kind, reason="zero_length"))
            continue
        a, b = (_grid_point(end) for end in ends[item.id])
        moved = a != item.a or b != item.b
        after = item.model_copy(update={"a": a, "b": b}) if moved else item
        if isinstance(after, Wall):
            walls.append(after)
        else:
            doors.append(after)
        derived.append(
            Derivation(
                id=item.id, kind=kind, sources=[item.id], change="moved" if moved else "unchanged"
            )
        )
    return JoinEndpointsOutput(
        geometry=_geometry_set(walls, doors, geometry.lights),
        provenance=_provenance(derived, removed),
    )


def _join_groups(ends: dict[str, list[_Point]], reach: float) -> bool:
    """Step 1, once: every group of ends within ``reach`` of each other moved to one point,
    and items left with no length dropped from ``ends``. False when no end moved."""
    keys: list[_End] = [(item_id, index) for item_id in ends for index in (0, 1)]
    at = [ends[item_id][index] for item_id, index in keys]
    group = list(range(len(keys)))

    def root(i: int) -> int:
        while group[i] != i:
            group[i] = group[group[i]]
            i = group[i]
        return i

    # The groups do not depend on the order the pairs are taken in: each is every end
    # connected to the others, and its root its smallest index.
    for i, j in _Near([(x, y, x, y) for x, y in at]).pairs(reach):
        if at[i] == at[j] or math.hypot(at[i][0] - at[j][0], at[i][1] - at[j][1]) <= reach:
            # The smaller index becomes the root, so members are found in identifier order.
            low, high = sorted((root(i), root(j)))
            group[high] = low

    members: dict[int, list[int]] = {}
    for i in range(len(keys)):
        members.setdefault(root(i), []).append(i)

    moved = False
    for indices in members.values():
        if len({at[i] for i in indices}) == 1:
            continue
        target = _meeting_point([keys[i] for i in indices], ends, reach)
        for i in indices:
            item_id, index = keys[i]
            ends[item_id][index] = target
        moved = True
    _drop_zero_length(ends)
    return moved


def _meeting_point(group: list[_End], ends: dict[str, list[_Point]], reach: float) -> _Point:
    """Where the ends of one group meet (FR-057). ``group`` is in identifier order, and the
    positions are summed exactly, so the point does not depend on the order of the input."""
    points = [ends[item_id][index] for item_id, index in group]
    if len(group) == 2 and group[0][0] != group[1][0]:
        (first, i), (second, j) = group
        crossing = _crossing(points[0], ends[first][1 - i], points[1], ends[second][1 - j])
        if crossing is not None and all(
            math.hypot(crossing[0] - x, crossing[1] - y) <= reach for x, y in points
        ):
            return crossing
    return (_mean([x for x, _ in points]), _mean([y for _, y in points]))


def _mean(values: list[float]) -> float:
    """The average, rounded for output; a value they all share is returned as it is."""
    if all(value == values[0] for value in values):
        return values[0]
    return coords.round_cells(math.fsum(values) / len(values))


def _crossing(p: _Point, p_far: _Point, q: _Point, q_far: _Point) -> _Point | None:
    """Where the line through ``p`` and ``p_far`` crosses the line through ``q`` and
    ``q_far``; None when they are parallel. A coordinate a vertical or horizontal line fixes
    is taken from that line as it is, so the line stays exactly vertical or horizontal."""
    dx, dy = p[0] - p_far[0], p[1] - p_far[1]
    ex, ey = q[0] - q_far[0], q[1] - q_far[1]
    cross = dx * ey - dy * ex
    if abs(cross) <= _EPSILON * math.hypot(dx, dy) * math.hypot(ex, ey):
        return None
    t = ((q[0] - p[0]) * ey - (q[1] - p[1]) * ex) / cross
    if dx == 0:
        x = p[0]
    elif ex == 0:
        x = q[0]
    else:
        x = coords.round_cells(p[0] + t * dx)
    if dy == 0:
        y = p[1]
    elif ey == 0:
        y = q[1]
    else:
        y = coords.round_cells(p[1] + t * dy)
    return (x, y)


def _move_onto_segments(
    ends: dict[str, list[_Point]], reach: float, rests_on: dict[str, set[str]]
) -> bool:
    """Step 2, once: every end within ``reach`` of another item's length moved to the nearest
    point of the nearest such item (the smaller identifier when two are equally near). False
    when no end moved.

    Ends that share a position move together, so a corner stays a corner. Two kinds of end
    are left where they are:

    - an end that already lies on another item, even when a second item is within reach: it
      has no gap to close, and between two items that meet at a narrow angle the only point
      on both may be far away;
    - an end whose move would make two items rest on each other, directly or through others.
      ``rests_on`` records, for the whole call, which items have an end on which. When A ends
      on B and an end of B is near A, moving it would tilt B and lift A off it, and the two
      would chase each other until they collapsed. The pocket between them is closed where A
      meets B, so nothing is left open.

    Positions are taken in identifier order and each sees the moves made before it. Runs only
    when step 1 has nothing left to do, so an end that is near another item is near its
    length and not near either of its ends.
    """
    sharing: dict[_Point, list[_End]] = {}
    for item_id, pair in ends.items():
        for index, point in enumerate(pair):
            sharing.setdefault(point, []).append((item_id, index))

    # The items as they are now. An item that a move changes is looked at whatever the
    # index says. Which items are looked at, and in what order, does not change a decision:
    # an end rests if any item is close enough, and moves to the nearest by distance, then
    # identifier.
    item_ids = list(ends)
    near = _Near([_extent(*ends[item_id]) for item_id in item_ids])
    search: Final = max(reach, _ON_SEGMENT)
    changed: set[str] = set()

    def nearby(point: _Point) -> list[str]:
        found = {item_ids[k] for k in near.around((*point, *point), search)}
        return sorted(found | changed)

    # What rests on what before anything moves, so that no move depends on which of two
    # items comes first.
    for point, group in sharing.items():
        own = {item_id for item_id, _ in group}
        for other_id in nearby(point):
            a, b = ends[other_id]
            if other_id not in own and _nearest_on_segment(point, a, b)[0] <= _ON_SEGMENT:
                for item_id in own:
                    rests_on.setdefault(item_id, set()).add(other_id)

    moved = False
    for point, group in sharing.items():
        own = {item_id for item_id, _ in group}
        within: list[tuple[float, str, _Point]] = []
        resting = False
        for other_id in nearby(point):
            a, b = ends[other_id]
            if other_id in own or a == b:
                # Its own item, or one an earlier move in this pass left with no length.
                continue
            distance, nearest = _nearest_on_segment(point, a, b)
            if distance <= _ON_SEGMENT:
                resting = True
                break
            if distance <= reach:
                within.append((distance, other_id, nearest))
        if resting:
            continue
        for _, other_id, nearest in sorted(within):
            if any(_rests_on(rests_on, other_id, item_id) for item_id in own):
                continue
            for item_id, index in group:
                ends[item_id][index] = nearest
                rests_on.setdefault(item_id, set()).add(other_id)
                changed.add(item_id)
            moved = True
            break
    _drop_zero_length(ends)
    return moved


def _rests_on(rests_on: dict[str, set[str]], item_id: str, host_id: str) -> bool:
    """Whether ``item_id`` rests on ``host_id``, directly or through other items."""
    seen: set[str] = set()
    pending = [item_id]
    while pending:
        current = pending.pop()
        if current == host_id:
            return True
        if current not in seen:
            seen.add(current)
            pending.extend(rests_on.get(current, ()))
    return False


def _nearest_on_segment(point: _Point, a: _Point, b: _Point) -> tuple[float, _Point]:
    """The distance from ``point`` to the segment, and the nearest point on it, rounded for
    output except for a coordinate the segment fixes by being vertical or horizontal."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    ux, uy = dx / length, dy / length
    along = ux * (point[0] - a[0]) + uy * (point[1] - a[1])
    if along <= 0:
        return (math.hypot(point[0] - a[0], point[1] - a[1]), a)
    if along >= length:
        return (math.hypot(point[0] - b[0], point[1] - b[1]), b)
    x, y = a[0] + along * ux, a[1] + along * uy
    distance = math.hypot(point[0] - x, point[1] - y)
    return (
        distance,
        (a[0] if dx == 0 else coords.round_cells(x), a[1] if dy == 0 else coords.round_cells(y)),
    )


def _drop_zero_length(ends: dict[str, list[_Point]]) -> None:
    for item_id in [item_id for item_id, (a, b) in ends.items() if a == b]:
        del ends[item_id]


# --------------------------------------------------------------------------- clip_geometry
#
# The rectangle's edges are taken at output precision (research.md R10), and it is closed: a
# point on its edge is inside. A wall or door is cut with the
# Liang-Barsky method, which finds where along the item it enters and leaves the rectangle.
# A rectangle cuts a segment into at most one piece, so the piece keeps the item's
# identifier (data-model.md "Identifier rules"). A cut end gets the edge's own coordinate
# exactly, and the other coordinate rounded and then held within the rectangle, so every
# output point lies inside it however the rounding falls. An end that was inside is kept as
# given, as is a coordinate that does not change along the item.

type _Bounds = tuple[float, float, float, float]
"""The area's left, top, right and bottom, in cells."""
type _Edge = tuple[int, float]
"""One edge of the area: the axis it fixes, 0 for x or 1 for y, and its coordinate there."""


def clip_geometry(geometry: GeometrySet, area: GridRect) -> ClipGeometryOutput:
    """Only the geometry inside ``area``, with walls and doors that cross its edge cut there
    and lights outside it removed (FR-031).

    The area's edges are taken at output precision, 6 decimals, and the area is closed, so
    an item on its edge is inside. An item wholly inside is returned exactly as given, and
    every coordinate the tool computes is at output precision.

    A wall or door that crosses the edge is cut where it crosses, keeps its
    identifier, its direction and, for a door, its state. One with no point inside is
    removed as ``outside_area``; one left with no length, because it only meets the area at a
    point or because its part inside is shorter than the output precision, is removed as
    ``zero_length``. A light is kept, unchanged, when its position is inside; its range does
    not count.

    Walls stay walls and doors stay doors (FR-036). Every list in the result is ordered by
    identifier, so it does not depend on the order of the input, and clipping a clipped set
    changes nothing. Provenance gives every output item as ``unchanged`` or ``cut`` and every
    removed item with its reason (FR-037).
    """
    # The area's edges at output precision. The far edges are sums, and a sum of two values
    # at 6 decimals is not always the float nearest the 6-decimal value the caller meant:
    # 0.000001 + 0.100001 is 0.10000200000000001. A cut end takes its coordinate from an
    # edge, so an unrounded edge would put it off output precision, and
    # ``translate_geometry`` would not bring it back exactly.
    bounds = (
        coords.round_cells(area.x),
        coords.round_cells(area.y),
        coords.round_cells(area.x + area.width),
        coords.round_cells(area.y + area.height),
    )
    walls: list[Wall] = []
    doors: list[Door] = []
    lights: list[Light] = []
    derived: list[Derivation] = []
    removed: list[Removal] = []
    for item in [*geometry.walls, *geometry.doors]:
        kind: Literal["wall", "door"] = "wall" if isinstance(item, Wall) else "door"
        a, b = (item.a.x, item.a.y), (item.b.x, item.b.y)
        piece = _clip_segment(a, b, bounds)
        if piece is None or piece[0] == piece[1]:
            reason = "outside_area" if piece is None else "zero_length"
            removed.append(Removal(id=item.id, kind=kind, reason=reason))
            continue
        cut = piece != (a, b)
        after = (
            item.model_copy(update={"a": _grid_point(piece[0]), "b": _grid_point(piece[1])})
            if cut
            else item
        )
        if isinstance(after, Wall):
            walls.append(after)
        else:
            doors.append(after)
        derived.append(
            Derivation(
                id=item.id, kind=kind, sources=[item.id], change="cut" if cut else "unchanged"
            )
        )
    for lamp in geometry.lights:
        if _inside((lamp.position.x, lamp.position.y), bounds):
            lights.append(lamp)
            derived.append(_unchanged(lamp.id, "light"))
        else:
            removed.append(Removal(id=lamp.id, kind="light", reason="outside_area"))
    return ClipGeometryOutput(
        geometry=_geometry_set(walls, doors, lights),
        provenance=_provenance(derived, removed),
    )


def _inside(point: _Point, bounds: _Bounds) -> bool:
    left, top, right, bottom = bounds
    return left <= point[0] <= right and top <= point[1] <= bottom


def _clip_segment(a: _Point, b: _Point, bounds: _Bounds) -> tuple[_Point, _Point] | None:
    """The part of the segment from ``a`` to ``b`` inside ``bounds``, in the same direction,
    or None when no point of it is inside. The part may have no length."""
    if _inside(a, bounds) and _inside(b, bounds):
        return a, b
    left, top, right, bottom = bounds
    # Both ends beyond one edge: decided on the coordinates themselves, which is exact, as
    # the parameters below are not when an end is beyond the edge by a tiny amount.
    if (
        max(a[0], b[0]) < left
        or min(a[0], b[0]) > right
        or max(a[1], b[1]) < top
        or min(a[1], b[1]) > bottom
    ):
        return None
    dx, dy = b[0] - a[0], b[1] - a[1]
    enter, leave = 0.0, 1.0
    enter_edge: _Edge | None = None
    leave_edge: _Edge | None = None
    # Each edge as (rate at which the item moves towards outside it, room inside it at `a`).
    for p, q, edge in (
        (-dx, a[0] - left, (0, left)),
        (dx, right - a[0], (0, right)),
        (-dy, a[1] - top, (1, top)),
        (dy, bottom - a[1], (1, bottom)),
    ):
        if p == 0:
            if q < 0:
                return None
            continue
        t = q / p
        if p < 0 and t > enter:
            enter, enter_edge = t, edge
        elif p > 0 and t < leave:
            leave, leave_edge = t, edge
    if enter > leave:
        return None
    start = a if enter_edge is None else _on_edge(a, (dx, dy), enter, enter_edge, bounds)
    end = b if leave_edge is None else _on_edge(a, (dx, dy), leave, leave_edge, bounds)
    # An end kept as given can lie outside by less than the arithmetic above can see (its
    # parameter comes out as exactly 0 or 1); it is pulled onto the edge.
    start, end = _held_inside(start, bounds), _held_inside(end, bounds)
    # A piece with no extent along the item, or one that rounding has turned round, is no
    # piece at all.
    if enter == leave or (end[0] - start[0]) * dx + (end[1] - start[1]) * dy <= 0:
        return start, start
    return start, end


def _held_inside(point: _Point, bounds: _Bounds) -> _Point:
    left, top, right, bottom = bounds
    return (min(right, max(left, point[0])), min(bottom, max(top, point[1])))


def _on_edge(a: _Point, step: _Point, t: float, edge: _Edge, bounds: _Bounds) -> _Point:
    """The point ``a + t * step`` lying on ``edge``: the edge's coordinate exactly, the other
    rounded and held within the area, or copied from ``a`` if the item does not move along
    it."""
    axis, value = edge
    other = 1 - axis
    low, high = bounds[other], bounds[other + 2]
    along = (
        a[other]
        if step[other] == 0
        else min(high, max(low, coords.round_cells(a[other] + t * step[other])))
    )
    return (value, along) if axis == 0 else (along, value)


# ---------------------------------------------------------------------- translate_geometry
#
# Positions move in whole millionths of a cell, the output precision (research.md R10). Each
# coordinate, and the origin, becomes a whole number of millionths, taken from the float's
# exact value; the shift is whole-number arithmetic; and the result is divided back, which
# Python rounds correctly. Taking a whole number away and adding it back is exact, so for
# positions at the output precision, which is every position a tool returns, either round
# trip gives back the input exactly. Floating-point arithmetic would not:
# (0.1 - 17.333333) + 17.333333 is 0.10000000000000142.

_MILLIONTHS: Final = 10**config.ROUND_CELLS_DECIMALS


def translate_geometry(
    geometry: GeometrySet,
    area_origin: GridPoint,
    direction: Literal["area_to_map", "map_to_area"],
) -> GeometrySet:
    """The geometry moved between an area's own coordinates, measured from its top-left
    corner ``area_origin``, and whole-map coordinates (FR-032).

    ``map_to_area`` takes the origin away from every position and ``area_to_map`` adds it.
    Positions in the result are rounded to 6 decimals, and ``map_to_area`` followed by
    ``area_to_map`` with the same origin, or the reverse, returns any input at that precision
    exactly. Identifiers, kinds, door states and light ranges, colours and intensities are
    unchanged (FR-036, FR-068), and every list is ordered by identifier.

    Raises ``InvalidInput`` for a coordinate that is not a finite number, and for a wall or
    door shorter than the output precision, whose two ends would round to one point.
    """
    sign = -1 if direction == "map_to_area" else 1
    shift = (
        sign * _millionths(area_origin.x, "area_origin"),
        sign * _millionths(area_origin.y, "area_origin"),
    )

    def move(point: GridPoint) -> GridPoint:
        return GridPoint(
            x=(_millionths(point.x, "geometry") + shift[0]) / _MILLIONTHS,
            y=(_millionths(point.y, "geometry") + shift[1]) / _MILLIONTHS,
        )

    walls: list[Wall] = []
    doors: list[Door] = []
    for item in [*geometry.walls, *geometry.doors]:
        a, b = move(item.a), move(item.b)
        if a == b:
            kind = "wall" if isinstance(item, Wall) else "door"
            raise InvalidInput(
                f"{kind} '{item.id}' is shorter than {1 / _MILLIONTHS} cell, the precision of "
                "output positions, so its two ends would become one point",
                field="geometry",
                accepted=f"walls and doors at least {1 / _MILLIONTHS} cell long",
                remedy=f"Remove {kind} '{item.id}' or lengthen it",
            )
        if isinstance(item, Wall):
            walls.append(item.model_copy(update={"a": a, "b": b}))
        else:
            doors.append(item.model_copy(update={"a": a, "b": b}))
    lights = [lamp.model_copy(update={"position": move(lamp.position)}) for lamp in geometry.lights]
    return _geometry_set(walls, doors, lights)


def _millionths(value: float, field: str) -> int:
    """The value as a whole number of millionths of a cell, rounded half to even from the
    float's exact value."""
    if not math.isfinite(value):
        raise InvalidInput(
            f"a coordinate is {value}; coordinates must be finite numbers",
            field=field,
            accepted="finite numbers, in cells",
        )
    return round(Decimal(value) * _MILLIONTHS)


# --------------------------------------------------------------------------- combine_areas
#
# Three steps, each of which takes items in order of identifier, never in the order of the
# request, so the result is the same whatever order the areas and their items arrive in:
#
#   1. _keep_once        an item that another area also holds is kept once (FR-035)
#   2. merge_segments    walls that continue each other become one wall (FR-034); a door cut
#                        by two areas becomes one door again
#   3. join_endpoints    ends left a little apart where two areas meet are brought together
#
# Steps 2 and 3 are the tools an agent runs on each area before combining (data-model.md
# "Flow"), run once more on the whole map, where the only work left for them is across the
# borders between areas. The areas' rectangles are not consulted: whether two items are one
# is decided by where the items are, and an item belongs to the area whose list it is in.

type _Item = Wall | Door | Light


@dataclass
class _Trail:
    """Where every input item went, while areas are combined."""

    sources: dict[str, list[str]]
    """For each item still present, the input items it came from, itself included."""
    removed: dict[str, Removal] = field(default_factory=dict[str, Removal])

    def absorb(
        self,
        survivor: _Item,
        gone_id: str,
        reason: Literal["duplicate", "merged_into"],
    ) -> None:
        """``gone_id`` leaves in favour of ``survivor``. An item merged into the survivor
        becomes one of its sources, with everything merged into it earlier; a duplicate does
        not, since nothing of it is kept."""
        for item_id, entry in self.removed.items():
            if entry.into == gone_id:
                self.removed[item_id] = entry.model_copy(update={"into": survivor.id})
        self.removed[gone_id] = Removal(
            id=gone_id, kind=_kind(survivor), reason=reason, into=survivor.id
        )
        gone = self.sources.pop(gone_id)
        if reason == "merged_into":
            self.sources[survivor.id].extend(gone)

    def vanish(self, item: _Item) -> None:
        self.removed[item.id] = Removal(id=item.id, kind=_kind(item), reason="zero_length")
        del self.sources[item.id]


def combine_areas(
    areas: Sequence[AreaGeometry], tolerance: float = config.DUPLICATE_TOLERANCE
) -> CombineAreasOutput:
    """The geometry of several areas, all in map coordinates, as one set (FR-033).

    An item that another area also holds is kept once (FR-035). Two items of one kind from
    different areas are one item when they lie along each other within ``tolerance`` cells:
    both ends of each are within the tolerance of the other wall or door, or, for lights,
    the two positions are within the tolerance. So are a wall or door and a piece of it,
    both ends of which are on it. The one with the smallest identifier, compared as text,
    survives. It is returned exactly as given, unless the other reaches further, as when one
    area holds a wall whole and another holds it cut short: the survivor then runs between
    the ends furthest apart, so nothing of the wall is lost. Items of one area are never
    each other's copies.

    Walls that continue across a border become one wall (FR-034): the walls of all areas are
    merged as ``merge_segments`` merges them, bridging a gap of at most ``tolerance``, and
    the merged wall takes the smallest of its sources' identifiers. Doors are not bridged,
    because two doors that touch are a double door; a door cut by two overlapping areas
    becomes one door again when its two pieces share at least ``tolerance`` of their length.
    Then ends within ``tolerance`` of each other or of another wall or door are brought
    together as ``join_endpoints`` brings them, which closes a corner whose two walls were
    traced in different areas.

    Walls, doors and lights are handled apart and never become one another (FR-036); a door
    keeps its state and a light is never moved. No item is added: every output item carries
    the identifier of an input item of its kind (FR-068). Every list in the result is ordered
    by identifier, and the result does not depend on the order of ``areas`` or of the items
    in them. Provenance gives every output item as ``merged``, with its sources, ``moved`` or
    ``unchanged``, and every other input item as removed: ``duplicate`` or ``merged_into``,
    with the item that survives it, or ``zero_length`` (FR-037).

    Raises ``DuplicateId`` when two items anywhere in ``areas`` share an identifier.
    """
    area_of = _area_of_each_item(areas)
    trail = _Trail({item_id: [item_id] for item_id in area_of})
    # The gap bridged when merging. For doors it is negative, which asks for an overlap:
    # doors that only touch stay two doors.
    wall_gap, door_gap = tolerance, -tolerance
    given = [held.geometry for held in areas]
    walls = _keep_once([w for g in given for w in g.walls], area_of, tolerance, wall_gap, trail)
    doors = _keep_once([d for g in given for d in g.doors], area_of, tolerance, door_gap, trail)
    lights = _keep_once([x for g in given for x in g.lights], area_of, tolerance, 0.0, trail)

    walls = _merged(walls, wall_gap, trail)
    doors = _merged(doors, door_gap, trail)

    joined = join_endpoints(_geometry_set(walls, doors, lights), tolerance)
    moved = {entry.id for entry in joined.provenance.derived if entry.change == "moved"}
    remaining = {entry.id for entry in joined.provenance.derived}
    for item in [*walls, *doors]:
        if item.id not in remaining:
            trail.vanish(item)

    geometry = joined.geometry
    return CombineAreasOutput(
        geometry=geometry,
        provenance=_provenance(
            [
                Derivation(
                    id=item.id,
                    kind=_kind(item),
                    sources=sorted(trail.sources[item.id]),
                    change="merged"
                    if len(trail.sources[item.id]) > 1
                    else "moved"
                    if item.id in moved
                    else "unchanged",
                )
                for item in [*geometry.walls, *geometry.doors, *geometry.lights]
            ],
            list(trail.removed.values()),
        ),
    )


def _area_of_each_item(areas: Sequence[AreaGeometry]) -> dict[str, int]:
    """For every identifier, the position in ``areas`` of the area that holds it. Used only
    to tell whether two items are of one area, which does not depend on that order."""
    area_of: dict[str, int] = {}
    for index, held in enumerate(areas):
        geometry = held.geometry
        for item in (*geometry.walls, *geometry.doors, *geometry.lights):
            if item.id in area_of:
                raise DuplicateId(
                    f"identifier '{item.id}' is used by more than one wall, door or light in "
                    "the areas given; identifiers must be unique across all areas",
                    field="areas",
                    accepted="identifiers unique across the walls, doors and lights of all areas",
                    remedy="Make identifiers unique, for example by prefixing each with the "
                    "name of its area",
                )
            area_of[item.id] = index
    return area_of


def _kind(item: _Item) -> Literal["wall", "door", "light"]:
    if isinstance(item, Wall):
        return "wall"
    return "door" if isinstance(item, Door) else "light"


def _keep_once[T: (Wall, Door, Light)](
    items: list[T], area_of: dict[str, int], tolerance: float, gap: float, trail: _Trail
) -> list[T]:
    """Step 1 for the items of one kind. Items are taken in identifier order, so an item is
    only ever set against items with a smaller identifier, and those survive it.

    An item is set against the items kept from other areas. It is the same item as one of
    them, and is dropped as its duplicate, when

    - it is a piece of that item: both its ends are on it, to the precision of an output
      position, and it reaches no further than the item does; or
    - the two lie along each other within the tolerance, each over its whole length, as two
      tracings of one wall do; for lights, when they are within the tolerance of each other.

    A wall that only passes within the tolerance of another over its own length, as a short
    wall leaving a long one at a shallow angle does, is not that wall.

    Two walls, or two doors, that lie along each other, of which the later reaches past the
    kept one, are both kept when step 2 will make one item of them, because step 2 keeps the
    ends furthest apart: a wall that one area holds whole and another holds cut a little
    short comes back whole, whichever has the smaller identifier. ``gap`` is the gap step 2
    will bridge for this kind.

    When a kept item is a piece of a later one that step 2 will not join it to, as when the
    piece is too short for its direction to mean anything, the kept item takes the later
    one's ends, and so the smallest identifier still survives."""
    reach = tolerance + _EPSILON
    on = min(reach, _ON_SEGMENT)

    def same(kept: T, item: T) -> bool:
        if not _lies_along(item, kept, reach):
            return False
        if _adds_nothing(kept, item) and _lies_along(item, kept, on):
            return True
        return _lies_along(kept, item, reach) and (
            _adds_nothing(kept, item) or not _merging_joins(kept, item, gap)
        )

    ordered = sorted(items, key=lambda item: item.id)
    # Every kept item has the ends of one input item: its own, or those of a later item it
    # took them from. The index holds every input item as given, and `holder` says which
    # kept item now has the shape of each, so it finds every kept item near a new one. Each
    # test that keeps or drops an item needs it within `reach` of the other.
    near = _Near([_item_extent(item) for item in ordered])
    holder: dict[int, str] = {}
    shape_of: dict[str, int] = {}
    # The kept items by identifier, and the order they were kept in: the order of the list
    # the test runs through, and of the result.
    kept: dict[str, T] = {}
    rank: dict[str, int] = {}
    seen_in: dict[str, set[int]] = {}
    for position, item in enumerate(ordered):
        area = area_of[item.id]
        found = [holder[k] for k in near.around(_item_extent(item), reach) if k in holder]
        elsewhere = [
            kept[kept_id]
            for kept_id in sorted(found, key=rank.__getitem__)
            if area not in seen_in[kept_id]
        ]
        whole = next((other for other in elsewhere if same(other, item)), None)
        if whole is not None:
            trail.absorb(whole, item.id, "duplicate")
            continue
        parts = [
            other
            for other in elsewhere
            if _lies_along(other, item, on) and not _merging_joins(other, item, gap)
        ]
        if not parts or isinstance(item, Light):
            kept[item.id] = item
            rank[item.id] = position
            holder[position] = item.id
            shape_of[item.id] = position
            seen_in[item.id] = {area}
            continue
        survivor = parts[0]
        gone = {other.id for other in parts[1:]}
        for gone_id in gone:
            del kept[gone_id]
            del holder[shape_of.pop(gone_id)]
        kept[survivor.id] = survivor.model_copy(update={"a": item.a, "b": item.b})
        del holder[shape_of[survivor.id]]
        holder[position] = survivor.id
        shape_of[survivor.id] = position
        seen_in[survivor.id].add(area)
        for gone_id in sorted(gone):
            seen_in[survivor.id] |= seen_in.pop(gone_id)
            trail.absorb(survivor, gone_id, "merged_into")
        trail.absorb(survivor, item.id, "merged_into")
    return [kept[kept_id] for kept_id in sorted(kept, key=rank.__getitem__)]


def _item_extent(item: _Item) -> _Extent:
    if isinstance(item, Light):
        return (item.position.x, item.position.y, item.position.x, item.position.y)
    return _extent((item.a.x, item.a.y), (item.b.x, item.b.y))


def _as_piece(item: Wall | Door) -> _Piece:
    return _Piece(item.id, (item.a.x, item.a.y), (item.b.x, item.b.y), [item.id])


def _adds_nothing(kept: _Item, item: _Item) -> bool:
    """Whether ``item`` reaches no further than ``kept`` does: the ends furthest apart among
    the two items' four are the two of ``kept``. Always so for lights."""
    if isinstance(kept, Light) or isinstance(item, Light):
        return True
    piece = _as_piece(kept)
    # Compared without regard to direction, which a wall too short to have one cannot give.
    return set(_span(piece, _as_piece(item))) == {piece.a, piece.b}


def _merging_joins(kept: _Item, item: _Item, gap: float) -> bool:
    """Whether step 2 will make one item of the two. Never so for lights."""
    if isinstance(kept, Light) or isinstance(item, Light):
        return False
    return _on_one_line(
        _as_piece(kept),
        _as_piece(item),
        gap,
        config.MERGE_OFFSET_TOLERANCE,
        math.sin(math.radians(config.MERGE_ANGLE_TOLERANCE_DEG)),
    )


def _lies_along(part: _Item, whole: _Item, reach: float) -> bool:
    """Whether ``part`` is within ``reach`` of ``whole`` over its whole length; for lights,
    whether the two are within ``reach`` of each other."""
    if isinstance(part, Light) or isinstance(whole, Light):
        if not (isinstance(part, Light) and isinstance(whole, Light)):
            return False
        p, q = part.position, whole.position
        return math.hypot(p.x - q.x, p.y - q.y) <= reach
    a, b = (whole.a.x, whole.a.y), (whole.b.x, whole.b.y)
    return all(_nearest_on_segment((end.x, end.y), a, b)[0] <= reach for end in (part.a, part.b))


def _merged[T: (Wall, Door)](items: list[T], gap: float, trail: _Trail) -> list[T]:
    """Step 2 for walls, or for doors: the items as ``merge_segments`` merges walls, with
    ``gap`` as the gap bridged. Doors are handed to it as walls of their own, so no door
    meets a wall there, and each comes back as the door it was, with its new ends."""
    given = {item.id: item for item in items}
    result = merge_segments(
        GeometrySet(walls=[Wall(id=item.id, a=item.a, b=item.b) for item in items]),
        gap_tolerance=gap,
    )
    after = [
        given[wall.id]
        if (wall.a, wall.b) == (given[wall.id].a, given[wall.id].b)
        else given[wall.id].model_copy(update={"a": wall.a, "b": wall.b})
        for wall in result.geometry.walls
    ]
    for entry in result.provenance.removed:
        if entry.into is not None:
            trail.absorb(given[entry.into], entry.id, "merged_into")
    return after


# ------------------------------------------------- shared by the tools that change geometry


def _grid_point(point: _Point) -> GridPoint:
    return GridPoint(x=point[0], y=point[1])


def _geometry_set(walls: list[Wall], doors: list[Door], lights: list[Light]) -> GeometrySet:
    """A geometry set with every list ordered by identifier (research.md R10)."""
    return GeometrySet(
        walls=sorted(walls, key=lambda item: item.id),
        doors=sorted(doors, key=lambda item: item.id),
        lights=sorted(lights, key=lambda item: item.id),
    )


def _unchanged(item_id: str, kind: Literal["wall", "door", "light"]) -> Derivation:
    return Derivation(id=item_id, kind=kind, sources=[item_id], change="unchanged")


def _provenance(derived: list[Derivation], removed: list[Removal]) -> Provenance:
    """Provenance with both lists ordered by identifier."""
    return Provenance(
        derived=sorted(derived, key=lambda entry: entry.id),
        removed=sorted(removed, key=lambda entry: entry.id),
    )
