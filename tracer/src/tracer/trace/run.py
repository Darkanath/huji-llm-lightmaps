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
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal, NoReturn

from PIL import Image

from tracer.adapters.base import ModelAdapter, Picture, UserEntry
from tracer.agent.commit import DrawnDrafts
from tracer.agent.graph import Agent, Halted, run_graph
from tracer.agent.toolbox_actions import Supplied
from tracer.clock import Clock
from tracer.config import ModelSettings, Settings, TeamLimits
from tracer.contract.models import Counts, ModelRef, PhaseStarted
from tracer.maps.images import numbered_view
from tracer.maps.proposal import GridMeasurement, measure_grid
from tracer.session import HeldGrid, HeldMap
from tracer.store import Store
from tracer.team.actor import Actor, AgentName
from tracer.team.graph import run_team
from tracer.team.parts import Team, TeamPrompts
from tracer.team.tiles import Tile, cut, whole_map
from tracer.toolbox import Toolbox
from tracer.trace.calls import CANCELLED, COMPLETED, Calls, Ending, failed
from tracer.trace.committed import CommittedItems, ItemsOnTheMap
from tracer.trace.cost import CostMeter, contract_amount
from tracer.trace.events import EventQueue
from tracer.trace.items import MapItems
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


@dataclass(frozen=True, slots=True)
class TeamSetup:
    """What a trace of the team is given besides what every trace is: the team's prompts,
    the model of each agent (the user's, unless the configuration gives its role one of its
    own) and the adapter of an actor's model."""

    prompts: TeamPrompts
    models: Mapping[AgentName, ModelSettings]
    adapter_for: Callable[[Actor], ModelAdapter]


