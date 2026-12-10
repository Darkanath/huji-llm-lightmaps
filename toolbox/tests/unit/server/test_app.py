"""The server's ASGI app: the health route, the host check and stateless HTTP (research.md R2,
R3).

The host rule: a request is accepted when its ``Host`` header names a host in
``$TOOLBOX_ALLOWED_HOSTS`` (by default ``toolbox``, the Compose service name) on any port, a
loopback name, or the address the request arrived on. Any other ``Host`` gets 421.
"""

import json
from collections.abc import AsyncGenerator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path
from typing import Any, Final

import httpx2
import pytest

from toolbox import cli, registry
from toolbox.models import CONTRACT_VERSION
from toolbox.server import app as server_app

MCP_HEADERS: Final = {
    "accept": "application/json, text/event-stream",
    "content-type": "application/json",
    "mcp-protocol-version": "2025-06-18",
}
INITIALIZE: Final = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"},
    },
}

type Connect = Callable[[], AbstractAsyncContextManager[httpx2.AsyncClient]]


def reply(response: httpx2.Response) -> dict[str, Any]:
    """The JSON-RPC reply, sent as JSON or as one server-sent event."""
    if response.headers.get("content-type", "").startswith("text/event-stream"):
        [data] = [line[5:] for line in response.text.splitlines() if line.startswith("data:")]
        return json.loads(data)
    return response.json()


def message(method: str, params: dict[str, Any], request_id: int = 1) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}


@pytest.fixture
def connect(store_root: Path, monkeypatch: pytest.MonkeyPatch) -> Connect:
    """Opens a client on a fresh app, built after any environment change the test makes."""

    @asynccontextmanager
    async def opened() -> AsyncGenerator[httpx2.AsyncClient]:
        app = server_app.create_app(store_root)
        # The address a request arrived on (the ASGI scope's "server") is accepted too; the test
        # transport takes it from the base URL. 0.0.0.0 is never an arrival address, so with it
        # the other rules are tested alone; the arrival address has its own test.
        async with (
            app.router.lifespan_context(app),
            httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app), base_url="http://0.0.0.0:8000"
            ) as client,
        ):
            yield client

    monkeypatch.delenv(server_app.ALLOWED_HOSTS_VARIABLE, raising=False)
    return opened


async def initialize(client: httpx2.AsyncClient, host: str) -> httpx2.Response:
    return await client.post("/mcp", json=INITIALIZE, headers={**MCP_HEADERS, "host": host})


# ---------------------------------------------------------------------------------- health


async def test_health_reports_status_and_contract_version(connect: Connect) -> None:
    async with connect() as client:
        response = await client.get("/health", headers={"host": "toolbox:8000"})
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": CONTRACT_VERSION}


# -------------------------------------------------------------------------------- the host


@pytest.mark.parametrize("host", ["toolbox:8000", "toolbox", "localhost:8000"])
async def test_the_service_name_and_loopback_are_accepted(connect: Connect, host: str) -> None:
    async with connect() as client:
        response = await initialize(client, host)
    assert response.status_code == 200


@pytest.mark.parametrize("host", ["evil.com", "evil.com:8000", "toolbox.evil.com", "agent:8000"])
async def test_any_other_host_is_refused_with_421(connect: Connect, host: str) -> None:
    async with connect() as client:
        response = await initialize(client, host)
    assert response.status_code == 421


async def test_the_address_the_request_arrived_on_is_accepted(store_root: Path) -> None:
    # In the container this is the container's own address, e.g. 172.19.0.2.
    app = server_app.create_app(store_root)
    async with (
        app.router.lifespan_context(app),
        httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), base_url="http://172.19.0.2:8000"
        ) as client,
    ):
        assert (await initialize(client, "172.19.0.2:8000")).status_code == 200
        assert (await initialize(client, "172.19.0.3:8000")).status_code == 421


async def test_allowed_hosts_come_from_the_environment(
    connect: Connect, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(server_app.ALLOWED_HOSTS_VARIABLE, "agent, tracer")
    async with connect() as client:
        assert (await initialize(client, "agent:8000")).status_code == 200
        assert (await initialize(client, "tracer")).status_code == 200
        assert (await initialize(client, "localhost:8000")).status_code == 200
        assert (await initialize(client, "toolbox:8000")).status_code == 421


def test_the_default_allowed_host_is_the_compose_service_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(server_app.ALLOWED_HOSTS_VARIABLE, raising=False)
    assert server_app.allowed_hosts() == ["toolbox"]
    monkeypatch.setenv(server_app.ALLOWED_HOSTS_VARIABLE, "")
    assert server_app.allowed_hosts() == ["toolbox"]


# ------------------------------------------------------------------------------- stateless


async def test_initialize_names_the_server_and_its_contract_version(connect: Connect) -> None:
    async with connect() as client:
        response = await initialize(client, "toolbox:8000")
    info = reply(response)["result"]["serverInfo"]
    assert info == {**info, "name": "lightmap-toolbox", "version": CONTRACT_VERSION}


async def test_the_server_is_stateless(connect: Connect) -> None:
    async with connect() as client:
        first = await initialize(client, "toolbox:8000")
        # No session identifier is issued, and none is needed: each request stands alone.
        assert "mcp-session-id" not in first.headers
        headers = {**MCP_HEADERS, "host": "toolbox:8000"}
        listed = await client.post("/mcp", json=message("tools/list", {}), headers=headers)
        called = await client.post(
            "/mcp",
            json=message("tools/call", {"name": "snap_points", "arguments": {"points": []}}, 2),
            headers=headers,
        )
    assert listed.status_code == 200
    assert "mcp-session-id" not in listed.headers
    names = [tool["name"] for tool in reply(listed)["result"]["tools"]]
    assert names == [entry.name for entry in registry.TOOLS]
    assert called.status_code == 200
    assert reply(called)["result"]["isError"] is True


async def test_the_app_has_the_error_mapping_and_the_call_log(
    connect: Connect, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO")
    async with connect() as client:
        response = await client.post(
            "/mcp",
            json=message("tools/call", {"name": "snap_points", "arguments": [1, 2]}),
            headers={**MCP_HEADERS, "host": "toolbox:8000"},
        )
    assert reply(response)["result"]["isError"] is True
    assert '"outcome": "invalid_input"' in caplog.text


# ------------------------------------------------------------------------------ toolbox serve


def test_serve_starts_the_server_on_the_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[Path] = []
    monkeypatch.setattr(server_app, "serve", started.append)
    assert cli.main(["--data-dir", str(tmp_path), "serve"]) == 0
    assert started == [tmp_path]


def test_serve_is_a_command_but_not_a_tool() -> None:
    assert "serve" in cli.build_parser().commands
    assert "serve" not in registry.BY_NAME
