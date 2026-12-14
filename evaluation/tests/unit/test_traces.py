"""Finding the traces under the given paths and joining them into rows (data-model.md
section 3: "What a file is", "Not scored", "One trace, one row"; research R8, R10).
"""

import os
from pathlib import Path
from typing import Any

import pytest

from evaluation.traces import Found, find
from evaluation.uvtt import read_references
from tests.folders import OTHER_IMAGE, export, record, settings
from tests.made_up import geometry


def found(root: Path, *paths: Path) -> Found:
    chosen = settings(root)
    return find(paths or [root / "given"], chosen, read_references(chosen))


def names(result: Found) -> list[str]:
    return [trace.name for trace in result.traces]


# --- What a file is ---------------------------------------------------------------------


def test_what_a_file_is(tmp_path: Path) -> None:
    given = tmp_path / "given"
    record(given / "one.jsonl", "one")
    for ending in ("dd2vtt", "df2vtt", "uvtt"):
        export(given / ending / f"castle_map.{ending}")
    (given / "log.jsonl").write_text('{"type": "step"}\n', encoding="utf-8")
    (given / "empty.jsonl").write_text("", encoding="utf-8")
    (given / "notes.jsonl").write_text("not JSON\n", encoding="utf-8")
    (given / "end.png").write_bytes(b"\x89PNG")
    # Passed over without being named: README files and the stage list itself.
    (given / "README.md").write_text("# Traces\n", encoding="utf-8")

    result = found(tmp_path)
    assert names(result) == ["castle_map.dd2vtt", "castle_map.df2vtt", "one", "castle_map.uvtt"]
    assert result.skipped == ("empty.jsonl", "end.png", "log.jsonl", "notes.jsonl")
    assert result.not_scored == ()


def test_the_stage_list_is_passed_over(tmp_path: Path) -> None:
    traces = tmp_path / "traces"
    record(traces / "one.jsonl", "one")
    (traces / "stages.toml").write_text("", encoding="utf-8")
    (traces / "other.toml").write_text("", encoding="utf-8")
    assert found(tmp_path, traces).skipped == ("other.toml",)


def test_folders_are_walked_and_names_sorted(tmp_path: Path) -> None:
    given = tmp_path / "given"
    record(given / "b" / "deep" / "2.jsonl", "second")
    record(given / "c.jsonl", "third")
    record(given / "a" / "1.jsonl", "first")
    assert names(found(tmp_path)) == ["first", "second", "third"]


def test_paths_are_read_in_the_order_given_and_a_file_may_be_given(tmp_path: Path) -> None:
    first = record(tmp_path / "z" / "1.jsonl", "from-z")
    record(tmp_path / "a" / "1.jsonl", "from-a")
    assert names(found(tmp_path, first, tmp_path / "a")) == ["from-z", "from-a"]


def test_a_path_given_twice_is_read_once(tmp_path: Path) -> None:
    given = tmp_path / "given"
    export(given / "castle_map.dd2vtt")
    assert names(found(tmp_path, given, given / "castle_map.dd2vtt")) == ["castle_map.dd2vtt"]


# --- The map and the grid ---------------------------------------------------------------


def test_a_trace_has_the_map_of_its_record_or_its_export(tmp_path: Path) -> None:
    given = tmp_path / "given"
    record(given / "a" / "1.jsonl", "a-tavern-record", image="tavern_map_grid.png")
    export(given / "b" / "anything.dd2vtt")  # by the image it embeds, the castle's
    export(given / "c" / "tavern_map_grid.dd2vtt", image=OTHER_IMAGE)  # by its file name
    assert [(t.name, t.map) for t in found(tmp_path).traces] == [
        ("a-tavern-record", "tavern"),
        ("anything.dd2vtt", "castle"),
        ("tavern_map_grid.dd2vtt", "tavern"),
    ]


def test_a_trace_of_no_map_of_the_configuration_has_no_reference(tmp_path: Path) -> None:
    given = tmp_path / "given"
    record(given / "a" / "1.jsonl", "haiku", image="map-1000x800.png")
    export(given / "b" / "somewhere.dd2vtt", image=OTHER_IMAGE)
    result = found(tmp_path)
    assert result.traces == ()
    assert [(n.trace, n.file, n.reason) for n in result.not_scored] == [
        ("haiku", "1.jsonl", "no reference"),
        ("somewhere.dd2vtt", "somewhere.dd2vtt", "no reference"),
    ]
    assert "map-1000x800" in (result.not_scored[0].detail or "")


