"""A scripted model that works on any map (task T017; research R11). Test code only.

``ScriptedModel`` is a script for ``tests.replay.adapter.ReplayAdapter``: a function of the
request. It keeps no state: which step it is at is read from the conversation (the number of
answers so far), so one instance serves every trace of a test run, and the same map always
gets the same trace.

Everything it places lies in the top-left cell, which every map has: a map of one column and
one row is traced like any other. Its trace holds what the unchanged contract tests look for
(research R11): phases ended one by one, a toolbox call that succeeds and one that fails (a
crop far outside any map), drafts drawn over the map before they are committed (a commit of
walls or portals is refused otherwise), walls, portals and light sources, a note on every
action, and ``finish`` as the last action, from the last phase.

It does not know how many phases the configuration has. Once its plan is done, every answer
asks for ``end_phase`` and then ``finish``: before the last phase the first is carried out
and the second refused, and in the last phase the first is refused and the second ends the
trace. So every phase is entered, however many there are.
"""

from collections.abc import Mapping, Sequence

from tests.replay.adapter import USAGE, ReplayAdapter, Reply, turn
from tracer.adapters.base import AssistantEntry, ModelAdapter, ModelRequest, ModelTurn
from tracer.agent.actions import ToolRequest
from tracer.clock import Clock
from tracer.team.actor import Actor
from tracer.trace.cost import Usage

OUTSIDE_ANY_MAP = 1_000_000.0
"""A column no map has: the toolbox refuses a crop there, which is the failed call."""


def _point(x: float, y: float) -> dict[str, float]:
    return {"x": x, "y": y}


def _plan(step: int) -> Sequence[tuple[str, dict[str, object]]]:
    """The actions of one step, from 0. Past the plan the model ends the phase it is in, or,
    in the last phase, the trace (module docstring)."""
    steps: Sequence[Sequence[tuple[str, dict[str, object]]]] = (
        (
            (
                "crop_region",
                {
                    "note": "Looking closely at the top-left cell.",
                    "region": {"x": 0.0, "y": 0.0, "width": 1.0, "height": 1.0},
                },
            ),
            (
                "crop_region",
                {
                    "note": "Looking past the right edge.",
                    "region": {"x": OUTSIDE_ANY_MAP, "y": 0.0, "width": 1.0, "height": 1.0},
                },
            ),
            ("end_phase", {"note": "The map is read."}),
        ),
        (
            (
                "overlay_geometry",
                {
                    "note": "Drawing the drafts of the top-left cell to look at them.",
                    "walls": [
                        {"id": "wall-1", "a": _point(0.0, 0.0), "b": _point(1.0, 0.0)},
                        {"id": "wall-2", "a": _point(1.0, 0.0), "b": _point(1.0, 1.0)},
                    ],
                    "portals": [{"id": "portal-1", "a": _point(0.25, 1.0), "b": _point(0.75, 1.0)}],
                },
            ),
        ),
        (
            (
                "commit_walls",
                {
                    "note": "Placing the walls of the top-left cell.",
                    "walls": [
                        {"id": "wall-1", "a": _point(0.0, 0.0), "b": _point(1.0, 0.0)},
                        {"id": "wall-2", "a": _point(1.0, 0.0), "b": _point(1.0, 1.0)},
                    ],
                },
            ),
            ("end_phase", {"note": "The walls are placed."}),
        ),
        (
            (
                "overlay_geometry",
                {
                    "note": "Drawing the portal again, with the walls that are placed.",
                    "portals": [{"id": "portal-1", "a": _point(0.25, 1.0), "b": _point(0.75, 1.0)}],
                    "include_committed": True,
                },
            ),
        ),
        (
            (
                "commit_portals",
                {
                    "note": "Placing a portal on the cell's lower edge.",
                    "portals": [{"id": "portal-1", "a": _point(0.25, 1.0), "b": _point(0.75, 1.0)}],
                },
            ),
            (
                "commit_lights",
                {
                    "note": "Placing a light source in the cell.",
                    "lights": [{"id": "light-1", "position": _point(0.5, 0.5)}],
                },
            ),
        ),
    )
    if step < len(steps):
        return steps[step]
    return (
        ("end_phase", {"note": "This phase is done."}),
        ("finish", {"note": "The map is traced."}),
    )


