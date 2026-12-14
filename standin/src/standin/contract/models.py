"""The workspace contract's models. Generated, do not edit.

Written by ``standin contract`` from ``api.schema.json`` and ``events.schema.json`` in
``contracts/workspace/v1/schemas``.
To change it, change the schema files and run the command again.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, RootModel


class Theme(RootModel[Literal["dark", "light"]]):
    root: Annotated[Literal["dark", "light"], Field(title="Theme")]


class Extension(RootModel[str]):
    root: Annotated[str, Field(pattern="^\\.[a-z0-9]+$")]


class ImageFormat(BaseModel):
    """One accepted image format. The screen shows the label and builds the file picker's filter from the media type and the extensions."""

    id: Annotated[str, Field(min_length=1)]
    label: Annotated[str, Field(min_length=1)]
    """Name shown to the user, such as PNG."""
    media_type: Annotated[str, Field(min_length=1)]
    extensions: Annotated[list[Extension], Field(min_length=1)]


class Model(BaseModel):
    id: Annotated[str, Field(min_length=1)]
    """Sent back when a trace is started."""
    name: Annotated[str, Field(min_length=1)]
    """Shown to the user."""
    description: Annotated[str | None, Field(min_length=1)] = None
    """Optional. A few words about the model, shown at the right of its row when present."""


class Provider(BaseModel):
    id: Annotated[str, Field(min_length=1)]
    name: Annotated[str, Field(min_length=1)]
    key_present: bool
    """Whether the backend holds an API key for this provider. The key itself never appears in the contract (CR-008)."""
    models: list[Model]


class Settings(BaseModel):
    """Everything the screen needs before it can show anything. Fetched once at startup."""

    contract_version: Annotated[str, Field(pattern="^[0-9]+\\.[0-9]+\\.[0-9]+$")]
    """The version of this contract the backend implements."""
    simulated: bool
    """True for a backend whose traces and export are not real. The screen then shows its Simulated marker."""
    accepted_formats: Annotated[list[ImageFormat], Field(min_length=1)]
    max_image_dimension_px: Annotated[int, Field(ge=1)]
    """Largest accepted longer side of an image, inclusive."""
    max_file_size_bytes: Annotated[int, Field(ge=1)]
    """Largest accepted file, inclusive. The screen shows it in megabytes of 1,048,576 bytes."""
    max_columns: Annotated[int, Field(ge=1)]
    suggestion_count: Annotated[int, Field(ge=0)]
    """How many exact-fit suggestions the Grid step offers at most."""
    max_zoom_percent: Annotated[int, Field(ge=100)]
    """Largest zoom, where 100 shows one image pixel on one screen pixel."""
    default_theme: Theme
    default_show_tool_calls: bool
    offers_segmentation: bool | None = None
    """The backend can cut a map into tiles. The screen shows the "Segment the map" switch only when this is true. When absent: false."""
    providers: list[Provider]
    """In the order to show them."""


class Limit(BaseModel):
    """The configured limit a refusal is about. The name is the name of the same value in Settings, so the screen formats both the same way."""

    name: str
    """Known names: max_file_size_bytes, max_image_dimension_px, max_columns, accepted_formats."""
    value: float | list[str]
    """The configured value: a number, or for accepted_formats the list of format labels."""


class Problem(BaseModel):
    """The body of every refusal and rejection (FR-074). The screen tells refusals apart by kind and writes its own text for the kinds it knows; message is the fallback for a kind it does not know."""

    kind: Annotated[str, Field(min_length=1)]
    """Known kinds, by request. Submit a map: format_not_accepted, file_too_large, dimension_too_large, not_an_image. Confirm a grid: columns_out_of_range, cell_too_small, no_complete_row, crop_too_large, crop_consent_required, trace_running. Start a trace: grid_not_confirmed, model_unknown, provider_key_missing, trace_running, screen_too_old. Stream: stream_already_opened. Export: nothing_to_export, trace_running, export_unavailable. Any request: map_not_found, trace_not_found, invalid_request, internal_error."""
    message: Annotated[str, Field(min_length=1)]
    """Plain-language reason."""
    limit: Limit | None = None
    nearest_columns: Annotated[int | None, Field(ge=1)] = None
    """With crop_too_large: the nearest usable number of columns, the smaller when two are equally near (FR-024). Absent when no number of columns is usable."""


class MapDetails(BaseModel):
    map_id: Annotated[str, Field(min_length=1)]
    file_name: Annotated[str, Field(min_length=1)]
    width_px: Annotated[int, Field(ge=1)]
    """Width of the original image."""
    height_px: Annotated[int, Field(ge=1)]
    """Height of the original image."""
    format: str
    """The id of the accepted format the content was recognised as."""


