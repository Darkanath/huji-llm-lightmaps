"""Requests 5 and 7 of the contract: starting a trace and reading its stream.

``POST /api/v1/traces`` and ``GET /api/v1/traces/{trace_id}/events``.

A test that must act while a trace is running starts a backend with a duration long enough
to act in, reads the first events and leaves the stream open. Cancelling is request 6 and
has its own tests.
"""

import json
import logging
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest

from standin.app import session_of
from standin.session import Trace
from tests.contract.conftest import (
    API,
    CHANGING_EVENTS,
    PLACED_KIND,
    SCENARIO_FOLDER,
    Backend,
    Document,
    StartBackend,
    StreamedEvent,
    counted,
    iter_stream,
    read_json,
    read_stream,
    replayed,
    trace_start,
    validate_body,
    validate_event,
    validate_problem,
)
from tests.contract.test_grid import (
    confirm,
    confirmed,
    get_proposal,
    opened,
    submit_flat,
    working_image,
)
from tests.contract.test_maps import accepted_image, map_details, submit

TRACES = f"{API}/traces"
ENDINGS = {"completed", "failed", "capped", "cancelled"}
PLACED = PLACED_KIND

LONG_SECONDS = 30.0
"""A duration no test waits out: the trace is still running whenever the test acts."""
STOP_SECONDS = 2.0
"""How soon a trace whose reader went away must have stopped."""


# What the configuration says


def models(backend: Backend) -> list[Document]:
    """Every configured model, in order, each with its provider's id as ``provider``."""
    return [
        model | {"provider": provider["id"]}
        for provider in backend.configuration["workspace"]["providers"]
        for model in provider["models"]
    ]


def first_model(backend: Backend) -> Document:
    return models(backend)[0]


# The requests


def start(http: httpx.Client, map_id: str, model_id: str, **stated: object) -> httpx.Response:
    """Start a trace as a screen of 1.1 does: ``changeable_geometry`` is always stated."""
    return http.post(TRACES, json=trace_start(map_id, model_id, **stated))


def started(response: httpx.Response) -> Document:
    assert response.status_code == 201, response.text
    assert response.headers["content-type"].split(";")[0] == "application/json"
    body: Document = response.json()
    validate_body("TraceStarted", body)
    return body


def with_grid(
    backend: Backend, http: httpx.Client, width: int = 400, height: int = 300, columns: int = 4
) -> str:
    """Submit a map of this size and confirm its grid; the map's id is returned."""
    map_id = submit_flat(backend, http, width, height)
    confirmed(confirm(http, map_id, columns, True))
    return map_id


def start_on_a_grid(backend: Backend, http: httpx.Client) -> tuple[str, Document]:
    """A map with a confirmed grid and a trace started on it: the map's id and the trace."""
    map_id = with_grid(backend, http)
    return map_id, started(start(http, map_id, first_model(backend)["id"]))


@contextmanager
def open_stream(http: httpx.Client, address: str, read: int = 2) -> Generator[list[StreamedEvent]]:
    """The stream at ``address``, left open after its first ``read`` events were read."""
    with http.stream("GET", address) as response:
        events = iter_stream(response)
        yield [next(events) for _ in range(read)]


def wait_until_started(http: httpx.Client, map_id: str, model_id: str) -> Document:
    """Start a trace as soon as the backend takes one: the trace before it has stopped."""
    deadline = time.monotonic() + STOP_SECONDS
    while True:
        response = start(http, map_id, model_id)
        if response.status_code == 201 or time.monotonic() > deadline:
            return started(response)
        validate_problem(response, 409, "trace_running")
        time.sleep(0.02)


def with_scenario(start_backend: StartBackend, tmp_path: Path, **changes: Any) -> Backend:
    """A backend whose active scenario is the sample trace with these fields changed."""
    scenario: dict[str, Any] = read_json(SCENARIO_FOLDER / "success.json")
    scenario |= changes
    folder = tmp_path / "scenarios"
    folder.mkdir()
    (folder / "changed.json").write_text(json.dumps(scenario), encoding="utf-8")
    return start_backend(scenario="changed", scenario_folder=folder)


# Starting a trace


