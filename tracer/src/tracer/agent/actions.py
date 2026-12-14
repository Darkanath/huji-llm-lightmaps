"""The actions the model may ask for, and the check of its answer (task T015).

Defined by contracts/model-actions.md and data-model.md section 5 ("An answer is usable"); the
check is FR-025. Every shape is strict (no coercion, no extra field) and carries a required
``note``. Every position, length and region is in grid cells; the model can state neither the
grid, nor an image, nor a stored file's identifier, nor a light's range, nor a portal's state:
those fields do not exist, and an extra field is refused.

The shapes are what the model sees. The code that carries an action out translates it for the
toolbox (``tracer.agent.terms``) and adds what the backend supplies.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Annotated, Any, ClassVar, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from tracer.agent import answer
from tracer.agent.answer import Reason as Reason
from tracer.agent.answer import RequestedAction as RequestedAction
from tracer.agent.answer import ToolRequest as ToolRequest
from tracer.agent.answer import Unusable as Unusable
from tracer.agent.answer import Usable as Usable
from tracer.fixed import ITEM_ID_PATTERN

NOT_OFFERED_TOOLS: Final[tuple[str, ...]] = (
    "propose_grids",
    "clip_geometry",
    "translate_geometry",
    "combine_areas",
    "assemble_uvtt",
    "validate_uvtt",
)
"""The toolbox's tools the model is never offered (FR-023): the backend uses them itself."""

# --- parts ----------------------------------------------------------------------------------

Cells = Annotated[float, Field(strict=True, allow_inf_nan=False)]
PositiveCells = Annotated[float, Field(strict=True, allow_inf_nan=False, gt=0)]
NonNegativeCells = Annotated[float, Field(strict=True, allow_inf_nan=False, ge=0)]
Count = Annotated[int, Field(strict=True, ge=1)]
ItemId = Annotated[
    str,
    StringConstraints(pattern=f"^{ITEM_ID_PATTERN.pattern}$"),
    Field(description="Your own name for the item: 1 to 64 letters, digits, _ . : or -"),
]
Note = Annotated[
    str,
    StringConstraints(pattern=r"\S"),
    Field(description="One short sentence saying what you are doing and why."),
]


class _Shape(BaseModel):
    """What every shape shares: strict, no extra field, never changed."""

    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)


class Point(_Shape):
    """A position in grid cells from the top-left corner of the map, x right and y down."""

    x: Cells
    y: Cells


class Region(_Shape):
    """A rectangle in grid cells: top-left corner, then width and height."""

    x: NonNegativeCells
    y: NonNegativeCells
    width: PositiveCells
    height: PositiveCells


class Segment(_Shape):
    """A wall or a portal: an identifier and its two ends."""

    id: ItemId
    a: Point
    b: Point


class Light(_Shape):
    """A light source: an identifier and its position."""

    id: ItemId
    position: Point


class _Action(_Shape):
    """What every action shares: the required note. Each adds its ``name`` and own fields."""

    note: Note
    description: ClassVar[str]


Shape = _Shape
ActionShape = _Action
"""The base of every part and of every action's shape, for the shapes of the team
(``tracer.team.actions``)."""


# --- toolbox actions -------------------------------------------------------------------------


class CropRegion(_Action):
    name: Literal["crop_region"] = "crop_region"
    description = (
        "Show an enlarged part of the map as a picture. Give the region in grid cells. The "
        "answer states which columns and rows the picture covers."
    )
    region: Region
    scale: PositiveCells | None = Field(default=None, description="How much to enlarge it.")


class OverlayGrid(_Action):
    name: Literal["overlay_grid"] = "overlay_grid"
    description = (
        "Show the map with the confirmed grid drawn over it, as a picture. Leave the region "
        "out for the whole map. The answer states which columns and rows the picture covers."
    )
    region: Region | None = None
    scale: PositiveCells | None = Field(default=None, description="How much to enlarge it.")


class OverlayGeometry(_Action):
    name: Literal["overlay_geometry"] = "overlay_geometry"
    description = (
        "Show the map with walls, portals and light sources drawn and labelled, as a picture, "
        "to check your drafts. With include_committed the items you have committed are drawn "
        "too. The answer states which columns and rows the picture covers."
    )
    walls: list[Segment] = Field(default_factory=list[Segment])
    portals: list[Segment] = Field(default_factory=list[Segment])
    lights: list[Light] = Field(default_factory=list[Light])
    include_committed: bool = Field(default=False, description="Draw the committed items too.")
    region: Region | None = None
    scale: PositiveCells | None = Field(default=None, description="How much to enlarge it.")


class ConvertPoints(_Action):
    name: Literal["convert_points"] = "convert_points"
    description = (
        "Convert points between pixels and grid cells, for reading a position off a closer "
        "view. Everything else you say is already in grid cells."
    )
    points: list[Point] = Field(min_length=1)
    from_unit: Literal["px", "grid"] = Field(description="The unit the points are in now.")


class SnapPoints(_Action):
    name: Literal["snap_points"] = "snap_points"
    description = (
        "Move each point to the nearest grid intersection, cell edge or cell centre within the "
        "tolerance, in cells. The answer says where each went, what it snapped to and how far "
        "it moved."
    )
    points: list[Point] = Field(min_length=1)
    targets: list[Literal["intersection", "edge", "centre"]] | None = Field(
        default=None, min_length=1, description="Which features to snap to."
    )
    tolerance: PositiveCells | None = Field(default=None, description="Largest move, in cells.")


