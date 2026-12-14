"""Stopping a trace of the team (orchestrated trace, T046; spec FR-050, FR-051, FR-053,
FR-054, SC-009; plan.md "Endings, limits and the export").

The service runs under Uvicorn in the test's own event loop, so the stream, the cancel and
the dropped connection are real; the turns are scripted, the toolbox is the fake one and the
clock is moved by hand. The map of these tests, 4 by 3 cells, is cut into two tiles of 3
columns that share 2: tile 1 is traced and accepted, and the trace is stopped in tile 2, so
that accepted and provisional items are both on the map.

**Where a trace is stopped.** ``Tiles`` plays the same turns in every test; a test names one
model call of one conversation (its seat, its tile, its step from 0) and what becomes of
that call: it lasts 60 seconds on the clock, it fails, it costs more than the cap. A stop
therefore arrives at a fixed point inside a fixed call, and nothing varies between runs: one
run for each of the five agents stands for the "20 runs out of 20" of spec SC-009.

**Within 2 seconds.** After the stop the test moves the clock on a tenth of a second at a
time until the trace has ended, and requires less than ``STOP_DEADLINE_SECONDS`` to have
passed on it and in real time: a stop that waited for the call would need its 60 seconds.

**Nothing on the map is lost.** For every ending, the items the events leave on the map (the
screen's view), the items the run holds (what the export reads) and the ending's counts are
the same, and each item is in the state it had before the stop: nothing is removed, changed
or accepted because the trace stopped.

**The limits** are the segmented ones as they are: a fixed part and a part for each tile,
here 1.00 + 2 x 0.25 USD and 30 + 2 x 10 seconds.
"""

import asyncio
import re
import time
from collections.abc import AsyncGenerator, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, get_args

import pytest

from tests.api.test_team_start import Served, a_map, serve, start
from tests.contract.test_team_record import of, the, valid
from tests.replay.adapter import Reply, Timed, ask, turn
from tests.replay.kit import settle, until
from tests.replay.recorded import Stream
from tests.replay.service import API, REPOSITORY
from tracer.adapters.base import (
    AssistantEntry,
    ModelRequest,
    ModelTurn,
    ProviderFailure,
    UserEntry,
)
from tracer.api.app import session_of
from tracer.config import SegmentedSettings
from tracer.fixed import STOP_DEADLINE_SECONDS
from tracer.toolbox import ToolboxError, ToolboxTimedOut, ToolboxUnreachable
from tracer.trace.calls import CANCELLED, READER_WENT_AWAY
from tracer.trace.cost import Usage
from tracer.trace.reasons import ReasonKind
from tracer.trace.record import record_lines
from tracer.trace.run import TraceRun

CALL_SECONDS = 60.0
"""How long the call a trace is stopped during would last on the injected clock."""

SEGMENTED = SegmentedSettings(
    budget_cap_fixed=Decimal("1.00"),
    budget_cap_per_tile=Decimal("0.25"),
    max_trace_seconds_fixed=30.0,
    max_trace_seconds_per_tile=10.0,
    tile_size_cells=3,
    tile_overlap_cells=1,
)
"""Two tiles for the map of these tests: 1.50 USD and 50 seconds for the whole trace."""
CAP, TIME_LIMIT = "1.50", 50.0

IDLE_SLEEPERS = 2
"""What waits on the clock while a trace runs and its stream is read, whatever the trace
does: the limit on total time, and the stream's quiet interval."""

REASON_KINDS = {"provider_error", "provider_unavailable", "invalid_model_output", "internal_error"}
"""The four reason kinds of contract 1.0.0; the team adds none."""
ENDINGS = {"completed", "cancelled", "failed", "capped"}

# --- the turns --------------------------------------------------------------------------------


def pt(x: float, y: float) -> dict[str, float]:
    return {"x": x, "y": y}


