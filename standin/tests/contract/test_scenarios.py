"""The six scenarios of FR-077 and ``changes``, each run through the whole flow of the contract.

Three things are checked of every scenario the stand-in ships:

- It produces its intended outcome on every run, 20 runs out of 20 (SC-003). A run is what a
  restart and one use of the screen are: a stand-in started with the scenario, then the
  settings, a map, the proposal, a grid, a trace read to its end and the export.
- The real limits are applied to every upload and every grid whatever the scenario
  (FR-079): in ``rejected-upload`` too, a file over the limit is ``file_too_large``, and
  only a file that passes the limits is rejected with the scenario's kind.
- The stand-in opens no outgoing connection (FR-076): one whole flow runs with
  ``socket.socket.connect`` replaced by a function that records and refuses every address
  but the test server's own, and nothing is recorded.

What a scenario is for is stated once, in ``INTENDED``. What it plays (the reason a trace
fails with, how many items it places, who has no key, the kind an upload is rejected with)
is read from its file, never restated here.

These tests choose the scenario, so with ``$CONTRACT_BASE_URL`` set they are skipped: a
scenario cannot be chosen through the contract.
"""

import socket
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest

from tests.contract.conftest import (
    CHANGING_EVENTS,
    SCENARIO_FOLDER,
    Backend,
    Document,
    StartBackend,
    counted,
    read_json,
    read_stream,
    replayed,
    validate_body,
    validate_event,
    validate_problem,
)
from tests.contract.test_cancel import placed
from tests.contract.test_export import COMPLETENESS, assert_is_the_sample, export, exported
from tests.contract.test_grid import confirm, confirmed, get_proposal, max_columns, submit_flat
from tests.contract.test_maps import (
    accepted_formats,
    accepted_image,
    accepted_labels,
    image_bytes,
    map_details,
    max_dimension_px,
    max_file_size_bytes,
    submit,
)
from tests.contract.test_settings import settings
from tests.contract.test_traces import ENDINGS, start, started

RUNS = 20
"""How many runs of each scenario must give its outcome: every one of them (SC-003)."""
FAST_SECONDS = 0.05
"""The duration of a trace in these tests: 120 of them are read to their end."""

WIDTH, HEIGHT = 400, 300
"""The map of every flow."""
NOT_ACCEPTED = "GIF"
"""A real image format the committed configuration does not accept."""


@dataclass(frozen=True, slots=True)
class Intended:
    """What a scenario is for (FR-077; data-model.md, section 4)."""

    providers_without_key: int = 0
    """How many providers the settings report without a key."""
    uploads_rejected: bool = False
    """Whether an upload that passes the real limits is rejected."""
    source: str = "detected"
    """The source of the grid proposal."""
    ending: str = "completed"
    """The event the trace ends with."""
    changes_geometry: bool = False
    """Whether the trace changes, removes or opens items it placed (contract 1.1.0)."""


INTENDED = {
    "success": Intended(),
    "failure": Intended(ending="failed"),
    "capped": Intended(ending="capped"),
    "no-key": Intended(providers_without_key=1),
    "estimated-grid": Intended(source="estimated"),
    "rejected-upload": Intended(uploads_rejected=True),
    "changes": Intended(changes_geometry=True),
}
"""The six named scenarios of FR-077 and ``changes``, each with the one thing it differs from
``success`` by."""

SCENARIOS = sorted(INTENDED)
LOADING = [name for name in SCENARIOS if not INTENDED[name].uploads_rejected]
"""The scenarios in which a map can be loaded, and so a grid confirmed and a trace run."""


def scenario_file(name: str) -> Document:
    return read_json(SCENARIO_FOLDER / f"{name}.json")


def scripted(name: str) -> list[Document]:
    """The events the scenario's file plays, in order, without their times."""
    return [timed["event"] for timed in scenario_file(name)["trace"]["events"]]


def scripted_counts(name: str) -> dict[str, int]:
    """How many items of each kind the scenario's file leaves on the map (CR-012)."""
    return counted(replayed(scripted(name)))


def refused(response: httpx.Response, kind: str) -> Document:
    """Fail unless the answer is a refusal of this kind; its ``Problem`` is returned."""
    assert response.is_client_error, response.text
    body: Document = response.json()
    validate_body("Problem", body)
    assert body["kind"] == kind, body
    return body


# One run of the whole flow


@dataclass(slots=True)
class Outcome:
    """What one run of the flow showed, as far as it went."""

    providers_without_key: list[str]
    rejections: list[str] = field(default_factory=list[str])
    """The kind each upload was rejected with, one for each accepted format."""
    source: str | None = None
    start_refusals: list[str] = field(default_factory=list[str])
    """The kind each start with a model of a provider without a key was refused with."""
    ending: Document | None = None
    """The data of the trace's last event."""
    completeness: str | None = None
    """How the export marks the file, or None when it gave none."""
    changed_geometry: bool = False
    """Whether the stream held an event that changes, removes or opens."""