class DetectSegments(_Action):
    name: Literal["detect_segments"] = "detect_segments"
    description = (
        "Find candidate line segments and chains in the map, strongest first. These are hints "
        "only: nothing is a wall or a portal until you commit it."
    )
    region: Region | None = None
    min_length: PositiveCells = Field(description="Shortest candidate, in cells.")
    max_candidates: Count | None = Field(default=None, description="Most candidates to return.")


class MergeSegments(_Action):
    name: Literal["merge_segments"] = "merge_segments"
    description = (
        "Merge draft walls and portals that lie along one line into longer ones. The answer "
        "gives the merged items and which inputs each came from. Nothing is committed."
    )
    walls: list[Segment] = Field(default_factory=list[Segment])
    portals: list[Segment] = Field(default_factory=list[Segment])
    gap_tolerance: PositiveCells | None = Field(default=None, description="Largest gap, in cells.")
    offset_tolerance: PositiveCells | None = Field(
        default=None, description="Largest sideways distance, in cells."
    )
    angle_tolerance_deg: PositiveCells | None = Field(
        default=None, description="Largest difference of direction, in degrees."
    )


class JoinEndpoints(_Action):
    name: Literal["join_endpoints"] = "join_endpoints"
    description = (
        "Move the ends of draft walls and portals that lie close together onto one point. The "
        "answer gives the adjusted items, which moved and which were removed. Nothing is "
        "committed."
    )
    walls: list[Segment] = Field(default_factory=list[Segment])
    portals: list[Segment] = Field(default_factory=list[Segment])
    tolerance: PositiveCells | None = Field(default=None, description="Largest move, in cells.")


# --- the backend's own actions ----------------------------------------------------------------


class CommitWalls(_Action):
    name: Literal["commit_walls"] = "commit_walls"
    description = (
        "Commit walls to the map. A commit is final: an item can never be changed or "
        "withdrawn, so snap, merge and join first. The whole list is accepted or refused."
    )
    walls: list[Segment]


class CommitPortals(_Action):
    name: Literal["commit_portals"] = "commit_portals"
    description = (
        "Commit portals (openings in walls that can be passed) to the map. A commit is final: "
        "an item can never be changed or withdrawn. The whole list is accepted or refused."
    )
    portals: list[Segment]


class CommitLights(_Action):
    name: Literal["commit_lights"] = "commit_lights"
    description = (
        "Commit light sources to the map. A commit is final: an item can never be changed or "
        "withdrawn. The whole list is accepted or refused."
    )
    lights: list[Light]


class EndPhase(_Action):
    name: Literal["end_phase"] = "end_phase"
    description = "Say this phase is done and move on to the next one."


class Finish(_Action):
    name: Literal["finish"] = "finish"
    description = (
        "Say the whole map is done. The trace ends as completed; actions after this one in the "
        "same step are not carried out."
    )


Action = Annotated[
    CropRegion
    | OverlayGrid
    | OverlayGeometry
    | ConvertPoints
    | SnapPoints
    | DetectSegments
    | MergeSegments
    | JoinEndpoints
    | CommitWalls
    | CommitPortals
    | CommitLights
    | EndPhase
    | Finish,
    Field(discriminator="name"),
]
"""Every action the model may ask for, told apart by its ``name``."""

OFFERED_ACTIONS: Final[Mapping[str, type[_Action]]] = {
    "crop_region": CropRegion,
    "overlay_grid": OverlayGrid,
    "overlay_geometry": OverlayGeometry,
    "convert_points": ConvertPoints,
    "snap_points": SnapPoints,
    "detect_segments": DetectSegments,
    "merge_segments": MergeSegments,
    "join_endpoints": JoinEndpoints,
    "commit_walls": CommitWalls,
    "commit_portals": CommitPortals,
    "commit_lights": CommitLights,
    "end_phase": EndPhase,
    "finish": Finish,
}
"""The offered actions, by name, in the order they are listed to the model."""


# --- the tool definitions ---------------------------------------------------------------------


@dataclass(frozen=True)
class ToolDefinition:
    """One action as given to a provider: its name, what it does, the JSON Schema of its input."""

    name: str
    description: str
    schema: dict[str, Any]  # JSON Schema: a document of any shape


def _schema(shape: type[_Action]) -> dict[str, Any]:
    """The shape's JSON Schema as the model sees it: without ``name``, the tool's own name."""
    schema: dict[str, Any] = shape.model_json_schema()
    schema.pop("description", None)
    schema["properties"].pop("name")
    schema["required"] = [field for field in schema.get("required", []) if field != "name"]
    return schema


def tool_definitions(offered: Mapping[str, type[_Action]]) -> tuple[ToolDefinition, ...]:
    """The tool definition of each offered action, in the order given."""
    return tuple(
        ToolDefinition(name, shape.description, _schema(shape)) for name, shape in offered.items()
    )


def offered_tools() -> tuple[ToolDefinition, ...]:
    """The thirteen tool definitions, in the order of ``OFFERED_ACTIONS``."""
    return tool_definitions(OFFERED_ACTIONS)


# --- the check of an answer -------------------------------------------------------------------


def parse_answer(
    tool_requests: Sequence[ToolRequest], max_actions_per_step: int
) -> Usable[Action] | Unusable:
    """Check every request of an answer against the single agent's actions; act on none of it
    unless every request is sound. The check itself is ``tracer.agent.answer.parse_answer``."""
    return answer.parse_answer(tool_requests, max_actions_per_step, OFFERED_ACTIONS)
