"""One log record per tool call, always (research.md R13).

Each record is one JSON object on one line: tool name, duration, outcome and contract version,
and no arguments. An ``internal_error`` adds its traceback to that same record, never a second
one; the traceback may quote argument values, which is accepted because the toolbox receives no
secrets. Every other line the server logs is a JSON object on one line too.
"""

import json
import logging
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, Final

import pytest
from fastmcp import Client, FastMCP

from tests.conftest import SAMPLE_MAPS_DIR
from tests.unit.server.conftest import post_tool_call
from toolbox.models import CONTRACT_VERSION
from toolbox.server import app as server_app
from toolbox.server.middleware import CALL_LOGGER, install_middleware
from toolbox.server.register import RegistryTool, new_server, register_tools
from toolbox.store.images import ImageStore
from toolbox.tools import snap_points

FIELDS: Final = {"tool", "duration_ms", "outcome", "contract_version"}

# Values chosen so that any of them in a log line can only have come from the arguments.
SECRET_X: Final = 123.456789
SECRET_IMAGE: Final = "img-0123456789abcdef"
SECRET_ID: Final = "wall-secret-7"


@pytest.fixture
def server(store_root: Path) -> FastMCP:
    ImageStore(store_root).put((SAMPLE_MAPS_DIR / "tavern_map_grid.png").read_bytes())
    server = new_server("test", CONTRACT_VERSION)
    register_tools(server, store_root)
    install_middleware(server)
    return server


@pytest.fixture
async def client(server: FastMCP) -> AsyncIterator[Client[Any]]:
    async with Client(server) as client:
        yield client


def call_lines(caplog: pytest.LogCaptureFixture) -> list[dict[str, Any]]:
    records = [record for record in caplog.records if record.name == CALL_LOGGER]
    for record in records:
        assert "\n" not in record.getMessage()
    return [json.loads(record.getMessage()) for record in records]


def assert_no_arguments(caplog: pytest.LogCaptureFixture) -> None:
    for value in (str(SECRET_X), SECRET_IMAGE, SECRET_ID):
        assert value not in caplog.text


@pytest.fixture(autouse=True)
def capture(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)


async def test_a_successful_call_writes_one_line(
    client: Client[Any], caplog: pytest.LogCaptureFixture
) -> None:
    await client.call_tool("snap_points", {"points": [{"x": SECRET_X, "y": 1}]})
    [line] = call_lines(caplog)
    assert line.keys() == FIELDS
    assert line["tool"] == "snap_points"
    assert line["outcome"] == "ok"
    assert line["contract_version"] == CONTRACT_VERSION
    assert isinstance(line["duration_ms"], int | float)
    assert line["duration_ms"] >= 0
    assert_no_arguments(caplog)


@pytest.mark.parametrize(
    ("name", "arguments", "outcome"),
    [
        ("snap_points", {"points": [{"x": SECRET_X, "y": 1}], "tolerance": 9}, "invalid_input"),
        (
            "crop_region",
            {
                "image_id": SECRET_IMAGE,
                "region": {"x_px": 0, "y_px": 0, "width_px": 10, "height_px": 10},
            },
            "image_not_found",
        ),
        ("detect_segments", {"image_id": SECRET_IMAGE}, "cell_size_missing"),
        (
            "merge_segments",
            {
                "geometry": {
                    "walls": [
                        {"id": SECRET_ID, "a": {"x": 0, "y": 0}, "b": {"x": 1, "y": 0}},
                        {"id": SECRET_ID, "a": {"x": 0, "y": 0}, "b": {"x": 1, "y": 0}},
                    ]
                }
            },
            "duplicate_id",
        ),
    ],
)
async def test_a_failed_call_writes_one_line_with_its_error_code(
    client: Client[Any],
    caplog: pytest.LogCaptureFixture,
    name: str,
    arguments: dict[str, Any],
    outcome: str,
) -> None:
    result = await client.call_tool(name, arguments, raise_on_error=False)
    assert result.is_error
    [line] = call_lines(caplog)
    assert line == {**line, "tool": name, "outcome": outcome}
    # The error body may quote the argument at fault to the caller; the log does not.
    assert_no_arguments(caplog)


async def test_a_call_fastmcp_rejects_itself_writes_one_line(
    server: FastMCP, caplog: pytest.LogCaptureFixture
) -> None:
    reply = await post_tool_call(server, "snap_points", [SECRET_X, SECRET_ID])
    assert reply["result"]["isError"] is True
    [line] = call_lines(caplog)
    assert line["tool"] == "snap_points"
    assert line["outcome"] == "invalid_input"
    assert_no_arguments(caplog)


