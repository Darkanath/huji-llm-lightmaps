"""The application: the requests of workspace contract 1.0.0, served by FastAPI (task T020).

``create_app`` builds one application from the checked settings, the environment (for the
providers' keys), the adapters, the toolbox and the clock. Nothing is built when this module
is imported, so a test builds as many applications as it needs, each with its own session.
The adapters are an argument: the command line passes the registry's, and a test passes its
own under the configured names. Nothing here names a provider.

**Keys.** A provider's key is read from the environment here, once, and handed to the
builder of that provider's adapter. A provider without a key gets no adapter. The application
keeps whether each key is present, never a key (FR-063, FR-064).

Every answer that is not a success has the contract's ``Problem`` body:

- a route refuses by raising ``Refused`` with a Problem of ``tracer.api.problems``;
- a request that cannot be read as the contract describes it is ``invalid_request``, in place
  of the framework's own body; so is an address or a method the contract does not have, with
  the status the framework gives it;
- any error nothing handled is ``internal_error``, with the fixed message and nothing of the
  error.

One line is logged per request: the method, the path, the status and the time taken. The
query, the headers and the bodies are never logged.
"""

import logging
import time
from collections.abc import Callable, Mapping
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from tracer.adapters.base import ModelAdapter
from tracer.adapters.registry import AdapterEntry
from tracer.agent.graph import read_prompts
from tracer.api import routes
from tracer.api.problems import problem, status_for
from tracer.api.routes import Deps, Refused
from tracer.clock import Clock
from tracer.config import Settings
from tracer.contract.models import Problem
from tracer.fixed import STORE_ROOT
from tracer.session import Session
from tracer.store import Store
from tracer.team.parts import read_team_prompts
from tracer.toolbox import Toolbox
from tracer.trace.record import write_record
from tracer.trace.run import TraceRun

log = logging.getLogger("tracer.requests")


def _write_record(run: TraceRun) -> None:
    write_record(run)


def create_app(
    settings: Settings,
    environ: Mapping[str, str],
    adapters: Mapping[str, AdapterEntry],
    toolbox: Toolbox,
    clock: Clock,
    *,
    store: Store | None = None,
    record: Callable[[TraceRun], None] | None = None,
) -> FastAPI:
    """The application for these settings, with one session.

    ``store`` is the shared store; left out, the one mounted at ``STORE_ROOT``. ``record``
    writes an ended trace's record; left out, the writer of ``trace/record.py``, into the
    configured records folder. The prompt files are read here, once: a prompt that
    cannot be used stops the service at its start, not a trace in its middle.
    """
    # FastAPI's own description and its pages are not requests of the contract.
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, redirect_slashes=False)
    app.add_middleware(RequestLog)
    _add_error_handlers(app)
    built: dict[str, ModelAdapter] = {}
    for provider in settings.providers:
        key = environ.get(provider.key_variable, "").strip()
        if key:
            built[provider.id] = adapters[provider.adapter].build(key)
    deps = Deps(
        settings=settings,
        adapters=built,
        toolbox=toolbox,
        clock=clock,
        store=Store(STORE_ROOT) if store is None else store,
        session=Session[TraceRun](),
        prompts=read_prompts(settings),
        team_prompts=read_team_prompts(settings),
        record=_write_record if record is None else record,
    )
    app.state.deps = deps
    routes.add_routes(app, deps)
    return app


def session_of(app: FastAPI) -> Session[TraceRun]:
    """The one session of an application built by ``create_app``. For tests: no request of the
    contract shows what is held."""
    deps: Deps = app.state.deps
    return deps.session


def _response(body: Problem, status: int, headers: Mapping[str, str] | None = None) -> JSONResponse:
    return JSONResponse(body.model_dump(exclude_none=True), status_code=status, headers=headers)


def _add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(Refused)
    async def refused(request: Request, exc: Refused) -> JSONResponse:  # pyright: ignore[reportUnusedFunction]
        return _response(exc.problem, status_for(exc.problem.kind))

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:  # pyright: ignore[reportUnusedFunction]
        body = problem("invalid_request", f"The request could not be understood: {_faults(exc)}.")
        return _response(body, status_for("invalid_request"))

    @app.exception_handler(HTTPException)
    async def not_of_the_contract(request: Request, exc: HTTPException) -> JSONResponse:  # pyright: ignore[reportUnusedFunction]
        # Raised by the framework for an address or a method that no route has.
        phrase = HTTPStatus(exc.status_code).phrase.lower()
        body = problem("invalid_request", f"The request could not be understood: {phrase}.")
        return _response(body, exc.status_code, dict(exc.headers) if exc.headers else None)


def _faults(exc: RequestValidationError) -> str:
    """Where each fault is and what it is, without the value that was sent."""
    faults: list[str] = []
    for error in exc.errors():
        location = ".".join(str(part) for part in error.get("loc", ()))
        message = str(error.get("msg", "not valid"))
        faults.append(f"{location}: {message}" if location else message)
    return "; ".join(faults) if faults else "it does not have the form the contract describes"


class RequestLog:
    """Logs one line per request, and answers ``internal_error`` for an unhandled error.

    Plain ASGI, not a wrapper of the response, so that a stream is passed on as it is sent and
    the reader going away still cancels the route.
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
        except Exception as error:
            # The kind of the error and where it was raised; never its text, which may hold a
            # path, a request or a provider's words.
            log.error("%s %s failed: %s", scope["method"], scope["path"], type(error).__name__)
            if status is not None:
                raise  # The answer has begun: it can only be cut short.
            answer = _response(problem("internal_error"), status_for("internal_error"))
            await answer(scope, receive, send_and_note)
        finally:
            # Reached also when the reader went away and the request was cancelled.
            log.info(
                "%s %s %s %.0f ms",
                scope["method"],
                scope["path"],
                "no answer" if status is None else status,
                (time.perf_counter() - started) * 1000,
            )
