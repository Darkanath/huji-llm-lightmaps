"""The record of a trace of the team, version 1.1.0 (orchestrated trace, T050; its
data-model.md section 10; spec SC-004, SC-013).

Each trace runs through the service with the scripted team, the fake toolbox and a clock
moved by hand. Its record is read as the lines the writer makes and as the file it writes,
and every line is held to ``specs/003-single-pass-trace/contracts/trace-record.schema.json``.

Written ahead of the phases that cut a map into tiles and stop a trace of many: a trace has
one tile here, and a tile's outcome is what is known when the trace ends.
"""

import asyncio
import json
from collections import Counter
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest
from jsonschema import Draft202012Validator

from tests.api.test_team_start import MODEL, Served, a_map, serve, start, traced
from tests.replay.adapter import turn
from tests.replay.kit import settle
from tests.replay.scripted import ScriptedTeam
from tests.replay.service import FAKE_KEY, iter_sse
from tracer.adapters.base import AssistantEntry, ModelRequest, ModelTurn, ToolRequest
from tracer.trace.record import TEAM_RECORD_VERSION, record_lines

REPOSITORY = Path(__file__).resolve().parents[3]
SCHEMA = json.loads(
    (
        REPOSITORY / "specs" / "003-single-pass-trace" / "contracts" / "trace-record.schema.json"
    ).read_text(encoding="utf-8")
)
VALIDATOR = Draft202012Validator(SCHEMA)

type Line = dict[str, Any]

BRIEF = {"agent": "orchestrator", "part": "brief"}
FINAL = {"agent": "orchestrator", "part": "final_check"}


def on_tile(agent: str, round_: int = 1) -> dict[str, Any]:
    return {"agent": agent, "part": "tile", "tile": 1, "round": round_}


def valid(lines: list[Line]) -> list[Line]:
    """The lines, each checked against the record's schema."""
    for line in lines:
        faults = [error.message for error in cast(Any, VALIDATOR).iter_errors(line)]
        assert not faults, (line.get("type"), faults)
    return lines


def of(lines: list[Line], kind: str) -> list[Line]:
    return [line for line in lines if line["type"] == kind]


def the(lines: list[Line], kind: str) -> Line:
    (line,) = of(lines, kind)
    return line


def written(served: Served) -> list[Line]:
    """The record's file of the one trace of the test."""
    (file,) = served.settings.records_dir.glob("*.jsonl")
    return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]


async def recorded(tmp_path: Path, script: Any = None, **changes: Any) -> list[Line]:
    """A whole trace of the scripted team, and its record."""
    async with serve(tmp_path, script, **changes) as served:
        await traced(served)
        lines = valid(record_lines(served.run))
        assert written(served) == json.loads(json.dumps(lines))
    return lines


# --- a completed trace ------------------------------------------------------------------------


async def test_the_record_of_a_trace_of_the_team_is_version_1_1_0_and_valid(
    tmp_path: Path,
) -> None:
    lines = await recorded(tmp_path)

    assert TEAM_RECORD_VERSION == "1.1.0"
    assert lines[0]["type"] == "trace" and lines[0]["record_version"] == "1.1.0"
    assert lines[-1]["type"] == "summary" and lines[-1]["ending"] == "completed"
    assert {line["trace_id"] for line in lines} == {lines[0]["trace_id"]}
    kinds = Counter(line["type"] for line in lines)
    assert kinds["trace"] == kinds["summary"] == kinds["brief"] == kinds["tile"] == 1
    assert kinds["conversation"] == 6 and kinds["commit"] == 0


