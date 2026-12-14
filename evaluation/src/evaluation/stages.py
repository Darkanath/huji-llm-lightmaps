"""The stage list: which stage a record ran in, by its trace id (contracts/stage-list.md;
data-model.md section 4).

A stage is a short plain name for the state of the prompts and settings a record ran with.
The list is the owner's to correct. A record on no list is "stage not given" and is never a
fault (spec FR-030b); a missing file is an empty list. A faulty file stops the command with
`StageFault`, naming the file and every fault.

A stage may also say who traced and whether the map was cut, for its records that do not say
it themselves (research R9): `who`.
"""

import tomllib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

NOT_GIVEN: Final = "stage not given"
"""The stage of a record on no list, and of an export alone."""

type TracedBy = Literal["single", "team"]


class StageFault(Exception):
    """The stage list cannot be used. One line per fault: `<path>: <fault>`."""


@dataclass(frozen=True, slots=True)
class ListedTrace:
    id: str
    name: str | None
    """The name the results README gives the trace, if any."""
    uncertain: str | None
    """Why its stage is not certain, if it is not."""


@dataclass(frozen=True, slots=True)
class Stage:
    name: str
    covers: str
    traced_by: TracedBy | None
    segmented: bool | None
    traces: tuple[ListedTrace, ...]


@dataclass(frozen=True, slots=True)
class Placed:
    """A trace on the list, and the stage it is listed under."""

    stage: Stage
    trace: ListedTrace


@dataclass(frozen=True, slots=True)
class StageList:
    stages: tuple[Stage, ...]
    """In the order the stages happened."""

    def place(self, trace_id: str) -> Placed | None:
        """Where `trace_id` is listed, or None: "stage not given"."""
        for stage in self.stages:
            for trace in stage.traces:
                if trace.id == trace_id:
                    return Placed(stage, trace)
        return None


def who(
    traced_by: TracedBy | None, segmented: bool | None, stage: Stage | None
) -> tuple[TracedBy, bool]:
    """Who traced and whether the map was cut: the record's own word, else its stage's,
    else the single agent, not segmented (research R9)."""
    if traced_by is None:
        traced_by = stage.traced_by if stage is not None else None
    if segmented is None:
        segmented = stage.segmented if stage is not None else None
    return traced_by or "single", bool(segmented)


# The file as written.

_STRICT: Final = ConfigDict(strict=True, extra="forbid", frozen=True)

type _Text = Annotated[str, Field(min_length=1)]


class _TraceTable(BaseModel):
    model_config = _STRICT
    id: _Text
    name: _Text | None = None
    uncertain: _Text | None = None


class _StageTable(BaseModel):
    model_config = _STRICT
    name: _Text
    covers: _Text
    traced_by: Literal["single agent", "team"] | None = None
    segmented: bool | None = None
    trace: list[_TraceTable] = []


class _File(BaseModel):
    model_config = _STRICT
    stage: list[_StageTable] = []


def read_stages(path: Path) -> StageList:
    """The stage list at `path`; an empty list when there is no such file."""
    try:
        document = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return StageList(())
    except OSError as exc:
        raise StageFault(f"{path}: cannot be read: {exc}") from exc
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise StageFault(f"{path}: is not valid TOML: {exc}") from exc
    try:
        tables = _File.model_validate(document).stage
    except ValidationError as exc:
        faults = [
            _fault(document, error["loc"], error["type"], error["msg"], error["input"])
            for error in exc.errors()
        ]
        raise _refusal(path, faults) from exc

    faults = _used_twice(tables)
    if faults:
        raise _refusal(path, faults)
    return StageList(
        tuple(
            Stage(
                name=table.name,
                covers=table.covers,
                traced_by="single" if table.traced_by == "single agent" else table.traced_by,
                segmented=table.segmented,
                traces=tuple(ListedTrace(t.id, t.name, t.uncertain) for t in table.trace),
            )
            for table in tables
        )
    )


def _refusal(path: Path, faults: list[str]) -> StageFault:
    return StageFault("\n".join(f"{path}: {fault}" for fault in faults))


def _used_twice(tables: list[_StageTable]) -> list[str]:
    """A stage's name is used once, and a trace id is listed once in the whole file."""
    faults: list[str] = []
    names = Counter(table.name for table in tables)
    for name in (name for name, uses in names.items() if uses > 1):
        places = [f"stage {i}" for i, table in enumerate(tables, 1) if table.name == name]
        faults.append(f'the stage name "{name}" is used by {" and ".join(places)}')
    listed: dict[str, str] = {}
    seen: set[str] = set()
    for table in tables:
        for trace in table.trace:
            first = listed.setdefault(trace.id, table.name)
            if trace.id in seen:
                faults.append(
                    f'the trace id "{trace.id}" is listed under "{first}" and under '
                    f'"{table.name}": a trace id is listed once'
                )
            seen.add(trace.id)
    return faults


def _fault(
    document: dict[str, Any], location: tuple[int | str, ...], kind: str, message: str, given: Any
) -> str:
    """One fault in words, naming the stage (by its place, and its name where it has one),
    the trace by its place, and the key."""
    where = ""
    rest = list(location)
    if len(rest) >= 2 and rest[0] == "stage" and isinstance(rest[1], int):
        table: Any = document["stage"][rest[1]]
        name: Any = table.get("name") if isinstance(table, dict) else None  # type: ignore[reportUnknownMemberType]
        where = f"stage {rest[1] + 1}" + (f' ("{name}")' if isinstance(name, str) else "") + ": "
        rest = rest[2:]
        if len(rest) >= 2 and rest[0] == "trace" and isinstance(rest[1], int):
            where += f"trace {rest[1] + 1}: "
            rest = rest[2:]
    key = ".".join(str(part) for part in rest)
    if kind == "missing":
        return f"{where}{key} is missing"
    if kind == "extra_forbidden":
        return f"{where}{key} is unknown: there is no such key"
    if kind == "string_too_short":
        return f"{where}{key} must not be empty"
    reason = message.replace("Input should be", "must be")
    return f"{where}{key} {reason}, got {given!r}"
