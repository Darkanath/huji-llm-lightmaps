"""One trace against its reference: a reference's items, a trace's items and the settings
in, a score out (data-model.md section 5). No file is read and nothing is printed.

There is no figure across the kinds: walls, portals and light sources are never weighed
against each other (spec FR-021).
"""

from dataclasses import dataclass

from evaluation.config import Scoring
from evaluation.items import Items
from evaluation.lights import LightScore, score_lights
from evaluation.portals import PortalScore, score_portals
from evaluation.walls import WallScore, score_walls


@dataclass(frozen=True, slots=True)
class Combined:
    """The combined figure of each kind; None is blank."""

    walls: float | None
    portals: float | None
    lights: float | None


@dataclass(frozen=True, slots=True)
class Score:
    walls: WallScore
    portals: PortalScore
    lights: LightScore
    combined: Combined


def combined(found: float | None, right: float | None) -> float | None:
    """The harmonic mean of found and right (spec FR-020).

    0 when either is 0, and when right is "nothing placed" (None; found is then 0). Blank,
    None, when found is "nothing to find".
    """
    if found is None:
        return None
    if right is None or found == 0 or right == 0:
        return 0.0
    return 2 * found * right / (found + right)


def score(reference: Items, traced: Items, scoring: Scoring) -> Score:
    """The score of a trace's items against its reference's."""
    traced_walls = [wall.piece for wall in traced.walls]
    walls = score_walls([wall.piece for wall in reference.walls], traced_walls, scoring)
    portals = score_portals(reference.portals, traced.portals, traced_walls, scoring)
    lights = score_lights(reference.lights, traced.lights, scoring)
    return Score(
        walls=walls,
        portals=portals,
        lights=lights,
        combined=Combined(
            walls=combined(walls.found, walls.right),
            portals=combined(portals.found, portals.right),
            lights=combined(lights.found, lights.right),
        ),
    )
