"""The report (plan.md, "The report"; data-model.md sections 8 and 10; spec FR-029, FR-030,
FR-032a, FR-033).

The report is made from a run's data file and nothing else. The castle's reference is 7
cells of wall (4 along the top, 3 down the side), one door and one light source.
"""

import re
from pathlib import Path

from evaluation.report import mean, render
from evaluation.stages import ListedTrace, Stage, StageList
from tests.folders import CASTLE_ITEMS, TAVERN_IMAGE, export, record
from tests.made_up import geometry, team_1_1_0_segmented, write_record
from tests.unit.test_datafile import NO_STAGES, a_folder, made

TOP_ONLY = geometry(walls=[((0, 0), (4, 0))])
"""The top wall and nothing else.
  walls found: the top's 4 cells, and of the side the 0.25 within the distance of the
    trace's end: 4.25 of 7 = 60.7%. right: 100%. combined: 2 x 0.6071 / 1.6071 = 75.6%.
  walls off: 0 along the top; down the side the distance is y over [0, 0.25], 0.03125 in
    all; over 4.25 that is 0.007, shown as 0.01.
  portals and light sources: found 0%, nothing placed, combined 0%."""


def lines(text: str, heading: str) -> list[str]:
    """The lines of the part under `heading`, to the next heading of its level or above."""
    all_lines = text.splitlines()
    start = all_lines.index(heading)
    level = len(heading) - len(heading.lstrip("#"))
    end = next(
        (
            i
            for i in range(start + 1, len(all_lines))
            if all_lines[i].startswith("#") and len(all_lines[i].split(" ")[0]) <= level
        ),
        len(all_lines),
    )
    return [line for line in all_lines[start + 1 : end] if line]


def cells(line: str) -> list[str]:
    """The cells of a table's line; a bar written `\\|` is text, not the end of a cell."""
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", line.strip("|"))]


def table(text: str, heading: str) -> list[dict[str, str]]:
    """The first table under `heading`, each row by its column's name."""
    rows = [cells(line) for line in lines(text, heading) if line.startswith("|")]
    return [dict(zip(rows[0], row, strict=True)) for row in rows[2:]]


# --- The parts --------------------------------------------------------------------------


def test_the_five_parts_come_in_order(tmp_path: Path) -> None:
    a_folder(tmp_path)
    text = render(made(tmp_path))
    assert [line for line in text.splitlines() if line.startswith(("# ", "## "))] == [
        "# Trace evaluation",
        "## What this rests on",
        "## The table",
        "## The summary",
        "## Each trace",
        "## Skipped files",
    ]
    assert text.endswith("\n") and not text.endswith("\n\n")


def test_what_it_rests_on(tmp_path: Path) -> None:
    a_folder(tmp_path)
    data = made(tmp_path)
    text = render(data)
    castle = table(text, "### References")[0]
    assert castle == {
        "Map": "castle",
        "File": "castle.dd2vtt",
        "Grid": "4 by 3 cells of 10 px",
        "Polylines": "2",
        "Pieces": "2",
        "Wall length": "7.00",
        "Portals": "1",
        "Light sources": "1",
        "SHA-256": f"`{data.references[0].sha256}`",
    }
    # Every setting, as it was written, not rounded.
    assert lines(text, "### Settings")[2:] == [
        "| `wall_distance_cells` | 0.25 |",
        "| `portal_distance_cells` | 0.25 |",
        "| `portal_length_tolerance` | 0.25 |",
        "| `light_distance_cells` | 1.0 |",
        "| `blocked_share` | 0.5 |",
        "| `walls_off_step_cells` | 0.01 |",
        "| `overlap_tolerance_cells` | 1e-09 |",
        "| `same_score_tolerance` | 1e-09 |",
        f"| picture settings, SHA-256 | `{'f' * 64}` |",
    ]
    assert table(text, "### Traces")[0] == {
        "Given": "5",
        "Scored": "4",
        "Not scored": "1",
        "Skipped files": "1",
        "Stage not given": "4",
        "With a record and an export": "0",
        "Of those, disagreeing": "0",
    }
    assert table(text, "### Not scored") == [
        {
            "Trace": "`h`",
            "File": "h.jsonl",
            "Reason": "no reference",
            "Detail": "the map image 'map-1000x800' is of no map of the configuration",
        }
    ]