class GridProposalAvailable(BaseModel):
    available: Literal[True]
    source: Literal["detected", "estimated"]
    """detected: from visible grid lines. estimated: the image shows no grid."""
    columns: Annotated[int, Field(ge=1)]


class GridProposalUnavailable(BaseModel):
    available: Literal[False]
    reason: Annotated[str, Field(min_length=1)]
    """Plain-language reason."""


class GridConfirmation(BaseModel):
    columns: int
    crop_consent: bool
    """The user's explicit consent to the crop this number of columns needs. Ignored when no crop is needed."""


class ConfirmedGrid(BaseModel):
    """The backend's final answer for a confirmed grid, calculated by the grid rule from the original image (CR-002)."""

    columns: Annotated[int, Field(ge=1)]
    rows: Annotated[int, Field(ge=1)]
    cell_size_px: Annotated[int, Field(ge=1)]
    crop_right_px: Annotated[int, Field(ge=0)]
    crop_bottom_px: Annotated[int, Field(ge=0)]
    working_width_px: Annotated[int, Field(ge=1)]
    """columns times cell_size_px."""
    working_height_px: Annotated[int, Field(ge=1)]
    """rows times cell_size_px."""
    working_image_url: str | None
    """Where the cropped image can be fetched. Null when the grid needed no crop: the working image is then the original."""


class TraceStart(BaseModel):
    map_id: Annotated[str, Field(min_length=1)]
    model_id: Annotated[str, Field(min_length=1)]
    segment: bool | None = None
    """The user's choice of the "Segment the map" switch. A backend that does not offer segmentation ignores it. When absent: false."""
    changeable_geometry: bool | None = None
    """The screen states that it applies items_changed, items_removed, wall_opened and items_accepted. A backend that may send them refuses a start without it, with screen_too_old (CR-014). When absent: false."""


class TraceStarted(BaseModel):
    trace_id: Annotated[str, Field(min_length=1)]
    events_url: Annotated[str, Field(min_length=1)]
    """The address of this trace's event stream."""


class CancelAccepted(BaseModel):
    """The cancel request was received. The trace's end is reported on its stream, by whichever ending event the backend sends (CR-003)."""

    trace_id: Annotated[str, Field(min_length=1)]


class Point(BaseModel):
    """A position in grid cells of the confirmed grid, measured from the top-left corner of the working image. May be fractional (CR-001)."""

    x: float
    y: float


class Counts(BaseModel):
    """How many items the trace has placed."""

    walls: Annotated[int, Field(ge=0)]
    """Wall segments."""
    portals: Annotated[int, Field(ge=0)]
    lights: Annotated[int, Field(ge=0)]
    """Light sources."""


class Money(BaseModel):
    """An amount with a currency. The contract does not say how it is calculated (CR-006)."""

    amount: Annotated[float, Field(ge=0.0)]
    currency: Annotated[str, Field(pattern="^[A-Z]{3}$")]
    """ISO 4217 code, such as USD."""


class ModelRef(BaseModel):
    id: str
    name: str


class PhaseStarted(BaseModel):
    type: Literal["phase_started"]
    trace_id: str
    seq: Annotated[int, Field(ge=1)]
    name: str
    """Shown as received; the screen holds no phase names (FR-042)."""
    position: Annotated[int, Field(ge=1)]
    total: Annotated[int, Field(ge=1)]


class Reasoning(BaseModel):
    type: Literal["reasoning"]
    trace_id: str
    seq: Annotated[int, Field(ge=1)]
    text: str


class ToolCall(BaseModel):
    """One finished tool call with its outcome."""

    type: Literal["tool_call"]
    trace_id: str
    seq: Annotated[int, Field(ge=1)]
    tool: str
    request_summary: str
    outcome: Literal["succeeded", "failed"]
    outcome_summary: str


class WallPlaced(BaseModel):
    type: Literal["wall_placed"]
    trace_id: str
    seq: Annotated[int, Field(ge=1)]
    id: str
    a: Point
    b: Point
    state: Literal["provisional", "accepted"] | None = None
    """When absent: accepted (CR-011)."""


class PortalPlaced(BaseModel):
    type: Literal["portal_placed"]
    trace_id: str
    seq: Annotated[int, Field(ge=1)]
    id: str
    a: Point
    b: Point
    state: Literal["provisional", "accepted"] | None = None
    """When absent: accepted (CR-011)."""


class LightPlaced(BaseModel):
    """A light source. The contract carries its position only; range is decided by the backend at export."""

    type: Literal["light_placed"]
    trace_id: str
    seq: Annotated[int, Field(ge=1)]
    id: str
    position: Point
    state: Literal["provisional", "accepted"] | None = None
    """When absent: accepted (CR-011)."""


class Completed(BaseModel):
    """Ending event: the trace finished."""

    type: Literal["completed"]
    trace_id: str
    seq: Annotated[int, Field(ge=1)]
    counts: Counts
    elapsed_seconds: Annotated[float, Field(ge=0.0)]
    cost: Money
    model: ModelRef


