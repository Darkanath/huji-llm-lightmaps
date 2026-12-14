"""The data file of a run (contracts/data-file.md; data-model.md section 6).

The rows are made as a run makes them: a made-up folder is found, scored and turned into
rows. The castle's reference is 7 cells of wall, one door and one light source
(tests/folders.py).
"""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from evaluation.datafile import (
    DataFile,
    DataFileFault,
    PortalsData,
    RowData,
    WallsData,
    build,
    dumps,
    read,
    reference_data,
    row_data,
    scoring_data,
    write,
)
from evaluation.score import score
from evaluation.stages import ListedTrace, Stage, StageList
from evaluation.traces import find
from evaluation.uvtt import read_references
from tests.folders import export, record, settings
from tests.made_up import geometry, team_1_1_0_segmented, write_record

NO_STAGES = StageList(())


def made(root: Path, stages: StageList = NO_STAGES) -> DataFile:
    """The data file of the traces under `root / "given"`, as a run builds it."""
    chosen = settings(root)
    references = read_references(chosen)
    found = find([root / "given"], chosen, references)
    by_map = {reference.map: reference for reference in references}
    rows = [
        row_data(
            trace,
            score(by_map[trace.map].items, (trace.record or trace.export).items, chosen.scoring),  # type: ignore[union-attr]
            None,
            stages,
            f"pictures/{trace.name}-0123456789ab.webp",
        )
        for trace in found.traces
    ]
    return build(
        scoring_data(chosen.scoring),
        "f" * 64,
        [reference_data(reference) for reference in references],
        rows,
        found.not_scored,
        found.skipped,
    )


def only_row(root: Path, stages: StageList = NO_STAGES) -> RowData:
    (row,) = made(root, stages).rows
    return row


# --- A row ------------------------------------------------------------------------------


def test_a_row_of_a_record_of_the_single_agent(tmp_path: Path) -> None:
    record(tmp_path / "given" / "one.jsonl", "one")
    row = only_row(tmp_path)
    assert row.model_dump(exclude={"walls", "portals", "lights"}) == {
        "trace": "one",
        "trace_id": "one",
        "record_file": "one.jsonl",
        "export_file": None,
        "scored_from": "record",
        "record_reason": None,
        "export_agrees": None,
        "map": "castle",
        "stage": "stage not given",
        "stage_uncertain": None,
        "name": None,
        "traced_by": "single agent",
        "way": "single agent",
        "segmented": False,
        "tiles": None,
        "models": ({"roles": (), "id": "claude-sonnet", "name": "Sonnet", "effort": "high"},),
        "model_group": "Sonnet, high",
        "ending": "completed",
        "failed_tiles": (),
        "grid_unconfirmed": None,
        "started_at": "2026-12-14T09:00:00.000Z",
        "elapsed_seconds": 123.5,
        "cost": {"amount": "0.380564", "currency": "USD"},
        "picture": "pictures/one-0123456789ab.webp",
    }
    assert row.walls.model_dump() == {
        "pieces": 2,
        "reference_length": 7.0,
        "traced_length": 7.0,
        "found_length": 7.0,
        "right_length": 7.0,
        "found": 1.0,
        "right": 1.0,
        "combined": 1.0,
        # Walls off is a sum of distances along the walls: nothing, to within rounding.
        "off": pytest.approx(0.0, abs=1e-12),  # type: ignore[reportUnknownMemberType]
    }
    assert row.portals.model_dump() == {
        "reference": 1,
        "traced": 1,
        "matched": 1,
        "reference_length": 1.0,
        "traced_length": 1.0,
        "found_length": 1.0,
        "right_length": 1.0,
        "found": 1.0,
        "right": 1.0,
        "combined": 1.0,
        "missing": (),
        "extra": (),
        "blocked": (),
    }


