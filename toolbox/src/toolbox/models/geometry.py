"""Inputs and outputs of the geometry tools, and detection candidates and chains."""

from __future__ import annotations

from typing import Literal, Self

from pydantic import Field, field_validator, model_validator

from toolbox import config
from toolbox.models.common import (
    GeometrySet,
    Grid,
    GridPoint,
    GridRect,
    ImageId,
    ItemId,
    Model,
    PixelRect,
    Provenance,
    Tolerance,
    cells_text,
)


class DetectSegmentsInput(Model):
    image_id: ImageId
    grid: Grid = Field(
        description="Required: candidates are returned in grid units. If no cell size is known "
        "yet, resolve one first (detect, estimate or ask the user)."
    )
    region: PixelRect | None = Field(default=None, description="Omit for the whole map.")
    min_length: Tolerance = Field(
        default=config.MIN_CANDIDATE_LENGTH, description="Shortest straight candidate, in cells."
    )
    max_candidates: int = Field(
        default=config.MAX_CANDIDATES, ge=1, le=config.LARGEST_MAX_CANDIDATES
    )
    max_deviation: Tolerance = Field(
        default=config.CURVE_DEVIATION,
        description="How far a chain may stray from the curve it follows, in cells.",
    )


class Candidate(Model):
    id: ItemId
    a: GridPoint
    b: GridPoint
    strength: float = Field(ge=0, le=1)
    chain_id: ItemId | None = Field(default=None, description="Set when part of a curve.")
    chain_index: int | None = Field(default=None, ge=0, description="Position within the chain.")

    @model_validator(mode="after")
    def _chain_fields_together(self) -> Self:
        if (self.chain_id is None) != (self.chain_index is None):
            raise ValueError("chain_id and chain_index must both be set or both be absent")
        return self


class Chain(Model):
    id: ItemId
    strength: float = Field(ge=0, le=1)
    closed: bool = Field(description="True when the last candidate ends where the first begins.")
    candidate_ids: list[ItemId] = Field(description="Members in chain order.")

    @field_validator("candidate_ids")
    @classmethod
    def _at_least_two(cls, value: list[str]) -> list[str]:
        if len(value) < 2:
            raise ValueError(f"a chain has at least two members, got {len(value)}")
        return value


class DetectSegmentsOutput(Model):
    unit: Literal["grid"] = "grid"
    candidates: list[Candidate] = Field(
        description="Strongest first; chain members listed together."
    )
    chains: list[Chain]
    truncated: bool = Field(description="True when more candidates were found than returned.")
    total_found: int


class MergeSegmentsInput(Model):
    geometry: GeometrySet
    gap_tolerance: Tolerance = Field(
        default=config.MERGE_GAP_TOLERANCE, description="Largest gap bridged, in cells."
    )
    offset_tolerance: Tolerance = Field(
        default=config.MERGE_OFFSET_TOLERANCE,
        description="Largest sideways distance still treated as collinear, in cells.",
    )
    angle_tolerance_deg: float = Field(
        default=config.MERGE_ANGLE_TOLERANCE_DEG,
        gt=0,
        le=config.MAX_MERGE_ANGLE_TOLERANCE_DEG,
        description="Largest difference in direction still treated as collinear, in degrees.",
    )


class GeometryOutput(Model):
    geometry: GeometrySet
    provenance: Provenance


class MergeSegmentsOutput(GeometryOutput):
    pass


class JoinEndpointsInput(Model):
    geometry: GeometrySet
    tolerance: Tolerance = Field(
        default=config.JOIN_TOLERANCE,
        description=f"Default {cells_text(config.JOIN_TOLERANCE)} of a cell.",
    )


class JoinEndpointsOutput(GeometryOutput):
    pass


class ClipGeometryInput(Model):
    unit: Literal["grid"] = "grid"
    geometry: GeometrySet
    area: GridRect


class ClipGeometryOutput(GeometryOutput):
    pass


class TranslateGeometryInput(Model):
    unit: Literal["grid"] = "grid"
    geometry: GeometrySet
    area_origin: GridPoint = Field(description="Top-left corner of the area, in map coordinates.")
    direction: Literal["area_to_map", "map_to_area"]


class TranslateGeometryOutput(Model):
    geometry: GeometrySet


class AreaGeometry(Model):
    area: GridRect = Field(description="The area's rectangle, in map coordinates.")
    geometry: GeometrySet = Field(description="The area's geometry, already in map coordinates.")


class CombineAreasInput(Model):
    unit: Literal["grid"] = "grid"
    areas: list[AreaGeometry] = Field(min_length=1, max_length=config.MAX_AREAS)
    tolerance: Tolerance = Field(
        default=config.DUPLICATE_TOLERANCE,
        description=f"Default {cells_text(config.DUPLICATE_TOLERANCE)} of a cell.",
    )


class CombineAreasOutput(GeometryOutput):
    pass
