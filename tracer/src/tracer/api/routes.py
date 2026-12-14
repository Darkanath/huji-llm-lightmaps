"""The requests of the workspace contract (tasks T020, T021, T024, T025).

Each group of routes is added by one function. A route refuses by raising ``Refused``; the
application turns it into the contract's ``Problem`` (``tracer.api.app``). Work that decodes or
writes an image runs in a thread, so that a large map never holds up a trace's stream.
"""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from http import HTTPStatus
from typing import Annotated
from uuid import uuid4

from fastapi import FastAPI, Query, Request
from fastapi.responses import Response
from PIL import Image
from pydantic import ConfigDict

from tracer.adapters.base import ModelAdapter
from tracer.agent.toolbox_actions import Supplied
from tracer.api.problems import problem
from tracer.api.stream import EventStream, sse_lines
from tracer.clock import Clock
from tracer.config import ModelSettings, Settings
from tracer.contract.models import (
    CancelAccepted,
    ConfirmedGrid,
    Extension,
    GridConfirmation,
    GridProposal,
    GridProposalAvailable,
    GridProposalUnavailable,
    ImageFormat,
    Limit,
    MapDetails,
    Model,
    Problem,
    Provider,
    Theme,
    TraceStart,
    TraceStarted,
)
from tracer.contract.models import Settings as ContractSettings
from tracer.export import (
    COMPLETENESS_HEADER,
    ExportUnavailable,
    NothingToExport,
    build_export,
    content_disposition,
    export_file_name,
)
from tracer.fixed import API_PREFIX, CONTRACT_VERSION, USER_MODEL
from tracer.maps.grid import GridRefusal, confirm_grid
from tracer.maps.images import ImageRefused, check_image, crop_to_working_image
from tracer.maps.proposal import GridMeasurement, measure_grid, proposal_for
from tracer.session import HeldMap, Session
from tracer.store import Store
from tracer.team.actor import AgentName
from tracer.team.parts import TeamPrompts
from tracer.toolbox import Toolbox
from tracer.trace.calls import CANCELLED, READER_WENT_AWAY
from tracer.trace.run import StreamAlreadyOpened, TeamSetup, TraceRun

log = logging.getLogger("tracer.export")


class Refused(Exception):
    """Raised by a route to answer with a refusal of the contract."""

    def __init__(self, body: Problem) -> None:
        super().__init__(body.kind)
        self.problem = body


@dataclass(slots=True)
class Deps:
    """What the routes of one application work with."""

    settings: Settings
    adapters: dict[str, ModelAdapter]
    """The adapter of each provider that has a key, by the provider's id."""
    toolbox: Toolbox
    clock: Clock
    store: Store
    session: Session[TraceRun]
    prompts: tuple[str, tuple[str, ...]]
    """The system prompt and each phase's prompt, read once when the service starts."""
    team_prompts: TeamPrompts
    """The prompts of the team, read once when the service starts."""
    record: Callable[[TraceRun], None]
    """Writes a trace's record when the trace has ended."""


def add_routes(app: FastAPI, deps: Deps) -> None:
    """Every request of the contract."""
    _add_settings_route(app, deps)
    _add_map_routes(app, deps)
    _add_proposal_route(app, deps)
    _add_grid_routes(app, deps)
    _add_trace_routes(app, deps)
    _add_export_route(app, deps)


def _media_types(settings: Settings) -> dict[str, str]:
    """Each accepted format's media type, which is the image library's to say."""
    Image.init()
    return {
        accepted.id: Image.MIME[accepted.id.upper()]
        for accepted in settings.workspace.accepted_formats
    }


def _held_map(deps: Deps, map_id: str) -> HeldMap:
    """The current map, or ``map_not_found``: a discarded map is not found (CR-004)."""
    held = deps.session.map_with(map_id)
    if held is None:
        raise Refused(problem("map_not_found"))
    return held


# --- settings ---------------------------------------------------------------------------------


