"""The comparison (data-model.md section 9; spec FR-034 to FR-036, SC-010): two data files, each
whole or narrowed to one row, read and nothing else.

The data files are made up here, with scores whose means and differences were worked out by
hand. A printed line of a table is read by splitting it at two or more spaces.
"""

import re
from typing import Any

import pytest

from evaluation import report
from evaluation.compare import CompareFault, compare, mean, narrow
from evaluation.datafile import DataFile, RowData

SCORING = {
    "wall_distance_cells": 0.25,
    "portal_distance_cells": 0.25,
    "portal_length_tolerance": 0.25,
    "light_distance_cells": 1.0,
    "blocked_share": 0.5,
    "walls_off_step_cells": 0.01,
    "overlap_tolerance_cells": 1e-09,
    "same_score_tolerance": 1e-09,
}


def at(x: float, y: float) -> dict[str, float]:
    return {"x": x, "y": y}


def ends(ax: float, ay: float, bx: float, by: float) -> dict[str, Any]:
    return {"a": at(ax, ay), "b": at(bx, by)}


def made_row(
    trace: str,
    map: str = "castle",
    *,
    walls: dict[str, Any] | None = None,
    portals: dict[str, Any] | None = None,
    lights: dict[str, Any] | None = None,
    **changed: Any,
) -> dict[str, Any]:
    """One row. Walls and portals found 0.5 and right 0.5, lights found 1 and right 1, unless
    changed; every other field is what a record of the single agent gives."""
    return {
        "trace": trace,
        "trace_id": trace,
        "record_file": f"{trace}.jsonl",
        "export_file": None,
        "scored_from": "record",
        "record_reason": None,
        "export_agrees": None,
        "map": map,
        "stage": "stage not given",
        "stage_uncertain": None,
        "name": None,
        "traced_by": "single agent",
        "way": "single agent",
        "segmented": False,
        "tiles": None,
        "models": [],
        "model_group": None,
        "ending": "completed",
        "failed_tiles": [],
        "grid_unconfirmed": None,
        "started_at": None,
        "elapsed_seconds": None,
        "cost": None,
        "walls": {
            "pieces": 4,
            "reference_length": 10.0,
            "traced_length": 10.0,
            "found_length": 5.0,
            "right_length": 5.0,
            "found": 0.5,
            "right": 0.5,
            "combined": 0.5,
            "off": 0.1,
            **(walls or {}),
        },
        "portals": {
            "reference": 4,
            "traced": 4,
            "matched": 2,
            "reference_length": 4.0,
            "traced_length": 4.0,
            "found_length": 2.0,
            "right_length": 2.0,
            "found": 0.5,
            "right": 0.5,
            "combined": 0.5,
            "missing": [],
            "extra": [],
            "blocked": [],
            **(portals or {}),
        },
        "lights": {
            "reference": 2,
            "traced": 2,
            "matched": 2,
            "found": 1.0,
            "right": 1.0,
            "combined": 1.0,
            "missing": [],
            "extra": [],
            **(lights or {}),
        },
        "picture": f"pictures/{trace}-0123456789ab.webp",
        **changed,
    }


def made_file(
    *rows: dict[str, Any],
    version: str = "1.2.0",
    settings: dict[str, float] | None = None,
    references: dict[str, str] | None = None,
) -> DataFile:
    """A data file of these rows; the references are one a map, with this fingerprint."""
    fingerprints = references or {"castle": "aaaa", "tavern": "bbbb"}
    return DataFile.model_validate(
        {
            "data_version": version,
            "settings": {**SCORING, **(settings or {})},
            "picture_settings_sha256": "0" * 64,
            "references": [
                {
                    "map": name,
                    "file": f"{name}.dd2vtt",
                    "sha256": sha,
                    "grid": {
                        "columns": 25,
                        "rows": 25,
                        "cell_size_px": 70,
                        "origin": at(0, 0),
                    },
                    "wall_polylines": 1,
                    "wall_pieces": 1,
                    "wall_length": 10.0,
                    "portals": 4,
                    "lights": 2,
                }
                for name, sha in fingerprints.items()
            ],
            "counts": {
                "given": len(rows),
                "scored": len(rows),
                "not_scored": 0,
                "skipped": 0,
                "stage_not_given": len(rows),
                "record_and_export_disagree": 0,
            },
            "rows": list(rows),
            "not_scored": [],
            "skipped": [],
        }
    )