class ScriptedModel:
    """The script, as a function of the request. ``usage`` is what every turn reports."""

    def __init__(self, usage: Usage = USAGE) -> None:
        self._usage = usage

    def __call__(self, request: ModelRequest) -> ModelTurn:
        step = sum(isinstance(entry, AssistantEntry) for entry in request.conversation)
        requests = tuple(
            ToolRequest(f"step-{step + 1}-action-{index}", name, arguments)
            for index, (name, arguments) in enumerate(_plan(step), start=1)
        )
        return turn(
            *requests,
            reasoning=f"Step {step + 1} of the script." if request.reasoning else None,
            usage=self._usage,
        )


# --- scripts keyed by conversation (orchestrated trace, task T030; research R15) --------------

type ConversationKey = tuple[str, int | None, int | None]
"""A conversation of the team: its seat (``brief``, ``walls``, ``portals``, ``lights``,
``reviewer`` or ``final_check``), its tile and its round; no tile and no round for the brief
and the final check."""

BRIEF_KEY: ConversationKey = ("brief", None, None)
FINAL_CHECK_KEY: ConversationKey = ("final_check", None, None)


def key_of(actor: Actor) -> ConversationKey:
    """The key of the conversation this actor holds."""
    if actor.agent == "orchestrator":
        return BRIEF_KEY if actor.part == "brief" else FINAL_CHECK_KEY
    return (actor.agent, actor.tile, actor.round)


class ScriptMissing(AssertionError):
    """A conversation started that the test wrote no script for."""


class _Keyed:
    """One conversation's adapter: the replay adapter of its script, every request noted
    under its key."""

    def __init__(self, key: ConversationKey, played: ReplayAdapter, scripts: "Scripts") -> None:
        self._key = key
        self._played = played
        self._scripts = scripts

    async def call(self, request: ModelRequest) -> ModelTurn:
        self._scripts.requests.append((self._key, request))
        return await self._played.call(request)

    async def aclose(self) -> None:
        await self._played.aclose()


class Scripts:
    """Hand-written turns for a trace of the team, a script for each conversation.

    ``adapter_for`` gives the adapter of an actor's conversation. A conversation the test
    wrote no script for fails the test there (``ScriptMissing``), and so does a conversation
    that asks for a turn its script does not have (``ScriptExhausted``); both are also noted
    in ``faults``, for a test that runs a whole trace, where the error itself ends the trace.
    """

    def __init__(self, scripts: Mapping[ConversationKey, Sequence[Reply]], clock: Clock) -> None:
        self._scripts = dict(scripts)
        self._clock = clock
        self._adapters: dict[ConversationKey, ReplayAdapter] = {}
        self.requests: list[tuple[ConversationKey, ModelRequest]] = []
        """Every request of the trace, in order, under its conversation's key."""
        self.started: list[ConversationKey] = []
        """The conversations in the order they started."""
        self.faults: list[str] = []

    def adapter_for(self, actor: Actor) -> ModelAdapter:
        key = key_of(actor)
        if key not in self._adapters:
            if key not in self._scripts:
                self.faults.append(f"no script for {key}")
                raise ScriptMissing(f"the conversation {key} started, and the test has no script")
            self._adapters[key] = ReplayAdapter(self._scripts[key], self._clock)
            self.started.append(key)
        return _Keyed(key, self._adapters[key], self)

    def requests_of(self, key: ConversationKey) -> list[ModelRequest]:
        return [request for found, request in self.requests if found == key]

    @property
    def unplayed(self) -> dict[ConversationKey, int]:
        """The replies each script still holds: empty when the trace asked for every turn."""
        left: dict[ConversationKey, int] = {}
        for key, script in self._scripts.items():
            asked = len(self.requests_of(key))
            if asked < len(script):
                left[key] = len(script) - asked
        return left


# --- a scripted team that works on any map (orchestrated trace, tasks T033 and T036) ----------


def _seat(request: ModelRequest) -> str:
    """Which conversation is asking, read from the actions it is offered."""
    offered = {tool.name for tool in request.tools}
    for action, seat in (
        ("write_brief", "brief"),
        ("end_check", "final_check"),
        ("accept_tile", "reviewer"),
        ("place_walls", "walls"),
        ("place_portals", "portals"),
        ("place_lights", "lights"),
    ):
        if action in offered:
            return seat
    raise AssertionError(f"no seat of the team is offered {sorted(offered)}")


