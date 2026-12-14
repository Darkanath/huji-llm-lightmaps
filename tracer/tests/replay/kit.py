"""An agent with everything around it, for tests of the graph (task T022). Test code only.

``build`` gives the graph's ``Agent`` over a small map in a temporary store, a replay adapter
playing the test's turns, a fake toolbox and a hand clock, and keeps hold of each. ``play``
runs the graph to its end, moving the clock on whenever the graph waits on it.
"""

import asyncio
import io
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import NoReturn, cast

from PIL import Image

from tests.replay.adapter import ReplayAdapter, Reply, Script
from tests.replay.clock import HandClock
from tests.replay.scripted import ConversationKey, Scripts
from tests.replay.service import image_bytes, replay_entries, settings_for
from tests.replay.toolbox import FakeToolbox
from tracer.adapters.base import Picture, UserEntry
from tracer.adapters.registry import AdapterEntry
from tracer.agent.commit import DrawnDrafts
from tracer.agent.graph import Agent, Halted, read_prompts
from tracer.agent.toolbox_actions import Supplied
from tracer.config import RoleName, Settings
from tracer.contract.models import Reasoning, ToolCall
from tracer.maps.grid import ConfirmedGrid
from tracer.maps.proposal import GridMeasurement
from tracer.session import HeldGrid, HeldMap
from tracer.store import Store
from tracer.team.parts import AGENTS, Team, read_team_prompts
from tracer.team.tiles import Tile, whole_map
from tracer.trace.calls import Calls, Ending
from tracer.trace.committed import CommittedItems, Portal, Wall
from tracer.trace.cost import CostMeter
from tracer.trace.events import Event, EventQueue
from tracer.trace.items import MapItems
from tracer.trace.run import TraceRun

WIDTH, HEIGHT, COLUMNS, ROWS, CELL = 400, 300, 4, 3, 100
"""The map of these tests: four columns and three rows of 100 pixels."""

FIRST_VIEW = UserEntry(
    text="This is the whole map.",
    images=(Picture("image/png", image_bytes(40, 30)),),
)


@dataclass
class Kit:
    """An agent and what a test looks at afterwards."""

    agent: Agent
    adapter: ReplayAdapter
    toolbox: FakeToolbox
    clock: HandClock
    store: Store
    endings: list[Ending] = field(default_factory=list[Ending])
    """What ``halt`` was called with. At most one: the graph is left at the first."""

    @property
    def settings(self) -> Settings:
        return self.agent.settings

    @property
    def events(self) -> tuple[Event, ...]:
        return self.agent.events.events

    def of[T](self, kind: type[T]) -> list[T]:
        """The events of one kind, in order."""
        return [event for event in self.events if isinstance(event, kind)]

    @property
    def feed(self) -> list[tuple[str, ...]]:
        """The feed lines in order: ("reasoning", text) or ("tool_call", tool, outcome)."""
        lines: list[tuple[str, ...]] = []
        for event in self.events:
            if isinstance(event, Reasoning):
                lines.append(("reasoning", event.text))
            elif isinstance(event, ToolCall):
                lines.append(("tool_call", event.tool, event.outcome))
        return lines


class EveryDraftSeen(DrawnDrafts):
    """In place of the record of drawn drafts, for tests that are not about looking before
    committing: every wall and portal counts as drawn and looked at, so a script may commit
    without drawing first. The rule itself is tested with the real record
    (``look_first=True``), and the scripted model and the tests through the service's
    requests always run under it."""

    def seen_before(self, step: int, item: Wall | Portal) -> bool:
        return True


def build(
    tmp_path: Path,
    script: Script,
    *,
    prompts_dir: Path | None = None,
    look_first: bool = False,
    **changes: object,
) -> Kit:
    """The agent for ``script``, with ``changes`` to the committed ``[tracer]`` settings.
    With ``look_first`` the agent holds commits to the rule of ``tracer.agent.commit`` as the
    service does; without it every draft counts as seen (``EveryDraftSeen``)."""
    clock = HandClock()
    entries, adapter = replay_entries(script, clock)
    settings = settings_for(tmp_path, entries, prompts_dir=prompts_dir, **changes)
    store = Store(tmp_path / "store")
    working_image_id = store.write_image(image_bytes(WIDTH, HEIGHT))
    events = EventQueue("trace-of-the-test")
    system_prompt, phase_prompts = read_prompts(settings)
    endings: list[Ending] = []

    def halt(ending: Ending) -> NoReturn:
        endings.append(ending)
        raise Halted

    agent = Agent(
        settings=settings,
        model=settings.models[0],
        adapter=adapter,
        toolbox=FakeToolbox(store, clock),
        store=store,
        clock=clock,
        events=events,
        committed=CommittedItems(on_commit=events.emit_committed),
        cost=CostMeter(),
        calls=Calls(),
        supplied=Supplied(working_image_id, CELL, settings.light, settings.portal),
        columns=COLUMNS,
        rows=ROWS,
        system_prompt=system_prompt,
        phase_prompts=phase_prompts,
        halt=halt,
        drawn=DrawnDrafts() if look_first else EveryDraftSeen(),
    )
    toolbox = agent.toolbox
    assert isinstance(toolbox, FakeToolbox)
    return Kit(agent, adapter, toolbox, clock, store, endings)


