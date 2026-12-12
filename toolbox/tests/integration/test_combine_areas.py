"""``combine_areas`` in the container, through an MCP client over streamable HTTP."""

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
from toolbox.tools import combine_areas

TOOL: Final = "combine_areas"


async def test_advertises_the_committed_contract(client: Client[Any]) -> None:
    [tool] = [tool for tool in await client.list_tools() if tool.name == TOOL]
    assert tool.input_schema == contract_schema(TOOL, "input")
    assert tool.output_schema == contract_schema(TOOL, "output")
    assert tool.description == combine_areas.DESCRIPTION


async def test_example_request_returns_what_it_returns_in_process(
    client: Client[Any], store_root: Path
) -> None:
    request = sample_request(TOOL)
    result = await client.call_tool(TOOL, request)

    assert not result.is_error
    jsonschema.validate(result.structured_content, contract_schema(TOOL, "output"))
    local_samples(store_root)
    assert result.structured_content == in_process(TOOL, request, store_root)


async def test_two_items_with_one_id_in_one_area_are_refused_with_the_standard_body(
    client: Client[Any],
) -> None:
    request = sample_request(TOOL)
    request["areas"][0]["geometry"]["walls"][1]["id"] = "west:w1"

    result = await client.call_tool(TOOL, request, raise_on_error=False)

    assert error_body(result) == {
        "code": "duplicate_id",
        "field": "areas[0].geometry",
        "message": "identifier 'west:w1' is used by more than one wall, door or light; "
        "identifiers must be unique across walls, doors and lights",
        "accepted": None,
        "remedy": "Make identifiers unique",
    }