def cells(line: str) -> list[str]:
    return re.split(r"\s{2,}", line.strip())


def score_table(lines: list[str]) -> dict[str, list[str]]:
    """The score lines of a comparison by the score's name: first, second, difference."""
    names = ("Walls found", "Walls right", "Walls combined", "Walls off")
    names += ("Portals found", "Portals right", "Portals combined")
    names += ("Lights found", "Lights right", "Lights combined")
    found: dict[str, list[str]] = {}
    for line in lines:
        parts = cells(line)
        if parts[0] in names:
            found[parts[0]] = (parts[1:] + [""] * 3)[:3]  # a blank difference is no cell
    return found


# --- The means and the rounding are the report's -----------------------------------------


def test_the_mean_is_the_reports() -> None:
    assert mean is report.mean


# --- One row against one row -------------------------------------------------------------


def test_two_rows_of_one_map_print_each_score_and_the_difference_second_minus_first() -> None:
    first = made_file(
        made_row(
            "one",
            walls={"found": 0.9116, "right": 0.5, "combined": 0.6, "off": 0.07},
            portals={"found": 0.25, "right": 1.0, "combined": 0.4},
        )
    )
    second = made_file(
        made_row(
            "two",
            walls={"found": 0.8, "right": 0.75, "combined": 0.6, "off": 0.02},
            portals={"found": 0.5, "right": 1.0, "combined": 0.5},
            lights={"found": 0.5, "right": 1.0, "combined": 0.6667},
        )
    )
    lines = compare(first, second, first_trace="one", second_trace="two")
    table = score_table(lines)
    # Shares as percent to one decimal and the difference in points; cells to two decimals.
    assert table["Walls found"] == ["91.2%", "80.0%", "-11.2 pts"]
    assert table["Walls right"] == ["50.0%", "75.0%", "+25.0 pts"]
    assert table["Walls combined"] == ["60.0%", "60.0%", "+0.0 pts"]
    assert table["Walls off"] == ["0.07", "0.02", "-0.05"]
    assert table["Portals found"] == ["25.0%", "50.0%", "+25.0 pts"]
    assert table["Lights found"] == ["100.0%", "50.0%", "-50.0 pts"]
    assert table["Lights combined"] == ["100.0%", "66.7%", "-33.3 pts"]
    assert len(table) == 10


def test_a_difference_is_blank_where_either_side_is_not_a_number() -> None:
    nothing_placed = {
        "traced_length": 0.0,
        "right_length": 0.0,
        "right": None,
        "found": 0.0,
        "found_length": 0.0,
        "combined": 0.0,
        "off": None,
    }
    first = made_file(made_row("one", walls=nothing_placed))
    second = made_file(made_row("two"))
    table = score_table(compare(first, second, first_trace="one", second_trace="two"))
    assert table["Walls right"] == ["no figure", "50.0%", ""]
    assert table["Walls off"] == ["no figure", "0.10", ""]
    assert table["Walls found"] == ["0.0%", "50.0%", "+50.0 pts"]


def test_the_two_files_and_their_rows_come_first() -> None:
    first = made_file(made_row("one"), made_row("two"))
    second = made_file(made_row("three"))
    lines = compare(first, second, names=("a.json", "b.json"))
    assert lines[:2] == ["first   a.json  2 rows", "second  b.json  1 row"]
    narrowed = compare(first, second, first_trace="two", names=("a.json", "b.json"))
    assert narrowed[0] == "first   a.json  1 row (trace two)"
    assert narrowed[1] == "second  b.json  1 row"


def test_one_row_of_a_file_may_be_compared_with_another_row_of_the_same_file() -> None:
    both = made_file(made_row("one"), made_row("two", walls={"found": 0.6}))
    table = score_table(compare(both, both, first_trace="one", second_trace="two"))
    assert table["Walls found"] == ["50.0%", "60.0%", "+10.0 pts"]


