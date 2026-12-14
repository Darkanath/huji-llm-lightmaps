"""The record reader: the `trace` line and the `summary` line, as the record's column of
data-model.md section 3, and the reasons not to score that a record alone can show.

Whether a record holds final items is decided by its content, not its version (spec
FR-007). Who traced is left unsaid where the record does not say it, for the stage list to
fill (research R9).
"""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from evaluation.config import CONFIG_VARIABLE, Settings, load
from evaluation.geometry import Piece, Point
from evaluation.items import Grid, NotScored
from evaluation.record import Ending, ModelUse, Money, Record, read_record
from tests.made_up import (
    ITEMS,
    cancelled_without_summary,
    model,
    single_agent_1_0_0,
    summary_line,
    summary_without_geometry,
    team_1_0_0_without_agent,
    team_1_1_0_segmented,
    trace_line,
    write_record,
)
from tests.support import evaluation_table, write_config

type Lines = list[dict[str, Any]]


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return load({CONFIG_VARIABLE: str(write_config(tmp_path, evaluation_table()))})


def read(tmp_path: Path, settings: Settings, lines: Lines, name: str = "r.jsonl") -> Any:
    return read_record(write_record(tmp_path / name, lines), settings)


def scored(tmp_path: Path, settings: Settings, lines: Lines) -> Record:
    result = read(tmp_path, settings, lines)
    assert isinstance(result, Record), result
    return result


def refused(tmp_path: Path, settings: Settings, lines: Lines) -> NotScored:
    result = read(tmp_path, settings, lines)
    assert isinstance(result, NotScored), result
    assert result.file == "r.jsonl"
    return result


# --- What a record gives ---------------------------------------------------------------


def test_a_record_of_the_single_agent_1_0_0(tmp_path: Path, settings: Settings) -> None:
    record = scored(tmp_path, settings, single_agent_1_0_0())
    assert record.trace_id == "single100"
    assert record.record_file == "r.jsonl"
    assert record.record_version == "1.0.0"
    assert (record.map, record.map_image) == ("castle", "castle_map")
    assert record.grid == Grid(columns=4, rows=3, cell_size_px=10, origin=None)
    assert [(w.id, w.piece) for w in record.items.walls] == [
        ("w1", Piece(Point(0, 0), Point(4, 0))),
        ("w2", Piece(Point(0, 0), Point(0, 3))),
    ]
    assert [(p.id, p.piece) for p in record.items.portals] == [
        ("p1", Piece(Point(1, 3), Point(2, 3)))
    ]
    assert [(light.id, light.position) for light in record.items.lights] == [
        ("l1", Point(2.5, 1.5))
    ]
    # Version 1.0.0 has no `agent`: who traced is the stage list's to say, else the single
    # agent's (data-model.md section 4).
    assert (record.traced_by, record.segmented, record.tiles) == (None, None, None)
    assert record.models == (ModelUse(None, "claude-sonnet", "Sonnet", "high"),)
    assert record.ending == Ending("completed", ())
    assert record.started_at == "2026-12-14T09:00:00.000Z"
    assert record.elapsed_seconds == 123.5
    assert record.cost == Money("0.380564", "USD")
    assert record.grid_unconfirmed is None


def test_a_record_of_the_team_1_0_0_says_nothing_of_the_team(
    tmp_path: Path, settings: Settings
) -> None:
    record = scored(tmp_path, settings, team_1_0_0_without_agent())
    assert record.map == "tavern"
    assert (record.traced_by, record.segmented, record.tiles) == (None, None, None)
    assert record.models == (ModelUse(None, "claude-sonnet", "Sonnet", "high"),)
    assert (record.elapsed_seconds, record.cost.amount) == (300.25, "0.462058")


