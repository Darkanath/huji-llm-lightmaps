"""Contract models for the agent toolbox (contract version 0.1.0).

Design draft. These Pydantic v2 models are the source of the JSON Schemas in
``schemas/``. During implementation they move to ``toolbox/src/toolbox/models/``
and the schemas are regenerated with ``toolbox export-contracts``; a test fails
when the committed schemas and the models disagree.

Regenerate from this draft:

    uv run --with pydantic==2.14.4 python specs/001-agent-toolbox/contracts/models.py

Conventions
- Pixels appear only at the image boundary and always carry a ``_px`` suffix.
- Geometry is in grid units ("cells"): every geometry container carries
  ``unit: "grid"``. The origin is the top-left of the map, x to the right, y down.
- Distances without a ``_px`` suffix are in cells. The one tolerance that is not a distance,
  ``angle_tolerance_deg``, is in degrees.
- ``convert_points`` exchanges bare ``[x, y]`` pairs, labelled by the ``from_unit`` and
  ``unit`` fields beside them. This is the one accepted exception to labelled points.
- Every model forbids unknown fields, so a misspelt field is an error, not ignored.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

CONTRACT_VERSION = "0.1.0"

# --------------------------------------------------------------------------- shared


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
        max_length=64,
        pattern=r"^[A-Za-z0-9_.:-]+$",
        description="Identifier of one geometry item. Unique within a request.",
    ),
]
Cells = Annotated[float, Field(description="A distance in grid cells.")]
Tolerance = Annotated[float, Field(gt=0, le=2, description="A distance in grid cells.")]
Scale = Annotated[
    float, Field(ge=1, le=8, description="Enlargement factor. 1 returns the region at map scale.")
]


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


class Wall(Model):
    id: ItemId
    a: GridPoint
    b: GridPoint


class Door(Model):
    id: ItemId
    a: GridPoint
    b: GridPoint
    state: Literal["open", "closed"] = "closed"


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


# ----------------------------------------------------------------------------- image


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


# ------------------------------------------------------------------------------ grid


class ProposeGridsInput(Model):
    image_id: ImageId
    max_proposals: int = Field(default=5, ge=1, le=10)


class GridProposal(Model):
    grid: Grid = Field(
        description="Never confirmed. Source is 'detected' when drawn grid lines were found and "
        "'estimated' when the grid was inferred from a repeating pattern such as floor tiles."
    )
    confidence: float = Field(ge=0, le=1, description="Orders the proposals. Not a threshold.")


class ProposeGridsOutput(Model):
    found: bool = Field(description="False means no grid was found. This is an answer, not an error.")
    proposals: list[GridProposal] = Field(description="Most confident first. Empty when found is false.")
    image_width_px: int
    image_height_px: int


class ConvertPointsInput(Model):
    grid: Grid
    from_unit: Literal["px", "grid"]
    points: list[tuple[float, float]] = Field(min_length=1, max_length=10000, description="[x, y] pairs.")


class ConvertPointsOutput(Model):
    unit: Literal["px", "grid"] = Field(description="The unit of the returned points.")
    points: list[tuple[float, float]]


SnapTarget = Literal["intersection", "edge", "centre"]


class SnapPointsInput(Model):
    unit: Literal["grid"] = "grid"
    points: list[GridPoint] = Field(min_length=1, max_length=10000)
    targets: list[SnapTarget] = Field(
        default=["intersection", "edge", "centre"], min_length=1, description="Permitted targets."
    )
    tolerance: Tolerance = Field(default=0.25, description="Default 0.25 of a cell.")


class SnapResult(Model):
    snapped: bool = Field(description="False means nothing was within tolerance; point is unchanged.")
    point: GridPoint
    target: SnapTarget | None
    distance: Cells = Field(description="How far the point moved, in cells. 0 when not snapped.")


class SnapPointsOutput(Model):
    unit: Literal["grid"] = "grid"
    results: list[SnapResult] = Field(description="One per input point, in input order.")


# -------------------------------------------------------------------------- geometry


class DetectSegmentsInput(Model):
    image_id: ImageId
    grid: Grid = Field(
        description="Required: candidates are returned in grid units. If no cell size is known "
        "yet, resolve one first (detect, estimate or ask the user)."
    )
    region: PixelRect | None = Field(default=None, description="Omit for the whole map.")
    min_length: Tolerance = Field(default=0.5, description="Shortest straight candidate, in cells.")
    max_candidates: int = Field(default=60, ge=1, le=500)
    max_deviation: Tolerance = Field(
        default=0.05, description="How far a chain may stray from the curve it follows, in cells."
    )


class Candidate(Model):
    id: ItemId
    a: GridPoint
    b: GridPoint
    strength: float = Field(ge=0, le=1)
    chain_id: ItemId | None = Field(default=None, description="Set when part of a curve.")
    chain_index: int | None = Field(default=None, ge=0, description="Position within the chain.")


class Chain(Model):
    id: ItemId
    strength: float = Field(ge=0, le=1)
    closed: bool = Field(description="True when the last candidate ends where the first begins.")
    candidate_ids: list[ItemId] = Field(description="Members in chain order.")


class DetectSegmentsOutput(Model):
    unit: Literal["grid"] = "grid"
    candidates: list[Candidate] = Field(description="Strongest first; chain members listed together.")
    chains: list[Chain]
    truncated: bool = Field(description="True when more candidates were found than returned.")
    total_found: int


class MergeSegmentsInput(Model):
    geometry: GeometrySet
    gap_tolerance: Tolerance = Field(default=0.10, description="Largest gap bridged, in cells.")
    offset_tolerance: Tolerance = Field(
        default=0.05, description="Largest sideways distance still treated as collinear, in cells."
    )
    angle_tolerance_deg: float = Field(
        default=2.0,
        gt=0,
        le=15,
        description="Largest difference in direction still treated as collinear, in degrees.",
    )


class GeometryOutput(Model):
    geometry: GeometrySet
    provenance: Provenance


class MergeSegmentsOutput(GeometryOutput):
    pass


class JoinEndpointsInput(Model):
    geometry: GeometrySet
    tolerance: Tolerance = Field(default=0.10, description="Default 0.10 of a cell.")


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
    areas: list[AreaGeometry] = Field(min_length=1, max_length=256)
    tolerance: Tolerance = Field(default=0.10, description="Default 0.10 of a cell.")


class CombineAreasOutput(GeometryOutput):
    pass


# ---------------------------------------------------------------------------- export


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
    path: str = Field(description="JSON Pointer to the place in the document, e.g. /portals/3/bounds.")
    code: str = Field(description="Stable machine-readable code, e.g. schema.required.")
    message: str


class ValidateUvttOutput(Model):
    valid: bool
    problems: list[Problem] = Field(description="Every problem found. Empty when valid is true.")
    grid_unconfirmed: bool | None = Field(
        description="True when the document records that it was built from an unconfirmed grid, "
        "false when it records a confirmed one, null when it carries no such record."
    )


# ---------------------------------------------------------------------------- errors


class ToolErrorBody(Model):
    """Shape of the JSON carried in the text of an MCP tool error (isError: true)."""

    code: Literal[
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
    field: str | None = Field(default=None, description="The input value at fault, as a path.")
    message: str = Field(description="What was wrong and why.")
    accepted: str | None = Field(default=None, description="What is acceptable.")
    remedy: str | None = Field(default=None, description="What to do next.")


TOOLS: dict[str, tuple[type[Model], type[Model]]] = {
    "crop_region": (CropRegionInput, CropRegionOutput),
    "overlay_grid": (OverlayGridInput, OverlayGridOutput),
    "overlay_geometry": (OverlayGeometryInput, OverlayGeometryOutput),
    "propose_grids": (ProposeGridsInput, ProposeGridsOutput),
    "convert_points": (ConvertPointsInput, ConvertPointsOutput),
    "snap_points": (SnapPointsInput, SnapPointsOutput),
    "detect_segments": (DetectSegmentsInput, DetectSegmentsOutput),
    "merge_segments": (MergeSegmentsInput, MergeSegmentsOutput),
    "join_endpoints": (JoinEndpointsInput, JoinEndpointsOutput),
    "clip_geometry": (ClipGeometryInput, ClipGeometryOutput),
    "translate_geometry": (TranslateGeometryInput, TranslateGeometryOutput),
    "combine_areas": (CombineAreasInput, CombineAreasOutput),
    "assemble_uvtt": (AssembleUvttInput, AssembleUvttOutput),
    "validate_uvtt": (ValidateUvttInput, ValidateUvttOutput),
}


def export(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)

    def write(name: str, model: type[Model]) -> None:
        schema = model.model_json_schema()
        schema["$id"] = f"toolbox/{CONTRACT_VERSION}/{name}"
        text = json.dumps(schema, indent=2, sort_keys=True) + "\n"
        (directory / f"{name}.json").write_text(text, encoding="utf-8")

    for tool, (input_model, output_model) in TOOLS.items():
        write(f"{tool}.input", input_model)
        write(f"{tool}.output", output_model)
    write("tool_error", ToolErrorBody)


if __name__ == "__main__":
    export(Path(__file__).parent / "schemas")
