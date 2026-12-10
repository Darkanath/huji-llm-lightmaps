"""Helpers for the server tests."""

from typing import Any

import httpx2
from fastmcp import FastMCP


async def post_tool_call(server: FastMCP, name: str, arguments: object) -> dict[str, Any]:
    """Send a raw ``tools/call`` over HTTP, as a client that does not check its arguments would.

    FastMCP's own client refuses to send arguments that are not an object, so this goes to the
    server's ASGI app directly. Returns the JSON-RPC reply.
    """
    app = server.http_app(stateless_http=True, json_response=True)
    message = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    }
    headers = {
        "accept": "application/json, text/event-stream",
        "mcp-protocol-version": "2025-06-18",
    }
    async with (
        app.router.lifespan_context(app),
        httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), base_url="http://localhost:8000"
        ) as http,
    ):
        response = await http.post("/mcp", json=message, headers=headers)
    assert response.status_code == 200
    return response.json()
