"""The stand-in's application: the requests of the workspace contract, served by FastAPI.

``create_app`` builds one application from the result of the startup checks. Nothing is
built when this module is imported, so a test builds as many applications as it needs, each
with its own configuration and its own session.

Every answer that is not a success has the contract's ``Problem`` body (FR-074):

- a route refuses by raising ``Refused`` with one of the refusals of ``standin.problems``;
- a request that cannot be read as the contract describes it is ``invalid_request``, in
  place of FastAPI's own body. So is an address or a method the contract does not have,
  with the status code the framework gives it;
- any error nothing handled is ``internal_error``.

One line is logged per request: the method, the path, the status code and the time taken.
The query, the headers and the bodies are never logged.
"""

import logging
import time
from http import HTTPStatus
from typing import Annotated, Final

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import ConfigDict
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from standin import images, problems
from standin.contract.models import (
    ConfirmedGrid,
    Extension,
    GridConfirmation,
    GridProposal,
    GridProposalAvailable,
    GridProposalUnavailable,
    ImageFormat,
    MapDetails,
    Model,
    Provider,
    Settings,
    Theme,
)
from standin.grid import GridRefusal, calculate_grid, proposed_columns
from standin.problems import Refusal
from standin.scenarios import ProposalUnavailable, Startup
from standin.session import Map, Session

CONTRACT_VERSION: Final = "1.0.0"
"""``info.version`` of the contract's ``openapi.json``, which a contract test compares."""
API: Final = "/api/v1"
"""Where every address of the contract starts."""

log = logging.getLogger("standin.requests")


class Refused(Exception):
    """Raised by a route to answer with a refusal of the contract."""

    def __init__(self, refusal: Refusal) -> None:
        super().__init__(refusal.problem.kind)
        self.refusal = refusal


def refusal_response(refusal: Refusal, headers: dict[str, str] | None = None) -> JSONResponse:
    """The refusal as a response: its status code and its ``Problem`` body."""
    return JSONResponse(refusal.body(), status_code=refusal.status, headers=headers)


def settings_of(startup: Startup) -> Settings:
    """The contract's ``Settings`` for this configuration and its active scenario."""
    config = startup.config
    without_key = startup.active.providers_without_key
    return Settings(
        contract_version=CONTRACT_VERSION,
        simulated=True,
        accepted_formats=[
            ImageFormat(
                id=accepted.id,
                label=accepted.label,
                media_type=accepted.media_type,
                extensions=[Extension(extension) for extension in accepted.extensions],
            )
            for accepted in config.accepted_formats
        ],
        max_image_dimension_px=config.max_input_image_px,
        max_file_size_bytes=config.max_file_size_bytes,
        max_columns=config.max_columns,
        suggestion_count=config.exact_fit_suggestions,
        max_zoom_percent=config.max_zoom_percent,
        default_theme=Theme(config.default_theme),
        default_show_tool_calls=config.show_tool_calls,
        providers=[
            Provider(
                id=provider.id,
                name=provider.name,
                key_present=provider.id not in without_key,
                models=[
                    Model(id=model.id, name=model.name, description=model.description)
                    for model in provider.models
                ],
            )
            for provider in config.providers
        ],
    )


def create_app(startup: Startup) -> FastAPI:
    """The application for one configuration, its scenarios and one session."""
    # FastAPI's own description and its pages are not requests of the contract.
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, redirect_slashes=False)
    app.add_middleware(RequestLog)
    _add_error_handlers(app)
    session = Session()  # The one session: what this application holds for its one user.
    _add_settings_route(app, startup)
    _add_map_routes(app, startup, session)
    _add_grid_routes(app, startup, session)
    return app


def _add_settings_route(app: FastAPI, startup: Startup) -> None:
    settings = settings_of(startup)  # Read once: the configuration cannot change while serving.

    # A field that is absent is left out, never sent as null: a model without a description.
    @app.get(f"{API}/settings", response_model_exclude_none=True)
    async def get_settings() -> Settings:  # pyright: ignore[reportUnusedFunction]
        return settings