def contract_settings(deps: Deps) -> ContractSettings:
    """The contract's ``Settings``: the shared configuration, and which keys are present."""
    workspace = deps.settings.workspace
    media_types = _media_types(deps.settings)
    return ContractSettings(
        contract_version=CONTRACT_VERSION,
        simulated=False,
        offers_segmentation=deps.settings.agent == "team",
        accepted_formats=[
            ImageFormat(
                id=accepted.id,
                label=accepted.label,
                media_type=media_types[accepted.id],
                extensions=[Extension(extension) for extension in accepted.extensions],
            )
            for accepted in workspace.accepted_formats
        ],
        max_image_dimension_px=workspace.max_input_image_px,
        max_file_size_bytes=workspace.max_file_size_bytes,
        max_columns=workspace.max_columns,
        suggestion_count=workspace.exact_fit_suggestions,
        max_zoom_percent=workspace.max_zoom_percent,
        default_theme=Theme(workspace.default_theme),
        default_show_tool_calls=workspace.show_tool_calls,
        providers=[
            Provider(
                id=provider.id,
                name=provider.name,
                key_present=provider.id in deps.adapters,
                models=[
                    Model(id=model.id, name=model.name, description=model.description)
                    for model in provider.models
                ],
            )
            for provider in workspace.providers
        ],
    )


def _add_settings_route(app: FastAPI, deps: Deps) -> None:
    served = contract_settings(deps)  # Read once: neither can change while serving.

    # A field that is absent is left out, never sent as null: a model without a description.
    @app.get(f"{API_PREFIX}/settings", response_model_exclude_none=True)
    async def get_settings() -> ContractSettings:  # pyright: ignore[reportUnusedFunction]
        return served


# --- maps -------------------------------------------------------------------------------------


async def _body_within(request: Request, limit: int) -> bytes | None:
    """The request's body, or None as soon as it is known to be longer than ``limit`` bytes.

    A body of exactly ``limit`` bytes is returned. A longer one is never held: when its length
    is declared nothing of it is read; otherwise reading stops at the piece that passes the
    limit.
    """
    declared = request.headers.get("content-length", "")
    if declared.isascii() and declared.isdecimal() and int(declared) > limit:
        return None
    pieces: list[bytes] = []
    received = 0
    async for piece in request.stream():
        received += len(piece)
        if received > limit:
            return None
        pieces.append(piece)
    return b"".join(pieces)


def _image_problem(refused: ImageRefused) -> Problem:
    if refused.limit_name is None or refused.limit_value is None:
        return problem(refused.kind)
    return problem(refused.kind, limit=Limit(name=refused.limit_name, value=refused.limit_value))


def _add_map_routes(app: FastAPI, deps: Deps) -> None:
    workspace = deps.settings.workspace

    # The body is not declared: it is the file's bytes whatever type the request states, read
    # piece by piece. A missing or empty file name is ``invalid_request``.
    @app.post(f"{API_PREFIX}/maps", status_code=HTTPStatus.CREATED)
    async def submit_map(  # pyright: ignore[reportUnusedFunction]
        request: Request, filename: Annotated[str, Query(min_length=1)]
    ) -> MapDetails:
        # Refused for the state of the session before the body is read, whatever it holds.
        if deps.session.trace_running:
            raise Refused(problem("trace_running"))
        data = await _body_within(request, workspace.max_file_size_bytes)
        if data is None:
            raise Refused(
                problem(
                    "file_too_large",
                    limit=Limit(name="max_file_size_bytes", value=workspace.max_file_size_bytes),
                )
            )
        try:
            checked = await asyncio.to_thread(
                check_image,
                data,
                workspace.accepted_formats,
                workspace.max_file_size_bytes,
                workspace.max_input_image_px,
            )
        except ImageRefused as refused:
            raise Refused(_image_problem(refused)) from None
        # The original goes to the store first: a map is held only when its file is there.
        original_image_id = await asyncio.to_thread(deps.store.write_image, data)
        if deps.session.trace_running:  # A trace's stream was opened while the file was read.
            raise Refused(problem("trace_running"))
        held = deps.session.submit_map(
            file_name=filename,
            format=checked.format,
            width_px=checked.width_px,
            height_px=checked.height_px,
            original_image_id=original_image_id,
        )
        return MapDetails(
            map_id=held.map_id,
            file_name=held.file_name,
            width_px=held.width_px,
            height_px=held.height_px,
            format=held.format,
        )


# --- the grid proposal ------------------------------------------------------------------------


async def measurement_of(deps: Deps, held: HeldMap) -> GridMeasurement:
    """The toolbox's measurement of this map's original image, made once.

    A measurement that was made is kept with the map; one that could not be made is asked for
    again the next time, since the toolbox may be back.
    """
    kept = deps.session.measurement
    if kept is not None and kept.status != "unavailable":
        return kept
    measurement = await measure_grid(
        deps.toolbox, held.original_image_id, deps.settings.snap_tolerance_cells
    )
    deps.session.keep_measurement(held.map_id, measurement)
    return measurement


