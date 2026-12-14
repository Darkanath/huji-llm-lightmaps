"""The items on the map of a trace of the team (orchestrated trace, T021; its data-model.md
section 3; research R7).

``MapItems`` has five operations that change it. Each changes the store whole or not at all,
appends one history entry per item and emits one event. It does not check what a model asked
for (the checks and the permission come first, in the action handlers); it guards only against
being called with something that was not checked, and holds the most items on the map.
"""

from typing import Any

import pytest

from tracer.contract.models import (
    ItemsAccepted,
    ItemsChanged,
    ItemsRemoved,
    LightPlaced,
    PortalPlaced,
    WallOpened,
    WallPlaced,
)
from tracer.team.actor import Actor
from tracer.trace.events import EventQueue
from tracer.trace.items import (
    Doer,
    HistoryEntry,
    Item,
    MapItems,
    MostItemsReached,
    NewItem,
    Piece,
)

WALLS = Doer(Actor("walls", "tile", tile=2, round=1), step=3, by="Walls, tile 2")
PORTALS = Doer(Actor("portals", "tile", tile=2, round=1), step=5, by="Portals, tile 2")
REVIEWER = Doer(Actor("reviewer", "tile", tile=2, round=2), step=1, by="Reviewer, tile 2")
FINAL = Doer(Actor("orchestrator", "final_check"), step=4, by="Orchestrator")

W1 = NewItem("w1", "wall", ((0.0, 0.0), (4.0, 0.0)))
W2 = NewItem("w2", "wall", ((4.0, 0.0), (4.0, 3.0)))
P1 = NewItem("p1", "portal", ((1.0, 3.0), (2.0, 3.0)))
L1 = NewItem("l1", "light", ((2.0, 1.5),))


def store(most: int = 100) -> tuple[MapItems, EventQueue]:
    queue = EventQueue("t")
    return MapItems(queue, max_items=most), queue


def dumped(queue: EventQueue) -> list[dict[str, Any]]:
    return [event.model_dump(exclude_none=True) for event in queue.events]


def snapshot(items: MapItems) -> tuple[object, ...]:
    return (items.items, items.gone, items.peak, items.count)


# --- place ------------------------------------------------------------------------------------


def test_a_placed_item_is_provisional_of_the_doers_tile_and_placed_by_its_agent() -> None:
    items, _ = store()

    items.place([W1, L1], WALLS)

    wall, light = items.items
    assert wall == Item(
        id="w1",
        kind="wall",
        points=((0.0, 0.0), (4.0, 0.0)),
        state="provisional",
        tile=2,
        placed_by="walls",
        history=(HistoryEntry("placed", step=3, agent="walls", tile=2, round=1, reason=None),),
    )
    assert (wall.a, wall.b) == ((0.0, 0.0), (4.0, 0.0))
    assert (light.kind, light.position, light.tile, light.placed_by) == (
        "light",
        (2.0, 1.5),
        2,
        "walls",
    )


def test_an_item_placed_by_the_final_check_has_no_tile() -> None:
    items, _ = store()

    items.place([P1], FINAL)

    assert items.items[0].tile is None and items.items[0].placed_by == "orchestrator"


def test_placing_emits_one_placed_event_per_item_in_order_each_provisional() -> None:
    items, queue = store()

    items.place([W1, P1, L1], WALLS)

    wall, portal, light = queue.events
    assert isinstance(wall, WallPlaced) and isinstance(portal, PortalPlaced)
    assert isinstance(light, LightPlaced)
    assert [event.state for event in (wall, portal, light)] == ["provisional"] * 3
    assert (wall.id, wall.a.x, wall.b.x) == ("w1", 0.0, 4.0)
    assert (light.id, light.position.x, light.position.y) == ("l1", 2.0, 1.5)


def test_the_three_kinds_are_read_in_the_order_placed() -> None:
    items, _ = store()
    items.place([W1, P1], WALLS)
    items.place([L1, W2], PORTALS)

    assert [w.id for w in items.walls] == ["w1", "w2"]
    assert [p.id for p in items.portals] == ["p1"]
    assert [light.id for light in items.lights] == ["l1"]
    assert items.count == 4
    assert items.item_with_id("p1") is items.portals[0]
    assert items.item_with_id("nobody") is None


def test_an_item_of_the_wrong_number_of_points_is_refused_and_nothing_is_placed() -> None:
    items, queue = store()
    before = snapshot(items)

    with pytest.raises(ValueError, match="point"):
        items.place([W1, NewItem("bad", "wall", ((0.0, 0.0),))], WALLS)

    assert snapshot(items) == before and queue.events == ()