def test_rows_of_different_maps_are_refused_naming_both_maps() -> None:
    first = made_file(made_row("one", "castle"))
    second = made_file(made_row("two", "tavern"))
    with pytest.raises(CompareFault, match=r"castle.*tavern"):
        compare(first, second, first_trace="one", second_trace="two")


# --- Items missing on one side only, by position -----------------------------------------

DOOR = ends(17.9, 22.0, 17.1, 22.0)
HALL = ends(15.0, 10.0, 14.0, 10.0)


def missing_lines(lines: list[str]) -> dict[str, str]:
    """The lines about items, by what comes before the colon."""
    return {
        line.split(": ", 1)[0]: line.split(": ", 1)[1]
        for line in lines
        if re.match(r"(Portals|Light sources) \w+ in the (first|second) only: ", line)
    }


def test_portals_and_lights_missing_on_one_side_only_are_listed_by_position() -> None:
    first = made_file(
        made_row(
            "one",
            portals={
                "missing": [DOOR, HALL],
                "blocked": [{**DOOR, "covered": 1.0}],
            },
            lights={"missing": [{"position": at(3.0, 4.0)}]},
        )
    )
    # The same door a little moved (within 0.25 cell), another door, no hall, and the light
    # source a little moved (within 1 cell) and another one.
    second = made_file(
        made_row(
            "two",
            portals={
                "missing": [ends(17.9, 22.1, 17.1, 22.1), ends(9.9, 22.0, 9.1, 22.0)],
                "blocked": [],
            },
            lights={"missing": [{"position": at(3.5, 4.0)}, {"position": at(8.0, 8.0)}]},
        )
    )
    said = missing_lines(compare(first, second, first_trace="one", second_trace="two"))
    assert said == {
        "Portals missing in the first only": "(15.00, 10.00) to (14.00, 10.00)",
        "Portals missing in the second only": "(9.90, 22.00) to (9.10, 22.00)",
        "Portals blocked in the first only": "(17.90, 22.00) to (17.10, 22.00)",
        "Portals blocked in the second only": "none",
        "Light sources missing in the first only": "none",
        "Light sources missing in the second only": "(8.00, 8.00)",
    }


def test_a_stretch_of_a_portal_is_the_same_as_the_whole_portal_it_lies_along() -> None:
    # Data version 1.2.0 lists stretches of portal length, older ones whole portals; a
    # stretch within the portal distance of a whole portal's line is that portal.
    whole = made_file(
        made_row("one", portals={"missing": [ends(15.0, 10.0, 13.0, 10.0)]}), version="1.1.0"
    )
    stretch = made_file(made_row("two", portals={"missing": [ends(14.0, 10.1, 13.0, 10.1)]}))
    said = missing_lines(compare(whole, stretch, first_trace="one", second_trace="two"))
    assert said["Portals missing in the first only"] == "none"
    assert said["Portals missing in the second only"] == "none"


def test_portals_are_matched_by_the_first_files_distances() -> None:
    near = made_file(made_row("one", portals={"missing": [ends(0.0, 0.0, 1.0, 0.0)]}))
    other = ends(0.0, 0.3, 1.0, 0.3)  # 0.3 away: beyond 0.25, within 0.5
    far = made_file(made_row("two", portals={"missing": [other]}))
    assert (
        missing_lines(compare(near, far, first_trace="one", second_trace="two"))[
            "Portals missing in the first only"
        ]
        != "none"
    )
    wide = made_file(
        made_row("one", portals={"missing": [ends(0.0, 0.0, 1.0, 0.0)]}),
        settings={"portal_distance_cells": 0.5},
    )
    assert (
        missing_lines(compare(wide, far, first_trace="one", second_trace="two"))[
            "Portals missing in the first only"
        ]
        == "none"
    )


# --- Settings and references named before the differences --------------------------------


