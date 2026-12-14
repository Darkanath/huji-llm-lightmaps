"""The trace record (task T029; FR-058 to FR-061; data-model.md section 8).

One JSON Lines file per trace, ``<records_dir>/<start, UTC>-<trace id>.jsonl``, of the shape
of ``contracts/trace-record.schema.json``: a ``trace`` line, the ``model_call``,
``toolbox_call`` and ``commit`` lines in the order they happened, and a ``summary`` line. It
is written once, when the trace has ended: whole into a temporary file beside its place,
then renamed, so that a reader never finds half a record. A trace that never started has
none.

The lines are made from what the run kept (``trace/calls.py``), which holds no key, no image
data, none of a provider's words and nothing of the conversation; so neither does the record.
Times are the date of the start plus seconds of the injected clock. An amount of money is
text with six decimal places, so that nothing is lost to a float.

A ``toolbox_call`` line is written for every toolbox action of the model. The service's own
calls outside a step (the grid measurement, the export) are not kept by the run and have no
line yet.

**A trace of the team** is written as version 1.1.0 (orchestrated trace, task T050; its
data-model.md section 10): additions only, so that a reader of 1.0.0 still reads every line
it knows. The single agent's record is unchanged and stays 1.0.0. The team's record is, in
this order:

- ``trace``: as before, with ``agent``, ``segment_requested``, ``tiles``, ``roles`` (each
  agent's name, model, effort, prices and offered tools) and ``candidates_handed_over``. Its
  ``settings`` state the team's own cap and time limit and, under ``team``, the settings of
  ``[tracer.team]``; the single agent's ``step_limit`` and ``phases`` are left out.
- ``model_call`` and ``toolbox_call`` in the order they happened, each with its ``actor``; a
  model call to the model of its own agent, and with ``unusable_because`` when its answer
  was not acted on; a toolbox call with ``handed_over``. No ``commit`` line.
- ``brief``: the five texts, when the brief was written.
- ``conversation``, one for each begun, in order: its actor, its steps against its limit,
  the corrections it was sent, how it ended, what a reviewer sent back, and what its first
  ending was answered with when it had skipped something (``pushed_back``).
- ``item``, one for each operation that changed the map, in order: what was done, the items
  with where they lie, who did it at which step, and the reason.
- ``tile``, one for each: its outcome as known when the trace ended, its rounds, and which
  conversations failed it.
- ``summary``: as before, with the phases of the team, ``toolbox_calls`` counted per agent,
  per tile and per tool (the hand-over's calls apart), ``failed_tiles``,
  ``feed_lines_left_out`` and ``export_partial_because``. ``partial`` is true whenever an
  export of the trace is: for every ending but completed, and for a completed trace in
  which a tile failed, where ``export_partial_because`` is ``failed_tile`` (spec FR-051).

The reasons, the brief and what a reviewer sent back are the model's own words given through
actions, and are what the user was shown. A note, a model's text outside actions and a
provider's reasoning are not recorded.
"""

import json
import os
import tempfile
from collections import Counter
from collections.abc import Callable
from contextlib import suppress
from dataclasses import fields, is_dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, cast

from tracer.config import ModelSettings, Settings
from tracer.contract.models import PhaseStarted
from tracer.fixed import COST_DECIMAL_PLACES
from tracer.maps.proposal import GridMeasurement
from tracer.team.actor import Actor
from tracer.team.parts import AGENTS, HeldConversation
from tracer.trace.calls import Commit, ModelCall, ToolboxAction
from tracer.trace.items import Item, Operation

if TYPE_CHECKING:
    from tracer.trace.run import TraceRun

RECORD_VERSION: Final[str] = "1.0.0"
"""The version of the record's schema the single agent's lines are written to."""

TEAM_RECORD_VERSION: Final[str] = "1.1.0"
"""The version of the record's schema the lines of a trace of the team are written to."""

FAILED_TILE: Final[str] = "failed_tile"
"""Why an export is partial although the trace completed: a tile failed."""

type Line = dict[str, Any]


