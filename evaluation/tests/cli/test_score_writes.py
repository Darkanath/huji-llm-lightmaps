"""`evaluate score`, the whole run: steps 3, 6 and 7 of the order of work of
specs/005-trace-evaluation/contracts/command.md. A run adds a data file and a report, named
by its date and label, and a picture per scored trace, to the results folder; it never
writes over anything there (spec FR-028, FR-028a).

The repository is the made-up one of tests/folders.py; its results folder is
`<tmp>/results` and its stage list `<tmp>/traces/stages.toml`.
"""

import datetime
import json
import re
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from evaluation import cli, run
from evaluation.config import CONFIG_VARIABLE
from evaluation.datafile import DataFile, read
from tests.contract.test_data_file import faults
from tests.folders import CASTLE_ITEMS, export, record, repository
from tests.made_up import summary_line, trace_line, write_record

DAY = "2026-12-14"


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The made-up repository, with its configuration named."""
    monkeypatch.setenv(CONFIG_VARIABLE, str(repository(tmp_path)))
    return tmp_path


def score(
    capsys: pytest.CaptureFixture[str], root: Path, label: str = "first", *more: object
) -> tuple[int, list[str], str]:
    """Run `evaluate score <root>/given --label <label> --date 2026-12-14`."""
    arguments = ["score", root / "given", "--label", label, "--date", DAY, *more]
    status = cli.main([str(a) for a in arguments])
    captured = capsys.readouterr()
    return status, captured.out.splitlines(), captured.err


def data_of(root: Path, label: str = "first") -> DataFile:
    """The run's data file, which follows its committed schema."""
    path = root / "results" / f"{DAY}-{label}.json"
    assert faults(json.loads(path.read_text(encoding="utf-8"))) == []
    return read(path)


def tree(root: Path) -> dict[Path, bytes | None]:
    """Every file and folder under `root`, with each file's bytes."""
    return {p: p.read_bytes() if p.is_file() else None for p in sorted(root.rglob("*"))}


# --- The Independent Test of User Story 2 -----------------------------------------------


