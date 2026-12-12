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

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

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


def offered_tools() -> tuple[ToolDefinition, ...]:
    """The thirteen tool definitions, in the order of ``OFFERED_ACTIONS``."""
    return tuple(
        ToolDefinition(name, shape.description, _schema(shape))
        for name, shape in OFFERED_ACTIONS.items()
    )


# --- the check of an answer -------------------------------------------------------------------


@dataclass(frozen=True)
class ToolRequest:
    """One tool request of the model's answer: its call identifier, name and parsed arguments."""

    id: str
    name: str
    arguments: Mapping[str, Any]  # parsed JSON from the provider: any shape until checked


@dataclass(frozen=True)
class RequestedAction:
    """A checked action and the call identifier its result must answer."""

    id: str
    action: Action


@dataclass(frozen=True)
class Usable:
    """An answer that may be acted on: ``actions`` to carry out, ``beyond`` the limit to refuse."""

    actions: tuple[RequestedAction, ...]
    beyond: tuple[RequestedAction, ...]


@dataclass(frozen=True)
class Reason:
    """What was wrong with one request. ``position`` counts from 1; 0 means the answer itself."""

    position: int
    id: str
    problem: str


@dataclass(frozen=True)
class Unusable:
    """An answer of which no part is acted on, with a reason for each request at fault."""

    reasons: tuple[Reason, ...]


def _problems(error: ValidationError) -> str:
    """What a failed check found, by place and kind. The model's own values are not repeated."""
    found: list[str] = []
    for item in error.errors():
        place = ".".join(str(part) for part in item["loc"] if part != "name") or "arguments"
        kind = item["type"]
        if kind == "missing":
            found.append(f"{place}: is required")
        elif kind == "extra_forbidden":
            found.append(f"{place}: is not allowed here")
        else:
            found.append(f"{place}: {item['msg']}")
    return "; ".join(found)


def _check(request: ToolRequest, position: int) -> RequestedAction | Reason:
    shape = OFFERED_ACTIONS.get(request.name)
    if shape is None:
        return Reason(
            position,
            request.id,
            "the action is not offered; the offered actions are " + ", ".join(OFFERED_ACTIONS),
        )
    if not isinstance(request.arguments, Mapping):  # pyright: ignore[reportUnnecessaryIsInstance]
        return Reason(position, request.id, f"{request.name}: the arguments must be an object")
    if "name" in request.arguments:
        return Reason(position, request.id, f"{request.name}: name: is not allowed here")
    try:
        action = shape.model_validate({**request.arguments, "name": request.name})
    except ValidationError as error:
        return Reason(position, request.id, f"{request.name}: {_problems(error)}")
    return RequestedAction(request.id, action)  # type: ignore[arg-type]  # the shape is one of Action


def parse_answer(
    tool_requests: Sequence[ToolRequest], max_actions_per_step: int
) -> Usable | Unusable:
    """Check every request of an answer; act on none of it unless every request is sound.

    An answer is usable when it has at least one request, every request names an offered action
    and every argument set fits that action's shape. More requests than ``max_actions_per_step``
    is not unusable: the first ``max_actions_per_step`` are to be carried out and the rest are
    reported in ``beyond`` (each is still checked).
    """
    if max_actions_per_step < 1:
        raise ValueError("max_actions_per_step must be at least 1")
    if not tool_requests:
        return Unusable((Reason(0, "", "the answer holds no action: ask for at least one"),))
    checked = [_check(request, i) for i, request in enumerate(tool_requests, start=1)]
    reasons = tuple(item for item in checked if isinstance(item, Reason))
    if reasons:
        return Unusable(reasons)
    actions = tuple(item for item in checked if isinstance(item, RequestedAction))
    return Usable(actions[:max_actions_per_step], actions[max_actions_per_step:])
