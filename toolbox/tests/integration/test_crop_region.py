"""``crop_region`` in the container, through an MCP client over streamable HTTP."""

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
from toolbox.tools import crop_region

TOOL: Final = "crop_region"


async def test_advertises_the_committed_contract(client: Client[Any]) -> None:
    [tool] = [tool for tool in await client.list_tools() if tool.name == TOOL]
    assert tool.input_schema == contract_schema(TOOL, "input")
    assert tool.output_schema == contract_schema(TOOL, "output")
    assert tool.description == crop_region.DESCRIPTION


async def test_example_request_returns_what_it_returns_in_process(
    client: Client[Any], store_root: Path
) -> None:
    request = sample_request(TOOL)
    result = await client.call_tool(TOOL, request)

    assert not result.is_error
    jsonschema.validate(result.structured_content, contract_schema(TOOL, "output"))
    local_samples(store_root)
    assert result.structured_content == in_process(TOOL, request, store_root)


async def test_region_beyond_the_image_is_refused_with_the_standard_body(
    client: Client[Any],
) -> None:
    request = sample_request(TOOL)
    request["region"] = {"x_px": 1600, "y_px": 0, "width_px": 280, "height_px": 210}

    result = await client.call_tool(TOOL, request, raise_on_error=False)

    assert error_body(result) == {
        "code": "region_out_of_bounds",
        "field": "region",
        "message": "the region runs from (1600, 0) to (1880, 210), beyond the image, which is "
        "1750 by 1750 pixels",
        "accepted": "a region with x_px + width_px at most 1750 and y_px + height_px at most 1750",
        "remedy": "Use a region within the stated image size",
    }
