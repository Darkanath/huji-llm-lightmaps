"""The requests of the workspace contract (tasks T020, T021, T024, T025).

Each group of routes is added by one function. A route refuses by raising ``Refused``; the
application turns it into the contract's ``Problem`` (``tracer.api.app``). Work that decodes or
writes an image runs in a thread, so that a large map never holds up a trace's stream.
"""

import asyncio
from dataclasses import dataclass
from http import HTTPStatus
from typing import Annotated, Any

from fastapi import FastAPI, Query, Request
from fastapi.responses import Response
from PIL import Image
from pydantic import ConfigDict

from tracer.adapters.base import ModelAdapter
from tracer.api.problems import problem
from tracer.clock import Clock
from tracer.config import Settings
from tracer.contract.models import (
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
)
from tracer.contract.models import Settings as ContractSettings
from tracer.fixed import API_PREFIX, CONTRACT_VERSION
from tracer.maps.grid import GridRefusal, confirm_grid
from tracer.maps.images import ImageRefused, check_image, crop_to_working_image
from tracer.maps.proposal import GridMeasurement, measure_grid, proposal_for
from tracer.session import HeldMap, Session
from tracer.store import Store
from tracer.toolbox import Toolbox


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
    session: Session[Any]


def add_routes(app: FastAPI, deps: Deps) -> None:
    """Every request of the contract."""
    _add_settings_route(app, deps)
    _add_map_routes(app, deps)
    _add_proposal_route(app, deps)
    _add_grid_routes(app, deps)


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
