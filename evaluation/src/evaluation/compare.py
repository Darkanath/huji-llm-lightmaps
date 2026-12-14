"""The comparison of two data files (data-model.md section 9; spec FR-034 to FR-036): each
whole or narrowed to one row, read and nothing else. No record, export or reference is
opened and nothing is scored again.

Two narrowed rows of one map are compared score by score, then by the items missing on one
side only; otherwise each side is a group and the maps both have are compared by each side's
mean. Before any difference, what differs between the files' versions, settings and
references is named. The difference is the second minus the first, blank where either side
is not a number. The mean, and the rounding of shares and distances, are the report's.

Data files of any version of major 1 are read: 1.0.0 counted its portals and listed whole
portals as missing and extra, 1.2.0 measures them by length, and the numbers are compared as
they stand with the versions named first.
"""

import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from evaluation.config import ConfigError, load
from evaluation.datafile import BlockedData, DataFile, EndsData, PointData, RowData, read
from evaluation.geometry import Piece, Point, point_distance
from evaluation.report import cells, mean, share

__all__ = ["CompareFault", "compare", "compare_files", "mean", "narrow"]

_NO_FIGURE: Final = "no figure"

type _Ends = EndsData | BlockedData
"""A portal's two ends: a missing stretch, or a blocked one with the share covered."""


class CompareFault(Exception):
    """The comparison is refused, and why. Nothing was printed."""


@dataclass(frozen=True, slots=True)
class _Score:
    name: str
    of: Callable[[RowData], float | None]
    is_share: bool


_SCORES: Final = (
    _Score("Walls found", lambda row: row.walls.found, True),
    _Score("Walls right", lambda row: row.walls.right, True),
    _Score("Walls combined", lambda row: row.walls.combined, True),
    _Score("Walls off", lambda row: row.walls.off, False),
    _Score("Portals found", lambda row: row.portals.found, True),
    _Score("Portals right", lambda row: row.portals.right, True),
    _Score("Portals combined", lambda row: row.portals.combined, True),
    _Score("Lights found", lambda row: row.lights.found, True),
    _Score("Lights right", lambda row: row.lights.right, True),
    _Score("Lights combined", lambda row: row.lights.combined, True),
)


# --- Narrowing --------------------------------------------------------------------------


def narrow(data: DataFile, name: str | None) -> tuple[RowData, ...]:
    """All the rows, or the one `name` names: a trace id or the first characters of one that
    name one row only, or an export's file name."""
    if name is None:
        return data.rows
    exact = [row for row in data.rows if row.trace == name]
    named = exact or [
        row for row in data.rows if (row.trace_id or "").startswith(name) or row.export_file == name
    ]
    if len(named) != 1:
        raise CompareFault(
            f"{name!r} names no row" if not named else f"{name!r} names {len(named)} rows"
        )
    return tuple(named)


# --- Wording ----------------------------------------------------------------------------


def _rows(count: int) -> str:
    return f"{count} row{'' if count == 1 else 's'}"


def _point(point: PointData) -> str:
    return f"({point.x:.2f}, {point.y:.2f})"


def _stretch(ends: _Ends) -> str:
    return f"{_point(ends.a)} to {_point(ends.b)}"


def _signed(value: float, digits: int) -> str:
    text = f"{value:+.{digits}f}"
    return f"+{text[1:]}" if float(text) == 0 else text  # no "-0.0" for a difference of nothing


def _difference(first: float | None, second: float | None, is_share: bool) -> str:
    if first is None or second is None:
        return ""
    return f"{_signed(100 * (second - first), 1)} pts" if is_share else _signed(second - first, 2)


def _figure(values: Sequence[float | None], is_share: bool, rows: int) -> tuple[float | None, str]:
    """A mean over the numbers, and its words: with the number of rows behind it when fewer
    than the rows."""
    value, behind = mean(values)
    if value is None:
        return None, _NO_FIGURE
    text = share(value, _NO_FIGURE) if is_share else cells(value, _NO_FIGURE)
    return value, text if behind == rows else f"{text} ({behind})"


def _table(lines: Sequence[tuple[str, str, str, str]]) -> list[str]:
    """Aligned columns, two spaces apart, the last not padded."""
    widths = [max(len(line[i]) for line in lines) for i in range(3)]
    return [
        "  ".join([*(line[i].ljust(widths[i]) for i in range(3)), line[3]]).rstrip()
        for line in lines
    ]


