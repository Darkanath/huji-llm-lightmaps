"""Every example request gives the same output every time, in the container (SC-002)."""

from typing import Any, Final

import pytest
from fastmcp import Client

from tests.integration.conftest import sample_request
from toolbox.registry import TOOLS

CALLS: Final = 10


@pytest.mark.parametrize("tool", [entry.name for entry in TOOLS])
async def test_ten_calls_return_identical_output(client: Client[Any], tool: str) -> None:
    request = sample_request(tool)
    outputs: list[tuple[object, list[dict[str, Any]]]] = []
    for _ in range(CALLS):
        result = await client.call_tool(tool, request)
        assert not result.is_error
        content = [block.model_dump(mode="json") for block in result.content]
        outputs.append((result.structured_content, content))

    assert all(output == outputs[0] for output in outputs[1:])
