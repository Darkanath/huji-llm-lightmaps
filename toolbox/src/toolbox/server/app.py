"""The MCP server: the FastMCP instance, the health route and the run settings.

Streamable HTTP at ``/mcp``, stateless (research.md R2). The ``Host`` header must name an
allowed host, a loopback address or the address the request arrived on; anything else is refused
with 421 (research.md R3). The allowed names come from ``$TOOLBOX_ALLOWED_HOSTS``, a
comma-separated list, by default ``toolbox``. A bare name is accepted on any port.

Every log line is one JSON object (research.md R13).
"""

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, Final

from fastmcp import FastMCP
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse

from toolbox.models import CONTRACT_VERSION
from toolbox.server.middleware import CALL_LOGGER, install_middleware
from toolbox.server.register import new_server, register_tools

SERVER_NAME: Final = "lightmap-toolbox"
HOST: Final = "0.0.0.0"
PORT: Final = 8000
ALLOWED_HOSTS_VARIABLE: Final = "TOOLBOX_ALLOWED_HOSTS"
DEFAULT_ALLOWED_HOSTS: Final = ("toolbox",)

UVICORN_CONFIG: Final[dict[str, Any]] = {
    # One record per tool call, from the call log; no line per HTTP request (research.md R13).
    "access_log": False,
    # Uvicorn installs no handlers of its own, so its records reach the JSON handler.
    "log_config": None,
}


def allowed_hosts() -> list[str]:
    """The host names the server accepts besides loopback, from the environment."""
    value = os.environ.get(ALLOWED_HOSTS_VARIABLE, "")
    names = [name.strip() for name in value.split(",") if name.strip()]
    return names or list(DEFAULT_ALLOWED_HOSTS)


def http_settings() -> dict[str, Any]:
    """Settings shared by ``serve`` and ``create_app``, so tests run what the container runs."""
    return {
        "stateless_http": True,
        "host_origin_protection": True,
        "allowed_hosts": allowed_hosts(),
    }


def create_server(root: Path) -> FastMCP:
    """The FastMCP server with every registry tool, both middlewares and ``/health``."""
    server = new_server(SERVER_NAME, CONTRACT_VERSION)
    register_tools(server, root)
    install_middleware(server)

    @server.custom_route("/health", methods=["GET"])
    async def health(request: Request) -> JSONResponse:  # pyright: ignore[reportUnusedFunction]
        return JSONResponse({"status": "ok", "version": CONTRACT_VERSION})

    return server


def create_app(root: Path) -> Starlette:
    """The server's ASGI app, as ``serve`` runs it."""
    return create_server(root).http_app(**http_settings())


def serve(root: Path) -> None:
    """Run the server on port 8000 until stopped, on the store at ``root``."""
    configure_logging()
    create_server(root).run(
        transport="http",
        host=HOST,
        port=PORT,
        show_banner=False,
        uvicorn_config=UVICORN_CONFIG,
        **http_settings(),
    )


class JsonLines(logging.Formatter):
    """Every record as one JSON object on one line (research.md R13).

    A call record is already that object and is written as it is. Any other record becomes
    ``{"level", "logger", "message"}``, plus ``traceback`` when it carries one.
    """

    def format(self, record: logging.LogRecord) -> str:
        if record.name == CALL_LOGGER:
            return record.getMessage()
        entry = {
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            entry["traceback"] = self.formatException(record.exc_info)
        return json.dumps(entry)


def configure_logging() -> None:
    """Send every log record, the toolbox's, FastMCP's and Uvicorn's, to standard output as JSON
    lines, where Docker collects them."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLines())
    root = logging.getLogger()
    for existing in root.handlers[:]:
        root.removeHandler(existing)
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    # FastMCP gives its own logger a handler of its own that does not propagate; undo that.
    fastmcp_logger = logging.getLogger("fastmcp")
    for existing in fastmcp_logger.handlers[:]:
        fastmcp_logger.removeHandler(existing)
    fastmcp_logger.propagate = True
