"""The scenario files: what the stand-in plays, as data (data-model.md, section 4 "Scenario").

One JSON file per scenario in the scenario folder. A scenario's name is its file's name
without the extension; the file has no ``name`` field. Every file of the folder is loaded and
checked whichever scenario is active, so a broken file stops the service. Phase names, tool
names and feed text exist only in those files, never here.

A file holds exactly these fields::

    description              what the scenario is for
    providers_without_key    provider ids reported without a key; all others have one
    upload.reject            null, or the kind every upload that passes the real limits is
                             rejected with
    proposal                 {"available": true, "source", "cell_px"}, or
                             {"available": false, "reason"}
    trace.events             the timed list: each entry has "at", a fraction from 0 to 1 of
                             the configured duration, and "event"
    trace.cost               the amount and currency the ending event reports; null only
                             when the trace ends with "failed"
    trace.same_as            in place of events and cost: the name of another scenario,
                             one with events of its own, whose trace this one plays

An ``event`` is an event of the contract without ``trace_id``, ``seq``, ``counts``,
``elapsed_seconds``, ``cost`` and ``model``, which the player fills in. Where the contract has
a point in grid cells, the file has a ``Position``: fractions ``u`` and ``v`` of the grid's
width and height and a ``snap`` in divisions of a cell, so the same file fits whatever grid
was confirmed (FR-081). ``cancelled`` cannot be scripted: it is the answer to a cancel.

A file is refused, with ``ScenarioError`` naming the file and the field, when it is not JSON;
holds an unknown field or lacks one; has an ``at`` outside 0 to 1 or earlier than the one
before it; has no ending event, or anything after it; uses an item id twice; numbers its
phases out of step; names in ``same_as`` no scenario with events; or names in
``providers_without_key`` a provider that is not configured. Every fault of every file is
reported in one error, one per line.

``startup`` performs every startup check of data-model.md section 5 in one call: the
configuration's own (``standin.config``), then these. The scenario folder is its parameter.
"""

import json
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from standin import config
from standin.contract import models as contract

_STRICT: Final = ConfigDict(strict=True, extra="forbid", frozen=True)

type _Text = Annotated[str, Field(min_length=1)]
type _Fraction = Annotated[float, Field(ge=0, le=1)]


class ScenarioError(config.ConfigError):
    """A scenario file cannot be used. Raised at startup, never while serving."""


class Position(BaseModel):
    """A point of the map, wherever its grid lines fall."""

    model_config = _STRICT

    u: _Fraction
    """The fraction of the grid's width, from the left."""
    v: _Fraction
    """The fraction of the grid's height, from the top."""
    snap: Annotated[int, Field(ge=1)]
    """The point is moved to the nearest of this many divisions of a cell."""

    def in_grid(self, columns: int, rows: int) -> tuple[float, float]:
        """The point in grid cells of a grid of this size: always inside it (CR-001)."""
        return (
            round(self.u * columns * self.snap) / self.snap,
            round(self.v * rows * self.snap) / self.snap,
        )


class ScriptedPhase(BaseModel):
    model_config = _STRICT

    type: Literal["phase_started"]
    name: str
    position: Annotated[int, Field(ge=1)]
    total: Annotated[int, Field(ge=1)]


class ScriptedReasoning(BaseModel):
    model_config = _STRICT

    type: Literal["reasoning"]
    text: str


class ScriptedToolCall(BaseModel):
    model_config = _STRICT

    type: Literal["tool_call"]
    tool: str
    request_summary: str
    outcome: Literal["succeeded", "failed"]
    outcome_summary: str


class ScriptedWall(BaseModel):
    model_config = _STRICT

    type: Literal["wall_placed"]
    id: _Text
    a: Position
    b: Position


class ScriptedPortal(BaseModel):
    model_config = _STRICT

    type: Literal["portal_placed"]
    id: _Text
    a: Position
    b: Position


class ScriptedLight(BaseModel):
    model_config = _STRICT

    type: Literal["light_placed"]
    id: _Text
    position: Position


