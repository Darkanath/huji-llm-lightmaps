"""Errors over MCP are exactly the bodies the command line prints, for every error code.

Each case is one bad input. It is sent once through FastMCP's in-process client, to a server
with the error-mapping middleware, and once through ``toolbox <tool> --input``. The text of the
MCP tool error must equal the line the command line prints. This includes arguments that are
not an object, which FastMCP itself rejects before any tool runs: the in-process client refuses
to send those, so they go over HTTP to the server's ASGI app.
"""

import io
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, Final, cast

import pytest
from fastmcp import Client, FastMCP
from PIL import Image

from tests.conftest import SAMPLE_MAPS_DIR
from tests.unit.server.conftest import post_tool_call
from toolbox import cli, invoke
from toolbox.core.errors import ERRORS, INTERNAL_ERROR_MESSAGE
from toolbox.models import ErrorCode, ToolErrorBody
from toolbox.server.middleware import ErrorMappingMiddleware
from toolbox.server.register import RegistryTool, new_server, register_tools
from toolbox.store import ids
from toolbox.store.documents import DocumentStore
from toolbox.store.images import ImageStore
from toolbox.tools import snap_points

TAVERN: Final = SAMPLE_MAPS_DIR / "tavern_map_grid.png"
"""1750 by 1750 pixels: 25 cells of 70 pixels."""
REQUESTS: Final = Path(__file__).resolve().parents[3] / "samples" / "requests"
UNREADABLE: Final = b"this is not an image"
MISSING_IMAGE: Final = "img-0000000000000000"


def sample(name: str) -> dict[str, Any]:
    return json.loads((REQUESTS / f"{name}.json").read_text(encoding="utf-8"))


def _too_large_png() -> bytes:
    buffer = io.BytesIO()
    Image.new("L", (8193, 1)).save(buffer, format="PNG")
    return buffer.getvalue()


TOO_LARGE: Final = _too_large_png()
TAVERN_ID: Final = ids.image_id(TAVERN.read_bytes())
WALL_OUTSIDE: Final = {"id": "w1", "a": {"x": 1, "y": 1}, "b": {"x": 30, "y": 1}}


def _assemble(**changes: Any) -> dict[str, Any]:
    arguments = sample("assemble_uvtt")
    arguments["image_id"] = TAVERN_ID
    for key, value in changes.items():
        if key == "grid":
            arguments["grid"] = {**arguments["grid"], **value}
        else:
            arguments[key] = value
    return arguments


def _crop(image_id: str, **region: float) -> dict[str, Any]:
    whole = {"x_px": 0, "y_px": 0, "width_px": 100, "height_px": 100}
    return {"image_id": image_id, "region": {**whole, **region}}


CASES: Final[dict[ErrorCode, tuple[str, object]]] = {
    "invalid_input": ("snap_points", {"points": [{"x": 1, "y": 1}], "tolerance": 5}),
    "image_not_found": ("crop_region", _crop(MISSING_IMAGE)),
    "document_not_found": ("validate_uvtt", {"document_id": "doc-0000000000000000"}),
    "image_unreadable": ("crop_region", _crop(ids.image_id(UNREADABLE))),
    "image_too_large": ("crop_region", _crop(ids.image_id(TOO_LARGE))),
    "region_out_of_bounds": ("crop_region", _crop(TAVERN_ID, width_px=5000)),
    "output_too_large": ("crop_region", {**_crop(TAVERN_ID, width_px=1000), "scale": 8}),
    "duplicate_id": (
        "merge_segments",
        {"geometry": {"walls": [WALL_OUTSIDE, WALL_OUTSIDE]}},
    ),
    "cell_size_missing": ("detect_segments", {"image_id": TAVERN_ID}),
    "grid_unconfirmed": ("assemble_uvtt", _assemble(grid={"confirmed": False})),
    "grid_not_exportable": ("assemble_uvtt", _assemble(grid={"cell_size_px": 70.5})),
    "geometry_out_of_bounds": (
        "assemble_uvtt",
        _assemble(geometry={"walls": [WALL_OUTSIDE]}),
    ),
    "internal_error": ("snap_points", sample("snap_points")),
}

NOT_AN_OBJECT: Final[dict[str, object]] = {"list": [1, 2, 3], "string": "points"}