BRIEF_TURN = turn(
    ask(
        "write_brief",
        note="The map is read.",
        style="Ink.",
        walls="Black.",
        portals="Gaps.",
        lights="Dots.",
        leave_out="Tables.",
    )
)
DONE = turn(ask("done", note="Done here."))
LOOK = turn(
    ask("crop_region", note="A look.", region={"x": 3.0, "y": 0.0, "width": 1.0, "height": 1.0})
)
_ENDS: dict[str, ModelTurn] = {
    "brief": BRIEF_TURN,
    "walls": DONE,
    "portals": DONE,
    "lights": DONE,
    "reviewer": turn(ask("accept_tile", note="The tile is right.")),
    "final_check": turn(ask("end_check", note="The map is checked.")),
}

EDGE = {1: 0.0, 2: 3.5}
"""Where each tile's items start: half a cell wide, at the side of the map that only that
tile covers, so that no role is told of an end left unconnected."""


def _placing(seat: str, tile: int) -> ModelTurn:
    x = EDGE[tile]
    if seat == "walls":
        wall = {"id": f"t{tile}-w", "a": pt(x, 0.5), "b": pt(x + 0.5, 0.5)}
        return turn(ask("place_walls", note="A wall.", walls=[wall]))
    if seat == "portals":
        portal = {"id": f"t{tile}-p", "a": pt(x, 1.5), "b": pt(x + 0.5, 1.5)}
        return turn(ask("place_portals", note="A door.", portals=[portal]))
    light = {"id": f"t{tile}-l", "position": pt(x + 0.25, 2.5)}
    return turn(ask("place_lights", note="A lamp.", lights=[light]))


def _seat(request: ModelRequest) -> str:
    """Which conversation is asking, read from the actions it is offered."""
    offered = {tool.name for tool in request.tools}
    for action, seat in (
        ("write_brief", "brief"),
        ("end_check", "final_check"),
        ("accept_tile", "reviewer"),
        ("place_walls", "walls"),
        ("place_portals", "portals"),
        ("place_lights", "lights"),
    ):
        if action in offered:
            return seat
    raise AssertionError(f"no seat of the team is offered {sorted(offered)}")


type Point = tuple[str, int, int]
"""One model call: the seat of its conversation, its tile (0 for the brief and the final
check) and its step, from 0."""
type Change = Callable[[ModelTurn], Reply]


class Tiles:
    """A script for the service, as a function of the request. On each tile the walls role
    places a wall, the portals role a portal and the light-sources role a light source, each
    in its first step, and every conversation ends in the step after. ``at`` names model
    calls and gives what is played in place of each one's turn."""

    def __init__(self, at: Mapping[Point, Change] | None = None) -> None:
        self._at = dict(at or {})
        self.asked: list[Point] = []
        """Every model call asked for, in order, retries included."""

    def __call__(self, request: ModelRequest) -> Reply:
        seat = _seat(request)
        tile = 0
        if seat not in ("brief", "final_check"):
            first = request.conversation[0]
            assert isinstance(first, UserEntry)
            tile = 2 if "This tile covers columns 1 to 4" in first.text else 1
        step = sum(isinstance(entry, AssistantEntry) for entry in request.conversation)
        point = (seat, tile, step)
        self.asked.append(point)
        places = seat in ("walls", "portals", "lights") and step == 0
        reply = _placing(seat, tile) if places else _ENDS[seat]
        change = self._at.get(point)
        return reply if change is None else change(reply)


def slow(reply: ModelTurn) -> Reply:
    return Timed(CALL_SECONDS, reply)


def only_wait(served: Served) -> None:
    """For ``while_in_flight``: nothing is set, the test only waits for the call to wait."""
    del served


# --- the map, as the events leave it and as the run holds it ----------------------------------

type OnTheMap = dict[str, tuple[str, tuple[tuple[float, float], ...], str]]
"""Each item on the map by its identifier: its kind, its points and its state."""


def _points(item: dict[str, Any]) -> tuple[tuple[float, float], ...]:
    ends = ("position",) if "position" in item else ("a", "b")
    return tuple((item[end]["x"], item[end]["y"]) for end in ends)