def _tiles(settings: Settings, grid: HeldGrid, segment_requested: bool) -> tuple[Tile, ...]:
    """The tiles of a trace of the team: the map cut with ``[tracer.team.segmented]`` when
    the start asked for it, which is one tile for a map no larger than a tile; the whole map
    as one tile otherwise (research R11)."""
    confirmed, max_px = grid.grid, settings.model_image_max_px
    if not segment_requested:
        return (whole_map(confirmed.columns, confirmed.rows, confirmed.cell_size_px, max_px),)
    segmented = settings.team.segmented
    return cut(
        confirmed.columns,
        confirmed.rows,
        size=segmented.tile_size_cells,
        overlap=segmented.tile_overlap_cells,
        cell_size_px=confirmed.cell_size_px,
        max_px=max_px,
    )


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
        team: TeamSetup | None = None,
        segment_requested: bool = False,
    ) -> None:
        """``prompts`` is the system prompt and each phase's, as ``read_prompts`` gives them.
        ``measurement`` is the grid measurement made for the proposal, if one was.
        ``record`` writes the trace record; it is called once, after the ending event.
        ``on_measured`` is told of a measurement made here. ``wall_clock`` gives the date
        of the start, which the injected clock does not know. ``drawn`` keeps what the model
        has drawn since its last commit (``tracer.agent.commit``); left out, nothing is drawn
        yet, as in every trace of the service. ``team`` is needed when ``[tracer].agent``
        says the team traces, and is not used otherwise. ``segment_requested`` is whether
        the start asked for the map to be cut into tiles; it is kept for the record."""
        if settings.agent == "team" and team is None:
            raise ValueError("the team traces, and the trace was given no team")
        self.trace_id = trace_id
        self._team_setup = team
        self.segment_requested = segment_requested
        self.team: Team | None = None
        """The team at work, once it started; none for the single agent."""
        self.tiles: tuple[Tile, ...] = ()
        """The tiles the team traces, known from the start; empty for the single agent."""
        self._drawn = DrawnDrafts() if drawn is None else drawn
        self.source: Source = source
        self.settings = settings
        self.model = model
        self.model_name = model_name
        """The name the workspace shows for the model."""
        self.map = map
        self.grid = grid
        self.measurement = measurement
        if settings.agent == "team":
            self.tiles = _tiles(settings, grid, segment_requested)
        self.events = EventQueue(trace_id)
        self.committed = CommittedItems(on_commit=self.events.emit_committed)
        self.items = MapItems(self.events, max_items=settings.max_committed_items)
        """The items on the map of a trace of the team; empty for the single agent."""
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
    def by_team(self) -> bool:
        """Whether the team traces, or the single agent (``[tracer].agent``)."""
        return self.settings.agent == "team"

    @property
    def team_models(self) -> Mapping[AgentName, ModelSettings]:
        """The model of each agent of the team; empty for the single agent."""
        return {} if self._team_setup is None else self._team_setup.models

    @property
    def placed(self) -> ItemsOnTheMap:
        """The items on the map, whoever traces: what the counts, the export and the record
        read."""
        return self.items if self.by_team else self.committed

    @property
    def failed_tiles(self) -> tuple[int, ...]:
        """The numbers of the tiles a conversation failed, in order; none for the single
        agent and before the team began."""
        if self.team is None:
            return ()
        return tuple(
            number
            for number, progress in self.team.progress.items()
            if progress.outcome == "failed"
        )

    @property
    def export_complete(self) -> bool:
        """Whether an export of this trace is the whole map: the trace completed and no tile
        failed. In every other case it is partial (spec FR-051; data-model.md section 11)."""
        completed = self._ending is not None and self._ending.kind == "completed"
        return completed and not self.failed_tiles

    @property
    def budget_cap(self) -> Decimal:
        """The most this trace may cost: the team's, or the single agent's."""
        return self.team_limits.budget_cap if self.by_team else self.settings.budget_cap

    @property
    def max_trace_seconds(self) -> float:
        """The longest this trace may run: the team's, or the single agent's."""
        if self.by_team:
            return self.team_limits.max_trace_seconds
        return self.settings.max_trace_seconds

    @property
    def team_limits(self) -> TeamLimits:
        """The cap and the time limit of a trace of the team: for a map cut into more than
        one tile, the segmented fixed part and one part per tile; the unsegmented pair
        otherwise, also when the start asked for tiles and the map is no larger than one
        (research R11)."""
        team = self.settings.team
        tiles = len(self.tiles)
        return team.segmented.limits(tiles) if tiles > 1 else team.unsegmented

    @property
    def steps(self) -> int:
        """How many times a model was called, retries of one call not counted. A conversation
        of the team counts its own steps, so a step is told by who made the call as well."""
        return len({(call.actor, call.step) for call in self.calls.model})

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
        """How many items of each kind are on the map."""
        placed = self.placed
        return Counts(
            walls=len(placed.walls), portals=len(placed.portals), lights=len(placed.lights)
        )

    def reason(self) -> Reason | None:
        """The reason of a failed or capped ending, with the configured limit put in; None
        for any other ending and while none is decided."""
        if self._ending is None or self._ending.cause is None:
            return None
        cause, settings = self._ending.cause, self.settings
        if cause is Cause.CAP:
            return reason_for(cause, float(self.budget_cap), settings.currency)
        limits: dict[Cause, float] = {
            Cause.STEP_LIMIT: self._step_limit(),
            Cause.MOST_COMMITTED_ITEMS: settings.max_committed_items,
            Cause.TOTAL_TIME_LIMIT: self.max_trace_seconds,
        }
        return reason_for(cause, limits.get(cause))

    def _step_limit(self) -> int:
        """The step limit a trace can end by: the single agent's, or, for the team, that of
        the conversation that can end a trace by its steps (the brief until it is written,
        then the final check)."""
        if not self.by_team:
            return self.settings.step_limit
        team = self.settings.team
        brief_written = self.team is not None and self.team.brief is not None
        return team.final_check_steps if brief_written else team.steps_per_conversation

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
        await self._clock.wait_until(self.started_at + self.max_trace_seconds)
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
        if self._team_setup is not None and self.by_team:
            await self._work_as_team(self._team_setup)
            return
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

    async def _work_as_team(self, setup: TeamSetup) -> None:
        """The team's trace of the tiles cut at the start, within the limits that go with
        how many there are."""
        settings, grid = self.settings, self.grid
        self.team = Team(
            settings=settings,
            limits=self.team_limits,
            models=dict(setup.models),
            adapter_for=setup.adapter_for,
            toolbox=self._toolbox,
            store=self._store,
            clock=self._clock,
            events=self.events,
            items=self.items,
            cost=self.cost,
            calls=self.calls,
            supplied=Supplied(
                grid.working_image_id, grid.grid.cell_size_px, settings.light, settings.portal
            ),
            columns=grid.grid.columns,
            rows=grid.grid.rows,
            tiles=self.tiles,
            prompts=setup.prompts,
            halt=self._halt,
        )
        await run_team(self.team)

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
