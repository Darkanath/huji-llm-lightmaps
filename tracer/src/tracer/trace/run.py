"""One trace, from its start to its one ending (task T023; plan.md "Events, endings and
limits"; data-model.md "Trace" and section 6).

```text
started ──(stream opened)──▶ running ──▶ completed | cancelled | failed | capped
   └──(cancel)── reported as cancelled when the stream is opened
```

- ``started``: made by "start a trace". No work is done and nothing is spent (FR-020).
- ``running``: from ``open()``, called when the trace's stream is opened. One task runs the
  agent: the grid measurement if none was made, the first view of the map, then the graph.
  A second task waits on the injected clock for the limit on total time (FR-086).
- The four endings are final.

**One stop mechanism.** The ending of a trace is decided once, by whoever asks first:

- ``stop(ending)``, from outside the agent: the cancel route, the stream route when its
  reader goes away, the limit on total time. It decides the ending and cancels the agent's
  task, which abandons a model call, a retry pause or a toolbox call in flight.
- the agent's nodes, through ``Agent.halt``: a limit, the cap, a provider or the toolbox
  failing, output that stays unusable. It decides the ending and leaves the graph.
- the graph running to its end: completed.

All three go through ``_decide``, where the first wins and every later one changes nothing.
The agent's task then emits the one ending event, sets the final state and has the record
written, in that order and without waiting on anything, so a stop cannot interrupt it.

What a trace committed is kept whatever its ending (FR-049): the committed items live here
and are read by the export.
"""

import asyncio
import io
import logging
import traceback
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, NoReturn

from PIL import Image

from tracer.adapters.base import ModelAdapter, Picture, UserEntry
from tracer.agent.commit import DrawnDrafts
from tracer.agent.graph import Agent, Halted, run_graph
from tracer.agent.toolbox_actions import Supplied
from tracer.clock import Clock
from tracer.config import ModelSettings, Settings
from tracer.contract.models import Counts, ModelRef, PhaseStarted
from tracer.maps.images import numbered_view
from tracer.maps.proposal import GridMeasurement, measure_grid
from tracer.session import HeldGrid, HeldMap
from tracer.store import Store
from tracer.toolbox import Toolbox
from tracer.trace.calls import CANCELLED, COMPLETED, Calls, Ending, failed
from tracer.trace.committed import CommittedItems
from tracer.trace.cost import CostMeter, contract_amount
from tracer.trace.events import EventQueue
from tracer.trace.reasons import Cause, Reason, reason_for

log = logging.getLogger("tracer.trace")

type State = Literal["started", "running", "completed", "cancelled", "failed", "capped"]
type Source = Literal["screen", "command_line"]


class StreamAlreadyOpened(Exception):
    """The trace's stream was opened before: a trace cannot be joined again (FR-048)."""


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _first_view(working_image: bytes, grid: HeldGrid, max_px: int) -> UserEntry:
    """The whole working image with its grid and numbered edges, for the model only: it is
    not stored, not sent to the screen and not exported (research R8)."""
    with Image.open(io.BytesIO(working_image)) as image:
        image.load()
        view = numbered_view(
            image, grid.grid.columns, grid.grid.rows, grid.grid.cell_size_px, max_px
        )
    out = io.BytesIO()
    view.image.save(out, format="PNG")
    return UserEntry(text=view.text, images=(Picture("image/png", out.getvalue()),))


def _raised_at(error: BaseException) -> str:
    """Where ``error`` was raised: the frames of its traceback, outermost first, each as
    ``file:line in function``. Frames only: neither the error's message nor a line of source
    is in it, and an error it was raised from is not followed."""
    frames = traceback.extract_tb(error.__traceback__)
    if not frames:
        return "an unknown place"
    return " > ".join(f"{Path(f.filename).name}:{f.lineno} in {f.name}" for f in frames)