class Failed(BaseModel):
    """Ending event: the trace failed. What was placed before is kept."""

    type: Literal["failed"]
    trace_id: str
    seq: Annotated[int, Field(ge=1)]
    reason_kind: str
    """Known kinds: provider_error, provider_unavailable, invalid_model_output, internal_error. Not a closed list: the screen shows reason for any kind."""
    reason: str
    """Plain-language reason."""
    counts: Counts
    elapsed_seconds: Annotated[float | None, Field(ge=0.0)] = None
    cost: Money | None = None


class Capped(BaseModel):
    """Ending event: the trace was stopped at the budget cap."""

    type: Literal["capped"]
    trace_id: str
    seq: Annotated[int, Field(ge=1)]
    reason: str
    """Plain-language reason."""
    counts: Counts
    elapsed_seconds: Annotated[float, Field(ge=0.0)]
    cost: Money


class Cancelled(BaseModel):
    """Ending event: the trace was cancelled by request."""

    type: Literal["cancelled"]
    trace_id: str
    seq: Annotated[int, Field(ge=1)]
    counts: Counts
    elapsed_seconds: Annotated[float | None, Field(ge=0.0)] = None
    cost: Money | None = None


class PlacedPiece(BaseModel):
    """A wall or portal that arrives with wall_opened."""

    id: str
    a: Point
    b: Point
    state: Literal["provisional", "accepted"]
    """When absent: accepted (CR-011)."""


class ChangedSegment(BaseModel):
    """A wall or portal at a new position."""

    id: str
    a: Point
    b: Point


class ChangedLight(BaseModel):
    """A light source at a new position."""

    id: str
    position: Point


class ItemsChanged(BaseModel):
    """Each named item is redrawn at the given position. Kind, identifier and state are unchanged. Does not end the trace."""

    type: Literal["items_changed"]
    trace_id: str
    seq: Annotated[int, Field(ge=1)]
    items: Annotated[list[ChangedSegment | ChangedLight], Field(min_length=1)]
    by: str
    """Text written by the backend and shown as received."""
    reason: str
    """The deciding model's own short sentence, shortened by the backend."""


class ItemsRemoved(BaseModel):
    """Each named item leaves the map. Does not end the trace."""

    type: Literal["items_removed"]
    trace_id: str
    seq: Annotated[int, Field(ge=1)]
    ids: Annotated[list[str], Field(min_length=1)]
    by: str
    """Text written by the backend and shown as received."""
    reason: str
    """The deciding model's own short sentence, shortened by the backend."""


class WallOpened(BaseModel):
    """The wall leaves the map; the pieces arrive as walls and the portal as a portal, all in the same step. Does not end the trace."""

    type: Literal["wall_opened"]
    trace_id: str
    seq: Annotated[int, Field(ge=1)]
    wall_id: str
    pieces: Annotated[list[PlacedPiece], Field(max_length=2)]
    portal: PlacedPiece
    by: str
    """Text written by the backend and shown as received."""
    reason: str
    """The deciding model's own short sentence, shortened by the backend."""


class ItemsAccepted(BaseModel):
    """Each named item becomes accepted. Does not end the trace."""

    type: Literal["items_accepted"]
    trace_id: str
    seq: Annotated[int, Field(ge=1)]
    ids: Annotated[list[str], Field(min_length=1)]


class TraceEvent(
    RootModel[
        PhaseStarted
        | Reasoning
        | ToolCall
        | WallPlaced
        | PortalPlaced
        | LightPlaced
        | ItemsChanged
        | ItemsRemoved
        | WallOpened
        | ItemsAccepted
        | Completed
        | Failed
        | Capped
        | Cancelled
    ]
):
    root: Annotated[
        PhaseStarted
        | Reasoning
        | ToolCall
        | WallPlaced
        | PortalPlaced
        | LightPlaced
        | ItemsChanged
        | ItemsRemoved
        | WallOpened
        | ItemsAccepted
        | Completed
        | Failed
        | Capped
        | Cancelled,
        Field(discriminator="type", title="TraceEvent"),
    ]
    """One event of a trace's stream, contract version 1. On the wire each event is one server-sent event: `event:` holds the type, `id:` holds seq, `data:` holds this object as JSON. Objects accept unknown properties (CR-007). The schema uses no keyword that needs a helper at run time (no string lengths, no formats), so the screen's validator can be generated from it as plain code."""


class GridProposal(RootModel[GridProposalAvailable | GridProposalUnavailable]):
    root: Annotated[GridProposalAvailable | GridProposalUnavailable, Field(title="GridProposal")]
    """A suggested grid, or the statement that none is available. A proposal is never a confirmed grid (FR-030)."""