def run_flow(backend: Backend, http: httpx.Client) -> Outcome:
    """Everything the screen asks in one use, in its order, each answer checked against the
    contract; how far it goes is the scenario's to say."""
    served = settings(http)
    validate_body("Settings", served)
    assert served["simulated"] is True
    keyless = [p["id"] for p in served["providers"] if not p["key_present"]]
    outcome = Outcome(providers_without_key=keyless)

    # A map, in every accepted format; the last one loaded is the one worked on.
    map_id: str | None = None
    for accepted in accepted_formats(backend):
        response = submit(http, image_bytes(accepted["id"].upper(), WIDTH, HEIGHT))
        if response.status_code == 201:
            map_id = map_details(response)["map_id"]
        else:
            problem: Document = response.json()
            validate_body("Problem", problem)
            outcome.rejections.append(problem["kind"])
    if map_id is None:
        return outcome

    proposal = get_proposal(http, map_id)
    assert proposal["available"] is True, proposal
    outcome.source = proposal["source"]
    confirmed(confirm(http, map_id, proposal["columns"], True))

    # A trace: first with each model that has no key, which starts nothing.
    models = [(p["id"], m["id"]) for p in served["providers"] for m in p["models"]]
    for provider_id, model_id in models:
        if provider_id in keyless:
            refusal = start(http, map_id, model_id)
            validate_problem(refusal, 409, "provider_key_missing")
            outcome.start_refusals.append(refusal.json()["kind"])
    model_id = next(model for provider, model in models if provider not in keyless)
    trace = started(start(http, map_id, model_id))
    events = read_stream(http, trace["events_url"])
    for event in events:
        validate_event(event.data)
    assert [event.event for event in events if event.event in ENDINGS] == [events[-1].event]
    assert events[-1].data["counts"] == placed(events)
    outcome.ending = events[-1].data
    outcome.changed_geometry = bool(CHANGING_EVENTS & {event.event for event in events})

    response = export(http, map_id)
    if response.status_code == 200:
        assert_is_the_sample(backend, exported(response))
        outcome.completeness = response.headers[COMPLETENESS]
    else:
        refused(response, "nothing_to_export")
    return outcome


# SC-003: the intended outcome, on every run


@pytest.mark.parametrize("run", range(1, RUNS + 1))
@pytest.mark.parametrize("name", SCENARIOS)
def test_a_scenario_gives_its_intended_outcome_on_every_run(
    start_backend: StartBackend, name: str, run: int
) -> None:
    intended = INTENDED[name]
    file = scenario_file(name)
    backend = start_backend(scenario=name, duration_seconds=FAST_SECONDS)

    with backend.client() as http:
        outcome = run_flow(backend, http)

    # A provider without a key, or none.
    assert outcome.providers_without_key == file["providers_without_key"]
    assert len(outcome.providers_without_key) == intended.providers_without_key
    assert bool(outcome.start_refusals) is bool(intended.providers_without_key)

    # A rejected upload: every one, with the kind of the file, and nothing loaded.
    if intended.uploads_rejected:
        kind = file["upload"]["reject"]
        assert isinstance(kind, str)
        assert outcome.rejections == [kind] * len(accepted_formats(backend))
        assert outcome.source is None and outcome.ending is None
        return
    assert file["upload"]["reject"] is None
    assert outcome.rejections == []

    # A Detected or an Estimated grid.
    assert outcome.source == intended.source == file["proposal"]["source"]

    # A completed trace, a failure partway, or a stop at the cap.
    assert outcome.ending is not None
    assert outcome.ending["type"] == intended.ending == scripted(name)[-1]["type"]
    assert outcome.changed_geometry is intended.changes_geometry
    counts = scripted_counts(name)
    assert outcome.ending["counts"] == counts
    if intended.ending == "completed":
        assert all(count > 0 for count in counts.values()), counts
        assert outcome.completeness == "complete"
    else:
        # Partway: something was placed, less than the whole of the sample trace, and the
        # reason is the file's.
        assert 0 < sum(counts.values()) < sum(scripted_counts("success").values())
        assert outcome.ending["reason"] == scripted(name)[-1]["reason"]
        assert outcome.completeness == "partial"


def test_the_intended_outcomes_differ_as_the_scenarios_do() -> None:
    """No two scenarios are for the same thing, and only ``success`` is for nothing else."""
    assert len(set(INTENDED.values())) == len(INTENDED)
    assert INTENDED["success"] == Intended()
    assert sorted(path.stem for path in SCENARIO_FOLDER.glob("*.json")) == SCENARIOS


# FR-079: the real limits, in every scenario


