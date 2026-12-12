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
"""

import json
import os
import tempfile
from contextlib import suppress
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

from tracer.fixed import COST_DECIMAL_PLACES
from tracer.maps.proposal import GridMeasurement
from tracer.trace.calls import Commit, ModelCall, ToolboxAction

if TYPE_CHECKING:
    from tracer.trace.run import TraceRun

RECORD_VERSION: Final[str] = "1.0.0"
"""The version of the record's schema these lines are written to."""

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
    summary["geometry"] = {
        "walls": [
            {"id": item.id, "a": _point(item.a), "b": _point(item.b)}
            for item in run.committed.walls
        ],
        "portals": [
            {"id": item.id, "a": _point(item.a), "b": _point(item.b)}
            for item in run.committed.portals
        ],
        "lights": [
            {"id": item.id, "position": _point(item.position)} for item in run.committed.lights
        ],
    }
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
    }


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
