"""Request 8 of the contract: the export.

``GET /api/v1/maps/{map_id}/export``.

The answer is the file, with its name in ``Content-Disposition`` and its completeness in
``Lightmaps-Export-Completeness``. The stand-in gives one fixed sample for every map
(FR-092): ``standin/fixtures/sample.dd2vtt``, which the toolbox's own test suite checks with
the toolbox's validation (``toolbox/tests/contract/test_standin_sample.py``). So the tests
here compare bytes and validate nothing: a download that is the sample, byte for byte, is a
valid file (SC-017). For another backend the bytes are not compared, since only a simulated
backend may give a file that is not built from the map (CR-009).
"""

import json
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import httpx
import pytest

from tests.contract.conftest import (
    API,
    REPOSITORY,
    SCENARIO_FOLDER,
    Backend,
    Document,
    StartBackend,
    read_json,
    read_stream,
    validate_problem,
)
from tests.contract.test_grid import confirm, confirmed, submit_flat
from tests.contract.test_maps import accepted_image, map_details, submit
from tests.contract.test_traces import (
    LONG_SECONDS,
    STOP_SECONDS,
    first_model,
    open_stream,
    start,
    start_on_a_grid,
    started,
    with_grid,
    with_scenario,
)

SAMPLE = REPOSITORY / "standin" / "fixtures" / "sample.dd2vtt"
"""The stand-in's one download, made by ``standin/scripts/make_sample.sh``."""

EXTENSION = ".dd2vtt"
"""How the name of every exported file ends."""
COMPLETENESS = "lightmaps-export-completeness"


# The request and its answer


def export_address(map_id: str) -> str:
    return f"{API}/maps/{map_id}/export"


def export(http: httpx.Client, map_id: str) -> httpx.Response:
    return http.get(export_address(map_id))


def exported(response: httpx.Response) -> httpx.Response:
    """Fail unless the answer is a file as the contract describes one."""
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].split(";")[0] == "application/octet-stream"
    assert response.headers[COMPLETENESS] in ("complete", "partial")
    assert file_name(response).endswith(EXTENSION)
    # A Universal VTT file is a JSON document; whether it is a valid one is the toolbox's
    # to say, of the sample, in its own test suite.
    assert isinstance(json.loads(response.content), dict)
    return response


_PARAMETER = re.compile(r';\s*([^\s=;]+)\s*=\s*("(?:[^"\\]|\\.)*"|[^;]*)')


def file_name(response: httpx.Response) -> str:
    """The file name of the answer's ``Content-Disposition``, read as a browser reads it
    (RFC 6266): ``filename*`` when there is one, otherwise ``filename``."""
    disposition = response.headers["content-disposition"]
    assert disposition.split(";")[0].strip().lower() == "attachment", disposition
    parameters = {name.lower(): value.strip() for name, value in _PARAMETER.findall(disposition)}
    encoded = parameters.get("filename*")
    if encoded is not None:
        charset, _, text = encoded.split("'", 2)
        assert charset.lower() == "utf-8", disposition
        return unquote(text, encoding="utf-8", errors="strict")
    plain = parameters["filename"]
    if plain.startswith('"'):
        return re.sub(r"\\(.)", r"\1", plain[1:-1])
    return plain


def assert_is_the_sample(backend: Backend, response: httpx.Response) -> None:
    """The stand-in's file is its sample, byte for byte (FR-092)."""
    if backend.application is not None:
        assert response.content == SAMPLE.read_bytes()


def traced(backend: Backend, http: httpx.Client, filename: str = "hall.png") -> str:
    """A map of this name with a confirmed grid and a trace read to its end; the map's id."""
    details = map_details(submit(http, accepted_image(backend, 400, 300), filename))
    map_id: str = details["map_id"]
    confirmed(confirm(http, map_id, 4, True))
    trace = started(start(http, map_id, first_model(backend)["id"]))
    events = read_stream(http, trace["events_url"])
    assert events[-1].event == "completed"
    return map_id


def scenario_events(*, keep: int | None = None, placing: bool = True) -> list[dict[str, Any]]:
    """The sample trace's timed events without their ending: the first ``keep`` of them, and
    without those that place something when ``placing`` is false."""
    events: list[dict[str, Any]] = read_json(SCENARIO_FOLDER / "success.json")["trace"]["events"]
    events = [timed for timed in events[:-1] if placing or "_placed" not in timed["event"]["type"]]
    # Phases are numbered in step, so a list cut short keeps only what leads up to the cut.
    return events if keep is None else events[:keep]


