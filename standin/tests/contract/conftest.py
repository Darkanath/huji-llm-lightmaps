"""What the contract tests share: a running backend, the schemas, a reader of the stream.

The tests address the backend only through HTTP (contract ``README.md``, "Contract tests").
By default the stand-in's application runs under Uvicorn on a free loopback port inside the
test process, because pacing, cancel and a dropped connection are only real on a socket
(research.md R6). Its configuration is a temporary file derived from the committed
``config/lightmaps.toml``, with the scenario and a short duration chosen per test.

When ``$CONTRACT_BASE_URL`` is set, the same tests run against the backend at that address
instead. A test that asks for a scenario or a duration is then skipped, since neither can be
chosen through the contract; the values the tests compare with are those of the file
``$LIGHTMAPS_CONFIG`` names, or of the committed file when it is unset.
"""

import json
import os
import socket
import threading
import tomllib
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import httpx
import pytest
import uvicorn
from fastapi import FastAPI
from jsonschema import Draft202012Validator

from standin import scenarios
from standin.app import create_app
from standin.config import CONFIG_VARIABLE

REPOSITORY = Path(__file__).resolve().parents[3]
CONTRACT_DIR = REPOSITORY / "contracts" / "workspace" / "v1"
COMMITTED_CONFIG = REPOSITORY / "config" / "lightmaps.toml"
SCENARIO_FOLDER = REPOSITORY / "standin" / "scenarios"

BASE_URL_VARIABLE = "CONTRACT_BASE_URL"
"""Names another backend to run the contract tests against."""
API = "/api/v1"
"""Where every address of the contract starts."""

DEFAULT_SCENARIO = "success"
DEFAULT_DURATION_SECONDS = 0.2
"""How long a scenario's events are spread over in the tests: well under a second."""
STARTUP_TIMEOUT_SECONDS = 10.0
REQUEST_TIMEOUT_SECONDS = 10.0

type Document = dict[str, Any]


def read_json(path: Path) -> Document:
    document: Document = json.loads(path.read_text(encoding="utf-8"))
    return document


OPENAPI = read_json(CONTRACT_DIR / "openapi.json")
API_SCHEMA = read_json(CONTRACT_DIR / "schemas" / "api.schema.json")
EVENTS_SCHEMA = read_json(CONTRACT_DIR / "schemas" / "events.schema.json")


# The schemas


def validate_body(definition: str, body: Any) -> None:
    """Fail unless ``body`` is valid as the named definition of ``api.schema.json``."""
    assert definition in API_SCHEMA["$defs"], f"api.schema.json defines no {definition}"
    schema = {
        "$schema": API_SCHEMA["$schema"],
        "$defs": API_SCHEMA["$defs"],
        "$ref": f"#/$defs/{definition}",
    }
    _validate(schema, body, f"api.schema.json#/$defs/{definition}")


def validate_event(event: Any) -> None:
    """Fail unless ``event`` is valid as an event of ``events.schema.json``."""
    _validate(EVENTS_SCHEMA, event, "events.schema.json")


def validate_problem(response: httpx.Response, status: int, kind: str) -> Document:
    """Fail unless the response is this refusal; its ``Problem`` body is returned."""
    assert response.status_code == status, response.text
    assert response.headers["content-type"].split(";")[0] == "application/json"
    body: Document = response.json()
    validate_body("Problem", body)
    assert body["kind"] == kind, body
    return body


def _validate(schema: Document, instance: Any, name: str) -> None:
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    faults = [
        f"{'/'.join(str(part) for part in error.absolute_path) or '(whole)'}: {error.message}"
        for error in validator.iter_errors(instance)  # pyright: ignore[reportUnknownMemberType]
    ]
    assert not faults, f"not valid against {name}:\n" + "\n".join(faults)


# The configuration


def toml_text(document: Document) -> str:
    """``document``, a table of tables of plain values, written as TOML."""
    lines = list[str]()
    for table, values in document.items():
        lines.append(f"[{table}]")
        lines.extend(f"{key} = {_toml_value(value)}" for key, value in values.items())
        lines.append("")
    return "\n".join(lines)


def _toml_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, list):
        items: list[object] = list(value)  # pyright: ignore[reportUnknownArgumentType]
        return "[" + ", ".join(_toml_value(item) for item in items) + "]"
    if isinstance(value, dict):
        table: dict[str, object] = dict(value)  # pyright: ignore[reportUnknownArgumentType]
        return "{ " + ", ".join(f"{k} = {_toml_value(v)}" for k, v in table.items()) + " }"
    raise TypeError(f"no TOML for {value!r}")