def shown(events: list[dict[str, Any]]) -> OnTheMap:
    """The items a screen holds after these events (the workspace contract's CR-011)."""
    items: OnTheMap = {}
    for event in events:
        kind = event["type"]
        if kind in ("wall_placed", "portal_placed", "light_placed"):
            assert event["id"] not in items
            items[event["id"]] = (
                kind.removesuffix("_placed"),
                _points(event),
                event.get("state", "accepted"),
            )
        elif kind == "items_changed":
            for item in event["items"]:
                was = items[item["id"]]
                items[item["id"]] = (was[0], _points(item), was[2])
        elif kind == "items_removed":
            for item_id in event["ids"]:
                del items[item_id]
        elif kind == "wall_opened":
            del items[event["wall_id"]]
            for piece in event["pieces"]:
                items[piece["id"]] = ("wall", _points(piece), piece["state"])
            portal = event["portal"]
            items[portal["id"]] = ("portal", _points(portal), portal["state"])
        elif kind == "items_accepted":
            for item_id in event["ids"]:
                was = items[item_id]
                items[item_id] = (was[0], was[1], "accepted")
    return items


def held(run: TraceRun) -> OnTheMap:
    """The items the run holds: what the export reads."""
    return {item.id: (item.kind, tuple(item.points), item.state) for item in run.items.items}


TILE_1 = {"t1-w": "accepted", "t1-p": "accepted", "t1-l": "accepted"}
"""Tile 1 as its reviewer left it."""


def kept(served: Served, events: list[dict[str, Any]], states: dict[str, str]) -> None:
    """The one ending is the last event, and the map is whole: what the screen was sent is
    what the run holds, in the states the items had before the stop, and the ending counts
    them."""
    assert [e["type"] for e in events if e["type"] in ENDINGS] == [events[-1]["type"]]
    on_the_map = shown(events)
    assert on_the_map == held(served.run)
    assert {item_id: item[2] for item_id, item in on_the_map.items()} == states
    kinds = [item[0] for item in on_the_map.values()]
    assert events[-1]["counts"] == {
        "walls": kinds.count("wall"),
        "portals": kinds.count("portal"),
        "lights": kinds.count("light"),
    }


# --- running a trace to a stop ----------------------------------------------------------------


def serving(tmp_path: Path, script: Tiles, **changes: Any) -> Any:
    """The service with the team, the map cut in two and the limits of these tests."""
    changes.setdefault("model_call_timeout_seconds", 2 * CALL_SECONDS)
    return serve(tmp_path, script, team={"segmented": SEGMENTED}, **changes)


async def begin(served: Served) -> dict[str, Any]:
    """Start a segmented trace of the map of these tests: the answer, with ``events_url``."""
    response = await start(served.http, await a_map(served.http), segment=True)
    assert response.status_code == 201, response.text
    started: dict[str, Any] = response.json()
    return started


async def to_the_end(
    served: Served, stream: Stream, *, tick: float = 0.1, at_most: float = CALL_SECONDS
) -> tuple[list[dict[str, Any]], float, float]:
    """Read the stream to its end, moving the clock on by ``tick`` whenever the trace waits
    on it: the events, and the time that passed on the clock and in real time. The limit on
    total time and the stream's quiet interval always wait on the clock, so the clock moves
    only when something besides them waits: the pictures of a hand-over take real time, and
    none on the clock. The test fails
    when ``at_most`` seconds pass on the clock without an ending."""
    clock = served.clock
    clock_from, real_from = clock.now(), time.perf_counter()
    rest = asyncio.ensure_future(stream.rest())
    while not rest.done():
        await settle()
        if rest.done():
            break
        assert clock.now() - clock_from < at_most, "the trace did not end in time on the clock"
        assert time.perf_counter() - real_from < 30.0, "the trace did not end"
        if clock.sleepers > IDLE_SLEEPERS:
            clock.advance(tick)
        await asyncio.sleep(0.001)
    return await rest, clock.now() - clock_from, time.perf_counter() - real_from