def ending(event: dict[str, Any]) -> dict[str, Any]:
    return {"at": 1, "event": event}


def wait_until_not_running(http: httpx.Client, map_id: str) -> httpx.Response:
    """The export's answer as soon as it is not ``trace_running``."""
    deadline = time.monotonic() + STOP_SECONDS
    while True:
        response = export(http, map_id)
        if response.status_code != 409 or response.json()["kind"] != "trace_running":
            return response
        assert time.monotonic() < deadline, "the trace was still running"
        time.sleep(0.02)


# The sample


def test_the_sample_is_shipped() -> None:
    """Without it the stand-in has nothing to give. It is committed, and regenerated only by
    ``standin/scripts/make_sample.sh``."""
    assert SAMPLE.is_file(), f"{SAMPLE} is missing"
    assert isinstance(json.loads(SAMPLE.read_bytes()), dict)


# After a completed trace


def test_after_a_completed_trace_the_export_is_the_file_and_complete(
    backend: Backend, client: httpx.Client
) -> None:
    map_id = traced(backend, client)

    response = exported(export(client, map_id))

    assert response.headers[COMPLETENESS] == "complete"
    assert_is_the_sample(backend, response)


@pytest.mark.parametrize(
    ("map_name", "expected"),
    [
        pytest.param("hall.png", "hall.dd2vtt", id="one extension"),
        pytest.param("The Old Mill.final.JPG", "The Old Mill.final.dd2vtt", id="only the last"),
        pytest.param("cellar", "cellar.dd2vtt", id="no extension"),
        pytest.param(".hidden", ".hidden.dd2vtt", id="a leading dot is no extension"),
        pytest.param("Großer Saal, süd.webp", "Großer Saal, süd.dd2vtt", id="not ASCII"),
        pytest.param('the "best" one; v=2.png', 'the "best" one; v=2.dd2vtt', id="quoted"),
        pytest.param("50% done.png", "50% done.dd2vtt", id="a percent sign"),
    ],
)
def test_the_file_is_named_after_the_map_without_its_extension(
    backend: Backend, client: httpx.Client, map_name: str, expected: str
) -> None:
    map_id = traced(backend, client, map_name)

    assert file_name(exported(export(client, map_id))) == expected


def test_the_header_with_the_name_is_plain_ascii(backend: Backend, client: httpx.Client) -> None:
    """A header carries no other text reliably: a name that is not ASCII is percent-encoded
    in ``filename*`` (RFC 8187), with a ``filename`` beside it for a reader that knows no
    ``filename*``."""
    map_id = traced(backend, client, "Großer Saal.png")

    disposition = exported(export(client, map_id)).headers["content-disposition"]

    assert disposition.isascii()
    assert "filename*=" in disposition
    assert 'filename="' in disposition


def test_the_export_can_be_repeated(backend: Backend, client: httpx.Client) -> None:
    map_id = traced(backend, client)

    first = exported(export(client, map_id))
    second = exported(export(client, map_id))

    assert second.content == first.content
    assert second.headers[COMPLETENESS] == first.headers[COMPLETENESS] == "complete"
    assert file_name(second) == file_name(first)


def test_the_file_is_the_same_bytes_for_every_map(start_backend: StartBackend) -> None:
    """FR-092: the sample is not built from the map loaded or from the geometry placed."""
    backend = start_backend()
    with backend.client() as client:
        first = traced(backend, client, "hall.png")
        of_first = exported(export(client, first)).content

        details = map_details(submit(client, accepted_image(backend, 640, 480), "mill.png"))
        second: str = details["map_id"]
        confirmed(confirm(client, second, 8, True))
        trace = started(start(client, second, first_model(backend)["id"]))
        read_stream(client, trace["events_url"])
        of_second = exported(export(client, second))

    assert of_second.content == of_first == SAMPLE.read_bytes()
    assert file_name(of_second) == "mill.dd2vtt"


# Nothing to export (FR-093)


def test_before_any_trace_there_is_nothing_to_export(
    backend: Backend, client: httpx.Client
) -> None:
    map_id = submit_flat(backend, client, 400, 300)
    validate_problem(export(client, map_id), 409, "nothing_to_export")

    confirmed(confirm(client, map_id, 4, True))
    validate_problem(export(client, map_id), 409, "nothing_to_export")


