"""Finding the traces under the given paths, and joining them into one trace a row
(data-model.md section 3; research R8, R10).

Folders are walked with their subfolders and files are taken in the order the paths were
given and then by name, so the order of work never depends on the file system.

What a trace is identified by: a record's trace id (the file's name, if the record does
not give one), an export's file name.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from evaluation.config import Settings
from evaluation.items import Grid, NotScored, Reason
from evaluation.record import Record, read_record
from evaluation.uvtt import Export, Reference, read_export

_EXPORT_ENDINGS = (".dd2vtt", ".df2vtt", ".uvtt")
_PASSED_OVER = "README.md"
_GIVES_WAY: tuple[Reason, ...] = (
    "not scorable from the record",
    "cannot be read",
    "record version not known",
)
"""A record not scored for one of these, the reasons a record alone can show, gives way to
the export beside it. A record of no reference or of another grid does not."""


@dataclass(frozen=True, slots=True)
class Trace:
    """One tracing of one map, to be scored: from its record, its export, or both."""

    map: str
    record: Record | None
    export: Export | None
    """Never both None. With a record, the export is the one found beside it."""
    unread_record: NotScored | None = None
    """The trace's record and why it gave no items, when the trace is scored from the
    export beside it instead; `record` is then None."""

    @property
    def name(self) -> str:
        """The trace id, or the export's file name for an export alone.

        A trace scored from its export because its record gave no items keeps the name the
        record has: its trace id, or the record's file name if it gives none.
        """
        if self.record is not None:
            return self.record.trace_id
        if self.unread_record is not None:
            return self.unread_record.trace
        assert self.export is not None
        return self.export.export_file

    @property
    def named_by_id(self) -> bool:
        """Whether `name` is a trace id and not a file's name."""
        unread = self.unread_record
        return self.record is not None or (unread is not None and unread.trace != unread.file)


@dataclass(frozen=True, slots=True)
class Found:
    traces: tuple[Trace, ...]
    not_scored: tuple[NotScored, ...]
    skipped: tuple[str, ...]
    """The names of the files that are neither a record nor an export."""


def _files(paths: Sequence[Path]) -> list[Path]:
    """Every file under `paths`, once each, in the order given and then by name."""
    files: list[Path] = []
    seen: set[Path] = set()
    for path in paths:
        under = sorted(p for p in path.rglob("*") if p.is_file()) if path.is_dir() else [path]
        for file in under:
            real = file.resolve()
            if real not in seen:
                seen.add(real)
                files.append(file)
    return files


def _is_record(path: Path) -> bool:
    """Whether the first line of a `.jsonl` file is a `trace` line.

    A file that cannot be opened is left to the record reader, which says so.
    """
    try:
        with path.open("rb") as file:
            first = file.readline()
    except OSError:
        return True
    try:
        line: object = json.loads(first)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return False
    return isinstance(line, dict) and line.get("type") == "trace"  # type: ignore[reportUnknownMemberType]


def _number(value: float) -> str:
    return f"{value:g}"


def _grid_text(grid: Grid) -> str:
    text = f"{_number(grid.columns)} by {_number(grid.rows)} cells of {grid.cell_size_px} pixels"
    if grid.origin is not None:
        text += f" from ({_number(grid.origin.x)}, {_number(grid.origin.y)})"
    return text


def grid_differs(grid: Grid, reference: Grid) -> str | None:
    """Both grids in words when `grid` is not the reference's, else None (research R10).

    Columns, rows and cell size must be equal, and the origin too where the trace gives
    one: a record does not, and its grid is taken to start where the reference's does.
    """
    same = (grid.columns, grid.rows, grid.cell_size_px) == (
        reference.columns,
        reference.rows,
        reference.cell_size_px,
    ) and (grid.origin is None or grid.origin == reference.origin)
    if same:
        return None
    return f"the trace's grid is {_grid_text(grid)}; the reference's is {_grid_text(reference)}"


def _checked(
    read: Record | Export, name: str, file: str, references: Sequence[Reference]
) -> Trace | NotScored:
    """The trace of what was read, or why it is not scored: no reference, or another grid."""
    reference = next((r for r in references if r.map == read.map), None)
    if reference is None:
        what = f"the map image {read.map_image!r}" if isinstance(read, Record) else "it"
        return NotScored(name, file, "no reference", f"{what} is of no map of the configuration")
    differs = grid_differs(read.grid, reference.grid)
    if differs is not None:
        return NotScored(name, file, "grid differs from the reference's", differs)
    if isinstance(read, Record):
        return Trace(reference.map, read, None)
    return Trace(reference.map, None, read)


def find(paths: Sequence[Path], settings: Settings, references: Sequence[Reference]) -> Found:
    """The traces under `paths`, one a row; those not scored; and the files skipped."""
    stage_list = settings.stages_file.resolve()
    records: list[Path] = []
    exports: list[Path] = []
    skipped: list[str] = []
    order: dict[Path, int] = {}
    for position, file in enumerate(_files(paths)):
        order[file] = position
        if file.name == _PASSED_OVER or file.resolve() == stage_list:
            continue
        if file.suffix == ".jsonl" and _is_record(file):
            records.append(file)
        elif file.suffix in _EXPORT_ENDINGS:
            exports.append(file)
        else:
            skipped.append(file.name)

    # Records: the first found of a trace is read; the same trace found again is passed
    # over, but still makes its folder a folder of that trace.
    rows: dict[int, Trace | NotScored] = {}
    row_of: dict[str, int] = {}
    in_folder: dict[Path, set[str]] = {}
    for file in records:
        read = read_record(file, settings)
        name = read.trace_id if isinstance(read, Record) else read.trace
        in_folder.setdefault(file.parent, set()).add(name)
        if name in row_of:
            continue
        row_of[name] = order[file]
        rows[order[file]] = (
            _checked(read, name, file.name, references) if isinstance(read, Record) else read
        )

    # Exports: the first beside the records of exactly one trace is that trace's, and the
    # trace is scored from it when its record gave no items; any
    # other is a trace of its own.
    joined: set[str] = set()
    for file in exports:
        beside = in_folder.get(file.parent, set())
        if len(beside) == 1 and not beside <= joined:
            (name,) = beside
            joined.add(name)
            row = rows[row_of[name]]
            if isinstance(row, Trace):
                read = read_export(file, settings, references)
                if isinstance(read, Export):
                    rows[row_of[name]] = Trace(row.map, row.record, read)
                else:
                    rows[order[file]] = read
            elif row.reason in _GIVES_WAY:
                # The record gave no items: the trace is scored from this export, if the
                # export can be. If it cannot, the trace stays listed for its record.
                read = read_export(file, settings, references)
                if isinstance(read, Export):
                    checked = _checked(read, name, file.name, references)
                    if isinstance(checked, Trace):
                        rows[row_of[name]] = Trace(checked.map, None, read, row)
            continue
        read = read_export(file, settings, references)
        rows[order[file]] = (
            _checked(read, file.name, file.name, references) if isinstance(read, Export) else read
        )

    in_order = [rows[position] for position in sorted(rows)]
    return Found(
        traces=tuple(row for row in in_order if isinstance(row, Trace)),
        not_scored=tuple(row for row in in_order if isinstance(row, NotScored)),
        skipped=tuple(skipped),
    )