async def nothing_starts_after(served: Served) -> None:
    """With the clock moved far past anything still waiting, no model call and no toolbox
    call has been added, and none is in flight."""
    model_calls, toolbox_calls = len(served.adapter.requests), len(served.toolbox.calls)
    served.clock.advance(10_000.0)
    await settle()
    assert len(served.adapter.requests) == model_calls
    assert len(served.toolbox.calls) == toolbox_calls
    assert served.adapter.in_flight == 0 and served.toolbox.in_flight == 0


def sent(run: TraceRun) -> list[dict[str, Any]]:
    """Every event of the run as it is sent, for a trace whose stream was not read to its
    end."""
    return [event.model_dump(mode="json", exclude_none=True) for event in run.events.events]


@asynccontextmanager
async def ended(
    tmp_path: Path,
    at: Mapping[Point, Change],
    *,
    stop: Literal["cancel", "drop"] | None = None,
    while_in_flight: Callable[[Served], None] | None = None,
    tick: float = 0.1,
    at_most: float = CALL_SECONDS,
    **changes: Any,
) -> AsyncGenerator[tuple[Served, list[dict[str, Any]], Tiles]]:
    """A trace in which the changes of ``at`` are played, run to its ending, with the
    service still up: the service, the trace's events and the script.

    ``stop`` is what the test does once a model call waits on the clock: ``cancel`` asks for
    a cancel, ``drop`` closes the stream. ``while_in_flight`` is called at that moment, for a
    change that takes time on the clock and something to set meanwhile. After the ending,
    nothing more starts."""
    script = Tiles(at)
    events: list[dict[str, Any]] = []
    async with serving(tmp_path, script, **changes) as served:
        started = await begin(served)
        async with Stream(served.http, started["events_url"]) as stream:
            if stop is not None or while_in_flight is not None:
                await until(lambda: served.adapter.in_flight == 1)
            if while_in_flight is not None:
                while_in_flight(served)
            if stop == "cancel":
                await served.http.post(f"{API}/traces/{started['trace_id']}/cancel")
            if stop != "drop":
                events, _, _ = await to_the_end(served, stream, tick=tick, at_most=at_most)
        await asyncio.wait_for(served.run.wait(), STOP_DEADLINE_SECONDS)
        await nothing_starts_after(served)
        if stop == "drop":
            events = sent(served.run)  # No one read the ending; the run has it.
        else:
            assert events == sent(served.run)
        yield served, events, script


async def stopped_at(
    tmp_path: Path, point: Point, change: Change, **given: Any
) -> tuple[Served, list[dict[str, Any]], Tiles]:
    """A trace in which ``change`` is played at ``point``, run to its ending."""
    async with ended(tmp_path, {point: change}, **given) as (served, events, script):
        return served, events, script


# --- the turns themselves ---------------------------------------------------------------------


async def test_the_trace_left_alone_completes_with_both_tiles_accepted(tmp_path: Path) -> None:
    """What every test below stops: left alone it is the whole trace, each call made once."""
    script = Tiles()
    async with serving(tmp_path, script) as served:
        started = await begin(served)
        async with Stream(served.http, started["events_url"]) as stream:
            events, _, _ = await to_the_end(served, stream)
        run = served.run

    assert events[-1]["type"] == "completed"
    assert run.team is not None and len(run.team.tiles) == 2
    assert (str(run.budget_cap), run.max_trace_seconds) == (CAP, TIME_LIMIT)
    kept(served, events, TILE_1 | {"t2-w": "accepted", "t2-p": "accepted", "t2-l": "accepted"})
    assert len(script.asked) == len(set(script.asked))
    for stop in (*(point for point, _ in CANCELS), MID_TILE):
        assert stop in script.asked


# --- cancel, during a model call of each of the five agents (spec SC-009) ---------------------