def _add_proposal_route(app: FastAPI, deps: Deps) -> None:
    # No model is called (FR-013), and nothing is confirmed: the session's grid is not touched
    # (FR-014).
    @app.get(f"{API_PREFIX}/maps/{{map_id}}/grid-proposal")
    async def get_grid_proposal(map_id: str) -> GridProposal:  # pyright: ignore[reportUnusedFunction]
        held = _held_map(deps, map_id)
        measurement = await measurement_of(deps, held)
        if deps.session.map_with(map_id) is None:  # Replaced while the toolbox measured.
            raise Refused(problem("map_not_found"))
        proposal = proposal_for(
            measurement, held.width_px, held.height_px, deps.settings.workspace.max_columns
        )
        if proposal.columns is None or proposal.source is None:
            return GridProposal(
                GridProposalUnavailable(available=False, reason=proposal.reason or "")
            )
        return GridProposal(
            GridProposalAvailable(available=True, source=proposal.source, columns=proposal.columns)
        )


# --- the grid ---------------------------------------------------------------------------------


class _GridConfirmationAsWritten(GridConfirmation):
    """The contract's ``GridConfirmation``, read strictly: a number written as text is not a
    number of columns, and only true and false are a consent."""

    model_config = ConfigDict(strict=True)


def _grid_problem(refusal: GridRefusal) -> Problem:
    if refusal.limit_name is not None and refusal.limit_value is not None:
        return problem(
            refusal.kind, limit=Limit(name=refusal.limit_name, value=refusal.limit_value)
        )
    return problem(refusal.kind, nearest_columns=refusal.nearest_columns)


def _add_grid_routes(app: FastAPI, deps: Deps) -> None:
    workspace = deps.settings.workspace
    media_types = _media_types(deps.settings)

    def working_image_address(map_id: str) -> str:
        return f"{API_PREFIX}/maps/{map_id}/working-image"

    @app.put(f"{API_PREFIX}/maps/{{map_id}}/grid")
    async def confirm(  # pyright: ignore[reportUnusedFunction]
        map_id: str, confirmation: _GridConfirmationAsWritten
    ) -> ConfirmedGrid:
        held = _held_map(deps, map_id)
        # Refused for the state of the session before the rule is applied.
        if deps.session.trace_running:
            raise Refused(problem("trace_running"))
        try:
            grid = confirm_grid(
                held.width_px,
                held.height_px,
                confirmation.columns,
                workspace.max_columns,
                crop_consent=confirmation.crop_consent,
            )
        except GridRefusal as refusal:
            raise Refused(_grid_problem(refusal)) from None
        # Always from the original, never from an earlier working image (FR-015). With no crop
        # the working image is the original itself (FR-016).
        working_image_id = held.original_image_id
        if not grid.exact:
            original = await asyncio.to_thread(deps.store.read_image, held.original_image_id)
            cropped = await asyncio.to_thread(
                crop_to_working_image,
                original,
                held.format,
                grid.crop_right_px,
                grid.crop_bottom_px,
            )
            working_image_id = await asyncio.to_thread(deps.store.write_image, cropped)
        if deps.session.map_with(map_id) is None:  # Replaced while the image was written.
            raise Refused(problem("map_not_found"))
        if deps.session.trace_running:
            raise Refused(problem("trace_running"))
        confirmed = deps.session.confirm_grid(grid, working_image_id)  # Discards the trace.
        return ConfirmedGrid(
            columns=grid.columns,
            rows=grid.rows,
            cell_size_px=grid.cell_size_px,
            crop_right_px=grid.crop_right_px,
            crop_bottom_px=grid.crop_bottom_px,
            working_width_px=confirmed.working_width_px,
            working_height_px=confirmed.working_height_px,
            working_image_url=working_image_address(map_id) if confirmed.cropped else None,
        )

    # The address is the same for every confirmation of a map and the image is not, so the
    # answer says that no copy of it is to be kept.
    @app.get(f"{API_PREFIX}/maps/{{map_id}}/working-image", response_class=Response)
    async def get_working_image(map_id: str) -> Response:  # pyright: ignore[reportUnusedFunction]
        held = _held_map(deps, map_id)
        grid = deps.session.grid
        if grid is None:
            raise Refused(problem("grid_not_confirmed"))
        data = await asyncio.to_thread(deps.store.read_image, grid.working_image_id)
        return Response(
            data, media_type=media_types[held.format], headers={"cache-control": "no-store"}
        )


