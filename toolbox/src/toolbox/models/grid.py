"""Inputs and outputs of the grid tools: propose_grids, convert_points, snap_points."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from toolbox import config
from toolbox.models.common import Cells, Grid, GridPoint, ImageId, Model, Tolerance, cells_text


class ProposeGridsInput(Model):
    image_id: ImageId
    max_proposals: int = Field(default=config.MAX_PROPOSALS, ge=1, le=config.LARGEST_MAX_PROPOSALS)


class GridProposal(Model):
    grid: Grid = Field(
        description="Never confirmed. Source is 'detected' when drawn grid lines were found and "
        "'estimated' when the grid was inferred from a repeating pattern such as floor tiles."
    )
    confidence: float = Field(ge=0, le=1, description="Orders the proposals. Not a threshold.")


class ProposeGridsOutput(Model):
    found: bool = Field(
        description="False means no grid was found. This is an answer, not an error."
    )
    proposals: list[GridProposal] = Field(
        description="Most confident first. Empty when found is false."
    )
    image_width_px: int
    image_height_px: int


class ConvertPointsInput(Model):
    grid: Grid
    from_unit: Literal["px", "grid"]
    points: list[tuple[float, float]] = Field(
        min_length=1, max_length=config.MAX_POINTS, description="[x, y] pairs."
    )


class ConvertPointsOutput(Model):
    unit: Literal["px", "grid"] = Field(description="The unit of the returned points.")
    points: list[tuple[float, float]]


SnapTarget = Literal["intersection", "edge", "centre"]


class SnapPointsInput(Model):
    unit: Literal["grid"] = "grid"
    points: list[GridPoint] = Field(min_length=1, max_length=config.MAX_POINTS)
    targets: list[SnapTarget] = Field(
        default=["intersection", "edge", "centre"], min_length=1, description="Permitted targets."
    )
    tolerance: Tolerance = Field(
        default=config.SNAP_TOLERANCE,
        description=f"Default {cells_text(config.SNAP_TOLERANCE)} of a cell.",
    )


class SnapResult(Model):
    snapped: bool = Field(
        description="False means nothing was within tolerance; point is unchanged."
    )
    point: GridPoint
    target: SnapTarget | None
    distance: Cells = Field(description="How far the point moved, in cells. 0 when not snapped.")


class SnapPointsOutput(Model):
    unit: Literal["grid"] = "grid"
    results: list[SnapResult] = Field(description="One per input point, in input order.")
