"""Fixtures and helpers for the geometry tool tests only."""

import json
import math
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Final

import numpy as np
import pytest
from numpy.typing import NDArray

from tests.support import synth
from toolbox.core import coords
from toolbox.models import (
    Candidate,
    Chain,
    DetectSegmentsOutput,
    Door,
    Grid,
    GridPoint,
    Light,
    PixelPoint,
    Wall,
)
from toolbox.store.images import ImageStore

TOOLBOX_DIR: Final = Path(__file__).resolve().parents[3]
REQUESTS_DIR: Final = TOOLBOX_DIR / "samples" / "requests"
SAMPLE_MAPS_DIR: Final = TOOLBOX_DIR / "samples" / "maps"

type Point = tuple[float, float]


@pytest.fixture
def put_array(image_store: ImageStore) -> Callable[[NDArray[np.uint8]], str]:
    """Store an RGB array as a PNG and return its identifier."""

    def put(array: NDArray[np.uint8]) -> str:
        return image_store.put(synth.encode_png(array))

    return put


def load_request(tool: str) -> dict[str, Any]:
    return json.loads((REQUESTS_DIR / f"{tool}.json").read_text(encoding="utf-8"))


def wall(item_id: str, a: Point, b: Point) -> Wall:
    return Wall(id=item_id, a=GridPoint(x=a[0], y=a[1]), b=GridPoint(x=b[0], y=b[1]))


def door(item_id: str, a: Point, b: Point, state: str = "closed") -> Door:
    return Door.model_validate(
        {"id": item_id, "a": {"x": a[0], "y": a[1]}, "b": {"x": b[0], "y": b[1]}, "state": state}
    )


def light(item_id: str, at: Point) -> Light:
    return Light(id=item_id, position=GridPoint(x=at[0], y=at[1]), range=6)


def ends(item: Wall | Door) -> set[Point]:
    """The item's two ends, without regard to which is ``a``."""
    return {(item.a.x, item.a.y), (item.b.x, item.b.y)}


def files_in(root: Path) -> list[str]:
    return sorted(str(path.relative_to(root)) for path in root.rglob("*") if path.is_file())


def make_grid(
    cell_size_px: float = 50,
    origin: Point = (0.0, 0.0),
    source: str = "given",
    confirmed: bool = True,
) -> Grid:
    return Grid.model_validate(
        {
            "cell_size_px": cell_size_px,
            "origin_px": PixelPoint(x_px=origin[0], y_px=origin[1]),
            "source": source,
            "confirmed": confirmed,
        }
    )


def px(point: GridPoint, grid: Grid) -> Point:
    """A candidate's end, in map pixels."""
    return coords.cells_to_px((point.x, point.y), grid)


def distance(p: Point, q: Point) -> float:
    return math.hypot(p[0] - q[0], p[1] - q[1])


def length_cells(candidate: Candidate) -> float:
    return math.hypot(candidate.b.x - candidate.a.x, candidate.b.y - candidate.a.y)


def ends_match(candidate: Candidate, segment: synth.Segment, grid: Grid, tolerance: float) -> bool:
    """Whether the candidate's two ends lie within ``tolerance`` pixels of the segment's two
    ends, in either order."""
    a, b = px(candidate.a, grid), px(candidate.b, grid)
    p, q = (segment.x0, segment.y0), (segment.x1, segment.y1)
    forward = max(distance(a, p), distance(b, q))
    backward = max(distance(a, q), distance(b, p))
    return min(forward, backward) <= tolerance


def matching(
    output: DetectSegmentsOutput, segment: synth.Segment, grid: Grid, tolerance: float = 3.0
) -> list[Candidate]:
    return [c for c in output.candidates if ends_match(c, segment, grid, tolerance)]


def distance_to_segment(p: Point, segment: synth.Segment) -> float:
    dx, dy = segment.x1 - segment.x0, segment.y1 - segment.y0
    t = ((p[0] - segment.x0) * dx + (p[1] - segment.y0) * dy) / (dx * dx + dy * dy)
    t = min(1.0, max(0.0, t))
    return distance(p, (segment.x0 + t * dx, segment.y0 + t * dy))