async def test_the_header_states_who_traced_the_tiles_and_each_agents_model(
    tmp_path: Path,
) -> None:
    lines = await recorded(tmp_path, role_models={"reviewer": "openai-terra"})
    header = lines[0]

    assert header["agent"] == "team"
    assert header["segment_requested"] is False
    assert header["tiles"] == [
        {"number": 1, "x": 0, "y": 0, "width": 4, "height": 3, "scale": header["tiles"][0]["scale"]}
    ]
    assert header["tiles"][0]["scale"] >= 1
    assert header["candidates_handed_over"] is True
    assert list(header["roles"]) == ["orchestrator", "walls", "portals", "lights", "reviewer"]
    walls, reviewer = header["roles"]["walls"], header["roles"]["reviewer"]
    assert walls["name"] == "Walls" and walls["model"] == header["model"]
    assert reviewer["model"]["id"] == "openai-terra" and reviewer["model"]["provider"] == "openai"
    assert set(walls) == {"name", "model", "effort", "prices", "tools"}
    assert walls["tools"] == [
        "crop_region",
        "detect_segments",
        "snap_points",
        "merge_segments",
        "join_endpoints",
        "overlay_geometry",
    ]
    assert header["roles"]["orchestrator"]["tools"] == {
        "brief": [],
        "final_check": ["crop_region", "overlay_geometry", "detect_segments", "join_endpoints"],
    }


async def test_the_header_states_the_teams_own_limits_not_the_single_agents(
    tmp_path: Path,
) -> None:
    async with serve(
        tmp_path, limits={"budget_cap": Decimal("3.25"), "max_trace_seconds": 777.0}
    ) as served:
        await traced(served)
        lines = valid(record_lines(served.run))
        single = served.settings
    settings = lines[0]["settings"]

    assert settings["budget_cap"] == "3.25" != str(single.budget_cap)
    assert settings["max_trace_seconds"] == 777.0 != single.max_trace_seconds
    assert "step_limit" not in settings
    assert "phases" not in settings  # the single agent's
    team = settings["team"]
    assert team["phases"]["brief"] == "Reading the map"
    assert team["phases"]["final_check"] == "Checking the whole map"
    assert team["unsegmented"] == {"budget_cap": "3.25", "max_trace_seconds": 777.0}
    assert "orchestrator" not in team and "walls" not in team  # they are the header's roles
    assert team["steps_per_conversation"] == single.team.steps_per_conversation
    assert team["final_check_steps"] == single.team.final_check_steps
    assert team["review_rounds"] == single.team.review_rounds
    assert team["hand_over_candidates"] is True
    assert team["max_candidates_handed_over"] == single.team.max_candidates_handed_over
    assert team["max_brief_chars"] == single.team.max_brief_chars
    assert team["opening_tolerance_cells"] == single.team.opening_tolerance_cells
    # What governs both agents is stated as before.
    assert settings["max_actions_per_step"] == single.max_actions_per_step
    assert settings["output_corrections"] == single.output_corrections
    summary = lines[-1]
    assert (summary["phases_reached"], summary["phases_total"]) == (3, 3)


async def test_the_brief_is_in_the_record(tmp_path: Path) -> None:
    lines = await recorded(tmp_path)

    brief = the(lines, "brief")
    assert {key: brief[key] for key in ("style", "walls", "portals", "lights", "leave_out")} == {
        "style": "A plain test map.",
        "walls": "Along the edges of the top-left cell.",
        "portals": "A gap in the lower edge.",
        "lights": "One, in the middle of the cell.",
        "leave_out": "Nothing.",
    }


