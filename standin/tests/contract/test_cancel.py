"""Request 6 of the contract: cancelling a trace, and what the export says after a trace
that did not complete.

``POST /api/v1/traces/{trace_id}/cancel``.

The answer says only that the request was received. The trace's end is reported on its
stream: ``cancelled``, with the counts of what was sent, within 2 seconds (SC-008), and
nothing after it; or the ending event that was sent first (CR-003). A cancel changes nothing
but the trace: the map, the grid and what was placed are as they were (FR-047).

After ``cancelled``, ``failed`` and ``capped`` the export is the file, marked ``partial``
(CR-005); when nothing was placed there is nothing to export (FR-093).

A test cancels from the same client that reads the stream, between two events, as the
screen does.
"""

import logging
import time
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.contract.conftest import (
    API,
    Backend,
    Document,
    StartBackend,
    StreamedEvent,
    iter_stream,
    read_stream,
    validate_body,
    validate_event,
    validate_problem,
)
from tests.contract.test_export import (
    COMPLETENESS,
    assert_is_the_sample,
    ending,
    export,
    exported,
    scenario_events,
)
from tests.contract.test_grid import confirm, confirmed, working_image_address
from tests.contract.test_traces import (
    ENDINGS,
    LONG_SECONDS,
    PLACED,
    first_model,
    start,
    start_on_a_grid,
    started,
    with_scenario,
)

CANCEL_SECONDS = 2.0
"""How soon after a cancel the stream must have ended with ``cancelled`` (SC-008)."""
FAR_APART_SECONDS = 300.0
"""A duration that puts the sample trace's second event six seconds after its first: a
trace cancelled between the two cannot end in time by waiting for the next event."""
PLACING_SECONDS = 2.0
"""A duration over which the sample trace places its first wall within half a second and
its last item more than a second later: time to cancel partway."""


# The request and its answer


def cancel_address(trace_id: str) -> str:
    return f"{API}/traces/{trace_id}/cancel"


def cancel(http: httpx.Client, trace_id: str) -> httpx.Response:
    return http.post(cancel_address(trace_id))


def accepted(response: httpx.Response, trace_id: str) -> Document:
    """Fail unless the answer is ``CancelAccepted`` for this trace."""
    assert response.status_code == 202, response.text
    assert response.headers["content-type"].split(";")[0] == "application/json"
    body: Document = response.json()
    validate_body("CancelAccepted", body)
    assert body == {"trace_id": trace_id}
    return body


@dataclass(slots=True)
class Cancelled:
    """A stream that was cancelled partway."""

    before: list[StreamedEvent]
    """The events read before the cancel was sent."""
    after: list[StreamedEvent] = field(default_factory=list[StreamedEvent])
    """The events read from then until the backend ended the stream."""
    seconds: float = 0.0
    """From the cancel being sent to the stream having ended."""

    @property
    def events(self) -> list[StreamedEvent]:
        return self.before + self.after

    @property
    def last(self) -> Document:
        return self.events[-1].data


def placed(events: list[StreamedEvent]) -> dict[str, int]:
    """How many items of each kind the events placed, as an ending event counts them."""
    counts = dict.fromkeys(PLACED.values(), 0)
    for event in events:
        if event.event in PLACED:
            counts[PLACED[event.event]] += 1
    return counts


def read_then_cancel(
    http: httpx.Client, trace: Document, *, until: str | None = None, read: int = 1
) -> Cancelled:
    """Read the stream's first ``read`` events, or up to the first event of the type
    ``until``; send the cancel; then read whatever follows until the backend ends the stream."""
    with http.stream("GET", trace["events_url"]) as response:
        events = iter_stream(response)
        before = list[StreamedEvent]()
        for event in events:
            before.append(event)
            if (event.event == until) if until is not None else (len(before) == read):
                break
        result = Cancelled(before=before)
        asked = time.monotonic()
        accepted(cancel(http, trace["trace_id"]), trace["trace_id"])
        result.after = list(events)
        result.seconds = time.monotonic() - asked
    return result


@contextmanager
def running_trace(
    start_backend: StartBackend, duration_seconds: float
) -> Generator[tuple[Backend, httpx.Client, str, Document]]:
    """A backend, its client, a map with a confirmed grid and a trace started on it."""
    backend = start_backend(duration_seconds=duration_seconds)
    with backend.client() as client:
        map_id, trace = start_on_a_grid(backend, client)
        yield backend, client, map_id, trace


