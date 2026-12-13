"""A model's action as a call to the toolbox, and the toolbox's answer as the model reads it
(task T018; plan.md "Actions"; contracts/model-actions.md; tool contract 0.1.0).

Eight of the offered actions are each one call to the toolbox's tool of the same name. The
shapes the model fills in (``tracer.agent.actions``) hold no image, no grid, no pixel region,
no range of a light source and no state of a portal; this module adds them:

* the **working image** where the tool takes an image, and the **confirmed grid**
  ``{cell_size_px, origin (0, 0), source "given", confirmed true}`` where it takes a grid, on
  every call (FR-024). Both come from ``Supplied``, never from the action, so the model can
  neither name a stored file nor state a grid;
* a **region** converted from cells to pixels of the working image (a multiplication by the
  whole-pixel cell size);
* **door** where the model said portal, through ``tracer.agent.terms``, and portal again in
  everything that comes back (FR-032);
* the configured **range** of each light source drawn in a preview (FR-056).

What the model leaves out is left out of the call, so the toolbox's own defaults and bounds
apply; a value outside its bounds comes back as the toolbox's error.

The three calls the service makes itself are built here too, so that every input this service
can send is made in one module and checked against the toolbox's schemas in one test:
``propose_grids`` for the grid proposal, ``assemble_uvtt`` and ``validate_uvtt`` for the export.

``result_for`` turns an answer into what the model is given: a text and, for the three picture
actions, the identifier of the picture for the caller to read from the store. The text never
holds an identifier of a stored file. A picture's text states the range of cells it covers,
from the region the tool reported. A tool's own error becomes what was wrong and what is
accepted.
"""

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, Protocol, cast

from tracer.agent.actions import (
    ConvertPoints,
    CropRegion,
    DetectSegments,
    JoinEndpoints,
    Light,
    MergeSegments,
    OverlayGeometry,
    OverlayGrid,
    Point,
    Region,
    Segment,
    SnapPoints,
)
from tracer.agent.summaries import cells_range_text, summarise_outcome
from tracer.agent.terms import to_toolbox_terms, to_user_terms
from tracer.config import LightDefaults, PortalDefaults
from tracer.fixed import DOCUMENT_ID_PREFIX, ID_HEX_DIGITS, IMAGE_ID_PREFIX
from tracer.toolbox import ToolFailed, ToolOutcome, ToolSucceeded
from tracer.trace.committed import Point as CellPoint


class SegmentItem(Protocol):
    """A wall or a portal on the map."""

    @property
    def id(self) -> str: ...
    @property
    def a(self) -> CellPoint: ...
    @property
    def b(self) -> CellPoint: ...


class LightItem(Protocol):
    """A light source on the map."""

    @property
    def id(self) -> str: ...
    @property
    def position(self) -> CellPoint: ...


class PlacedItems(Protocol):
    """What holds the items on the map, as a toolbox call reads it: the three kinds in order,
    and whether an identifier is in use. The single agent's ``CommittedItems`` is one; so is
    the team's store (research R7 of the orchestrated trace)."""

    @property
    def walls(self) -> Sequence[SegmentItem]: ...
    @property
    def portals(self) -> Sequence[SegmentItem]: ...
    @property
    def lights(self) -> Sequence[LightItem]: ...
    def item_with_id(self, item_id: str) -> object | None:
        """The item that uses this identifier, whatever its kind, or None."""
        ...


type ToolboxAction = (
    CropRegion
    | OverlayGrid
    | OverlayGeometry
    | ConvertPoints
    | SnapPoints
    | DetectSegments
    | MergeSegments
    | JoinEndpoints
)
"""The offered actions that are calls to the toolbox."""

TOOLBOX_ACTIONS: Final[tuple[type[ToolboxAction], ...]] = (
    CropRegion,
    OverlayGrid,
    OverlayGeometry,
    ConvertPoints,
    SnapPoints,
    DetectSegments,
    MergeSegments,
    JoinEndpoints,
)
"""Their shapes, in the order they are offered."""