def test_a_row_of_the_team_with_roles_of_two_models(tmp_path: Path) -> None:
    (tmp_path / "given").mkdir()
    write_record(tmp_path / "given" / "team.jsonl", team_1_1_0_segmented())
    row = only_row(tmp_path)
    assert (row.traced_by, row.way, row.segmented, row.tiles) == (
        "team",
        "team, segmented",
        True,
        2,
    )
    # One entry for the roles that share a model and effort, in the record's order.
    assert [(m.roles, m.id, m.name, m.effort) for m in row.models] == [
        (("orchestrator", "reviewer"), "claude-opus", "Opus", "medium"),
        (("walls", "portals", "lights"), "claude-sonnet", "Sonnet", "high"),
    ]
    assert row.model_group == (
        "orchestrator, reviewer: Opus, medium; walls, portals, lights: Sonnet, high"
    )
    assert (row.ending, row.failed_tiles) == ("completed", (2,))


def test_the_missing_the_extra_and_the_blocked_keep_their_positions(tmp_path: Path) -> None:
    # The trace walls the door over, puts a door where there is none and a light source far
    # from the reference's.
    items = geometry(
        walls=[((0, 0), (4, 0)), ((4, 0), (4, 3)), ((1, 3), (2, 3))],
        portals=[((3, 1), (3, 2))],
        lights=[(0.5, 0.5)],
    )
    record(tmp_path / "given" / "one.jsonl", "one", items=items)
    row = only_row(tmp_path)
    door = {"a": {"x": 1.0, "y": 3.0}, "b": {"x": 2.0, "y": 3.0}}
    assert row.portals.model_dump(include={"missing", "extra", "blocked"}) == {
        "missing": (door,),
        "extra": ({"id": "p1", "a": {"x": 3.0, "y": 1.0}, "b": {"x": 3.0, "y": 2.0}},),
        "blocked": ({**door, "covered": 1.0},),
    }
    assert row.lights.model_dump(include={"missing", "extra"}) == {
        "missing": ({"position": {"x": 2.5, "y": 1.5}},),
        "extra": ({"id": "l1", "position": {"x": 0.5, "y": 0.5}},),
    }


def test_a_row_of_an_export_alone_knows_nothing_of_a_record(tmp_path: Path) -> None:
    export(tmp_path / "given" / "castle_map.dd2vtt", confirmed=False)
    row = only_row(tmp_path)
    assert row.model_dump(exclude={"walls", "portals", "lights", "picture", "map"}) == {
        "trace": "castle_map.dd2vtt",
        "trace_id": None,
        "record_file": None,
        "export_file": "castle_map.dd2vtt",
        "scored_from": "export",
        "record_reason": None,
        "export_agrees": None,
        "stage": "stage not given",
        "stage_uncertain": None,
        "name": None,
        "traced_by": None,
        "way": "not known",
        "segmented": None,
        "tiles": None,
        "models": (),
        "model_group": None,
        "ending": None,
        "failed_tiles": (),
        "grid_unconfirmed": True,
        "started_at": None,
        "elapsed_seconds": None,
        "cost": None,
    }
    # An export gives its items no id.
    assert row.walls.found == 1.0


def test_a_row_scored_from_the_export_beside_a_record_that_gave_no_items(tmp_path: Path) -> None:
    record(tmp_path / "given" / "run.jsonl", "abc", items=None)
    export(tmp_path / "given" / "castle_map.dd2vtt")
    stages = StageList(
        (Stage("early", "c", "team", True, (ListedTrace("abc", "castle-1", None),)),)
    )
    row = only_row(tmp_path, stages)
    # It keeps the trace id, and with it its stage; nothing else of the record is known,
    # and so not who traced either: the stage speaks only where a record is silent.
    assert (row.trace, row.trace_id, row.record_file, row.export_file) == (
        "abc",
        "abc",
        "run.jsonl",
        "castle_map.dd2vtt",
    )
    assert (row.scored_from, row.record_reason) == ("export", "not scorable from the record")
    assert (row.stage, row.name) == ("early", "castle-1")
    assert (row.traced_by, row.way, row.started_at) == (None, "not known", None)