# Cancel is accepted, and the stream ends with "cancelled"


def test_cancel_of_a_running_trace_is_accepted(start_backend: StartBackend) -> None:
    with (
        running_trace(start_backend, LONG_SECONDS) as (_, client, _, trace),
        client.stream("GET", trace["events_url"]) as response,
    ):
        next(iter_stream(response))

        body = accepted(cancel(client, trace["trace_id"]), trace["trace_id"])

    assert set(body) == {"trace_id"}


def test_after_a_cancel_the_stream_ends_with_cancelled_within_two_seconds(
    start_backend: StartBackend,
) -> None:
    """SC-008. The next event of the scenario is six seconds away, so the stream ends in
    time only if the cancel itself ends it."""
    with running_trace(start_backend, FAR_APART_SECONDS) as (_, client, _, trace):
        stream = read_then_cancel(client, trace)

    assert [event.event for event in stream.after] == ["cancelled"]
    assert stream.seconds < CANCEL_SECONDS


def test_the_cancelled_event_is_an_event_of_the_contract_and_the_last(
    start_backend: StartBackend,
) -> None:
    with running_trace(start_backend, PLACING_SECONDS) as (_, client, _, trace):
        stream = read_then_cancel(client, trace, until="wall_placed")

    for event in stream.events:
        validate_event(event.data)
        assert event.event == event.data["type"]
        assert event.id == str(event.data["seq"])
        assert event.data["trace_id"] == trace["trace_id"]
    # ``seq`` goes on from the events before it, with no gap.
    assert [event.data["seq"] for event in stream.events] == list(range(1, len(stream.events) + 1))
    # Exactly one ending event, the last (CR-003): nothing follows it.
    assert [event.event for event in stream.events if event.event in ENDINGS] == ["cancelled"]
    assert stream.events[-1].event == "cancelled"
    # A cancelled trace reports no reason and no model; time and cost are given or null.
    assert set(stream.last) == {"type", "trace_id", "seq", "counts", "elapsed_seconds", "cost"}
    assert stream.last["elapsed_seconds"] is None or stream.last["elapsed_seconds"] >= 0


def test_the_cancelled_event_counts_what_was_sent(start_backend: StartBackend) -> None:
    """Geometry is on the map by then: the counts are of exactly the items the stream sent."""
    with running_trace(start_backend, PLACING_SECONDS) as (_, client, _, trace):
        # The sample trace's third wall, with its remaining walls, portals and lights to come.
        stream = read_then_cancel(client, trace, read=10)

    assert stream.events[-1].event == "cancelled"
    sent = placed(stream.events)
    assert stream.last["counts"] == sent
    assert sent["walls"] >= 3
    assert sent["lights"] == 0, "the trace was stopped partway"
    assert stream.seconds < CANCEL_SECONDS


def test_a_trace_cancelled_before_it_placed_anything_counts_nothing(
    start_backend: StartBackend,
) -> None:
    with running_trace(start_backend, LONG_SECONDS) as (_, client, _, trace):
        stream = read_then_cancel(client, trace)

    assert stream.events[-1].event == "cancelled"
    assert stream.last["counts"] == {"walls": 0, "portals": 0, "lights": 0}


def test_a_cancel_sent_twice_is_accepted_twice_and_ends_the_trace_once(
    start_backend: StartBackend,
) -> None:
    with (
        running_trace(start_backend, LONG_SECONDS) as (_, client, _, trace),
        client.stream("GET", trace["events_url"]) as response,
    ):
        events = iter_stream(response)
        next(events)
        accepted(cancel(client, trace["trace_id"]), trace["trace_id"])
        accepted(cancel(client, trace["trace_id"]), trace["trace_id"])
        rest = list(events)

    assert [event.event for event in rest] == ["cancelled"]


# What a cancel leaves as it was (FR-047)


def test_after_a_cancel_the_trace_is_over_and_the_next_one_starts(
    start_backend: StartBackend,
) -> None:
    with running_trace(start_backend, LONG_SECONDS) as (backend, client, map_id, trace):
        read_then_cancel(client, trace)

        # Not running any more: a start is taken at once, with no waiting.
        following = started(start(client, map_id, first_model(backend)["id"]))
        assert following["trace_id"] != trace["trace_id"]


def test_a_cancelled_trace_cannot_be_rejoined(start_backend: StartBackend) -> None:
    with running_trace(start_backend, LONG_SECONDS) as (_, client, _, trace):
        read_then_cancel(client, trace)

        validate_problem(client.get(trace["events_url"]), 409, "stream_already_opened")