_IMAGE_ID: Final = re.compile(re.escape(IMAGE_ID_PREFIX) + f"[0-9a-f]{{{ID_HEX_DIGITS}}}")
_DOCUMENT_ID: Final = re.compile(re.escape(DOCUMENT_ID_PREFIX) + f"[0-9a-f]{{{ID_HEX_DIGITS}}}")

type _Json = dict[str, Any]


def _image_id(value: str) -> str:
    if _IMAGE_ID.fullmatch(value) is None:
        raise ValueError(f"not the identifier of a stored image: {value!r}")
    return value


@dataclass(frozen=True, slots=True)
class Supplied:
    """What the backend supplies to the toolbox for one confirmed grid: never the model's."""

    working_image_id: str
    """The working image in the store (data-model.md, "Confirmed grid")."""
    cell_size_px: int
    """The confirmed grid's cell, a whole number of pixels."""
    light: LightDefaults
    portal: PortalDefaults

    def __post_init__(self) -> None:
        _image_id(self.working_image_id)
        if isinstance(self.cell_size_px, bool) or self.cell_size_px < 1:
            raise ValueError(
                f"cell_size_px must be a whole number of pixels, at least 1, not "
                f"{self.cell_size_px!r}"
            )

    @property
    def grid(self) -> _Json:
        """The confirmed grid as the toolbox takes it: it starts at the corner (FR-017)."""
        return {
            "cell_size_px": self.cell_size_px,
            "origin_px": {"x_px": 0, "y_px": 0},
            "source": "given",
            "confirmed": True,
        }


@dataclass(frozen=True, slots=True)
class ToolboxCall:
    """One call to make: the tool's name and its arguments, as plain JSON."""

    tool: str
    arguments: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ActionResult:
    """A toolbox action's answer, for the model and for the feed."""

    succeeded: bool
    text: str
    """What the model reads. It holds no identifier of a stored file."""
    image_id: str | None
    """The picture to read from the store and show with the text, for the caller only."""
    summary: str
    """The feed's outcome summary (``tracer.agent.summaries``)."""


# --- the parts of a call ----------------------------------------------------------------------


def _xy(point: Point) -> _Json:
    return {"x": point.x, "y": point.y}


def _region_px(region: Region, cell: int) -> _Json:
    return {
        "x_px": region.x * cell,
        "y_px": region.y * cell,
        "width_px": region.width * cell,
        "height_px": region.height * cell,
    }


def _segments(items: Sequence[Segment]) -> list[_Json]:
    return [{"id": item.id, "a": _xy(item.a), "b": _xy(item.b)} for item in items]


def _geometry(walls: Sequence[_Json], portals: Sequence[_Json], lights: Sequence[_Json]) -> _Json:
    """The geometry in the toolbox's terms: it is written with portals and translated once."""
    return to_toolbox_terms(
        {"walls": list(walls), "portals": list(portals), "lights": list(lights)}
    )


def _given(arguments: _Json, **optional: object) -> _Json:
    """The arguments with each optional value the model gave; one left out stays left out."""
    return arguments | {name: value for name, value in optional.items() if value is not None}


def _committed_geometry(
    supplied: Supplied, committed: PlacedItems, *, for_export: bool
) -> tuple[list[_Json], list[_Json], list[_Json]]:
    """The committed items as geometry. A preview needs each light's range; the export also
    its colour and intensity, and each portal's state (FR-056)."""
    walls: list[_Json] = [
        {"id": w.id, "a": {"x": w.a[0], "y": w.a[1]}, "b": {"x": w.b[0], "y": w.b[1]}}
        for w in committed.walls
    ]
    portals: list[_Json] = [
        {"id": p.id, "a": {"x": p.a[0], "y": p.a[1]}, "b": {"x": p.b[0], "y": p.b[1]}}
        | ({"state": supplied.portal.state} if for_export else {})
        for p in committed.portals
    ]
    lights: list[_Json] = [
        {
            "id": light.id,
            "position": {"x": light.position[0], "y": light.position[1]},
            "range": supplied.light.range,
        }
        | (
            {"color": supplied.light.color, "intensity": supplied.light.intensity}
            if for_export
            else {}
        )
        for light in committed.lights
    ]
    return walls, portals, lights


