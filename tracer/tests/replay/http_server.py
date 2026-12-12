"""A local HTTP server that plays a provider's answers (task T030). Test code only.

A provider's adapter is pointed at it in place of the provider. It listens on a free port of
the loopback address, keeps every request it was sent (path, headers, JSON body) and answers
each from a script, in order: a ``Reply`` with a status and a body, or ``HANG``, which never
answers. A hanging request counts as *in flight* from the moment it was read in full until its
connection closes, and the server notes that the client closed it: that is how a test sees
that an abandoned call left nothing open (research R3).

Nothing leaves the machine and no key is ever needed.
"""

import asyncio
import contextlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from types import TracebackType
from typing import Any, Final, Self, cast


@dataclass(frozen=True)
class Reply:
    """One answer: a status and a body, sent as JSON unless ``body`` is text."""

    status: int = 200
    body: Mapping[str, Any] | str = field(default_factory=dict[str, Any])


class _Hang:
    """The reply that never comes."""


HANG: Final = _Hang()

type Scripted = Reply | _Hang


@dataclass(frozen=True)
class Received:
    """One request as the server read it."""

    method: str
    path: str
    headers: Mapping[str, str]
    """Header names in lower case."""
    body: Any
    """The parsed JSON body, or None when there was none."""


_REASONS: Final[Mapping[int, str]] = {200: "OK"}


class FakeProvider:
    """The server. Use it as an asynchronous context manager."""

    def __init__(self, script: Sequence[Scripted]) -> None:
        self._script = list(script)
        self._server: asyncio.Server | None = None
        self._handlers: set[asyncio.Task[None]] = set()
        self.handlers: set[asyncio.Task[object]] = set()
        """Every task the server itself ever ran a connection in, ended or not: its own, so a
        test that counts the tasks a call left behind can set them aside."""
        self.requests: list[Received] = []
        """Every request read in full, in order."""
        self.in_flight = 0
        """How many hanging requests are waiting now."""
        self.closed_by_client = 0
        """How many hanging requests ended because the client closed the connection."""

    @property
    def url(self) -> str:
        """Where the server answers."""
        assert self._server is not None, "the server is not started"
        port: int = self._server.sockets[0].getsockname()[1]
        return f"http://127.0.0.1:{port}"

    async def __aenter__(self) -> Self:
        self._server = await asyncio.start_server(self._accept, "127.0.0.1", 0)
        return self

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        assert self._server is not None
        self._server.close()
        for handler in list(self._handlers):
            handler.cancel()
        await asyncio.gather(*self._handlers, return_exceptions=True)
        await self._server.wait_closed()

    async def _accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        handler = asyncio.current_task()
        assert handler is not None
        self._handlers.add(handler)
        self.handlers.add(cast(asyncio.Task[object], handler))
        try:
            await self._serve(reader, writer)
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            self._handlers.discard(handler)
            writer.close()
            with contextlib.suppress(ConnectionError, asyncio.CancelledError):
                await writer.wait_closed()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        while True:
            head = await reader.readuntil(b"\r\n\r\n")
            request_line, *header_lines = head.decode("latin-1").split("\r\n")
            method, path, _ = request_line.split(" ", 2)
            headers: dict[str, str] = {}
            for line in header_lines:
                if line:
                    name, _, value = line.partition(":")
                    headers[name.strip().lower()] = value.strip()
            raw = await reader.readexactly(int(headers.get("content-length", "0")))
            self.requests.append(Received(method, path, headers, json.loads(raw) if raw else None))
            if not self._script:
                raise AssertionError(f"request {len(self.requests)} was sent, but none is scripted")
            scripted = self._script.pop(0)
            if isinstance(scripted, _Hang):
                self.in_flight += 1
                try:
                    if await reader.read(1) == b"":
                        self.closed_by_client += 1
                finally:
                    self.in_flight -= 1
                return
            body = scripted.body if isinstance(scripted.body, str) else json.dumps(scripted.body)
            payload = body.encode("utf-8")
            writer.write(
                (
                    f"HTTP/1.1 {scripted.status} {_REASONS.get(scripted.status, 'Scripted')}\r\n"
                    "content-type: application/json\r\n"
                    f"content-length: {len(payload)}\r\n\r\n"
                ).encode("latin-1")
                + payload
            )
            await writer.drain()