# --- What differs before the differences ------------------------------------------------


def _differing(first: DataFile, second: DataFile) -> list[str]:
    """The version, each setting and each reference fingerprint that differs, by name with
    both values."""
    found: list[str] = []
    if first.data_version != second.data_version:
        found.append(f"  data version: {first.data_version} | {second.data_version}")
    for (name, one), (_, other) in zip(first.settings, second.settings, strict=True):
        if one != other:
            found.append(f"  {name}: {one!r} | {other!r}")
    one_by_map = {reference.map: reference.sha256 for reference in first.references}
    other_by_map = {reference.map: reference.sha256 for reference in second.references}
    for name in [*one_by_map, *(m for m in other_by_map if m not in one_by_map)]:
        one, other = one_by_map.get(name), other_by_map.get(name)
        if one != other:
            found.append(
                f"  reference {name}, SHA-256: {one or 'not in the first file'}"
                f" | {other or 'not in the second file'}"
            )
    return found


def _major(file: DataFile) -> str:
    return file.data_version.split(".")[0]


# --- Items missing on one side only, by position -----------------------------------------


def _piece(ends: _Ends) -> Piece:
    return Piece(Point(ends.a.x, ends.a.y), Point(ends.b.x, ends.b.y))


def _along(inner: Piece, outer: Piece, distance: float) -> bool:
    """Both ends of `inner` lie within `distance` of the line of `outer`."""
    return point_distance(inner.a, outer) <= distance and point_distance(inner.b, outer) <= distance


def _same_portal(one: _Ends, other: _Ends, distance: float) -> bool:
    """The same portal by position: one lies along the other, so that a stretch of a portal
    is the whole portal it lies along."""
    a, b = _piece(one), _piece(other)
    return _along(a, b, distance) or _along(b, a, distance)


def _only_portals(these: Sequence[_Ends], those: Sequence[_Ends], distance: float) -> list[_Ends]:
    return [t for t in these if not any(_same_portal(t, o, distance) for o in those)]


def _only_lights(
    these: Sequence[PointData], those: Sequence[PointData], distance: float
) -> list[PointData]:
    return [
        t
        for t in these
        if not any(((t.x - o.x) ** 2 + (t.y - o.y) ** 2) ** 0.5 <= distance for o in those)
    ]


def _listed(label: str, which: str, items: Sequence[str]) -> str:
    return f"{label} in the {which} only: {'; '.join(items) or 'none'}"


def _items(first: DataFile, one: RowData, other: RowData) -> list[str]:
    """The portals, blocked portals and light sources missing in one row and not in the
    other, within the first file's portal and light distances."""
    portal_distance = first.settings.portal_distance_cells
    light_distance = first.settings.light_distance_cells
    lines: list[str] = []
    for label, one_ends, other_ends in (
        ("Portals missing", one.portals.missing, other.portals.missing),
        ("Portals blocked", one.portals.blocked, other.portals.blocked),
    ):
        for which, these, those in (
            ("first", one_ends, other_ends),
            ("second", other_ends, one_ends),
        ):
            lines.append(
                _listed(
                    label,
                    which,
                    [_stretch(e) for e in _only_portals(these, those, portal_distance)],
                )
            )
    for which, these, those in (
        ("first", one.lights.missing, other.lights.missing),
        ("second", other.lights.missing, one.lights.missing),
    ):
        lines.append(
            _listed(
                "Light sources missing",
                which,
                [
                    _point(p)
                    for p in _only_lights(
                        [m.position for m in these], [m.position for m in those], light_distance
                    )
                ],
            )
        )
    return lines


# --- The comparison ---------------------------------------------------------------------


def _one_row(first: DataFile, one: RowData, other: RowData) -> list[str]:
    if one.map != other.map:
        raise CompareFault(
            f"rows of different maps are not compared: {one.map} ({one.trace})"
            f" and {other.map} ({other.trace})"
        )
    table = [("Score", "First", "Second", "Difference")]
    for score in _SCORES:
        a, b = score.of(one), score.of(other)
        text = share if score.is_share else cells
        table.append(
            (
                score.name,
                text(a, _NO_FIGURE),
                text(b, _NO_FIGURE),
                _difference(a, b, score.is_share),
            )
        )
    return [
        f"{one.map}: first {one.trace}, second {other.trace}",
        *_table(table),
        "",
        *_items(first, one, other),
    ]


