"""Inputs and outputs of the image tools: crop_region, overlay_grid, overlay_geometry."""

from __future__ import annotations

from pydantic import Field

from toolbox.models.common import (
    GeometrySet,
    Grid,
    ImageId,
    ImageResult,
    ItemId,
    Model,
    PixelRect,
    Scale,
)


class CropRegionInput(Model):
    image_id: ImageId
    region: PixelRect
    scale: Scale = 1.0


class CropRegionOutput(ImageResult):
    pass


class OverlayGridInput(Model):
    image_id: ImageId
    grid: Grid
    region: PixelRect | None = Field(default=None, description="Omit for the whole map.")
    scale: Scale = 1.0


class OverlayGridOutput(ImageResult):
    lines_drawn: int


class OverlayGeometryInput(Model):
    image_id: ImageId
    grid: Grid
    geometry: GeometrySet
    region: PixelRect | None = Field(default=None, description="Omit for the whole map.")
    scale: Scale = 1.0


class OverlayLegend(Model):
    walls: str = Field(description="Colour used for walls, as #rrggbb.")
    doors: str
    lights: str


class OverlayGeometryOutput(ImageResult):
    legend: OverlayLegend
    drawn_ids: list[ItemId] = Field(description="Items inside the region, each drawn and labelled.")