@pytest.mark.parametrize("batch", [[W1, W1], [W2, NewItem("w1", "light", ((0.0, 0.0),))]])
def test_an_identifier_given_twice_or_in_use_is_refused_and_nothing_is_placed(
    batch: list[NewItem],
) -> None:
    """The checks come before; this is the store's own guard."""
    items, queue = store()
    if batch[0] is W2:
        items.place([W1], WALLS)
    before, events = snapshot(items), len(queue.events)

    with pytest.raises(ValueError, match="w1"):
        items.place(batch, WALLS)

    assert snapshot(items) == before and len(queue.events) == events


def test_an_empty_placement_is_refused() -> None:
    items, queue = store()

    with pytest.raises(ValueError, match="empty"):
        items.place([], WALLS)

    assert queue.events == ()


# --- the most items on the map ----------------------------------------------------------------


def test_a_placement_past_the_most_items_is_refused_whole() -> None:
    items, queue = store(most=3)
    items.place([W1, W2], WALLS)
    before, events = snapshot(items), len(queue.events)

    with pytest.raises(MostItemsReached):
        items.place([P1, L1], PORTALS)

    assert snapshot(items) == before and len(queue.events) == events


def test_the_most_items_counts_what_is_on_the_map_not_what_was_ever_placed() -> None:
    items, _ = store(most=3)
    items.place([W1, W2, P1], WALLS)
    items.remove(["w1", "w2"], "Not walls.", REVIEWER)

    items.place([L1, NewItem("w9", "wall", ((0.0, 0.0), (1.0, 1.0)))], WALLS)

    assert items.count == 3


def test_the_peak_is_the_most_items_that_were_on_the_map_at_once() -> None:
    items, _ = store()
    assert items.peak == 0
    items.place([W1, W2, P1], WALLS)
    items.remove(["w1", "p1"], "No.", REVIEWER)
    items.place([L1], WALLS)

    assert items.count == 2 and items.peak == 3


def test_an_opening_past_the_most_items_is_refused_whole() -> None:
    """A wall cut in the middle leaves two more items than before."""
    items, queue = store(most=2)
    items.place([W1, W2], WALLS)
    before, events = snapshot(items), len(queue.events)
    pieces = [Piece("w1.1", (0.0, 0.0), (1.0, 0.0)), Piece("w1.2", (2.0, 0.0), (4.0, 0.0))]

    with pytest.raises(MostItemsReached):
        items.open_wall("w1", pieces, Piece("d", (1.0, 0.0), (2.0, 0.0)), "A door.", PORTALS)

    assert snapshot(items) == before and len(queue.events) == events


def test_an_opening_over_the_whole_wall_fits_when_the_map_is_full() -> None:
    items, _ = store(most=2)
    items.place([W1, W2], WALLS)

    items.open_wall("w1", [], Piece("d", (0.0, 0.0), (4.0, 0.0)), "All of it.", PORTALS)

    assert [item.id for item in items.items] == ["d", "w2"]


# --- change -----------------------------------------------------------------------------------


def test_a_change_moves_the_items_keeps_kind_state_and_origin_and_is_one_event() -> None:
    items, queue = store()
    items.place([W1, L1], WALLS)

    items.change([("w1", ((0.0, 0.0), (3.5, 0.0))), ("l1", ((2.5, 1.5),))], "Too long.", REVIEWER)

    wall, light = items.items
    assert (wall.points, wall.kind, wall.state, wall.tile, wall.placed_by) == (
        ((0.0, 0.0), (3.5, 0.0)),
        "wall",
        "provisional",
        2,
        "walls",
    )
    assert light.position == (2.5, 1.5)
    assert wall.history[-1] == HistoryEntry("changed", 1, "reviewer", 2, 2, "Too long.")
    assert len(wall.history) == 2 and len(light.history) == 2
    (event,) = queue.events[2:]
    assert isinstance(event, ItemsChanged)
    assert (event.by, event.reason) == ("Reviewer, tile 2", "Too long.")
    assert [changed.id for changed in event.items] == ["w1", "l1"]