# --- one builder per action -------------------------------------------------------------------


def _crop_region(action: CropRegion, supplied: Supplied, committed: PlacedItems) -> ToolboxCall:
    del committed
    arguments: _Json = {
        "image_id": supplied.working_image_id,
        "region": _region_px(action.region, supplied.cell_size_px),
    }
    return ToolboxCall(action.name, _given(arguments, scale=action.scale))


def _overlay_grid(action: OverlayGrid, supplied: Supplied, committed: PlacedItems) -> ToolboxCall:
    del committed
    arguments: _Json = {"image_id": supplied.working_image_id, "grid": supplied.grid}
    region = None if action.region is None else _region_px(action.region, supplied.cell_size_px)
    return ToolboxCall(action.name, _given(arguments, region=region, scale=action.scale))


def _clash(action: OverlayGeometry, committed: PlacedItems) -> ToolFailed | None:
    """A draft named like a committed item, when both are to be drawn."""
    drafts: tuple[tuple[str, Sequence[Segment] | Sequence[Light]], ...] = (
        ("walls", action.walls),
        ("portals", action.portals),
        ("lights", action.lights),
    )
    for field, items in drafts:
        for index, item in enumerate(items):
            if committed.item_with_id(item.id) is not None:
                return ToolFailed(
                    code="duplicate_id",
                    field=f"{field}[{index}].id",
                    message=(
                        f"The item {item.id!r} is already committed, and the committed items "
                        "are drawn too."
                    ),
                    accepted=(
                        "drafts whose identifiers differ from every committed item's, or "
                        "include_committed left out"
                    ),
                    remedy=None,
                )
    return None


def _overlay_geometry(
    action: OverlayGeometry, supplied: Supplied, committed: PlacedItems
) -> ToolboxCall | ToolFailed:
    walls, portals, lights = [], [], []
    if action.include_committed:
        clash = _clash(action, committed)
        if clash is not None:
            return clash
        walls, portals, lights = _committed_geometry(supplied, committed, for_export=False)
    walls += _segments(action.walls)
    portals += _segments(action.portals)
    lights += [
        {"id": light.id, "position": _xy(light.position), "range": supplied.light.range}
        for light in action.lights
    ]
    arguments: _Json = {
        "image_id": supplied.working_image_id,
        "grid": supplied.grid,
        "geometry": _geometry(walls, portals, lights),
    }
    region = None if action.region is None else _region_px(action.region, supplied.cell_size_px)
    return ToolboxCall(action.name, _given(arguments, region=region, scale=action.scale))


def _convert_points(
    action: ConvertPoints, supplied: Supplied, committed: PlacedItems
) -> ToolboxCall:
    del committed
    return ToolboxCall(
        action.name,
        {
            "grid": supplied.grid,
            "from_unit": action.from_unit,
            "points": [[point.x, point.y] for point in action.points],
        },
    )


def _snap_points(action: SnapPoints, supplied: Supplied, committed: PlacedItems) -> ToolboxCall:
    del supplied, committed
    arguments: _Json = {"points": [_xy(point) for point in action.points]}
    return ToolboxCall(
        action.name, _given(arguments, targets=action.targets, tolerance=action.tolerance)
    )


