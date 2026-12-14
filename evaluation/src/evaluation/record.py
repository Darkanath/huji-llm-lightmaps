"""The record reader: a trace record's first line, `trace`, and its last, `summary`.

Every line between is passed over unparsed (data-model.md section 3; plan.md, "Reading").
A record is read as major version 1 of the record schema (specs/003-single-pass-trace/
contracts/trace-record.schema.json); a record of another major version is not scored.

A record holds its final items when its last line is a summary whose `geometry` holds the
three lists, whatever its version or its ending (spec FR-007). What a record does not say,
it leaves unsaid: who traced and whether the map was cut, for the stage list to fill
(research R9), and whether the grid was confirmed, which a record never says.
"""

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from evaluation.config import Settings
from evaluation.geometry import Piece, Point
from evaluation.items import Grid, Items, Light, NotScored, Portal, Reason, Wall

_VERSION = re.compile(r"^(\d+)\.\d+\.\d+$")
_READ_MAJOR = 1


@dataclass(frozen=True, slots=True)
class ModelUse:
    """A model as one agent used it: for the single agent `role` is None."""

    role: str | None
    model_id: str
    name: str
    effort: str


@dataclass(frozen=True, slots=True)
class Ending:
    """How the trace ended, and the tiles that failed, if any."""

    kind: str
    failed_tiles: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class Money:
    """The record's own text, unchanged: nothing is lost to rounding."""

    amount: str
    currency: str


@dataclass(frozen=True, slots=True)
class Record:
    """A trace as its record holds it: the record's column of data-model.md section 3."""

    trace_id: str
    record_file: str
    record_version: str
    map: str | None
    """None when the map image is of no map of the configuration (research R8)."""
    map_image: str
    """The image the record names, without its extension."""
    grid: Grid
    items: Items
    traced_by: Literal["single", "team"] | None
    segmented: bool | None
    tiles: int | None
    models: tuple[ModelUse, ...]
    ending: Ending
    started_at: str
    elapsed_seconds: float
    cost: Money
    grid_unconfirmed: None = None
    """A record never says whether the grid was confirmed."""


class _Refused(Exception):
    def __init__(self, reason: Reason, detail: str | None) -> None:
        super().__init__(detail)
        self.reason: Reason = reason
        self.detail = detail


def _unreadable(detail: str) -> _Refused:
    return _Refused("cannot be read", detail)


def read_record(path: Path, settings: Settings) -> Record | NotScored:
    """The record at `path`, or the reason it is not scored."""
    trace = path.name
    try:
        lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        if not lines:
            raise _unreadable("empty")
        first = _object(_json(lines[0], 1))
        if first is None or first.get("type") != "trace":
            raise _unreadable("line 1 is not a trace line")
        trace = _text(first, "trace_id", "trace")
        version = first.get("record_version")
        match = _VERSION.match(version) if isinstance(version, str) else None
        if match is None or int(match.group(1)) != _READ_MAJOR:
            raise _Refused(
                "record version not known",
                f"record_version is {version!r}; this reads version {_READ_MAJOR}",
            )
        return _record(path, settings, first, lines, trace, cast(str, version))
    except OSError as exc:
        return NotScored(trace, path.name, "cannot be read", str(exc))
    except UnicodeDecodeError as exc:
        return NotScored(trace, path.name, "cannot be read", f"not text: {exc}")
    except _Refused as refused:
        return NotScored(trace, path.name, refused.reason, refused.detail)


def _record(
    path: Path,
    settings: Settings,
    first: dict[str, object],
    lines: list[str],
    trace_id: str,
    version: str,
) -> Record:
    image = Path(_text(_part(first, "map", "trace"), "file_name", "trace.map")).stem
    grid = _part(first, "grid", "trace")
    columns = _count(grid, "columns", "trace.grid")
    rows = _count(grid, "rows", "trace.grid")
    cell = _count(grid, "cell_size_px", "trace.grid")
    started_at = _text(first, "started_at", "trace")
    models = _models(first)
    traced_by, segmented, tiles = _who(first)

    last = _object(_json(lines[-1], len(lines))) if len(lines) > 1 else None
    if last is None or last.get("type") != "summary":
        raise _Refused("not scorable from the record", "the record has no summary line")
    geometry = _object(last.get("geometry"))
    if geometry is None or not all(isinstance(geometry.get(k), list) for k in _KINDS):
        raise _Refused(
            "not scorable from the record",
            "the summary has no geometry holding walls, portals and lights",
        )

    found = settings.map_for_image(image)
    return Record(
        trace_id=trace_id,
        record_file=path.name,
        record_version=version,
        map=found.name if found is not None else None,
        map_image=image,
        grid=Grid(columns=columns, rows=rows, cell_size_px=cell, origin=None),
        items=_items(geometry),
        traced_by=traced_by,
        segmented=segmented,
        tiles=tiles,
        models=models,
        ending=Ending(_text(last, "ending", "summary"), _failed_tiles(last)),
        started_at=started_at,
        elapsed_seconds=_number(last, "elapsed_seconds", "summary"),
        cost=_money(last),
    )


_KINDS = ("walls", "portals", "lights")