def test_a_segmented_record_of_the_team_1_1_0(tmp_path: Path, settings: Settings) -> None:
    record = scored(tmp_path, settings, team_1_1_0_segmented())
    assert (record.traced_by, record.segmented, record.tiles) == ("team", True, 2)
    assert record.models == (
        ModelUse("orchestrator", "claude-opus", "Opus", "medium"),
        ModelUse("walls", "claude-sonnet", "Sonnet", "high"),
        ModelUse("portals", "claude-sonnet", "Sonnet", "high"),
        ModelUse("lights", "claude-sonnet", "Sonnet", "high"),
        ModelUse("reviewer", "claude-opus", "Opus", "medium"),
    )
    assert record.ending == Ending("completed", (2,))


def test_a_record_that_says_the_single_agent(tmp_path: Path, settings: Settings) -> None:
    lines = single_agent_1_0_0()
    lines[0]["record_version"] = "1.1.0"
    lines[0]["agent"] = "single"
    record = scored(tmp_path, settings, lines)
    assert (record.traced_by, record.segmented, record.tiles) == ("single", False, None)


def test_a_team_record_that_does_not_say_whether_it_was_segmented(
    tmp_path: Path, settings: Settings
) -> None:
    lines = team_1_1_0_segmented()
    del lines[0]["segment_requested"]
    del lines[0]["tiles"]
    record = scored(tmp_path, settings, lines)
    assert (record.traced_by, record.segmented, record.tiles) == ("team", None, None)


def test_a_record_of_a_map_with_no_reference(tmp_path: Path, settings: Settings) -> None:
    lines = single_agent_1_0_0()
    lines[0]["map"]["file_name"] = "map-1000x800.png"
    record = scored(tmp_path, settings, lines)
    assert (record.map, record.map_image) == (None, "map-1000x800")


def test_the_lines_between_are_not_read(tmp_path: Path, settings: Settings) -> None:
    path = tmp_path / "r.jsonl"
    first, last = single_agent_1_0_0()
    path.write_text(
        json.dumps(first) + "\n{not json\n" + json.dumps(last) + "\n\n", encoding="utf-8"
    )
    assert isinstance(read_record(path, settings), Record)


def test_an_unfinished_trace_with_final_items_is_scored(tmp_path: Path, settings: Settings) -> None:
    lines = [trace_line("stopped"), summary_line("stopped", ending="cancelled", items=ITEMS)]
    record = scored(tmp_path, settings, lines)
    assert record.ending == Ending("cancelled", ())
    assert len(record.items.walls) == 2


def test_an_empty_trace_is_scored(tmp_path: Path, settings: Settings) -> None:
    lines = [trace_line("empty"), summary_line("empty")]
    record = scored(tmp_path, settings, lines)
    assert (record.items.walls, record.items.portals, record.items.lights) == ((), (), ())


def test_an_item_without_an_id_is_read(tmp_path: Path, settings: Settings) -> None:
    lines = single_agent_1_0_0()
    del lines[1]["geometry"]["walls"][0]["id"]
    assert scored(tmp_path, settings, lines).items.walls[0].id is None


# --- Not scorable from the record ------------------------------------------------------


def _not_scorable(tmp_path: Path, settings: Settings, lines: Lines, trace: str) -> None:
    result = refused(tmp_path, settings, lines)
    assert (result.trace, result.reason) == (trace, "not scorable from the record")


def test_a_cancelled_record_without_summary(tmp_path: Path, settings: Settings) -> None:
    _not_scorable(tmp_path, settings, cancelled_without_summary(), "cancelled")


def test_a_summary_without_geometry(tmp_path: Path, settings: Settings) -> None:
    _not_scorable(tmp_path, settings, summary_without_geometry(), "nogeometry")


@pytest.mark.parametrize("kind", ["walls", "portals", "lights"])
def test_a_geometry_without_one_of_its_lists(tmp_path: Path, settings: Settings, kind: str) -> None:
    lines = single_agent_1_0_0()
    del lines[1]["geometry"][kind]
    _not_scorable(tmp_path, settings, lines, "single100")


