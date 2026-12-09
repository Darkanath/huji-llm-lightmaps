"""Grid tools' pure functions.

Each tool is one public function in its own section. Nothing here reads or writes a file.

``propose_grids`` measures a map for a regular square grid (research.md R5). It uses no
randomised step and fixes OpenCV's thread count from the configuration, so the same image
always gives the same proposals in the same order (research.md R10).
"""

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Final, Literal

import cv2
import numpy as np
from numpy.typing import NDArray

from toolbox import config
from toolbox.core import coords
from toolbox.core import image as images
from toolbox.models import (
    ConvertPointsOutput,
    Grid,
    GridPoint,
    GridProposal,
    PixelPoint,
    ProposeGridsOutput,
    SnapPointsOutput,
    SnapResult,
    SnapTarget,
)

type _Floats = NDArray[np.float64]
type _Pixels = NDArray[np.float32]

# ====================================================================== grid proposals
#
# The steps of research.md R5:
#
#   1. _edge_profile     grey, absolute gradient across each axis, summed along it
#   2. _prepare          slow trend removed, normalised
#   3. _autocorrelate    one autocorrelation per axis; its peaks are the candidate sizes
#   4. _track            the cell size to a fraction of a pixel, from the peak's multiples
#   5. _offset           the offset, from the profile folded at that size
#   6. _periodicity      a size is told from its half and its double; the axes must agree
#   7. _PERIODICITY_FLOOR  below it there is no grid to propose
#
# and one measurement more, _line_coverage: whether the lines of a candidate grid are drawn
# on the map. It alone decides between "detected" and "estimated" (FR-060).
#
# Three measurements are made of the image for each candidate: its periodicity, its line
# coverage and its offset. Every decision is taken on one of the first two. The confidence is
# computed from them last of all, by rank_confidence, and is used for one thing: the order of
# the proposals (FR-061). Nothing compares a confidence with anything.

_MIN_CELL_PX: Final = 12.0
_MAX_CELL_PX: Final = 300.0
"""The cell sizes looked for. SC-003 asks for 20 to 200 pixels."""
_MIN_CELLS_ACROSS: Final = 3.0
"""And no cell size of which fewer than this many fit across the image's shorter side."""
_PROFILE_SIGMA: Final = 1.0
"""Gaussian blur of each profile, in pixels: lets a fractional cell size, whose lines fall a
pixel early or late, still add up to one peak."""
_SEEDS: Final = 10
"""Autocorrelation peaks taken as candidate sizes, strongest first."""
_DIVISORS: Final = (2, 3, 5, 7)
"""Step 6 tests a candidate against its half, third, fifth and seventh."""
_MAX_MULTIPLES: Final = 12
_MIN_LAG_PX: Final = 8.0
"""Autocorrelation below this lag shows the width of single lines, not their spacing."""
_PERIODICITY_FLOOR: Final = 0.15
"""Step 7. A candidate is proposed when its periodicity is at least this on both axes. This
is a floor on a measurement of the image, not on the confidence. Set by the project owner on
2026-12-09 from the sample maps (research.md R5)."""
_SAME_SIZE: Final = 0.01
"""Two candidates closer than this fraction of the cell size are one candidate."""

_STROKE_REACH: Final = 0.045
"""Line coverage: a stroke is compared with the map this far to each side of it, in cells
(at least 3 pixels, at most 9), so a drawn line may be up to about twice this wide."""
_STROKE_RUN_PX: Final = 15
"""Line coverage: the map is averaged over this many pixels along a line before the line is
looked for, which keeps a faint line and loses most texture."""
_STROKE_SLACK_PX: Final = 2
"""Line coverage: a line may lie this far from where the offset puts it."""
_STROKE_RANK: Final = 0.9
"""Line coverage: a stroke is present where it stands out more than this share of the
places beside the line do."""
_STROKE_MIN_LEVELS: Final = 1.0
"""Line coverage: and by at least this many grey levels (of 255)."""
_DRAWN_COVERAGE: Final = 0.6
"""A grid is "detected" when a stroke is present along at least this share of its lines'
length, on both axes. A grid of half the true size has every other line missing and reaches
little more than a half; a tiled floor reaches the share of the map the floor covers. Set by
the project owner on 2026-12-09 from the sample maps (research.md R5)."""