def test_when_every_trace_was_scored_it_says_so(tmp_path: Path) -> None:
    record(tmp_path / "given" / "one.jsonl", "one")
    assert lines(render(made(tmp_path)), "### Not scored") == ["Every trace given was scored."]


# --- The table --------------------------------------------------------------------------


def test_a_row_of_the_table(tmp_path: Path) -> None:
    record(tmp_path / "given" / "one.jsonl", "one", items=TOP_ONLY)
    listed = ListedTrace("one", "castle-1", "It may be later.")
    stages = StageList((Stage("before | the fixes", "c", "team", False, (listed,)),))
    (row,) = table(render(made(tmp_path, stages)), "## The table")
    assert list(row.values()) == [
        "castle",
        "`one`",
        "castle-1",
        "team",
        # A bar in a stage's name does not break the table.
        "before \\| the fixes (uncertain: It may be later.)",
        "no",
        "not given",
        "Sonnet, high",
        "completed",
        "not known",
        "60.7%",
        "100.0%",
        "75.6%",
        "0.01",
        "0.0%",
        "nothing placed",
        "0.0%",
        # Portal length missing and extra, in cells: the door of 1 cell; nothing traced.
        "1.00",
        "0.00",
        "0",
        "0.0%",
        "nothing placed",
        "0.0%",
        "1",
        "0",
        "124 s",
        "0.381 USD",
        "record",
    ]


def test_the_tables_columns(tmp_path: Path) -> None:
    record(tmp_path / "given" / "one.jsonl", "one")
    (row,) = table(render(made(tmp_path)), "## The table")
    assert list(row) == [
        "Map",
        "Trace",
        "Name",
        "Who traced",
        "Stage",
        "Segmented",
        "Tiles",
        "Model",
        "Ending",
        "Grid",
        "Walls found",
        "Walls right",
        "Walls combined",
        "Walls off",
        "Portals found",
        "Portals right",
        "Portals combined",
        "Portal length missing",
        "Portal length extra",
        "Portals blocked",
        "Lights found",
        "Lights right",
        "Lights combined",
        "Lights missing",
        "Lights extra",
        "Time",
        "Cost",
        "Scored from",
    ]
    assert (row["Name"], row["Stage"], row["Who traced"]) == (
        "not named",
        "stage not given",
        "single agent",
    )


def test_the_team_its_tiles_and_a_tile_that_failed(tmp_path: Path) -> None:
    (tmp_path / "given").mkdir()
    write_record(tmp_path / "given" / "team.jsonl", team_1_1_0_segmented())
    (row,) = table(render(made(tmp_path)), "## The table")
    assert (row["Who traced"], row["Segmented"], row["Tiles"]) == ("team", "yes", "2")
    assert row["Model"] == (
        "orchestrator, reviewer: Opus, medium; walls, portals, lights: Sonnet, high"
    )
    assert row["Ending"] == "completed, failed tiles 2"
    assert row["Cost"] == "2.459 USD"


def test_every_null_is_said_in_words(tmp_path: Path) -> None:
    # An export alone knows nothing of a record. The tavern's reference has a wall and
    # nothing else, and this export has nothing at all.
    export(
        tmp_path / "given" / "tavern_map_grid.dd2vtt",
        walls=[],
        portals=[],
        lights=[],
        image=TAVERN_IMAGE,
        confirmed=False,
    )
    (row,) = table(render(made(tmp_path)), "## The table")
    assert row == {
        "Map": "tavern",
        "Trace": "`tavern_map_grid.dd2vtt`",
        "Name": "not named",
        "Who traced": "not known",
        "Stage": "stage not given",
        "Segmented": "not known",
        "Tiles": "not given",
        "Model": "not known",
        "Ending": "not known",
        "Grid": "unconfirmed",
        "Walls found": "0.0%",
        "Walls right": "nothing placed",
        "Walls combined": "0.0%",
        "Walls off": "nothing found",
        "Portals found": "nothing to find",
        "Portals right": "nothing placed",
        "Portals combined": "no figure",
        "Portal length missing": "0.00",
        "Portal length extra": "0.00",
        "Portals blocked": "0",
        "Lights found": "nothing to find",
        "Lights right": "nothing placed",
        "Lights combined": "no figure",
        "Lights missing": "0",
        "Lights extra": "0",
        "Time": "not known",
        "Cost": "not known",
        "Scored from": "export",
    }


