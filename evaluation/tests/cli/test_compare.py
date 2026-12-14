"""`evaluate compare` (specs/005-trace-evaluation/contracts/command.md): the arguments, what
is printed and in which order, the refusals and their exit status.

The data files are the made-up ones of tests/unit/test_compare.py, written into the results
folder of the made-up repository of tests/folders.py. The comparison itself is tested there;
here the command's own work is: the lookup of a name, the refusals, and that nothing but the
two data files is opened.
"""

import shutil
from pathlib import Path

import pytest

from evaluation import cli
from evaluation.config import CONFIG_VARIABLE
from evaluation.datafile import DataFile, dumps
from tests.folders import repository
from tests.unit.test_compare import made_file, made_row


@pytest.fixture
def results(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The results folder of the made-up repository, with its configuration named."""
    monkeypatch.setenv(CONFIG_VARIABLE, str(repository(tmp_path)))
    (tmp_path / "results").mkdir()
    return tmp_path / "results"


def put(folder: Path, name: str, data: DataFile) -> Path:
    path = folder / name
    path.write_text(dumps(data), encoding="utf-8")
    return path


def run(capsys: pytest.CaptureFixture[str], *arguments: object) -> tuple[int, list[str], str]:
    """The exit status, the printed lines and what was said in refusal."""
    status = cli.main(["compare", *[str(a) for a in arguments]])
    captured = capsys.readouterr()
    return status, captured.out.splitlines(), captured.err


FIRST = made_file(made_row("one", walls={"found": 0.25}), made_row("two"))
SECOND = made_file(made_row("three", walls={"found": 0.75}))


# --- What is printed ---------------------------------------------------------------------


def test_two_files_by_name_are_printed_in_order(
    results: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    put(results, "2026-12-14-a.json", FIRST)
    put(results, "2026-12-14-b.json", SECOND)
    # A name looked up in the results folder, with and without its extension.
    status, lines, err = run(capsys, "2026-12-14-a", "2026-12-14-b.json")
    assert (status, err) == (0, "")
    assert lines[0] == f"first   {results / '2026-12-14-a.json'}  2 rows"
    assert lines[1] == f"second  {results / '2026-12-14-b.json'}  1 row"
    order = [
        next(i for i, line in enumerate(lines) if line.startswith(start))
        for start in ("The two files", "castle: first 2 rows, second 1 row", "Only in the first")
    ]
    assert order == sorted(order)
    # First side: the mean of 25.0% and 50.0%, 37.5%; second: 75.0%.
    assert any(line.startswith("Walls found") and "+37.5 pts" in line for line in lines)


def test_a_path_is_used_as_it_is_and_the_two_may_be_the_same_file(
    results: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    both = put(tmp_path, "both.json", FIRST)
    status, lines, _ = run(capsys, both, both, "--first-trace", "one", "--second-trace", "two")
    assert status == 0
    assert lines[0] == f"first   {both}  1 row (trace one)"
    assert lines[1] == f"second  {both}  1 row (trace two)"
    assert any(line.startswith("Light sources missing in the first only") for line in lines)


def test_a_path_needs_no_configuration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv(CONFIG_VARIABLE, raising=False)
    one, two = put(tmp_path, "a.json", FIRST), put(tmp_path, "b.json", SECOND)
    assert run(capsys, one, two)[0] == 0


def test_no_record_export_or_reference_is_opened(
    results: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    put(results, "a.json", FIRST)
    put(results, "b.json", SECOND)
    shutil.rmtree(tmp_path / "references")
    assert not (tmp_path / "references").exists()
    status, lines, err = run(capsys, "a", "b")
    assert (status, err) == (0, "")
    assert lines


# --- Refusals: status 2, a message that names what, nothing printed on the standard output


def refused(capsys: pytest.CaptureFixture[str], *arguments: object) -> str:
    status, lines, err = run(capsys, *arguments)
    assert (status, lines) == (2, [])
    assert err.startswith("evaluate: refused\n")
    return err


def test_a_file_not_found_is_refused_naming_it(
    results: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    put(results, "a.json", FIRST)
    err = refused(capsys, "a", "2026-12-14-gone")
    assert "2026-12-14-gone" in err
    assert str(results) in err


def test_a_name_with_no_configuration_to_find_it_in_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv(CONFIG_VARIABLE, raising=False)
    one = put(tmp_path, "a.json", FIRST)
    assert CONFIG_VARIABLE in refused(capsys, one, "b")


@pytest.mark.parametrize("text", ["", "not json", "[]", '{"data_version": "1.2.0"}'])
def test_a_file_that_is_not_a_data_file_is_refused_naming_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str
) -> None:
    good = put(tmp_path, "good.json", FIRST)
    bad = tmp_path / "bad.json"
    bad.write_text(text, encoding="utf-8")
    err = refused(capsys, good, bad)
    assert f"{bad}: not a data file" in err


def test_a_folder_is_not_a_data_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good = put(tmp_path, "good.json", FIRST)
    (tmp_path / "folder").mkdir()
    assert "folder" in refused(capsys, good, tmp_path / "folder")


def test_data_files_of_different_major_versions_are_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    one = put(tmp_path, "a.json", FIRST)
    two = put(tmp_path, "b.json", made_file(made_row("x"), version="2.0.0"))
    err = refused(capsys, one, two)
    assert "1.2.0" in err
    assert "2.0.0" in err


def test_a_trace_naming_no_row_or_several_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    both = put(tmp_path, "both.json", made_file(made_row("8ee54"), made_row("8ee5f")))
    assert "'zzz' names no row" in refused(capsys, both, both, "--first-trace", "zzz")
    assert "'8ee5' names 2 rows" in refused(capsys, both, both, "--second-trace", "8ee5")


def test_two_single_traces_of_different_maps_are_refused_naming_both(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    one = put(tmp_path, "a.json", made_file(made_row("one", "castle")))
    two = put(tmp_path, "b.json", made_file(made_row("two", "tavern")))
    err = refused(capsys, one, two, "--first-trace", "one", "--second-trace", "two")
    assert "castle" in err
    assert "tavern" in err


def test_the_arguments_are_checked(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["compare", "only-one"]) == 2
    capsys.readouterr()