def test_a_geometry_whose_list_is_not_a_list(tmp_path: Path, settings: Settings) -> None:
    lines = single_agent_1_0_0()
    lines[1]["geometry"]["walls"] = {}
    _not_scorable(tmp_path, settings, lines, "single100")


def test_a_geometry_that_is_not_an_object(tmp_path: Path, settings: Settings) -> None:
    lines = single_agent_1_0_0()
    lines[1]["geometry"] = []
    _not_scorable(tmp_path, settings, lines, "single100")


def test_a_last_line_that_is_not_a_summary(tmp_path: Path, settings: Settings) -> None:
    lines = [*single_agent_1_0_0()[:1], {"type": "model_call", "trace_id": "single100"}]
    _not_scorable(tmp_path, settings, lines, "single100")


# --- Record version not known ----------------------------------------------------------


@pytest.mark.parametrize("version", ["2.0.0", "0.9.0", "one", "1.0"])
def test_a_version_other_than_1(tmp_path: Path, settings: Settings, version: str) -> None:
    lines = single_agent_1_0_0()
    lines[0]["record_version"] = version
    result = refused(tmp_path, settings, lines)
    assert (result.trace, result.reason) == ("single100", "record version not known")
    assert result.detail == f"record_version is {version!r}; this reads version 1"


def test_a_version_of_1_with_any_minor_is_read(tmp_path: Path, settings: Settings) -> None:
    lines = single_agent_1_0_0()
    lines[0]["record_version"] = "1.7.3"
    assert scored(tmp_path, settings, lines).record_version == "1.7.3"


type Edit = Callable[[Any, Any], object]


def _edit(change: Edit) -> Edit:
    """A change to a made-up trace line and summary line, typed for the table below."""
    return change


# --- Cannot be read --------------------------------------------------------------------


def test_an_empty_file(tmp_path: Path, settings: Settings) -> None:
    path = tmp_path / "r.jsonl"
    path.write_text("\n", encoding="utf-8")
    result = read_record(path, settings)
    assert isinstance(result, NotScored)
    assert (result.trace, result.reason, result.detail) == ("r.jsonl", "cannot be read", "empty")


def test_a_file_that_is_not_there(tmp_path: Path, settings: Settings) -> None:
    result = read_record(tmp_path / "r.jsonl", settings)
    assert isinstance(result, NotScored) and result.reason == "cannot be read"


def test_a_first_line_that_is_not_json(tmp_path: Path, settings: Settings) -> None:
    path = tmp_path / "r.jsonl"
    path.write_text("{trace\n", encoding="utf-8")
    result = read_record(path, settings)
    assert isinstance(result, NotScored)
    assert (result.trace, result.reason) == ("r.jsonl", "cannot be read")
    assert result.detail is not None and result.detail.startswith("line 1 is not JSON")


def test_a_last_line_that_is_not_json(tmp_path: Path, settings: Settings) -> None:
    path = tmp_path / "r.jsonl"
    path.write_text(json.dumps(trace_line("t")) + "\n{summ\n", encoding="utf-8")
    result = read_record(path, settings)
    assert isinstance(result, NotScored)
    assert (result.trace, result.reason) == ("t", "cannot be read")
    assert result.detail is not None and result.detail.startswith("line 2 is not JSON")


def test_a_first_line_that_is_not_a_trace_line(tmp_path: Path, settings: Settings) -> None:
    result = refused(tmp_path, settings, [summary_line("t")])
    assert (result.trace, result.reason) == ("r.jsonl", "cannot be read")
    assert result.detail == "line 1 is not a trace line"


