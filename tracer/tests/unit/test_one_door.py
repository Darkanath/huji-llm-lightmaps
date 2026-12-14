"""One door onto the map (orchestrated trace, T034; spec FR-041; data-model.md section 3).

The items on the map change by five operations of ``MapItems`` and nothing else, and only a
model's action reaches them: the handlers of a conversation call them with what the model
asked. ``snap_points``, ``merge_segments`` and ``join_endpoints`` act on what a model passes
them, and their result is an answer to that model; it goes on the map only when the model
then places or changes with it.

Held twice: by reading the source, so that code added later cannot open a second door
unseen, and by a conversation whose toolbox moves everything it is passed.
"""

import ast
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.replay.adapter import ask, turn
from tests.replay.kit import build_team, play
from tests.replay.scripted import key_of
from tracer.adapters.base import UserEntry
from tracer.contract.models import ItemsChanged, WallPlaced
from tracer.team.actor import Actor
from tracer.team.conversation import run_conversation
from tracer.toolbox import ToolSucceeded

SOURCE = Path(__file__).parents[2] / "src" / "tracer"
OPERATIONS = frozenset({"place", "change", "remove", "open_wall", "accept"})
"""The five operations of ``MapItems``."""
THE_DOOR = frozenset({"team/actions.py", "team/conversation.py"})
"""Where a model's action is read and carried out."""
OTHER_REMOVES = {
    ("trace/items.py", "self._items.remove"),  # MapItems taking an item off its own list.
    ("adapters/base.py", "open_ids.remove"),  # A set of request ids, not the map.
}
"""Every other call of a method named like an operation, each on something that is not the
items on the map. A new one fails the test until it is looked at and named here."""
GEOMETRY_TOOLS = ("snap_points", "merge_segments", "join_endpoints")
GEOMETRY_ACTIONS = frozenset({"SnapPoints", "MergeSegments", "JoinEndpoints"})


def sources() -> Iterator[tuple[str, ast.Module]]:
    for path in sorted(SOURCE.rglob("*.py")):
        yield str(path.relative_to(SOURCE)), ast.parse(path.read_text(encoding="utf-8"))


def operation_calls(tree: ast.AST) -> list[str]:
    """Every call of a method named like one of the five operations, as written."""
    return [
        ast.unparse(node.func)
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in OPERATIONS
    ]


def functions(tree: ast.AST) -> Iterator[ast.FunctionDef | ast.AsyncFunctionDef]:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            yield node


def names_in(node: ast.AST) -> set[str]:
    """Every name and attribute name the code under ``node`` mentions."""
    found: set[str] = set()
    for inner in ast.walk(node):
        if isinstance(inner, ast.Name):
            found.add(inner.id)
        elif isinstance(inner, ast.Attribute):
            found.add(inner.attr)
    return found


# --- the source -------------------------------------------------------------------------------


def test_only_the_handlers_of_a_models_action_call_the_five_operations() -> None:
    outside = {
        (relative, call)
        for relative, tree in sources()
        if relative not in THE_DOOR
        for call in operation_calls(tree)
    }

    assert outside == OTHER_REMOVES


def test_the_door_calls_each_of_the_five_operations_on_the_teams_items() -> None:
    """The test above would hold of code that changed nothing: the door is in use."""
    called: set[str] = set()
    for relative, tree in sources():
        if relative in THE_DOOR:
            for call in operation_calls(tree):
                receiver, _, operation = call.rpartition(".")
                assert receiver == "items", (relative, call)
                called.add(operation)

    assert called == OPERATIONS


def test_a_handler_that_changes_the_map_does_not_ask_the_toolbox() -> None:
    """What goes on the map is what the model wrote in its action, checked: a handler that
    calls one of the five operations calls no tool, so no tool's result can be what it
    writes. And the handler that calls a tool calls none of the five."""
    tree = ast.parse((SOURCE / "team/conversation.py").read_text(encoding="utf-8"))
    writers = [f for f in functions(tree) if operation_calls(f)]
    askers = [f for f in functions(tree) if {"toolbox_action", "toolbox"} & names_in(f)]

    assert {f.name for f in writers} == {"_place", "_change", "_remove", "_open", "_end"}
    assert askers, "no function of the conversation asks the toolbox"
    for writer in writers:
        assert not {"toolbox_action", "toolbox", "call_for"} & names_in(writer), writer.name
    for asker in askers:
        assert operation_calls(asker) == [], asker.name