def test_a_trace_whose_stream_was_never_opened_has_nothing_to_export(
    backend: Backend, client: httpx.Client
) -> None:
    map_id, _ = start_on_a_grid(backend, client)

    validate_problem(export(client, map_id), 409, "nothing_to_export")


def test_after_a_trace_that_placed_nothing_there_is_nothing_to_export(
    start_backend: StartBackend, tmp_path: Path
) -> None:
    trace_of_nothing = {
        "events": [*scenario_events(placing=False), ending({"type": "completed"})],
        "cost": {"amount": 0.1, "currency": "USD"},
    }
    backend = with_scenario(start_backend, tmp_path, trace=trace_of_nothing)
    with backend.client() as client:
        map_id, trace = start_on_a_grid(backend, client)
        events = read_stream(client, trace["events_url"])
        assert events[-1].event == "completed"
        assert events[-1].data["counts"] == {"walls": 0, "portals": 0, "lights": 0}

        validate_problem(export(client, map_id), 409, "nothing_to_export")


def test_a_new_grid_and_a_new_trace_each_discard_the_export(
    backend: Backend, client: httpx.Client
) -> None:
    """CR-004: the export goes with its trace."""
    map_id = traced(backend, client)
    exported(export(client, map_id))

    started(start(client, map_id, first_model(backend)["id"]))
    validate_problem(export(client, map_id), 409, "nothing_to_export")

    map_id = traced(backend, client)
    exported(export(client, map_id))
    confirmed(confirm(client, map_id, 5, True))
    validate_problem(export(client, map_id), 409, "nothing_to_export")


# While a trace is running


def test_during_a_trace_the_export_is_refused_and_the_trace_goes_on(
    start_backend: StartBackend,
) -> None:
    backend = start_backend(duration_seconds=1.0)
    with backend.client() as client:
        map_id = with_grid(backend, client)
        trace = started(start(client, map_id, first_model(backend)["id"]))
        with open_stream(client, trace["events_url"]):
            problem = validate_problem(export(client, map_id), 409, "trace_running")
            assert "limit" not in problem
            # Whatever the trace has placed by then: several walls are on the map here.
            time.sleep(0.5)
            validate_problem(export(client, map_id), 409, "trace_running")
        # The reader has gone away, so the trace is stopped, with what it placed.
        response = exported(wait_until_not_running(client, map_id))
        assert response.headers[COMPLETENESS] == "partial"


# An incomplete trace (CR-005, FR-093)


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
def test_after_a_trace_that_ended_otherwise_the_export_is_the_file_and_partial(
    start_backend: StartBackend, tmp_path: Path, last: dict[str, Any]
) -> None:
    # The first twelve events of the sample trace place three walls.
    stopped = {
        "events": [*scenario_events(keep=12), ending(last)],
        "cost": {"amount": 0.2, "currency": "USD"},
    }
    backend = with_scenario(start_backend, tmp_path, trace=stopped)
    with backend.client() as client:
        map_id, trace = start_on_a_grid(backend, client)
        events = read_stream(client, trace["events_url"])
        assert events[-1].event == last["type"]
        assert events[-1].data["counts"]["walls"] > 0

        response = exported(export(client, map_id))

    assert response.headers[COMPLETENESS] == "partial"
    assert_is_the_sample(backend, response)


def test_a_trace_stopped_before_it_placed_anything_has_nothing_to_export(
    start_backend: StartBackend,
) -> None:
    backend = start_backend(duration_seconds=LONG_SECONDS)
    with backend.client() as client:
        map_id, trace = start_on_a_grid(backend, client)
        with open_stream(client, trace["events_url"], read=1):
            pass

        validate_problem(wait_until_not_running(client, map_id), 409, "nothing_to_export")


# A map that is not held


def test_the_export_of_an_unknown_map_is_not_found(backend: Backend, client: httpx.Client) -> None:
    validate_problem(export(client, "no-such-map"), 404, "map_not_found")


def test_the_export_of_a_replaced_map_is_not_found(backend: Backend, client: httpx.Client) -> None:
    """CR-004: a new map discards the map before it, with its trace and its export."""
    first = traced(backend, client)
    exported(export(client, first))

    second: Document = map_details(submit(client, accepted_image(backend), "other.png"))

    validate_problem(export(client, first), 404, "map_not_found")
    validate_problem(export(client, second["map_id"]), 409, "nothing_to_export")
