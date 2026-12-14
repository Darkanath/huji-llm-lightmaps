"""The checks of a placement and of a change (orchestrated trace, T023; the team's actions
contract, "Checks"; spec FR-030).

A placement or change is refused whole when an identifier is malformed, repeated, reserved or
in use by another item; when a point lies outside the working image; when a wall's or
portal's two ends are the same point; or, for a role on a tile, when a point lies outside the
tile. The backend repairs nothing: a check names the item and the cause, and that is all.
"""

import math

import pytest

from tracer.team.checks import Bounds, Refusal, check_change, check_placement
from tracer.trace.items import NewItem

MAP = Bounds(0, 0, 40, 30)
TILE = Bounds(9, 0, 14, 14)
"""Cells 9 to 23 across and 0 to 14 down."""


def wall(item_id: str, a: tuple[float, float], b: tuple[float, float]) -> NewItem:
    return NewItem(item_id, "wall", (a, b))


def light(item_id: str, at: tuple[float, float]) -> NewItem:
    return NewItem(item_id, "light", (at,))


def never(item_id: str) -> bool:
    del item_id
    return False


def placing(
    *items: NewItem, used: tuple[str, ...] = (), tile: Bounds | None = TILE
) -> Refusal | None:
    return check_placement(items, in_use=lambda item_id: item_id in used, image=MAP, tile=tile)


# --- a placement that passes ------------------------------------------------------------------


def test_a_placement_inside_the_tile_with_free_identifiers_passes() -> None:
    assert placing(wall("2-w1", (9.0, 0.0), (23.0, 14.0)), light("2-l1", (10.5, 3.25))) is None


def test_the_edges_of_the_tile_and_of_the_image_are_inside() -> None:
    assert placing(wall("a", (9.0, 14.0), (23.0, 0.0))) is None
    assert placing(wall("a", (0.0, 0.0), (40.0, 30.0)), tile=None) is None


def test_the_final_check_has_no_tile_and_places_anywhere_on_the_image() -> None:
    assert placing(wall("a", (1.0, 29.0), (39.0, 29.0)), tile=None) is None


# --- identifiers ------------------------------------------------------------------------------


@pytest.mark.parametrize("bad", ["", "has space", "x" * 65, "slash/", "ü", "new\nline"])
def test_a_malformed_identifier_is_refused(bad: str) -> None:
    refusal = placing(light("ok", (10.0, 1.0)), light(bad, (10.0, 2.0)))

    assert refusal is not None and refusal.index == 1 and refusal.item_id == bad
    assert "1 to 64 letters, digits" in refusal.cause


@pytest.mark.parametrize("reserved", ["c1", "c12", "c007"])
def test_an_identifier_reserved_for_a_candidate_is_refused(reserved: str) -> None:
    refusal = placing(wall(reserved, (10.0, 1.0), (11.0, 1.0)))

    assert refusal is not None and refusal.item_id == reserved
    assert "reserved for candidate lines" in refusal.cause


@pytest.mark.parametrize("free", ["c", "C1", "c1a", "2-c1", "c1.1"])
def test_an_identifier_that_only_looks_like_a_candidates_is_free(free: str) -> None:
    assert placing(wall(free, (10.0, 1.0), (11.0, 1.0))) is None


def test_an_identifier_given_twice_in_the_batch_is_refused_at_the_second() -> None:
    refusal = placing(light("a", (10.0, 1.0)), light("b", (10.0, 2.0)), light("a", (10.0, 3.0)))

    assert refusal is not None and (refusal.index, refusal.item_id) == (2, "a")
    assert "more than once" in refusal.cause


def test_an_identifier_in_use_or_used_before_is_refused() -> None:
    refusal = placing(light("fresh", (10.0, 1.0)), light("taken", (10.0, 2.0)), used=("taken",))

    assert refusal is not None and (refusal.index, refusal.item_id) == (1, "taken")
    assert "already used" in refusal.cause


def test_an_empty_placement_is_refused_as_a_whole() -> None:
    refusal = placing()

    assert refusal is not None and refusal.index is None and refusal.item_id is None


# --- points -----------------------------------------------------------------------------------


@pytest.mark.parametrize("point", [(-0.01, 5.0), (40.01, 5.0), (5.0, -0.01), (5.0, 30.01)])
def test_a_point_outside_the_working_image_is_refused(point: tuple[float, float]) -> None:
    refusal = placing(light("a", point), tile=None)

    assert refusal is not None and refusal.item_id == "a"
    assert "outside the map" in refusal.cause and "between 0 and 40" in refusal.cause
    assert "between 0 and 30" in refusal.cause