class ScriptedCompleted(BaseModel):
    model_config = _STRICT

    type: Literal["completed"]


class ScriptedFailed(BaseModel):
    model_config = _STRICT

    type: Literal["failed"]
    reason_kind: _Text
    reason: _Text


class ScriptedCapped(BaseModel):
    model_config = _STRICT

    type: Literal["capped"]
    reason: _Text


type ScriptedItem = ScriptedWall | ScriptedPortal | ScriptedLight
"""An event that places something on the map and so counts."""
type ScriptedEnding = ScriptedCompleted | ScriptedFailed | ScriptedCapped
"""An event that ends the trace. Exactly one, the last."""
type ScriptedEvent = (
    ScriptedPhase
    | ScriptedReasoning
    | ScriptedToolCall
    | ScriptedWall
    | ScriptedPortal
    | ScriptedLight
    | ScriptedCompleted
    | ScriptedFailed
    | ScriptedCapped
)
"""Written out, not built from the two unions above, so that ``type`` alone picks the model
and a fault is reported against that model only."""


class TimedEvent(BaseModel):
    """One entry of ``trace.events``."""

    model_config = _STRICT

    at: _Fraction
    """When the event is sent, as a fraction of the configured duration."""
    event: Annotated[ScriptedEvent, Field(discriminator="type")]


class Cost(BaseModel):
    """What the ending event reports as the trace's cost."""

    model_config = _STRICT

    amount: Annotated[float, Field(ge=0, allow_inf_nan=False)]
    currency: Annotated[str, Field(pattern="^[A-Z]{3}$")]


class ProposalAvailable(BaseModel):
    model_config = _STRICT

    available: Literal[True]
    source: Literal["detected", "estimated"]
    cell_px: Annotated[int, Field(ge=1)]
    """The cell size, in pixels, the proposed number of columns aims at."""


class ProposalUnavailable(BaseModel):
    model_config = _STRICT

    available: Literal[False]
    reason: _Text


type Proposal = ProposalAvailable | ProposalUnavailable

type UploadRejection = Literal[
    "format_not_accepted", "file_too_large", "dimension_too_large", "not_an_image"
]
"""The kinds of the contract with which a map is rejected for what it is."""


@dataclass(frozen=True, slots=True)
class Scenario:
    """One scenario, checked, with ``same_as`` resolved."""

    name: str
    """The file's name without its extension."""
    description: str
    providers_without_key: tuple[str, ...]
    upload_reject: UploadRejection | None
    """``upload.reject``."""
    proposal: Proposal
    events: tuple[TimedEvent, ...]
    """``trace.events``, in order; the last is the ending. Never empty."""
    cost: Cost | None
    """``trace.cost``. None only when the trace ends with ``failed``."""

    @property
    def ending(self) -> ScriptedEnding:
        """The event the trace ends with when nothing stops it."""
        last = self.events[-1].event
        assert isinstance(last, ScriptedCompleted | ScriptedFailed | ScriptedCapped)
        return last


@dataclass(frozen=True, slots=True)
class Startup:
    """What the stand-in starts with, every startup check passed."""

    config: config.Config
    scenarios: Mapping[str, Scenario]
    """Every scenario of the folder, by name."""
    active: Scenario
    """The one ``[standin].scenario`` names."""


# The file as written.


class _Upload(BaseModel):
    model_config = _STRICT

    reject: UploadRejection | None


class _Trace(BaseModel):
    """``events`` with ``cost``, or ``same_as`` alone. None stands for "not in the file"."""

    model_config = _STRICT

    events: tuple[TimedEvent, ...] | None = None
    cost: Cost | None = None
    same_as: str | None = None


class _File(BaseModel):
    model_config = _STRICT

    description: _Text
    providers_without_key: tuple[_Text, ...]
    upload: _Upload
    proposal: Annotated[Proposal, Field(discriminator="available")]
    trace: _Trace