def test_what_differs_in_settings_and_references_is_named_with_both_values_first() -> None:
    first = made_file(made_row("one"), settings={"blocked_share": 0.5})
    second = made_file(
        made_row("two"),
        settings={"blocked_share": 0.75, "light_distance_cells": 2.0},
        references={"castle": "cccc", "tavern": "bbbb"},
    )
    lines = compare(first, second)
    start = lines.index("The two files differ in:")
    named = [line.strip() for line in lines[start + 1 : start + 4]]
    assert named == [
        "light_distance_cells: 1.0 | 2.0",
        "blocked_share: 0.5 | 0.75",
        "reference castle, SHA-256: aaaa | cccc",
    ]
    # Before any difference of scores.
    assert start < next(i for i, line in enumerate(lines) if line.startswith("Walls found"))


def test_files_of_the_same_settings_and_references_say_so() -> None:
    lines = compare(made_file(made_row("one")), made_file(made_row("two")))
    assert "The two files have the same data version, settings and references." in lines
    assert "The two files differ in:" not in lines


def test_a_map_with_a_reference_on_one_side_only_is_named() -> None:
    first = made_file(made_row("one"), references={"castle": "aaaa"})
    second = made_file(made_row("two"))
    lines = compare(first, second)
    assert "  reference tavern, SHA-256: not in the first file | bbbb" in lines


def test_data_files_of_1_0_0_to_1_2_0_are_compared_and_the_versions_named() -> None:
    old_portals = {
        "reference_length": None,
        "traced_length": None,
        "found_length": None,
        "right_length": None,
    }
    old = made_file(made_row("one", portals=old_portals), version="1.0.0")
    middle = made_file(made_row("two"), version="1.1.0")
    new = made_file(made_row("three", portals={"found": 0.75, "combined": 0.6}))
    for first, second, versions in ((old, middle, "1.0.0 | 1.1.0"), (old, new, "1.0.0 | 1.2.0")):
        lines = compare(first, second)
        assert f"  data version: {versions}" in lines
        assert len(score_table(lines)) == 10
    assert score_table(compare(old, new))["Portals found"] == ["50.0%", "75.0%", "+25.0 pts"]


def test_data_files_of_different_major_versions_are_refused() -> None:
    first = made_file(made_row("one"))
    second = made_file(made_row("two"), version="2.0.0")
    with pytest.raises(CompareFault, match=r"1\.2\.0.*2\.0\.0"):
        compare(first, second)


# --- Groups, map by map ------------------------------------------------------------------


def block(lines: list[str], heading: str) -> list[str]:
    """The lines after `heading` up to the next blank line."""
    start = lines.index(heading)
    end = next((i for i in range(start, len(lines)) if lines[i] == ""), len(lines))
    return lines[start + 1 : end]


def test_groups_are_compared_map_by_map_from_each_sides_mean_with_the_rows_behind() -> None:
    # Walls found: first side 0.2 and 0.6 (mean 0.4); second side 0.5, 0.7 and 0.9 (0.7).
    first = made_file(
        made_row("a", walls={"found": 0.2}),
        made_row("b", walls={"found": 0.6}),
        made_row("t", "tavern", walls={"found": 0.1}),
    )
    second = made_file(
        made_row("c", walls={"found": 0.5}),
        made_row("d", walls={"found": 0.7}),
        made_row("e", walls={"found": 0.9}),
    )
    lines = compare(first, second)
    heading = "castle: first 2 rows, second 3 rows"
    assert heading in lines
    table = score_table(block(lines, heading))
    assert table["Walls found"] == ["40.0%", "70.0%", "+30.0 pts"]
    assert table["Walls right"] == ["50.0%", "50.0%", "+0.0 pts"]
    assert len(table) == 10
    assert not any(line.startswith("tavern:") for line in lines)
    assert "Only in the first file: tavern (1 row)" in lines
    assert "Only in the second file: none" in lines


