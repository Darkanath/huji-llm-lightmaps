"""What the service holds in memory for its one user (data-model.md section 2; FR-050).

One ``Session``: the current map, that map's confirmed grid and that grid's trace, or none of
them. The images themselves are files of the shared store; here are their identifiers. A
restart loses the session.

The discard rules of the contract's CR-004 are the three methods: a new map discards the map
before it with its grid and trace; a new grid discards the trace; a new trace discards the
trace before it. The export is not held: it is built from the trace on request, so it goes
with it. A trace that is running blocks all three (``TraceRunning``); one that waits for its
stream to be opened, or has ended, blocks nothing.
"""

from dataclasses import dataclass
from typing import Protocol
from uuid import uuid4

from tracer.maps.grid import ConfirmedGrid
from tracer.maps.proposal import GridMeasurement


class TraceRunning(Exception):
    """A trace is running, so the map, the grid and the trace cannot be replaced."""


class HeldTrace(Protocol):
    """What the session needs of a trace."""

    @property
    def trace_id(self) -> str: ...

    @property
    def running(self) -> bool:
        """True from the opening of the stream until the trace has ended."""
        ...


@dataclass(frozen=True, slots=True)
class HeldMap:
    """A submitted map. The original image is in the store."""

    map_id: str
    file_name: str
    format: str
    """The id of the accepted format the content was recognised as."""
    width_px: int
    height_px: int
    original_image_id: str


@dataclass(frozen=True, slots=True)
class HeldGrid:
    """The confirmed grid of the current map and its working image in the store."""

    grid: ConfirmedGrid
    working_image_id: str
    """The original's own identifier when the grid needs no crop (FR-016)."""

    @property
    def working_width_px(self) -> int:
        return self.grid.columns * self.grid.cell_size_px

    @property
    def working_height_px(self) -> int:
        return self.grid.rows * self.grid.cell_size_px

    @property
    def cropped(self) -> bool:
        return not self.grid.exact


class Session[T: HeldTrace]:
    """The current map with its grid and trace. One per application."""

    def __init__(self) -> None:
        self._map: HeldMap | None = None
        self._grid: HeldGrid | None = None
        self._trace: T | None = None
        self._measurement: GridMeasurement | None = None

    @property
    def measurement(self) -> GridMeasurement | None:
        """The toolbox's measurement of the current map's grid; None until the proposal is
        asked for or a trace starts. It is of the original image, so it goes with the map
        and stays when a grid is confirmed."""
        return self._measurement

    def keep_measurement(self, map_id: str, measurement: GridMeasurement) -> None:
        """Keep the measurement of the map ``map_id``; of a map since replaced, nothing."""
        if self.map_with(map_id) is not None:
            self._measurement = measurement

    @property
    def map(self) -> HeldMap | None:
        return self._map

    @property
    def grid(self) -> HeldGrid | None:
        """The confirmed grid of the current map, or None."""
        return self._grid

    @property
    def trace(self) -> T | None:
        """The trace of the confirmed grid, in whatever state, or None."""
        return self._trace

    @property
    def trace_running(self) -> bool:
        """Whether a trace is doing work. A waiting or ended one is not running."""
        return self._trace is not None and self._trace.running

    def map_with(self, map_id: str) -> HeldMap | None:
        """The current map if this is its id. A discarded map is not found."""
        return self._map if self._map is not None and self._map.map_id == map_id else None

    def trace_with(self, trace_id: str) -> T | None:
        """The current trace if this is its id. A discarded trace is not found."""
        if self._trace is not None and self._trace.trace_id == trace_id:
            return self._trace
        return None

    def submit_map(
        self, *, file_name: str, format: str, width_px: int, height_px: int, original_image_id: str
    ) -> HeldMap:
        """Hold a new map, discarding the map before it with its grid and trace."""
        self._require_no_running_trace()
        self._map = HeldMap(
            map_id=uuid4().hex,
            file_name=file_name,
            format=format,
            width_px=width_px,
            height_px=height_px,
            original_image_id=original_image_id,
        )
        self._grid = None
        self._trace = None
        self._measurement = None
        return self._map

    def confirm_grid(self, grid: ConfirmedGrid, working_image_id: str) -> HeldGrid:
        """Hold the confirmed grid of the current map, discarding its trace."""
        if self._map is None:
            raise LookupError("there is no map to confirm a grid for")
        self._require_no_running_trace()
        self._grid = HeldGrid(grid=grid, working_image_id=working_image_id)
        self._trace = None
        return self._grid

    def hold_trace(self, trace: T) -> T:
        """Hold a new trace, discarding the trace before it."""
        if self._grid is None:
            raise LookupError("there is no confirmed grid to trace on")
        self._require_no_running_trace()
        self._trace = trace
        return trace

    def _require_no_running_trace(self) -> None:
        if self.trace_running:
            raise TraceRunning
