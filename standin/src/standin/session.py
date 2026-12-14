"""What the stand-in holds, in memory, for its one user (data-model.md, section 4).

A ``Session`` holds the current map, that map's confirmed grid and that grid's trace, or
none of them. Nothing is written to disk. This module knows no request and no response: the
application asks it questions and turns its exceptions into the contract's refusals.

The discard rules of CR-004 are the three methods of ``Session``: a new map discards the
map before it with its grid and trace; a new grid discards the trace; a new trace discards
the trace before it. The export is not held: it is read from the trace, so it goes with it.

A trace is ``waiting`` until its stream is opened, ``running`` while its events are played,
and ``ended`` after. A waiting trace does no work and blocks nothing: the next start, grid
or map replaces it. A running trace blocks all three, with ``TraceRunning``. A stream is
opened once (CR-010).
"""

from dataclasses import dataclass
from typing import Literal
from uuid import uuid4

from standin import config
from standin.grid import UsableGrid

type TraceState = Literal["waiting", "running", "ended"]
type Ending = Literal["completed", "failed", "capped", "cancelled", "dropped"]
"""How a trace ended: with the ending event of that name, or ``dropped`` when the reader of
its stream went away and nothing was sent (CR-010)."""
type ItemKind = Literal["wall", "portal", "light"]


class TraceRunning(Exception):
    """A trace is running, so the map, the grid and the trace cannot be replaced."""


class NoMap(Exception):
    """There is no map to confirm a grid for."""


class GridNotConfirmed(Exception):
    """There is no confirmed grid to start a trace on."""


class StreamAlreadyOpened(Exception):
    """The trace's stream was opened before. A trace cannot be rejoined (CR-010)."""


class TraceNotRunning(Exception):
    """Only a running trace places items and ends."""


@dataclass(frozen=True, slots=True)
class Map:
    """A submitted map: the original image, as received."""

    map_id: str
    file_name: str
    data: bytes
    """The file's bytes."""
    format: str
    """The id of the accepted format the content was recognised as."""
    width: int
    height: int
    """The original image's size, in pixels."""


@dataclass(frozen=True, slots=True)
class Grid:
    """The confirmed grid of the current map."""

    confirmed: UsableGrid
    cropped: bytes | None
    """The working image when the grid needed a crop; None when it is the original."""


class Trace:
    """One trace: its state, what it has placed and how it ended.

    Read by the application, changed only through the methods: the request for the stream
    calls ``open_stream``, the player ``place``, ``remove`` and ``end``; a cancel request calls
    ``request_cancel``.
    """

    def __init__(self, trace_id: str, model: config.Model) -> None:
        self._trace_id = trace_id
        self._model = model
        self._state: TraceState = "waiting"
        self._placed: dict[ItemKind, int] = {"wall": 0, "portal": 0, "light": 0}
        self._stream_opened = False
        self._cancel_requested = False
        self._ending: Ending | None = None

    @property
    def trace_id(self) -> str:
        return self._trace_id

    @property
    def model(self) -> config.Model:
        """The configured model the trace was started with."""
        return self._model

    @property
    def state(self) -> TraceState:
        return self._state

    @property
    def walls(self) -> int:
        """Wall segments on the map: placed and not removed."""
        return self._placed["wall"]

    @property
    def portals(self) -> int:
        return self._placed["portal"]

    @property
    def lights(self) -> int:
        """Light sources on the map: placed and not removed."""
        return self._placed["light"]

    @property
    def placed_anything(self) -> bool:
        """False: nothing is on the map, so there is nothing to export (FR-093, CR-013)."""
        return any(self._placed.values())

    @property
    def stream_opened(self) -> bool:
        """Whether the stream was ever opened. It stays true after the trace ends."""
        return self._stream_opened

    @property
    def cancel_requested(self) -> bool:
        """The flag the player checks between events."""
        return self._cancel_requested

    @property
    def ending(self) -> Ending | None:
        """How the trace ended; None until it has."""
        return self._ending

    @property
    def complete(self) -> bool:
        """Whether the trace ended with ``completed``. An export of any other is partial."""
        return self._ending == "completed"

    def open_stream(self) -> None:
        """The stream is opened: a waiting trace starts running. A second time is refused."""
        if self._stream_opened:
            raise StreamAlreadyOpened(self._trace_id)
        self._stream_opened = True
        self._state = "running"

    def place(self, kind: ItemKind) -> None:
        """Count one item the running trace has placed."""
        self._require_running()
        self._placed[kind] += 1

    def remove(self, kind: ItemKind) -> None:
        """One item the running trace placed has left the map (contract 1.1.0, CR-012)."""
        self._require_running()
        if self._placed[kind] == 0:
            raise ValueError(f"{self._trace_id} has no {kind} on the map to remove")
        self._placed[kind] -= 1

    def request_cancel(self) -> None:
        """Ask the trace to stop. Kept for a waiting trace; nothing to do for an ended one."""
        if self._state != "ended":
            self._cancel_requested = True

    def end(self, ending: Ending) -> None:
        """The running trace has ended, this way. What it placed is kept."""
        self._require_running()
        self._state = "ended"
        self._ending = ending

    def _require_running(self) -> None:
        if self._state != "running":
            raise TraceNotRunning(f"{self._trace_id} is {self._state}")


class Session:
    """The current map with its grid and trace. One per process."""

    def __init__(self) -> None:
        self._map: Map | None = None
        self._grid: Grid | None = None
        self._trace: Trace | None = None

    @property
    def map(self) -> Map | None:
        return self._map

    @property
    def grid(self) -> Grid | None:
        """The confirmed grid of the current map, or None."""
        return self._grid

    @property
    def trace(self) -> Trace | None:
        """The trace of the confirmed grid, in whatever state, or None."""
        return self._trace

    @property
    def trace_running(self) -> bool:
        """Whether a trace is playing its events. A waiting or ended one is not running."""
        return self._trace is not None and self._trace.state == "running"

    def map_with(self, map_id: str) -> Map | None:
        """The current map if this is its id. A discarded map is not found."""
        return self._map if self._map is not None and self._map.map_id == map_id else None

    def trace_with(self, trace_id: str) -> Trace | None:
        """The current trace if this is its id. A discarded trace is not found."""
        if self._trace is not None and self._trace.trace_id == trace_id:
            return self._trace
        return None

    def submit_map(
        self, *, file_name: str, data: bytes, format: str, width: int, height: int
    ) -> Map:
        """Hold a new map, discarding the map before it with its grid and trace (CR-004)."""
        self._require_no_running_trace()
        self._map = Map(
            map_id=uuid4().hex,
            file_name=file_name,
            data=data,
            format=format,
            width=width,
            height=height,
        )
        self._grid = None
        self._trace = None
        return self._map

    def confirm_grid(self, confirmed: UsableGrid, *, cropped: bytes | None) -> Grid:
        """Hold the confirmed grid of the current map, discarding its trace (CR-004)."""
        if self._map is None:
            raise NoMap
        self._require_no_running_trace()
        self._grid = Grid(confirmed=confirmed, cropped=cropped)
        self._trace = None
        return self._grid

    def start_trace(self, model: config.Model) -> Trace:
        """Hold a new, waiting trace, discarding the trace before it (CR-004)."""
        if self._grid is None:
            raise GridNotConfirmed
        self._require_no_running_trace()
        self._trace = Trace(uuid4().hex, model)
        return self._trace

    def _require_no_running_trace(self) -> None:
        if self._trace is not None and self._trace.state == "running":
            raise TraceRunning(self._trace.trace_id)
