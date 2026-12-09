"""The MCP server: the FastMCP instance, the health route and the run settings.

Streamable HTTP at ``/mcp``, stateless (research.md R2). The ``Host`` header must name the
Compose service or a loopback address; anything else is refused with 421 (research.md R3). The
allowed names come from ``$TOOLBOX_ALLOWED_HOSTS``, a comma-separated list, by default
``toolbox``. A bare name is accepted on any port.
"""

import logging
import os
import sys
from pathlib import Path
from typing import Any, Final

from fastmcp import FastMCP
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse

from toolbox import invoke
from toolbox.models import CONTRACT_VERSION
from toolbox.server.middleware import CALL_LOGGER, install_middleware
from toolbox.server.register import new_server, register_tools

SERVER_NAME: Final = "lightmap-toolbox"
HOST: Final = "0.0.0.0"
PORT: Final = 8000
ALLOWED_HOSTS_VARIABLE: Final = "TOOLBOX_ALLOWED_HOSTS"
DEFAULT_ALLOWED_HOSTS: Final = ("toolbox",)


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
    _log_calls_to_standard_output()
    create_server(root).run(
        transport="http", host=HOST, port=PORT, show_banner=False, **http_settings()
    )


def _log_calls_to_standard_output() -> None:
    """One call line per tool call on standard output, where Docker collects it (R13)."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    calls = logging.getLogger(CALL_LOGGER)
    calls.addHandler(handler)
    calls.setLevel(logging.INFO)
    calls.propagate = False
    # Unexpected failures, with their traceback, on standard error (plan.md "Errors").
    logging.getLogger(invoke.__name__).addHandler(logging.StreamHandler(sys.stderr))
