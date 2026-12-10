"""Shared models: identifiers, points, rectangles, the grid, geometry, provenance, image results.

Contract version 0.1.0. The schemas generated from these models are committed in
``toolbox/contracts/schemas/``. Validators hold the rules a JSON Schema cannot (data-model.md).
"""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError

from toolbox import config

CONTRACT_VERSION = "0.1.0"


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


ImageId = Annotated[
    str,
    Field(
        pattern=r"^img-[0-9a-f]{16}$",
        description="Identifier of an image in the store. Image bytes never travel in a tool call.",
    ),
]
DocumentId = Annotated[
    str,
    Field(
        pattern=r"^doc-[0-9a-f]{16}$",
        description="Identifier of a Universal VTT document in the store.",
    ),
]
ItemId = Annotated[
    str,
    Field(
        min_length=1,
        max_length=config.MAX_ITEM_ID_LENGTH,
        pattern=r"^[A-Za-z0-9_.:-]+$",
        description="Identifier of one geometry item. Unique within a request.",
    ),
]
Cells = Annotated[float, Field(description="A distance in grid cells.")]
Tolerance = Annotated[
    float, Field(gt=0, le=config.MAX_TOLERANCE, description="A distance in grid cells.")
]
Scale = Annotated[
    float,
    Field(
        ge=1,
        le=config.MAX_SCALE,
        description="Enlargement factor. 1 returns the region at map scale.",
    ),
]


def cells_text(value: float) -> str:
    """A tolerance in cells as the descriptions write it: 0.10, 0.25, 0.125."""
    two = f"{value:.2f}"
    return two if float(two) == value else repr(float(value))


class PixelPoint(Model):
    """A position on the map image, in pixels from the top-left corner."""

    x_px: float
    y_px: float


class PixelRect(Model):
    """A rectangle on the map image, in pixels. Must lie inside the image."""

    x_px: float = Field(ge=0)
    y_px: float = Field(ge=0)
    width_px: float = Field(gt=0)
    height_px: float = Field(gt=0)


class GridPoint(Model):
    """A position in grid units (cells) from the top-left of the map."""

    x: float
    y: float


class GridRect(Model):
    """A rectangle in grid units (cells)."""

    x: float
    y: float
    width: float = Field(gt=0)
    height: float = Field(gt=0)


class Grid(Model):
    """A square grid over the map. It does not need to be visible on the map."""

    cell_size_px: float = Field(gt=0, description="Side of one cell, in pixels. May be fractional.")
    origin_px: PixelPoint = Field(
        description="Pixel position of a grid intersection: the offset of the grid from the "
        "top-left corner of the map."
    )
    source: Literal["given", "detected", "estimated"] = Field(
        description="Where the cell size came from. Tools never change this."
    )
    confirmed: bool = Field(
        description="Whether the user has confirmed this grid. Tools never change this."
    )


def _require_distinct_ends(a: GridPoint, b: GridPoint) -> None:
    if a == b:
        raise ValueError(
            f"a and b must differ: both are ({a.x}, {a.y}), which is a segment of zero length"
        )


# No class docstrings are added below: a docstring would become a description in the schema.


class Wall(Model):
    id: ItemId
    a: GridPoint
    b: GridPoint

    @model_validator(mode="after")
    def _ends_differ(self) -> Self:
        _require_distinct_ends(self.a, self.b)
        return self


class Door(Model):
    id: ItemId
    a: GridPoint
    b: GridPoint
    state: Literal["open", "closed"] = "closed"

    @model_validator(mode="after")
    def _ends_differ(self) -> Self:
        _require_distinct_ends(self.a, self.b)
        return self


class Light(Model):
    id: ItemId
    position: GridPoint
    range: float = Field(gt=0, description="Reach of the light, in cells.")
    color: str = Field(default="#ffffff", pattern=r"^#[0-9a-fA-F]{6}$")
    intensity: float = Field(default=1.0, gt=0)


class GeometrySet(Model):
    """Walls, doors and lights sharing one unit and one origin."""

    unit: Literal["grid"] = "grid"
    walls: list[Wall] = []
    doors: list[Door] = []
    lights: list[Light] = []

    @model_validator(mode="after")
    def _identifiers_unique(self) -> Self:
        # Unique across all three lists. The error type is the tool error code, so the
        # adapters report it as `duplicate_id` rather than `invalid_input`.
        seen: set[str] = set()
        for item in (*self.walls, *self.doors, *self.lights):
            if item.id in seen:
                raise PydanticCustomError(
                    "duplicate_id",
                    "identifier '{id}' is used by more than one wall, door or light; "
                    "identifiers must be unique across walls, doors and lights",
                    {"id": item.id},
                )
            seen.add(item.id)
        return self


class Derivation(Model):
    """Which input items one output item came from."""

    id: ItemId
    kind: Literal["wall", "door", "light"]
    sources: list[ItemId]
    change: Literal["unchanged", "moved", "merged", "cut"]


class Removal(Model):
    id: ItemId
    kind: Literal["wall", "door", "light"]
    reason: Literal["outside_area", "zero_length", "duplicate", "merged_into"]
    into: ItemId | None = Field(default=None, description="The surviving item, when there is one.")


class Provenance(Model):
    derived: list[Derivation]
    removed: list[Removal]


class ImageResult(Model):
    """A stored image plus what is needed to relate its pixels to the map."""

    image_id: ImageId
    width_px: int
    height_px: int
    region: PixelRect = Field(description="The part of the map this image shows, in map pixels.")
    scale: float = Field(description="Image pixels per map pixel.")