def test_where_a_trace_was_scored_from(tmp_path: Path) -> None:
    given = tmp_path / "given"
    record(given / "a" / "run.jsonl", "a")
    export(given / "a" / "castle_map.dd2vtt", confirmed=True)
    record(given / "b" / "run.jsonl", "b", items=None)
    export(given / "b" / "castle_map.dd2vtt")
    data = made(tmp_path)
    agreeing = data.rows[0].model_copy(update={"export_agrees": True})
    differing = data.rows[0].model_copy(update={"export_agrees": False, "trace": "c"})
    rows = table(
        render(data.model_copy(update={"rows": (agreeing, differing, data.rows[1])})),
        "## The table",
    )
    assert [(row["Scored from"], row["Grid"]) for row in rows] == [
        ("record; the export agrees", "confirmed"),
        ("record; the export disagrees", "confirmed"),
        ("export (the record: not scorable from the record)", "not known"),
    ]


# --- The summary ------------------------------------------------------------------------

SUMMARY_COLUMNS = [
    "Map",
    "Stage",
    "Way",
    "Model",
    "Traces",
    "Walls found",
    "Walls right",
    "Walls combined",
    "Walls off",
    "Portals found",
    "Portals right",
    "Portals combined",
    "Portals blocked",
    "Lights found",
    "Lights right",
    "Lights combined",
    "Time",
    "Cost",
]


def test_the_summary_groups_and_each_maps_totals(tmp_path: Path) -> None:
    given = tmp_path / "given"
    # Castle, the single agent at high effort: one trace that has everything, one with the
    # top wall only. At low effort: one that has everything. An export alone. One tavern.
    record(given / "a.jsonl", "a")
    record(given / "b.jsonl", "b", items=TOP_ONLY)
    record(given / "c.jsonl", "c", effort="low")
    export(given / "x" / "castle_map.dd2vtt")
    record(given / "t.jsonl", "t", image="tavern_map_grid.png", items=geometry())
    rows = table(render(made(tmp_path)), "## The summary")
    assert list(rows[0]) == SUMMARY_COLUMNS
    assert [list(row.values())[:5] for row in rows] == [
        ["castle", "stage not given", "single agent", "Sonnet, high", "2"],
        ["castle", "stage not given", "single agent", "Sonnet, low", "1"],
        ["castle", "stage not given", "not known", "not known", "1"],
        ["castle", "**all stages**", "single agent", "**all models**", "3"],
        ["castle", "**all stages**", "not known", "**all models**", "1"],
        ["tavern", "stage not given", "single agent", "Sonnet, high", "1"],
        ["tavern", "**all stages**", "single agent", "**all models**", "1"],
    ]
    # The group of two: the means of (100%, 60.7%), (100%, 100%), (100%, 75.6%), (0, 0.007).
    # Portals and light sources: found (100%, 0%); right is a number for one of the two;
    # combined (100%, 0%). Time 123.5 s and cost 0.380564 for both.
    assert list(rows[0].values())[5:] == [
        "80.4%",
        "100.0%",
        "87.8%",
        "0.00",
        "50.0%",
        "100.0% (1)",
        "50.0%",
        "0.00",
        "50.0%",
        "100.0% (1)",
        "50.0%",
        "124 s",
        "0.381 USD",
    ]
    # The total is the mean over its three rows, not of its two groups' means:
    # (1 + 4.25/7 + 1) / 3 = 86.9%, where the mean of 80.4% and 100% would be 90.2%.
    total = rows[3]
    assert (total["Walls found"], total["Portals right"]) == ("86.9%", "100.0% (2)")
    # Where no row has a number there is no figure: an export has no time and no cost, and
    # the tavern has no portal to find.
    assert (rows[2]["Time"], rows[2]["Cost"]) == ("no figure", "no figure")
    assert (rows[5]["Portals found"], rows[5]["Walls off"]) == ("no figure", "no figure")