@pytest.fixture
def root(store_root: Path) -> Path:
    """A store holding the tavern, an unreadable image and one too large to open."""
    ImageStore(store_root).put(TAVERN.read_bytes())
    images = store_root / "images"
    (images / f"{ids.image_id(UNREADABLE)}.png").write_bytes(UNREADABLE)
    (images / f"{ids.image_id(TOO_LARGE)}.png").write_bytes(TOO_LARGE)
    DocumentStore(store_root)  # no documents: validate_uvtt finds none
    return store_root


@pytest.fixture
def server(root: Path) -> FastMCP:
    server = new_server("test", "0.0.0")
    register_tools(server, root)
    server.add_middleware(ErrorMappingMiddleware())
    return server


@pytest.fixture
async def client(server: FastMCP) -> AsyncIterator[Client[Any]]:
    async with Client(server) as client:
        yield client


@pytest.fixture
def explode(monkeypatch: pytest.MonkeyPatch) -> None:
    """Makes ``snap_points`` fail with an exception that is not a tool error."""

    def fail(*_: object) -> None:
        raise RuntimeError("secret detail")

    monkeypatch.setattr(snap_points.core, "snap_points", fail)


def command_line(
    name: str, arguments: object, root: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> str:
    path = tmp_path / "request.json"
    path.write_text(json.dumps(arguments), encoding="utf-8")
    assert cli.main(["--data-dir", str(root), name, "--input", str(path)]) == 1
    return capsys.readouterr().out.strip()


async def over_mcp(client: Client[Any], name: str, arguments: object) -> str:
    assert isinstance(arguments, dict)
    result = await client.call_tool(name, cast(dict[str, Any], arguments), raise_on_error=False)
    assert result.is_error
    assert result.structured_content is None
    [content] = result.content
    assert content.type == "text"
    return content.text


def test_every_error_code_has_a_case() -> None:
    assert set(CASES) == set(ERRORS)


@pytest.mark.parametrize("code", sorted(CASES))
async def test_the_mcp_error_is_the_body_the_command_line_prints(
    code: ErrorCode,
    client: Client[Any],
    root: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    request: pytest.FixtureRequest,
) -> None:
    if code == "internal_error":
        request.getfixturevalue("explode")
    name, arguments = CASES[code]
    printed = command_line(name, arguments, root, tmp_path, capsys)
    returned = await over_mcp(client, name, arguments)
    assert returned == printed
    assert ToolErrorBody.model_validate_json(returned).code == code


@pytest.mark.parametrize("kind", sorted(NOT_AN_OBJECT))
async def test_arguments_fastmcp_rejects_itself_get_the_same_body(
    kind: str,
    server: FastMCP,
    root: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    arguments = NOT_AN_OBJECT[kind]
    printed = command_line("snap_points", arguments, root, tmp_path, capsys)
    reply = await post_tool_call(server, "snap_points", arguments)
    assert "error" not in reply, reply
    result = reply["result"]
    assert result["isError"] is True
    assert [item["text"] for item in result["content"]] == [printed]
    assert ToolErrorBody.model_validate_json(printed).code == "invalid_input"


async def test_an_exception_escaping_the_tool_is_internal_error_with_no_detail(
    client: Client[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fail(self: RegistryTool, arguments: dict[str, Any]) -> None:
        raise RuntimeError("secret detail")

    monkeypatch.setattr(RegistryTool, "run", fail)
    text = await over_mcp(client, "snap_points", sample("snap_points"))
    body = ToolErrorBody.model_validate_json(text)
    assert body.code == "internal_error"
    assert body.message == INTERNAL_ERROR_MESSAGE
    assert "secret detail" not in text
    assert text == invoke.error_text(body)


async def test_an_unknown_tool_is_left_to_fastmcp(client: Client[Any]) -> None:
    result = await client.call_tool("detect_doors", {}, raise_on_error=False)
    assert result.is_error
    [content] = result.content
    assert content.type == "text"
    assert "detect_doors" in content.text


async def test_a_successful_call_passes_through_unchanged(client: Client[Any]) -> None:
    result = await client.call_tool("snap_points", sample("snap_points"))
    assert not result.is_error
    assert result.structured_content is not None