def test_a_grid_that_differs_from_the_references_is_not_scored(tmp_path: Path) -> None:
    given = tmp_path / "given"
    record(given / "a" / "1.jsonl", "wider", columns=5)
    record(given / "b" / "1.jsonl", "finer", cell=20)
    export(given / "c" / "castle_map.dd2vtt", rows=4)
    export(given / "d" / "castle_map.dd2vtt", origin=(0.5, 0))
    result = found(tmp_path)
    assert result.traces == ()
    assert [(n.trace, n.reason) for n in result.not_scored] == [
        ("wider", "grid differs from the reference's"),
        ("finer", "grid differs from the reference's"),
        ("castle_map.dd2vtt", "grid differs from the reference's"),
        ("castle_map.dd2vtt", "grid differs from the reference's"),
    ]
    # Both grids are given.
    assert result.not_scored[0].detail == (
        "the trace's grid is 5 by 3 cells of 10 pixels; "
        "the reference's is 4 by 3 cells of 10 pixels from (0, 0)"
    )
    assert result.not_scored[3].detail == (
        "the trace's grid is 4 by 3 cells of 10 pixels from (0.5, 0); "
        "the reference's is 4 by 3 cells of 10 pixels from (0, 0)"
    )


def test_what_the_readers_could_not_read_is_listed(tmp_path: Path) -> None:
    given = tmp_path / "given"
    record(given / "a" / "1.jsonl", "cancelled", items=None)
    (given / "b").mkdir()
    (given / "b" / "broken.uvtt").write_text("{", encoding="utf-8")
    result = found(tmp_path)
    assert [(n.trace, n.reason) for n in result.not_scored] == [
        ("cancelled", "not scorable from the record"),
        ("broken.uvtt", "cannot be read"),
    ]


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
def test_a_record_that_cannot_be_opened_is_listed(tmp_path: Path) -> None:
    path = record(tmp_path / "given" / "locked.jsonl", "locked")
    path.chmod(0)
    result = found(tmp_path)
    assert [(n.trace, n.reason) for n in result.not_scored] == [("locked.jsonl", "cannot be read")]
    assert result.skipped == ()


# --- One trace, one row -----------------------------------------------------------------


def test_records_with_the_same_trace_id_are_one_trace_the_first_found(tmp_path: Path) -> None:
    given = tmp_path / "given"
    record(given / "01" / "run.jsonl", "same")
    record(given / "records" / "copy.jsonl", "same")
    result = found(tmp_path)
    assert names(result) == ["same"]
    assert result.traces[0].record is not None
    assert result.traces[0].record.record_file == "run.jsonl"
    assert (result.not_scored, result.skipped) == ((), ())


def test_an_export_beside_the_records_of_one_trace_is_that_traces_export(tmp_path: Path) -> None:
    given = tmp_path / "given"
    record(given / "01" / "run.jsonl", "one")
    export(given / "01" / "castle_map.dd2vtt")
    (trace,) = found(tmp_path).traces
    assert (trace.name, trace.map) == ("one", "castle")
    assert trace.record is not None and trace.export is not None
    assert trace.export.export_file == "castle_map.dd2vtt"


def test_the_export_is_joined_to_its_trace_wherever_the_record_was_first_found(
    tmp_path: Path,
) -> None:
    # As in out/traces: the records again in one folder, read first here.
    given = tmp_path / "given"
    record(given / "records" / "run.jsonl", "one")
    record(given / "01" / "run.jsonl", "one")
    export(given / "01" / "castle_map.dd2vtt")
    (trace,) = found(tmp_path, given / "records", given / "01").traces
    assert trace.name == "one" and trace.export is not None


def test_an_export_alone_is_a_trace_of_its_own(tmp_path: Path) -> None:
    export(tmp_path / "given" / "castle_map.dd2vtt")
    (trace,) = found(tmp_path).traces
    assert (trace.name, trace.map, trace.record) == ("castle_map.dd2vtt", "castle", None)
    assert trace.export is not None