@pytest.mark.parametrize(
    ("batch", "said"),
    [
        ([("nobody", ((0.0, 0.0), (1.0, 0.0)))], "nobody"),
        ([("l1", ((1.0, 1.0),)), ("nobody", ((0.0, 0.0), (1.0, 0.0)))], "nobody"),
        ([("w1", ((0.0, 0.0), (2.0, 0.0))), ("l1", ((0.0, 0.0), (1.0, 0.0)))], "point"),
        ([("w1", ((0.0, 0.0),))], "point"),
        ([("l1", ((0.0, 0.0), (1.0, 0.0)))], "point"),
        ([("w1", ((0.0, 0.0), (1.0, 0.0))), ("w1", ((0.0, 0.0), (2.0, 0.0)))], "twice"),
        ([], "empty"),
    ],
)
def test_a_change_that_was_not_checked_is_refused_and_nothing_changes(
    batch: list[tuple[str, tuple[tuple[float, float], ...]]], said: str
) -> None:
    items, queue = store()
    items.place([W1, L1], WALLS)
    before, events = snapshot(items), len(queue.events)

    with pytest.raises(ValueError, match=said):
        items.change(batch, "Why.", REVIEWER)

    assert snapshot(items) == before and len(queue.events) == events


# --- remove -----------------------------------------------------------------------------------


def test_a_removal_takes_the_items_off_the_map_keeps_them_as_gone_and_is_one_event() -> None:
    items, queue = store()
    items.place([W1, W2, L1], WALLS)

    items.remove(["w2", "l1"], "A table.", REVIEWER)

    assert [item.id for item in items.items] == ["w1"]
    assert [item.id for item in items.gone] == ["w2", "l1"]
    assert items.gone[0].history[-1] == HistoryEntry("removed", 1, "reviewer", 2, 2, "A table.")
    assert items.item_with_id("w2") is None
    (event,) = queue.events[3:]
    assert isinstance(event, ItemsRemoved)
    assert (event.ids, event.by, event.reason) == (["w2", "l1"], "Reviewer, tile 2", "A table.")


def test_the_identifier_of_a_removed_item_is_never_free_again() -> None:
    items, _ = store()
    items.place([W1], WALLS)
    items.remove(["w1"], "No.", REVIEWER)

    assert items.id_used("w1") and not items.id_used("w2")
    with pytest.raises(ValueError, match="w1"):
        items.place([W1], WALLS)


@pytest.mark.parametrize(
    ("ids", "said"), [(["w1", "nobody"], "nobody"), (["w1", "w1"], "twice"), ([], "empty")]
)
def test_a_removal_that_was_not_checked_is_refused_and_nothing_leaves(
    ids: list[str], said: str
) -> None:
    items, queue = store()
    items.place([W1], WALLS)
    before, events = snapshot(items), len(queue.events)

    with pytest.raises(ValueError, match=said):
        items.remove(ids, "Why.", REVIEWER)

    assert snapshot(items) == before and len(queue.events) == events


# --- open a wall ------------------------------------------------------------------------------


def test_an_opened_wall_leaves_and_its_pieces_and_the_portal_arrive_in_one_event() -> None:
    items, queue = store()
    items.place([W1, W2], WALLS)
    pieces = [Piece("w1.1", (0.0, 0.0), (1.0, 0.0)), Piece("w1.2", (2.0, 0.0), (4.0, 0.0))]

    items.open_wall("w1", pieces, Piece("door", (1.0, 0.0), (2.0, 0.0)), "A door.", PORTALS)

    assert [item.id for item in items.items] == ["w1.1", "w1.2", "door", "w2"]
    first, second, door, _ = items.items
    # The pieces keep the wall's state, tile and origin; the portal is the opener's.
    assert (first.kind, first.state, first.tile, first.placed_by) == (
        "wall",
        "provisional",
        2,
        "walls",
    )
    assert (first.points, second.points) == (((0.0, 0.0), (1.0, 0.0)), ((2.0, 0.0), (4.0, 0.0)))
    assert (door.kind, door.state, door.tile, door.placed_by) == (
        "portal",
        "provisional",
        2,
        "portals",
    )
    assert first.history == (HistoryEntry("cut", 5, "portals", 2, 1, "A door."),)
    assert door.history == (HistoryEntry("placed", 5, "portals", 2, 1, "A door."),)
    (gone,) = items.gone
    assert gone.id == "w1" and gone.history[-1] == HistoryEntry(
        "opened", 5, "portals", 2, 1, "A door."
    )
    (event,) = queue.events[2:]
    assert isinstance(event, WallOpened)
    assert (event.wall_id, event.by, event.reason) == ("w1", "Portals, tile 2", "A door.")
    assert [(piece.id, piece.state) for piece in event.pieces] == [
        ("w1.1", "provisional"),
        ("w1.2", "provisional"),
    ]
    assert (event.portal.id, event.portal.state) == ("door", "provisional")
    assert items.id_used("w1") and items.item_with_id("w1") is None