async def test_every_call_has_its_actor_and_a_hand_over_call_says_so(tmp_path: Path) -> None:
    lines = await recorded(tmp_path, role_models={"reviewer": "openai-terra"})

    model_calls, toolbox_calls = of(lines, "model_call"), of(lines, "toolbox_call")
    assert [call["actor"] for call in model_calls] == [
        BRIEF,
        *[on_tile("walls")] * 4,
        *[on_tile("portals")] * 3,
        *[on_tile("lights")] * 2,
        *[on_tile("reviewer")] * 3,
        FINAL,
    ]
    # A call is made to the model of its own agent.
    assert {
        call["gen_ai.request.model"] for call in model_calls if call["actor"]["agent"] == "reviewer"
    } == {"gpt-terra"} or all(
        call["gen_ai.request.model"]
        == lines[0]["roles"]["reviewer"]["model"]["gen_ai.request.model"]
        for call in model_calls
        if call["actor"]["agent"] == "reviewer"
    )
    assert all(
        call["gen_ai.request.model"] == lines[0]["model"]["gen_ai.request.model"]
        for call in model_calls
        if call["actor"]["agent"] != "reviewer"
    )
    assert all("actor" in call and isinstance(call["handed_over"], bool) for call in toolbox_calls)
    handed = [call for call in toolbox_calls if call["handed_over"]]
    asked = [call for call in toolbox_calls if not call["handed_over"]]
    assert all(call["step"] == 0 for call in handed) and all(call["step"] >= 1 for call in asked)
    assert [(call["actor"]["agent"], call["tool"], call["outcome"]) for call in asked] == [
        ("walls", "crop_region", "succeeded"),
        ("walls", "crop_region", "failed"),
        ("reviewer", "overlay_geometry", "succeeded"),
    ]
    assert handed[0]["actor"] == on_tile("walls") and handed[0]["tool"] == "crop_region"


async def test_each_conversation_has_a_line_with_its_steps_and_how_it_ended(
    tmp_path: Path,
) -> None:
    lines = await recorded(tmp_path)

    conversations = of(lines, "conversation")
    assert [(c["actor"], c["steps"], c["outcome"]) for c in conversations] == [
        (BRIEF, 1, "brief_written"),
        (on_tile("walls"), 4, "done"),
        (on_tile("portals"), 3, "done"),
        (on_tile("lights"), 2, "done"),
        (on_tile("reviewer"), 3, "accepted"),
        (FINAL, 1, "check_ended"),
    ]
    for conversation in conversations:
        assert conversation["started_at"] <= conversation["ended_at"]
        assert conversation["step_limit"] == 20
    assert conversations[0]["started_at"] >= lines[0]["started_at"]
    assert conversations[-1]["ended_at"] <= lines[-1]["ended_at"]


async def test_everything_done_to_an_item_has_a_line_with_who_did_it_and_why(
    tmp_path: Path,
) -> None:
    lines = await recorded(tmp_path)

    items = of(lines, "item")
    assert [(line["what"], line["actor"]["agent"], line["step"]) for line in items] == [
        ("placed", "walls", 2),
        ("changed", "walls", 3),
        ("opened", "portals", 1),
        ("placed", "portals", 2),
        ("placed", "lights", 1),
        ("removed", "reviewer", 2),
        ("accepted", "reviewer", 3),
    ]
    placed, changed, opened, portal, light, removed, accepted = items
    assert placed["kind"] == "wall"
    assert placed["items"][1] == {
        "id": "wall-2",
        "a": {"x": 1.0, "y": 0.0},
        "b": {"x": 1.0, "y": 0.5},
    }
    assert "reason" not in placed
    assert changed["reason"] == "The wall runs down the whole side of the cell."
    assert changed["items"] == [
        {
            "id": "wall-2",
            "a": {"x": 1.0, "y": 0.0},
            "b": {"x": 1.0, "y": 1.0},
            "was": {"a": {"x": 1.0, "y": 0.0}, "b": {"x": 1.0, "y": 0.5}},
        }
    ]
    assert opened["reason"] == "A door is drawn in the lower wall."
    assert opened["wall"] == "wall-3"
    assert opened["pieces"] == [
        {"id": "wall-3.1", "a": {"x": 0.0, "y": 1.0}, "b": {"x": 0.25, "y": 1.0}},
        {"id": "wall-3.2", "a": {"x": 0.75, "y": 1.0}, "b": {"x": 1.0, "y": 1.0}},
    ]
    assert opened["portal"] == {
        "id": "portal-1",
        "a": {"x": 0.25, "y": 1.0},
        "b": {"x": 0.75, "y": 1.0},
    }
    assert portal["kind"] == "portal" and [item["id"] for item in portal["items"]] == ["portal-2"]
    assert light["items"] == [{"id": "light-1", "position": {"x": 0.5, "y": 0.5}}]
    assert removed["reason"] == "It is the edge of a table, not a wall."
    assert removed["items"] == [{"id": "wall-4"}]
    assert {item["id"] for item in accepted["items"]} == {
        "wall-1",
        "wall-2",
        "wall-3.1",
        "wall-3.2",
        "portal-1",
        "portal-2",
        "light-1",
    }
    assert accepted["actor"] == on_tile("reviewer")
    assert all("a" not in item and "position" not in item for item in accepted["items"])


