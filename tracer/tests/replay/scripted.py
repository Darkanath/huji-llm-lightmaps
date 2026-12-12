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

from collections.abc import Sequence

from tests.replay.adapter import USAGE, turn
from tracer.adapters.base import AssistantEntry, ModelRequest, ModelTurn
from tracer.agent.actions import ToolRequest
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
