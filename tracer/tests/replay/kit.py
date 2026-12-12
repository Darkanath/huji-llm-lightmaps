"""An agent with everything around it, for tests of the graph (task T022). Test code only.

``build`` gives the graph's ``Agent`` over a small map in a temporary store, a replay adapter
playing the test's turns, a fake toolbox and a hand clock, and keeps hold of each. ``play``
runs the graph to its end, moving the clock on whenever the graph waits on it.
"""

import asyncio
import io
from collections.abc import Awaitable
from dataclasses import dataclass, field
from pathlib import Path
from typing import NoReturn

from PIL import Image

from tests.replay.adapter import ReplayAdapter, Script
from tests.replay.clock import HandClock
from tests.replay.service import image_bytes, replay_entries, settings_for
from tests.replay.toolbox import FakeToolbox
from tracer.adapters.base import Picture, UserEntry
from tracer.agent.graph import Agent, Halted, read_prompts
from tracer.agent.toolbox_actions import Supplied
from tracer.config import Settings
from tracer.contract.models import Reasoning, ToolCall
from tracer.store import Store
from tracer.trace.calls import Calls, Ending
from tracer.trace.committed import CommittedItems
from tracer.trace.cost import CostMeter
from tracer.trace.events import Event, EventQueue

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


def build(
    tmp_path: Path, script: Script, *, prompts_dir: Path | None = None, **changes: object
) -> Kit:
    """The agent for ``script``, with ``changes`` to the committed ``[tracer]`` settings."""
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
