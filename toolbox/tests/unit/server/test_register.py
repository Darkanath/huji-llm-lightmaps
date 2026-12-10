"""Registering the registry as MCP tools, seen through FastMCP's in-process client."""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastmcp import Client
from mcp.types import Tool as MCPTool

from toolbox import registry
from toolbox.server.register import new_server, register_tools


@pytest.fixture
async def listed(store_root: Path) -> AsyncIterator[dict[str, MCPTool]]:
    server = new_server("test", "0.0.0")
    register_tools(server, store_root)
    async with Client(server) as client:
        yield {tool.name: tool for tool in await client.list_tools()}


async def test_the_fourteen_tools_are_listed(listed: dict[str, MCPTool]) -> None:
    assert list(listed) == [entry.name for entry in registry.TOOLS]


async def test_each_tool_advertises_flat_arguments_from_its_input_model(
    listed: dict[str, MCPTool],
) -> None:
    for entry in registry.TOOLS:
        schema = listed[entry.name].input_schema
        assert "request" not in schema["properties"], entry.name
        assert schema["properties"].keys() == entry.input_model.model_fields.keys(), entry.name
        assert schema == entry.input_model.model_json_schema(), entry.name


async def test_each_tool_refuses_unknown_arguments_in_its_schema(
    listed: dict[str, MCPTool],
) -> None:
    for entry in registry.TOOLS:
        assert listed[entry.name].input_schema["additionalProperties"] is False, entry.name


async def test_each_tool_advertises_its_output_schema(listed: dict[str, MCPTool]) -> None:
    for entry in registry.TOOLS:
        assert listed[entry.name].output_schema == entry.output_model.model_json_schema()


async def test_each_tool_advertises_its_description(listed: dict[str, MCPTool]) -> None:
    for entry in registry.TOOLS:
        assert listed[entry.name].description == entry.description


async def test_read_only_and_idempotent_hints_are_set(listed: dict[str, MCPTool]) -> None:
    for entry in registry.TOOLS:
        annotations = listed[entry.name].annotations
        assert annotations is not None, entry.name
        assert annotations.read_only_hint is (not entry.writes_to_store), entry.name
        assert annotations.idempotent_hint is True, entry.name
        # No tool overwrites or removes anything, and none reaches outside the store.
        assert annotations.destructive_hint is False, entry.name
        assert annotations.open_world_hint is False, entry.name


async def test_a_call_returns_the_output_as_structured_content(store_root: Path) -> None:
    server = new_server("test", "0.0.0")
    register_tools(server, store_root)
    arguments = {"points": [{"x": 2.1, "y": 3.05}]}
    async with Client(server) as client:
        result = await client.call_tool("snap_points", arguments)
    assert not result.is_error
    expected = registry.BY_NAME["snap_points"].input_model.model_validate(arguments)
    output = registry.BY_NAME["snap_points"].run(expected, store_root)
    assert result.structured_content == output.model_dump(mode="json")
