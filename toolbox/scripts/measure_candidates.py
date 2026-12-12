"""The detection gate's measurement (research.md R6, task T047).

For each sample map, and each 8 by 8 cell region of it, this asks ``detect_segments`` for its
60 strongest candidates and reports what share of the true wall length in the region they
cover. The true walls are the ``line_of_sight`` polylines of the map's own ``.dd2vtt`` export.
A point of a wall is covered when it lies within 0.15 cell of a candidate whose direction is
within 15 degrees of the wall's.

Run from ``toolbox/``::

    uv run python scripts/measure_candidates.py            # the two gate maps
    uv run python scripts/measure_candidates.py --all      # every sample map
    uv run python scripts/measure_candidates.py --json

This is a measurement for the project's own records. Nothing in the toolbox reads the
reference walls, and the script is not part of the container image.
"""

import argparse
import itertools
import json
import math
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Final

from toolbox.core import geometry
from toolbox.core import image as images
from toolbox.models import Grid, PixelPoint, PixelRect

type Segment = tuple[float, float, float, float]
"""(ax, ay, bx, by), in cells from the top-left corner of the image."""
type Region = tuple[float, float, float, float]
"""(x, y, width, height), in cells."""

MAX_DISTANCE: Final = 0.15
"""A wall point is covered within this many cells of a candidate (research.md R6)."""
MAX_ANGLE_DEG: Final = 15.0
"""And only by a candidate whose direction is within this of the wall's. It keeps a candidate
that merely crosses a wall from counting, and still lets two many-sided outlines of the same
round tower match, whose sides differ by up to about 12 degrees."""
REGION_CELLS: Final = 8
CANDIDATE_LIMIT: Final = 60
TARGET: Final = 0.80
MIN_WALL_CELLS: Final = 1.0
"""A region with less wall than this is not measured: it has nothing to find."""

SAMPLES: Final = Path(__file__).resolve().parents[1] / "samples" / "maps"
GATE_MAPS: Final = ("tavern_map_grid", "castle_map")

_EPSILON: Final = 1e-12


# ---------------------------------------------------------------------------- coverage


@dataclass(frozen=True)
class Coverage:
    covered: float
    """Wall length covered, in cells."""
    total: float
    """Wall length, in cells."""

    @property
    def share(self) -> float | None:
        """Covered length over total length; None when there is no wall to cover."""
        return self.covered / self.total if self.total > 0 else None


def coverage(
    walls: Sequence[Segment],
    candidates: Sequence[Segment],
    *,
    max_distance: float = MAX_DISTANCE,
    max_angle_deg: float = MAX_ANGLE_DEG,
) -> Coverage:
    """The share of wall length lying within ``max_distance`` of some candidate whose
    direction is within ``max_angle_deg`` of the wall's. Length covered by several candidates
    counts once. Exact: no sampling."""
    covered = 0.0
    total = 0.0
    for wall in walls:
        length = _length(wall)
        if length <= 0:
            continue
        total += length
        covered += _union_length(covered_parts(wall, candidates, max_distance, max_angle_deg))
    return Coverage(covered, total)


def covered_parts(
    wall: Segment, candidates: Sequence[Segment], max_distance: float, max_angle_deg: float
) -> list[tuple[float, float]]:
    """The parts of the wall each candidate covers, as distances along it from its first end."""
    length = _length(wall)
    if length <= 0:
        return []
    ux, uy = (wall[2] - wall[0]) / length, (wall[3] - wall[1]) / length
    limit = math.sin(math.radians(max_angle_deg))
    parts: list[tuple[float, float]] = []
    for candidate in candidates:
        size = _length(candidate)
        if size <= 0:
            continue
        vx, vy = (candidate[2] - candidate[0]) / size, (candidate[3] - candidate[1]) / size
        if abs(ux * vy - uy * vx) > limit:
            continue
        part = _within(wall, length, (ux, uy), candidate, size, (vx, vy), max_distance)
        if part is not None:
            parts.append(part)
    return parts


def _within(
    wall: Segment,
    length: float,
    u: tuple[float, float],
    candidate: Segment,
    size: float,
    v: tuple[float, float],
    distance: float,
) -> tuple[float, float] | None:
    """Where along the wall a point is within ``distance`` of the candidate. The points
    within a distance of a segment form a convex shape, a rectangle with a half disc on each
    end, so the answer is one stretch: from the first place the wall's line enters the
    rectangle or either disc to the last place it leaves."""
    qx, qy = wall[0] - candidate[0], wall[1] - candidate[1]
    stretches: list[tuple[float, float]] = []
    # The rectangle: between the candidate's ends along it, within the distance across it.
    along = _between(qx * v[0] + qy * v[1], u[0] * v[0] + u[1] * v[1], 0.0, size)
    across = _between(qx * -v[1] + qy * v[0], u[0] * -v[1] + u[1] * v[0], -distance, distance)
    if along is not None and across is not None:
        low, high = max(along[0], across[0]), min(along[1], across[1])
        if low <= high:
            stretches.append((low, high))
    # The discs round the candidate's two ends.
    for cx, cy in ((candidate[0], candidate[1]), (candidate[2], candidate[3])):
        px, py = wall[0] - cx, wall[1] - cy
        middle = -(px * u[0] + py * u[1])
        reach_sq = middle * middle - (px * px + py * py) + distance * distance
        if reach_sq >= 0:
            reach = math.sqrt(reach_sq)
            stretches.append((middle - reach, middle + reach))
    if not stretches:
        return None
    low = max(0.0, min(s[0] for s in stretches))
    high = min(length, max(s[1] for s in stretches))
    return (low, high) if high > low else None