def along(output: DetectSegmentsOutput, segment: synth.Segment, grid: Grid) -> list[Candidate]:
    """Candidates lying on the segment: both ends within 3 pixels of it."""
    return [
        c
        for c in output.candidates
        if distance_to_segment(px(c.a, grid), segment) <= 3
        and distance_to_segment(px(c.b, grid), segment) <= 3
    ]


def distance_to_arc(p: Point, arc: synth.Arc) -> float:
    """Distance in pixels from a point to an arc of ``synth.Arc`` (a full circle when the
    sweep is 360 degrees)."""
    sweep = arc.end_deg - arc.start_deg
    angle = math.degrees(math.atan2(p[1] - arc.cy, p[0] - arc.cx))
    if sweep >= 360 or (angle - arc.start_deg) % 360.0 <= sweep:
        return abs(distance(p, (arc.cx, arc.cy)) - arc.radius)
    return min(distance(p, end) for end in arc_ends(arc))


def arc_ends(arc: synth.Arc) -> tuple[Point, Point]:
    def at(degrees: float) -> Point:
        radians = math.radians(degrees)
        return (arc.cx + arc.radius * math.cos(radians), arc.cy + arc.radius * math.sin(radians))

    return at(arc.start_deg), at(arc.end_deg)


def arc_length(arc: synth.Arc) -> float:
    return math.radians(min(arc.end_deg - arc.start_deg, 360.0)) * arc.radius


def members(output: DetectSegmentsOutput, chain: Chain) -> list[Candidate]:
    """The chain's members, in chain order, looked up by identifier."""
    by_id = {c.id: c for c in output.candidates}
    return [by_id[candidate_id] for candidate_id in chain.candidate_ids]


def chain_points(
    output: DetectSegmentsOutput, chain: Chain, grid: Grid, per_member: int = 12
) -> list[Point]:
    """Points all along a chain, in map pixels: both ends of every member and points between."""
    points: list[Point] = []
    for member in members(output, chain):
        a, b = px(member.a, grid), px(member.b, grid)
        for i in range(per_member + 1):
            t = i / per_member
            points.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
    return points


def chain_length_px(output: DetectSegmentsOutput, chain: Chain, grid: Grid) -> float:
    return sum(length_cells(m) for m in members(output, chain)) * grid.cell_size_px


def chains_following(
    output: DetectSegmentsOutput, arc: synth.Arc, grid: Grid, max_deviation: float
) -> list[Chain]:
    """Chains every point of which lies within ``max_deviation`` cells of the arc."""
    limit = max_deviation * grid.cell_size_px + 1e-6
    return [
        chain
        for chain in output.chains
        if all(distance_to_arc(p, arc) <= limit for p in chain_points(output, chain, grid))
    ]


def units(output: DetectSegmentsOutput) -> list[tuple[float, list[Candidate]]]:
    """The result as it is ordered: each free candidate, and each chain with its members, in
    listing order, with the strength that places it."""
    chain_strength = {chain.id: chain.strength for chain in output.chains}
    result: list[tuple[float, list[Candidate]]] = []
    for candidate in output.candidates:
        if candidate.chain_id is None:
            result.append((candidate.strength, [candidate]))
        elif candidate.chain_index == 0:
            result.append((chain_strength[candidate.chain_id], [candidate]))
        else:
            result[-1][1].append(candidate)
    return result


def disc(image: NDArray[np.uint8], cx: float, cy: float, radius: float) -> NDArray[np.uint8]:
    """A copy of the image with a filled disc in ink: a round tower seen from above."""
    ys, xs = np.mgrid[0 : image.shape[0], 0 : image.shape[1]]
    out = image.copy()
    out[np.hypot(xs - cx, ys - cy) <= radius] = synth.INK
    return out


def total_length(candidates: Sequence[Candidate]) -> float:
    return sum(length_cells(c) for c in candidates)