def test_the_summary_follows_the_stages_as_they_happened(tmp_path: Path) -> None:
    given = tmp_path / "given"
    record(given / "a.jsonl", "a")
    record(given / "b.jsonl", "b")
    stages = StageList(
        (
            Stage("second", "c", None, None, (ListedTrace("a", None, None),)),
            Stage("first", "c", "team", True, (ListedTrace("b", None, None),)),
        )
    )
    rows = table(render(made(tmp_path, stages)), "## The summary")
    # Rows are by map and start time, then trace id: "a" before "b"; the totals by way.
    assert [(row["Stage"], row["Way"]) for row in rows] == [
        ("second", "single agent"),
        ("first", "team, segmented"),
        ("**all stages**", "single agent"),
        ("**all stages**", "team, segmented"),
    ]


def test_the_mean_is_over_the_numbers_and_says_how_many() -> None:
    assert mean([1.0, None, 0.5]) == (0.75, 2)
    assert mean([None, None]) == (None, 0)
    assert mean([]) == (None, 0)


# --- Each trace, and the skipped --------------------------------------------------------


def test_each_trace_has_its_picture_and_its_items_with_positions(tmp_path: Path) -> None:
    # The trace walls the door over, puts a door where there is none and a light source far
    # from the reference's.
    items = geometry(
        walls=[((0, 0), (4, 0)), ((4, 0), (4, 3)), ((1, 3), (2, 3))],
        portals=[((3, 1.125), (3, 2))],
        lights=[(0.5, 0.5)],
    )
    record(tmp_path / "given" / "one.jsonl", "one", items=items)
    stages = StageList((Stage("s", "c", None, None, (ListedTrace("one", "castle-1", None),)),))
    assert lines(render(made(tmp_path, stages)), "### castle: `one` (castle-1)") == [
        "![castle, `one`: the reference and the trace over the map]"
        "(pictures/one-0123456789ab.webp)",
        "- Portal length missing: (1.00, 3.00) to (2.00, 3.00), 1.00 cells",
        "- Portal length extra: `p1` (3.00, 1.12) to (3.00, 2.00), 0.88 cells",
        "- Portals blocked: (1.00, 3.00) to (2.00, 3.00), 100.0% covered",
        "- Light sources missing: (2.50, 1.50)",
        "- Light sources extra: `l1` (0.50, 0.50)",
    ]


def test_a_trace_with_nothing_wrong_and_a_picture_whose_name_has_a_space(tmp_path: Path) -> None:
    export(tmp_path / "given" / "castle_map.dd2vtt")
    data = made(tmp_path)
    row = data.rows[0].model_copy(update={"picture": "pictures/castle map-0123456789ab.webp"})
    text = render(data.model_copy(update={"rows": (row,)}))
    assert lines(text, "### castle: `castle_map.dd2vtt`") == [
        "![castle, `castle_map.dd2vtt`: the reference and the trace over the map]"
        "(pictures/castle%20map-0123456789ab.webp)",
        "- Portal length missing: none",
        "- Portal length extra: none",
        "- Portals blocked: none",
        "- Light sources missing: none",
        "- Light sources extra: none",
    ]


def test_an_export_gives_its_extra_items_no_id(tmp_path: Path) -> None:
    export(tmp_path / "given" / "castle_map.dd2vtt", lights=[(2.5, 1.5), (0.5, 0.5)])
    text = render(made(tmp_path))
    assert "- Light sources extra: (0.50, 0.50)" in text


def test_the_skipped_files_are_folded(tmp_path: Path) -> None:
    a_folder(tmp_path)
    assert lines(render(made(tmp_path)), "## Skipped files") == [
        "<details><summary>Skipped: 1</summary>",
        "- `notes.txt`",
        "</details>",
    ]


def test_no_skipped_file(tmp_path: Path) -> None:
    record(tmp_path / "given" / "one.jsonl", "one", items=CASTLE_ITEMS)
    assert lines(render(made(tmp_path, NO_STAGES)), "## Skipped files") == ["None."]


def test_the_report_holds_no_folder(tmp_path: Path) -> None:
    a_folder(tmp_path)
    assert str(tmp_path) not in render(made(tmp_path))