_TEAM_ENDINGS: dict[str, tuple[str, dict[str, object]]] = {
    "brief": (
        "write_brief",
        {
            "note": "The map is read.",
            "style": "A plain test map.",
            "walls": "Along the edges of the top-left cell.",
            "portals": "A gap in the lower edge.",
            "lights": "One, in the middle of the cell.",
            "leave_out": "Nothing.",
        },
    ),
    "walls": ("done", {"note": "The walls of the tile are placed."}),
    "portals": ("done", {"note": "The portals of the tile are placed."}),
    "lights": ("done", {"note": "The light sources of the tile are placed."}),
    "reviewer": ("accept_tile", {"note": "The tile is right."}),
    "final_check": ("end_check", {"note": "The whole map is checked."}),
}

_TEAM_PLANS: dict[str, Sequence[Sequence[tuple[str, dict[str, object]]]]] = {
    "walls": (
        (
            (
                "crop_region",
                {
                    "note": "Looking closely at the top-left cell.",
                    "region": {"x": 0.0, "y": 0.0, "width": 1.0, "height": 1.0},
                },
            ),
            (
                "crop_region",
                {
                    "note": "Looking past the right edge.",
                    "region": {"x": OUTSIDE_ANY_MAP, "y": 0.0, "width": 1.0, "height": 1.0},
                },
            ),
        ),
        (
            (
                "place_walls",
                {
                    "note": "Placing the walls of the top-left cell.",
                    "walls": [
                        {"id": "wall-1", "a": _point(0.0, 0.0), "b": _point(1.0, 0.0)},
                        {"id": "wall-2", "a": _point(1.0, 0.0), "b": _point(1.0, 0.5)},
                        {"id": "wall-3", "a": _point(0.0, 1.0), "b": _point(1.0, 1.0)},
                        {"id": "wall-4", "a": _point(0.0, 0.5), "b": _point(0.5, 0.5)},
                    ],
                },
            ),
        ),
        (
            (
                "change_items",
                {
                    "note": "The right wall runs the whole side.",
                    "items": [{"id": "wall-2", "a": _point(1.0, 0.0), "b": _point(1.0, 1.0)}],
                    "reason": "The wall runs down the whole side of the cell.",
                },
            ),
        ),
    ),
    "portals": (
        (
            (
                "open_wall",
                {
                    "note": "A door in the lower wall.",
                    "wall_id": "wall-3",
                    "a": _point(0.25, 1.0),
                    "b": _point(0.75, 1.0),
                    "portal_id": "portal-1",
                    "reason": "A door is drawn in the lower wall.",
                },
            ),
        ),
        (
            (
                "place_portals",
                {
                    "note": "A window in the open left side.",
                    "portals": [{"id": "portal-2", "a": _point(0.0, 0.25), "b": _point(0.0, 0.75)}],
                },
            ),
        ),
    ),
    "lights": (
        (
            (
                "place_lights",
                {
                    "note": "Placing a light source in the cell.",
                    "lights": [{"id": "light-1", "position": _point(0.5, 0.5)}],
                },
            ),
        ),
    ),
    "reviewer": (
        (
            (
                "overlay_geometry",
                {"note": "Looking at everything on the tile.", "include_placed": True},
            ),
        ),
        (
            (
                "remove_items",
                {
                    "note": "The short line is a table.",
                    "ids": ["wall-4"],
                    "reason": "It is the edge of a table, not a wall.",
                },
            ),
        ),
    ),
}
"""What each seat does before it ends its turn; everything lies in the top-left cell, which
every map has. Together: a toolbox call that succeeds and one that fails, walls, a portal and
a light source placed, a change, a removal and an opened wall, each with its reason."""


class ScriptedTeam:
    """A script for a whole trace of the team, as a function of the request: it keeps no
    state, reads which conversation is asking from the actions offered and which step it is
    at from the conversation, and works on any map. Past its plan every seat ends its turn,
    so every phase is entered and the trace completes."""

    def __init__(self, usage: Usage = USAGE) -> None:
        self._usage = usage

    def __call__(self, request: ModelRequest) -> ModelTurn:
        seat = _seat(request)
        step = sum(isinstance(entry, AssistantEntry) for entry in request.conversation)
        plan = _TEAM_PLANS.get(seat, ())
        actions = plan[step] if step < len(plan) else (_TEAM_ENDINGS[seat],)
        requests = tuple(
            ToolRequest(f"{seat}-step-{step + 1}-action-{index}", name, arguments)
            for index, (name, arguments) in enumerate(actions, start=1)
        )
        return turn(
            *requests,
            reasoning=f"Step {step + 1} of the {seat} script." if request.reasoning else None,
            usage=self._usage,
        )
