"""The order of work of `evaluate score` (contracts/command.md): the settings, the
references with a printed line each, the refusal of a run whose name exists, the stage list,
the traces under the paths with a printed line each, the pictures, and the run's two files.

Everything that can refuse does so before the first file is written. Nothing in the results
folder is ever written over: a picture that exists is reused, and the data file and the
report are created exclusively, so a name that appeared meanwhile is a refusal (spec FR-028,
FR-028a). The date and the label are in the two files' names only (data-model.md section 6).

Rounding happens in the printed lines and in the report, and nowhere before (data-model.md
section 10): shares as percent to one decimal, distances in cells to two.
"""

import dataclasses
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from evaluation.config import Scoring, load
from evaluation.datafile import RowData, build, reference_data, row_data, scoring_data, write
from evaluation.items import Items, NotScored
from evaluation.picture import ensure, file_name, picture_settings_sha256
from evaluation.report import render
from evaluation.score import Score, score
from evaluation.stages import read_stages
from evaluation.traces import Trace, find, grid_differs
from evaluation.uvtt import Reference, read_references

_SHOWN_OF_AN_ID = 8


class Refusal(Exception):
    """The command refuses: what, and where. Nothing was written."""


@dataclass(frozen=True, slots=True)
class Row:
    """One scored trace."""

    trace: Trace
    score: Score
    """From the record where there is one that holds items, else from the export."""
    export_agrees: bool | None
    """Whether the export gives the same scores as the record; None without both."""


def score_run(
    paths: Sequence[Path],
    label: str,
    day: str,
    environ: Mapping[str, str],
    out: Callable[[str], None],
) -> None:
    """Score every trace under `paths` and write the run `<day>-<label>`, printing as it
    goes with `out`.

    Raises `ConfigError`, `ReferenceFault`, `StageFault` or `Refusal` when it refuses.
    """
    settings = load(environ)
    references = read_references(settings)
    for reference in references:
        out(reference_line(reference))

    results = settings.results_dir
    report_path, data_path = results / f"{day}-{label}.md", results / f"{day}-{label}.json"
    refusals = [_exists(path) for path in (report_path, data_path) if path.exists()]
    refusals += [f"{path} does not exist" for path in paths if not path.exists()]
    if refusals:
        raise Refusal("\n".join(refusals))
    stages = read_stages(settings.stages_file)

    found = find(paths, settings, references)
    by_map = {reference.map: reference for reference in references}
    rows: list[Row] = []
    for trace in found.traces:
        rows.append(score_trace(trace, by_map[trace.map], settings.scoring))
        out(row_line(rows[-1]))
    for not_scored in found.not_scored:
        out(not_scored_line(not_scored))

    # From here on files are written: the pictures first, each unless it is there already.
    pictures = results / "pictures"
    pictures.mkdir(parents=True, exist_ok=True)
    drawn = 0
    data_rows: list[RowData] = []
    for row in rows:
        reference = by_map[row.trace.map]
        name = file_name(
            _picture_trace(row.trace), reference.sha256, settings.scoring, settings.picture
        )
        drawn += ensure(pictures / name, reference, _items(row.trace), row.score, settings.picture)
        data_rows.append(
            row_data(row.trace, row.score, row.export_agrees, stages, f"{pictures.name}/{name}")
        )
    data = build(
        scoring_data(settings.scoring),
        picture_settings_sha256(settings.picture),
        [reference_data(reference) for reference in references],
        data_rows,
        found.not_scored,
        found.skipped,
    )
    try:
        write(data_path, data)
        with report_path.open("x", encoding="utf-8", newline="\n") as file:
            file.write(render(data))
    except FileExistsError as exc:
        raise Refusal(_exists(Path(exc.filename))) from exc

    counts = data.counts
    out(f"pictures  drawn {drawn}, already there {len(rows) - drawn}")
    out(f"data file  {data_path}")
    out(f"report  {report_path}")
    out(
        f"given {counts.given}, scored {counts.scored}, not scored {counts.not_scored},"
        f" skipped {counts.skipped}"
    )


def _exists(path: Path) -> str:
    return (
        f"{path} exists: nothing in the results folder is written over; give the run another label"
    )