def test_configuration(
    scenario: str, duration_seconds: float, workspace: Mapping[str, object] | None = None
) -> Document:
    """The committed configuration with the scenario and duration of one test.

    The last model of the last provider loses its description, so that a model configured
    without one is always served. Only the tables the stand-in reads are kept. ``workspace``
    replaces settings of ``[workspace]``, for a test that needs another limit.
    """
    committed = tomllib.loads(COMMITTED_CONFIG.read_text(encoding="utf-8"))
    document: Document = {
        "toolbox": {"max_input_image_px": committed["toolbox"]["max_input_image_px"]},
        "workspace": committed["workspace"],
        "standin": {"scenario": scenario, "duration_seconds": duration_seconds},
    }
    document["workspace"]["providers"][-1]["models"][-1].pop("description", None)
    document["workspace"].update(workspace or {})
    return document


test_configuration.__test__ = False  # pyright: ignore[reportFunctionMemberAccess]


# A start, and the map a stream's events leave (contract 1.1.0)


def trace_start(map_id: str, model_id: str, **stated: object) -> Document:
    """The body of a start as a screen of 1.1 sends it: it always states that it applies
    changes to placed items (CR-014). ``stated`` adds to the body or replaces what it states."""
    return {"map_id": map_id, "model_id": model_id, "changeable_geometry": True} | stated


PLACED_KIND = {"wall_placed": "walls", "portal_placed": "portals", "light_placed": "lights"}
"""The events that place an item, each with the name of its count in an ending event."""
CHANGING_EVENTS = frozenset({"items_changed", "items_removed", "wall_opened"})
"""The events a backend sends only to a screen that stated ``changeable_geometry`` (CR-014)."""


def replayed(events: Iterable[Document]) -> dict[str, Document]:
    """The items on the map after these events, by identifier: each with its ``kind`` (the
    name of its count), its ``state`` and its position.

    Fails where the events break CR-011: an event names an item that was not placed or was
    removed, an identifier is used twice, or a change gives an item the wrong shape.
    """
    on_map = dict[str, Document]()
    used = set[str]()

    def place(seq: object, kind: str, item: Document) -> None:
        assert item["id"] not in used, f"seq {seq}: {item['id']} was used before"
        used.add(item["id"])
        position = {key: item[key] for key in ("a", "b", "position") if key in item}
        on_map[item["id"]] = {"kind": kind, "state": item.get("state", "accepted")} | position

    def held(seq: object, item_id: str) -> Document:
        assert item_id in on_map, f"seq {seq}: {item_id} is not on the map"
        return on_map[item_id]

    for event in events:
        kind, seq = event["type"], event.get("seq")
        if kind in PLACED_KIND:
            place(seq, PLACED_KIND[kind], event)
        elif kind == "items_changed":
            for item in event["items"]:
                on = held(seq, item["id"])
                moved = {key: value for key, value in item.items() if key != "id"}
                shape = {"position"} if on["kind"] == "lights" else {"a", "b"}
                assert set(moved) == shape, f"seq {seq}: {item['id']} is one of the {on['kind']}"
                on |= moved
        elif kind == "items_removed":
            for item_id in event["ids"]:
                held(seq, item_id)
                del on_map[item_id]
        elif kind == "wall_opened":
            assert held(seq, event["wall_id"])["kind"] == "walls", f"seq {seq}: not a wall"
            del on_map[event["wall_id"]]
            for piece in event["pieces"]:
                place(seq, "walls", piece)
            place(seq, "portals", event["portal"])
        elif kind == "items_accepted":
            for item_id in event["ids"]:
                held(seq, item_id)["state"] = "accepted"
    return on_map


def counted(on_map: Mapping[str, Document]) -> dict[str, int]:
    """The items of a map as an ending event counts them (CR-012)."""
    counts = dict.fromkeys(PLACED_KIND.values(), 0)
    for item in on_map.values():
        counts[item["kind"]] += 1
    return counts


# The backend


@dataclass(frozen=True, slots=True)
class Backend:
    """A backend the tests can call."""

    base_url: str
    configuration: Document
    """The configuration file it runs with, as a document: ``[workspace]``, ``[toolbox]``,
    ``[standin]``."""
    application: FastAPI | None
    """The stand-in's application, or None for a backend at ``$CONTRACT_BASE_URL``."""

    def client(self) -> httpx.Client:
        """A client of this backend. The caller closes it."""
        return httpx.Client(base_url=self.base_url, timeout=REQUEST_TIMEOUT_SECONDS)


class StartBackend(Protocol):
    def __call__(
        self,
        scenario: str | None = None,
        duration_seconds: float | None = None,
        scenario_folder: Path | None = None,
        workspace: Mapping[str, object] | None = None,
    ) -> Backend:
        """A backend running the scenario over the duration; the defaults when not given.

        ``scenario_folder`` is where the scenario files are read from: the committed folder
        when not given, or a folder a test wrote its own scenario files in. ``workspace``
        replaces settings of the configuration's ``[workspace]`` table.
        """
        ...


