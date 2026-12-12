"""A small MCP server for the toolbox client's tests (task T018). Test code only.

It is not the toolbox and holds none of its code: it is built with the ``mcp`` package's own
server and serves a handful of tools that behave in the ways the client must tell apart. It
runs under Uvicorn in a thread of the test process, on a free port of the loopback address, so
it can be stopped and started again on the same port and a tool can hang for as long as a test
needs. The real toolbox is used by the tests of task T019.
"""

import asyncio
import json
import socket
import threading
import time
from typing import Any

import uvicorn
from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, TextContent

ERROR_BODY: dict[str, str | None] = {
    "code": "region_out_of_bounds",
    "field": "region",
    "message": "the region is not inside the image",
    "accepted": "a region within 700 by 420 pixels",
    "remedy": "Use a region within the stated image size",
}
"""What the ``refuse`` tool answers: the toolbox's five-field error body."""

START_WAIT_SECONDS = 10.0


def free_port() -> int:
    """A port of the loopback address nothing listens on now."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


class McpStub:
    """The stub server. ``events`` tells what its tools saw, in order."""

    def __init__(self, port: int | None = None) -> None:
        self.port = port or free_port()
        self.url = f"http://127.0.0.1:{self.port}/mcp"
        self.events: list[str] = []
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None

    def _app(self) -> Any:
        server = MCPServer("mcp-stub", version="0.0.1")
        events = self.events

        @server.tool()
        async def echo(value: int, label: str = "") -> dict[str, Any]:  # pyright: ignore[reportUnusedFunction]
            events.append(f"echo {value}")
            return {"value": value, "label": label}

        @server.tool()
        async def refuse() -> CallToolResult:  # pyright: ignore[reportUnusedFunction]
            return CallToolResult(
                content=[TextContent(type="text", text=json.dumps(ERROR_BODY))], is_error=True
            )

        @server.tool()
        async def hang() -> dict[str, Any]:  # pyright: ignore[reportUnusedFunction]
            events.append("hang started")
            try:
                await asyncio.sleep(3600)
            finally:
                events.append("hang ended")
            return {}

        @server.tool()
        async def boom() -> dict[str, Any]:  # pyright: ignore[reportUnusedFunction]
            raise RuntimeError("it broke")

        @server.tool()
        async def text_only() -> CallToolResult:  # pyright: ignore[reportUnusedFunction]
            return CallToolResult(content=[TextContent(type="text", text="hello")])

        @server.tool()
        async def half_an_error() -> CallToolResult:  # pyright: ignore[reportUnusedFunction]
            return CallToolResult(
                content=[TextContent(type="text", text=json.dumps({"code": "invalid_input"}))],
                is_error=True,
            )

        return server.streamable_http_app(stateless_http=True)

    def start(self) -> None:
        """Serve until ``stop``; returns once the port answers."""
        config = uvicorn.Config(
            self._app(), host="127.0.0.1", port=self.port, log_level="critical", lifespan="on"
        )
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, name="mcp-stub")
        self._thread.start()
        waited_from = time.monotonic()
        while not self._server.started:
            if time.monotonic() - waited_from > START_WAIT_SECONDS:
                raise RuntimeError("the stub server did not start")
            time.sleep(0.005)

    def stop(self) -> None:
        """Stop serving and close every connection; the port is free afterwards."""
        if self._server is None or self._thread is None:
            return
        self._server.should_exit = True
        self._server.force_exit = True
        self._thread.join(START_WAIT_SECONDS)
        self._server = None
        self._thread = None

    async def saw(self, event: str) -> None:
        """Wait, in real time, until a tool reported ``event``."""
        waited_from = time.monotonic()
        while event not in self.events:
            if time.monotonic() - waited_from > START_WAIT_SECONDS:
                raise AssertionError(f"the stub never saw {event!r}; it saw {self.events}")
            await asyncio.sleep(0.002)


class SilentServer:
    """A port that accepts connections and never answers: a toolbox that hangs."""

    def __init__(self) -> None:
        self._socket = socket.socket()
        self._socket.bind(("127.0.0.1", 0))
        self._socket.listen(8)
        self.url = f"http://127.0.0.1:{self._socket.getsockname()[1]}/mcp"

    def close(self) -> None:
        self._socket.close()