def test_start_returns_the_trace_and_where_its_events_are(
    backend: Backend, client: httpx.Client
) -> None:
    map_id = with_grid(backend, client)

    trace = started(start(client, map_id, first_model(backend)["id"]))

    assert trace["events_url"] == f"{TRACES}/{trace['trace_id']}/events"


def test_every_configured_model_starts_a_trace(backend: Backend, client: httpx.Client) -> None:
    map_id = with_grid(backend, client)

    ids = {started(start(client, map_id, model["id"]))["trace_id"] for model in models(backend)}

    assert len(ids) == len(models(backend)), "each trace has an id of its own"


def test_a_start_without_a_confirmed_grid_is_refused(
    backend: Backend, client: httpx.Client
) -> None:
    map_id = submit_flat(backend, client, 400, 300)

    problem = validate_problem(
        start(client, map_id, first_model(backend)["id"]), 409, "grid_not_confirmed"
    )

    assert "limit" not in problem


def test_a_start_with_a_model_that_is_not_offered_is_refused(
    backend: Backend, client: httpx.Client
) -> None:
    map_id = with_grid(backend, client)

    validate_problem(start(client, map_id, "no-such-model"), 422, "model_unknown")

    # Nothing was started: the grid's own trace can still be.
    started(start(client, map_id, first_model(backend)["id"]))


def test_a_start_with_a_model_of_a_provider_without_a_key_is_refused(
    start_backend: StartBackend, tmp_path: Path
) -> None:
    committed = models(start_backend())
    keyless = committed[-1]["provider"]
    backend = with_scenario(start_backend, tmp_path, providers_without_key=[keyless])
    with backend.client() as client:
        map_id = with_grid(backend, client)
        for model in models(backend):
            response = start(client, map_id, model["id"])
            if model["provider"] == keyless:
                validate_problem(response, 409, "provider_key_missing")
            else:
                started(response)


def test_a_start_on_an_unknown_map_is_not_found(backend: Backend, client: httpx.Client) -> None:
    with_grid(backend, client)  # A map is held, but it is not the one asked for.

    validate_problem(start(client, "no-such-map", first_model(backend)["id"]), 404, "map_not_found")


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"map_id": "a-map"},
        {"model_id": "a-model"},
        {"map_id": 7, "model_id": "a-model"},
        {"map_id": "a-map", "model_id": ["a-model"]},
        {"map_id": "", "model_id": "a-model"},
        {"map_id": "a-map", "model_id": "a-model", "segment": "yes"},
        {"map_id": "a-map", "model_id": "a-model", "changeable_geometry": 1},
        ["a-map", "a-model"],
        "a-map",
    ],
)
def test_a_body_that_is_not_a_trace_start_is_an_invalid_request(
    backend: Backend, client: httpx.Client, body: object
) -> None:
    with_grid(backend, client)

    validate_problem(client.post(TRACES, json=body), 422, "invalid_request")


def test_a_start_while_a_trace_is_running_is_refused(start_backend: StartBackend) -> None:
    backend = start_backend(duration_seconds=LONG_SECONDS)
    with backend.client() as client:
        map_id, trace = start_on_a_grid(backend, client)
        with open_stream(client, trace["events_url"]):
            for model in models(backend)[:2]:
                validate_problem(start(client, map_id, model["id"]), 409, "trace_running")


# The stream


def test_every_event_of_the_stream_is_an_event_of_the_contract(
    backend: Backend, client: httpx.Client
) -> None:
    _, trace = start_on_a_grid(backend, client)

    with client.stream("GET", trace["events_url"]) as response:
        events = list(iter_stream(response))
        assert response.headers["cache-control"] == "no-cache"
        # What stops nginx holding events back (research.md R6).
        assert response.headers["x-accel-buffering"] == "no"

    assert len(events) > 10
    for position, event in enumerate(events, start=1):
        validate_event(event.data)
        assert event.event == event.data["type"]
        assert event.id == str(event.data["seq"])
        assert event.data["seq"] == position
        assert event.data["trace_id"] == trace["trace_id"]


def test_the_stream_ends_after_exactly_one_ending_event(
    backend: Backend, client: httpx.Client
) -> None:
    """CR-003. ``read_stream`` returns only when the backend has closed the stream."""
    _, trace = start_on_a_grid(backend, client)

    events = read_stream(client, trace["events_url"])

    types = [event.event for event in events]
    assert [kind for kind in types if kind in ENDINGS] == ["completed"]
    assert types[-1] == "completed"


