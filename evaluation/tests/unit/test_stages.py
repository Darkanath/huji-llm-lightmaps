"""The stage list (contracts/stage-list.md; data-model.md section 4; research R9)."""

from pathlib import Path

import pytest

from evaluation.stages import Stage, StageFault, StageList, read_stages, who

LIST = """
[[stage]]
name = "team, before the prompt fixes"
covers = "None of changes 1 to 23."
traced_by = "team"
segmented = false

[[stage.trace]]
id = "edcd"
name = "tavern-1"

[[stage.trace]]
id = "1916"

[[stage]]
name = "team, tiles"
covers = "Changes 1 to 16, segmented."

[[stage.trace]]
id = "3a05"
name = "mine-seg-1"
uncertain = "It may have run with changes 17 to 20."

[[stage]]
name = "a stage with no trace"
covers = "Nothing yet."
"""


def written(folder: Path, text: str) -> Path:
    path = folder / "stages.toml"
    path.write_text(text, encoding="utf-8")
    return path


def fault(folder: Path, text: str) -> str:
    path = written(folder, text)
    with pytest.raises(StageFault) as refused:
        read_stages(path)
    assert str(path) in str(refused.value)
    return str(refused.value)


# --- The shape --------------------------------------------------------------------------


def test_the_list_is_read(tmp_path: Path) -> None:
    stages = read_stages(written(tmp_path, LIST)).stages
    assert [s.name for s in stages] == [
        "team, before the prompt fixes",
        "team, tiles",
        "a stage with no trace",
    ]
    first, second, third = stages
    assert (first.covers, first.traced_by, first.segmented) == (
        "None of changes 1 to 23.",
        "team",
        False,
    )
    assert [(t.id, t.name, t.uncertain) for t in first.traces] == [
        ("edcd", "tavern-1", None),
        ("1916", None, None),
    ]
    assert (second.traced_by, second.segmented) == (None, None)
    assert second.traces[0].uncertain == "It may have run with changes 17 to 20."
    assert third.traces == ()


def test_a_single_agent_stage(tmp_path: Path) -> None:
    text = '[[stage]]\nname = "a"\ncovers = "b"\ntraced_by = "single agent"\n'
    assert read_stages(written(tmp_path, text)).stages[0].traced_by == "single"


def test_a_record_is_placed_by_its_trace_id(tmp_path: Path) -> None:
    stages = read_stages(written(tmp_path, LIST))
    placed = stages.place("3a05")
    assert placed is not None
    assert (placed.stage.name, placed.trace.name) == ("team, tiles", "mine-seg-1")
    # A record on no list is "stage not given"; a listed id no record has is no fault.
    assert stages.place("made later") is None


def test_a_missing_file_is_an_empty_list(tmp_path: Path) -> None:
    assert read_stages(tmp_path / "stages.toml") == StageList(())
    assert read_stages(written(tmp_path, "")) == StageList(())


# --- Faults: the command stops, naming the file and what is wrong -----------------------


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("[[stage", "is not valid TOML"),
        ('other = 1\n[[stage]]\nname = "a"\ncovers = "b"\n', "other is unknown"),
        ('[[stage]]\nname = "a"\ncovers = "b"\nwhen = 1\n', 'stage 1 ("a"): when is unknown'),
        ('[[stage]]\ncovers = "b"\n', "stage 1: name is missing"),
        ('[[stage]]\nname = "a"\n', 'stage 1 ("a"): covers is missing'),
        ('[[stage]]\nname = "a"\ncovers = ""\n', 'stage 1 ("a"): covers must not be empty'),
        (
            '[[stage]]\nname = "a"\ncovers = "b"\ntraced_by = "pair"\n',
            "stage 1 (\"a\"): traced_by must be 'single agent' or 'team', got 'pair'",
        ),
        (
            '[[stage]]\nname = "a"\ncovers = "b"\nsegmented = "no"\n',
            "stage 1 (\"a\"): segmented must be a valid boolean, got 'no'",
        ),
        (
            '[[stage]]\nname = "a"\ncovers = "b"\n[[stage.trace]]\nname = "x"\n',
            'stage 1 ("a"): trace 1: id is missing',
        ),
        (
            # Who traced is said on the stage, never on a trace.
            '[[stage]]\nname = "a"\ncovers = "b"\n[[stage.trace]]\nid = "1"\nsegmented = true\n',
            'stage 1 ("a"): trace 1: segmented is unknown',
        ),
        (
            '[[stage]]\nname = "a"\ncovers = "b"\n[[stage]]\nname = "a"\ncovers = "c"\n',
            'the stage name "a" is used by stage 1 and stage 2',
        ),
        (
            '[[stage]]\nname = "a"\ncovers = "b"\n[[stage.trace]]\nid = "1"\n'
            '[[stage]]\nname = "c"\ncovers = "d"\n[[stage.trace]]\nid = "1"\n',
            'the trace id "1" is listed under "a" and under "c"',
        ),
    ],
)
def test_a_faulty_file_is_refused(tmp_path: Path, text: str, said: str) -> None:
    assert said in fault(tmp_path, text)


def test_every_fault_is_said_at_once(tmp_path: Path) -> None:
    said = fault(tmp_path, '[[stage]]\nname = "a"\n[[stage]]\ncovers = "b"\n')
    assert "covers is missing" in said and "name is missing" in said


def test_a_file_that_cannot_be_read_is_refused(tmp_path: Path) -> None:
    (tmp_path / "stages.toml").mkdir()
    with pytest.raises(StageFault, match="cannot be read"):
        read_stages(tmp_path / "stages.toml")


# --- Who traced, where the record is silent (research R9) -------------------------------

TEAM = Stage("s", "c", "team", True, ())
SILENT = Stage("s", "c", None, None, ())


def test_the_records_own_fields_win() -> None:
    assert who("single", False, TEAM) == ("single", False)
    assert who("team", False, Stage("s", "c", "single", True, ())) == ("team", False)


def test_the_stage_says_where_the_record_is_silent() -> None:
    assert who(None, None, TEAM) == ("team", True)
    # A record of the team that does not say whether the map was cut.
    assert who("team", None, TEAM) == ("team", True)


def test_where_neither_says_it_is_the_single_agent_unsegmented() -> None:
    assert who(None, None, SILENT) == ("single", False)
    assert who(None, None, None) == ("single", False)