_PATTERN_WEIGHT: Final = 0.4
"""Confidence: the share of a candidate's periodicity that counts when no line is drawn."""

type _Source = Literal["detected", "estimated"]


@dataclass(frozen=True)
class _Axis:
    """One axis of the map: its edge profile and that profile's autocorrelation."""

    profile: _Floats
    """Smoothed, detrended. Sample ``i`` lies between pixels ``i`` and ``i + 1``."""
    correlation: _Floats
    """``correlation[k]`` is the autocorrelation at lag ``k``; 1 at lag 0."""


@dataclass(frozen=True)
class _Measured:
    """What was measured of the image for one candidate grid."""

    cell_size_px: float
    origin_px: tuple[float, float]
    periodicity: float
    coverage: float


def rank_confidence(periodicity: float, coverage: float) -> float:
    """The number that orders the proposals, from 0 to 1 (FR-019).

    ``periodicity`` is how strongly the map repeats at the cell size and ``coverage`` the
    share of the grid's lines that are drawn. A grid with no drawn lines keeps
    ``_PATTERN_WEIGHT`` of its periodicity. This is the only place a confidence is made, and
    nothing reads one back: it orders the proposals and does nothing else (FR-061).
    """
    weight = _PATTERN_WEIGHT + (1.0 - _PATTERN_WEIGHT) * min(1.0, max(0.0, coverage))
    return min(1.0, max(0.0, periodicity)) * weight


def propose_grids(
    image: images.ImageArray, max_proposals: int = config.MAX_PROPOSALS
) -> ProposeGridsOutput:
    """Candidate square grids for the map, most confident first, or ``found: false``.

    Every proposal is unconfirmed (data-model.md ``Grid.confirmed``, FR-060). Its source
    (data-model.md ``Grid.source``) is ``detected`` when the lines of that grid are drawn on
    the map and ``estimated`` when the size was inferred from a repeating pattern, or when the
    two cannot be told apart. Proposals of equal confidence are ordered by cell size, smaller
    first, then by origin.
    """
    cv2.setNumThreads(config.OPENCV_THREADS)
    height, width = image.shape[:2]
    grey = _grey(images.to_rgb(image))
    proposals = [_proposal(measured) for measured in _measure(grey)]
    proposals.sort(
        key=lambda p: (
            -p.confidence,
            p.grid.cell_size_px,
            p.grid.origin_px.x_px,
            p.grid.origin_px.y_px,
        )
    )
    proposals = proposals[:max_proposals]
    return ProposeGridsOutput(
        found=bool(proposals), proposals=proposals, image_width_px=width, image_height_px=height
    )


def _proposal(measured: _Measured) -> GridProposal:
    source: _Source = "detected" if measured.coverage >= _DRAWN_COVERAGE else "estimated"
    grid = Grid(
        cell_size_px=coords.round_px(measured.cell_size_px),
        origin_px=PixelPoint(x_px=measured.origin_px[0], y_px=measured.origin_px[1]),
        source=source,
        confirmed=False,
    )
    return GridProposal(
        grid=coords.normalise_origin(grid),
        confidence=round(
            rank_confidence(measured.periodicity, measured.coverage), config.ROUND_CELLS_DECIMALS
        ),
    )


def _measure(grey: _Pixels) -> list[_Measured]:
    """Every candidate grid whose periodicity reaches the floor, in order of cell size."""
    across = _axis(_edge_profile(grey, along_rows=True))
    down = _axis(_edge_profile(grey, along_rows=False))
    if across is None or down is None:
        return []
    shortest = min(len(across.profile), len(down.profile))
    largest = min(_MAX_CELL_PX, shortest / _MIN_CELLS_ACROSS)
    reach = min(len(across.correlation), len(down.correlation))
    both = (across.correlation[:reach] + down.correlation[:reach]) / 2.0

    strokes = _Strokes(grey)
    measured: list[_Measured] = []
    for size in _candidate_sizes(both, largest):
        periodicity = min(
            _periodicity(across.correlation, size), _periodicity(down.correlation, size)
        )
        if periodicity < _PERIODICITY_FLOOR:
            continue
        origin = (_offset(across.profile, size), _offset(down.profile, size))
        measured.append(_Measured(size, origin, periodicity, strokes.coverage(size, origin)))
    return measured