def _add_map_routes(app: FastAPI, startup: Startup, session: Session) -> None:
    config = startup.config
    accepted_ids = frozenset(accepted.id for accepted in config.accepted_formats)

    # The body is not declared: it is the file's bytes whatever type the request states, and
    # it is read here piece by piece. A missing or empty file name is ``invalid_request``.
    @app.post(f"{API}/maps", status_code=HTTPStatus.CREATED)
    async def submit_map(  # pyright: ignore[reportUnusedFunction]
        request: Request, filename: Annotated[str, Query(min_length=1)]
    ) -> MapDetails:
        # A refusal for the state of the session belongs here, before the body is read.
        data = await _body_within(request, config.max_file_size_bytes)
        if data is None:
            raise Refused(problems.file_too_large(config))
        # The real limits first, in every scenario (FR-079).
        try:
            recognised = images.recognise(data, accepted_ids, config.max_input_image_px)
        except images.Rejected as rejected:
            raise Refused(problems.upload_rejection(rejected.kind, config)) from rejected
        # Then the scenario's rejection, of a file that passed them. Nothing is held.
        if startup.active.upload_reject is not None:
            raise Refused(problems.upload_rejection(startup.active.upload_reject, config))
        held = session.submit_map(
            file_name=filename,
            data=data,
            format=recognised.format,
            width=recognised.width,
            height=recognised.height,
        )
        return MapDetails(
            map_id=held.map_id,
            file_name=held.file_name,
            width_px=held.width,
            height_px=held.height,
            format=held.format,
        )


class _GridConfirmationAsWritten(GridConfirmation):
    """The contract's ``GridConfirmation``, read strictly.

    A number written as text is not a number of columns, and only true and false are a
    consent. The generated model would take both.
    """

    model_config = ConfigDict(strict=True)


def _add_grid_routes(app: FastAPI, startup: Startup, session: Session) -> None:
    config = startup.config
    media_types = {accepted.id: accepted.media_type for accepted in config.accepted_formats}

    def held_map(map_id: str) -> Map:
        """The current map, or ``map_not_found``: a discarded map is not found (CR-004)."""
        held = session.map_with(map_id)
        if held is None:
            raise Refused(problems.map_not_found())
        return held

    def working_image_address(map_id: str) -> str:
        return f"{API}/maps/{map_id}/working-image"

    # The proposal is worked out again at each request and nothing is held: a proposal is
    # never a confirmed grid (FR-030).
    @app.get(f"{API}/maps/{{map_id}}/grid-proposal")
    async def get_grid_proposal(map_id: str) -> GridProposal:  # pyright: ignore[reportUnusedFunction]
        held = held_map(map_id)
        proposal = startup.active.proposal
        if isinstance(proposal, ProposalUnavailable):
            return GridProposal(GridProposalUnavailable(available=False, reason=proposal.reason))
        columns = proposed_columns(
            width=held.width,
            height=held.height,
            cell_px=proposal.cell_px,
            max_columns=config.max_columns,
        )
        if columns is None:
            return GridProposal(
                GridProposalUnavailable(
                    available=False, reason="No number of columns fits this map."
                )
            )
        return GridProposal(
            GridProposalAvailable(available=True, source=proposal.source, columns=columns)
        )

    @app.put(f"{API}/maps/{{map_id}}/grid")
    async def confirm_grid(  # pyright: ignore[reportUnusedFunction]
        map_id: str, confirmation: _GridConfirmationAsWritten
    ) -> ConfirmedGrid:
        held = held_map(map_id)
        # A refusal for the state of the session belongs here, before the rule is applied.
        # Always from the original image, never from an earlier working image (FR-027).
        result = calculate_grid(
            width=held.width,
            height=held.height,
            columns=confirmation.columns,
            max_columns=config.max_columns,
        )
        if isinstance(result, GridRefusal):
            raise Refused(problems.grid_refusal(result, config))
        if not result.exact and not confirmation.crop_consent:
            raise Refused(problems.crop_consent_required())
        cropped = (
            None
            if result.exact
            else images.crop(held.data, right=result.crop_right_px, bottom=result.crop_bottom_px)
        )
        session.confirm_grid(result, cropped=cropped)  # Discards the trace (CR-004).
        return ConfirmedGrid(
            columns=result.columns,
            rows=result.rows,
            cell_size_px=result.cell_size_px,
            crop_right_px=result.crop_right_px,
            crop_bottom_px=result.crop_bottom_px,
            working_width_px=result.columns * result.cell_size_px,
            working_height_px=result.rows * result.cell_size_px,
            working_image_url=None if cropped is None else working_image_address(map_id),
        )

    # The address is the same for every confirmation of a map and the image is not, so the
    # answer says that no copy of it is to be kept. A grid without a crop has the original.
    @app.get(f"{API}/maps/{{map_id}}/working-image", response_class=Response)
    async def get_working_image(map_id: str) -> Response:  # pyright: ignore[reportUnusedFunction]
        held = held_map(map_id)
        grid = session.grid
        if grid is None:
            raise Refused(problems.grid_not_confirmed())
        return Response(
            held.data if grid.cropped is None else grid.cropped,
            media_type=media_types[held.format],
            headers={"cache-control": "no-store"},
        )


