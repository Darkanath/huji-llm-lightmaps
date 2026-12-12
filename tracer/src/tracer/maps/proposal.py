"""The grid proposal: the toolbox's measurement of the original image, as a number of columns
(task T021; FR-011 to FR-014, FR-083; data-model.md "Grid measurement").

``measure_grid`` asks the toolbox once and keeps its first proposal, which the toolbox orders
first. ``proposal_for`` turns a measurement into what the screen is told: "Detected" or
"Estimated" with the usable number of columns whose cell size is nearest the measured one, or
"not available" with a reason. No model is called and nothing costs anything (FR-013). A
proposal is never a confirmed grid (FR-014): nothing here touches the session's grid.

The measurement is also kept for the trace record: where the measured grid starts, and
whether that is the corner the confirmed grid always starts at (FR-017). The confidence is
recorded only; nothing branches on it.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, cast

from tracer.agent.toolbox_actions import propose_grids_call
from tracer.maps.grid import GridRefusal, confirm_grid
from tracer.toolbox import Toolbox, ToolboxError, ToolFailed

type Source = Literal["detected", "estimated"]

NOT_FOUND = "No grid could be found on this map."
UNAVAILABLE = "The grid could not be measured just now."
NOTHING_FITS = "No number of columns fits this map."


@dataclass(frozen=True, slots=True)
class GridMeasurement:
    """What the toolbox measured on the original image. Only ``status`` when nothing was."""

    status: Literal["found", "not_found", "unavailable"]
    source: Source | None = None
    cell_size_px: float | None = None
    """As measured; may be fractional."""
    origin_px: tuple[float, float] | None = None
    """A grid intersection, x then y, as measured."""
    offset_px: tuple[float, float] | None = None
    """The origin modulo the cell size, taken to the nearer side: from minus half a cell
    (exclusive) to half a cell (inclusive)."""
    offset_from_corner: bool | None = None
    """True when either offset, in cells, is above the toolbox's snap tolerance."""
    confidence: float | None = None


@dataclass(frozen=True, slots=True)
class Proposal:
    """What the screen is told: columns with their source, or the reason there are none."""

    columns: int | None
    source: Source | None
    reason: str | None


def _number(value: object) -> float | None:
    """A finite number, or None. True and false are not numbers."""
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return float(value)


def _nearer_side(origin: float, cell: float) -> float:
    offset = origin % cell
    return offset - cell if offset > cell / 2 else offset


def _read(output: Mapping[str, object], snap_tolerance_cells: float) -> GridMeasurement:
    found = output.get("found")
    if found is False:
        return GridMeasurement("not_found")
    proposals = output.get("proposals")
    if found is not True or not isinstance(proposals, list) or not proposals:
        return GridMeasurement("unavailable")
    first = cast(object, proposals[0])
    if not isinstance(first, dict):
        return GridMeasurement("unavailable")
    first = cast(dict[str, object], first)
    grid = first.get("grid")
    if not isinstance(grid, dict):
        return GridMeasurement("unavailable")
    grid = cast(dict[str, object], grid)
    origin = grid.get("origin_px")
    origin = cast(dict[str, object], origin) if isinstance(origin, dict) else {}
    cell = _number(grid.get("cell_size_px"))
    x, y = _number(origin.get("x_px")), _number(origin.get("y_px"))
    confidence = _number(first.get("confidence"))
    source = grid.get("source")
    if cell is None or cell <= 0 or x is None or y is None or confidence is None:
        return GridMeasurement("unavailable")
    if source not in ("detected", "estimated"):
        return GridMeasurement("unavailable")
    offset = (_nearer_side(x, cell), _nearer_side(y, cell))
    return GridMeasurement(
        status="found",
        source=source,
        cell_size_px=cell,
        origin_px=(x, y),
        offset_px=offset,
        offset_from_corner=any(abs(part) / cell > snap_tolerance_cells for part in offset),
        confidence=confidence,
    )


async def measure_grid(
    toolbox: Toolbox, image_id: str, snap_tolerance_cells: float
) -> GridMeasurement:
    """The toolbox's first measurement of the stored image ``image_id``, the original.

    A toolbox that cannot be reached, does not answer in time, answers with its own error or
    answers what its contract does not describe gives ``unavailable``: a proposal is a help,
    and its absence stops nothing.
    """
    call = propose_grids_call(image_id)
    try:
        outcome = await toolbox.call(call.tool, call.arguments)
    except ToolboxError:
        return GridMeasurement("unavailable")
    if isinstance(outcome, ToolFailed):
        return GridMeasurement("unavailable")
    return _read(outcome.output, snap_tolerance_cells)


def proposed_columns(
    cell_size_px: float, width_px: int, height_px: int, max_columns: int
) -> int | None:
    """The number of columns, among those the grid rule accepts for this image, whose cell
    size is nearest ``cell_size_px`` (FR-012). Of two equally near, the smaller number.
    ``None`` when the rule accepts none."""
    best: tuple[float, int] | None = None
    for columns in range(1, max_columns + 1):
        try:
            grid = confirm_grid(width_px, height_px, columns, max_columns, crop_consent=True)
        except GridRefusal:
            continue
        distance = abs(grid.cell_size_px - cell_size_px)
        if best is None or distance < best[0]:
            best = (distance, columns)
    return None if best is None else best[1]


def proposal_for(
    measurement: GridMeasurement, width_px: int, height_px: int, max_columns: int
) -> Proposal:
    """What to propose for an image of this size from this measurement."""
    if measurement.status == "not_found":
        return Proposal(None, None, NOT_FOUND)
    if measurement.cell_size_px is None or measurement.source is None:
        return Proposal(None, None, UNAVAILABLE)
    columns = proposed_columns(measurement.cell_size_px, width_px, height_px, max_columns)
    if columns is None:
        return Proposal(None, None, NOTHING_FITS)
    return Proposal(columns, measurement.source, None)