IN_TILE_2 = TILE_1 | {"t2-w": "provisional"}
CANCELS: list[tuple[Point, dict[str, str]]] = [
    (("brief", 0, 0), {}),
    (("walls", 2, 1), IN_TILE_2),
    (("portals", 2, 1), IN_TILE_2 | {"t2-p": "provisional"}),
    (("lights", 2, 1), IN_TILE_2 | {"t2-p": "provisional", "t2-l": "provisional"}),
    (("reviewer", 2, 0), IN_TILE_2 | {"t2-p": "provisional", "t2-l": "provisional"}),
    (("final_check", 0, 0), TILE_1 | {"t2-w": "accepted", "t2-p": "accepted", "t2-l": "accepted"}),
]
"""The model call a cancel arrives during, and the map at that moment: the orchestrator in
both its parts, and each role of tile 2 in the call after its own placement."""
MID_TILE: Point = ("walls", 2, 1)
"""Where the other stops arrive: the walls role of tile 2, after it placed its wall."""


@pytest.mark.parametrize(
    ("point", "states"), CANCELS, ids=[f"{seat}, tile {tile}" for (seat, tile, _), _ in CANCELS]
)
async def test_a_cancel_during_a_model_call_of_each_agent_ends_within_two_seconds(
    tmp_path: Path, point: Point, states: dict[str, str]
) -> None:
    script = Tiles({point: slow})
    async with serving(tmp_path, script) as served:
        started = await begin(served)
        async with Stream(served.http, started["events_url"]) as stream:
            await until(lambda: served.adapter.in_flight == 1)
            assert script.asked[-1] == point
            before = held(served.run)

            response = await served.http.post(f"{API}/traces/{started['trace_id']}/cancel")
            events, on_clock, in_real_time = await to_the_end(served, stream)

        assert response.status_code == 202
        assert on_clock < STOP_DEADLINE_SECONDS and in_real_time < STOP_DEADLINE_SECONDS
        assert events[-1]["type"] == "cancelled"
        assert "reason" not in events[-1] and "reason_kind" not in events[-1]
        # Nothing was removed, changed or accepted because the trace stopped.
        kept(served, events, states)
        assert held(served.run) == before
        assert served.run.ending == CANCELLED and served.run.state == "cancelled"
        # The call was abandoned, and no model call or toolbox call followed it.
        assert served.adapter.abandoned == 1
        assert script.asked[-1] == point
        await nothing_starts_after(served)
        assert session_of(served.app).trace_running is False


async def test_a_cancelled_trace_is_recorded_as_partial_with_its_tiles_as_they_were(
    tmp_path: Path,
) -> None:
    script = Tiles({("reviewer", 2, 0): slow})
    async with serving(tmp_path, script) as served:
        started = await begin(served)
        async with Stream(served.http, started["events_url"]) as stream:
            await until(lambda: served.adapter.in_flight == 1)
            await served.http.post(f"{API}/traces/{started['trace_id']}/cancel")
            await to_the_end(served, stream)
        await served.run.wait()
        lines = valid(record_lines(served.run))

    assert [tile["outcome"] for tile in of(lines, "tile")] == ["accepted", "pending"]
    summary = the(lines, "summary")
    assert (summary["ending"], summary["reader_went_away"]) == ("cancelled", False)
    assert summary["partial"] is True and summary["export_partial_because"] == "cancelled"
    assert summary["counts"] == {"walls": 2, "portals": 2, "lights": 2}
    assert of(lines, "conversation")[-1]["outcome"] == "interrupted"


# --- the cap (spec FR-053, FR-054) ------------------------------------------------------------


def costly(reply: ModelTurn) -> Reply:
    """An answer that alone costs more than any cap of these tests."""
    return replace(reply, usage=Usage(10**9, 0, 0, 100))


async def test_the_cap_reached_in_the_middle_of_a_tile_ends_the_trace_and_keeps_the_map(
    tmp_path: Path,
) -> None:
    served, events, script = await stopped_at(tmp_path, MID_TILE, costly)

    ending = events[-1]
    assert ending["type"] == "capped"
    # The fixed part and a part for each of the two tiles: 1.00 + 2 x 0.25.
    assert ending["reason"] == f"The trace reached its budget of {CAP} USD."
    assert "reason_kind" not in ending
    kept(served, events, IN_TILE_2)
    # The answer that reached the cap is not acted on, and no call follows it.
    assert script.asked[-1] == MID_TILE
    assert served.run.state == "capped"