def _by_map(rows: Sequence[RowData]) -> dict[str, list[RowData]]:
    grouped: dict[str, list[RowData]] = {}
    for row in rows:
        grouped.setdefault(row.map, []).append(row)
    return grouped


def _groups(first_rows: Sequence[RowData], second_rows: Sequence[RowData]) -> list[str]:
    one, other = _by_map(first_rows), _by_map(second_rows)
    both = [name for name in one if name in other]
    lines: list[str] = [] if both else ["No map is in both files.", ""]
    for name in both:
        a_rows, b_rows = one[name], other[name]
        lines.append(f"{name}: first {_rows(len(a_rows))}, second {_rows(len(b_rows))}")
        table = [("Score", "First", "Second", "Difference")]
        for score in _SCORES:
            a, a_text = _figure([score.of(r) for r in a_rows], score.is_share, len(a_rows))
            b, b_text = _figure([score.of(r) for r in b_rows], score.is_share, len(b_rows))
            table.append((score.name, a_text, b_text, _difference(a, b, score.is_share)))
        lines += [*_table(table), ""]
    for which, own, theirs in (("first", one, other), ("second", other, one)):
        only = [f"{name} ({_rows(len(rows))})" for name, rows in own.items() if name not in theirs]
        lines.append(f"Only in the {which} file: {', '.join(only) or 'none'}")
    return lines


def compare(
    first: DataFile,
    second: DataFile,
    *,
    first_trace: str | None = None,
    second_trace: str | None = None,
    names: tuple[str, str] = ("first", "second"),
) -> list[str]:
    """The lines printed for two data files, each whole or narrowed to one row; `names` are
    how the two files are called in the first lines.

    Raises `CompareFault` when the files are of different major versions, a name names no
    row or several, or two single rows are of different maps.
    """
    if _major(first) != _major(second):
        raise CompareFault(
            f"data versions {first.data_version} and {second.data_version} are of different"
            " major versions and are not compared"
        )
    one, other = narrow(first, first_trace), narrow(second, second_trace)

    def side(label: str, name: str, rows: Sequence[RowData], trace: str | None) -> str:
        return f"{label.ljust(6)}  {name}  {_rows(len(rows))}" + (
            f" (trace {rows[0].trace})" if trace else ""
        )

    differing = _differing(first, second)
    lines = [
        side("first", names[0], one, first_trace),
        side("second", names[1], other, second_trace),
        "",
        *(
            ["The two files differ in:", *differing]
            if differing
            else ["The two files have the same data version, settings and references."]
        ),
        "",
    ]
    if first_trace is not None and second_trace is not None:
        return [*lines, *_one_row(first, one[0], other[0])]
    return [*lines, *_groups(one, other)]


# --- From the command -------------------------------------------------------------------


def _find(name: str, environ: Mapping[str, str]) -> Path:
    """The data file `name` names: a path that is a file, else a name in the results folder,
    with or without its extension."""
    path = Path(name)
    if path.is_file():
        return path
    try:
        results = load(environ).results_dir
    except ConfigError as fault:
        raise CompareFault(
            f"{name}: no such file, and the results folder to look in is not known: {fault}"
        ) from fault
    for candidate in (results / name, results / f"{name}.json"):
        if candidate.is_file():
            return candidate
    raise CompareFault(f"{name}: no such file, and none of that name in {results}")


def compare_files(
    first: str,
    second: str,
    first_trace: str | None,
    second_trace: str | None,
    environ: Mapping[str, str] = os.environ,
    out: Callable[[str], None] = print,
) -> None:
    """Read the two data files and print their comparison with `out`; nothing is printed
    when it is refused.

    Raises `CompareFault`, or `DataFileFault` from the reading.
    """
    paths = (_find(first, environ), _find(second, environ))
    one, other = read(paths[0]), read(paths[1])
    lines = compare(
        one,
        other,
        first_trace=first_trace,
        second_trace=second_trace,
        names=(str(paths[0]), str(paths[1])),
    )
    for line in lines:
        out(line)