async def test_every_item_begins_with_a_placement_and_every_change_has_a_role_and_a_reason(
    tmp_path: Path,
) -> None:
    """Spec SC-004, read from the record alone."""
    lines = await recorded(tmp_path)

    known: set[str] = set()
    for line in of(lines, "item"):
        assert line["actor"]["agent"] in ("orchestrator", "walls", "portals", "lights", "reviewer")
        if line["what"] == "placed":
            known |= {item["id"] for item in line["items"]}
            continue
        if line["what"] == "opened":
            assert line["wall"] in known
            known |= {piece["id"] for piece in line["pieces"]} | {line["portal"]["id"]}
        else:
            assert {item["id"] for item in line["items"]} <= known
        if line["what"] != "accepted":
            assert line["reason"].strip()
    geometry = lines[-1]["geometry"]
    assert {item["id"] for kind in geometry.values() for item in kind} <= known


async def test_the_tile_and_the_summary_say_what_came_of_the_trace(tmp_path: Path) -> None:
    lines = await recorded(tmp_path)

    assert the(lines, "tile") == {
        "type": "tile",
        "trace_id": lines[0]["trace_id"],
        "number": 1,
        "outcome": "accepted",
        "rounds": 1,
        "failed_by": [],
    }
    summary = lines[-1]
    assert summary["failed_tiles"] == []
    assert summary["feed_lines_left_out"] == 0
    assert summary["partial"] is False and "export_partial_because" not in summary
    assert summary["counts"] == {"walls": 4, "portals": 2, "lights": 1}
    assert summary["steps"] == len(of(lines, "model_call"))


async def test_the_counts_of_toolbox_calls_add_up(tmp_path: Path) -> None:
    """Spec SC-013: per agent, per tile and per tool, the hand-over's calls apart."""
    lines = await recorded(tmp_path)

    calls = of(lines, "toolbox_call")
    counted = lines[-1]["toolbox_calls"]
    for handed_over, key in ((False, "asked_for"), (True, "handed_over")):
        mine = [call for call in calls if call["handed_over"] is handed_over]
        part = counted[key]
        assert part["total"] == len(mine) > 0
        assert part["by_agent"] == dict(Counter(call["actor"]["agent"] for call in mine))
        assert part["by_tool"] == dict(Counter(call["tool"] for call in mine))
        assert part["by_tile"] == dict(
            Counter(str(call["actor"].get("tile", "none")) for call in mine)
        )
        for by in ("by_agent", "by_tool", "by_tile"):
            assert sum(part[by].values()) == part["total"]
    assert counted["asked_for"]["by_agent"] == {"walls": 2, "reviewer": 1}
    assert counted["handed_over"]["by_tile"].get("none", 0) == 1  # the final check's picture


# --- a correction of an unusable answer -------------------------------------------------------


class Stumbling(ScriptedTeam):
    """The scripted team, whose every conversation first gives answers that cannot be used:
    one with no action, one with an action it is not offered, then, for the brief, one with
    a text left out. After them it plays its script."""

    def __init__(self, seats: tuple[str, ...]) -> None:
        super().__init__()
        self._seats = seats

    def __call__(self, request: ModelRequest) -> ModelTurn:
        answered = sum(isinstance(entry, AssistantEntry) for entry in request.conversation)
        offered = {tool.name for tool in request.tools}
        seat = "brief" if "write_brief" in offered else "other"
        if seat in self._seats or "every" in self._seats:
            if answered == 0:
                return turn(text="I would rather describe the map in words.")
            if answered == 1:
                return turn(ToolRequest("r-1", "fly_away", {"note": "Leaving."}))
        return self._after(request, answered)

    def _after(self, request: ModelRequest, answered: int) -> ModelTurn:
        """The script's answer, as if the unusable ones had not been given."""
        stumbles = 2
        kept = list(request.conversation)
        dropped = 0
        trimmed: list[Any] = []
        skip_results = False
        for entry in kept:
            if isinstance(entry, AssistantEntry) and dropped < stumbles:
                dropped += 1
                skip_results = True
                continue
            if skip_results and not isinstance(entry, AssistantEntry):
                skip_results = False
                continue
            trimmed.append(entry)
        del answered
        return super().__call__(replace(request, conversation=tuple(trimmed)))


