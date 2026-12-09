"""Inputs and outputs of the export tools: assemble_uvtt, validate_uvtt."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from toolbox.models.common import DocumentId, GeometrySet, Grid, GridPoint, ImageId, Model


class AssembleUvttInput(Model):
    image_id: ImageId = Field(description="The original map image. It is embedded unchanged.")
    grid: Grid
    geometry: GeometrySet
    grid_confidence: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="Confidence of the proposal this grid came from, if it came from one. "
        "Recorded with the document; it changes no behaviour.",
    )
    allow_unconfirmed_grid: bool = Field(
        default=False,
        description="Export from a grid the user has not confirmed. Set only from the user's "
        "explicit request or the run configuration, never as a response to the grid_unconfirmed "
        "error. The result and the document are then flagged.",
    )


class AssembleUvttOutput(Model):
    document_id: DocumentId
    map_size_cells: GridPoint = Field(description="Map width (x) and height (y), in cells.")
    pixels_per_grid: int
    walls: int
    doors: int
    lights: int
    grid_unconfirmed: bool = Field(
        description="True when the document was built from a grid the user had not confirmed."
    )
    grid_source: Literal["given", "detected", "estimated"]
    grid_confidence: float | None = Field(description="As supplied; null when the grid has none.")


class ValidateUvttInput(Model):
    document_id: DocumentId


class Problem(Model):
    path: str = Field(
        description="JSON Pointer to the place in the document, e.g. /portals/3/bounds."
    )
    code: str = Field(description="Stable machine-readable code, e.g. schema.required.")
    message: str


class ValidateUvttOutput(Model):
    valid: bool
    problems: list[Problem] = Field(description="Every problem found. Empty when valid is true.")
    grid_unconfirmed: bool | None = Field(
        description="True when the document records that it was built from an unconfirmed grid, "
        "false when it records a confirmed one, null when it carries no such record."
    )
