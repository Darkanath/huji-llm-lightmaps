"""What the stand-in holds in memory (data-model.md, section 4): the discard rules of CR-004,
a waiting trace replaced by the next start, and the states of a trace."""

import pytest

from standin import config
from standin.grid import UsableGrid
from standin.session import (
    Grid,
    GridNotConfirmed,
    Map,
    NoMap,
    Session,
    StreamAlreadyOpened,
    Trace,
    TraceNotRunning,
    TraceRunning,
)

MODEL = config.Model(id="a-model", name="A model", description=None)
OTHER_MODEL = config.Model(id="other-model", name="Other model", description="Slower")
EXACT = UsableGrid(
    columns=40, rows=30, cell_size_px=70, crop_right_px=0, crop_bottom_px=0, exact=True
)
CROPPED = UsableGrid(
    columns=30, rows=22, cell_size_px=66, crop_right_px=20, crop_bottom_px=48, exact=False
)


def submit(session: Session, file_name: str = "hall.png") -> Map:
    return session.submit_map(
        file_name=file_name, data=b"image bytes", format="png", width=2800, height=2100
    )


def with_grid() -> Session:
    session = Session()
    submit(session)
    session.confirm_grid(EXACT, cropped=None)
    return session


def running(session: Session) -> Trace:
    trace = session.start_trace(MODEL)
    trace.open_stream()
    return trace


# The entities and their fields


def test_a_new_session_holds_nothing() -> None:
    session = Session()

    assert session.map is None
    assert session.grid is None
    assert session.trace is None


def test_a_map_has_its_fields() -> None:
    session = Session()

    submitted = submit(session)

    assert session.map is submitted
    assert submitted.map_id
    assert submitted.file_name == "hall.png"
    assert submitted.data == b"image bytes"
    assert submitted.format == "png"
    assert (submitted.width, submitted.height) == (2800, 2100)
    assert session.grid is None
    assert session.trace is None


def test_a_grid_holds_the_confirmed_grid_and_the_cropped_bytes() -> None:
    session = Session()
    submit(session)

    exact = session.confirm_grid(EXACT, cropped=None)
    assert session.grid is exact
    assert exact == Grid(confirmed=EXACT, cropped=None)

    cropped = session.confirm_grid(CROPPED, cropped=b"cropped bytes")
    assert session.grid is cropped
    assert cropped.confirmed is CROPPED
    assert cropped.cropped == b"cropped bytes"


def test_a_trace_starts_waiting_with_nothing_placed() -> None:
    session = with_grid()

    trace = session.start_trace(MODEL)

    assert session.trace is trace
    assert trace.trace_id
    assert trace.model is MODEL
    assert trace.state == "waiting"
    assert (trace.walls, trace.portals, trace.lights) == (0, 0, 0)
    assert trace.stream_opened is False
    assert trace.ending is None
    assert trace.cancel_requested is False
    assert trace.placed_anything is False


def test_identifiers_are_never_reused() -> None:
    session = with_grid()
    assert session.map is not None
    map_ids = {session.map.map_id}
    trace_ids = set[str]()

    for _ in range(5):
        trace_ids.add(session.start_trace(MODEL).trace_id)
    for _ in range(5):
        map_ids.add(submit(session).map_id)

    assert len(map_ids) == 6
    assert len(trace_ids) == 5
    assert map_ids.isdisjoint(trace_ids)


def test_a_map_and_a_trace_are_found_by_their_identifiers_only() -> None:
    session = with_grid()
    trace = session.start_trace(MODEL)
    assert session.map is not None

    assert session.map_with(session.map.map_id) is session.map
    assert session.map_with("other") is None
    assert session.trace_with(trace.trace_id) is trace
    assert session.trace_with("other") is None
    assert Session().map_with("any") is None
    assert Session().trace_with("any") is None


def test_the_entities_cannot_be_changed_from_outside() -> None:
    session = with_grid()
    assert session.map is not None
    assert session.grid is not None

    with pytest.raises(AttributeError):
        session.map.width = 1  # pyright: ignore[reportAttributeAccessIssue]
    with pytest.raises(AttributeError):
        session.grid.cropped = b""  # pyright: ignore[reportAttributeAccessIssue]
    with pytest.raises(AttributeError):
        session.map = None  # pyright: ignore[reportAttributeAccessIssue]
    with pytest.raises(AttributeError):
        session.start_trace(MODEL).state = "ended"  # pyright: ignore[reportAttributeAccessIssue]