def test_the_sample_trace_holds_what_fr_081_asks_for(
    backend: Backend, client: httpx.Client
) -> None:
    _, trace = start_on_a_grid(backend, client)

    events = [event.data for event in read_stream(client, trace["events_url"])]

    phases = [event for event in events if event["type"] == "phase_started"]
    assert len(phases) >= 3
    assert [phase["position"] for phase in phases] == list(range(1, len(phases) + 1))
    assert {phase["total"] for phase in phases} == {len(phases)}
    assert any(event["type"] == "reasoning" for event in events)
    outcomes = {event["outcome"] for event in events if event["type"] == "tool_call"}
    assert outcomes == {"succeeded", "failed"}
    assert set(PLACED) <= {event["type"] for event in events}


def test_the_ending_reports_what_was_sent_and_the_model_chosen(
    backend: Backend, client: httpx.Client
) -> None:
    map_id = with_grid(backend, client)
    model = models(backend)[1]
    trace = started(start(client, map_id, model["id"]))

    events = [event.data for event in read_stream(client, trace["events_url"])]

    ending = events[-1]
    assert ending["counts"] == counted(replayed(events))
    assert ending["model"] == {"id": model["id"], "name": model["name"]}
    assert ending["elapsed_seconds"] > 0
    assert ending["cost"] == read_json(SCENARIO_FOLDER / "success.json")["trace"]["cost"]
    ids = [event["id"] for event in events if event["type"] in PLACED]
    assert len(set(ids)) == len(ids)


@pytest.mark.parametrize(
    ("width", "height", "columns"),
    [(400, 300, 4), (2800, 2100, 40), (60, 60, 1), (700, 6000, 7), (1300, 100, 13)],
)
def test_every_coordinate_lies_inside_the_confirmed_grid(
    backend: Backend, client: httpx.Client, width: int, height: int, columns: int
) -> None:
    """CR-001, FR-081: in grid cells of the confirmed grid, whatever map was loaded."""
    map_id = submit_flat(backend, client, width, height)
    grid = confirmed(confirm(client, map_id, columns, True))
    trace = started(start(client, map_id, first_model(backend)["id"]))

    events = [event.data for event in read_stream(client, trace["events_url"])]

    points = list[Document]()
    for event in events:
        if event["type"] in ("wall_placed", "portal_placed"):
            points += [event["a"], event["b"]]
        elif event["type"] == "light_placed":
            points.append(event["position"])
    assert points
    for point in points:
        assert 0 <= point["x"] <= grid["columns"], point
        assert 0 <= point["y"] <= grid["rows"], point


