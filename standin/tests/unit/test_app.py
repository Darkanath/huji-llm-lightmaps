"""The application's error mapping and its log line, on an application with extra routes.

The contract's own requests are tested through HTTP in ``tests/contract``. Here routes that
fail on purpose are added to an application, which no contract test can do.
"""

import asyncio
import json
import logging
import shutil
import tomllib
from pathlib import Path
from typing import Any, Protocol

import httpx
import pytest
from fastapi import FastAPI

from standin import problems, scenarios
from standin.app import Refused, create_app, session_of
from standin.config import CONFIG_VARIABLE
from standin.contract.models import Problem
from standin.grid import UsableGrid

REPOSITORY = Path(__file__).resolve().parents[3]
COMMITTED_CONFIG = REPOSITORY / "config" / "lightmaps.toml"
COMMITTED_FOLDER = REPOSITORY / "standin" / "scenarios"

SECRET = "not-for-the-log"


def application() -> FastAPI:
    startup = scenarios.startup({CONFIG_VARIABLE: str(COMMITTED_CONFIG)}, COMMITTED_FOLDER)
    app = create_app(startup)

    @app.get("/fails")
    def fails() -> None:  # pyright: ignore[reportUnusedFunction]
        raise RuntimeError(SECRET)

    @app.get("/refuses")
    def refuses() -> None:  # pyright: ignore[reportUnusedFunction]
        raise Refused(problems.crop_too_large(None))

    @app.put("/takes/{number}")
    def takes(number: int, body: Problem) -> None:  # pyright: ignore[reportUnusedFunction]
        return None

    return app


class Call(Protocol):
    def __call__(self, method: str, address: str, json: Any = None) -> httpx.Response: ...


@pytest.fixture
def call() -> Call:
    """Sends one request to an application built for the test, with no socket."""
    transport = httpx.ASGITransport(app=application(), raise_app_exceptions=False)

    async def send(method: str, address: str, json: Any) -> httpx.Response:
        async with httpx.AsyncClient(transport=transport, base_url="http://standin") as client:
            return await client.request(method, address, json=json)

    def call(method: str, address: str, json: Any = None) -> httpx.Response:
        return asyncio.run(send(method, address, json))

    return call


def test_each_application_is_built_anew() -> None:
    assert application() is not application()


def test_an_unhandled_error_is_an_internal_error_problem(call: Call) -> None:
    response = call("GET", "/fails")

    assert response.status_code == 500
    body = response.json()
    assert Problem.model_validate(body).kind == "internal_error"
    assert set(body) == {"kind", "message"}
    assert SECRET not in response.text


def test_a_refusal_is_sent_with_its_status_and_without_nulls(call: Call) -> None:
    response = call("GET", "/refuses")

    assert response.status_code == 422
    assert set(response.json()) == {"kind", "message"}
    assert response.json()["kind"] == "crop_too_large"


def test_a_request_that_fails_validation_is_an_invalid_request_problem(
    call: Call,
) -> None:
    response = call("PUT", "/takes/many", {"kind": SECRET})

    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"kind", "message"}
    assert body["kind"] == "invalid_request"
    assert "path.number" in body["message"]
    assert "body.message" in body["message"]
    # The message says where the fault is, never what was sent.
    assert SECRET not in body["message"]
    assert "detail" not in body


@pytest.mark.parametrize(
    ("method", "address", "status"),
    [("GET", "/nowhere", 404), ("DELETE", "/api/v1/settings", 405)],
)
def test_an_address_outside_the_contract_is_a_problem(
    call: Call, method: str, address: str, status: int
) -> None:
    response = call(method, address)

    assert response.status_code == status
    assert Problem.model_validate(response.json()).kind == "invalid_request"


def test_the_application_serves_no_description_of_itself(call: Call) -> None:
    for address in ("/openapi.json", "/docs", "/redoc"):
        assert call("GET", address).status_code == 404


def test_one_line_is_logged_per_request_without_query_or_body(
    call: Call, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="standin.requests"):
        call("PUT", f"/takes/1?name={SECRET}", {"kind": "k", "message": SECRET})

    (record,) = caplog.records
    line = record.getMessage()
    assert line.startswith("PUT /takes/1 200 ")
    assert SECRET not in line


def test_a_failed_request_is_logged_with_its_status(
    call: Call, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="standin.requests"):
        call("GET", "/fails")

    lines = [record.getMessage() for record in caplog.records]
    assert lines[0] == "GET /fails failed"
    assert lines[1].startswith("GET /fails 500 ")
    assert len(lines) == 2


# Contract 1.1.0: segmentation offered, and a screen that must apply changes (CR-014)


def position(u: float, v: float) -> dict[str, float]:
    return {"u": u, "v": v, "snap": 1}


WALL: dict[str, Any] = {
    "type": "wall_placed",
    "id": "w1",
    "a": position(0, 0),
    "b": position(1, 0),
    "state": "provisional",
}
WHO: dict[str, str] = {"by": "Reviewer", "reason": "Looked again."}
CHANGES: dict[str, dict[str, Any]] = {
    "items_changed": {
        "type": "items_changed",
        "items": [{"id": "w1", "a": position(0, 1), "b": position(1, 1)}],
        **WHO,
    },
    "items_removed": {"type": "items_removed", "ids": ["w1"], **WHO},
    "wall_opened": {
        "type": "wall_opened",
        "wall_id": "w1",
        "pieces": [],
        "portal": {"id": "p1", "a": position(0, 0), "b": position(1, 0), "state": "provisional"},
        **WHO,
    },
    "items_accepted": {"type": "items_accepted", "ids": ["w1"]},
}
"""One event of each of the four kinds, each possible right after ``WALL``."""


