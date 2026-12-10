"""The body of a tool error."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from toolbox.models.common import Model

# Every code a tool may return. The catalogue documents each one.
ErrorCode = Literal[
    "invalid_input",
    "image_not_found",
    "document_not_found",
    "image_unreadable",
    "image_too_large",
    "region_out_of_bounds",
    "output_too_large",
    "duplicate_id",
    "cell_size_missing",
    "grid_unconfirmed",
    "grid_not_exportable",
    "geometry_out_of_bounds",
    "internal_error",
]


class ToolErrorBody(Model):
    """Shape of the JSON carried in the text of an MCP tool error (isError: true)."""

    code: ErrorCode
    field: str | None = Field(default=None, description="The input value at fault, as a path.")
    message: str = Field(description="What was wrong and why.")
    accepted: str | None = Field(default=None, description="What is acceptable.")
    remedy: str | None = Field(default=None, description="What to do next.")