def money(amount: Decimal, currency: str) -> dict[str, str]:
    """The record's ``Money``: the amount as text with six places, rounded half up."""
    rounded = amount.quantize(Decimal(1).scaleb(-COST_DECIMAL_PLACES), rounding=ROUND_HALF_UP)
    return {"amount": f"{rounded:f}", "currency": currency}


def record_file_name(started: datetime, trace_id: str) -> str:
    """``<start, UTC, to the second>-<trace id>.jsonl``: records sort by when they began."""
    return f"{started:%Y%m%dT%H%M%SZ}-{trace_id}.jsonl"


def record_lines(run: "TraceRun") -> list[Line]:
    """Every line of the record of a trace that has ended."""
    started_wall, started_at, ended_at = run.started_wall, run.started_at, run.ended_at
    if started_wall is None or started_at is None:
        raise ValueError(f"trace {run.trace_id} has not started: it has no record")
    ending = run.ending
    if ended_at is None or ending is None:
        raise ValueError(f"trace {run.trace_id} has not ended: its record is not written yet")

    def at(seconds: float) -> str:
        moment = started_wall + timedelta(seconds=seconds - started_at)
        return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")

    settings, model, grid = run.settings, run.model, run.grid.grid
    if run.by_team:
        return _team_lines(run, at)
    lines: list[Line] = [
        {
            "type": "trace",
            "record_version": RECORD_VERSION,
            "trace_id": run.trace_id,
            "started_at": at(started_at),
            "source": run.source,
            "model": {
                "id": model.id,
                "name": run.model_name,
                "provider": model.provider_id,
                "gen_ai.request.model": model.provider_model,
            },
            "map": {
                "file_name": run.map.file_name,
                "width_px": run.map.width_px,
                "height_px": run.map.height_px,
                "working_width_px": run.grid.working_width_px,
                "working_height_px": run.grid.working_height_px,
            },
            "grid": {
                "columns": grid.columns,
                "rows": grid.rows,
                "cell_size_px": grid.cell_size_px,
                "crop_right_px": grid.crop_right_px,
                "crop_bottom_px": grid.crop_bottom_px,
            },
            "grid_measurement": _measurement(run.measurement),
            "settings": {
                "budget_cap": str(settings.budget_cap),
                "currency": settings.currency,
                "step_limit": settings.step_limit,
                "max_trace_seconds": settings.max_trace_seconds,
                "max_actions_per_step": settings.max_actions_per_step,
                "max_committed_items": settings.max_committed_items,
                "output_corrections": settings.output_corrections,
                "provider_retries": settings.provider_retries,
                "provider_retry_pause_seconds": settings.provider_retry_pause_seconds,
                "model_call_timeout_seconds": settings.model_call_timeout_seconds,
                "toolbox_call_timeout_seconds": settings.toolbox_call_timeout_seconds,
                "max_output_tokens": settings.max_output_tokens,
                "model_image_max_px": settings.model_image_max_px,
                "provider_reasoning": settings.provider_reasoning,
                "phases": [phase.name for phase in settings.phases],
                "effort": model.effort,
                "prices": {
                    "input": str(model.prices.input),
                    "cached_input": str(model.prices.cached_input),
                    "cache_write": str(model.prices.cache_write),
                    "output": str(model.prices.output),
                },
            },
        }
    ]

    # In the order they happened: a step's calls to the model, then the toolbox actions and
    # the commits of its answer as they were carried out.
    for kept in run.calls.in_order:
        if isinstance(kept, ModelCall):
            lines.append(_model_call(run, kept, at(kept.started)))
        elif isinstance(kept, ToolboxAction):
            lines.append(_toolbox_call(run, kept, at(kept.started)))
        else:
            lines.append(_commit(run, kept))

    summary: Line = {
        "type": "summary",
        "trace_id": run.trace_id,
        "ended_at": at(ended_at),
        "ending": ending.kind,
    }
    reason = run.reason()
    if reason is not None and ending.cause is not None:
        if reason.kind is not None:
            summary["reason_kind"] = reason.kind
        summary["cause"] = ending.cause.value
        summary["reason"] = reason.text
    counts = run.counts
    summary |= {
        "phases_reached": run.phases_reached,
        "phases_total": len(settings.phases),
        "steps": run.steps,
        "counts": {"walls": counts.walls, "portals": counts.portals, "lights": counts.lights},
        "elapsed_seconds": run.elapsed_seconds,
        "cost": money(run.cost.total, settings.currency),
        "partial": ending.kind != "completed",
    }
    if ending.kind != "completed":
        summary["partial_because"] = ending.kind
    summary["reader_went_away"] = ending.reader_went_away
    summary["geometry"] = _geometry(run)
    lines.append(summary)
    return lines