def test_the_stage_and_who_traced_where_the_record_is_silent(tmp_path: Path) -> None:
    record(tmp_path / "given" / "one.jsonl", "one")
    listed = ListedTrace("one", "tavern-1", "It may be later.")
    row = only_row(tmp_path, StageList((Stage("before", "c", "team", False, (listed,)),)))
    assert (row.stage, row.stage_uncertain, row.name) == ("before", "It may be later.", "tavern-1")
    assert (row.traced_by, row.way, row.segmented) == ("team", "team, unsegmented", False)


# --- The null rules ---------------------------------------------------------------------


def test_what_is_not_a_number_is_null(tmp_path: Path) -> None:
    # The tavern's reference has a wall and nothing else; the trace has nothing at all.
    record(tmp_path / "given" / "one.jsonl", "one", items=geometry(), image="tavern_map_grid.png")
    row = only_row(tmp_path)
    walls, portals = row.walls, row.portals
    assert (walls.found, walls.right, walls.combined, walls.off) == (0.0, None, 0.0, None)
    assert (portals.found, portals.right, portals.combined) == (None, None, None)


@pytest.mark.parametrize(
    "changed",
    [
        {"found": None},  # there is length to find
        {"reference_length": 0.0},  # nothing to find, yet found is a number
        {"right": None},
        {"combined": None},
        {"off": None},
        {"found_length": 0.0},
    ],
)
def test_a_block_that_breaks_a_null_rule_is_no_data(changed: dict[str, Any]) -> None:
    block: dict[str, Any] = {
        "pieces": 1,
        "reference_length": 2.0,
        "traced_length": 2.0,
        "found_length": 1.0,
        "right_length": 1.0,
        "found": 0.5,
        "right": 0.5,
        "combined": 0.5,
        "off": 0.1,
    }
    WallsData.model_validate(block)
    with pytest.raises(ValidationError):
        WallsData.model_validate({**block, **changed})


PORTALS: dict[str, Any] = {
    "reference": 2,
    "traced": 1,
    "matched": 0,
    "reference_length": 2.0,
    "traced_length": 2.0,
    "found_length": 2.0,
    "right_length": 2.0,
    "found": 1.0,
    "right": 1.0,
    "combined": 1.0,
    "missing": (),
    "extra": (),
    "blocked": (),
}
"""Two 1-cell doors and one 2-cell traced portal over both: matched none, found all."""
LENGTHS = ("reference_length", "traced_length", "found_length", "right_length")


@pytest.mark.parametrize(
    "changed",
    [
        {"reference_length": 0.0},  # nothing to find by length, yet found is a number
        {"traced_length": 0.0},
        {"found": None},
        {"right": None},
        {"reference_length": None},  # some of the lengths and not the others
        {"found_length": None, "right_length": None},
    ],
)
def test_a_portals_block_follows_the_null_rules_by_length(changed: dict[str, Any]) -> None:
    PortalsData.model_validate(PORTALS)
    with pytest.raises(ValidationError):
        PortalsData.model_validate({**PORTALS, **changed})


def test_a_portals_block_of_data_version_1_0_0_has_no_lengths_and_follows_the_counts() -> None:
    old = {key: value for key, value in PORTALS.items() if key not in LENGTHS}
    old |= {"matched": 1, "found": 0.5, "right": 1.0, "combined": 2 / 3}
    assert PortalsData.model_validate(old).found_length is None
    with pytest.raises(ValidationError):
        PortalsData.model_validate({**old, "reference": 0})


def test_a_file_of_data_version_1_0_0_is_read_and_one_of_1_1_0_needs_the_lengths(
    tmp_path: Path,
) -> None:
    a_folder(tmp_path)
    document = json.loads(dumps(made(tmp_path)))
    for row in document["rows"]:
        for key in LENGTHS:
            del row["portals"][key]
    path = tmp_path / "run.json"
    path.write_text(json.dumps({**document, "data_version": "1.0.0"}), encoding="utf-8")
    assert read(path).data_version == "1.0.0"
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(DataFileFault, match="portal lengths"):
        read(path)


# --- The whole file ---------------------------------------------------------------------