async def test_a_correction_is_recorded_with_its_reason_in_every_conversation(
    tmp_path: Path,
) -> None:
    lines = await recorded(tmp_path, Stumbling(("every",)))

    calls = of(lines, "model_call")
    by_actor: dict[str, list[Line]] = {}
    for call in calls:
        by_actor.setdefault(json.dumps(call["actor"], sort_keys=True), []).append(call)
    assert len(by_actor) == 6
    for mine in by_actor.values():
        first, second, *rest = mine
        assert (first["outcome"], second["outcome"]) == ("unusable", "unusable")
        assert first["unusable_because"] == "the answer asked for no action"
        assert second["unusable_because"].startswith("action 1: the action is not offered")
        assert all(call["outcome"] == "answered" for call in rest)
        assert all("unusable_because" not in call for call in rest)
    conversations = of(lines, "conversation")
    assert [c["corrections"] for c in conversations] == [2] * 6
    assert lines[-1]["ending"] == "completed"


async def test_a_brief_too_long_is_recorded_as_such(tmp_path: Path) -> None:
    class LongBrief(ScriptedTeam):
        def __call__(self, request: ModelRequest) -> ModelTurn:
            answered = sum(isinstance(entry, AssistantEntry) for entry in request.conversation)
            if "write_brief" in {tool.name for tool in request.tools} and answered == 0:
                texts = dict.fromkeys(
                    ("style", "walls", "portals", "lights", "leave_out"), "x" * 700
                )
                return turn(ToolRequest("b-1", "write_brief", {"note": "Read.", **texts}))
            return super().__call__(request)

    lines = await recorded(tmp_path, LongBrief())

    first = of(lines, "model_call")[0]
    assert first["outcome"] == "unusable"
    assert first["unusable_because"] == (
        "action 1: write_brief: the five texts together are 3500 characters; at most 3000 "
        "are accepted"
    )


async def test_an_answer_cut_off_is_recorded_as_such(tmp_path: Path) -> None:
    class CutOff(ScriptedTeam):
        def __call__(self, request: ModelRequest) -> ModelTurn:
            answered = sum(isinstance(entry, AssistantEntry) for entry in request.conversation)
            if "write_brief" in {tool.name for tool in request.tools} and answered == 0:
                return turn(ToolRequest("b-1", "write_brief", {"note": "Re"}), stop="truncated")
            return super().__call__(request)

    lines = await recorded(tmp_path, CutOff())

    first = of(lines, "model_call")[0]
    assert first["unusable_because"] == "the answer was cut off at the most output tokens"


async def test_a_brief_that_stays_unusable_fails_the_trace_and_the_record_says_why(
    tmp_path: Path,
) -> None:
    def never(request: ModelRequest) -> ModelTurn:
        del request
        return turn(text="No.")

    lines = await recorded(tmp_path, never)

    assert [call["unusable_because"] for call in of(lines, "model_call")] == [
        "the answer asked for no action"
    ] * 3
    assert of(lines, "brief") == []
    conversation = the(lines, "conversation")
    assert (conversation["outcome"], conversation["steps"], conversation["corrections"]) == (
        "unusable_output",
        3,
        2,
    )
    assert the(lines, "tile")["outcome"] == "pending"
    summary = lines[-1]
    assert summary["ending"] == "failed" and summary["cause"] == "output_unusable"
    assert summary["partial"] is True and summary["export_partial_because"] == "failed"