# CR-004: what a new map, a new grid and a new trace discard


def test_a_new_map_discards_the_map_its_grid_and_its_trace() -> None:
    session = with_grid()
    first = session.map
    trace = running(session)
    trace.end("completed")

    second = submit(session, "cellar.png")

    assert session.map is second
    assert first is not None
    assert second.map_id != first.map_id
    assert session.map_with(first.map_id) is None
    assert session.grid is None
    assert session.trace is None
    assert session.trace_with(trace.trace_id) is None


def test_a_new_grid_discards_the_trace_and_keeps_the_map() -> None:
    session = with_grid()
    first_map = session.map
    trace = running(session)
    trace.end("failed")

    session.confirm_grid(CROPPED, cropped=b"cropped bytes")

    assert session.map is first_map
    assert session.grid == Grid(confirmed=CROPPED, cropped=b"cropped bytes")
    assert session.trace is None
    assert session.trace_with(trace.trace_id) is None


def test_confirming_the_same_grid_again_still_discards_the_trace() -> None:
    session = with_grid()
    running(session).end("completed")

    session.confirm_grid(EXACT, cropped=None)

    assert session.trace is None


@pytest.mark.parametrize("ending", ["completed", "failed", "capped", "cancelled", "dropped"])
def test_a_new_trace_discards_the_trace_before_it(ending: str) -> None:
    session = with_grid()
    first = running(session)
    first.place("wall")
    first.end(ending)  # pyright: ignore[reportArgumentType]

    second = session.start_trace(OTHER_MODEL)

    assert session.trace is second
    assert second.trace_id != first.trace_id
    assert second.model is OTHER_MODEL
    assert second.state == "waiting"
    assert second.placed_anything is False
    assert session.trace_with(first.trace_id) is None
    assert session.grid == Grid(confirmed=EXACT, cropped=None)


# A waiting trace does no work and blocks nothing


def test_a_waiting_trace_is_replaced_by_the_next_start() -> None:
    session = with_grid()
    first = session.start_trace(MODEL)

    second = session.start_trace(OTHER_MODEL)

    assert session.trace is second
    assert session.trace_with(first.trace_id) is None
    assert first.state == "waiting"


def test_a_waiting_trace_does_not_block_a_new_map_or_a_new_grid() -> None:
    session = with_grid()
    session.start_trace(MODEL)
    session.confirm_grid(CROPPED, cropped=b"cropped bytes")
    assert session.trace is None

    session.start_trace(MODEL)
    submit(session)
    assert session.trace is None


# A running trace blocks all three


def test_a_running_trace_blocks_a_new_map_a_new_grid_and_a_new_trace() -> None:
    session = with_grid()
    first_map, first_grid = session.map, session.grid
    trace = running(session)
    assert session.trace_running is True

    with pytest.raises(TraceRunning):
        submit(session)
    with pytest.raises(TraceRunning):
        session.confirm_grid(CROPPED, cropped=b"cropped bytes")
    with pytest.raises(TraceRunning):
        session.start_trace(OTHER_MODEL)

    assert session.map is first_map
    assert session.grid is first_grid
    assert session.trace is trace


def test_only_a_running_trace_counts_as_running() -> None:
    session = Session()
    assert session.trace_running is False
    submit(session)
    session.confirm_grid(EXACT, cropped=None)
    trace = session.start_trace(MODEL)
    assert session.trace_running is False
    trace.open_stream()
    assert session.trace_running is True
    trace.end("cancelled")
    assert session.trace_running is False


# What must be there first


def test_a_grid_needs_a_map() -> None:
    with pytest.raises(NoMap):
        Session().confirm_grid(EXACT, cropped=None)


def test_a_trace_needs_a_confirmed_grid() -> None:
    session = Session()
    with pytest.raises(GridNotConfirmed):
        session.start_trace(MODEL)
    submit(session)
    with pytest.raises(GridNotConfirmed):
        session.start_trace(MODEL)
    assert session.trace is None


# The states of a trace


def test_opening_the_stream_makes_a_waiting_trace_run() -> None:
    trace = with_grid().start_trace(MODEL)

    trace.open_stream()

    assert trace.state == "running"
    assert trace.stream_opened is True
    assert trace.ending is None