async def _body_within(request: Request, limit: int) -> bytes | None:
    """The request's body, or None as soon as it is known to be longer than ``limit`` bytes.

    A body of exactly ``limit`` bytes is returned. A longer one is never held: when its
    length is declared, nothing of it is read; otherwise reading stops at the piece that
    passes the limit, so at most ``limit`` bytes are kept whatever is sent.
    """
    declared = request.headers.get("content-length", "")
    if declared.isascii() and declared.isdecimal() and int(declared) > limit:
        return None
    pieces = list[bytes]()
    received = 0
    async for piece in request.stream():
        received += len(piece)
        if received > limit:
            return None
        pieces.append(piece)
    return b"".join(pieces)


def _add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(Refused)
    async def refused(request: Request, exc: Refused) -> JSONResponse:  # pyright: ignore[reportUnusedFunction]
        return refusal_response(exc.refusal)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:  # pyright: ignore[reportUnusedFunction]
        return refusal_response(problems.invalid_request(_validation_detail(exc)))

    @app.exception_handler(HTTPException)
    async def not_of_the_contract(request: Request, exc: HTTPException) -> JSONResponse:  # pyright: ignore[reportUnusedFunction]
        # Raised by the framework for an address or a method that no route has.
        detail = HTTPStatus(exc.status_code).phrase.lower()
        problem = problems.invalid_request(detail).problem
        headers = dict(exc.headers) if exc.headers else None
        return refusal_response(Refusal(status=exc.status_code, problem=problem), headers)


def _validation_detail(exc: RequestValidationError) -> str:
    """Where each fault is and what it is, without the value that was sent."""
    faults = list[str]()
    for error in exc.errors():
        location = ".".join(str(part) for part in error.get("loc", ()))
        message = str(error.get("msg", "not valid"))
        faults.append(f"{location}: {message}" if location else message)
    return "; ".join(faults) if faults else "it does not have the form the contract describes"


class RequestLog:
    """Logs one line per request, and answers ``internal_error`` for an unhandled error.

    Plain ASGI, not a wrapper of the response, so that a stream is passed on as it is sent
    and the reader going away still cancels the route (research.md R6, CR-010).
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = time.perf_counter()
        status: int | None = None

        async def send_and_note(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_and_note)
        except Exception:
            log.exception("%s %s failed", scope["method"], scope["path"])
            if status is not None:
                raise  # The answer has begun: it can only be cut short.
            await refusal_response(problems.internal_error())(scope, receive, send_and_note)
        finally:
            # Reached also when the reader went away and the request was cancelled.
            log.info(
                "%s %s %s %.0f ms",
                scope["method"],
                scope["path"],
                "no answer" if status is None else status,
                (time.perf_counter() - started) * 1000,
            )