def _items(trace: Trace) -> Items:
    """The items a trace's row is scored from: its record's, else its export's."""
    source = trace.record or trace.export
    assert source is not None
    return source.items


def _picture_trace(trace: Trace) -> str:
    """What a trace's picture is named by: its trace id, else its file's name without the
    extension (data-model.md section 7)."""
    return trace.name if trace.named_by_id else Path(trace.name).stem


def score_trace(trace: Trace, reference: Reference, scoring: Scoring) -> Row:
    """The row of a trace: its record's score, and whether its export's is the same."""
    export_score = (
        score(reference.items, trace.export.items, scoring) if trace.export is not None else None
    )
    if trace.record is None:
        assert export_score is not None
        return Row(trace, export_score, None)
    record_score = score(reference.items, trace.record.items, scoring)
    if trace.export is None or export_score is None:
        return Row(trace, record_score, None)
    agrees = (
        trace.export.map == trace.map
        and grid_differs(trace.export.grid, reference.grid) is None
        and same_numbers(record_score, export_score, scoring.same_score_tolerance)
    )
    return Row(trace, record_score, agrees)


# --- A record against its export --------------------------------------------------------


def _numbers(value: object) -> Iterator[float | None]:
    """Every number of a score, in a fixed order; None where a value is not a number.

    An item's id is passed over: a record gives ids and an export does not.
    """
    if value is None or isinstance(value, int | float):
        yield value
    elif isinstance(value, tuple):
        for part in cast(tuple[object, ...], value):
            yield from _numbers(part)
    elif dataclasses.is_dataclass(value):
        for field in dataclasses.fields(value):
            if field.name != "id":
                yield from _numbers(getattr(value, field.name))


def same_numbers(first: Score, second: Score, tolerance: float) -> bool:
    """Whether every number of the two scores is within `tolerance` (spec FR-027)."""
    one, other = list(_numbers(first)), list(_numbers(second))
    return len(one) == len(other) and all(
        (a is None and b is None) or (a is not None and b is not None and abs(a - b) <= tolerance)
        for a, b in zip(one, other, strict=True)
    )


# --- The printed lines ------------------------------------------------------------------


def reference_line(reference: Reference) -> str:
    counts = reference.counts
    return (
        f"reference  {reference.map}  {reference.file}  polylines {counts.polylines}"
        f"  pieces {counts.pieces}  wall length {counts.wall_length:.2f}"
        f"  portals {counts.portals}  light sources {counts.lights}"
    )


def _share(value: float | None, none: str) -> str:
    return none if value is None else f"{100 * value:.1f}%"


def _shares(found: float | None, right: float | None, combined: float | None) -> str:
    return (
        f"found {_share(found, 'nothing to find')} right {_share(right, 'nothing placed')}"
        f" combined {_share(combined, '-')}"
    )


def _shown(trace: Trace) -> str:
    """A trace id by its first characters; a file's name whole."""
    name = trace.name
    if trace.named_by_id and len(name) > _SHOWN_OF_AN_ID:
        return name[:_SHOWN_OF_AN_ID] + "…"
    return name


def row_line(row: Row) -> str:
    walls, portals, lights = row.score.walls, row.score.portals, row.score.lights
    combined = row.score.combined
    off = "-" if walls.off is None else f"{walls.off:.2f}"
    line = (
        f"{row.trace.map}  {_shown(row.trace)}"
        f"  walls {_shares(walls.found, walls.right, combined.walls)} off {off}"
        f" | portals {_shares(portals.found, portals.right, combined.portals)}"
        f" ({len(portals.missing)} missing, {len(portals.extra)} extra,"
        f" {len(portals.blocked)} blocked)"
        f" | lights {_shares(lights.found, lights.right, combined.lights)}"
        f" ({len(lights.missing)} missing, {len(lights.extra)} extra)"
    )
    if row.export_agrees is not None:
        line += " | export agrees" if row.export_agrees else " | export disagrees"
    if row.trace.unread_record is not None:
        line += f" | scored from the export: {row.trace.unread_record.reason}"
    return line


def not_scored_line(not_scored: NotScored) -> str:
    detail = f" ({not_scored.detail})" if not_scored.detail else ""
    return f"-  {not_scored.trace}  not scored: {not_scored.reason}{detail}"
