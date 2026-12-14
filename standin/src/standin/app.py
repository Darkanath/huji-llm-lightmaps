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
The query, the headers and the bodies are never logged. One more is logged when a trace
ends, with how it ended.

The export is one fixed sample file, the same bytes for every map (FR-092). It is read from
``fixtures/sample.dd2vtt`` at each request and never checked here: the toolbox's test suite
checks it with the toolbox's own validation, and the stand-in imports nothing of the toolbox.
A sample that cannot be read is ``export_unavailable``, never some other file (CR-009).

A trace's stream is the scenario player's events, one server-sent event each. The stream is
opened by a dependency, so that a refusal is answered before the stream begins; the same
dependency ends the trace when the request is over without an ending event, which is how
the reader going away stops it (CR-010, FR-094).

A cancel only sets a flag on the trace and answers that it was received. The player sees
the flag and ends the stream with ``cancelled``; a trace that has already ended keeps the
ending it has (CR-003).
"""

import logging
import time
from collections.abc import AsyncGenerator, AsyncIterable
from http import HTTPStatus
from pathlib import Path
from typing import Annotated, Final
from urllib.parse import quote

from fastapi import Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import ConfigDict
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from standin import images, problems
from standin.contract.models import (
    CancelAccepted,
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
    TraceStart,
    TraceStarted,
)
from standin.grid import GridRefusal, calculate_grid, proposed_columns
from standin.player import Clock, RealClock, play
from standin.problems import Refusal
from standin.scenarios import ProposalUnavailable, Startup
from standin.session import Map, Session, StreamAlreadyOpened, Trace

CONTRACT_VERSION: Final = "1.1.0"
"""``info.version`` of the contract's ``openapi.json``, which a contract test compares."""
API: Final = "/api/v1"
"""Where every address of the contract starts."""

SAMPLE_FILE: Final = Path(__file__).resolve().parents[2] / "fixtures" / "sample.dd2vtt"
"""The one file every export gives, in a checkout and in the image: the package is installed
editable, so it runs from ``src`` beside ``fixtures``. Made by ``scripts/make_sample.sh``."""
EXPORT_EXTENSION: Final = ".dd2vtt"
"""How the name of an exported file ends, in place of the map's own extension."""
COMPLETENESS_HEADER: Final = "Lightmaps-Export-Completeness"

log = logging.getLogger("standin.requests")
trace_log = logging.getLogger("standin.traces")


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
        # The stand-in accepts the choice and plays the same scenario whatever it is.
        offers_segmentation=True,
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


def session_of(app: FastAPI) -> Session:
    """The one session of an application built by ``create_app``. For tests: no route of the
    contract shows the state of a trace whose stream has closed."""
    session: Session = app.state.session
    return session


def export_file_name(map_file_name: str) -> str:
    """The exported file's name: the map's without its extension, then ``.dd2vtt``.

    The extension is what follows the last dot. A name with no dot, or whose only dot is its
    first character, has none and is kept whole.
    """
    stem, dot, _ = map_file_name.rpartition(".")
    return (stem if dot and stem else map_file_name) + EXPORT_EXTENSION


def attachment(file_name: str) -> str:
    """A ``Content-Disposition`` that names the file to save (RFC 6266).

    A header is plain ASCII. ``filename`` carries the name with every other character, and
    the two a quoted string cannot hold as they are, replaced by an underscore; when that
    changed anything, ``filename*`` carries the name itself, percent-encoded (RFC 8187), and
    a browser reads that one.
    """
    plain = "".join(
        character if character.isascii() and character.isprintable() else "_"
        for character in file_name
    )
    fallback = plain.replace("\\", "_").replace('"', "_")
    disposition = f'attachment; filename="{fallback}"'
    if fallback != file_name:
        disposition += f"; filename*=UTF-8''{quote(file_name, safe='')}"
    return disposition


def create_app(
    startup: Startup, clock: Clock | None = None, sample_file: Path = SAMPLE_FILE
) -> FastAPI:
    """The application for one configuration, its scenarios and one session.

    ``clock`` paces the traces; left out, it is the real one. ``sample_file`` is the file
    every export gives; left out, the committed sample.
    """
    # FastAPI's own description and its pages are not requests of the contract.
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, redirect_slashes=False)
    app.add_middleware(RequestLog)
    _add_error_handlers(app)
    session = Session()  # The one session: what this application holds for its one user.
    app.state.session = session
    _add_settings_route(app, startup)
    _add_map_routes(app, startup, session)
    _add_grid_routes(app, startup, session)
    _add_trace_routes(app, startup, session, RealClock() if clock is None else clock)
    _add_export_route(app, session, sample_file)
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
        # Refused for the state of the session before the body is read, whatever it holds.
        if session.trace_running:
            raise Refused(problems.trace_running())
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
        # Refused for the state of the session before the rule is applied.
        if session.trace_running:
            raise Refused(problems.trace_running())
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


class _TraceStartAsWritten(TraceStart):
    """The contract's ``TraceStart``, read strictly: an id is text, as the contract gives it,
    and each of the two statements of 1.1.0 is true or false, false when absent."""

    model_config = ConfigDict(strict=True)

    segment: bool = False  # pyright: ignore[reportIncompatibleVariableOverride]
    changeable_geometry: bool = False  # pyright: ignore[reportIncompatibleVariableOverride]