def test_three_traces_one_of_no_reference_and_one_with_no_final_items(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    given = root / "given"
    record(given / "a.jsonl", "one")
    record(given / "b.jsonl", "haiku", image="map-1000x800.png")
    record(given / "c.jsonl", "cancelled", items=None)
    status, lines, err = score(capsys, root)
    assert (status, err) == (0, "")
    results = root / "results"

    # What was printed last: the pictures, both paths, the counts.
    assert lines[-4:] == [
        "pictures  drawn 1, already there 0",
        f"data file  {results / '2026-12-14-first.json'}",
        f"report  {results / '2026-12-14-first.md'}",
        "given 3, scored 1, not scored 2, skipped 0",
    ]

    # The data file.
    data = data_of(root)
    assert data.counts.model_dump() == {
        "given": 3,
        "scored": 1,
        "not_scored": 2,
        "skipped": 0,
        "stage_not_given": 1,
        "record_and_export_disagree": 0,
    }
    assert [(n.trace, n.reason) for n in data.not_scored] == [
        ("haiku", "no reference"),
        ("cancelled", "not scorable from the record"),
    ]
    (row,) = data.rows
    assert (row.trace, row.map, row.walls.found, row.portals.found, row.lights.found) == (
        "one",
        "castle",
        1.0,
        1.0,
        1.0,
    )

    # The picture: named by the trace and a fingerprint, in the shared pictures folder.
    assert re.fullmatch(r"pictures/one-[0-9a-f]{12}\.webp", row.picture)
    with Image.open(results / row.picture) as picture:
        assert (picture.format, picture.size) == ("WEBP", (160, 320))
    assert sorted(p.name for p in results.iterdir()) == [
        "2026-12-14-first.json",
        "2026-12-14-first.md",
        "pictures",
    ]

    # The report: its statement, its row, its summary and its link to the picture.
    report = (results / "2026-12-14-first.md").read_text(encoding="utf-8")
    assert "| 3 | 1 | 2 | 0 | 1 | 0 | 0 |" in report
    assert "| `haiku` | b.jsonl | no reference |" in report
    assert "| `cancelled` | c.jsonl | not scorable from the record |" in report
    assert "| castle | `one` | not named | single agent | stage not given | no |" in report
    assert "| castle | stage not given | single agent | Sonnet, high | 1 | 100.0% |" in report
    assert "| castle | **all stages** | single agent | **all models** | 1 | 100.0% |" in report
    assert f"({row.picture})" in report


# --- The other cases of a folder --------------------------------------------------------


def test_a_record_and_its_export_are_one_row_and_the_stage_list_is_read(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    given = root / "given"
    record(given / "a" / "run.jsonl", "a")
    export(given / "a" / "castle_map.dd2vtt", confirmed=True)
    record(given / "b" / "run.jsonl", "b")
    export(given / "b" / "castle_map.dd2vtt", walls=[])
    (root / "traces").mkdir()
    (root / "traces" / "stages.toml").write_text(
        '[[stage]]\nname = "team, early"\ncovers = "Nothing."\ntraced_by = "team"\n'
        '[[stage.trace]]\nid = "a"\nname = "castle-1"\n',
        encoding="utf-8",
    )
    assert score(capsys, root)[0] == 0
    data = data_of(root)
    assert data.counts.model_dump() == {
        "given": 2,
        "scored": 2,
        "not_scored": 0,
        "skipped": 0,
        "stage_not_given": 1,
        "record_and_export_disagree": 1,
    }
    first, second = data.rows
    assert (first.trace, first.record_file, first.export_file, first.scored_from) == (
        "a",
        "run.jsonl",
        "castle_map.dd2vtt",
        "record",
    )
    assert (first.export_agrees, first.grid_unconfirmed) == (True, False)
    assert (first.stage, first.name, first.traced_by) == ("team, early", "castle-1", "team")
    assert (second.export_agrees, second.stage) == (False, "stage not given")


def test_an_unfinished_trace_with_final_items_is_scored(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (root / "given").mkdir()
    write_record(
        root / "given" / "run.jsonl",
        [trace_line("stopped"), summary_line("stopped", ending="cancelled", items=CASTLE_ITEMS)],
    )
    assert score(capsys, root)[0] == 0
    (row,) = data_of(root).rows
    assert (row.ending, row.walls.found) == ("cancelled", 1.0)


def test_an_unconfirmed_export_is_marked_and_its_picture_named_by_its_file(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    export(root / "given" / "castle_map.dd2vtt", confirmed=False)
    assert score(capsys, root)[0] == 0
    (row,) = data_of(root).rows
    assert (row.trace, row.scored_from, row.grid_unconfirmed) == (
        "castle_map.dd2vtt",
        "export",
        True,
    )
    assert re.fullmatch(r"pictures/castle_map-[0-9a-f]{12}\.webp", row.picture)
    assert (root / "results" / row.picture).is_file()
    assert "| unconfirmed |" in (root / "results" / f"{DAY}-first.md").read_text(encoding="utf-8")


def test_a_file_that_is_neither_is_skipped_and_named(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    record(root / "given" / "one.jsonl", "one")
    (root / "given" / "overlay.png").write_bytes(b"\x89PNG")
    (root / "given" / "README.md").write_text("# Traces\n", encoding="utf-8")
    _, lines, _ = score(capsys, root)
    assert lines[-1] == "given 1, scored 1, not scored 0, skipped 1"
    data = data_of(root)
    assert (data.skipped, data.counts.skipped) == (("overlay.png",), 1)
    assert "- `overlay.png`" in (root / "results" / f"{DAY}-first.md").read_text(encoding="utf-8")


def test_a_trace_id_cannot_put_its_picture_outside_the_pictures_folder(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    record(root / "given" / "one.jsonl", "../../out")
    assert score(capsys, root)[0] == 0
    (row,) = data_of(root).rows
    assert re.fullmatch(r"pictures/\.\._\.\._out-[0-9a-f]{12}\.webp", row.picture)
    assert (root / "results" / row.picture).parent == root / "results" / "pictures"


# --- Repeating a run (spec SC-007, FR-028a) ---------------------------------------------


def test_the_same_run_under_two_labels_gives_the_same_bytes_and_reuses_the_pictures(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    given = root / "given"
    record(given / "a.jsonl", "one")
    record(given / "b.jsonl", "haiku", image="map-1000x800.png")
    export(given / "x" / "castle_map.dd2vtt")
    results = root / "results"
    assert score(capsys, root, "first")[0] == 0
    pictures = tree(results / "pictures")
    times = {p: p.stat().st_mtime_ns for p in pictures}

    _, lines, _ = score(capsys, root, "second")
    assert lines[-4] == "pictures  drawn 0, already there 2"
    for ending in ("json", "md"):
        first = (results / f"{DAY}-first.{ending}").read_bytes()
        assert first == (results / f"{DAY}-second.{ending}").read_bytes()
    assert tree(results / "pictures") == pictures
    assert {p: p.stat().st_mtime_ns for p in pictures} == times


def test_a_changed_setting_gives_a_new_picture_beside_the_old_one(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    record(root / "given" / "a.jsonl", "one")
    score(capsys, root, "first")
    config = root / "lightmaps.toml"
    text = config.read_text(encoding="utf-8")
    assert "wall_distance_cells = 0.25" in text
    config.write_text(text.replace("wall_distance_cells = 0.25", "wall_distance_cells = 0.3"))
    _, lines, _ = score(capsys, root, "second")
    assert lines[-4] == "pictures  drawn 1, already there 0"
    assert len(list((root / "results" / "pictures").iterdir())) == 2
    assert data_of(root, "first").rows[0].picture != data_of(root, "second").rows[0].picture


# --- Refusals: nothing is written -------------------------------------------------------


@pytest.mark.parametrize("ending", ["md", "json"])
def test_a_name_that_exists_is_refused(
    root: Path, capsys: pytest.CaptureFixture[str], ending: str
) -> None:
    record(root / "given" / "one.jsonl", "one")
    taken = root / "results" / f"{DAY}-first.{ending}"
    taken.parent.mkdir()
    taken.write_text("kept", encoding="utf-8")
    before = tree(root)
    status, lines, err = score(capsys, root)
    assert status == 2
    assert f"{taken} exists" in err
    # Refused before any trace was scored, and nothing was written: no picture either.
    assert all(line.startswith("reference") for line in lines)
    assert tree(root) == before


def test_a_run_that_was_written_is_refused_the_second_time(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    record(root / "given" / "one.jsonl", "one")
    assert score(capsys, root)[0] == 0
    before = tree(root)
    status, _, err = score(capsys, root)
    assert status == 2
    assert "2026-12-14-first.md exists" in err and "2026-12-14-first.json exists" in err
    assert tree(root) == before


@pytest.mark.parametrize(
    ("arguments", "said"),
    [
        (["score", "{given}", "{given}/missing", "--label", "x"], "missing does not exist"),
        (["score", "{given}", "--label", "First"], "lower-case letters, digits and hyphens"),
        (["score", "--label", "x"], "PATH"),
        (["score", "{given}", "--label", "x", "--date", "14-12-2026"], "YYYY-MM-DD"),
        (["score", "{given}", "--label", "x", "--date", "2026-02-30"], "YYYY-MM-DD"),
    ],
)
def test_arguments_at_fault_are_refused_and_nothing_is_written(
    root: Path, capsys: pytest.CaptureFixture[str], arguments: list[str], said: str
) -> None:
    record(root / "given" / "one.jsonl", "one")
    before = tree(root)
    status = cli.main([a.format(given=root / "given") for a in arguments])
    assert status == 2
    assert said in capsys.readouterr().err
    assert tree(root) == before


def test_a_faulty_stage_list_is_refused_and_nothing_is_written(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    record(root / "given" / "one.jsonl", "one")
    (root / "traces").mkdir()
    (root / "traces" / "stages.toml").write_text('[[stage]]\nname = "a"\n', encoding="utf-8")
    before = tree(root)
    status, _, err = score(capsys, root)
    assert status == 2
    assert 'stage 1 ("a"): covers is missing' in err
    assert tree(root) == before


def test_a_name_that_appears_meanwhile_is_a_refusal_not_an_overwrite(
    root: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Files are created exclusively: the name is taken while the pictures are drawn.
    record(root / "given" / "one.jsonl", "one")
    taken = root / "results" / f"{DAY}-first.json"
    drawing = run.ensure

    def draws_and_another_run_takes_the_name(*arguments: Any) -> bool:
        taken.write_text("another run's", encoding="utf-8")
        return drawing(*arguments)

    monkeypatch.setattr(run, "ensure", draws_and_another_run_takes_the_name)
    status, _, err = score(capsys, root)
    assert status == 2
    assert f"{taken} exists" in err
    assert taken.read_text(encoding="utf-8") == "another run's"
    assert not (root / "results" / f"{DAY}-first.md").exists()


# --- The date ---------------------------------------------------------------------------


def test_without_a_date_the_run_is_named_by_today(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    record(root / "given" / "one.jsonl", "one")
    assert cli.main(["score", str(root / "given"), "--label", "try"]) == 0
    capsys.readouterr()
    today = datetime.date.today().isoformat()
    assert (root / "results" / f"{today}-try.json").is_file()
    assert (root / "results" / f"{today}-try.md").is_file()


def test_the_date_and_the_label_are_in_the_names_only(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    record(root / "given" / "one.jsonl", "one")
    cli.main(["score", str(root / "given"), "--label", "zebra", "--date", "2031-01-02"])
    capsys.readouterr()
    for ending in ("json", "md"):
        text = (root / "results" / f"2031-01-02-zebra.{ending}").read_text(encoding="utf-8")
        assert "zebra" not in text and "2031-01-02" not in text and str(root) not in text