def _between(start: float, rate: float, low: float, high: float) -> tuple[float, float] | None:
    """The values of s for which ``low <= start + rate * s <= high``."""
    if abs(rate) < _EPSILON:
        return (-math.inf, math.inf) if low <= start <= high else None
    first, second = (low - start) / rate, (high - start) / rate
    return (min(first, second), max(first, second))


def _union_length(parts: Sequence[tuple[float, float]]) -> float:
    total = 0.0
    end = -math.inf
    for low, high in sorted(parts):
        if high > end:
            total += high - max(low, end)
            end = high
    return total


def uncovered_parts(
    wall: Segment, candidates: Sequence[Segment], max_distance: float, max_angle_deg: float
) -> list[Segment]:
    """The stretches of the wall no candidate covers, as segments. For reports."""
    length = _length(wall)
    if length <= 0:
        return []
    ux, uy = (wall[2] - wall[0]) / length, (wall[3] - wall[1]) / length
    gaps: list[Segment] = []
    position = 0.0
    for low, high in [
        *sorted(covered_parts(wall, candidates, max_distance, max_angle_deg)),
        (length, length),
    ]:
        if low > position + 1e-9:
            gaps.append(
                (
                    wall[0] + position * ux,
                    wall[1] + position * uy,
                    wall[0] + low * ux,
                    wall[1] + low * uy,
                )
            )
        position = max(position, high)
    return gaps


def _length(segment: Segment) -> float:
    return math.hypot(segment[2] - segment[0], segment[3] - segment[1])


# ----------------------------------------------------------------------------- regions


def region_origins(map_cells: float, size: int = REGION_CELLS) -> list[float]:
    """Where regions of ``size`` cells start along one axis of a map ``map_cells`` long.

    As few regions as cover the whole map, every one the full size, the first at the map's
    origin and the last ending at its far edge. Where the map's length is not a multiple of
    the size the regions overlap, and they are spread evenly, on whole cells, so that no part
    of the map counts for much more than another. A map shorter than one region is one
    region.
    """
    if map_cells <= size:
        return [0]
    count = math.ceil(map_cells / size - 1e-9)
    last = map_cells - size
    origins = [float(round(i * last / (count - 1))) for i in range(count - 1)] + [last]
    return [int(o) if float(o).is_integer() else o for o in origins]


def clip_to_region(walls: Sequence[Segment], region: Region) -> list[Segment]:
    """The parts of the walls inside the region (Liang-Barsky). Walls wholly outside, and
    parts of no length, are left out."""
    x0, y0, x1, y1 = region[0], region[1], region[0] + region[2], region[1] + region[3]
    clipped: list[Segment] = []
    for ax, ay, bx, by in walls:
        dx, dy = bx - ax, by - ay
        low, high = 0.0, 1.0
        inside = True
        for p, q in ((-dx, ax - x0), (dx, x1 - ax), (-dy, ay - y0), (dy, y1 - ay)):
            if p == 0:
                if q < 0:
                    inside = False
                    break
                continue
            t = q / p
            if p < 0:
                low = max(low, t)
            else:
                high = min(high, t)
        if inside and high > low:
            clipped.append((ax + low * dx, ay + low * dy, ax + high * dx, ay + high * dy))
    return clipped


# --------------------------------------------------------------------------- reference


def reference_walls(document: Mapping[str, Any]) -> list[Segment]:
    """The straight pieces of a Universal VTT document's ``line_of_sight`` polylines, in
    cells from the top-left corner of the image. Doors (``portals``) are not walls."""
    origin = document["resolution"]["map_origin"]
    ox, oy = float(origin["x"]), float(origin["y"])
    walls: list[Segment] = []
    for polyline in document["line_of_sight"]:
        points = [(float(point["x"]) - ox, float(point["y"]) - oy) for point in polyline]
        for (ax, ay), (bx, by) in itertools.pairwise(points):
            walls.append((ax, ay, bx, by))
    return walls


# ------------------------------------------------------------------------- measurement


@dataclass(frozen=True)
class RegionResult:
    region: Region
    """In cells."""
    wall_length: float
    covered_length: float
    share: float
    candidates: int
    """How many candidates were returned."""
    total_found: int
    """How many were found before the cut to the limit."""
    missed: list[Segment]
    """The stretches of wall not covered, in cells."""