def write_record(run: "TraceRun") -> Path:
    """Write the record of a trace that has ended, and give the file's path.

    The lines go whole into a temporary file in the records folder, which is then renamed
    to the record's name. When that cannot be done the temporary file is removed and the
    error is raised: the caller logs it, and nothing else of the trace changes.
    """
    lines = record_lines(run)
    assert run.started_wall is not None
    folder = run.settings.records_dir
    target = folder / record_file_name(run.started_wall, run.trace_id)
    text = "".join(json.dumps(line, ensure_ascii=False, allow_nan=False) + "\n" for line in lines)
    handle, name = tempfile.mkstemp(dir=folder, prefix=f".{target.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.replace(name, str(target))
    except BaseException:
        with suppress(OSError):
            os.unlink(name)
        raise
    return target


def _point(point: tuple[float, float]) -> dict[str, float]:
    return {"x": point[0], "y": point[1]}


def _measurement(measurement: GridMeasurement | None) -> Line:
    """What was measured; only the status when nothing was."""
    if measurement is None:
        return {"status": "unavailable"}
    line: Line = {"status": measurement.status}
    if measurement.source is not None:
        line["source"] = measurement.source
    if measurement.cell_size_px is not None:
        line["cell_size_px"] = measurement.cell_size_px
    if measurement.origin_px is not None:
        line["origin_px"] = _point(measurement.origin_px)
    if measurement.offset_px is not None:
        line["offset_px"] = _point(measurement.offset_px)
    if measurement.offset_from_corner is not None:
        line["offset_from_corner"] = measurement.offset_from_corner
    if measurement.status == "found":
        line["confidence"] = measurement.confidence
    return line


def _model_call(run: "TraceRun", call: ModelCall, started_at: str) -> Line:
    return {
        "type": "model_call",
        "trace_id": run.trace_id,
        "step": call.step,
        "attempt": call.attempt,
        "phase": call.phase,
        "started_at": started_at,
        "duration_ms": round(call.duration_seconds * 1000),
        "outcome": call.outcome,
        "gen_ai.request.model": run.model.provider_model,
        "gen_ai.usage.input_tokens": call.usage.input_tokens,
        "gen_ai.usage.output_tokens": call.usage.output_tokens,
        "cached_input_tokens": call.usage.cached_input_tokens,
        "cache_write_tokens": call.usage.cache_write_tokens,
        "cost": money(call.cost, run.settings.currency),
    } | ({} if call.unusable_because is None else {"unusable_because": call.unusable_because})


def _toolbox_call(run: "TraceRun", call: ToolboxAction, started_at: str) -> Line:
    """One toolbox action of the model: the summaries are the ones the feed was sent."""
    line: Line = {
        "type": "toolbox_call",
        "trace_id": run.trace_id,
        "step": call.step,
        "tool": call.tool,
        "request_summary": call.request_summary,
        "outcome": call.outcome,
        "outcome_summary": call.outcome_summary,
    }
    if call.error_code is not None:
        line["error_code"] = call.error_code
    line["started_at"] = started_at
    line["duration_ms"] = round(call.duration_seconds * 1000)
    return line


def _commit(run: "TraceRun", commit: Commit) -> Line:
    line: Line = {
        "type": "commit",
        "trace_id": run.trace_id,
        "step": commit.step,
        "kind": commit.kind,
        "accepted": commit.accepted,
    }
    if commit.accepted:
        line["item_ids"] = list(commit.item_ids)
    elif commit.refusal is not None:
        line["refusal"] = commit.refusal
    return line


# --- a trace of the team (version 1.1.0) ------------------------------------------------------


def _actor(actor: Actor | None) -> Line:
    assert actor is not None, "every call of a trace of the team has its actor"
    line: Line = {"agent": actor.agent, "part": actor.part}
    if actor.tile is not None:
        line["tile"] = actor.tile
    if actor.round is not None:
        line["round"] = actor.round
    return line


def _plain(value: object) -> object:
    """A settings object as JSON: its numbers, texts and switches, an amount as text, a
    table as an object. A path is left out: it says where a file is, not what governed."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, tuple):
        return [_plain(part) for part in cast("tuple[object, ...]", value)]
    if is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: _plain(getattr(value, field.name))
            for field in fields(value)
            if not isinstance(getattr(value, field.name), Path)
        }
    return value


def _model(settings: Settings, model: ModelSettings) -> Line:
    names = {m.id: m.name for provider in settings.workspace.providers for m in provider.models}
    return {
        "id": model.id,
        "name": names[model.id],
        "provider": model.provider_id,
        "gen_ai.request.model": model.provider_model,
    }


def _prices(model: ModelSettings) -> Line:
    return {
        "input": str(model.prices.input),
        "cached_input": str(model.prices.cached_input),
        "cache_write": str(model.prices.cache_write),
        "output": str(model.prices.output),
    }


def _roles(run: "TraceRun") -> Line:
    """Each agent of the team: its configured name, its model with effort and prices, and
    the toolbox actions it is offered."""
    team = run.settings.team
    roles: Line = {}
    for agent in AGENTS:
        model = run.team_models[agent]
        if agent == "orchestrator":
            name = team.orchestrator.name
            tools: object = {
                "brief": list(team.orchestrator.tools_brief),
                "final_check": list(team.orchestrator.tools_final_check),
            }
        else:
            name, tools = team.role(agent).name, list(team.role(agent).tools)
        roles[agent] = {
            "name": name,
            "model": _model(run.settings, model),
            "effort": model.effort,
            "prices": _prices(model),
            "tools": tools,
        }
    return roles


def _where(item: Item) -> Line:
    if item.kind == "light":
        return {"id": item.id, "position": _point(item.position)}
    return {"id": item.id, "a": _point(item.a), "b": _point(item.b)}


def _item(run: "TraceRun", done: Operation) -> Line:
    """One operation that changed the map."""
    line: Line = {
        "type": "item",
        "trace_id": run.trace_id,
        "what": done.what,
        "actor": _actor(done.doer.actor),
        "step": done.doer.step,
    }
    if done.what == "placed":
        line["kind"] = done.items[0].kind
        line["items"] = [_where(item) for item in done.items]
    elif done.what == "changed":
        line["items"] = [
            _where(now) | {"was": {k: v for k, v in _where(was).items() if k != "id"}}
            for now, was in zip(done.items, done.before, strict=True)
        ]
    elif done.what == "opened":
        *pieces, portal = done.items
        line["wall"] = done.before[0].id
        line["pieces"] = [_where(piece) for piece in pieces]
        line["portal"] = _where(portal)
    else:
        line["items"] = [{"id": item.id} for item in done.items]
    if done.reason is not None:
        line["reason"] = done.reason
    return line


def _conversation(
    run: "TraceRun", held: HeldConversation, unusable: int, at: Callable[[float], str]
) -> Line:
    team = run.team
    assert team is not None
    # A correction follows every unusable answer but the one that ended the conversation.
    corrections = unusable - 1 if held.outcome == "unusable_output" else unusable
    line: Line = {
        "type": "conversation",
        "trace_id": run.trace_id,
        "actor": _actor(held.actor),
        "steps": held.steps,
        "step_limit": team.steps_of(held.actor),
        "corrections": corrections,
        "outcome": held.outcome,
        "started_at": at(held.started),
        "ended_at": at(held.ended),
    }
    if held.sent_back:
        line["sent_back"] = dict(held.sent_back)
    pushed = team.pushed_back.get(held.actor)
    if pushed is not None:
        # What its first ending was answered with (spec FR-019a).
        said: Line = {}
        if pushed.areas:
            said["not_seen_closely"] = {
                "areas": [
                    {"x": area.x, "y": area.y, "columns": area.columns, "rows": area.rows}
                    for area in pushed.areas
                ],
                "more": pushed.more_areas,
            }
        if pushed.near_misses:
            said["near_misses"] = {
                "ends": [
                    {
                        "wall": miss.wall,
                        "end": _point(miss.end),
                        "near": miss.near,
                        "distance": miss.distance,
                    }
                    for miss in pushed.near_misses
                ],
                "more": pushed.more_near_misses,
            }
        if pushed.unconnected:
            said["unconnected"] = {
                "ends": [
                    {end.kind: end.wall, "end": _point(end.end)} for end in pushed.unconnected
                ],
                "more": pushed.more_unconnected,
            }
        if pushed.doubles:
            said["doubles"] = {
                "pairs": [
                    {
                        "kind": double.kind,
                        "first": double.first,
                        "second": double.second,
                        "a": _point(double.a),
                        "b": _point(double.b),
                        "length": double.length,
                    }
                    for double in pushed.doubles
                ],
                "more": pushed.more_doubles,
            }
        line["pushed_back"] = said
    return line


def _counted(calls: list[ToolboxAction]) -> Line:
    def tile(call: ToolboxAction) -> str:
        assert call.actor is not None
        return "none" if call.actor.tile is None else str(call.actor.tile)

    def agent(call: ToolboxAction) -> str:
        assert call.actor is not None
        return call.actor.agent

    return {
        "total": len(calls),
        "by_agent": dict(Counter(agent(call) for call in calls)),
        "by_tile": dict(Counter(tile(call) for call in calls)),
        "by_tool": dict(Counter(call.tool for call in calls)),
    }


def _team_lines(run: "TraceRun", at: Callable[[float], str]) -> list[Line]:
    """Every line of the record of a trace of the team that has ended."""
    settings, model, grid, team = run.settings, run.model, run.grid.grid, run.team
    ending, started_at, ended_at = run.ending, run.started_at, run.ended_at
    assert ending is not None and started_at is not None and ended_at is not None
    governing = cast("Line", _plain(settings.team))
    for agent in AGENTS:
        del governing[agent]  # Each agent is stated under ``roles``.
    # The tiles are cut when the team begins; a trace that ended before that has none.
    tiles = () if team is None else team.tiles
    lines: list[Line] = [
        {
            "type": "trace",
            "record_version": TEAM_RECORD_VERSION,
            "trace_id": run.trace_id,
            "started_at": at(started_at),
            "source": run.source,
            "agent": "team",
            "segment_requested": run.segment_requested,
            "model": _model(settings, model),
            "roles": _roles(run),
            "candidates_handed_over": settings.team.hand_over_candidates,
            "map": {
                "file_name": run.map.file_name,
                "width_px": run.map.width_px,
                "height_px": run.map.height_px,
                "working_width_px": run.grid.working_width_px,
                "working_height_px": run.grid.working_height_px,
            },
            "grid": {
                "columns": grid.columns,
                "rows": grid.rows,
                "cell_size_px": grid.cell_size_px,
                "crop_right_px": grid.crop_right_px,
                "crop_bottom_px": grid.crop_bottom_px,
            },
            "tiles": [
                {
                    "number": tile.number,
                    "x": tile.x,
                    "y": tile.y,
                    "width": tile.width,
                    "height": tile.height,
                    "scale": tile.scale,
                }
                for tile in tiles
            ],
            "grid_measurement": _measurement(run.measurement),
            "settings": {
                "budget_cap": str(run.budget_cap),
                "currency": settings.currency,
                "max_trace_seconds": run.max_trace_seconds,
                "max_actions_per_step": settings.max_actions_per_step,
                "max_committed_items": settings.max_committed_items,
                "max_feed_lines": settings.max_feed_lines,
                "output_corrections": settings.output_corrections,
                "provider_retries": settings.provider_retries,
                "provider_retry_pause_seconds": settings.provider_retry_pause_seconds,
                "model_call_timeout_seconds": settings.model_call_timeout_seconds,
                "toolbox_call_timeout_seconds": settings.toolbox_call_timeout_seconds,
                "max_output_tokens": settings.max_output_tokens,
                "model_image_max_px": settings.model_image_max_px,
                "provider_reasoning": settings.provider_reasoning,
                "effort": model.effort,
                "prices": _prices(model),
                "team": governing,
            },
        }
    ]

    unusable: Counter[Actor] = Counter()
    for kept in run.calls.in_order:
        if isinstance(kept, ModelCall):
            assert kept.actor is not None
            line = _model_call(run, kept, at(kept.started))
            line["gen_ai.request.model"] = run.team_models[kept.actor.agent].provider_model
            line["actor"] = _actor(kept.actor)
            if kept.outcome == "unusable":
                unusable[kept.actor] += 1
            lines.append(line)
        elif isinstance(kept, ToolboxAction):
            line = _toolbox_call(run, kept, at(kept.started))
            line["actor"] = _actor(kept.actor)
            line["handed_over"] = kept.handed_over
            lines.append(line)

    failed_tiles: list[int] = []
    left_out = 0
    if team is not None:
        if team.brief is not None:
            brief = team.brief
            lines.append(
                {
                    "type": "brief",
                    "trace_id": run.trace_id,
                    "style": brief.style,
                    "walls": brief.walls,
                    "portals": brief.portals,
                    "lights": brief.lights,
                    "leave_out": brief.leave_out,
                }
            )
        lines.extend(
            _conversation(run, held, unusable[held.actor], at) for held in team.conversations
        )
        lines.extend(_item(run, done) for done in team.items.operations)
        for tile in team.tiles:
            progress = team.progress[tile.number]
            if progress.outcome == "failed":
                failed_tiles.append(tile.number)
            lines.append(
                {
                    "type": "tile",
                    "trace_id": run.trace_id,
                    "number": tile.number,
                    "outcome": progress.outcome,
                    "rounds": progress.rounds,
                    "failed_by": [
                        {"role": failure.role, "round": failure.round, "cause": failure.cause}
                        for failure in progress.failed_by
                    ],
                }
            )
        left_out = team.budget.left_out_total

    summary: Line = {
        "type": "summary",
        "trace_id": run.trace_id,
        "ended_at": at(ended_at),
        "ending": ending.kind,
    }
    reason = run.reason()
    if reason is not None and ending.cause is not None:
        if reason.kind is not None:
            summary["reason_kind"] = reason.kind
        summary["cause"] = ending.cause.value
        summary["reason"] = reason.text
    counts = run.counts
    phases = [event for event in run.events.events if isinstance(event, PhaseStarted)]
    summary |= {
        # The positions the trace reached, of the brief, each tile and the final check.
        "phases_reached": len({phase.position for phase in phases}),
        "phases_total": len(tiles) + 2,
        "steps": run.steps,
        "counts": {"walls": counts.walls, "portals": counts.portals, "lights": counts.lights},
        "elapsed_seconds": run.elapsed_seconds,
        "cost": money(run.cost.total, settings.currency),
        "partial": not run.export_complete,
    }
    if ending.kind != "completed":
        summary["partial_because"] = ending.kind
        summary["export_partial_because"] = ending.kind
    elif failed_tiles:
        # Completed, and partial all the same (spec FR-051): ``failed_tiles`` names them.
        summary["export_partial_because"] = FAILED_TILE
    summary["reader_went_away"] = ending.reader_went_away
    summary["toolbox_calls"] = {
        "asked_for": _counted([call for call in run.calls.toolbox if not call.handed_over]),
        "handed_over": _counted([call for call in run.calls.toolbox if call.handed_over]),
    }
    summary["failed_tiles"] = failed_tiles
    summary["feed_lines_left_out"] = left_out
    summary["geometry"] = _geometry(run)
    lines.append(summary)
    return lines


def _geometry(run: "TraceRun") -> Line:
    return {
        "walls": [
            {"id": item.id, "a": _point(item.a), "b": _point(item.b)} for item in run.placed.walls
        ],
        "portals": [
            {"id": item.id, "a": _point(item.a), "b": _point(item.b)} for item in run.placed.portals
        ],
        "lights": [
            {"id": item.id, "position": _point(item.position)} for item in run.placed.lights
        ],
    }