def startup(environ: Mapping[str, str], scenario_folder: Path) -> Startup:
    """The settings and the scenarios, or ``ConfigError`` naming the file and the setting.

    Every startup check of data-model.md section 5 is made here, before anything is served.
    """
    settings = config.load(environ, scenario_folder)
    loaded = load_folder(
        scenario_folder,
        [provider.id for provider in settings.providers],
        configured_in=str(settings.path),
    )
    return Startup(config=settings, scenarios=loaded, active=loaded[settings.scenario])


def load_folder(
    scenario_folder: Path,
    provider_ids: Collection[str],
    *,
    configured_in: str = "the configuration",
) -> dict[str, Scenario]:
    """Every scenario of the folder by name, in name order, or ``ScenarioError``.

    ``provider_ids`` are the configured providers; ``configured_in`` says where, for messages.
    """
    names = config.scenario_names(scenario_folder)
    if not names:
        raise ScenarioError(f"{scenario_folder}: the scenario folder holds no scenario file")
    faults = list[str]()
    files = dict[str, _File]()
    for name in names:
        path = _path(scenario_folder, name)
        found = _file_faults(path)
        if isinstance(found, _File):
            files[name] = found
            found = _content_faults(found, provider_ids, configured_in)
        faults.extend(f"{path}: {fault}" for fault in found)

    loaded = dict[str, Scenario]()
    for name, file in files.items():
        source = file
        if file.trace.same_as is not None:
            fault = _same_as_fault(name, file.trace.same_as, names, files)
            if fault is not None:
                faults.append(f"{_path(scenario_folder, name)}: {fault}")
                continue
            source = files[file.trace.same_as]
        if source.trace.events:
            loaded[name] = Scenario(
                name=name,
                description=file.description,
                providers_without_key=file.providers_without_key,
                upload_reject=file.upload.reject,
                proposal=file.proposal,
                events=source.trace.events,
                cost=source.trace.cost,
            )
    if faults:
        raise ScenarioError("\n".join(faults))
    return loaded


def _path(scenario_folder: Path, name: str) -> Path:
    return scenario_folder / f"{name}{config.SCENARIO_SUFFIX}"


def _field(location: tuple[int | str, ...]) -> str:
    """``("trace", "events", 0, "at")`` as ``trace.events[0].at``."""
    name = ""
    for index, part in enumerate(location):
        if index == 1 and location[0] == "proposal" and not isinstance(part, str):
            continue  # The value of ``available`` that picked the proposal's model.
        name += f"[{part}]" if isinstance(part, int) else f".{part}" if name else part
    return name


def _file_faults(path: Path) -> _File | list[str]:
    """The file as its model, or what is wrong with it."""
    try:
        text = path.read_text(encoding="utf-8")
        json.loads(text)
    except OSError as exc:
        return [f"cannot be read: {exc}"]
    except ValueError as exc:
        return [f"is not valid JSON: {exc}"]
    try:
        return _File.model_validate_json(text)
    except ValidationError as exc:
        faults = list[str]()
        for error in exc.errors():
            name = _field(error["loc"]) or "the file"
            if error["type"] == "missing":
                faults.append(f"{name} is missing")
            elif error["type"] == "extra_forbidden":
                faults.append(f"{name} is unknown: there is no such field")
            else:
                message = error["msg"].replace("Input should be", "must be")
                faults.append(f"{name} {message}, got {error['input']!r}")
        return faults


def _content_faults(file: _File, provider_ids: Collection[str], configured_in: str) -> list[str]:
    """What the model of the file cannot say: the rules between its fields."""
    faults = list[str]()
    for index, provider_id in enumerate(file.providers_without_key):
        if provider_id not in provider_ids:
            faults.append(
                f"providers_without_key[{index}] is {provider_id!r}, not a provider of "
                f"{configured_in} ({', '.join(provider_ids)})"
            )
    trace = file.trace
    given = trace.model_fields_set
    if ("events" in given) == ("same_as" in given):
        faults.append("trace must hold either events or same_as, and not both")
    elif trace.same_as is not None:
        if "cost" in given:
            faults.append("trace.cost cannot be given with same_as: the cost is the other's")
    elif trace.events is not None:
        if "cost" not in given:
            faults.append("trace.cost is missing")
        faults.extend(_event_faults(trace.events, trace.cost))
    else:
        faults.append("trace.events must be a list of events or trace.same_as a name, got null")
    return faults