def test_the_pieces_of_an_accepted_wall_are_accepted_and_the_portal_is_provisional() -> None:
    items, queue = store()
    items.place([W1], WALLS)
    items.accept(["w1"], REVIEWER)

    items.open_wall(
        "w1",
        [Piece("w1.1", (0.0, 0.0), (1.0, 0.0))],
        Piece("d", (1.0, 0.0), (4.0, 0.0)),
        "A door.",
        FINAL,
    )

    piece, door = items.items
    assert (piece.state, piece.tile, piece.placed_by) == ("accepted", 2, "walls")
    assert (door.state, door.tile, door.placed_by) == ("provisional", None, "orchestrator")
    event = queue.events[-1]
    assert isinstance(event, WallOpened)
    assert (event.pieces[0].state, event.portal.state) == ("accepted", "provisional")


@pytest.mark.parametrize(
    ("wall_id", "pieces", "door", "said"),
    [
        ("nobody", [], Piece("d", (0.0, 0.0), (4.0, 0.0)), "nobody"),
        ("p1", [], Piece("d", (1.0, 3.0), (2.0, 3.0)), "not a wall"),
        ("w1", [], Piece("w2", (0.0, 0.0), (4.0, 0.0)), "w2"),
        ("w1", [Piece("w2", (0.0, 0.0), (1.0, 0.0))], Piece("d", (1.0, 0.0), (4.0, 0.0)), "w2"),
        ("w1", [Piece("d", (0.0, 0.0), (1.0, 0.0))], Piece("d", (1.0, 0.0), (4.0, 0.0)), "d"),
        (
            "w1",
            [Piece("a", (0.0, 0.0), (1.0, 0.0))] * 3,
            Piece("d", (1.0, 0.0), (4.0, 0.0)),
            "pieces",
        ),
    ],
)
def test_an_opening_that_was_not_checked_is_refused_and_nothing_changes(
    wall_id: str, pieces: list[Piece], door: Piece, said: str
) -> None:
    items, queue = store()
    items.place([W1, W2, P1], WALLS)
    before, events = snapshot(items), len(queue.events)

    with pytest.raises(ValueError, match=said):
        items.open_wall(wall_id, pieces, door, "Why.", PORTALS)

    assert snapshot(items) == before and len(queue.events) == events


# --- accept -----------------------------------------------------------------------------------


def test_accepting_makes_the_items_accepted_in_one_event_that_names_nobody() -> None:
    items, queue = store()
    items.place([W1, W2, L1], WALLS)

    items.accept(["w1", "l1"], REVIEWER)

    assert [item.state for item in items.items] == ["accepted", "provisional", "accepted"]
    assert items.items[0].history[-1] == HistoryEntry("accepted", 1, "reviewer", 2, 2, None)
    (event,) = queue.events[3:]
    assert isinstance(event, ItemsAccepted) and event.ids == ["w1", "l1"]


def test_accepting_nothing_emits_nothing() -> None:
    items, queue = store()
    items.place([W1], WALLS)

    items.accept([], REVIEWER)

    assert len(queue.events) == 1 and items.items[0].state == "provisional"


@pytest.mark.parametrize(("ids", "said"), [(["nobody"], "nobody"), (["w1", "w1"], "twice")])
def test_an_acceptance_that_names_no_item_or_one_twice_is_refused(
    ids: list[str], said: str
) -> None:
    items, queue = store()
    items.place([W1], WALLS)

    with pytest.raises(ValueError, match=said):
        items.accept(ids, REVIEWER)

    assert items.items[0].state == "provisional" and len(queue.events) == 1


def test_an_item_already_accepted_is_refused_so_that_no_event_names_it_again() -> None:
    items, queue = store()
    items.place([W1], WALLS)
    items.accept(["w1"], REVIEWER)

    with pytest.raises(ValueError, match="already accepted"):
        items.accept(["w1"], FINAL)

    assert len(queue.events) == 2


# --- reading ----------------------------------------------------------------------------------