async def test_each_call_writes_its_own_line(
    client: Client[Any], caplog: pytest.LogCaptureFixture
) -> None:
    await client.call_tool("snap_points", {"points": [{"x": 1, "y": 1}]})
    await client.call_tool("snap_points", {"tolerance": 9}, raise_on_error=False)
    await client.call_tool(
        "translate_geometry",
        {"geometry": {}, "area_origin": {"x": 1, "y": 1}, "direction": "area_to_map"},
    )
    lines = call_lines(caplog)
    assert [(line["tool"], line["outcome"]) for line in lines] == [
        ("snap_points", "ok"),
        ("snap_points", "invalid_input"),
        ("translate_geometry", "ok"),
    ]


async def test_nothing_else_is_logged_for_a_call(
    client: Client[Any], caplog: pytest.LogCaptureFixture
) -> None:
    await client.call_tool("snap_points", {"points": [{"x": SECRET_X, "y": 1}]})
    await client.call_tool("snap_points", {"tolerance": 9}, raise_on_error=False)
    assert [record.name for record in caplog.records] == [CALL_LOGGER, CALL_LOGGER]


async def test_listing_tools_writes_no_call_line(
    client: Client[Any], caplog: pytest.LogCaptureFixture
) -> None:
    await client.list_tools()
    assert call_lines(caplog) == []


# -------------------------------------------------------------------------- internal errors


async def test_an_internal_error_writes_one_record_with_its_traceback(
    client: Client[Any], caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(*_: object) -> None:
        raise RuntimeError("secret detail")

    monkeypatch.setattr(snap_points.core, "snap_points", explode)
    result = await client.call_tool(
        "snap_points", {"points": [{"x": 1, "y": 1}]}, raise_on_error=False
    )
    assert result.is_error
    [line] = call_lines(caplog)
    assert line.keys() == FIELDS | {"traceback"}
    assert line["outcome"] == "internal_error"
    assert "RuntimeError: secret detail" in line["traceback"]
    # The traceback is in the record, not in a second one.
    assert [record.name for record in caplog.records] == [CALL_LOGGER]


async def test_a_failure_around_the_tool_is_recorded_with_its_traceback(
    client: Client[Any], caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fail(self: RegistryTool, arguments: dict[str, Any]) -> None:
        raise RuntimeError("outside invoke")

    monkeypatch.setattr(RegistryTool, "run", fail)
    result = await client.call_tool(
        "snap_points", {"points": [{"x": 1, "y": 1}]}, raise_on_error=False
    )
    assert result.is_error
    [line] = call_lines(caplog)
    assert line["outcome"] == "internal_error"
    assert "RuntimeError: outside invoke" in line["traceback"]


async def test_only_an_internal_error_has_a_traceback(
    client: Client[Any], caplog: pytest.LogCaptureFixture
) -> None:
    await client.call_tool("snap_points", {"tolerance": 9}, raise_on_error=False)
    [line] = call_lines(caplog)
    assert "traceback" not in line


# ------------------------------------------------------------------ the server's log output


def _record(name: str, message: str, exc_info: Any = None) -> logging.LogRecord:
    return logging.LogRecord(name, logging.INFO, __file__, 1, message, None, exc_info)


def test_a_call_record_is_written_as_it_is() -> None:
    text = json.dumps({"tool": "snap_points", "outcome": "ok"})
    assert server_app.JsonLines().format(_record(CALL_LOGGER, text)) == text


def test_any_other_record_becomes_one_json_object_on_one_line() -> None:
    try:
        raise ValueError("broken\nacross lines")
    except ValueError:
        import sys

        exc_info = sys.exc_info()
    text = server_app.JsonLines().format(_record("uvicorn.error", "Started", exc_info))
    assert "\n" not in text
    entry = json.loads(text)
    assert entry["level"] == "info"
    assert entry["logger"] == "uvicorn.error"
    assert entry["message"] == "Started"
    assert "ValueError" in entry["traceback"]


def test_serving_sends_every_logger_to_one_json_handler_on_standard_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = logging.getLogger()
    fastmcp_logger = logging.getLogger("fastmcp")
    for logger in (root, fastmcp_logger):
        monkeypatch.setattr(logger, "handlers", list(logger.handlers))
        monkeypatch.setattr(logger, "propagate", logger.propagate)
        monkeypatch.setattr(logger, "level", logger.level)
    server_app.configure_logging()
    [handler] = root.handlers
    assert isinstance(handler.formatter, server_app.JsonLines)
    assert root.level == logging.INFO
    # FastMCP's own logger and the call log go through the same handler, Uvicorn's too.
    assert fastmcp_logger.handlers == []
    assert fastmcp_logger.propagate
    assert logging.getLogger(CALL_LOGGER).handlers == []


def test_serving_turns_off_the_uvicorn_access_log() -> None:
    assert server_app.UVICORN_CONFIG["access_log"] is False
    # Uvicorn installs no handlers of its own; its records reach the JSON handler.
    assert server_app.UVICORN_CONFIG["log_config"] is None