async def test_a_trace_that_costs_less_than_the_fixed_part_and_the_tiles_parts_is_not_capped(
    tmp_path: Path,
) -> None:
    """Between the fixed part alone (1.00) and the whole cap (1.50): the tiles' parts count."""

    def dear(reply: ModelTurn) -> Reply:
        return replace(reply, usage=Usage(1_000, 0, 0, 100))

    served, events, _ = await stopped_at(tmp_path, MID_TILE, dear)
    spent = served.run.cost.total
    per_call = spent / len(served.adapter.requests)
    # How many such calls cost 1.25: more than the fixed part, less than the cap.
    calls = int(Decimal("1.25") / per_call)

    def between(reply: ModelTurn) -> Reply:
        return replace(reply, usage=Usage(1_000 * calls, 0, 0, 100 * calls))

    (tmp_path / "again").mkdir()
    again, events, _ = await stopped_at(tmp_path / "again", MID_TILE, between)

    assert Decimal("1.00") < again.run.cost.total < Decimal(CAP)
    assert events[-1]["type"] == "completed"


# --- the time limit (spec FR-053, FR-054) -----------------------------------------------------


async def test_the_time_limit_reached_in_the_middle_of_a_tile_ends_the_trace_and_keeps_the_map(
    tmp_path: Path,
) -> None:
    """The call would last 500 seconds; the limit is 30 + 2 x 10."""
    served, events, script = await stopped_at(
        tmp_path,
        MID_TILE,
        lambda reply: Timed(500.0, reply),
        while_in_flight=only_wait,
        tick=0.5,
        at_most=TIME_LIMIT + STOP_DEADLINE_SECONDS,
        model_call_timeout_seconds=600.0,
    )

    ending = events[-1]
    assert (ending["type"], ending["reason_kind"]) == ("failed", "invalid_model_output")
    assert ending["reason"] == "The trace took longer than the 50 seconds allowed."
    assert TIME_LIMIT <= ending["elapsed_seconds"] < TIME_LIMIT + STOP_DEADLINE_SECONDS
    kept(served, events, IN_TILE_2)
    assert served.adapter.abandoned == 1 and script.asked[-1] == MID_TILE


# --- a dropped stream (spec FR-050) -----------------------------------------------------------


async def test_a_dropped_stream_in_the_middle_of_a_tile_stops_the_trace_and_keeps_the_map(
    tmp_path: Path,
) -> None:
    script = Tiles({MID_TILE: slow})
    async with serving(tmp_path, script) as served:
        started = await begin(served)
        async with Stream(served.http, started["events_url"]) as stream:
            await stream.next()
            await until(lambda: served.adapter.in_flight == 1)
        run = served.run
        clock_from, real_from = served.clock.now(), time.perf_counter()

        await asyncio.wait_for(run.wait(), STOP_DEADLINE_SECONDS)

        assert time.perf_counter() - real_from < STOP_DEADLINE_SECONDS
        assert served.clock.now() - clock_from < STOP_DEADLINE_SECONDS
        assert run.state == "cancelled" and run.ending == READER_WENT_AWAY
        assert served.adapter.abandoned == 1 and script.asked[-1] == MID_TILE
        await nothing_starts_after(served)
        # No one read the ending; the run has it, and the map as it was.
        kept(served, sent(run), IN_TILE_2)
        summary = the(valid(record_lines(run)), "summary")
        assert (summary["ending"], summary["reader_went_away"]) == ("cancelled", True)
        assert summary["counts"] == {"walls": 2, "portals": 1, "lights": 1}
        # The map can be traced again.
        assert session_of(served.app).trace_running is False


# --- the toolbox out of reach (spec FR-053) ---------------------------------------------------

UNREACHABLE = ("internal_error", "A part of the application could not be reached.")


