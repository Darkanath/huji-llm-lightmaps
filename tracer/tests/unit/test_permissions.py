"""Who may touch what (orchestrated trace, T022; spec FR-026; the team's actions contract,
"Who may touch what"; clarification 5).

One test per cell of the table and per refusal. The function is pure: an actor, what it
means to do, and the item as it is on the map.
"""

import pytest

from tracer.team.actor import Actor
from tracer.team.permissions import may_place, may_touch
from tracer.trace.items import HistoryEntry, Item

BRIEF = Actor("orchestrator", "brief")
FINAL = Actor("orchestrator", "final_check")


def on_tile(agent: str, tile: int = 2, round_: int = 1) -> Actor:
    return Actor(agent, "tile", tile=tile, round=round_)  # type: ignore[arg-type]  # an agent


def item(
    kind: str = "wall",
    *,
    by: str = "walls",
    tile: int | None = 2,
    state: str = "provisional",
    round_: int = 1,
) -> Item:
    points = ((1.0, 1.0),) if kind == "light" else ((0.0, 0.0), (1.0, 0.0))
    history = (HistoryEntry("placed", 1, by, tile, round_, None),)
    return Item("x", kind, points, state, tile, by, history)  # type: ignore[arg-type]


ACTIONS = ("change", "remove", "open")
OWN_KIND = {"walls": "wall", "portals": "portal", "lights": "light"}

# --- placing ----------------------------------------------------------------------------------


@pytest.mark.parametrize(("agent", "kind"), list(OWN_KIND.items()))
def test_a_placing_role_places_items_of_its_kind(agent: str, kind: str) -> None:
    assert may_place(on_tile(agent), kind) is None  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("agent", "kind"),
    [(agent, kind) for agent in OWN_KIND for kind in OWN_KIND.values() if OWN_KIND[agent] != kind],
)
def test_a_placing_role_places_no_item_of_another_kind(agent: str, kind: str) -> None:
    refusal = may_place(on_tile(agent), kind)  # type: ignore[arg-type]

    assert refusal is not None and "only" in refusal


@pytest.mark.parametrize("kind", ["wall", "portal", "light"])
def test_the_reviewer_places_nothing(kind: str) -> None:
    assert may_place(on_tile("reviewer"), kind) is not None  # type: ignore[arg-type]


@pytest.mark.parametrize("kind", ["wall", "portal", "light"])
def test_the_final_check_places_any_kind_and_the_brief_none(kind: str) -> None:
    assert may_place(FINAL, kind) is None  # type: ignore[arg-type]
    assert may_place(BRIEF, kind) is not None  # type: ignore[arg-type]


# --- a placing role and its own items ---------------------------------------------------------


@pytest.mark.parametrize("action", ["change", "remove"])
@pytest.mark.parametrize(("agent", "kind"), list(OWN_KIND.items()))
def test_a_role_changes_and_removes_what_it_placed_on_this_tile_in_its_first_turn(
    agent: str, kind: str, action: str
) -> None:
    """Clarification 5: in its own turn, not only after a send-back."""
    assert may_touch(on_tile(agent), action, item(kind, by=agent)) is None  # type: ignore[arg-type]


@pytest.mark.parametrize("action", ["change", "remove"])
@pytest.mark.parametrize(("agent", "kind"), list(OWN_KIND.items()))
def test_a_role_changes_and_removes_after_a_send_back_what_it_placed_in_an_earlier_round(
    agent: str, kind: str, action: str
) -> None:
    placed_in_round_1 = item(kind, by=agent, round_=1)

    assert may_touch(on_tile(agent, round_=2), action, placed_in_round_1) is None  # type: ignore[arg-type]


@pytest.mark.parametrize("action", ["change", "remove"])
def test_a_role_does_not_touch_what_another_role_placed_on_its_tile(action: str) -> None:
    refusal = may_touch(on_tile("walls"), action, item("portal", by="portals"))  # type: ignore[arg-type]

    assert refusal is not None and "'x'" in refusal and "did not place" in refusal


