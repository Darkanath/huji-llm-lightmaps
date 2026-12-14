"""The report of a run: Markdown that reads on GitHub, made from the run's data file and
nothing else (plan.md, "The report"; spec FR-029 to FR-033).

Five parts, in order: what the run rests on; the table, one row a scored trace; the summary
(data-model.md section 8); each trace with its picture and its missing, extra and blocked
items; the skipped files, folded.

Numbers are rounded here and only here (data-model.md section 10): shares as percent to one
decimal, distances and positions in cells to two, time to whole seconds, cost to three
decimals. A value that is not a number is said in words. The report holds no date, no label
and no folder, as its data file does not.

`mean` is the summary's mean, and the comparison's: over the rows where a figure is a number.
"""

import math
from collections.abc import Callable, Iterable, Sequence
from decimal import Decimal
from typing import Final
from urllib.parse import quote

from evaluation.datafile import (
    CostData,
    DataFile,
    EndsData,
    ExtraPortalData,
    PointData,
    ReferenceData,
    RowData,
    Way,
)

_WAYS: Final[tuple[Way, ...]] = (
    "single agent",
    "team, unsegmented",
    "team, segmented",
    "not known",
)
_NO_FIGURE: Final = "no figure"
_NOT_KNOWN: Final = "not known"


def mean(values: Iterable[float | None]) -> tuple[float | None, int]:
    """The mean over the values that are numbers, and how many they are; None over none."""
    numbers = [value for value in values if value is not None]
    return (math.fsum(numbers) / len(numbers) if numbers else None), len(numbers)


# --- Rounding, and words for what is not a number ---------------------------------------


def share(value: float | None, none: str) -> str:
    return none if value is None else f"{100 * value:.1f}%"


def cells(value: float | None, none: str) -> str:
    return none if value is None else f"{value:.2f}"


def _seconds(value: float | None, none: str) -> str:
    return none if value is None else f"{value:.0f} s"


def _money(amount: Decimal, currency: str) -> str:
    return f"{amount.quantize(Decimal('0.001'))} {currency}"


def _cost(cost: CostData | None) -> str:
    return _NOT_KNOWN if cost is None else _money(Decimal(cost.amount), cost.currency)


def _position(point: PointData) -> str:
    return f"({point.x:.2f}, {point.y:.2f})"


def _ends(a: PointData, b: PointData) -> str:
    return f"{_position(a)} to {_position(b)}"


def _long(a: PointData, b: PointData) -> float:
    return math.hypot(b.x - a.x, b.y - a.y)


def _length(stretches: Iterable[EndsData | ExtraPortalData]) -> float:
    """The total length of portal stretches, in cells."""
    return math.fsum(_long(p.a, p.b) for p in stretches)


def _text(value: str) -> str:
    """Text for a table's cell: a bar in it is not the end of the cell."""
    return value.replace("|", "\\|")


def _table(columns: Sequence[str], rows: Iterable[Sequence[str]]) -> list[str]:
    return [
        "| " + " | ".join(columns) + " |",
        "|" + "---|" * len(columns),
        *("| " + " | ".join(row) + " |" for row in rows),
        "",
    ]


# --- What this rests on -----------------------------------------------------------------


def _reference_row(reference: ReferenceData) -> list[str]:
    grid = reference.grid
    return [
        reference.map,
        reference.file,
        f"{grid.columns} by {grid.rows} cells of {grid.cell_size_px} px",
        str(reference.wall_polylines),
        str(reference.wall_pieces),
        cells(reference.wall_length, ""),
        str(reference.portals),
        str(reference.lights),
        f"`{reference.sha256}`",
    ]


def _rests_on(data: DataFile) -> list[str]:
    counts = data.counts
    paired = [row for row in data.rows if row.export_agrees is not None]
    lines = [
        "## What this rests on",
        "",
        "### References",
        "",
        *_table(
            [
                "Map",
                "File",
                "Grid",
                "Polylines",
                "Pieces",
                "Wall length",
                "Portals",
                "Light sources",
                "SHA-256",
            ],
            (_reference_row(reference) for reference in data.references),
        ),
        "### Settings",
        "",
        *_table(
            ["Setting", "Value"],
            [
                *([f"`{name}`", repr(value)] for name, value in data.settings),
                ["picture settings, SHA-256", f"`{data.picture_settings_sha256}`"],
            ],
        ),
        "### Traces",
        "",
        *_table(
            [
                "Given",
                "Scored",
                "Not scored",
                "Skipped files",
                "Stage not given",
                "With a record and an export",
                "Of those, disagreeing",
            ],
            [
                [
                    str(counts.given),
                    str(counts.scored),
                    str(counts.not_scored),
                    str(counts.skipped),
                    str(counts.stage_not_given),
                    str(len(paired)),
                    str(counts.record_and_export_disagree),
                ]
            ],
        ),
        "### Not scored",
        "",
    ]
    if not data.not_scored:
        return [*lines, "Every trace given was scored.", ""]
    return lines + _table(
        ["Trace", "File", "Reason", "Detail"],
        (
            [f"`{_text(n.trace)}`", _text(n.file), n.reason, _text(n.detail or "")]
            for n in data.not_scored
        ),
    )