@pytest.mark.parametrize("name", SCENARIOS)
def test_the_real_limits_are_applied_to_every_upload_in_every_scenario(
    start_backend: StartBackend, name: str
) -> None:
    backend = start_backend(scenario=name, duration_seconds=FAST_SECONDS)
    assert NOT_ACCEPTED.lower() not in [accepted["id"] for accepted in accepted_formats(backend)]
    too_large = bytes(max_file_size_bytes(backend) + 1)
    too_wide = accepted_image(backend, max_dimension_px(backend) + 1, 8)
    other_format = image_bytes(NOT_ACCEPTED, WIDTH, HEIGHT)

    with backend.client() as http:
        size = validate_problem(submit(http, too_large), 413, "file_too_large")
        dimension = validate_problem(submit(http, too_wide), 422, "dimension_too_large")
        formats = validate_problem(submit(http, other_format), 415, "format_not_accepted")
        validate_problem(submit(http, b"a text file, whatever its name says"), 422, "not_an_image")

    # Each with the configured value of its limit.
    assert size["limit"] == {"name": "max_file_size_bytes", "value": max_file_size_bytes(backend)}
    assert dimension["limit"] == {
        "name": "max_image_dimension_px",
        "value": max_dimension_px(backend),
    }
    assert formats["limit"] == {"name": "accepted_formats", "value": accepted_labels(backend)}


def test_the_rejected_upload_scenario_rejects_only_what_passes_the_real_limits(
    start_backend: StartBackend,
) -> None:
    """The scenario's kind is the answer to a file that is within every limit, and to no
    other: a file over a limit is told so, as in any scenario."""
    kind = scenario_file("rejected-upload")["upload"]["reject"]
    backend = start_backend(scenario="rejected-upload", duration_seconds=FAST_SECONDS)
    at_the_limit = max_dimension_px(backend)

    with backend.client() as http:
        over = submit(http, bytes(max_file_size_bytes(backend) + 1))
        wide = submit(http, accepted_image(backend, at_the_limit + 1, 8))
        within = refused(submit(http, accepted_image(backend)), kind)
        largest = refused(submit(http, accepted_image(backend, at_the_limit, 8)), kind)

    validate_problem(over, 413, "file_too_large")
    validate_problem(wide, 422, "dimension_too_large")
    assert kind not in ("file_too_large", "dimension_too_large"), "not told from a limit's kind"
    # A rejection the scenario makes carries no limit: no limit was passed.
    assert "limit" not in within and "limit" not in largest


@pytest.mark.parametrize("name", LOADING)
def test_the_real_limits_are_applied_to_every_grid_in_every_scenario(
    start_backend: StartBackend, name: str
) -> None:
    backend = start_backend(scenario=name, duration_seconds=FAST_SECONDS)
    most = max_columns(backend)
    # 400 px in 7 columns: 57 px cells, 1 px left over at the right; a crop, to consent to.
    cropping = 7
    assert cropping <= most

    with backend.client() as http:
        map_id = submit_flat(backend, http, WIDTH, HEIGHT)

        range_problem = refused(confirm(http, map_id, most + 1, True), "columns_out_of_range")
        refused(confirm(http, map_id, cropping, False), "crop_consent_required")
        grid = confirmed(confirm(http, map_id, cropping, True))

    assert range_problem["limit"] == {"name": "max_columns", "value": most}
    assert (grid["cell_size_px"], grid["crop_right_px"]) == (WIDTH // cropping, WIDTH % cropping)


# FR-076: no outgoing connection


@dataclass(slots=True)
class Connections:
    """What ``socket.socket.connect`` was asked for while it was replaced."""

    own: set[Any] = field(default_factory=set[Any])
    """The addresses that are let through: the test server's own."""
    recorded: list[Any] = field(default_factory=list[Any])
    """Every other address a connection was asked to: each was refused."""


@pytest.fixture
def connections(monkeypatch: pytest.MonkeyPatch) -> Iterator[Connections]:
    """Replaces ``socket.socket.connect`` for the test: a connection to any address that is
    not the test server's own is recorded and refused."""
    seen = Connections()
    connect = socket.socket.connect

    def watched(self: socket.socket, address: Any, /) -> None:
        if address not in seen.own:
            seen.recorded.append(address)
            raise ConnectionRefusedError(f"a connection to {address!r} was asked for")
        connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", watched)
    yield seen


def own_address(backend: Backend) -> tuple[str, int]:
    """The address the test's client reaches the backend at."""
    parts = urlsplit(backend.base_url)
    assert parts.hostname is not None and parts.port is not None
    return parts.hostname, parts.port


def test_a_connection_to_another_address_is_recorded_and_refused(
    connections: Connections,
) -> None:
    """The check itself: it sees a connection, and lets none through."""
    with socket.socket() as listening:
        listening.bind(("127.0.0.1", 0))
        listening.listen()
        elsewhere = listening.getsockname()

        with pytest.raises(ConnectionRefusedError):
            socket.create_connection(elsewhere, timeout=1)

    assert connections.recorded == [elsewhere]


@pytest.mark.parametrize("name", SCENARIOS)
def test_the_stand_in_opens_no_outgoing_connection(
    connections: Connections, start_backend: StartBackend, name: str
) -> None:
    # Replaced before the stand-in starts, so that its startup is watched too.
    backend = start_backend(scenario=name, duration_seconds=FAST_SECONDS)
    connections.own.add(own_address(backend))

    with backend.client() as http:
        outcome = run_flow(backend, http)

    # The flow went as far as the scenario lets it: the whole of it was watched.
    assert (outcome.ending is None) is INTENDED[name].uploads_rejected
    assert connections.recorded == []