def _who(
    first: dict[str, object],
) -> tuple[Literal["single", "team"] | None, bool | None, int | None]:
    """Who traced, whether the map was cut and into how many tiles, where the record says."""
    agent = first.get("agent")
    tiles = first.get("tiles")
    count = len(cast(list[object], tiles)) if isinstance(tiles, list) else None
    if agent == "single":
        return "single", False, count
    if agent == "team":
        requested = first.get("segment_requested")
        return "team", requested if isinstance(requested, bool) else None, count
    return None, None, count


def _models(first: dict[str, object]) -> tuple[ModelUse, ...]:
    """The single agent's model and effort; for the team, each role's, in the record's order."""
    roles = _object(first.get("roles"))
    if roles is None:
        chosen = _part(first, "model", "trace")
        effort = _text(_part(first, "settings", "trace"), "effort", "trace.settings")
        return (
            ModelUse(
                None,
                _text(chosen, "id", "trace.model"),
                _text(chosen, "name", "trace.model"),
                effort,
            ),
        )
    uses: list[ModelUse] = []
    for role in roles:
        where = f"trace.roles.{role}"
        table = _part(roles, role, "trace.roles")
        chosen = _part(table, "model", where)
        uses.append(
            ModelUse(
                role,
                _text(chosen, "id", f"{where}.model"),
                _text(chosen, "name", f"{where}.model"),
                _text(table, "effort", where),
            )
        )
    return tuple(uses)


def _items(geometry: dict[str, object]) -> Items:
    where = "summary.geometry"
    walls = [
        Wall(
            Piece(_point(w, "a", f"{where}.walls[{i}]"), _point(w, "b", f"{where}.walls[{i}]")),
            _id(w),
        )
        for i, w in _entries(geometry, "walls")
    ]
    portals = [
        Portal(
            Piece(_point(p, "a", f"{where}.portals[{i}]"), _point(p, "b", f"{where}.portals[{i}]")),
            _id(p),
        )
        for i, p in _entries(geometry, "portals")
    ]
    lights = [
        Light(_point(light, "position", f"{where}.lights[{i}]"), _id(light))
        for i, light in _entries(geometry, "lights")
    ]
    return Items(tuple(walls), tuple(portals), tuple(lights))


def _entries(geometry: dict[str, object], kind: str) -> list[tuple[int, dict[str, object]]]:
    entries: list[tuple[int, dict[str, object]]] = []
    for i, raw in enumerate(cast(list[object], geometry[kind])):
        entry = _object(raw)
        if entry is None:
            raise _unreadable(f"summary.geometry.{kind}[{i}] is not an object")
        entries.append((i, entry))
    return entries


def _id(item: dict[str, object]) -> str | None:
    value = item.get("id")
    return value if isinstance(value, str) else None


def _failed_tiles(last: dict[str, object]) -> tuple[int, ...]:
    value = last.get("failed_tiles")
    if value is None:
        return ()
    numbers = cast(list[object], value) if isinstance(value, list) else None
    if numbers is None or not all(isinstance(n, int) and not isinstance(n, bool) for n in numbers):
        raise _unreadable(f"summary.failed_tiles must be a list of tile numbers, got {value!r}")
    return tuple(cast(list[int], numbers))


def _money(last: dict[str, object]) -> Money:
    cost = _object(last.get("cost"))
    amount = cost.get("amount") if cost is not None else None
    currency = cost.get("currency") if cost is not None else None
    if not isinstance(amount, str) or not isinstance(currency, str):
        raise _unreadable("summary.cost is missing or not an amount and a currency")
    return Money(amount, currency)


# --- Reading JSON values ---------------------------------------------------------------


def _json(line: str, number: int) -> object:
    try:
        return json.loads(line)
    except json.JSONDecodeError as exc:
        raise _unreadable(f"line {number} is not JSON: {exc}") from exc


def _object(value: object) -> dict[str, object] | None:
    return cast(dict[str, object], value) if isinstance(value, dict) else None


def _part(table: dict[str, object], key: str, where: str) -> dict[str, object]:
    part = _object(table.get(key))
    if part is None:
        raise _unreadable(f"{where}.{key} is missing or not an object")
    return part


def _text(table: dict[str, object], key: str, where: str) -> str:
    value = table.get(key)
    if not isinstance(value, str) or not value:
        raise _unreadable(f"{where}.{key} is missing or not text")
    return value


def _count(table: dict[str, object], key: str, where: str) -> int:
    value = table.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise _unreadable(f"{where}.{key} must be a whole number above 0, got {value!r}")
    return value


def _number(table: dict[str, object], key: str, where: str) -> float:
    value = table.get(key)
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise _unreadable(f"{where}.{key} is missing or not a number")
    return float(value)


def _point(item: dict[str, object], key: str, where: str) -> Point:
    point = _object(item.get(key))
    x = point.get("x") if point is not None else None
    y = point.get("y") if point is not None else None
    for value in (x, y):
        if (
            isinstance(value, bool)
            or not isinstance(value, int | float)
            or not math.isfinite(value)
        ):
            raise _unreadable(f"{where}.{key} is not a point")
    return Point(float(cast(float, x)), float(cast(float, y)))