async def play[T](work: Awaitable[T], clock: HandClock, *, tick: float = 1.0) -> T:
    """Run ``work`` to its end. Whenever it waits on the clock, the clock moves on by ``tick``
    seconds. More than a minute of real time fails the test."""
    task = asyncio.ensure_future(work)
    loop = asyncio.get_running_loop()
    give_up = loop.time() + 60.0
    try:
        while not task.done():
            for _ in range(20):
                await asyncio.sleep(0)
            if task.done():
                break
            if clock.sleepers:
                clock.advance(tick)
            else:
                await asyncio.sleep(0.001)  # work in a thread: an image read or written
            if loop.time() > give_up:
                raise AssertionError("the work did not end")
    finally:
        if not task.done():
            task.cancel()
    return await task


def picture_size(picture: Picture) -> tuple[int, int]:
    return Image.open(io.BytesIO(picture.data)).size


# --- a whole trace run (T023) -----------------------------------------------------------------


@dataclass
class RunKit:
    """A trace run and what a test looks at afterwards."""

    run: TraceRun
    adapter: ReplayAdapter
    toolbox: FakeToolbox
    clock: HandClock
    store: Store
    settings: Settings
    records: list[TraceRun] = field(default_factory=list[TraceRun])
    """Every run the record's writer was given."""
    measured: list[GridMeasurement] = field(default_factory=list[GridMeasurement])

    @property
    def events(self) -> tuple[Event, ...]:
        return self.run.events.events

    def of[T](self, kind: type[T]) -> list[T]:
        return [event for event in self.events if isinstance(event, kind)]

    @property
    def types(self) -> list[str]:
        return [event.type for event in self.events]


FOUND = GridMeasurement("found", "detected", 100.0, (0.0, 0.0), (0.0, 0.0), False, 0.9)
"""A measurement already made, so that a run asks the toolbox for none."""


def build_run(
    tmp_path: Path,
    script: Script,
    *,
    measurement: GridMeasurement | None = FOUND,
    record: Callable[[TraceRun], None] | None = None,
    wall_clock: Callable[[], datetime] | None = None,
    look_first: bool = False,
    **changes: object,
) -> RunKit:
    """A trace run for ``script`` over the map of these tests, not yet opened. ``look_first``
    is as for ``build``."""
    clock = HandClock()
    entries, adapter = replay_entries(script, clock)
    settings = settings_for(tmp_path, entries, prompts_dir=None, **changes)
    store = Store(tmp_path / "store")
    image_id = store.write_image(image_bytes(WIDTH, HEIGHT))
    toolbox = FakeToolbox(store, clock)
    model = settings.models[0]
    records: list[TraceRun] = []
    measured: list[GridMeasurement] = []
    run = TraceRun(
        trace_id="trace-of-the-test",
        source="screen",
        settings=settings,
        model=model,
        model_name="The model's name",
        prompts=read_prompts(settings),
        adapter=adapter,
        toolbox=toolbox,
        store=store,
        clock=clock,
        map=HeldMap("map-1", "hall.png", "png", WIDTH, HEIGHT, image_id),
        grid=HeldGrid(ConfirmedGrid(COLUMNS, ROWS, CELL, 0, 0), image_id),
        measurement=measurement,
        record=records.append if record is None else record,
        on_measured=measured.append,
        wall_clock=(lambda: datetime.now(UTC)) if wall_clock is None else wall_clock,
        drawn=DrawnDrafts() if look_first else EveryDraftSeen(),
    )
    return RunKit(run, adapter, toolbox, clock, store, settings, records, measured)


async def settle(turns: int = 50) -> None:
    """Let every task that can run without the clock run."""
    for _ in range(turns):
        await asyncio.sleep(0)


async def until(condition: Callable[[], bool], *, seconds: float = 10.0) -> None:
    """Wait, in real time, until ``condition()``; fail the test when it never holds."""
    loop = asyncio.get_running_loop()
    give_up = loop.time() + seconds
    while not condition():
        if loop.time() > give_up:
            raise AssertionError("the condition never held")
        await asyncio.sleep(0.001)


async def play_run(kit: RunKit, *, tick: float = 1.0) -> None:
    """Open the run and let it go to its end, moving the clock on by ``tick`` seconds
    whenever the run waits on it. The limit on total time always waits on the clock, so the
    clock moves only when something besides it waits."""
    kit.run.open()
    ended = asyncio.ensure_future(kit.run.wait())
    loop = asyncio.get_running_loop()
    give_up = loop.time() + 60.0
    while not ended.done():
        await settle(20)
        if ended.done():
            break
        if kit.clock.sleepers > 1:
            kit.clock.advance(tick)
        else:
            await asyncio.sleep(0.001)
        if loop.time() > give_up:
            ended.cancel()
            raise AssertionError("the run did not end")
    await ended