def test_a_mean_leaves_out_what_is_not_a_number_and_says_how_many_rows_it_has() -> None:
    nothing_placed = {
        "traced_length": 0.0,
        "right_length": 0.0,
        "right": None,
        "found": 0.0,
        "found_length": 0.0,
        "combined": 0.0,
        "off": None,
    }
    first = made_file(
        made_row("a", walls={"off": 0.2}),
        made_row("b", walls=nothing_placed),
        made_row("c", walls={"off": 0.4}),
    )
    second = made_file(made_row("d", walls=nothing_placed))
    lines = compare(first, second)
    table = score_table(block(lines, "castle: first 3 rows, second 1 row"))
    # The first side's mean of off is of 2 rows of 3; the second side has none.
    assert table["Walls off"] == ["0.30 (2)", "no figure", ""]
    assert table["Walls right"] == ["50.0% (2)", "no figure", ""]
    assert table["Walls found"] == ["33.3%", "0.0%", "-33.3 pts"]


def test_the_maps_both_sides_have_come_in_the_first_files_order_then_those_of_one_side() -> None:
    first = made_file(made_row("a", "tavern"), made_row("b", "castle"), made_row("m", "mine"))
    second = made_file(made_row("c", "castle"), made_row("d", "tavern"), made_row("n", "keep"))
    lines = compare(first, second)
    headings = [line for line in lines if re.match(r"\w+: first \d+ rows?, second", line)]
    assert headings == ["tavern: first 1 row, second 1 row", "castle: first 1 row, second 1 row"]
    assert "Only in the first file: mine (1 row)" in lines
    assert "Only in the second file: keep (1 row)" in lines


def test_a_group_against_one_row_is_a_group_of_one() -> None:
    first = made_file(made_row("a", walls={"found": 0.2}), made_row("b", walls={"found": 0.6}))
    second = made_file(made_row("c", walls={"found": 0.9}), made_row("d"))
    lines = compare(first, second, second_trace="c")
    table = score_table(block(lines, "castle: first 2 rows, second 1 row"))
    assert table["Walls found"] == ["40.0%", "90.0%", "+50.0 pts"]


def test_groups_with_no_map_in_common_say_so() -> None:
    first = made_file(made_row("a", "castle"))
    second = made_file(made_row("b", "tavern"))
    lines = compare(first, second)
    assert "No map is in both files." in lines
    assert score_table(lines) == {}


# --- Narrowing to one row ----------------------------------------------------------------


def test_a_row_is_named_by_its_trace_id_or_the_first_characters_that_name_one_row() -> None:
    data = made_file(made_row("8ee54db9aa"), made_row("8ee5ffffbb"), made_row("65e21fd3cc"))
    assert [row.trace for row in narrow(data, "65e2")] == ["65e21fd3cc"]
    assert [row.trace for row in narrow(data, "8ee54")] == ["8ee54db9aa"]
    assert [row.trace for row in narrow(data, "8ee54db9aa")] == ["8ee54db9aa"]
    assert [row.trace for row in narrow(data, None)] == ["8ee54db9aa", "8ee5ffffbb", "65e21fd3cc"]


def test_a_full_id_that_begins_another_is_that_one_row() -> None:
    data = made_file(made_row("abc"), made_row("abcd"))
    assert [row.trace for row in narrow(data, "abc")] == ["abc"]


def test_an_exports_file_name_names_its_row() -> None:
    export = made_row(
        "castle.dd2vtt",
        trace_id=None,
        record_file=None,
        export_file="castle.dd2vtt",
        scored_from="export",
    )
    data = made_file(made_row("abc"), export)
    assert [row.trace for row in narrow(data, "castle.dd2vtt")] == ["castle.dd2vtt"]


def test_a_name_that_names_no_row_or_several_is_refused() -> None:
    data = made_file(made_row("8ee54db9aa"), made_row("8ee5ffffbb"))
    with pytest.raises(CompareFault, match=r"zzz.*no row"):
        narrow(data, "zzz")
    with pytest.raises(CompareFault, match=r"8ee5.*2 rows"):
        narrow(data, "8ee5")


def test_narrowing_returns_rows_of_the_file_unchanged() -> None:
    data = made_file(made_row("abc"))
    row: RowData = narrow(data, "abc")[0]
    assert row is data.rows[0]