def test_a_cancel_changes_nothing_of_the_map_and_the_grid(start_backend: StartBackend) -> None:
    with running_trace(start_backend, LONG_SECONDS) as (_, client, map_id, trace):
        image_before = client.get(working_image_address(map_id))
        assert image_before.status_code == 200, image_before.text

        read_then_cancel(client, trace)

        image_after = client.get(working_image_address(map_id))
        assert image_after.status_code == 200, image_after.text
        assert image_after.content == image_before.content
        # The grid is still confirmed, and can be confirmed again now that nothing runs.
        confirmed(confirm(client, map_id, 4, True))


# A trace that has already ended


def test_cancel_of_a_completed_trace_is_accepted_and_changes_nothing(
    backend: Backend, client: httpx.Client
) -> None:
    map_id, trace = start_on_a_grid(backend, client)
    events = read_stream(client, trace["events_url"])
    assert events[-1].event == "completed"
    before = exported(export(client, map_id))
    assert before.headers[COMPLETENESS] == "complete"

    accepted(cancel(client, trace["trace_id"]), trace["trace_id"])

    # The one outcome stays (CR-003): the export is still that of a completed trace.
    after = exported(export(client, map_id))
    assert after.headers[COMPLETENESS] == "complete"
    assert after.content == before.content
    validate_problem(client.get(trace["events_url"]), 409, "stream_already_opened")


def test_cancel_of_a_cancelled_trace_is_accepted_and_changes_nothing(
    start_backend: StartBackend,
) -> None:
    with running_trace(start_backend, PLACING_SECONDS) as (_, client, map_id, trace):
        read_then_cancel(client, trace, until="wall_placed")
        before = exported(export(client, map_id))

        accepted(cancel(client, trace["trace_id"]), trace["trace_id"])

        after = exported(export(client, map_id))
        assert after.headers[COMPLETENESS] == before.headers[COMPLETENESS] == "partial"


def test_an_ending_already_sent_is_the_outcome_whatever_cancel_follows(
    start_backend: StartBackend, tmp_path: Path
) -> None:
    """CR-003, at the edge: the trace failed, then the cancel arrives. It stays failed."""
    failed = {"type": "failed", "reason_kind": "provider_error", "reason": "The provider failed."}
    backend = with_scenario(
        start_backend,
        tmp_path,
        trace={"events": [*scenario_events(keep=12), ending(failed)], "cost": None},
    )
    with backend.client() as client:
        map_id, trace = start_on_a_grid(backend, client)
        events = read_stream(client, trace["events_url"])

        accepted(cancel(client, trace["trace_id"]), trace["trace_id"])

        assert [event.event for event in events if event.event in ENDINGS] == ["failed"]
        assert exported(export(client, map_id)).headers[COMPLETENESS] == "partial"


# A trace whose stream was never opened


def test_a_trace_cancelled_before_its_stream_is_opened_ends_as_cancelled_when_it_is(
    backend: Backend, client: httpx.Client
) -> None:
    """Accepted like any other. The trace has done nothing yet, and never will."""
    _, trace = start_on_a_grid(backend, client)

    accepted(cancel(client, trace["trace_id"]), trace["trace_id"])

    events = read_stream(client, trace["events_url"])
    assert [event.event for event in events] == ["cancelled"]
    validate_event(events[0].data)
    assert events[0].data["seq"] == 1
    assert events[0].data["counts"] == {"walls": 0, "portals": 0, "lights": 0}


# A trace that is not held


def test_cancel_of_an_unknown_trace_is_not_found(backend: Backend, client: httpx.Client) -> None:
    start_on_a_grid(backend, client)  # A trace is held, but it is not the one asked for.

    problem = validate_problem(cancel(client, "no-such-trace"), 404, "trace_not_found")

    assert "limit" not in problem


def test_before_any_trace_is_started_none_is_found(client: httpx.Client) -> None:
    validate_problem(cancel(client, "first"), 404, "trace_not_found")


def test_cancel_of_a_trace_the_next_start_discarded_is_not_found(
    backend: Backend, client: httpx.Client
) -> None:
    """CR-004: starting a trace discards the previous trace."""
    map_id, first = start_on_a_grid(backend, client)
    second = started(start(client, map_id, first_model(backend)["id"]))

    validate_problem(cancel(client, first["trace_id"]), 404, "trace_not_found")
    accepted(cancel(client, second["trace_id"]), second["trace_id"])