@dataclass(frozen=True)
class MapResult:
    name: str
    share: float
    """Covered wall length over wall length, summed over the regions measured."""
    wall_length: float
    regions: list[RegionResult]
    """The regions measured, in reading order."""
    regions_skipped: int
    """Regions holding less than ``MIN_WALL_CELLS`` of wall."""

    @property
    def passed(self) -> bool:
        return self.share >= TARGET


def measure_map(name: str, *, limit: int = CANDIDATE_LIMIT, samples: Path = SAMPLES) -> MapResult:
    """Measure one sample map, by name (its file name without extension)."""
    document = json.loads((samples / f"{name}.dd2vtt").read_text(encoding="utf-8"))
    image = images.decode((samples / f"{name}.png").read_bytes())
    cell = float(document["resolution"]["pixels_per_grid"])
    grid = Grid(
        cell_size_px=cell, origin_px=PixelPoint(x_px=0, y_px=0), source="given", confirmed=True
    )
    walls = reference_walls(document)
    height, width = image.shape[:2]

    regions: list[RegionResult] = []
    skipped = 0
    for y in region_origins(height / cell):
        for x in region_origins(width / cell):
            region: Region = (
                float(x),
                float(y),
                min(float(REGION_CELLS), width / cell),
                min(float(REGION_CELLS), height / cell),
            )
            inside = clip_to_region(walls, region)
            if sum(_length(wall) for wall in inside) < MIN_WALL_CELLS:
                skipped += 1
                continue
            output = geometry.detect_segments(
                image,
                grid,
                PixelRect(
                    x_px=region[0] * cell,
                    y_px=region[1] * cell,
                    width_px=min(region[2] * cell, width - region[0] * cell),
                    height_px=min(region[3] * cell, height - region[1] * cell),
                ),
                max_candidates=limit,
            )
            candidates: list[Segment] = [(c.a.x, c.a.y, c.b.x, c.b.y) for c in output.candidates]
            result = coverage(inside, candidates)
            regions.append(
                RegionResult(
                    region=region,
                    wall_length=result.total,
                    covered_length=result.covered,
                    share=result.covered / result.total,
                    candidates=len(candidates),
                    total_found=output.total_found,
                    missed=[
                        gap
                        for wall in inside
                        for gap in uncovered_parts(wall, candidates, MAX_DISTANCE, MAX_ANGLE_DEG)
                    ],
                )
            )
    wall_length = sum(r.wall_length for r in regions)
    covered = sum(r.covered_length for r in regions)
    return MapResult(
        name, covered / wall_length if wall_length else 0.0, wall_length, regions, skipped
    )


def report(result: MapResult) -> str:
    lines = [
        f"{result.name}: {result.share:.1%} of {result.wall_length:.1f} cells of wall covered, "
        f"{len(result.regions)} regions measured, {result.regions_skipped} skipped "
        f"({'meets' if result.passed else 'MISSES'} the {TARGET:.0%} target)",
        "  region (cells)      wall    covered  returned  found",
    ]
    for r in result.regions:
        x, y, w, h = r.region
        lines.append(
            f"  x {x:>4g}-{x + w:<4g} y {y:>4g}-{y + h:<4g} {r.wall_length:6.1f}  {r.share:8.1%}  "
            f"{r.candidates:8d}  {r.total_found:5d}"
        )
    worst = sorted(result.regions, key=lambda r: (r.share, r.region))[:3]
    lines.append(
        "  worst: "
        + "; ".join(
            f"x {r.region[0]:g}-{r.region[0] + r.region[2]:g} y {r.region[1]:g}-"
            f"{r.region[1] + r.region[3]:g} at {r.share:.1%}"
            for r in worst
        )
    )
    return "\n".join(lines)


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("maps", nargs="*", help="sample map names; default: the two gate maps")
    parser.add_argument("--all", action="store_true", help="measure every sample map")
    parser.add_argument("--json", action="store_true", help="print the results as JSON")
    parser.add_argument(
        "--limit",
        type=int,
        default=CANDIDATE_LIMIT,
        help=f"candidates asked for per region; the gate uses {CANDIDATE_LIMIT}",
    )
    options = parser.parse_args(arguments)
    names = list(options.maps) or (
        sorted(path.stem for path in SAMPLES.glob("*.dd2vtt")) if options.all else list(GATE_MAPS)
    )
    results = [measure_map(name, limit=options.limit) for name in names]
    if options.json:
        print(json.dumps([asdict(r) | {"passed": r.passed} for r in results], indent=2))
    else:
        print("\n\n".join(report(r) for r in results))
    gate = [r for r in results if r.name in GATE_MAPS]
    return 0 if all(r.passed for r in gate) else 1


if __name__ == "__main__":
    sys.exit(main())