def a_folder(root: Path) -> None:
    given = root / "given"
    record(given / "c.jsonl", "c")
    # The same start time as "c": the trace id decides.
    record(given / "b.jsonl", "b")
    record(given / "t.jsonl", "t", image="tavern_map_grid.png")
    # An export alone has no start time: last of its map.
    export(given / "x" / "castle_map.dd2vtt")
    record(given / "h.jsonl", "h", image="map-1000x800.png")
    (given / "notes.txt").write_text("neither", encoding="utf-8")


def test_rows_are_ordered_and_counted(tmp_path: Path) -> None:
    a_folder(tmp_path)
    data = made(tmp_path)
    assert [(row.map, row.trace) for row in data.rows] == [
        ("castle", "b"),
        ("castle", "c"),
        ("castle", "castle_map.dd2vtt"),
        ("tavern", "t"),
    ]
    assert data.counts.model_dump() == {
        "given": 5,
        "scored": 4,
        "not_scored": 1,
        "skipped": 1,
        "stage_not_given": 4,
        "record_and_export_disagree": 0,
    }
    assert [n.model_dump() for n in data.not_scored] == [
        {
            "trace": "h",
            "file": "h.jsonl",
            "reason": "no reference",
            "detail": "the map image 'map-1000x800' is of no map of the configuration",
        }
    ]
    assert data.skipped == ("notes.txt",)
    castle = data.references[0]
    assert castle.model_dump(exclude={"sha256"}) == {
        "map": "castle",
        "file": "castle.dd2vtt",
        "grid": {"columns": 4, "rows": 3, "cell_size_px": 10, "origin": {"x": 0.0, "y": 0.0}},
        "wall_polylines": 2,
        "wall_pieces": 2,
        "wall_length": 7.0,
        "portals": 1,
        "lights": 1,
    }
    assert len(castle.sha256) == 64


def test_counts_that_do_not_add_up_are_no_data(tmp_path: Path) -> None:
    a_folder(tmp_path)
    document = made(tmp_path).model_dump()
    document["counts"]["given"] = 6
    with pytest.raises(ValidationError):
        DataFile.model_validate(document)


def test_it_is_written_as_the_contract_says_and_read_back(tmp_path: Path) -> None:
    a_folder(tmp_path)
    data = made(tmp_path)
    text = dumps(data)
    assert text.startswith(
        '{\n "data_version": "1.2.0",\n "settings": {\n  "wall_distance_cells": 0.25,'
    )
    assert text.endswith("\n}\n")
    document = json.loads(text)
    assert list(document) == [
        "data_version",
        "settings",
        "picture_settings_sha256",
        "references",
        "counts",
        "rows",
        "not_scored",
        "skipped",
    ]
    # Unrounded, and by the shortest form that reads back the same.
    assert '"overlap_tolerance_cells": 1e-09' in text
    assert '"elapsed_seconds": 123.5' in text
    # No date, label or folder: file names only.
    assert str(tmp_path) not in text

    path = tmp_path / "results" / "run.json"
    path.parent.mkdir()
    write(path, data)
    assert path.read_text(encoding="utf-8") == text
    assert read(path) == data


def test_a_file_is_never_written_over(tmp_path: Path) -> None:
    a_folder(tmp_path)
    path = tmp_path / "run.json"
    path.write_text("kept", encoding="utf-8")
    with pytest.raises(FileExistsError):
        write(path, made(tmp_path))
    assert path.read_text(encoding="utf-8") == "kept"


def test_a_reader_accepts_fields_it_does_not_know(tmp_path: Path) -> None:
    a_folder(tmp_path)
    data = made(tmp_path)
    document = json.loads(dumps(data))
    document["added_later"] = 1
    document["rows"][0]["added_later"] = 1
    path = tmp_path / "run.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    assert read(path) == data


@pytest.mark.parametrize("text", ["{", "[]", '{"data_version": "1.0.0"}'])
def test_what_is_not_a_data_file_is_refused(tmp_path: Path, text: str) -> None:
    path = tmp_path / "run.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(DataFileFault, match="not a data file"):
        read(path)


def test_a_data_file_that_is_not_there_is_refused(tmp_path: Path) -> None:
    with pytest.raises(DataFileFault, match="cannot be read"):
        read(tmp_path / "run.json")