# --- traces -----------------------------------------------------------------------------------


class _TraceStartAsWritten(TraceStart):
    """The contract's ``TraceStart``, read strictly: an id is text."""

    model_config = ConfigDict(strict=True)

    segment: bool = False  # pyright: ignore[reportIncompatibleVariableOverride]
    changeable_geometry: bool = False  # pyright: ignore[reportIncompatibleVariableOverride]


def _cast(settings: Settings, chosen: ModelSettings) -> dict[AgentName, ModelSettings]:
    """The model of each agent of the team: the one the user chose, unless the configuration
    gives its role a model of its own (spec FR-042). The start of the service checked that
    such a model is a configured one."""
    team = settings.team
    named: dict[AgentName, str] = {
        "orchestrator": team.orchestrator.model,
        "walls": team.walls.model,
        "portals": team.portals.model,
        "lights": team.lights.model,
        "reviewer": team.reviewer.model,
    }
    cast: dict[AgentName, ModelSettings] = {}
    for agent, model_id in named.items():
        own = None if model_id == USER_MODEL else settings.model(model_id)
        cast[agent] = chosen if own is None else own
    return cast


def _add_trace_routes(app: FastAPI, deps: Deps) -> None:
    settings = deps.settings
    provider_names = {provider.id: provider.name for provider in settings.workspace.providers}
    role_names: dict[AgentName, str] = {
        "orchestrator": settings.team.orchestrator.name,
        "walls": settings.team.walls.name,
        "portals": settings.team.portals.name,
        "lights": settings.team.lights.name,
        "reviewer": settings.team.reviewer.name,
    }

    def team_setup(chosen: ModelSettings) -> TeamSetup:
        """The team for a trace with the model the user chose, or the refusal of a start
        when the provider of any model it would use has no key (spec FR-043). The message
        names the role and the provider, never a key or its variable."""
        cast = _cast(settings, chosen)
        missing: list[str] = []
        for agent, model in cast.items():
            if model.provider_id in deps.adapters:
                continue
            provider = provider_names[model.provider_id]
            said = (
                f"The key for {provider}, this model's provider, is not set."
                if model is chosen
                else f"The key for {provider}, the provider of the model configured for "
                f"{role_names[agent]}, is not set."
            )
            if said not in missing:
                missing.append(said)
        if missing:
            raise Refused(problem("provider_key_missing", " ".join(missing)))
        adapters = deps.adapters
        return TeamSetup(
            prompts=deps.team_prompts,
            models=cast,
            adapter_for=lambda actor: adapters[cast[actor.agent].provider_id],
        )

    names = {
        model.id: (provider.name, model.name)
        for provider in settings.workspace.providers
        for model in provider.models
    }

    def events_address(trace_id: str) -> str:
        return f"{API_PREFIX}/traces/{trace_id}/events"

    def held_trace(trace_id: str) -> TraceRun:
        """The current trace, or ``trace_not_found``: a discarded trace is not found."""
        run = deps.session.trace_with(trace_id)
        if run is None:
            raise Refused(problem("trace_not_found"))
        return run

    # The trace waits: the agent does not begin, and nothing is spent, until its stream is
    # opened (FR-020). A trace that waits blocks nothing and the next start replaces it.
    @app.post(f"{API_PREFIX}/traces", status_code=HTTPStatus.CREATED)
    async def start_trace(start: _TraceStartAsWritten) -> TraceStarted:  # pyright: ignore[reportUnusedFunction]
        held = deps.session.map_with(start.map_id)
        if held is None:
            raise Refused(problem("map_not_found"))
        if deps.session.trace_running:
            raise Refused(problem("trace_running"))
        grid = deps.session.grid
        if grid is None:
            raise Refused(problem("grid_not_confirmed"))
        model = settings.model(start.model_id)
        if model is None:
            raise Refused(problem("model_unknown"))
        provider_name, model_name = names[model.id]
        adapter = deps.adapters.get(model.provider_id)
        if adapter is None:
            raise Refused(
                problem(
                    "provider_key_missing",
                    f"The key for {provider_name}, this model's provider, is not set.",
                )
            )
        team: TeamSetup | None = None
        if settings.agent == "team":
            team = team_setup(model)
            # CR-014: the team changes, removes and opens. A screen that does not state that
            # it applies such changes is refused before a trace exists and any work is done.
            if not start.changeable_geometry:
                raise Refused(problem("screen_too_old"))
        map_id = held.map_id
        run = TraceRun(
            trace_id=uuid4().hex,
            source="screen",
            settings=settings,
            model=model,
            model_name=model_name,
            prompts=deps.prompts,
            adapter=adapter,
            toolbox=deps.toolbox,
            store=deps.store,
            clock=deps.clock,
            map=held,
            grid=grid,
            measurement=deps.session.measurement,
            record=deps.record,
            on_measured=lambda measurement: deps.session.keep_measurement(map_id, measurement),
            team=team,
            segment_requested=start.segment,
        )
        deps.session.hold_trace(run)  # Discards the trace before it (CR-004).
        return TraceStarted(trace_id=run.trace_id, events_url=events_address(run.trace_id))

    # Opening the stream starts the agent. A second opening is refused, also after the trace
    # ended: a trace cannot be joined again (FR-048). When the response is over, however it
    # ended, the trace is stopped: for a reader that went away this is the cancel (CR-010);
    # for a trace that has ended it changes nothing.
    # The route is declared with a plain response and returns the stream itself: declared as
    # an event stream, the framework would take the route over and add its own keep-alive
    # (research R15).
    @app.get(f"{API_PREFIX}/traces/{{trace_id}}/events", response_class=Response)
    async def get_events(trace_id: str) -> EventStream:  # pyright: ignore[reportUnusedFunction]
        run = held_trace(trace_id)
        try:
            run.open()
        except StreamAlreadyOpened:
            raise Refused(problem("stream_already_opened")) from None
        return EventStream(
            sse_lines(run.events, settings.quiet_stream_seconds, deps.clock),
            closed=lambda: run.stop(READER_WENT_AWAY),
        )

    # The answer says the request was received and nothing of how the trace ends: that is on
    # its stream (CR-003). A trace that has ended is left as it is; one whose stream was never
    # opened is reported as cancelled when it is opened.
    @app.post(f"{API_PREFIX}/traces/{{trace_id}}/cancel", status_code=HTTPStatus.ACCEPTED)
    async def cancel_trace(trace_id: str) -> CancelAccepted:  # pyright: ignore[reportUnusedFunction]
        run = held_trace(trace_id)
        run.stop(CANCELLED)
        return CancelAccepted(trace_id=run.trace_id)