class TraceRun:
    """One trace: its parts, its state and its ending."""

    def __init__(
        self,
        *,
        trace_id: str,
        source: Source,
        settings: Settings,
        model: ModelSettings,
        model_name: str,
        prompts: tuple[str, tuple[str, ...]],
        adapter: ModelAdapter,
        toolbox: Toolbox,
        store: Store,
        clock: Clock,
        map: HeldMap,
        grid: HeldGrid,
        measurement: GridMeasurement | None,
        record: Callable[["TraceRun"], None],
        on_measured: Callable[[GridMeasurement], None] | None = None,
        wall_clock: Callable[[], datetime] = _utc_now,
        drawn: DrawnDrafts | None = None,
    ) -> None:
        """``prompts`` is the system prompt and each phase's, as ``read_prompts`` gives them.
        ``measurement`` is the grid measurement made for the proposal, if one was.
        ``record`` writes the trace record; it is called once, after the ending event.
        ``on_measured`` is told of a measurement made here. ``wall_clock`` gives the date
        of the start, which the injected clock does not know. ``drawn`` keeps what the model
        has drawn since its last commit (``tracer.agent.commit``); left out, nothing is drawn
        yet, as in every trace of the service."""
        self.trace_id = trace_id
        self._drawn = DrawnDrafts() if drawn is None else drawn
        self.source: Source = source
        self.settings = settings
        self.model = model
        self.model_name = model_name
        """The name the workspace shows for the model."""
        self.map = map
        self.grid = grid
        self.measurement = measurement
        self.events = EventQueue(trace_id)
        self.committed = CommittedItems(on_commit=self.events.emit_committed)
        self.cost = CostMeter()
        self.calls = Calls()
        self.state: State = "started"
        self.stream_opened = False
        self.started_at: float | None = None
        """The clock's time when the agent started; None until then."""
        self.ended_at: float | None = None
        self.started_wall: datetime | None = None
        """The date and time of the start, in UTC."""
        self._prompts = prompts
        self._adapter = adapter
        self._toolbox = toolbox
        self._store = store
        self._clock = clock
        self._record = record
        self._on_measured = on_measured
        self._wall_clock = wall_clock
        self._ending: Ending | None = None
        self._task: asyncio.Task[None] | None = None
        self._deadline: asyncio.Task[None] | None = None
        self._ended = asyncio.Event()

    # --- what is read of a trace --------------------------------------------------------------

    @property
    def running(self) -> bool:
        """True from the opening of the stream until the trace has ended: "a trace is
        running" in the contract's refusals."""
        return self.state == "running"

    @property
    def ended(self) -> bool:
        """True once the trace is in one of its four final states."""
        return self.state not in ("started", "running")

    @property
    def ending(self) -> Ending | None:
        """How the trace ended, or will once its task has unwound; None until decided."""
        return self._ending

    @property
    def steps(self) -> int:
        """How many times the model was called, retries of one call not counted."""
        return max((call.step for call in self.calls.model), default=0)

    @property
    def phases_reached(self) -> int:
        """How many phases were reported to the screen."""
        return sum(isinstance(event, PhaseStarted) for event in self.events.events)

    @property
    def elapsed_seconds(self) -> float:
        """From the agent's start to its end, or to now while it runs; 0 before it starts."""
        if self.started_at is None:
            return 0.0
        end = self._clock.now() if self.ended_at is None else self.ended_at
        return end - self.started_at

    @property
    def counts(self) -> Counts:
        """How many items of each kind are committed."""
        committed = self.committed
        return Counts(
            walls=len(committed.walls), portals=len(committed.portals), lights=len(committed.lights)
        )

    def reason(self) -> Reason | None:
        """The reason of a failed or capped ending, with the configured limit put in; None
        for any other ending and while none is decided."""
        if self._ending is None or self._ending.cause is None:
            return None
        cause, settings = self._ending.cause, self.settings
        if cause is Cause.CAP:
            return reason_for(cause, float(settings.budget_cap), settings.currency)
        limits: dict[Cause, float] = {
            Cause.STEP_LIMIT: settings.step_limit,
            Cause.MOST_COMMITTED_ITEMS: settings.max_committed_items,
            Cause.TOTAL_TIME_LIMIT: settings.max_trace_seconds,
        }
        return reason_for(cause, limits.get(cause))

    async def wait(self) -> None:
        """Return once the trace has ended: the ending event emitted, the record written."""
        await self._ended.wait()

    # --- opening and stopping -----------------------------------------------------------------

    def open(self) -> None:
        """The trace's stream is opened: start the agent (FR-020). Once only.

        A trace cancelled before this moment ends here as cancelled, having done nothing.
        """
        if self.stream_opened:
            raise StreamAlreadyOpened(self.trace_id)
        self.stream_opened = True
        if self._ending is not None:
            self._emit_ending()
            self.state = self._ending.kind
            self._ended.set()
            return
        self.state = "running"
        self.started_at = self._clock.now()
        self.started_wall = self._wall_clock()
        self._task = asyncio.ensure_future(self._run())
        self._deadline = asyncio.ensure_future(self._total_time())

    def stop(self, ending: Ending) -> None:
        """End the trace as ``ending`` unless its ending is already decided: the first call
        wins. The agent's task is cancelled, which abandons whatever call is in flight; the
        task then emits the ending event and has the record written."""
        if not self._decide(ending):
            return
        if self._task is not None and not self._task.done():
            self._task.cancel()

    def _decide(self, ending: Ending) -> bool:
        """Set the ending if none is set. True when this call set it."""
        if self._ending is not None:
            return False
        self._ending = ending
        return True

    def _halt(self, ending: Ending) -> NoReturn:
        """What the agent's nodes call to end the trace from inside the graph."""
        self._decide(ending)
        raise Halted

    # --- the two tasks ------------------------------------------------------------------------

    async def _total_time(self) -> None:
        assert self.started_at is not None
        await self._clock.wait_until(self.started_at + self.settings.max_trace_seconds)
        self.stop(failed(Cause.TOTAL_TIME_LIMIT))

    async def _run(self) -> None:
        try:
            await self._work()
        except Halted:
            pass  # A node decided the ending.
        except asyncio.CancelledError:
            if self._ending is None:
                # Cancelled by something other than ``stop``: the service is shutting down.
                self._decide(CANCELLED)
                self._finish()
                raise
        except Exception as error:
            # The kind of the error and where it was raised are logged, and not its message:
            # an error nobody foresaw may quote anything, a key included (FR-045). Nothing
            # of it goes into an event, an answer or the record.
            log.error(
                "trace %s stopped by an unexpected error: %s, raised at %s",
                self.trace_id,
                type(error).__name__,
                _raised_at(error),
            )
            self._decide(failed(Cause.UNEXPECTED))
        else:
            self._decide(COMPLETED)
        self._finish()

    async def _work(self) -> None:
        settings, grid = self.settings, self.grid
        if self.measurement is None or self.measurement.status == "unavailable":
            self.measurement = await measure_grid(
                self._toolbox, self.map.original_image_id, settings.snap_tolerance_cells
            )
            if self._on_measured is not None:
                self._on_measured(self.measurement)
        working_image = await asyncio.to_thread(self._store.read_image, grid.working_image_id)
        first_view = await asyncio.to_thread(
            _first_view, working_image, grid, settings.model_image_max_px
        )
        system_prompt, phase_prompts = self._prompts
        agent = Agent(
            settings=settings,
            model=self.model,
            adapter=self._adapter,
            toolbox=self._toolbox,
            store=self._store,
            clock=self._clock,
            events=self.events,
            committed=self.committed,
            cost=self.cost,
            calls=self.calls,
            supplied=Supplied(
                grid.working_image_id, grid.grid.cell_size_px, settings.light, settings.portal
            ),
            columns=grid.grid.columns,
            rows=grid.grid.rows,
            system_prompt=system_prompt,
            phase_prompts=phase_prompts,
            halt=self._halt,
            drawn=self._drawn,
        )
        await run_graph(agent, first_view)

    # --- the ending ---------------------------------------------------------------------------

    def _finish(self) -> None:
        """Emit the one ending event, set the final state, have the record written. Nothing
        here waits, so nothing can interrupt it."""
        assert self._ending is not None
        self.ended_at = self._clock.now()
        if self._deadline is not None:
            self._deadline.cancel()
        self._emit_ending()
        self.state = self._ending.kind
        log.info("trace %s ended as %s", self.trace_id, self._ending.kind)
        try:
            self._record(self)
        except Exception as error:
            # A record that cannot be written changes nothing else (data-model.md section 8).
            log.error(
                "the record of trace %s was not written: %s", self.trace_id, type(error).__name__
            )
        self._ended.set()

    def _emit_ending(self) -> None:
        ending = self._ending
        assert ending is not None
        counts = self.counts
        if self.started_at is None:
            # Cancelled before the agent started: nothing was done and nothing was spent.
            self.events.emit_cancelled(counts)
            return
        elapsed = self.elapsed_seconds
        cost = contract_amount(self.cost.total, self.settings.currency)
        reason = self.reason()
        if ending.kind == "completed":
            model = ModelRef(id=self.model.id, name=self.model_name)
            self.events.emit_completed(counts, elapsed, cost, model)
        elif ending.kind == "cancelled":
            self.events.emit_cancelled(counts, elapsed, cost)
        elif ending.kind == "capped":
            assert reason is not None
            self.events.emit_capped(reason.text, counts, elapsed, cost)
        else:
            assert reason is not None and reason.kind is not None
            self.events.emit_failed(reason.kind, reason.text, counts, elapsed, cost)