# --- The table --------------------------------------------------------------------------

_SCORES: Final = [
    "Walls found",
    "Walls right",
    "Walls combined",
    "Walls off",
    "Portals found",
    "Portals right",
    "Portals combined",
]


def _yes_no(value: bool | None, yes: str, no: str) -> str:
    return _NOT_KNOWN if value is None else (yes if value else no)


def _scored_from(row: RowData) -> str:
    if row.record_reason is not None:
        return f"export (the record: {row.record_reason})"
    if row.export_agrees is None:
        return row.scored_from
    return f"{row.scored_from}; the export {'agrees' if row.export_agrees else 'disagrees'}"


def _table_row(row: RowData) -> list[str]:
    walls, portals, lights = row.walls, row.portals, row.lights
    failed = ", ".join(str(tile) for tile in row.failed_tiles)
    return [
        row.map,
        f"`{_text(row.trace)}`",
        _text(row.name or "not named"),
        row.traced_by or _NOT_KNOWN,
        _text(row.stage + (f" (uncertain: {row.stage_uncertain})" if row.stage_uncertain else "")),
        _yes_no(row.segmented, "yes", "no"),
        "not given" if row.tiles is None else str(row.tiles),
        _text(row.model_group or _NOT_KNOWN),
        (row.ending or _NOT_KNOWN) + (f", failed tiles {failed}" if failed else ""),
        _yes_no(row.grid_unconfirmed, "unconfirmed", "confirmed"),
        share(walls.found, "nothing to find"),
        share(walls.right, "nothing placed"),
        share(walls.combined, _NO_FIGURE),
        cells(walls.off, "nothing found"),
        share(portals.found, "nothing to find"),
        share(portals.right, "nothing placed"),
        share(portals.combined, _NO_FIGURE),
        cells(_length(portals.missing), ""),
        cells(_length(portals.extra), ""),
        str(len(portals.blocked)),
        share(lights.found, "nothing to find"),
        share(lights.right, "nothing placed"),
        share(lights.combined, _NO_FIGURE),
        str(len(lights.missing)),
        str(len(lights.extra)),
        _seconds(row.elapsed_seconds, _NOT_KNOWN),
        _cost(row.cost),
        _scored_from(row),
    ]


def _the_table(data: DataFile) -> list[str]:
    return [
        "## The table",
        "",
        *_table(
            [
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
                *_SCORES,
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
            ],
            (_table_row(row) for row in data.rows),
        ),
    ]


# --- The summary ------------------------------------------------------------------------


def _figure(
    rows: Sequence[RowData],
    of: Callable[[RowData], float | None],
    shown: Callable[[float | None, str], str],
) -> str:
    """A figure's mean over the rows where it is a number, with that number of rows when
    it is fewer than the rows."""
    value, behind = mean(of(row) for row in rows)
    text = shown(value, _NO_FIGURE)
    return text if behind in (0, len(rows)) else f"{text} ({behind})"


def _mean_cost(rows: Sequence[RowData]) -> str:
    """The mean cost, in decimal arithmetic, over the rows whose record gives one."""
    costs = [row.cost for row in rows if row.cost is not None]
    if not costs:
        return _NO_FIGURE
    amount = sum((Decimal(cost.amount) for cost in costs), Decimal(0)) / len(costs)
    text = _money(amount, "/".join(sorted({cost.currency for cost in costs})))
    return text if len(costs) == len(rows) else f"{text} ({len(costs)})"