def _add_trace_routes(app: FastAPI, startup: Startup, session: Session, clock: Clock) -> None:
    config = startup.config
    scenario = startup.active
    without_key = frozenset(scenario.providers_without_key)

    def events_address(trace_id: str) -> str:
        return f"{API}/traces/{trace_id}/events"

    # The trace waits: it plays nothing until its stream is opened, and the next start
    # replaces it (data-model.md, section 4).
    @app.post(f"{API}/traces", status_code=HTTPStatus.CREATED)
    async def start_trace(start: _TraceStartAsWritten) -> TraceStarted:  # pyright: ignore[reportUnusedFunction]
        if session.map_with(start.map_id) is None:
            raise Refused(problems.map_not_found())
        if session.trace_running:
            raise Refused(problems.trace_running())
        if session.grid is None:
            raise Refused(problems.grid_not_confirmed())
        offered = config.model(start.model_id)
        if offered is None:
            raise Refused(problems.model_unknown(start.model_id))
        provider, model = offered
        if provider.id in without_key:
            raise Refused(problems.provider_key_missing(provider.name))
        # CR-014: before any work. ``segment`` is accepted and changes nothing here.
        if scenario.changes_geometry and not start.changeable_geometry:
            raise Refused(problems.screen_too_old())
        trace = session.start_trace(model)  # Discards the trace before it (CR-004).
        return TraceStarted(trace_id=trace.trace_id, events_url=events_address(trace.trace_id))

    async def opened_trace(trace_id: str) -> AsyncGenerator[Trace]:
        """The trace, its stream opened by this request, or a refusal before any stream.

        What follows the ``yield`` runs when the request is over, however it ended. A trace
        that is still running then had its reader go away, or its stream never began: it is
        stopped there and then, with no timer (CR-010, FR-094).
        """
        trace = session.trace_with(trace_id)
        if trace is None:
            raise Refused(problems.trace_not_found())
        try:
            trace.open_stream()
        except StreamAlreadyOpened as opened:
            raise Refused(problems.stream_already_opened()) from opened
        try:
            yield trace
        finally:
            if trace.state == "running":
                trace.end("dropped")
            trace_log.info(
                "trace %s ended: %s, with %d walls, %d portals and %d lights placed",
                trace.trace_id,
                trace.ending,
                trace.walls,
                trace.portals,
                trace.lights,
            )

    # ``event:`` is the event's type, ``id:`` its ``seq``, ``data:`` the whole event on one
    # line (contract, "The event stream"). The response ends after the ending event.
    @app.get(f"{API}/traces/{{trace_id}}/events", response_class=EventSourceResponse)
    async def get_events(  # pyright: ignore[reportUnusedFunction]
        trace: Annotated[Trace, Depends(opened_trace)],
    ) -> AsyncIterable[ServerSentEvent]:
        grid = session.grid
        assert grid is not None, "a trace is started only on a confirmed grid"
        async for event in play(
            scenario,
            trace,
            columns=grid.confirmed.columns,
            rows=grid.confirmed.rows,
            duration_seconds=config.duration_seconds,
            clock=clock,
        ):
            yield ServerSentEvent(
                raw_data=event.model_dump_json(exclude_unset=True),
                event=event.type,
                id=str(event.seq),
            )

    # The answer says the request was received, and nothing of how the trace ends: that is
    # on its stream (CR-003). A trace that has ended is left as it is; one whose stream was
    # never opened is cancelled as soon as it is. A discarded trace is not found (CR-004).
    @app.post(f"{API}/traces/{{trace_id}}/cancel", status_code=HTTPStatus.ACCEPTED)
    async def cancel_trace(trace_id: str) -> CancelAccepted:  # pyright: ignore[reportUnusedFunction]
        trace = session.trace_with(trace_id)
        if trace is None:
            raise Refused(problems.trace_not_found())
        trace.request_cancel()
        return CancelAccepted(trace_id=trace.trace_id)


def _add_export_route(app: FastAPI, session: Session, sample_file: Path) -> None:
    # The same bytes whatever the map and whatever was placed (FR-092). What the trace says
    # still decides whether there is a file at all, and whether it is complete (FR-093).
    @app.get(f"{API}/maps/{{map_id}}/export", response_class=Response)
    async def export_map(map_id: str) -> Response:  # pyright: ignore[reportUnusedFunction]
        held = session.map_with(map_id)
        if held is None:
            raise Refused(problems.map_not_found())
        if session.trace_running:
            raise Refused(problems.trace_running())
        trace = session.trace
        if trace is None or not trace.placed_anything:
            raise Refused(problems.nothing_to_export())
        try:
            data = sample_file.read_bytes()
        except OSError as unreadable:
            log.error("the sample file %s cannot be read: %s", sample_file, unreadable.strerror)
            raise Refused(problems.export_unavailable()) from unreadable
        return Response(
            data,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": attachment(export_file_name(held.file_name)),
                COMPLETENESS_HEADER: "complete" if trace.complete else "partial",
            },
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
