"""``clip_geometry`` in the container, through an MCP client over streamable HTTP."""

from pathlib import Path
from typing import Any, Final

import jsonschema
from fastmcp import Client

from tests.integration.conftest import (
    contract_schema,
    error_body,
    in_process,
    local_samples,
    sample_request,
)
from toolbox.tools import clip_geometry

TOOL: Final = "clip_geometry"


async def test_advertises_the_committed_contract(client: Client[Any]) -> None:
    [tool] = [tool for tool in await client.list_tools() if tool.name == TOOL]
    assert tool.input_schema == contract_schema(TOOL, "input")
    assert tool.output_schema == contract_schema(TOOL, "output")
    assert tool.description == clip_geometry.DESCRIPTION


async def test_example_request_returns_what_it_returns_in_process(
    client: Client[Any], store_root: Path
) -> None:
    request = sample_request(TOOL)
    result = await client.call_tool(TOOL, request)

    assert not result.is_error
    jsonschema.validate(result.structured_content, contract_schema(TOOL, "output"))
    local_samples(store_root)
    assert result.structured_content == in_process(TOOL, request, store_root)


async def test_an_area_of_zero_width_is_refused_with_the_standard_body(client: Client[Any]) -> None:
    request = sample_request(TOOL)
    request["area"]["width"] = 0

    result = await client.call_tool(TOOL, request, raise_on_error=False)

    assert error_body(result) == {
        "code": "invalid_input",
        "field": "area.width",
        "message": "`area.width` was rejected: Input should be greater than 0",
        "accepted": "a number greater than 0",
        "remedy": "Correct the named field",
    }
