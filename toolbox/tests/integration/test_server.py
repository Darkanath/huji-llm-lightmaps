"""The server in the container: health, the host check, the version it reports, and the shared
volume read and written by the layout contract (store-layout.md)."""

import hashlib
import io
import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Final

import numpy as np
from fastmcp import Client
from PIL import Image

from tests.conftest import SAMPLE_MAPS_DIR
from tests.integration.conftest import (
    ToolboxService,
    in_process,
    store_identifier,
)
from toolbox.models import CONTRACT_VERSION

INITIALIZE: Final = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "integration-test", "version": "0"},
    },
}


def post_initialize(service: ToolboxService, host: str) -> int:
    """POST an MCP ``initialize`` with the given ``Host`` header; the HTTP status."""
    request = urllib.request.Request(
        service.mcp_url,
        data=json.dumps(INITIALIZE).encode(),
        method="POST",
        headers={
            "Host": host,
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status
    except urllib.error.HTTPError as refused:
        return refused.code


def test_health_answers_over_http(service: ToolboxService) -> None:
    assert service.health() == (200, {"status": "ok", "version": CONTRACT_VERSION})


def test_a_request_with_an_unknown_host_is_refused(service: ToolboxService) -> None:
    assert post_initialize(service, f"127.0.0.1:{service.port}") == 200
    assert post_initialize(service, f"evil.example:{service.port}") == 421


async def test_initialize_reports_the_contract_version(service: ToolboxService) -> None:
    # The legacy era runs the initialize handshake; the default may negotiate without it.
    async with Client(service.mcp_url, mode="legacy") as client:
        result = client.initialize_result
        assert result is not None
        assert result.server_info.name == "lightmap-toolbox"
        assert result.server_info.version == CONTRACT_VERSION


def _new_image() -> bytes:
    """A small PNG that is not one of the samples."""
    pixels = np.zeros((90, 120, 3), dtype=np.uint8)
    pixels[:, :, 0] = np.arange(120, dtype=np.uint8)[np.newaxis, :] * 2
    pixels[:, :, 1] = np.arange(90, dtype=np.uint8)[:, np.newaxis] * 2
    pixels[30:60, 40:80, 2] = 255
    buffer = io.BytesIO()
    Image.fromarray(pixels).save(buffer, format="PNG")
    return buffer.getvalue()


async def test_an_image_written_by_the_contract_is_read_by_a_tool_and_its_crop_is_on_the_volume(
    client: Client[Any], service: ToolboxService
) -> None:
    original = _new_image()
    image_id = service.put(original, "img-", "png")
    assert f"{image_id}.png" in service.stored_names("images")

    result = await client.call_tool(
        "crop_region",
        {"image_id": image_id, "region": {"x_px": 0, "y_px": 0, "width_px": 120, "height_px": 90}},
    )

    assert not result.is_error
    output: dict[str, Any] = result.structured_content or {}
    assert (output["width_px"], output["height_px"]) == (120, 90)
    crop_id: str = output["image_id"]
    crop = service.read(crop_id)
    assert store_identifier("img-", crop) == crop_id
    assert f"{crop_id}.png" in service.stored_names("images")
    with Image.open(io.BytesIO(crop)) as cropped, Image.open(io.BytesIO(original)) as source:
        assert cropped.format == "PNG"
        assert np.array_equal(np.asarray(cropped.convert("RGB")), np.asarray(source))
    assert not [name for name in service.stored_names("images") if name.startswith(".tmp-")]


async def test_a_document_written_by_the_contract_is_read_by_a_tool(
    client: Client[Any], service: ToolboxService, store_root: Path
) -> None:
    # The tavern export, re-indented: the same document under bytes not yet stored.
    parsed = json.loads((SAMPLE_MAPS_DIR / "tavern_map_grid.dd2vtt").read_bytes())
    document = json.dumps(parsed, indent=1).encode()
    document_id = service.put(document, "doc-", "dd2vtt")
    assert document_id == "doc-" + hashlib.sha256(document).hexdigest()[:16]

    result = await client.call_tool("validate_uvtt", {"document_id": document_id})

    assert not result.is_error
    (store_root / "documents").mkdir()
    (store_root / "documents" / f"{document_id}.dd2vtt").write_bytes(document)
    expected = in_process("validate_uvtt", {"document_id": document_id}, store_root)
    assert result.structured_content == expected