def test_an_export_beside_the_records_of_two_traces_is_a_trace_of_its_own(
    tmp_path: Path,
) -> None:
    given = tmp_path / "given"
    record(given / "1.jsonl", "one")
    record(given / "2.jsonl", "two")
    export(given / "castle_map.dd2vtt")
    result = found(tmp_path)
    assert names(result) == ["one", "two", "castle_map.dd2vtt"]
    assert [t.export is None for t in result.traces] == [True, True, False]


def test_of_two_exports_beside_one_trace_the_first_is_its_export(tmp_path: Path) -> None:
    given = tmp_path / "given"
    record(given / "run.jsonl", "one")
    export(given / "a.dd2vtt")
    export(given / "b.dd2vtt")
    result = found(tmp_path)
    assert names(result) == ["b.dd2vtt", "one"]
    assert result.traces[1].export is not None
    assert result.traces[1].export.export_file == "a.dd2vtt"


def broken_item(path: Path, trace_id: str) -> Path:
    """A record whose summary holds a wall without its coordinates: it cannot be read."""
    items = geometry(walls=[((0, 0), (4, 0))])
    del items["walls"][0]["b"]
    return record(path, trace_id, items=items)


@pytest.mark.parametrize(
    "reason", ["not scorable from the record", "cannot be read", "record version not known"]
)
def test_a_trace_whose_record_gives_no_items_is_scored_from_the_export_beside_it(
    tmp_path: Path, reason: str
) -> None:
    given = tmp_path / "given"
    if reason == "cannot be read":
        broken_item(given / "run.jsonl", "one")
    elif reason == "record version not known":
        record(given / "run.jsonl", "one", version="2.0.0")
    else:
        record(given / "run.jsonl", "one", items=None)
    export(given / "castle_map.dd2vtt")
    result = found(tmp_path)
    (trace,) = result.traces
    # One trace, named by its trace id, with the export's items and no record.
    assert (trace.name, trace.map, trace.record) == ("one", "castle", None)
    assert trace.export is not None and trace.export.export_file == "castle_map.dd2vtt"
    # Why it is scored from the export: the record's reason, kept.
    assert trace.unread_record is not None
    assert (trace.unread_record.file, trace.unread_record.reason) == ("run.jsonl", reason)
    assert result.not_scored == ()


def test_a_trace_scored_from_its_record_has_no_unread_record(tmp_path: Path) -> None:
    given = tmp_path / "given"
    record(given / "run.jsonl", "one")
    export(given / "castle_map.dd2vtt")
    export(tmp_path / "given" / "alone" / "castle_map.dd2vtt")
    assert [t.unread_record for t in found(tmp_path).traces] == [None, None]


@pytest.mark.parametrize("changed", [{"image": OTHER_IMAGE}, {"columns": 5}, None])
def test_when_the_export_cannot_be_scored_either_the_trace_is_listed_once_for_its_record(
    tmp_path: Path, changed: dict[str, Any] | None
) -> None:
    # The export beside it is of no map (named for none), of another grid, or broken.
    given = tmp_path / "given"
    record(given / "run.jsonl", "cancelled", items=None)
    if changed is None:
        (given / "somewhere.dd2vtt").write_text("{", encoding="utf-8")
    else:
        export(given / "somewhere.dd2vtt", **changed)
    result = found(tmp_path)
    assert result.traces == ()
    assert [(n.trace, n.file, n.reason) for n in result.not_scored] == [
        ("cancelled", "run.jsonl", "not scorable from the record")
    ]


def test_a_broken_export_beside_a_trace_is_listed_and_the_trace_keeps_its_record(
    tmp_path: Path,
) -> None:
    given = tmp_path / "given"
    record(given / "run.jsonl", "one")
    (given / "castle_map.dd2vtt").write_text("{", encoding="utf-8")
    result = found(tmp_path)
    assert names(result) == ["one"]
    assert result.traces[0].export is None
    assert [(n.trace, n.reason) for n in result.not_scored] == [
        ("castle_map.dd2vtt", "cannot be read")
    ]