# --- the export -------------------------------------------------------------------------------


def _add_export_route(app: FastAPI, deps: Deps) -> None:
    settings = deps.settings

    # Built by the toolbox at each request from the items on the map when the trace ended,
    # provisional and accepted alike (FR-052; orchestrated trace, spec FR-051); nothing of it
    # is held here. Complete after a completed trace in which no tile failed, partial after
    # any other (its data-model.md section 11; the workspace contract's CR-016).
    @app.get(f"{API_PREFIX}/maps/{{map_id}}/export", response_class=Response)
    async def export_map(map_id: str) -> Response:  # pyright: ignore[reportUnusedFunction]
        held = _held_map(deps, map_id)
        if deps.session.trace_running:
            raise Refused(problem("trace_running"))
        run, grid = deps.session.trace, deps.session.grid
        if run is None or grid is None:
            raise Refused(problem("nothing_to_export"))
        supplied = Supplied(
            grid.working_image_id, grid.grid.cell_size_px, settings.light, settings.portal
        )
        try:
            data = await build_export(deps.toolbox, deps.store, supplied, run.placed)
        except NothingToExport:
            raise Refused(problem("nothing_to_export")) from None
        except ExportUnavailable as unavailable:
            # Why is for the log; the answer is the contract's fixed sentence.
            log.error("no export for trace %s: %s", run.trace_id, unavailable)
            raise Refused(problem("export_unavailable")) from None
        if deps.session.trace_with(run.trace_id) is None:  # Discarded while it was built.
            raise Refused(problem("nothing_to_export"))
        return Response(
            data,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": content_disposition(export_file_name(held.file_name)),
                COMPLETENESS_HEADER: "complete" if run.export_complete else "partial",
            },
        )