def test_the_provisional_items_of_a_tile_are_those_a_role_on_it_placed() -> None:
    items, _ = store()
    items.place([W1, W2], WALLS)
    items.place([L1], Doer(Actor("lights", "tile", tile=3, round=1), step=1, by="Lights, tile 3"))
    items.place([P1], FINAL)
    items.accept(["w2"], REVIEWER)

    assert [item.id for item in items.provisional_of_tile(2)] == ["w1"]
    assert [item.id for item in items.provisional_of_tile(3)] == ["l1"]
    assert [item.id for item in items.provisional] == ["w1", "l1", "p1"]


def test_every_event_and_every_history_entry_is_one_per_operation() -> None:
    """Five operations, five kinds of event; the stream replays to the store's own map."""
    items, queue = store()
    items.place([W1, W2, L1], WALLS)
    items.change([("w2", ((4.0, 0.0), (4.0, 2.0)))], "Shorter.", WALLS)
    items.remove(["l1"], "No lamp.", REVIEWER)
    items.open_wall(
        "w1",
        [Piece("w1.1", (0.0, 0.0), (1.0, 0.0))],
        Piece("d", (1.0, 0.0), (4.0, 0.0)),
        "Door.",
        PORTALS,
    )
    items.accept(["w1.1", "w2", "d"], REVIEWER)

    assert [event["type"] for event in dumped(queue)] == [
        "wall_placed",
        "wall_placed",
        "light_placed",
        "items_changed",
        "items_removed",
        "wall_opened",
        "items_accepted",
    ]
    assert {item.id: item.state for item in items.items} == {
        "w1.1": "accepted",
        "d": "accepted",
        "w2": "accepted",
    }
    assert [entry.what for entry in items.item_with_id("w2").history] == [  # type: ignore[union-attr]
        "placed",
        "changed",
        "accepted",
    ]


# --- what was done, in order: for the record (T050) ---------------------------------------------


def test_every_operation_is_kept_in_the_order_done_with_who_did_it_and_why() -> None:
    items, _ = store()
    items.place(
        [
            NewItem("w1", "wall", ((0.0, 0.0), (4.0, 0.0))),
            NewItem("w2", "wall", ((0.0, 1.0), (4.0, 1.0))),
        ],
        WALLS,
    )
    items.change([("w1", ((0.0, 0.0), (5.0, 0.0)))], "It is longer.", WALLS)
    items.open_wall(
        "w2",
        [Piece("w2.1", (0.0, 1.0), (1.0, 1.0)), Piece("w2.2", (2.0, 1.0), (4.0, 1.0))],
        Piece("p1", (1.0, 1.0), (2.0, 1.0)),
        "A door.",
        PORTALS,
    )
    items.remove(["w2.2"], "A table.", REVIEWER)
    items.accept(["w1", "w2.1", "p1"], REVIEWER)
    items.accept([], FINAL)

    done = items.operations
    assert [(op.what, op.doer, op.reason) for op in done] == [
        ("placed", WALLS, None),
        ("changed", WALLS, "It is longer."),
        ("opened", PORTALS, "A door."),
        ("removed", REVIEWER, "A table."),
        ("accepted", REVIEWER, None),
    ]
    placed, changed, opened, removed, accepted = done
    assert [(item.id, item.points) for item in placed.items] == [
        ("w1", ((0.0, 0.0), (4.0, 0.0))),
        ("w2", ((0.0, 1.0), (4.0, 1.0))),
    ]
    assert [(item.id, item.points) for item in changed.items] == [("w1", ((0.0, 0.0), (5.0, 0.0)))]
    assert [(item.id, item.points) for item in changed.before] == [("w1", ((0.0, 0.0), (4.0, 0.0)))]
    assert [item.id for item in opened.before] == ["w2"]
    assert [(item.id, item.kind) for item in opened.items] == [
        ("w2.1", "wall"),
        ("w2.2", "wall"),
        ("p1", "portal"),
    ]
    assert [item.id for item in removed.items] == ["w2.2"] and removed.before == ()
    assert [item.id for item in accepted.items] == ["w1", "w2.1", "p1"]


def test_an_operation_that_is_refused_is_not_kept() -> None:
    items, _ = store()
    items.place([NewItem("w1", "wall", ((0.0, 0.0), (4.0, 0.0)))], WALLS)

    with pytest.raises(ValueError):
        items.remove(["nobody"], "Gone.", REVIEWER)
    with pytest.raises(ValueError):
        items.place([NewItem("w1", "wall", ((0.0, 0.0), (1.0, 0.0)))], WALLS)

    assert [op.what for op in items.operations] == ["placed"]