class _Server:
    """The stand-in under Uvicorn on a free loopback port, in a thread of the test process."""

    def __init__(self, application: FastAPI) -> None:
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._socket.bind(("127.0.0.1", 0))
        self.port: int = self._socket.getsockname()[1]
        self._server = uvicorn.Server(
            uvicorn.Config(
                application,
                log_level="warning",
                access_log=False,
                lifespan="off",
                # A test that leaves a stream open must not hold the server open.
                timeout_graceful_shutdown=1,
            )
        )
        self._thread = threading.Thread(
            target=self._server.run, kwargs={"sockets": [self._socket]}, daemon=True
        )

    def start(self) -> None:
        self._thread.start()
        waited = threading.Event()
        deadline = STARTUP_TIMEOUT_SECONDS
        while not self._server.started:
            assert self._thread.is_alive(), "the stand-in stopped while starting"
            assert deadline > 0, "the stand-in did not start in time"
            waited.wait(0.01)
            deadline -= 0.01

    def stop(self) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=STARTUP_TIMEOUT_SECONDS)
        self._socket.close()


@pytest.fixture
def start_backend(tmp_path: Path) -> Iterator[StartBackend]:
    """Starts a backend with a scenario and a duration chosen by the test."""
    servers = list[_Server]()
    other = os.environ.get(BASE_URL_VARIABLE, "").strip()

    def start(
        scenario: str | None = None,
        duration_seconds: float | None = None,
        scenario_folder: Path | None = None,
        workspace: Mapping[str, object] | None = None,
    ) -> Backend:
        if other:
            chosen = (scenario, duration_seconds, scenario_folder, workspace)
            if any(choice is not None for choice in chosen):
                pytest.skip(
                    f"${BASE_URL_VARIABLE} is set: the test cannot choose a scenario or a setting"
                )
            location = os.environ.get(CONFIG_VARIABLE, "").strip()
            path = Path(location) if location else COMMITTED_CONFIG
            return Backend(
                base_url=other.rstrip("/"),
                configuration=tomllib.loads(path.read_text(encoding="utf-8")),
                application=None,
            )
        configuration = test_configuration(
            DEFAULT_SCENARIO if scenario is None else scenario,
            DEFAULT_DURATION_SECONDS if duration_seconds is None else duration_seconds,
            workspace,
        )
        path = tmp_path / f"lightmaps-{len(servers)}.toml"
        path.write_text(toml_text(configuration), encoding="utf-8")
        application = create_app(
            scenarios.startup({CONFIG_VARIABLE: str(path)}, scenario_folder or SCENARIO_FOLDER)
        )
        server = _Server(application)
        servers.append(server)
        server.start()
        return Backend(
            base_url=f"http://127.0.0.1:{server.port}",
            configuration=configuration,
            application=application,
        )

    yield start
    for server in servers:
        server.stop()


@pytest.fixture
def backend(start_backend: StartBackend) -> Backend:
    """A backend with the default scenario; the only kind a test gets at another address."""
    return start_backend()


@pytest.fixture
def client(backend: Backend) -> Iterator[httpx.Client]:
    with backend.client() as http:
        yield http


# The stream


@dataclass(frozen=True, slots=True)
class StreamedEvent:
    """One server-sent event as it arrived."""

    event: str
    """The ``event:`` line: the event's type."""
    id: str
    """The ``id:`` line: the event's ``seq``, as text."""
    data: Document
    """The ``data:`` line, parsed."""


def iter_stream(response: httpx.Response) -> Iterator[StreamedEvent]:
    """The events of a streamed response as they arrive. Comment lines carry nothing.

    For a test that stops reading partway::

        with client.stream("GET", address) as response:
            for event in iter_stream(response): ...
    """
    assert response.status_code == 200, response.read().decode()
    assert response.headers["content-type"].split(";")[0] == "text/event-stream"
    fields = dict[str, str]()
    for line in response.iter_lines():
        if line == "":
            if fields:
                yield StreamedEvent(
                    event=fields["event"], id=fields["id"], data=json.loads(fields["data"])
                )
            fields = {}
        elif not line.startswith(":"):
            name, _, value = line.partition(":")
            assert name not in fields, f"two {name}: lines in one event"
            fields[name] = value.removeprefix(" ")
    assert not fields, "the stream ended inside an event"


def read_stream(http: httpx.Client, address: str) -> list[StreamedEvent]:
    """Every event of the stream at ``address``, read until the backend ends it."""
    with http.stream("GET", address) as response:
        return list(iter_stream(response))


type ReadStream = Callable[[httpx.Client, str], list[StreamedEvent]]