def _figures(rows: Sequence[RowData]) -> list[str]:
    return [
        str(len(rows)),
        _figure(rows, lambda row: row.walls.found, share),
        _figure(rows, lambda row: row.walls.right, share),
        _figure(rows, lambda row: row.walls.combined, share),
        _figure(rows, lambda row: row.walls.off, cells),
        _figure(rows, lambda row: row.portals.found, share),
        _figure(rows, lambda row: row.portals.right, share),
        _figure(rows, lambda row: row.portals.combined, share),
        _figure(rows, lambda row: float(len(row.portals.blocked)), cells),
        _figure(rows, lambda row: row.lights.found, share),
        _figure(rows, lambda row: row.lights.right, share),
        _figure(rows, lambda row: row.lights.combined, share),
        _figure(rows, lambda row: row.elapsed_seconds, _seconds),
        _mean_cost(rows),
    ]


def _summary(data: DataFile) -> list[str]:
    """One table: each map's groups by stage, way and model, in the order their first rows
    come, then the map's total for each way of tracing it has rows of."""
    lines: list[list[str]] = []
    for map_name in dict.fromkeys(row.map for row in data.rows):
        of_map = [row for row in data.rows if row.map == map_name]
        groups: dict[tuple[str, str, str], list[RowData]] = {}
        for row in of_map:
            groups.setdefault((row.stage, row.way, row.model_group or _NOT_KNOWN), []).append(row)
        for (stage, way, model), rows in groups.items():
            lines.append([map_name, _text(stage), way, _text(model), *_figures(rows)])
        for way in _WAYS:
            rows = [row for row in of_map if row.way == way]
            if rows:
                lines.append([map_name, "**all stages**", way, "**all models**", *_figures(rows)])
    return [
        "## The summary",
        "",
        "A figure is the mean over the group's traces where it is a number; the number of "
        "traces behind it is given in brackets where that is fewer than the group's. A total "
        "is the mean over its traces, not over its groups.",
        "",
        *_table(
            [
                "Map",
                "Stage",
                "Way",
                "Model",
                "Traces",
                *_SCORES,
                "Portals blocked",
                "Lights found",
                "Lights right",
                "Lights combined",
                "Time",
                "Cost",
            ],
            lines,
        ),
    ]


# --- Each trace, and the skipped --------------------------------------------------------


def _listed(name: str, items: Iterable[str]) -> str:
    return f"- {name}: {'; '.join(items) or 'none'}"


def _id(item_id: str | None) -> str:
    return f"`{item_id}` " if item_id else ""


def _each_trace(data: DataFile) -> list[str]:
    lines = ["## Each trace", ""]
    for row in data.rows:
        portals, lights = row.portals, row.lights
        lines += [
            f"### {row.map}: `{row.trace}`" + (f" ({row.name})" if row.name else ""),
            "",
            f"![{row.map}, `{row.trace}`: the reference and the trace over the map]"
            f"({quote(row.picture)})",
            "",
            _listed(
                "Portal length missing",
                (f"{_ends(p.a, p.b)}, {cells(_long(p.a, p.b), '')} cells" for p in portals.missing),
            ),
            _listed(
                "Portal length extra",
                (
                    f"{_id(p.id)}{_ends(p.a, p.b)}, {cells(_long(p.a, p.b), '')} cells"
                    for p in portals.extra
                ),
            ),
            _listed(
                "Portals blocked",
                (f"{_ends(p.a, p.b)}, {share(p.covered, '')} covered" for p in portals.blocked),
            ),
            _listed("Light sources missing", (_position(p.position) for p in lights.missing)),
            _listed(
                "Light sources extra", (_id(p.id) + _position(p.position) for p in lights.extra)
            ),
            "",
        ]
    return lines


def _skipped(data: DataFile) -> list[str]:
    if not data.skipped:
        return ["## Skipped files", "", "None."]
    return [
        "## Skipped files",
        "",
        f"<details><summary>Skipped: {len(data.skipped)}</summary>",
        "",
        *(f"- `{name}`" for name in data.skipped),
        "",
        "</details>",
    ]


def render(data: DataFile) -> str:
    """The report of the run whose data file is `data`."""
    lines = [
        "# Trace evaluation",
        "",
        "Each trace is scored against the owner's own lightmap of its map. Shares are "
        "percentages to 0.1%; distances and positions are in cells, to 0.01. The data file "
        "beside this report holds every number unrounded.",
        "",
        *_rests_on(data),
        *_the_table(data),
        *_summary(data),
        *_each_trace(data),
        *_skipped(data),
    ]
    return "\n".join(lines) + "\n"