def _event_faults(events: tuple[TimedEvent, ...], cost: Cost | None) -> list[str]:
    faults = list[str]()
    ended_at: int | None = None
    item_ids = set[str]()
    phases = list[ScriptedPhase]()
    for index, timed in enumerate(events):
        name = f"trace.events[{index}]"
        event = timed.event
        if index > 0 and timed.at < events[index - 1].at:
            faults.append(
                f"{name}.at is {timed.at}, earlier than the event before it, "
                f"{events[index - 1].at}: events are in the order they are sent"
            )
        if ended_at is not None:
            faults.append(
                f"{name} comes after the ending event, trace.events[{ended_at}]: "
                "nothing follows the ending"
            )
        elif isinstance(event, ScriptedCompleted | ScriptedFailed | ScriptedCapped):
            ended_at = index
            if cost is None and not isinstance(event, ScriptedFailed):
                faults.append(
                    f"trace.cost is null, but {name}.event is {event.type!r}, which reports a cost"
                )
        if isinstance(event, ScriptedWall | ScriptedPortal | ScriptedLight):
            if event.id in item_ids:
                faults.append(f"{name}.event.id is {event.id!r}, the id of an earlier item")
            item_ids.add(event.id)
        if isinstance(event, ScriptedPhase):
            if event.position != len(phases) + 1:
                faults.append(
                    f"{name}.event.position is {event.position}, "
                    f"but this is phase {len(phases) + 1}"
                )
            if event.position > event.total or (phases and event.total != phases[0].total):
                faults.append(
                    f"{name}.event.total is {event.total}: every phase states the same total, "
                    "and none has a position above it"
                )
            phases.append(event)
        fault = _contract_fault(event, cost)
        if fault is not None:
            faults.append(f"{name}.event is not an event of the contract: {fault}")
    if ended_at is None:
        faults.append(
            "trace.events has no ending event: the last must be completed, failed or capped"
        )
    return faults


def _contract_fault(event: ScriptedEvent, cost: Cost | None) -> str | None:
    """None when the event, with what the player fills in, is an event of the contract."""
    filled: dict[str, object] = {
        key: {"x": 0, "y": 0} if isinstance(value, Position) else value for key, value in event
    }
    filled |= {"trace_id": "check", "seq": 1}
    if isinstance(event, ScriptedCompleted | ScriptedFailed | ScriptedCapped):
        filled |= {
            "counts": {"walls": 0, "portals": 0, "lights": 0},
            "elapsed_seconds": 0,
            "cost": None if cost is None else cost.model_dump(),
            "model": {"id": "check", "name": "check"},
        }
    try:
        contract.TraceEvent.model_validate(filled)
    except ValidationError as exc:
        if cost is None and not isinstance(event, ScriptedFailed):
            return None  # Reported once, as a missing cost.
        return "; ".join(f"{_field(error['loc'])} {error['msg']}" for error in exc.errors())
    return None


def _same_as_fault(name: str, other: str, names: list[str], files: dict[str, _File]) -> str | None:
    """None when ``other`` is another scenario with events of its own."""
    if other == name:
        return f"trace.same_as is {other!r}, this scenario itself"
    if other not in names:
        return f"trace.same_as is {other!r}, but the folder has no scenario of that name"
    if other not in files:
        return f"trace.same_as is {other!r}, whose file is refused"
    if files[other].trace.events is None:
        return (
            f"trace.same_as is {other!r}, which has no events of its own: "
            "name the scenario that holds the events"
        )
    return None