@pytest.mark.parametrize("action", ["change", "remove"])
def test_a_role_does_not_touch_its_own_kind_placed_by_the_final_check_or_another(
    action: str,
) -> None:
    for other in (item("wall", by="orchestrator", tile=None), item("wall", by="reviewer")):
        assert may_touch(on_tile("walls"), action, other) is not None  # type: ignore[arg-type]


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("agent", ["walls", "portals", "lights", "reviewer"])
def test_nobody_on_a_tile_touches_an_item_of_another_tile(agent: str, action: str) -> None:
    """An item of an earlier tile that lies in the overlap is not of this tile."""
    earlier = item("wall", by=agent if agent != "reviewer" else "walls", tile=1)

    refusal = may_touch(on_tile(agent, tile=2), action, earlier)  # type: ignore[arg-type]

    assert refusal is not None and "tile 1" in refusal


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("agent", ["walls", "portals", "lights", "reviewer"])
def test_nobody_on_a_tile_touches_an_item_the_final_check_placed(agent: str, action: str) -> None:
    whole_map = item("wall", by="orchestrator", tile=None)

    assert may_touch(on_tile(agent), action, whole_map) is not None  # type: ignore[arg-type]


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("agent", ["walls", "portals", "lights", "reviewer"])
def test_nobody_on_a_tile_touches_an_accepted_item(agent: str, action: str) -> None:
    accepted = item("wall", by=agent if agent != "reviewer" else "walls", state="accepted")

    refusal = may_touch(on_tile(agent), action, accepted)  # type: ignore[arg-type]

    assert refusal is not None and "accepted" in refusal


# --- opening a wall ---------------------------------------------------------------------------


@pytest.mark.parametrize("placed_by", ["walls", "reviewer", "portals"])
def test_the_portals_role_opens_any_provisional_wall_of_its_tile(placed_by: str) -> None:
    assert may_touch(on_tile("portals"), "open", item("wall", by=placed_by)) is None


@pytest.mark.parametrize("agent", ["walls", "lights"])
def test_the_walls_and_the_light_sources_roles_open_no_wall_not_even_their_own(
    agent: str,
) -> None:
    refusal = may_touch(on_tile(agent), "open", item("wall", by=agent))  # type: ignore[arg-type]

    assert refusal is not None and "open" in refusal


@pytest.mark.parametrize("actor", [on_tile("portals"), on_tile("reviewer"), FINAL])
@pytest.mark.parametrize("kind", ["portal", "light"])
def test_only_a_wall_can_be_opened(actor: Actor, kind: str) -> None:
    refusal = may_touch(actor, "open", item(kind, by="portals"))

    assert refusal is not None and "not a wall" in refusal


# --- the reviewer -----------------------------------------------------------------------------


@pytest.mark.parametrize("action", ["change", "remove"])
@pytest.mark.parametrize(
    ("kind", "by"), [("wall", "walls"), ("portal", "portals"), ("light", "lights")]
)
def test_the_reviewer_changes_and_removes_any_provisional_item_of_its_tile(
    kind: str, by: str, action: str
) -> None:
    assert may_touch(on_tile("reviewer", round_=2), action, item(kind, by=by)) is None  # type: ignore[arg-type]


def test_the_reviewer_opens_a_provisional_wall_of_its_tile() -> None:
    assert may_touch(on_tile("reviewer"), "open", item("wall")) is None


# --- the final check and the brief ------------------------------------------------------------


@pytest.mark.parametrize("action", ["change", "remove"])
@pytest.mark.parametrize("state", ["provisional", "accepted"])
@pytest.mark.parametrize("tile", [1, 2, None])
@pytest.mark.parametrize("kind", ["wall", "portal", "light"])
def test_the_final_check_changes_and_removes_any_item_on_the_map(
    kind: str, tile: int | None, state: str, action: str
) -> None:
    assert may_touch(FINAL, action, item(kind, by="walls", tile=tile, state=state)) is None  # type: ignore[arg-type]


@pytest.mark.parametrize("state", ["provisional", "accepted"])
def test_the_final_check_opens_any_wall(state: str) -> None:
    assert may_touch(FINAL, "open", item("wall", tile=1, state=state)) is None


@pytest.mark.parametrize("action", ACTIONS)
def test_the_brief_touches_nothing(action: str) -> None:
    assert may_touch(BRIEF, action, item("wall")) is not None  # type: ignore[arg-type]