@pytest.mark.parametrize(
    "error",
    [ToolboxUnreachable("crop_region: down"), ToolboxTimedOut("crop_region: no answer")],
    ids=["unreachable", "timed out"],
)
async def test_the_toolbox_out_of_reach_for_a_roles_call_ends_the_trace_and_keeps_the_map(
    tmp_path: Path, error: ToolboxError
) -> None:
    """The walls role of tile 2 asks for a look after its wall; the toolbox is gone by then."""

    def gone(served: Served) -> None:
        served.toolbox.answer_next("crop_region", error)

    served, events, script = await stopped_at(
        tmp_path,
        MID_TILE,
        lambda reply: Timed(1.0, LOOK),
        while_in_flight=gone,
    )

    ending = events[-1]
    assert (ending["type"], ending["reason_kind"], ending["reason"]) == ("failed", *UNREACHABLE)
    kept(served, events, IN_TILE_2)
    assert script.asked[-1] == MID_TILE
    assert served.toolbox.calls[-1].tool == "crop_region"


async def test_the_toolbox_out_of_reach_for_a_hand_over_ends_the_trace_and_keeps_the_map(
    tmp_path: Path,
) -> None:
    """The walls role of tile 2 ends its turn; the picture for the portals role cannot be
    had. The call is the backend's own, and the trace ends the same way."""

    def gone(served: Served) -> None:
        for tool in ("crop_region", "overlay_geometry"):
            served.toolbox.answer_next(tool, ToolboxUnreachable(f"{tool}: down"))

    served, events, script = await stopped_at(
        tmp_path, MID_TILE, lambda reply: Timed(1.0, reply), while_in_flight=gone
    )

    ending = events[-1]
    assert (ending["type"], ending["reason_kind"], ending["reason"]) == ("failed", *UNREACHABLE)
    kept(served, events, IN_TILE_2)
    # The portals role of tile 2 was never asked: its hand-over could not be prepared.
    assert script.asked[-1] == MID_TILE
    lines = valid(record_lines(served.run))
    assert of(lines, "toolbox_call")[-1]["handed_over"] is True
    last = of(lines, "conversation")[-1]
    assert (last["actor"]["agent"], last["outcome"]) == ("portals", "interrupted")


# --- a provider that fails (spec FR-053) ------------------------------------------------------


@pytest.mark.parametrize(
    ("failure", "kind", "reason", "attempts"),
    [
        (
            ProviderFailure("unavailable"),
            "provider_error",
            "The model provider returned an error.",
            3,
        ),
        (
            ProviderFailure("unavailable", timed_out=True),
            "provider_unavailable",
            "The model provider did not answer in time.",
            3,
        ),
        (
            ProviderFailure("rejected", key_not_accepted=True),
            "provider_error",
            "The model provider did not accept the API key.",
            1,
        ),
        (
            ProviderFailure("refused"),
            "provider_error",
            "The model provider declined to process this map.",
            1,
        ),
    ],
    ids=["error after retries", "no answer in time", "key not accepted", "refused"],
)
async def test_a_provider_failure_in_the_middle_of_a_tile_ends_the_trace_and_keeps_the_map(
    tmp_path: Path, failure: ProviderFailure, kind: str, reason: str, attempts: int
) -> None:
    served, events, script = await stopped_at(tmp_path, MID_TILE, lambda reply: failure)

    ending = events[-1]
    assert (ending["type"], ending["reason_kind"], ending["reason"]) == ("failed", kind, reason)
    kept(served, events, IN_TILE_2)
    # Tried again as often as the configuration says when that can help, and then no more.
    assert served.settings.provider_retries == 2
    assert script.asked[-attempts:] == [MID_TILE] * attempts
    assert script.asked.count(MID_TILE) == attempts
    assert served.run.state == "failed"


# --- the reason kinds stay the four of 1.0.0 --------------------------------------------------


def test_the_reason_kinds_are_the_four_of_1_0_0() -> None:
    """Every failed ending above has one of them, and the contract's schema names the same
    four (Feature 3's OQ-1; plan.md "Endings, limits and the export")."""
    schema = (REPOSITORY / "contracts/workspace/v1/schemas/events.schema.json").read_text("utf-8")
    (known,) = re.findall(r"Known kinds: ([a-z_, ]+)\.", schema)

    assert set(get_args(ReasonKind)) == REASON_KINDS == set(known.split(", "))
