"""Light sources: matched one to one by position (research R6; data-model.md section 5,
"Portals and light sources"). Range, colour, intensity and shadows are not scored (spec
FR-005).
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from evaluation.config import Scoring
from evaluation.geometry import Point
from evaluation.items import Light
from evaluation.matching import assign, share


@dataclass(frozen=True, slots=True)
class LightScore:
    reference: int
    traced: int
    matched: int
    found: float | None
    """None is "nothing to find": the reference has no light source."""
    right: float | None
    """None is "nothing placed": the trace has no light source."""
    missing: tuple[Point, ...]
    """The positions of the reference light sources not matched, in the reference's order."""
    extra: tuple[Light, ...]
    """The traced light sources not matched, in the trace's order, each with its id if any."""


def _pair_distance(reference: Point, traced: Point, scoring: Scoring) -> float | None:
    """The distance between the two positions when they may match, else None."""
    distance = math.hypot(traced.x - reference.x, traced.y - reference.y)
    return distance if distance <= scoring.light_distance_cells else None


def score_lights(
    reference: Sequence[Light], traced: Sequence[Light], scoring: Scoring
) -> LightScore:
    """The light sources of a trace against its reference's."""
    pairs = assign(
        [[_pair_distance(r.position, t.position, scoring) for t in traced] for r in reference]
    )
    matched_reference = {i for i, _ in pairs}
    matched_traced = {j for _, j in pairs}
    return LightScore(
        reference=len(reference),
        traced=len(traced),
        matched=len(pairs),
        found=share(len(pairs), len(reference)),
        right=share(len(pairs), len(traced)),
        missing=tuple(r.position for i, r in enumerate(reference) if i not in matched_reference),
        extra=tuple(t for j, t in enumerate(traced) if j not in matched_traced),
    )