# --- a team and what is around it (orchestrated trace, task T030) -----------------------------


@dataclass
class TeamKit:
    """A team over the map of these tests and what a test looks at afterwards."""

    team: Team
    scripts: Scripts
    toolbox: FakeToolbox
    clock: HandClock
    store: Store
    endings: list[Ending] = field(default_factory=list[Ending])

    @property
    def settings(self) -> Settings:
        return self.team.settings

    @property
    def events(self) -> tuple[Event, ...]:
        return self.team.events.events

    def of[T](self, kind: type[T]) -> list[T]:
        return [event for event in self.events if isinstance(event, kind)]

    @property
    def types(self) -> list[str]:
        return [event.type for event in self.events]

    @property
    def feed(self) -> list[tuple[str, ...]]:
        """The feed lines in order: ("reasoning", text) or ("tool_call", tool, request
        summary, outcome)."""
        lines: list[tuple[str, ...]] = []
        for event in self.events:
            if isinstance(event, Reasoning):
                lines.append(("reasoning", event.text))
            elif isinstance(event, ToolCall):
                lines.append(("tool_call", event.tool, event.request_summary, event.outcome))
        return lines

    @property
    def ids(self) -> list[str]:
        """The identifiers of the items on the map, in order."""
        return [item.id for item in self.team.items.items]


def team_settings(
    tmp_path: Path,
    entries: Mapping[str, AdapterEntry] | None = None,
    *,
    team: Mapping[str, object] | None = None,
    tools: Mapping[str, tuple[str, ...]] | None = None,
    loaded: Mapping[str, object] | None = None,
    **changes: object,
) -> Settings:
    """The committed settings with ``changes`` to ``[tracer]``, ``team`` to ``[tracer.team]``
    and ``tools`` to the toolbox actions of a seat (``walls``, ..., ``final_check``).
    ``loaded`` changes settings of ``[tracer]`` after the file is loaded, for values the
    checks at start refuse beside the committed ones (a feed of a dozen lines)."""
    settings = settings_for(tmp_path, entries, prompts_dir=None, **changes)
    settings = replace(settings, **(loaded or {}))  # pyright: ignore[reportArgumentType]
    changed = replace(settings.team, **(team or {}))  # pyright: ignore[reportArgumentType]
    for seat, names in (tools or {}).items():
        if seat == "final_check":
            orchestrator = replace(changed.orchestrator, tools_final_check=names)
            changed = replace(changed, orchestrator=orchestrator)
        else:
            role = cast(RoleName, seat)
            changed = replace(changed, **{seat: replace(changed.role(role), tools=names)})  # pyright: ignore[reportArgumentType]
    return replace(settings, team=changed)


def build_team(
    tmp_path: Path,
    scripts: Mapping[ConversationKey, Sequence[Reply]],
    *,
    tiles: Sequence[Tile] | None = None,
    team: Mapping[str, object] | None = None,
    tools: Mapping[str, tuple[str, ...]] | None = None,
    loaded: Mapping[str, object] | None = None,
    image: bytes | None = None,
    cell: int = CELL,
    toolbox: Callable[[Store, HandClock], FakeToolbox] = FakeToolbox,
    **changes: object,
) -> TeamKit:
    """A team for ``scripts`` over the map of these tests: one tile, the whole map, unless
    ``tiles`` are given. ``image`` is another map, of whole cells of ``cell`` pixels;
    ``toolbox`` makes another fake toolbox."""
    clock = HandClock()
    settings = team_settings(tmp_path, None, team=team, tools=tools, loaded=loaded, **changes)
    store = Store(tmp_path / "store")
    columns, rows = COLUMNS, ROWS
    if image is not None:
        width, height = Image.open(io.BytesIO(image)).size
        columns, rows = width // cell, height // cell
    working_image_id = store.write_image(image or image_bytes(WIDTH, HEIGHT))
    events = EventQueue("trace-of-the-test")
    played = Scripts(scripts, clock)
    endings: list[Ending] = []

    def halt(ending: Ending) -> NoReturn:
        endings.append(ending)
        raise Halted

    cut = (
        tuple(tiles)
        if tiles is not None
        else (whole_map(columns, rows, cell, settings.model_image_max_px),)
    )
    fake = toolbox(store, clock)
    made = Team(
        settings=settings,
        limits=settings.team.unsegmented
        if len(cut) == 1
        else settings.team.segmented.limits(len(cut)),
        models=dict.fromkeys(AGENTS, settings.models[0]),
        adapter_for=played.adapter_for,
        toolbox=fake,
        store=store,
        clock=clock,
        events=events,
        items=MapItems(events, max_items=settings.max_committed_items),
        cost=CostMeter(),
        calls=Calls(),
        supplied=Supplied(working_image_id, cell, settings.light, settings.portal),
        columns=columns,
        rows=rows,
        tiles=cut,
        prompts=read_team_prompts(settings),
        halt=halt,
    )
    return TeamKit(made, played, fake, clock, store, endings)
