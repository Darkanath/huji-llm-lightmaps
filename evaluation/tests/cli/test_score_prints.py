"""`evaluate score`, as far as printing: steps 1, 2, 4 and 5 of the order of work of
specs/005-trace-evaluation/contracts/command.md, and its exit statuses. Nothing is written
yet; the run's files come with Phase 4.

The repository is the made-up one of tests/folders.py: a castle and a tavern of 4 by 3
cells. The castle's reference is 7 cells of wall (4 along the top, 3 down the side), one
door and one light source.
"""

from pathlib import Path
from typing import Any

import pytest

from evaluation import cli
from evaluation.config import CONFIG_VARIABLE
from tests.folders import (
    CASTLE_LIGHTS,
    CASTLE_PORTALS,
    OTHER_IMAGE,
    export,
    record,
    repository,
)
from tests.made_up import geometry

ALL = (
    "walls found 100.0% right 100.0% combined 100.0% off 0.00"
    " | portals found 100.0% right 100.0% combined 100.0% (0 missing, 0 extra, 0 blocked)"
    " | lights found 100.0% right 100.0% combined 100.0% (0 missing, 0 extra)"
)
"""The scores of a trace that has everything the castle's reference has."""


@pytest.fixture
def given(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The made-up repository, with its configuration named; the folder the traces go in."""
    monkeypatch.setenv(CONFIG_VARIABLE, str(repository(tmp_path)))
    return tmp_path / "given"


def run(capsys: pytest.CaptureFixture[str], *arguments: object) -> tuple[int, list[str], str]:
    """The exit status, the printed lines and what was said in refusal."""
    status = cli.main([str(a) for a in arguments])
    captured = capsys.readouterr()
    return status, captured.out.splitlines(), captured.err


# --- What is printed --------------------------------------------------------------------


def test_each_reference_and_each_trace_is_printed(
    given: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    record(given / "one.jsonl", "one")
    status, lines, err = run(capsys, "score", given, "--label", "x")
    assert (status, err) == (0, "")
    assert lines == [
        "reference  castle  castle.dd2vtt  polylines 2  pieces 2  wall length 7.00"
        "  portals 1  light sources 1",
        "reference  tavern  tavern.dd2vtt  polylines 1  pieces 1  wall length 3.00"
        "  portals 0  light sources 0",
        f"castle  one  {ALL}",
    ]


def test_scores_are_rounded_and_what_is_not_a_number_is_said_in_words(
    given: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # The trace is the top wall only, moved up by 0.125, from (0, 0.125) to (4, 0.125).
    #   found: all 4 cells of the top wall, each 0.125 under the trace. Of the side wall,
    #     from (4, 0) down to (4, 3), the points within 0.25 of the trace's end (4, 0.125):
    #     y up to 0.375. 4.375 of 7 = 62.5%.
    #   right: every traced point is 0.125 from the top wall: 100%.
    #   combined: 2 x 0.625 x 1 / 1.625 = 76.9%.
    #   off: 0.125 along the top's 4 cells, 0.5 in all; down the side |y - 0.125| over
    #     [0, 0.375], 0.125^2 / 2 + 0.25^2 / 2 = 0.039. 0.539 / 4.375 = 0.123, printed 0.12.
    # No portal and no light source is traced: nothing placed, the combined figure 0.
    items = geometry(walls=[((0, 0.125), (4, 0.125))])
    record(given / "one.jsonl", "one", items=items)
    _, lines, _ = run(capsys, "score", given, "--label", "x")
    assert lines[2] == (
        "castle  one  walls found 62.5% right 100.0% combined 76.9% off 0.12"
        " | portals found 0.0% right nothing placed combined 0.0% (1 missing, 0 extra, 0 blocked)"
        " | lights found 0.0% right nothing placed combined 0.0% (1 missing, 0 extra)"
    )


def test_nothing_to_find_and_a_blank(given: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # The tavern's reference has a wall and nothing else; the trace has nothing at all.
    record(given / "one.jsonl", "one", items=geometry(), image="tavern_map_grid.png")
    _, lines, _ = run(capsys, "score", given, "--label", "x")
    assert lines[2] == (
        "tavern  one  walls found 0.0% right nothing placed combined 0.0% off -"
        " | portals found nothing to find right nothing placed combined - "
        "(0 missing, 0 extra, 0 blocked)"
        " | lights found nothing to find right nothing placed combined - (0 missing, 0 extra)"
    )


def test_a_long_trace_id_is_shortened_and_a_file_name_is_not(
    given: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    record(given / "a" / "run.jsonl", "2e57ad68c01147cfb5c6b79c567c1ae5")
    export(given / "b" / "castle_map.dd2vtt")
    _, lines, _ = run(capsys, "score", given, "--label", "x")
    assert lines[2:] == [f"castle  2e57ad68…  {ALL}", f"castle  castle_map.dd2vtt  {ALL}"]


def test_a_trace_not_scored_is_printed_with_its_reason(
    given: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    record(given / "a.jsonl", "haiku", image="map-1000x800.png")
    record(given / "b.jsonl", "cancelled", items=None)
    status, lines, _ = run(capsys, "score", given, "--label", "x")
    assert status == 0
    assert lines[2:] == [
        "-  haiku  not scored: no reference"
        " (the map image 'map-1000x800' is of no map of the configuration)",
        "-  cancelled  not scored: not scorable from the record (the record has no summary line)",
    ]


# --- A record and its export (acceptance scenario 1.6) ----------------------------------


def test_a_record_and_its_export_that_agree(
    given: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    record(given / "run.jsonl", "one")
    export(given / "castle_map.dd2vtt")
    _, lines, _ = run(capsys, "score", given, "--label", "x")
    assert lines[2:] == [f"castle  one  {ALL} | export agrees"]


@pytest.mark.parametrize(
    ("name", "changed"),
    [
        # The top wall moved by 1e-6: walls off is then 4e-6 / 7, more than the 1e-9 allowed.
        ("castle_map.dd2vtt", {"walls": [[(0, 1e-6), (4, 1e-6)], [(4, 0), (4, 3)]]}),
        # One light source more; one portal more; no walls.
        ("castle_map.dd2vtt", {"lights": [*CASTLE_LIGHTS, (0.5, 0.5)]}),
        ("castle_map.dd2vtt", {"portals": [*CASTLE_PORTALS, ((3, 3), (4, 3))]}),
        ("castle_map.dd2vtt", {"walls": []}),
        # Another grid: its coordinates are in other cells.
        ("castle_map.dd2vtt", {"columns": 5}),
        # An export of another map, and of no map.
        ("tavern_map_grid.dd2vtt", {"image": OTHER_IMAGE}),
        ("somewhere.dd2vtt", {"image": OTHER_IMAGE}),
    ],
)
def test_a_record_and_its_export_that_disagree(
    given: Path, capsys: pytest.CaptureFixture[str], name: str, changed: dict[str, Any]
) -> None:
    record(given / "run.jsonl", "one")
    export(given / name, **changed)
    _, lines, _ = run(capsys, "score", given, "--label", "x")
    # The record's scores are the ones reported.
    assert lines[2:] == [f"castle  one  {ALL} | export disagrees"]


def test_it_is_the_scores_that_are_compared_not_the_coordinates(
    given: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Spec FR-027: the scores must agree. A matched light source moved by 0.1 is still
    # matched, and no number of the score holds its position.
    record(given / "run.jsonl", "one")
    export(given / "castle_map.dd2vtt", lights=[(2.5, 1.6)])
    _, lines, _ = run(capsys, "score", given, "--label", "x")
    assert lines[2].endswith(" | export agrees")


def test_a_difference_within_the_tolerance_agrees(
    given: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # same_score_tolerance is 1e-9. The top wall moved by 1e-12 changes walls off by
    # 4e-12 / 7 and no other number by more.
    record(given / "run.jsonl", "one")
    export(given / "castle_map.dd2vtt", walls=[[(0, 1e-12), (4, 1e-12)], [(4, 0), (4, 3)]])
    _, lines, _ = run(capsys, "score", given, "--label", "x")
    assert lines[2].endswith(" | export agrees")


def test_a_trace_scored_from_its_export_says_so(
    given: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # The record was cancelled before its summary; the export beside it holds the items.
    record(given / "run.jsonl", "2e57ad68c01147cfb5c6b79c567c1ae5", items=None)
    export(given / "castle_map.dd2vtt")
    status, lines, _ = run(capsys, "score", given, "--label", "x")
    assert status == 0
    assert lines[2:] == [
        f"castle  2e57ad68…  {ALL} | scored from the export: not scorable from the record"
    ]


# --- Exit statuses ----------------------------------------------------------------------


def refused(capsys: pytest.CaptureFixture[str], *arguments: object) -> str:
    status, _, err = run(capsys, *arguments)
    assert status == 2
    return err


def test_nothing_is_written(given: Path, capsys: pytest.CaptureFixture[str]) -> None:
    record(given / "one.jsonl", "one")
    before = sorted(p for p in given.parent.rglob("*"))
    run(capsys, "score", given, "--label", "x")
    assert sorted(p for p in given.parent.rglob("*")) == before


def test_a_setting_at_fault_is_refused(
    given: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    given.mkdir()
    monkeypatch.delenv(CONFIG_VARIABLE)
    assert "$LIGHTMAPS_CONFIG is not set" in refused(capsys, "score", given, "--label", "x")


def test_a_reference_at_fault_is_refused_before_any_trace(
    given: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    record(given / "one.jsonl", "one")
    (given.parent / "references" / "tavern.dd2vtt").write_text("{", encoding="utf-8")
    status, lines, err = run(capsys, "score", given, "--label", "x")
    assert (status, lines) == (2, [])
    assert "tavern.dd2vtt: not JSON" in err


@pytest.mark.parametrize("label", ["First", "a_b", "a b", "", "x" * 41])
def test_a_bad_label_is_refused(
    given: Path, capsys: pytest.CaptureFixture[str], label: str
) -> None:
    given.mkdir()
    err = refused(capsys, "score", given, "--label", label)
    assert "lower-case letters, digits and hyphens, at most 40 characters" in err


def test_a_label_of_forty_characters_is_taken(
    given: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    given.mkdir()
    assert run(capsys, "score", given, "--label", "a-1" + "x" * 37)[0] == 0


def test_the_label_and_a_path_are_required(given: Path, capsys: pytest.CaptureFixture[str]) -> None:
    given.mkdir()
    assert "--label" in refused(capsys, "score", given)
    assert "PATH" in refused(capsys, "score", "--label", "x")


def test_a_path_that_does_not_exist_is_refused(
    given: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    record(given / "one.jsonl", "one")
    status, lines, err = run(capsys, "score", given, given / "missing", "--label", "x")
    assert status == 2
    assert f"{given / 'missing'} does not exist" in err
    # Refused before any trace is scored.
    assert all(line.startswith("reference") for line in lines)


def test_anything_unforeseen_is_status_1(
    given: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fails(*_: object) -> None:
        raise RuntimeError("the unforeseen")

    given.mkdir()
    monkeypatch.setattr(cli, "score_run", fails)
    status, _, err = run(capsys, "score", given, "--label", "x")
    assert status == 1
    assert "the unforeseen" in err


def test_a_record_without_a_trace_id_is_named_by_its_file_whole(
    given: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Its first line is a trace line with no trace id, so the record cannot be read and
    # the trace is known by the record's file name, which is not shortened as an id is.
    path = record(given / "a-long-file-name.jsonl", "one")
    path.write_text(path.read_text().replace('"trace_id": "one", ', "", 1), encoding="utf-8")
    export(given / "castle_map.dd2vtt")
    _, lines, _ = run(capsys, "score", given, "--label", "x")
    assert lines[2:] == [
        f"castle  a-long-file-name.jsonl  {ALL} | scored from the export: cannot be read"
    ]