def application_playing(tmp_path: Path, event_type: str | None) -> FastAPI:
    """An application whose active scenario places one provisional wall, then holds the event
    of this type, or nothing more; a map is submitted and its grid confirmed."""
    events: list[dict[str, Any]] = [{"at": 0, "event": WALL}]
    if event_type is not None:
        events.append({"at": 0.5, "event": CHANGES[event_type]})
    events.append({"at": 1, "event": {"type": "completed"}})
    folder = tmp_path / "scenarios"
    shutil.copytree(COMMITTED_FOLDER, folder)
    (folder / "written-here.json").write_text(
        json.dumps(
            {
                "description": "A scenario of this test.",
                "providers_without_key": [],
                "upload": {"reject": None},
                "proposal": {"available": False, "reason": "none"},
                "trace": {"events": events, "cost": {"amount": 0.1, "currency": "USD"}},
            }
        ),
        encoding="utf-8",
    )
    text = COMMITTED_CONFIG.read_text(encoding="utf-8")
    setting = f'scenario = "{tomllib.loads(text)["standin"]["scenario"]}"'
    assert text.count(setting) == 1
    path = tmp_path / "lightmaps.toml"
    path.write_text(text.replace(setting, 'scenario = "written-here"'), encoding="utf-8")
    app = create_app(scenarios.startup({CONFIG_VARIABLE: str(path)}, folder))
    session = session_of(app)
    session.submit_map(file_name="hall.png", data=b"bytes", format="png", width=280, height=210)
    session.confirm_grid(
        UsableGrid(
            columns=4, rows=3, cell_size_px=70, crop_right_px=0, crop_bottom_px=0, exact=True
        ),
        cropped=None,
    )
    return app


def start(app: FastAPI, **stated: object) -> httpx.Response:
    """Ask the application to start a trace on its map with its first model."""
    session = session_of(app)
    assert session.map is not None
    startup = scenarios.startup({CONFIG_VARIABLE: str(COMMITTED_CONFIG)}, COMMITTED_FOLDER)
    body = {
        "map_id": session.map.map_id,
        "model_id": startup.config.providers[0].models[0].id,
        **stated,
    }

    async def send() -> httpx.Response:
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://standin") as client:
            return await client.post("/api/v1/traces", json=body)

    return asyncio.run(send())


def test_the_settings_say_that_segmentation_is_offered(call: Call) -> None:
    assert call("GET", "/api/v1/settings").json()["offers_segmentation"] is True


@pytest.mark.parametrize(
    "stated",
    [
        {},
        {"segment": True},
        {"segment": False, "changeable_geometry": False},
        {"segment": True, "changeable_geometry": True},
    ],
)
def test_a_start_may_state_segment_and_changeable_geometry_and_both_change_nothing(
    tmp_path: Path, stated: dict[str, bool]
) -> None:
    app = application_playing(tmp_path, None)

    response = start(app, **stated)

    assert response.status_code == 201
    trace = session_of(app).trace
    assert trace is not None
    assert response.json() == {
        "trace_id": trace.trace_id,
        "events_url": f"/api/v1/traces/{trace.trace_id}/events",
    }


@pytest.mark.parametrize("field", ["segment", "changeable_geometry"])
@pytest.mark.parametrize("value", ["true", 1, None])
def test_the_two_statements_of_a_start_are_true_or_false(
    tmp_path: Path, field: str, value: object
) -> None:
    app = application_playing(tmp_path, None)

    response = start(app, **{field: value})

    assert response.status_code == 422
    assert response.json()["kind"] == "invalid_request"
    assert session_of(app).trace is None


@pytest.mark.parametrize("event_type", ["items_changed", "items_removed", "wall_opened"])
@pytest.mark.parametrize("stated", [{}, {"changeable_geometry": False}])
def test_a_trace_that_changes_the_map_is_refused_to_a_screen_that_does_not_say_it_can_show_it(
    tmp_path: Path, event_type: str, stated: dict[str, bool]
) -> None:
    app = application_playing(tmp_path, event_type)

    response = start(app, **stated)

    assert response.status_code == 409
    body = response.json()
    assert body["kind"] == "screen_too_old"
    assert "Reload" in body["message"]
    assert session_of(app).trace is None, "refused before any work: no trace exists"


@pytest.mark.parametrize("event_type", ["items_changed", "items_removed", "wall_opened"])
def test_a_trace_that_changes_the_map_starts_for_a_screen_that_says_it_can_show_it(
    tmp_path: Path, event_type: str
) -> None:
    app = application_playing(tmp_path, event_type)

    assert start(app, changeable_geometry=True).status_code == 201


def test_a_trace_that_only_places_and_accepts_needs_no_statement(tmp_path: Path) -> None:
    app = application_playing(tmp_path, "items_accepted")

    assert start(app).status_code == 201