@pytest.mark.parametrize("method", ["GET", "PUT", "DELETE"])
def test_cancel_is_a_post(backend: Backend, client: httpx.Client, method: str) -> None:
    _, trace = start_on_a_grid(backend, client)

    response = client.request(method, cancel_address(trace["trace_id"]))

    validate_problem(response, 405, "invalid_request")


# The export after a trace that did not complete (CR-005, FR-093)


def test_after_a_cancel_with_geometry_the_export_is_the_file_and_partial(
    start_backend: StartBackend,
) -> None:
    with running_trace(start_backend, PLACING_SECONDS) as (backend, client, map_id, trace):
        stream = read_then_cancel(client, trace, until="wall_placed")
        assert stream.last["counts"]["walls"] > 0

        response = exported(export(client, map_id))

    assert response.headers[COMPLETENESS] == "partial"
    assert_is_the_sample(backend, response)


def test_after_a_cancel_with_nothing_placed_there_is_nothing_to_export(
    start_backend: StartBackend,
) -> None:
    with running_trace(start_backend, LONG_SECONDS) as (_, client, map_id, trace):
        stream = read_then_cancel(client, trace)
        assert stream.last["counts"] == {"walls": 0, "portals": 0, "lights": 0}

        problem = validate_problem(export(client, map_id), 409, "nothing_to_export")

    assert "limit" not in problem


@pytest.mark.parametrize("scenario", ["failure", "capped"])
def test_the_scenario_ends_partway_with_geometry_and_its_export_is_partial(
    start_backend: StartBackend, scenario: str
) -> None:
    """The two committed scenarios that stop by themselves, as the screen will meet them."""
    last = {"failure": "failed", "capped": "capped"}[scenario]
    backend = start_backend(scenario=scenario)
    with backend.client() as client:
        map_id, trace = start_on_a_grid(backend, client)
        events = read_stream(client, trace["events_url"])
        for event in events:
            validate_event(event.data)
        assert [event.event for event in events if event.event in ENDINGS] == [last]
        assert events[-1].event == last
        assert events[-1].data["counts"] == placed(events)
        assert sum(placed(events).values()) > 0
        assert events[-1].data["reason"]

        response = exported(export(client, map_id))

    assert response.headers[COMPLETENESS] == "partial"
    assert_is_the_sample(backend, response)


@pytest.mark.parametrize(
    "last",
    [
        pytest.param(
            {"type": "failed", "reason_kind": "provider_error", "reason": "The provider failed."},
            id="failed",
        ),
        pytest.param({"type": "capped", "reason": "The budget was reached."}, id="capped"),
    ],
)
def test_after_a_trace_that_stopped_with_nothing_placed_there_is_nothing_to_export(
    start_backend: StartBackend, tmp_path: Path, last: dict[str, Any]
) -> None:
    stopped = {
        "events": [*scenario_events(keep=12, placing=False), ending(last)],
        "cost": {"amount": 0.2, "currency": "USD"},
    }
    backend = with_scenario(start_backend, tmp_path, trace=stopped)
    with backend.client() as client:
        map_id, trace = start_on_a_grid(backend, client)
        events = read_stream(client, trace["events_url"])
        assert events[-1].event == last["type"]
        assert events[-1].data["counts"] == {"walls": 0, "portals": 0, "lights": 0}

        validate_problem(export(client, map_id), 409, "nothing_to_export")


# The log


def test_a_cancelled_trace_is_logged_as_cancelled(
    start_backend: StartBackend, caplog: pytest.LogCaptureFixture
) -> None:
    backend = start_backend(duration_seconds=PLACING_SECONDS)
    if backend.application is None:
        pytest.skip("the log of another backend cannot be read")
    with backend.client() as client, caplog.at_level(logging.INFO, logger="standin.traces"):
        _, trace = start_on_a_grid(backend, client)
        stream = read_then_cancel(client, trace, until="wall_placed")
        deadline = time.monotonic() + CANCEL_SECONDS
        while not caplog.records and time.monotonic() < deadline:
            time.sleep(0.01)

    counts = stream.last["counts"]
    assert [record.getMessage() for record in caplog.records] == [
        f"trace {trace['trace_id']} ended: cancelled, with {counts['walls']} walls, "
        f"{counts['portals']} portals and {counts['lights']} lights placed"
    ]