@pytest.mark.parametrize("builder", [f"_{tool}" for tool in GEOMETRY_TOOLS])
def test_a_geometry_tools_call_is_built_from_the_models_action_alone(builder: str) -> None:
    """The builder is handed the items on the map, as every builder is, and drops them."""
    tree = ast.parse((SOURCE / "agent/toolbox_actions.py").read_text(encoding="utf-8"))
    function = next(f for f in functions(tree) if f.name == builder)
    dropped = [
        target.id
        for statement in function.body
        if isinstance(statement, ast.Delete)
        for target in statement.targets
        if isinstance(target, ast.Name)
    ]
    read = [
        node
        for node in ast.walk(function)
        if isinstance(node, ast.Name) and node.id == "committed" and isinstance(node.ctx, ast.Load)
    ]

    assert "committed" in dropped
    assert read == []


def test_the_backend_asks_for_a_geometry_tool_only_as_a_models_action() -> None:
    """No module names one of the three tools or its action except those that define the
    actions, translate them and word their feed lines: the hand-over and the team's graph,
    which call the toolbox by themselves, cannot ask for one."""
    naming: set[str] = set()
    for relative, tree in sources():
        if relative.startswith("contract/"):
            continue
        strings = {
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        }
        if set(GEOMETRY_TOOLS) & strings or GEOMETRY_ACTIONS & names_in(tree):
            naming.add(relative)

    assert naming == {
        "fixed.py",  # the names a configuration may give a role
        "agent/actions.py",  # the single agent's action shapes
        "agent/toolbox_actions.py",  # their translation into toolbox calls
        "agent/summaries.py",  # their feed lines
        "team/actions.py",  # the team's action shapes
    }


# --- a conversation ---------------------------------------------------------------------------

WALLS = Actor("walls", "tile", tile=1, round=1)
W1: dict[str, Any] = {"id": "w1", "a": {"x": 0.1, "y": 1.0}, "b": {"x": 3.9, "y": 1.0}}
MOVED: dict[str, Any] = {"id": "w1", "a": {"x": 0.0, "y": 1.0}, "b": {"x": 4.0, "y": 1.0}}
GEOMETRY_ANSWER = ToolSucceeded(
    {
        "geometry": {"unit": "grid", "walls": [MOVED], "doors": [], "lights": []},
        "provenance": {
            "derived": [{"id": "w1", "kind": "wall", "sources": ["w1"], "change": "moved"}],
            "removed": [],
        },
    }
)


def tool_call(tool: str) -> Any:
    if tool == "snap_points":
        return ask(tool, note="Snapping.", points=[W1["a"], W1["b"]])
    return ask(tool, note="Tidying.", walls=[W1])


@pytest.mark.parametrize("tool", GEOMETRY_TOOLS)
async def test_a_geometry_tools_result_does_not_reach_the_map_by_itself(
    tmp_path: Path, tool: str
) -> None:
    """The wall is on the map; the model passes it to the tool; the tool answers with the
    wall moved. The map holds the wall where the model placed it."""
    kit = build_team(
        tmp_path,
        {
            key_of(WALLS): [
                turn(ask("place_walls", note="Placing.", walls=[W1])),
                turn(tool_call(tool)),
                turn(ask("done", note="Placed.")),
            ]
        },
    )
    if tool != "snap_points":
        kit.toolbox.answer_next(tool, GEOMETRY_ANSWER)

    await play(
        run_conversation(kit.team, WALLS, system="Walls.", hand_over=UserEntry(text="The tile.")),
        kit.clock,
    )

    assert [call.tool for call in kit.toolbox.calls] == [tool]
    (on_map,) = kit.team.items.items
    assert (on_map.a[0], on_map.b[0]) == (0.1, 3.9)
    assert [entry.what for entry in on_map.history] == ["placed"]
    assert len(kit.of(WallPlaced)) == 1
    assert kit.of(ItemsChanged) == []


async def test_a_geometry_tools_result_reaches_the_map_when_the_model_changes_with_it(
    tmp_path: Path,
) -> None:
    kit = build_team(
        tmp_path,
        {
            key_of(WALLS): [
                turn(ask("place_walls", note="Placing.", walls=[W1])),
                turn(tool_call("join_endpoints")),
                turn(
                    ask(
                        "change_items",
                        note="Using the joined ends.",
                        items=[MOVED],
                        reason="The ends meet the edge of the room.",
                    )
                ),
                turn(ask("done", note="Placed.")),
            ]
        },
    )
    kit.toolbox.answer_next("join_endpoints", GEOMETRY_ANSWER)

    await play(
        run_conversation(kit.team, WALLS, system="Walls.", hand_over=UserEntry(text="The tile.")),
        kit.clock,
    )

    (on_map,) = kit.team.items.items
    assert (on_map.a[0], on_map.b[0]) == (0.0, 4.0)