def _detect_segments(
    action: DetectSegments, supplied: Supplied, committed: PlacedItems
) -> ToolboxCall:
    del committed
    arguments: _Json = {
        "image_id": supplied.working_image_id,
        "grid": supplied.grid,
        "min_length": action.min_length,
    }
    region = None if action.region is None else _region_px(action.region, supplied.cell_size_px)
    return ToolboxCall(
        action.name, _given(arguments, region=region, max_candidates=action.max_candidates)
    )


def _merge_segments(
    action: MergeSegments, supplied: Supplied, committed: PlacedItems
) -> ToolboxCall:
    del supplied, committed
    arguments: _Json = {
        "geometry": _geometry(_segments(action.walls), _segments(action.portals), [])
    }
    return ToolboxCall(
        action.name,
        _given(
            arguments,
            gap_tolerance=action.gap_tolerance,
            offset_tolerance=action.offset_tolerance,
            angle_tolerance_deg=action.angle_tolerance_deg,
        ),
    )


def _join_endpoints(
    action: JoinEndpoints, supplied: Supplied, committed: PlacedItems
) -> ToolboxCall:
    del supplied, committed
    arguments: _Json = {
        "geometry": _geometry(_segments(action.walls), _segments(action.portals), [])
    }
    return ToolboxCall(action.name, _given(arguments, tolerance=action.tolerance))


type _Builder = Callable[[Any, Supplied, PlacedItems], ToolboxCall | ToolFailed]

CALLS: Final[Mapping[type, Callable[..., ToolboxCall | ToolFailed]]] = {
    CropRegion: _crop_region,
    OverlayGrid: _overlay_grid,
    OverlayGeometry: _overlay_geometry,
    ConvertPoints: _convert_points,
    SnapPoints: _snap_points,
    DetectSegments: _detect_segments,
    MergeSegments: _merge_segments,
    JoinEndpoints: _join_endpoints,
}
"""The builder of each toolbox action's call."""


def call_for(
    action: ToolboxAction, supplied: Supplied, committed: PlacedItems
) -> ToolboxCall | ToolFailed:
    """The call that carries the action out, with what the backend supplies added.

    ``ToolFailed`` instead means the action is refused here, before the toolbox is called, for
    a reason only the backend knows (a draft named like a committed item that is drawn too). It
    is answered to the model and shown in the feed exactly as a tool's own error is.
    """
    build = cast(_Builder, CALLS[type(action)])
    return build(action, supplied, committed)


# --- the three calls the service makes itself ---------------------------------------------------


def propose_grids_call(image_id: str) -> ToolboxCall:
    """Measure the grid of a stored image: the original, for the grid proposal (FR-011)."""
    return ToolboxCall("propose_grids", {"image_id": _image_id(image_id)})


def assemble_uvtt_call(supplied: Supplied, committed: PlacedItems) -> ToolboxCall:
    """Build the export from the working image, the confirmed grid and the committed items,
    with the configured properties of light sources and portals (FR-051, FR-056). It never asks
    for an export from an unconfirmed grid (FR-024)."""
    walls, portals, lights = _committed_geometry(supplied, committed, for_export=True)
    return ToolboxCall(
        "assemble_uvtt",
        {
            "image_id": supplied.working_image_id,
            "grid": supplied.grid,
            "geometry": _geometry(walls, portals, lights),
        },
    )


def validate_uvtt_call(document_id: str) -> ToolboxCall:
    """Check the document ``assemble_uvtt`` returned (FR-052)."""
    if _DOCUMENT_ID.fullmatch(document_id) is None:
        raise ValueError(f"not the identifier of a stored document: {document_id!r}")
    return ToolboxCall("validate_uvtt", {"document_id": document_id})


# --- the answer -------------------------------------------------------------------------------