def test_a_stream_is_opened_once() -> None:
    trace = with_grid().start_trace(MODEL)
    trace.open_stream()

    with pytest.raises(StreamAlreadyOpened):
        trace.open_stream()
    assert trace.state == "running"

    trace.end("completed")
    with pytest.raises(StreamAlreadyOpened):
        trace.open_stream()
    assert trace.state == "ended"


@pytest.mark.parametrize("ending", ["completed", "failed", "capped", "cancelled", "dropped"])
def test_a_running_trace_ends_and_says_how(ending: str) -> None:
    trace = running(with_grid())

    trace.end(ending)  # pyright: ignore[reportArgumentType]

    assert trace.state == "ended"
    assert trace.ending == ending
    assert trace.stream_opened is True


def test_a_trace_ends_once_and_only_from_running() -> None:
    trace = with_grid().start_trace(MODEL)
    with pytest.raises(TraceNotRunning):
        trace.end("completed")
    assert trace.state == "waiting"

    trace.open_stream()
    trace.end("failed")
    with pytest.raises(TraceNotRunning):
        trace.end("completed")
    assert trace.ending == "failed"


def test_a_running_trace_counts_what_it_places() -> None:
    trace = running(with_grid())

    for kind in ("wall", "wall", "portal", "light", "wall"):
        trace.place(kind)  # pyright: ignore[reportArgumentType]

    assert (trace.walls, trace.portals, trace.lights) == (3, 1, 1)
    assert trace.placed_anything is True


def test_only_a_running_trace_places() -> None:
    trace = with_grid().start_trace(MODEL)
    with pytest.raises(TraceNotRunning):
        trace.place("wall")
    trace.open_stream()
    trace.place("light")
    trace.end("capped")
    with pytest.raises(TraceNotRunning):
        trace.place("wall")

    assert (trace.walls, trace.portals, trace.lights) == (0, 0, 1)


def test_the_counts_are_kept_after_the_trace_ends() -> None:
    trace = running(with_grid())
    trace.place("wall")
    trace.place("portal")

    trace.end("failed")

    assert (trace.walls, trace.portals, trace.lights) == (1, 1, 0)
    assert trace.placed_anything is True


# Cancel


def test_a_cancel_is_a_request_the_player_reads() -> None:
    trace = running(with_grid())

    trace.request_cancel()

    assert trace.cancel_requested is True
    assert trace.state == "running"
    assert trace.ending is None


def test_a_cancel_of_a_waiting_trace_is_kept_until_its_stream_opens() -> None:
    trace = with_grid().start_trace(MODEL)

    trace.request_cancel()
    assert trace.state == "waiting"
    trace.open_stream()

    assert trace.cancel_requested is True
    assert trace.state == "running"


def test_a_cancel_after_the_end_changes_nothing() -> None:
    trace = running(with_grid())
    trace.end("completed")

    trace.request_cancel()
    trace.request_cancel()

    assert trace.ending == "completed"
    assert trace.cancel_requested is False


# What the export reads (FR-093)


@pytest.mark.parametrize(
    ("ending", "complete"),
    [
        ("completed", True),
        ("failed", False),
        ("capped", False),
        ("cancelled", False),
        ("dropped", False),
    ],
)
def test_only_a_completed_trace_is_complete(ending: str, complete: bool) -> None:
    trace = running(with_grid())
    assert trace.complete is False

    trace.end(ending)  # pyright: ignore[reportArgumentType]

    assert trace.complete is complete


# Items that leave the map (contract 1.1.0, CR-012)


def test_a_running_trace_counts_down_what_leaves_the_map() -> None:
    trace = Trace("t", MODEL)
    trace.open_stream()
    trace.place("wall")
    trace.place("wall")
    trace.place("light")

    trace.remove("wall")
    trace.remove("light")

    assert (trace.walls, trace.portals, trace.lights) == (1, 0, 0)
    assert trace.placed_anything


def test_a_trace_whose_every_item_left_has_nothing_placed() -> None:
    trace = Trace("t", MODEL)
    trace.open_stream()
    trace.place("portal")

    trace.remove("portal")

    assert not trace.placed_anything


def test_only_a_running_trace_removes() -> None:
    trace = Trace("t", MODEL)

    with pytest.raises(TraceNotRunning):
        trace.remove("wall")


def test_nothing_is_removed_from_an_empty_count() -> None:
    trace = Trace("t", MODEL)
    trace.open_stream()
    trace.place("wall")

    with pytest.raises(ValueError, match="no portal"):
        trace.remove("portal")

    assert (trace.walls, trace.portals, trace.lights) == (1, 0, 0)