# ------------------------------------------------------------------ steps 1 to 3


def _grey(rgb: images.ImageArray) -> _Pixels:
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)


def _edge_profile(grey: _Pixels, *, along_rows: bool) -> _Floats:
    """Step 1. The absolute gradient across one axis, averaged along the other. With
    ``along_rows`` the result has one sample per gap between columns: vertical lines."""
    difference = np.abs(np.diff(grey.astype(np.float64), axis=1 if along_rows else 0))
    if difference.size == 0:
        return np.zeros(0)
    return difference.mean(axis=0 if along_rows else 1)


def _axis(profile: _Floats) -> _Axis | None:
    prepared = _prepare(profile)
    if prepared is None:
        return None
    return _Axis(prepared, _autocorrelate(prepared))


def _prepare(profile: _Floats) -> _Floats | None:
    """Step 2. Smooth, remove the slow trend, and scale to unit variance. None when the
    profile is too short to hold a grid or has nothing in it."""
    n = len(profile)
    if n < _MIN_CELLS_ACROSS * _MIN_CELL_PX:
        return None
    radius = math.ceil(3 * _PROFILE_SIGMA)
    taps = np.exp(-0.5 * (np.arange(-radius, radius + 1) / _PROFILE_SIGMA) ** 2)
    smooth = _filter(profile, taps / taps.sum())
    window = min(2 * int(_MAX_CELL_PX) + 1, (n // 2) * 2 - 1)
    flat = smooth - _filter(smooth, np.full(window, 1.0 / window))
    flat -= flat.mean()
    deviation = float(flat.std())
    if deviation <= 1e-9 * max(1.0, float(np.abs(profile).max())):
        return None
    return flat / deviation


def _filter(values: _Floats, taps: _Floats) -> _Floats:
    padded = np.pad(values, len(taps) // 2, mode="reflect")
    return np.convolve(padded, taps, mode="valid")


def _autocorrelate(profile: _Floats) -> _Floats:
    """Step 3. The autocorrelation at lags up to two thirds of the profile, each lag averaged
    over the samples it has, so that a far multiple of the cell size counts as much as a
    near one."""
    n = len(profile)
    reach = (2 * n) // 3
    full = np.correlate(profile, profile, mode="full")[n - 1 : n + reach]
    return full / (n - np.arange(reach + 1)) / (full[0] / n)


def _candidate_sizes(correlation: _Floats, largest: float) -> list[float]:
    """Cell sizes worth measuring: the strongest peaks of the two axes' autocorrelation, and
    for each its half, its third and its double where those are peaks too (step 6)."""
    last = min(int(largest), len(correlation) - 2)
    peaks = [
        lag
        for lag in range(math.ceil(_MIN_CELL_PX), last + 1)
        if _is_peak(correlation, lag) and correlation[lag] > 0
    ]
    peaks.sort(key=lambda lag: (-float(correlation[lag]), lag))
    sizes: list[float] = []
    for lag in peaks[:_SEEDS]:
        size = _track(correlation, lag)
        for related in (size, size / 2, size / 3, size * 2):
            near = _peak_near(correlation, related)
            if near is not None:
                tracked = _track(correlation, near)
                if _MIN_CELL_PX <= tracked <= largest and not any(
                    abs(tracked - other) <= _SAME_SIZE * other for other in sizes
                ):
                    sizes.append(tracked)
    return sorted(sizes)


def _is_peak(correlation: _Floats, lag: int) -> bool:
    return bool(
        0 < lag < len(correlation) - 1
        and correlation[lag] > correlation[lag - 1]
        and correlation[lag] >= correlation[lag + 1]
    )


def _peak_near(correlation: _Floats, lag: float, radius: float = 2.0) -> int | None:
    """The highest peak within ``radius`` of a lag; the nearer, then the smaller, of two
    equally high."""
    first, last = math.ceil(lag - radius), math.floor(lag + radius)
    peaks = [k for k in range(first, last + 1) if _is_peak(correlation, k) and correlation[k] > 0]
    if not peaks:
        return None
    return min(peaks, key=lambda k: (-float(correlation[k]), abs(k - lag), k))


# ------------------------------------------------------------------------ step 4


def _track(correlation: _Floats, lag: int) -> float:
    """Step 4. The cell size to a fraction of a pixel. The peak at ``k`` times the size is
    ``k`` times as far from a wrong guess, so each multiple found sharpens the estimate; the
    size is the least-squares fit through all of them."""
    size = _peak_position(correlation, lag)
    weighted, weights = size, 1.0
    for multiple in range(2, _MAX_MULTIPLES + 1):
        target = multiple * size
        near = _peak_near(correlation, target, radius=2.0 + 0.01 * target)
        if near is None:
            break
        weighted += multiple * _peak_position(correlation, near)
        weights += multiple * multiple
        size = weighted / weights
    return size


def _peak_position(correlation: _Floats, lag: int) -> float:
    """The top of the parabola through a peak and its two neighbours."""
    before, at, after = (float(correlation[k]) for k in (lag - 1, lag, lag + 1))
    curvature = before - 2.0 * at + after
    if curvature >= 0:
        return float(lag)
    return lag + 0.5 * (before - after) / curvature


# ------------------------------------------------------------------------ step 6


def _periodicity(correlation: _Floats, size: float) -> float:
    """Step 6. How strongly one axis repeats at exactly this size, from about 0 to 1.

    A grid of size ``s`` puts a peak at every multiple of ``s`` and nowhere else.

    - Half the true size has peaks at its even multiples only. So the score is the weakest of
      four averages: over all the multiples, and over those not divisible by 2, by 3 and by 5.
    - Double the true size (or 3, 5 or 7 times) has peaks between its multiples as well, at
      the multiples of its half (third, ...). The strongest such average is taken off.
    """
    last = len(correlation) - 1
    count = min(_MAX_MULTIPLES, int(last / size))
    if count < 1:
        return 0.0
    at_multiples = [_height(correlation, k * size) for k in range(1, count + 1)]
    comb = min(
        _mean([v for k, v in enumerate(at_multiples, start=1) if k % divisor])
        for divisor in (1, *_DIVISORS[:3])
    )
    between = 0.0
    for divisor in _DIVISORS:
        part = size / divisor
        if part < _MIN_LAG_PX:
            continue
        values = [
            _height(correlation, j * part) for j in range(1, count * divisor + 1) if j % divisor
        ]
        between = max(between, _mean(values))
    return comb - between


def _mean(values: list[float]) -> float:
    # An empty class (every multiple is divisible by 1) decides nothing.
    return sum(values) / len(values) if values else math.inf


def _height(correlation: _Floats, lag: float) -> float:
    """The autocorrelation at a fractional lag: the highest of the whole lags within a pixel
    and a half of it."""
    first = max(1, math.ceil(lag - 1.5))
    last = min(len(correlation) - 1, math.floor(lag + 1.5))
    return float(correlation[first : last + 1].max())


# ------------------------------------------------------------------------ step 5


def _offset(profile: _Floats, size: float) -> float:
    """Step 5. Where the grid's lines fall, in pixels from the first pixel's centre.

    The profile is folded at the cell size, so that every line adds to the same place, and the
    offset is the centre of mass around the highest point. A line has an edge on each side;
    the centre of mass lies between them, on the line.
    """
    step = 0.25
    n = len(profile)
    phases = np.arange(0.0, size, step)
    cells = np.arange(math.ceil(n / size) + 1)
    # Sample i of the profile lies half a pixel after pixel i.
    index = phases[:, np.newaxis] + size * cells[np.newaxis, :] - 0.5
    inside = (index >= 0) & (index <= n - 1)
    values = np.interp(index.ravel(), np.arange(n), profile).reshape(index.shape) * inside
    folded = values.sum(axis=1) / np.maximum(inside.sum(axis=1), 1)

    weight = np.maximum(folded - float(np.median(folded)), 0.0)
    reach = round(min(4.0, size / 4.0) / step)
    shifts = np.arange(-reach, reach + 1)
    centre = float(np.argmax(folded))
    for _ in range(2):
        around = weight[(round(centre) + shifts) % len(phases)]
        total = float(around.sum())
        if total <= 0:
            break
        centre = round(centre) + float((around * shifts).sum()) / total
    return (centre * step) % size


# ----------------------------------------------------------------- line coverage


class _Strokes:
    """Whether the lines of a candidate grid are drawn on the map (FR-060).

    A drawn grid line is a thin stroke, darker or lighter than the map on both of its sides,
    that runs the length of the map. The edge between two floor tiles is a step, not a stroke:
    the map differs across it but nothing lies on it. The joints of a tiled floor are strokes,
    but they end where the floor ends. So the measurement is the share of the grid's line
    length on which a stroke is present, and it is taken on each axis and for dark and for
    light lines.

    "Present" is judged against the map itself: at each place along a line, the stroke must
    stand out more than ``_STROKE_RANK`` of the places beside the line do at the same height.
    Texture therefore scores about ``1 - _STROKE_RANK`` whatever its contrast.
    """

    def __init__(self, grey: _Pixels) -> None:
        self._views = (grey, np.ascontiguousarray(grey.T))
        self._maps: dict[tuple[int, int], tuple[_Pixels, _Pixels]] = {}

    def coverage(self, size: float, origin: tuple[float, float]) -> float:
        """The smaller of the two axes' coverage, for whichever of dark and light lines
        covers more."""
        reach = min(9, max(3, round(_STROKE_REACH * size)))
        by_polarity = [
            min(self._axis_coverage(axis, polarity, reach, size, origin[axis]) for axis in (0, 1))
            for polarity in (0, 1)
        ]
        return max(by_polarity)

    def _ridges(self, axis: int, reach: int) -> tuple[_Pixels, _Pixels]:
        """For lines running down the view: how much darker, and how much lighter, each pixel
        is than the map ``reach`` pixels to both of its sides."""
        key = (axis, reach)
        if key not in self._maps:
            view = self._views[axis]
            smooth = cv2.blur(view, (1, _STROKE_RUN_PX), borderType=cv2.BORDER_REFLECT)
            three = np.ones((1, 3), dtype=np.uint8)
            lowest, highest = cv2.erode(smooth, three), cv2.dilate(smooth, three)
            dark = np.full_like(smooth, -np.inf)
            light = np.full_like(smooth, -np.inf)
            left, right = smooth[:, : -2 * reach], smooth[:, 2 * reach :]
            dark[:, reach:-reach] = np.minimum(left, right) - lowest[:, reach:-reach]
            light[:, reach:-reach] = highest[:, reach:-reach] - np.maximum(left, right)
            slack = np.ones((1, 2 * _STROKE_SLACK_PX + 1), dtype=np.uint8)
            self._maps[key] = (
                cv2.dilate(dark, slack).astype(np.float32),
                cv2.dilate(light, slack).astype(np.float32),
            )
        return self._maps[key]

    def _axis_coverage(
        self, axis: int, polarity: int, reach: int, size: float, origin: float
    ) -> float:
        width = self._views[axis].shape[1]
        margin = reach + _STROKE_SLACK_PX
        if width <= 2 * margin:
            return 0.0
        ridge = self._ridges(axis, reach)[polarity][::3]
        first = origin % size
        lines = [round(first + n * size) for n in range(math.ceil((width - first) / size))]
        beside = np.ones(width, dtype=bool)
        beside[:margin] = False
        beside[width - margin :] = False
        clear = reach + 2 * _STROKE_SLACK_PX
        for line in lines:
            beside[max(0, line - clear) : line + clear + 1] = False
        span = max(24, math.ceil(size / 2))

        present, measured = 0, 0
        for line in lines:
            if not margin <= line < width - margin:
                continue
            columns = np.flatnonzero(beside[max(0, line - span) : line + span + 1])
            if len(columns) == 0:
                continue
            reference = ridge[:, columns + max(0, line - span)]
            needed = np.maximum(np.quantile(reference, _STROKE_RANK, axis=1), _STROKE_MIN_LEVELS)
            present += int(np.count_nonzero(ridge[:, line] > needed))
            measured += ridge.shape[0]
        return present / measured if measured else 0.0


# ====================================================================== point conversion


def convert_points(
    grid: Grid, from_unit: Literal["px", "grid"], points: Sequence[coords.Pair]
) -> ConvertPointsOutput:
    """The points in the other unit, in the same order (FR-021).

    The conversion is the one in ``core.coords``; this function only picks the direction and
    rounds each result once, to the output precision of its unit (research.md R10). The
    grid's source and confirmation do not matter here: any grid converts (FR-051).
    """
    if from_unit == "px":
        cells = [coords.round_cells_pair(coords.px_to_cells(p, grid)) for p in points]
        return ConvertPointsOutput(unit="grid", points=cells)
    pixels = [coords.round_px_pair(coords.cells_to_px(p, grid)) for p in points]
    return ConvertPointsOutput(unit="px", points=pixels)


# ====================================================================== snapping
#
# Every target lies on the half-cell lattice, in cells (owner's decision of 2026-12-09):
#
#   intersection   (n, m)
#   edge           (n + 0.5, m) and (n, m + 0.5): the midpoint of a cell side
#   centre         (n + 0.5, m + 0.5)
#
# for whole n and m. Points are already in cells, so no grid is needed.

_TIE_ORDER: Final[tuple[SnapTarget, ...]] = ("intersection", "edge", "centre")
"""data-model.md "Rules by tool": a tie goes to the first kind here, then to the smaller x,
then to the smaller y. Also the default: every kind is permitted."""
_LATTICES: Final[dict[SnapTarget, tuple[tuple[float, float], ...]]] = {
    "intersection": ((0.0, 0.0),),
    "edge": ((0.5, 0.0), (0.0, 0.5)),
    "centre": ((0.5, 0.5),),
}
"""Each kind's targets, as offsets from the whole-cell lattice."""


def snap_points(
    points: Sequence[GridPoint],
    targets: Iterable[SnapTarget] = _TIE_ORDER,
    tolerance: float = config.SNAP_TOLERANCE,
) -> SnapPointsOutput:
    """Each point moved onto the nearest permitted target, when one is within ``tolerance``
    cells, a target exactly at the tolerance included (FR-022, FR-023).

    One result per point, in input order, saying whether it moved, where to, onto what kind
    of target and how far (FR-068). A point with nothing in range is returned exactly as given,
    with ``snapped: false`` (FR-024). The order of ``targets`` does not matter.
    """
    permitted = set(targets)
    kinds: list[SnapTarget] = [kind for kind in _TIE_ORDER if kind in permitted]
    return SnapPointsOutput(results=[_snap(point, kinds, tolerance) for point in points])


def _snap(point: GridPoint, kinds: list[SnapTarget], tolerance: float) -> SnapResult:
    best: tuple[float, int, float, float] | None = None
    for rank, kind in enumerate(kinds):
        for x, y in _around(point, _LATTICES[kind]):
            key = (math.hypot(point.x - x, point.y - y), rank, x, y)
            if best is None or key < best:
                best = key
    if best is None or best[0] > tolerance:
        return SnapResult(snapped=False, point=point, target=None, distance=0.0)
    distance, rank, x, y = best
    return SnapResult(
        snapped=True,
        point=GridPoint(x=coords.round_cells(x), y=coords.round_cells(y)),
        target=kinds[rank],
        distance=coords.round_cells(distance),
    )


def _around(
    point: GridPoint, offsets: tuple[tuple[float, float], ...]
) -> Iterable[tuple[float, float]]:
    """The targets of one kind at the corners of the lattice cell holding ``point``. The
    nearest target of that kind is among them, and so is every target tied with it."""
    for ox, oy in offsets:
        left = math.floor(point.x - ox) + ox
        top = math.floor(point.y - oy) + oy
        for x in (left, left + 1.0):
            for y in (top, top + 1.0):
                yield (x, y)
