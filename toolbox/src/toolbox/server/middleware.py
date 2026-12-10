"""The server's middleware: error mapping (research.md R4) and one log line per call (R13).

The middleware holds no mapping rules. Each failure is handed to ``toolbox.invoke``, which the
command line also uses, so a failure reaches an MCP client as exactly the body the command line
prints for it.
"""

import json
import logging
import time
import traceback
from collections.abc import Mapping, Sequence
from typing import Any, Final, cast

from fastmcp import FastMCP
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools import ToolResult
from mcp.types import CallToolRequestParams, CallToolResult, ContentBlock, TextContent
from pydantic import ValidationError

from toolbox import invoke
from toolbox.models import CONTRACT_VERSION, ToolErrorBody
from toolbox.registry import BY_NAME
from toolbox.server.register import CallRecord, current_call, error_result, record_failure

CALL_LOGGER: Final = "toolbox.calls"
"""The logger that writes the one line per tool call."""

_call_log: Final = logging.getLogger(CALL_LOGGER)


def install_middleware(server: FastMCP) -> None:
    """Add the call log and the error mapping to ``server``, in that order: the log is outermost,
    so it records the outcome the client receives, whichever path produced it."""
    server.add_middleware(CallLoggingMiddleware())
    server.add_middleware(ErrorMappingMiddleware())


class CallLoggingMiddleware(Middleware):
    """Writes one record per ``tools/call``, a JSON object on one line: tool name, duration in
    milliseconds, outcome (``ok`` or the error code) and contract version. Never the arguments.
    An ``internal_error`` adds ``traceback``, which may quote argument values (research.md R13).
    A code the tool has not declared adds ``"undeclared": true`` (research.md R4).

    It works in ``on_request``, which every ``tools/call`` passes through exactly once, including
    one whose parameters FastMCP refuses before any tool runs. It opens a ``CallRecord`` for the
    call, on which whatever handles a failure notes its traceback.
    """

    async def on_request(
        self, context: MiddlewareContext[Any], call_next: CallNext[Any, Any]
    ) -> Any:
        if context.method != "tools/call":
            return await call_next(context)
        record = CallRecord()
        token = current_call.set(record)
        started = time.perf_counter()
        outcome = "internal_error"
        try:
            result = await call_next(context)
            outcome = _outcome(result)
            return result
        except Exception as exc:
            # Nothing below turned this into a result; the client gets FastMCP's error.
            record.detail = "".join(traceback.format_exception(exc)).rstrip()
            raise
        finally:
            current_call.reset(token)
            line: dict[str, object] = {
                "tool": _tool_name(context.message),
                "duration_ms": round((time.perf_counter() - started) * 1000, 3),
                "outcome": outcome,
                "contract_version": CONTRACT_VERSION,
            }
            if record.detail is not None:
                line["traceback"] = record.detail
            if record.undeclared:
                line["undeclared"] = True
            _call_log.info(json.dumps(line))


def _tool_name(message: object) -> str | None:
    if isinstance(message, CallToolRequestParams):
        return message.name
    if isinstance(message, Mapping):
        name = cast(Mapping[str, object], message).get("name")
        return name if isinstance(name, str) else None
    return None


def _outcome(result: object) -> str:
    """``ok``, or the error code of the body the client receives."""
    if not getattr(result, "is_error", False):
        return "ok"
    content = cast(Sequence[ContentBlock], getattr(result, "content", ()))
    texts = [block.text for block in content if isinstance(block, TextContent)]
    try:
        return ToolErrorBody.model_validate_json(texts[0]).code
    except (IndexError, ValidationError):
        # Not a toolbox body: FastMCP's reply for a name that is not a tool.
        return "not_a_tool"


class ErrorMappingMiddleware(Middleware):
    """Turns every failure of a registry tool into a tool result carrying invoke's body.

    Two places can fail outside ``invoke``:

    - A ``tools/call`` whose parameters FastMCP cannot parse, such as arguments that are not an
      object, is refused before any tool runs, as a JSON-RPC error. ``on_request`` sees the raw
      parameters and asks ``invoke.rejection`` for the body instead.
    - An exception raised around the tool, outside ``invoke``, reaches ``on_call_tool`` and is
      handed to ``invoke.failed``, and its traceback noted for the call log.

    A call to a name that is not in the registry is left to FastMCP.
    """

    async def on_request(
        self, context: MiddlewareContext[Any], call_next: CallNext[Any, Any]
    ) -> Any:
        try:
            return await call_next(context)
        except Exception:
            message: object = context.message
            if context.method != "tools/call" or not isinstance(message, Mapping):
                raise
            # The parameters failed to parse, so FastMCP passes them on as sent.
            params = cast(Mapping[str, object], message)
            name = params.get("name")
            if not isinstance(name, str) or name not in BY_NAME:
                raise
            failed = invoke.rejection(name, params.get("arguments"))
            if failed is None:
                raise
            record_failure(failed)
            return CallToolResult(
                content=[TextContent(type="text", text=failed.text)], is_error=True
            )

    async def on_call_tool(
        self,
        context: MiddlewareContext[CallToolRequestParams],
        call_next: CallNext[CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        name = context.message.name
        try:
            return await call_next(context)
        except Exception as exc:
            if name not in BY_NAME:
                raise
            failed = invoke.failed(name, exc)
            record_failure(failed)
            return error_result(failed.text)