@pytest.mark.parametrize("point", [(math.nan, 1.0), (1.0, math.inf), (-math.inf, 1.0)])
def test_a_point_that_is_no_number_is_refused(point: tuple[float, float]) -> None:
    refusal = placing(light("a", point), tile=None)

    assert refusal is not None and "not a finite number" in refusal.cause


@pytest.mark.parametrize("point", [(8.99, 5.0), (23.01, 5.0), (15.0, 14.01)])
def test_a_point_outside_the_tile_is_refused_for_a_role_on_a_tile(
    point: tuple[float, float],
) -> None:
    refusal = placing(wall("a", (10.0, 5.0), point))

    assert refusal is not None and refusal.item_id == "a"
    assert "outside this tile" in refusal.cause
    assert "x from 9 to 23" in refusal.cause and "y from 0 to 14" in refusal.cause


def test_a_point_outside_both_is_said_to_be_outside_the_map() -> None:
    refusal = placing(light("a", (41.0, 5.0)))

    assert refusal is not None and "outside the map" in refusal.cause


def test_a_wall_or_a_portal_with_both_ends_at_one_point_is_refused() -> None:
    for kind in ("wall", "portal"):
        refusal = placing(NewItem("a", kind, ((10.0, 5.0), (10.0, 5.0))))  # type: ignore[arg-type]
        assert refusal is not None and "both ends at the same point" in refusal.cause, kind


def test_the_first_fault_refuses_the_whole_batch_and_is_the_one_named() -> None:
    refusal = placing(
        wall("good", (10.0, 1.0), (11.0, 1.0)),
        wall("short", (10.0, 5.0), (10.0, 5.0)),
        light("c3", (100.0, 5.0)),
    )

    assert refusal is not None and (refusal.index, refusal.item_id) == (1, "short")


def test_a_refusal_says_that_nothing_was_done_and_does_not_repair() -> None:
    refusal = placing(light("a", (8.5, 5.0)))

    assert refusal is not None
    assert refusal.text("placed").endswith("Nothing was placed.")
    assert "'a'" in refusal.text("placed")


# --- a change ---------------------------------------------------------------------------------


def changing(
    *changes: tuple[str, tuple[tuple[float, float], ...]],
    kinds: dict[str, str] | None = None,
    tile: Bounds | None = TILE,
) -> Refusal | None:
    held = {"w": "wall", "p": "portal", "l": "light"} if kinds is None else kinds
    return check_change(changes, kind_of=held.get, image=MAP, tile=tile)  # type: ignore[arg-type]


def test_a_change_of_items_on_the_map_to_points_inside_the_tile_passes() -> None:
    assert changing(("w", ((10.0, 1.0), (12.0, 1.0))), ("l", ((11.0, 2.0),))) is None


def test_a_change_of_an_item_that_is_not_on_the_map_is_refused() -> None:
    refusal = changing(("w", ((10.0, 1.0), (12.0, 1.0))), ("gone", ((11.0, 2.0),)))

    assert refusal is not None and (refusal.index, refusal.item_id) == (1, "gone")
    assert "no item" in refusal.cause


def test_a_change_that_names_an_item_twice_is_refused() -> None:
    refusal = changing(("l", ((11.0, 2.0),)), ("l", ((11.0, 3.0),)))

    assert refusal is not None and (refusal.index, refusal.item_id) == (1, "l")


@pytest.mark.parametrize(
    ("change", "said"),
    [
        (("w", ((11.0, 2.0),)), "two ends"),
        (("p", ((11.0, 2.0),)), "two ends"),
        (("l", ((10.0, 1.0), (12.0, 1.0))), "a position"),
    ],
)
def test_a_change_of_the_wrong_shape_for_the_items_kind_is_refused(
    change: tuple[str, tuple[tuple[float, float], ...]], said: str
) -> None:
    refusal = changing(change)

    assert refusal is not None and refusal.item_id == change[0] and said in refusal.cause


def test_a_change_to_a_point_outside_the_tile_or_the_image_is_refused() -> None:
    outside_tile = changing(("l", ((30.0, 2.0),)))
    outside_image = changing(("l", ((50.0, 2.0),)), tile=None)

    assert outside_tile is not None and "outside this tile" in outside_tile.cause
    assert outside_image is not None and "outside the map" in outside_image.cause
    assert changing(("l", ((30.0, 2.0),)), tile=None) is None


def test_a_change_that_gives_a_wall_two_equal_ends_is_refused() -> None:
    refusal = changing(("w", ((10.0, 1.0), (10.0, 1.0))))

    assert refusal is not None and "both ends at the same point" in refusal.cause


def test_an_empty_change_is_refused_as_a_whole() -> None:
    refusal = changing()

    assert refusal is not None and refusal.index is None