# --- an ending that skipped something (spec FR-019a) ------------------------------------------


async def test_an_ending_answered_with_what_it_skipped_is_on_the_conversations_line(
    tmp_path: Path,
) -> None:
    """A closeness no picture reaches: the portals role, the reviewer and the final check
    are each answered once, and end with their next step."""
    lines = await recorded(tmp_path, team={"close_look_px_per_cell": 100000})

    by_agent = {(c["actor"]["agent"], c["actor"]["part"]): c for c in of(lines, "conversation")}
    for who, steps in (
        (("portals", "tile"), 4),
        (("reviewer", "tile"), 4),
        (("orchestrator", "final_check"), 2),
    ):
        conversation = by_agent[who]
        assert conversation["steps"] == steps, who
        skipped = conversation["pushed_back"]["not_seen_closely"]
        assert skipped["more"] == 0 and len(skipped["areas"]) >= 1
        assert set(skipped["areas"][0]) == {"x", "y", "columns", "rows"}
        assert "near_misses" not in conversation["pushed_back"]
    for who in (("orchestrator", "brief"), ("walls", "tile"), ("lights", "tile")):
        assert "pushed_back" not in by_agent[who], who
    assert lines[-1]["ending"] == "completed"


async def test_near_misses_answered_are_on_the_walls_roles_line(tmp_path: Path) -> None:
    """A distance so wide that ends a cell apart count as nearly meeting."""
    lines = await recorded(tmp_path, team={"near_miss_cells": 5.0})

    walls = next(c for c in of(lines, "conversation") if c["actor"]["agent"] == "walls")
    missed = walls["pushed_back"]["near_misses"]
    assert walls["steps"] == 5 and missed["more"] == 0
    assert set(missed["ends"][0]) == {"wall", "end", "near", "distance"}
    assert set(missed["ends"][0]["end"]) == {"x", "y"}
    assert "not_seen_closely" not in walls["pushed_back"]


async def test_a_trace_in_which_nothing_was_skipped_has_no_such_field(tmp_path: Path) -> None:
    lines = await recorded(tmp_path)

    assert all("pushed_back" not in c for c in of(lines, "conversation"))


# --- a failed tile ----------------------------------------------------------------------------


async def test_a_trace_with_a_failed_tile_is_recorded_with_who_failed_it(tmp_path: Path) -> None:
    """One step for each conversation: the walls role and the reviewer do not get to end."""
    lines = await recorded(tmp_path, team={"steps_per_conversation": 1})

    assert lines[-1]["ending"] == "completed"
    tile = the(lines, "tile")
    assert tile["outcome"] == "failed" and tile["rounds"] == 1
    assert {"role": "walls", "round": 1, "cause": "out_of_steps"} in tile["failed_by"]
    assert {"role": "reviewer", "round": 1, "cause": "out_of_steps"} in tile["failed_by"]
    assert lines[-1]["failed_tiles"] == [1]
    # The trace completed and its export is partial all the same, because a tile failed
    # (spec FR-051). ``partial_because`` is the ending's, and this ending is not the cause.
    summary = lines[-1]
    assert summary["partial"] is True and summary["export_partial_because"] == "failed_tile"
    assert "partial_because" not in summary
    outcomes = {c["actor"]["agent"]: c["outcome"] for c in of(lines, "conversation")[1:-1]}
    assert outcomes["walls"] == outcomes["reviewer"] == "out_of_steps"
    assert all(c["step_limit"] == 1 for c in of(lines, "conversation")[:-1])
    assert of(lines, "conversation")[-1]["step_limit"] == 20


# --- a cancelled trace ------------------------------------------------------------------------