@pytest.mark.parametrize(
    ("change", "detail", "trace"),
    [
        (_edit(lambda t, s: t.pop("trace_id")), "trace.trace_id is missing or not text", "r.jsonl"),
        (_edit(lambda t, s: t["map"].pop("file_name")), "trace.map.file_name", "x"),
        (_edit(lambda t, s: t["grid"].update(columns=4.0)), "trace.grid.columns", "x"),
        (_edit(lambda t, s: t["grid"].update(rows=True)), "trace.grid.rows", "x"),
        (_edit(lambda t, s: t["grid"].update(cell_size_px=0)), "trace.grid.cell_size_px", "x"),
        (_edit(lambda t, s: t.pop("started_at")), "trace.started_at", "x"),
        (_edit(lambda t, s: t.pop("model")), "trace.model", "x"),
        (_edit(lambda t, s: t["settings"].pop("effort")), "trace.settings.effort", "x"),
        (
            _edit(lambda t, s: s["geometry"]["walls"][0]["b"].pop("y")),
            "walls[0].b is not a point",
            "x",
        ),
        (
            _edit(lambda t, s: s["geometry"]["portals"][0].pop("a")),
            "portals[0].a is not a point",
            "x",
        ),
        (_edit(lambda t, s: s["geometry"]["lights"][0].pop("position")), "lights[0].position", "x"),
        (_edit(lambda t, s: s["geometry"]["walls"].append(3)), "walls[2] is not an object", "x"),
        (_edit(lambda t, s: s.pop("ending")), "summary.ending is missing or not text", "x"),
        (_edit(lambda t, s: s.pop("elapsed_seconds")), "summary.elapsed_seconds", "x"),
        (_edit(lambda t, s: s["cost"].pop("amount")), "summary.cost", "x"),
        (_edit(lambda t, s: s.update(failed_tiles=["2"])), "summary.failed_tiles", "x"),
    ],
)
def test_a_record_missing_what_is_read(
    tmp_path: Path, settings: Settings, change: Any, detail: str, trace: str
) -> None:
    first, last = trace_line("x"), summary_line("x", items=ITEMS)
    change(first, last)
    result = refused(tmp_path, settings, [first, last])
    assert (result.trace, result.reason) == (trace, "cannot be read")
    assert result.detail is not None and detail in result.detail, result.detail


def test_a_team_role_without_its_model(tmp_path: Path, settings: Settings) -> None:
    lines = team_1_1_0_segmented()
    lines[0]["roles"]["walls"]["model"] = {"id": "claude-sonnet"}
    result = refused(tmp_path, settings, lines)
    assert result.reason == "cannot be read"
    assert result.detail == "trace.roles.walls.model.name is missing or not text"


def test_a_team_role_without_its_effort(tmp_path: Path, settings: Settings) -> None:
    lines = team_1_1_0_segmented()
    del lines[0]["roles"]["reviewer"]["effort"]
    result = refused(tmp_path, settings, lines)
    assert result.detail == "trace.roles.reviewer.effort is missing or not text"


def test_the_model_of_the_single_agent_is_read_from_model(
    tmp_path: Path, settings: Settings
) -> None:
    lines = single_agent_1_0_0()
    lines[0]["model"] = model("openai-sol", "Sol")
    lines[0]["settings"]["effort"] = "medium"
    record = scored(tmp_path, settings, lines)
    assert record.models == (ModelUse(None, "openai-sol", "Sol", "medium"),)


def test_a_file_that_is_not_text(tmp_path: Path, settings: Settings) -> None:
    path = tmp_path / "r.jsonl"
    path.write_bytes(b"\xff\xfe\x00{")
    result = read_record(path, settings)
    assert isinstance(result, NotScored)
    assert result.reason == "cannot be read"
    assert result.detail is not None and result.detail.startswith("not text")


def test_a_first_line_that_is_json_but_not_an_object(tmp_path: Path, settings: Settings) -> None:
    path = tmp_path / "r.jsonl"
    path.write_text("[1, 2]\n", encoding="utf-8")
    result = read_record(path, settings)
    assert isinstance(result, NotScored)
    assert result.detail == "line 1 is not a trace line"
