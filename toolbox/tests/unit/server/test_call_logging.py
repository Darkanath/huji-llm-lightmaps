"""One log line per tool call: tool name, duration, outcome and contract version, and no
arguments (research.md R13)."""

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
from toolbox.server.middleware import CALL_LOGGER, install_middleware
from toolbox.server.register import new_server, register_tools
from toolbox.store.images import ImageStore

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
