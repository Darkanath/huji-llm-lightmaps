"""The application's error mapping and its log line, on an application with extra routes.

The contract's own requests are tested through HTTP in ``tests/contract``. Here routes that
fail on purpose are added to an application, which no contract test can do.
"""

import asyncio
import logging
from pathlib import Path
from typing import Any, Protocol

import httpx
import pytest
from fastapi import FastAPI

from standin import problems, scenarios
from standin.app import Refused, create_app
from standin.config import CONFIG_VARIABLE
from standin.contract.models import Problem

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
