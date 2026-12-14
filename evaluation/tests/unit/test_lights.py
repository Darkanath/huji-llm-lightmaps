"""Light sources (research R6; data-model.md section 5, "Portals and light sources").

A light source is scored by its position only. The light distance is 1 cell.
"""

from evaluation.geometry import Point
from evaluation.items import Light
from evaluation.lights import score_lights
from tests.support import scoring


def lights(*positions: tuple[float, float]) -> list[Light]:
    return [Light(Point(x, y), f"l{i}") for i, (x, y) in enumerate(positions, 1)]


def test_a_light_source_matches_within_the_light_distance() -> None:
    # (3, 4) is 1 cell from (3, 3): at the limit. (3, 4.01) is 1.01 from it.
    at = score_lights(lights((3, 3)), lights((3, 4)), scoring())
    assert (at.matched, at.missing, at.extra) == (1, (), ())
    beyond = score_lights(lights((3, 3)), lights((3, 4.01)), scoring())
    assert beyond.matched == 0


def test_found_right_missing_and_extra() -> None:
    # Reference at (1, 1), (5, 1) and (9, 1). Traced at (5, 1.5), 0.5 from the second, and
    # at (5, 5), 4 cells from it and farther from the others.
    got = score_lights(lights((1, 1), (5, 1), (9, 1)), lights((5, 1.5), (5, 5)), scoring())
    assert (got.reference, got.traced, got.matched) == (3, 2, 1)
    assert (got.found, got.right) == (1 / 3, 0.5)
    assert got.missing == (Point(1, 1), Point(9, 1))
    assert got.extra == (Light(Point(5, 5), "l2"),)


def test_the_pairing_is_by_the_distance_between_the_positions() -> None:
    # Reference at (0, 0) and (1, 0); traced at (0.6, 0) and (1.4, 0). Both traced lights
    # may match the second reference light (0.4 each), and only the first traced one the
    # first reference light (0.6; the other is 1.4 from it). Two matches: 0.6 + 0.4.
    got = score_lights(lights((0, 0), (1, 0)), lights((0.6, 0), (1.4, 0)), scoring())
    assert (got.matched, got.missing, got.extra) == (2, (), ())


def test_nothing_placed_and_nothing_to_find() -> None:
    nothing_placed = score_lights(lights((1, 1)), [], scoring())
    assert (nothing_placed.found, nothing_placed.right) == (0, None)
    nothing_to_find = score_lights([], lights((1, 1)), scoring())
    assert (nothing_to_find.found, nothing_to_find.right) == (None, 0)