def test_the_events_are_spread_over_the_configured_duration(start_backend: StartBackend) -> None:
    duration = 0.6
    backend = start_backend(duration_seconds=duration)
    with backend.client() as client:
        _, trace = start_on_a_grid(backend, client)
        arrived = list[float]()
        with client.stream("GET", trace["events_url"]) as response:
            for _ in iter_stream(response):
                arrived.append(time.monotonic())

    assert duration * 0.8 <= arrived[-1] - arrived[0] <= duration + 1.0
    # One by one, not all at the end: half of them have come by three quarters of the time.
    assert arrived[len(arrived) // 2] - arrived[0] <= duration * 0.75


def test_the_events_of_an_unknown_trace_are_not_found(
    backend: Backend, client: httpx.Client
) -> None:
    start_on_a_grid(backend, client)  # A trace is held, but it is not the one asked for.

    validate_problem(client.get(f"{TRACES}/no-such-trace/events"), 404, "trace_not_found")


# A trace cannot be rejoined (CR-010)


def test_a_second_opening_of_an_ended_trace_is_refused(
    backend: Backend, client: httpx.Client
) -> None:
    _, trace = start_on_a_grid(backend, client)
    read_stream(client, trace["events_url"])

    validate_problem(client.get(trace["events_url"]), 409, "stream_already_opened")


def test_a_second_opening_of_a_running_trace_is_refused_and_the_first_goes_on(
    start_backend: StartBackend,
) -> None:
    backend = start_backend(duration_seconds=1.0)
    with backend.client() as client:
        _, trace = start_on_a_grid(backend, client)
        with client.stream("GET", trace["events_url"]) as response:
            events = iter_stream(response)
            first = [next(events), next(events)]

            validate_problem(client.get(trace["events_url"]), 409, "stream_already_opened")

            rest = list(events)

    seqs = [event.data["seq"] for event in first + rest]
    assert seqs == list(range(1, len(seqs) + 1))
    assert rest[-1].event == "completed"


# A waiting trace


def test_a_trace_whose_stream_was_never_opened_is_replaced_by_the_next_start(
    backend: Backend, client: httpx.Client
) -> None:
    map_id, waiting = start_on_a_grid(backend, client)

    trace = started(start(client, map_id, first_model(backend)["id"]))

    assert trace["trace_id"] != waiting["trace_id"]
    validate_problem(client.get(waiting["events_url"]), 404, "trace_not_found")
    events = read_stream(client, trace["events_url"])
    assert events[0].data["seq"] == 1, "every event from the first is on the stream"
    assert events[-1].event == "completed"


# The reader goes away (CR-010, FR-094)


def test_closing_the_streams_connection_stops_the_trace(start_backend: StartBackend) -> None:
    backend = start_backend(duration_seconds=LONG_SECONDS)
    with backend.client() as client:
        map_id, trace = start_on_a_grid(backend, client)
        with open_stream(client, trace["events_url"]):
            # Running: nothing else can start.
            validate_problem(
                start(client, map_id, first_model(backend)["id"]), 409, "trace_running"
            )
        # The connection is closed here, long before the trace would have ended.

        # Seen through the contract: the next start succeeds, and soon.
        closed = time.monotonic()
        following = wait_until_started(client, map_id, first_model(backend)["id"])
        assert time.monotonic() - closed < STOP_SECONDS
        assert following["trace_id"] != trace["trace_id"]

        # A trace cannot be rejoined, and the one that stopped is discarded by the next.
        validate_problem(client.get(trace["events_url"]), 404, "trace_not_found")


def test_a_trace_whose_reader_went_away_is_ended_and_never_completed(
    start_backend: StartBackend,
) -> None:
    """The same, seen in the stand-in's own state: it stopped, and not by running out."""
    backend = start_backend(duration_seconds=LONG_SECONDS)
    application = backend.application
    assert application is not None

    def held() -> Trace:
        trace = session_of(application).trace
        assert trace is not None
        return trace

    with backend.client() as client:
        _, trace = start_on_a_grid(backend, client)
        with open_stream(client, trace["events_url"], read=3):
            assert held().trace_id == trace["trace_id"]
            assert held().state == "running"

        deadline = time.monotonic() + STOP_SECONDS
        while held().state != "ended" and time.monotonic() < deadline:
            time.sleep(0.01)
        assert held().state == "ended"
        assert held().ending == "dropped"
        assert not held().complete

        # Once is all: the stream cannot be opened again.
        validate_problem(client.get(trace["events_url"]), 409, "stream_already_opened")


def test_after_the_reader_went_away_the_map_and_the_grid_can_change_again(
    start_backend: StartBackend,
) -> None:
    backend = start_backend(duration_seconds=LONG_SECONDS)
    with backend.client() as client:
        map_id, trace = start_on_a_grid(backend, client)
        with open_stream(client, trace["events_url"]):
            pass
        wait_until_started(client, map_id, first_model(backend)["id"])

        confirmed(confirm(client, map_id, 5, True))
        map_details(submit(client, accepted_image(backend)))


# A new trace discards the one before it (CR-004)


def test_a_new_trace_discards_the_previous_one(backend: Backend, client: httpx.Client) -> None:
    map_id, first = start_on_a_grid(backend, client)
    read_stream(client, first["events_url"])

    second = started(start(client, map_id, first_model(backend)["id"]))

    assert second["trace_id"] != first["trace_id"]
    # Not "already opened": the trace is gone.
    validate_problem(client.get(first["events_url"]), 404, "trace_not_found")
    events = read_stream(client, second["events_url"])
    assert {event.data["trace_id"] for event in events} == {second["trace_id"]}
    assert events[0].data["seq"] == 1
    assert events[-1].event == "completed"


# While a trace is running, the map and the grid are locked


def test_while_a_trace_is_running_a_map_and_a_grid_are_refused_and_change_nothing(
    start_backend: StartBackend,
) -> None:
    backend = start_backend(duration_seconds=1.0)
    with backend.client() as client:
        # 6 columns of 66 pixels on 400 by 300: 4 rows, and a crop to 396 by 264.
        map_id = with_grid(backend, client, 400, 300, 6)
        trace = started(start(client, map_id, first_model(backend)["id"]))
        with client.stream("GET", trace["events_url"]) as response:
            events = iter_stream(response)
            first = [next(events), next(events)]

            problem = validate_problem(
                submit(client, accepted_image(backend), "other.png"), 409, "trace_running"
            )
            assert "limit" not in problem
            validate_problem(confirm(client, map_id, 4, True), 409, "trace_running")
            # Refused for the state of the session, whatever was sent.
            validate_problem(submit(client, b"not an image"), 409, "trace_running")
            validate_problem(confirm(client, map_id, 0, False), 409, "trace_running")

            # Nothing changed: the map is still held, with the grid it had.
            get_proposal(client, map_id)
            assert opened(working_image(client, map_id).content).size == (396, 264)

            rest = list(events)

    # And the trace went on to its end, on that grid.
    seqs = [event.data["seq"] for event in first + rest]
    assert seqs == list(range(1, len(seqs) + 1))
    assert rest[-1].event == "completed"
    for event in first + rest:
        if event.event in ("wall_placed", "portal_placed"):
            for point in (event.data["a"], event.data["b"]):
                assert 0 <= point["x"] <= 6
                assert 0 <= point["y"] <= 4


def test_once_the_trace_has_ended_a_grid_and_a_map_are_taken_again(
    backend: Backend, client: httpx.Client
) -> None:
    map_id, trace = start_on_a_grid(backend, client)
    read_stream(client, trace["events_url"])

    confirmed(confirm(client, map_id, 5, True))
    map_details(submit(client, accepted_image(backend)))


# The log


def test_one_line_is_logged_when_a_trace_ends_with_how(
    start_backend: StartBackend, caplog: pytest.LogCaptureFixture
) -> None:
    backend = start_backend(duration_seconds=LONG_SECONDS)
    if backend.application is None:
        pytest.skip("the log of another backend cannot be read")
    with backend.client() as client, caplog.at_level(logging.INFO, logger="standin.traces"):
        map_id, trace = start_on_a_grid(backend, client)
        with open_stream(client, trace["events_url"]):
            pass
        wait_until_started(client, map_id, first_model(backend)["id"])

    lines = [record.getMessage() for record in caplog.records]
    assert len(lines) == 1
    assert lines[0].startswith(f"trace {trace['trace_id']} ended: dropped")


def test_a_completed_trace_is_logged_as_completed(
    backend: Backend, client: httpx.Client, caplog: pytest.LogCaptureFixture
) -> None:
    if backend.application is None:
        pytest.skip("the log of another backend cannot be read")
    with caplog.at_level(logging.INFO, logger="standin.traces"):
        _, trace = start_on_a_grid(backend, client)
        events = read_stream(client, trace["events_url"])
        deadline = time.monotonic() + STOP_SECONDS
        while not caplog.records and time.monotonic() < deadline:
            time.sleep(0.01)

    counts = events[-1].data["counts"]
    assert [record.getMessage() for record in caplog.records] == [
        f"trace {trace['trace_id']} ended: completed, with {counts['walls']} walls, "
        f"{counts['portals']} portals and {counts['lights']} lights placed"
    ]


# Contract 1.1.0: geometry that changes (CR-011 to CR-014)


def exported_counts(http: httpx.Client, map_id: str) -> dict[str, int] | None:
    """How many items of each kind the exported file holds; None when there is no file."""
    response = http.get(f"{API}/maps/{map_id}/export")
    if response.status_code != 200:
        validate_problem(response, 409, "nothing_to_export")
        return None
    file: Document = response.json()
    return {
        "walls": len(file["line_of_sight"]),
        "portals": len(file["portals"]),
        "lights": len(file["lights"]),
    }


def assert_holds_the_rules_of_changing_geometry(
    http: httpx.Client, map_id: str, model_id: str, events: list[Document]
) -> dict[str, Document]:
    """What CR-011 to CR-014 ask of one trace read to its end, whatever the backend; the map
    its events leave is returned."""
    for event in events:
        validate_event(event)
    # CR-011: ``replayed`` fails at an event naming an item that is not on the map.
    on_map = replayed(events)
    # CR-012: the ending counts what is on the map, both states together.
    assert events[-1]["counts"] == counted(on_map)
    # CR-013: the export holds those items. A simulated backend gives its one sample file.
    simulated = http.get(f"{API}/settings").json()["simulated"]
    held = exported_counts(http, map_id)
    if not on_map:
        assert held is None
    elif not simulated:
        assert held == counted(on_map)
    # CR-014: a trace that changed, removed or opened is refused to a screen that does not
    # state that it applies such changes, and that refusal starts nothing.
    if CHANGING_EVENTS & {event["type"] for event in events}:
        for stated in ({"changeable_geometry": False}, {"changeable_geometry": None}):
            body = trace_start(map_id, model_id, **stated)
            if body["changeable_geometry"] is None:
                del body["changeable_geometry"]
            problem = validate_problem(http.post(TRACES, json=body), 409, "screen_too_old")
            assert problem["message"].strip()
    return on_map


def test_a_trace_holds_the_rules_of_changing_geometry(
    backend: Backend, client: httpx.Client
) -> None:
    """Run against every backend, with whatever trace it gives."""
    map_id = with_grid(backend, client)
    model_id = first_model(backend)["id"]
    trace = started(start(client, map_id, model_id))

    events = [event.data for event in read_stream(client, trace["events_url"])]

    assert_holds_the_rules_of_changing_geometry(client, map_id, model_id, events)


def test_a_start_may_state_the_segment_choice(backend: Backend, client: httpx.Client) -> None:
    """``segment`` is optional and a backend that does not offer segmentation ignores it."""
    map_id = with_grid(backend, client)
    model_id = first_model(backend)["id"]

    for segment in (True, False):
        started(start(client, map_id, model_id, segment=segment))


def test_the_changes_scenario_changes_removes_opens_and_accepts(
    start_backend: StartBackend,
) -> None:
    """The stand-in's seventh scenario shows every addition of 1.1.0 in one trace."""
    backend = start_backend(scenario="changes")
    with backend.client() as http:
        map_id = with_grid(backend, http)
        model_id = first_model(backend)["id"]
        trace = started(start(http, map_id, model_id))
        events = [event.data for event in read_stream(http, trace["events_url"])]

        on_map = assert_holds_the_rules_of_changing_geometry(http, map_id, model_id, events)

    types = [event["type"] for event in events]
    assert {kind: types.count(kind) for kind in sorted(CHANGING_EVENTS)} == {
        "items_changed": 2,
        "items_removed": 2,
        "wall_opened": 1,
    }
    assert types.count("items_accepted") == 2
    assert types[-1] == "completed"
    placed_events = [event for event in events if event["type"] in PLACED]
    assert {event["state"] for event in placed_events} == {"provisional"}
    assert counted(on_map) != counted(replayed(placed_events)), "the map is not what was placed"
    assert {item["state"] for item in on_map.values()} == {"accepted"}


def test_the_changes_scenario_is_refused_to_a_screen_of_1_0(start_backend: StartBackend) -> None:
    """CR-014: a start that states nothing is a 1.0 screen's, and no trace exists after it."""
    backend = start_backend(scenario="changes")
    with backend.client() as http:
        map_id = with_grid(backend, http)
        model_id = first_model(backend)["id"]

        refusal = http.post(TRACES, json={"map_id": map_id, "model_id": model_id})

        validate_problem(refusal, 409, "screen_too_old")
        assert backend.application is not None
        assert session_of(backend.application).trace is None
        # Nothing is running, so the same screen can still confirm another grid.
        confirmed(confirm(http, map_id, 4, True))


def test_a_scenario_that_only_places_serves_a_screen_of_1_0(
    start_backend: StartBackend,
) -> None:
    """The versioning paragraph of the README: a backend that only places needs no statement."""
    backend = start_backend(scenario="success")
    with backend.client() as http:
        map_id = with_grid(backend, http)

        response = http.post(
            TRACES, json={"map_id": map_id, "model_id": first_model(backend)["id"]}
        )

        trace = started(response)
        events = [event.data for event in read_stream(http, trace["events_url"])]
    assert not CHANGING_EVENTS & {event["type"] for event in events}
    assert not any("state" in event for event in events)