def _text(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def _mapping(value: object) -> Mapping[str, object]:
    return cast(Mapping[str, object], value) if isinstance(value, Mapping) else {}


def _list(value: object) -> list[object]:
    return cast(list[object], value) if isinstance(value, list) else []


def _picture_range(output: Mapping[str, object], supplied: Supplied) -> str:
    region = _mapping(output.get("region"))
    numbers = [region.get(key) for key in ("x_px", "y_px", "width_px", "height_px")]
    x, y, width, height = (
        float(number) if isinstance(number, int | float) else 0.0 for number in numbers
    )
    return cells_range_text((x, y, width, height), supplied.cell_size_px)


def _crop_answer(output: Mapping[str, object], supplied: Supplied) -> str:
    return _picture_range(output, supplied)


def _grid_answer(output: Mapping[str, object], supplied: Supplied) -> str:
    lines = output.get("lines_drawn")
    return f"{_picture_range(output, supplied)} {lines} grid lines are drawn."


def _geometry_answer(output: Mapping[str, object], supplied: Supplied) -> str:
    legend = _mapping(output.get("legend"))
    drawn = [str(item) for item in _list(output.get("drawn_ids"))]
    items = f"Items drawn: {', '.join(drawn)}." if drawn else "No item lies inside this picture."
    return (
        f"{_picture_range(output, supplied)} Walls are drawn in {legend.get('walls')}, portals "
        f"in {legend.get('doors')}, light sources in {legend.get('lights')}. {items}"
    )


def _points_answer(output: Mapping[str, object], supplied: Supplied) -> str:
    del supplied
    points = [
        {"x": pair[0], "y": pair[1]}
        for pair in (cast(list[object], item) for item in _list(output.get("points")))
    ]
    return _text({"unit": output.get("unit"), "points": points})


def _without_unit(output: Mapping[str, object], supplied: Supplied) -> str:
    del supplied
    return _text({key: value for key, value in to_user_terms(output).items() if key != "unit"})


def _drafts_answer(output: Mapping[str, object], supplied: Supplied) -> str:
    """Merged or joined drafts: walls and portals with their identifier and ends only (the
    model cannot state a portal's state, so it is not shown one), and where each came from."""
    del supplied
    translated = to_user_terms(output)
    geometry = _mapping(translated.get("geometry"))

    def ends(kind: str) -> list[_Json]:
        return [
            {key: item[key] for key in ("id", "a", "b") if key in item}
            for item in map(_mapping, _list(geometry.get(kind)))
        ]

    return _text(
        {
            "walls": ends("walls"),
            "portals": ends("portals"),
            "provenance": translated.get("provenance"),
        }
    )


ANSWERS: Final[Mapping[type, Callable[[Mapping[str, object], Supplied], str]]] = {
    CropRegion: _crop_answer,
    OverlayGrid: _grid_answer,
    OverlayGeometry: _geometry_answer,
    ConvertPoints: _points_answer,
    SnapPoints: _without_unit,
    DetectSegments: _without_unit,
    MergeSegments: _drafts_answer,
    JoinEndpoints: _drafts_answer,
}
"""What the model reads of each toolbox action's output."""

_PICTURE_ACTIONS: Final = (CropRegion, OverlayGrid, OverlayGeometry)


def result_for(action: ToolboxAction, outcome: ToolOutcome, supplied: Supplied) -> ActionResult:
    """The answer to a toolbox action as the model reads it and as the feed summarises it.

    ``outcome`` is the toolbox's, or the ``ToolFailed`` that ``call_for`` returned.
    """
    if isinstance(outcome, ToolFailed):
        said = summarise_outcome(
            action.name, False, {"message": outcome.message, "accepted": outcome.accepted}
        )
        return ActionResult(succeeded=False, text=said, image_id=None, summary=said)
    assert isinstance(outcome, ToolSucceeded)
    output = outcome.output
    image_id = output.get("image_id") if isinstance(action, _PICTURE_ACTIONS) else None
    return ActionResult(
        succeeded=True,
        text=ANSWERS[type(action)](output, supplied),
        image_id=_image_id(image_id) if isinstance(image_id, str) else None,
        summary=summarise_outcome(action.name, True, output),
    )