async def test_a_cancelled_trace_is_recorded_with_the_conversation_it_cut_short(
    tmp_path: Path,
) -> None:
    async with serve(tmp_path) as served:
        response = await start(served.http, await a_map(served.http), MODEL)
        trace = response.json()

        async def read() -> None:
            async with served.http.stream("GET", trace["events_url"]) as stream:
                async for event in iter_sse(stream):
                    if event.comment is None and event.data["type"] == "wall_placed":
                        await served.http.post(trace["events_url"].replace("/events", "/cancel"))

        reading = asyncio.ensure_future(read())
        while not reading.done():
            await settle(20)
            served.clock.advance(0.01)
            await asyncio.sleep(0.001)
        await reading
        await served.run.wait()
        lines = valid(record_lines(served.run))
        assert written(served) == json.loads(json.dumps(lines))

    summary = lines[-1]
    assert summary["ending"] == "cancelled"
    assert summary["partial"] is True and summary["export_partial_because"] == "cancelled"
    conversations = of(lines, "conversation")
    assert [(c["actor"]["agent"], c["outcome"]) for c in conversations] == [
        ("orchestrator", "brief_written"),
        ("walls", "interrupted"),
    ]
    assert conversations[-1]["steps"] >= 2
    assert the(lines, "tile")["outcome"] == "pending"
    assert of(lines, "brief") != []
    assert [line["what"] for line in of(lines, "item")] == ["placed"]


# --- a trace that ended before the team began -------------------------------------------------


async def test_a_trace_that_ended_before_the_team_began_is_recorded_all_the_same(
    tmp_path: Path,
) -> None:
    """Cancelled while the grid is measured, which comes before the team is put together."""
    async with serve(tmp_path) as served:
        served.toolbox.delay_next("propose_grids", 5.0)
        trace = (await start(served.http, await a_map(served.http), MODEL)).json()

        async def read() -> None:
            async with served.http.stream("GET", trace["events_url"]) as stream:
                async for _ in iter_sse(stream):
                    pass

        reading = asyncio.ensure_future(read())
        while served.toolbox.in_flight == 0:
            await asyncio.sleep(0.001)
        await served.http.post(trace["events_url"].replace("/events", "/cancel"))
        await reading
        await served.run.wait()
        lines = valid(record_lines(served.run))

    header, summary = lines[0], lines[-1]
    assert [line["type"] for line in lines] == ["trace", "summary"]
    assert header["agent"] == "team" and header["tiles"] == []
    assert list(header["roles"]) == ["orchestrator", "walls", "portals", "lights", "reviewer"]
    assert summary["ending"] == "cancelled" and summary["failed_tiles"] == []
    assert summary["feed_lines_left_out"] == 0
    assert summary["toolbox_calls"]["asked_for"]["total"] == 0
    assert (summary["phases_reached"], summary["phases_total"]) == (0, 2)


# --- what a record never holds ----------------------------------------------------------------


@pytest.mark.parametrize("script", [None, Stumbling(("every",))], ids=["plain", "stumbling"])
async def test_no_key_no_image_data_and_none_of_a_models_other_words_is_in_any_line(
    tmp_path: Path, script: Any
) -> None:
    lines = await recorded(tmp_path, script, provider_reasoning=True)
    text = json.dumps(lines)

    assert FAKE_KEY not in text
    assert "base64" not in text and "iVBOR" not in text
    # A note, a model's text outside actions and a provider's reasoning are not recorded.
    assert "Placing the walls of the top-left cell." not in text
    assert "I would rather describe the map in words." not in text
    assert "of the walls script" not in text
    assert "fly_away" not in text and "Leaving." not in text


# --- the single agent's record is as it was ---------------------------------------------------


async def test_the_single_agents_record_is_still_version_1_0_0_without_the_teams_lines(
    tmp_path: Path,
) -> None:
    from tests.replay.scripted import ScriptedModel

    lines = await recorded(tmp_path, ScriptedModel(), agent="single")

    assert lines[0]["record_version"] == "1.0.0"
    assert "agent" not in lines[0] and "step_limit" in lines[0]["settings"]
    assert {line["type"] for line in lines} <= {
        "trace",
        "model_call",
        "toolbox_call",
        "commit",
        "summary",
    }
    assert all("actor" not in line for line in lines)
    assert "toolbox_calls" not in lines[-1]
