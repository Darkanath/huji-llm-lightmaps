"""Turns registry entries into MCP tools with flat arguments (research.md R4).

Each tool is advertised with its input model's own JSON Schema as its parameters, so an agent
sees ``points`` and ``tolerance``, not ``request: {...}``, and its output model's schema as its
output schema. FastMCP does not validate the arguments of a tool registered this way: they reach
``invoke`` exactly as the client sent them, and ``invoke`` validates them as it does for the
command line.
"""

from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import anyio.to_thread
from fastmcp import FastMCP
from fastmcp.tools import Tool, ToolResult
from mcp.types import TextContent, ToolAnnotations
from pydantic import PrivateAttr

from toolbox import invoke
from toolbox.registry import TOOLS, ToolEntry


@dataclass
class CallRecord:
    """What the call log needs to know about one tool call beyond its result."""

    detail: str | None = None
    """The traceback of an ``internal_error``."""
    undeclared: bool = False
    """Whether the code returned is one the tool has not declared."""


current_call: Final = ContextVar[CallRecord | None]("current_call", default=None)
"""The record of the tool call being handled, set by the call-logging middleware."""


def record_failure(failed: invoke.ToolFailed) -> None:
    """Note a failure's detail, and whether its code is undeclared, on the record of the current
    call, if one is being kept."""
    record = current_call.get()
    if record is None:
        return
    if failed.detail is not None:
        record.detail = failed.detail
    if failed.undeclared:
        record.undeclared = True


class RegistryTool(Tool):
    """One registry entry as an MCP tool. Every call goes through ``invoke``."""

    _root: Path = PrivateAttr()

    @classmethod
    def from_entry(cls, entry: ToolEntry, root: Path) -> "RegistryTool":
        tool = cls(
            name=entry.name,
            description=entry.description,
            parameters=entry.input_model.model_json_schema(),
            output_schema=entry.output_model.model_json_schema(),
            annotations=ToolAnnotations(
                read_only_hint=not entry.writes_to_store,
                # A tool's output depends only on its input, and a stored file is named by its
                # content, so a repeated call changes nothing (FR-001, FR-010).
                idempotent_hint=True,
                destructive_hint=False,
                open_world_hint=False,
            ),
        )
        tool._root = root
        return tool

    async def run(self, arguments: dict[str, Any]) -> ToolResult:
        try:
            output = await anyio.to_thread.run_sync(invoke.invoke, self.name, arguments, self._root)
        except Exception as exc:
            # Every failure, expected or not, becomes invoke's body here, so FastMCP neither
            # rewrites nor logs it.
            failed = invoke.failed(self.name, exc)
            record_failure(failed)
            return error_result(failed.text)
        return ToolResult(structured_content=output.model_dump(mode="json"))


def error_result(text: str) -> ToolResult:
    """A tool result with ``isError: true`` whose text is the error body."""
    return ToolResult(content=[TextContent(type="text", text=text)], is_error=True)


def new_server(name: str, version: str) -> FastMCP:
    """An empty FastMCP server that advertises schemas as the models generate them.

    FastMCP inlines ``$ref`` definitions by default. The committed contracts keep them, and the
    advertised schemas must equal the committed ones, so inlining is turned off.
    """
    return FastMCP(name, version=version, dereference_schemas=False)


def register_tools(server: FastMCP, root: Path) -> None:
    """Add every registry entry to ``server``, in catalogue order, on the store at ``root``."""
    for entry in TOOLS:
        server.add_tool(RegistryTool.from_entry(entry, root))
