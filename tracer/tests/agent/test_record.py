"""The minimal trace record (task T029; FR-058 to FR-061; data-model.md section 8;
contracts/trace-record.schema.json).

One JSON Lines file per trace, written once when the trace has ended, by a temporary file and
a rename: a ``trace`` line, then the ``model_call`` and ``commit`` lines in the order they
happened, then a ``summary`` line. Every line is checked against the schema.
"""

import json
import os
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from tests.replay.adapter import USAGE, Timed, ask, to_last_phase, turn
from tests.replay.clock import HandClock
from tests.replay.kit import FOUND, RunKit, build_run, play_run, until
from tests.replay.scripted import ScriptedModel
from tests.replay.service import (
    API,
    FAKE_KEY,
    REPOSITORY,
    Service,
    environ_with_keys,
    image_bytes,
    iter_sse,
    replay_entries,
    settings_for,
)
from tests.replay.toolbox import FakeToolbox
from tracer.adapters.base import ModelRequest, ModelTurn, ProviderFailure
from tracer.agent.actions import ToolRequest
from tracer.api.app import create_app
from tracer.contract.models import Failed, ToolCall
from tracer.maps.proposal import GridMeasurement
from tracer.store import Store
from tracer.toolbox import ToolboxUnreachable
from tracer.trace import record
from tracer.trace.calls import (
    CANCELLED,
    READER_WENT_AWAY,
    Calls,
    Commit,
    ModelCall,
    ToolboxAction,
)
from tracer.trace.cost import Usage, price
from tracer.trace.record import RECORD_VERSION, money, record_lines, write_record
from tracer.trace.run import TraceRun

SCHEMA = json.loads(
    (
        REPOSITORY / "specs" / "003-single-pass-trace" / "contracts" / "trace-record.schema.json"
    ).read_text(encoding="utf-8")
)
START = datetime(2026, 3, 4, 5, 6, 7, 250_000, tzinfo=UTC)
"""When every trace of these tests started, by the wall clock the run is given."""
FILE_NAME = "20260304T050607Z-trace-of-the-test.jsonl"

CELL = {"x": 0.0, "y": 0.0, "width": 1.0, "height": 1.0}

type Line = dict[str, Any]


def wall(item_id: str = "w1", x: float = 0.0) -> ToolRequest:
    item = {"id": item_id, "a": {"x": x, "y": 0.0}, "b": {"x": x + 1.0, "y": 0.0}}
    return ask("commit_walls", note="A note the record must not hold.", walls=[item])


def crop(x: float = 0.0) -> ToolRequest:
    region = {"x": x, "y": 0.0, "width": 1.0, "height": 1.0}
    return ask("crop_region", note="Another note the record must not hold.", region=region)


def fin() -> ToolRequest:
    return ask("finish", note="Done.")


def write(run: TraceRun) -> None:
    write_record(run)


def kit_for(
    tmp_path: Path,
    script: Any,
    *,
    measurement: GridMeasurement | None = FOUND,
    **changes: object,
) -> RunKit:
    """A run that writes its record with the real writer, started at ``START``."""
    return build_run(
        tmp_path,
        script,
        measurement=measurement,
        record=write,
        wall_clock=lambda: START,
        look_first=False,
        **changes,
    )


def files(kit: RunKit) -> list[str]:
    return sorted(path.name for path in kit.settings.records_dir.iterdir())


def lines_of(kit: RunKit) -> list[Line]:
    """The lines of the one record in the folder, each valid against the schema."""
    assert files(kit) == [FILE_NAME]
    text = (kit.settings.records_dir / FILE_NAME).read_text(encoding="utf-8")
    assert text.endswith("\n")
    lines: list[Line] = [json.loads(line) for line in text.splitlines()]
    validator = Draft202012Validator(SCHEMA)
    for line in lines:
        faults = [error.message for error in validator.iter_errors(line)]  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
        assert faults == [], (line, faults)
    return lines


def of(lines: list[Line], kind: str) -> list[Line]:
    return [line for line in lines if line["type"] == kind]


async def recorded(tmp_path: Path, script: Any, **changes: object) -> tuple[RunKit, list[Line]]:
    kit = kit_for(tmp_path, script, measurement=FOUND, **changes)
    await play_run(kit)
    return kit, lines_of(kit)


# --- the file ---------------------------------------------------------------------------------


async def test_one_file_is_written_named_by_the_start_and_the_trace(tmp_path: Path) -> None:
    kit, lines = await recorded(tmp_path, [turn(wall()), turn(fin())])

    assert files(kit) == [FILE_NAME]  # and no temporary file beside it
    assert [line["type"] for line in lines] == [
        "trace",
        "model_call",
        "commit",
        "model_call",
        "summary",
    ]
    assert {line["trace_id"] for line in lines} == {"trace-of-the-test"}


async def test_nothing_is_written_before_the_trace_has_ended(tmp_path: Path) -> None:
    kit = kit_for(tmp_path, [turn(wall()), Timed(10_000.0, turn(fin()))])
    kit.run.open()
    await until(lambda: len(kit.adapter.requests) == 2 and kit.adapter.in_flight == 1)

    assert files(kit) == []

    kit.run.stop(CANCELLED)
    await kit.run.wait()
    assert files(kit) == [FILE_NAME]


async def test_a_trace_that_never_started_has_no_record(tmp_path: Path) -> None:
    kit = kit_for(tmp_path, [turn(fin())])

    with pytest.raises(ValueError, match="not started"):
        write_record(kit.run)
    with pytest.raises(ValueError, match="not started"):
        record_lines(kit.run)

    assert files(kit) == []


async def test_a_trace_still_running_has_no_record(tmp_path: Path) -> None:
    kit = kit_for(tmp_path, [Timed(10_000.0, turn(fin()))])
    kit.run.open()
    await until(lambda: kit.adapter.in_flight == 1)

    with pytest.raises(ValueError, match="not ended"):
        record_lines(kit.run)

    kit.run.stop(CANCELLED)
    await kit.run.wait()


async def test_a_folder_that_is_gone_leaves_the_trace_as_it_ended(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    kit = kit_for(tmp_path, [turn(wall()), *to_last_phase(4), turn(fin())])
    kit.settings.records_dir.rmdir()

    await play_run(kit)

    assert kit.run.state == "completed" and kit.types[-1] == "completed"
    assert kit.run.committed.count == 1
    assert "was not written" in caplog.text
    assert not kit.settings.records_dir.exists()


async def test_a_record_that_cannot_be_put_in_place_leaves_no_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kit = kit_for(tmp_path, [turn(wall()), *to_last_phase(4), turn(fin())])

    def refuse(source: object, target: object) -> None:
        raise PermissionError("no")

    monkeypatch.setattr(record.os, "replace", refuse)

    await play_run(kit)

    assert kit.run.state == "completed"
    assert files(kit) == []


async def test_the_file_is_put_in_place_whole_by_a_rename(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kit = kit_for(tmp_path, [turn(wall()), turn(fin())])
    seen: list[tuple[str, str, int]] = []
    replace = os.replace

    def watched(source: str, target: str) -> None:
        lines = Path(source).read_text(encoding="utf-8").splitlines()
        seen.append((Path(source).parent.name, Path(target).name, len(lines)))
        assert Path(source).name != Path(target).name and not Path(target).exists()
        replace(source, target)

    monkeypatch.setattr(record.os, "replace", watched)

    await play_run(kit)

    # Written beside its final place, complete, then renamed: never half a record.
    assert seen == [(kit.settings.records_dir.name, FILE_NAME, 5)]
    assert files(kit) == [FILE_NAME]


# --- the trace line ---------------------------------------------------------------------------


async def test_the_trace_line_says_what_was_traced_and_under_which_settings(
    tmp_path: Path,
) -> None:
    kit, lines = await recorded(tmp_path, [turn(fin())])
    model = kit.settings.models[0]

    (line,) = of(lines, "trace")
    assert lines[0] is line
    assert line["record_version"] == RECORD_VERSION == "1.0.0"
    assert line["started_at"] == "2026-03-04T05:06:07.250Z"
    assert line["source"] == "screen"
    assert line["model"] == {
        "id": model.id,
        "name": "The model's name",
        "provider": model.provider_id,
        "gen_ai.request.model": model.provider_model,
    }
    assert line["map"] == {
        "file_name": "hall.png",
        "width_px": 400,
        "height_px": 300,
        "working_width_px": 400,
        "working_height_px": 300,
    }
    assert line["grid"] == {
        "columns": 4,
        "rows": 3,
        "cell_size_px": 100,
        "crop_right_px": 0,
        "crop_bottom_px": 0,
    }
    assert line["grid_measurement"] == {
        "status": "found",
        "source": "detected",
        "cell_size_px": 100.0,
        "origin_px": {"x": 0.0, "y": 0.0},
        "offset_px": {"x": 0.0, "y": 0.0},
        "offset_from_corner": False,
        "confidence": 0.9,
    }
    settings = line["settings"]
    assert settings["budget_cap"] == str(kit.settings.budget_cap)
    assert settings["currency"] == "USD"
    assert settings["step_limit"] == kit.settings.step_limit
    assert settings["max_trace_seconds"] == kit.settings.max_trace_seconds
    assert settings["provider_reasoning"] is kit.settings.provider_reasoning
    assert settings["effort"] == model.effort
    assert settings["prices"] == {
        "input": str(model.prices.input),
        "cached_input": str(model.prices.cached_input),
        "cache_write": str(model.prices.cache_write),
        "output": str(model.prices.output),
    }
    assert settings["phases"] == [phase.name for phase in kit.settings.phases]
    for name in (
        "max_actions_per_step",
        "max_committed_items",
        "output_corrections",
        "provider_retries",
        "provider_retry_pause_seconds",
        "model_call_timeout_seconds",
        "toolbox_call_timeout_seconds",
        "max_output_tokens",
        "model_image_max_px",
    ):
        assert settings[name] == getattr(kit.settings, name), name


async def test_a_grid_that_was_not_found_is_recorded_with_its_status_alone(
    tmp_path: Path,
) -> None:
    kit = kit_for(tmp_path, [turn(fin())], measurement=None)
    kit.toolbox.answer_next("propose_grids", ToolboxUnreachable("propose_grids: refused"))
    await play_run(kit)

    (line,) = of(lines_of(kit), "trace")

    assert line["grid_measurement"] == {"status": "unavailable"}


# --- the model calls --------------------------------------------------------------------------


async def test_each_model_call_has_its_step_time_tokens_and_cost(tmp_path: Path) -> None:
    used = Usage(input_tokens=2000, cached_input_tokens=300, cache_write_tokens=40, output_tokens=5)
    kit, lines = await recorded(
        tmp_path, [Timed(2.0, turn(wall())), Timed(3.0, turn(fin(), usage=used))]
    )
    model = kit.settings.models[0]

    first, second = of(lines, "model_call")

    assert first == {
        "type": "model_call",
        "trace_id": "trace-of-the-test",
        "step": 1,
        "attempt": 1,
        "phase": 1,
        "started_at": "2026-03-04T05:06:07.250Z",
        "duration_ms": 2000,
        "outcome": "answered",
        "gen_ai.request.model": model.provider_model,
        "gen_ai.usage.input_tokens": USAGE.input_tokens,
        "gen_ai.usage.output_tokens": USAGE.output_tokens,
        "cached_input_tokens": 0,
        "cache_write_tokens": 0,
        "cost": money(price(USAGE, model.prices), "USD"),
    }
    assert second["step"] == 2 and second["started_at"] == "2026-03-04T05:06:09.250Z"
    assert second["duration_ms"] == 3000
    assert second["gen_ai.usage.input_tokens"] == 2000
    assert second["gen_ai.usage.output_tokens"] == 5
    assert second["cached_input_tokens"] == 300 and second["cache_write_tokens"] == 40
    assert second["cost"] == money(price(used, model.prices), "USD")
    assert Decimal(second["cost"]["amount"]) > 0


async def test_a_retry_is_a_line_of_its_own_with_nothing_used(tmp_path: Path) -> None:
    kit, lines = await recorded(tmp_path, [ProviderFailure("unavailable"), turn(fin())])
    pause = kit.settings.provider_retry_pause_seconds

    failed, answered = of(lines, "model_call")

    assert (failed["step"], failed["attempt"], failed["outcome"]) == (1, 1, "unavailable")
    assert failed["gen_ai.usage.input_tokens"] == failed["gen_ai.usage.output_tokens"] == 0
    assert failed["cost"] == {"amount": "0.000000", "currency": "USD"}
    assert (answered["step"], answered["attempt"], answered["outcome"]) == (1, 2, "answered")
    started = datetime.fromisoformat(answered["started_at"])
    assert (started - START).total_seconds() == pause


async def test_an_abandoned_call_and_an_unusable_answer_are_recorded_as_such(
    tmp_path: Path,
) -> None:
    kit = kit_for(tmp_path, [turn(text="No action."), Timed(10_000.0, turn(fin()))])
    kit.run.open()
    await until(lambda: len(kit.adapter.requests) == 2 and kit.adapter.in_flight == 1)
    kit.run.stop(CANCELLED)
    await kit.run.wait()

    calls = of(lines_of(kit), "model_call")

    assert [(call["step"], call["outcome"]) for call in calls] == [
        (1, "unusable"),
        (2, "abandoned"),
    ]


# --- the commits ------------------------------------------------------------------------------


async def test_commits_are_recorded_accepted_or_refused_where_they_happened(
    tmp_path: Path,
) -> None:
    portal = {"id": "p1", "a": {"x": 0.25, "y": 1.0}, "b": {"x": 0.75, "y": 1.0}}
    script = [
        turn(wall("w1"), wall("w2", x=1.0)),
        turn(wall("w3", x=99.0)),
        turn(ask("commit_portals", note="A door.", portals=[portal]), fin()),
    ]
    kit, lines = await recorded(tmp_path, script)

    middle = [(line["type"], line["step"]) for line in lines[1:-1]]
    assert middle == [
        ("model_call", 1),
        ("commit", 1),
        ("commit", 1),
        ("model_call", 2),
        ("commit", 2),
        ("model_call", 3),
        ("commit", 3),
    ]
    first, second, refused, third = of(lines, "commit")
    assert first == {
        "type": "commit",
        "trace_id": "trace-of-the-test",
        "step": 1,
        "kind": "walls",
        "accepted": True,
        "item_ids": ["w1"],
    }
    assert second["item_ids"] == ["w2"]
    assert refused == {
        "type": "commit",
        "trace_id": "trace-of-the-test",
        "step": 2,
        "kind": "walls",
        "accepted": False,
        "refusal": kit.run.calls.commits[2].refusal,
    }
    assert "w3" in refused["refusal"]
    assert (third["kind"], third["accepted"], third["item_ids"]) == ("portals", True, ["p1"])


# --- the toolbox calls ------------------------------------------------------------------------


async def test_a_toolbox_call_has_its_tool_summaries_outcome_and_duration(tmp_path: Path) -> None:
    kit = kit_for(tmp_path, [Timed(2.0, turn(crop())), turn(fin())])
    kit.toolbox.delay_next("crop_region", 3.0)
    await play_run(kit)

    (line,) = of(lines_of(kit), "toolbox_call")

    kept = kit.run.calls.toolbox[0]
    assert line == {
        "type": "toolbox_call",
        "trace_id": "trace-of-the-test",
        "step": 1,
        "tool": "crop_region",
        "request_summary": kept.request_summary,
        "outcome": "succeeded",
        "outcome_summary": kept.outcome_summary,
        "started_at": "2026-03-04T05:06:09.250Z",
        "duration_ms": 3000,
    }
    # What the feed showed of the call, and nothing of the picture.
    (shown,) = kit.of(ToolCall)
    assert line["request_summary"] == shown.request_summary
    assert line["outcome_summary"] == shown.outcome_summary
    assert line["request_summary"] and line["outcome_summary"]


async def test_lines_are_in_the_order_things_happened_within_a_step(tmp_path: Path) -> None:
    script = [turn(crop(), wall("w1"), crop(1.0), wall("w2", x=1.0)), turn(crop(2.0), fin())]
    _, lines = await recorded(tmp_path, script)

    assert [(line["type"], line["step"]) for line in lines[1:-1]] == [
        ("model_call", 1),
        ("toolbox_call", 1),
        ("commit", 1),
        ("toolbox_call", 1),
        ("commit", 1),
        ("model_call", 2),
        ("toolbox_call", 2),
    ]


async def test_a_toolbox_call_that_failed_has_the_tools_error_code(tmp_path: Path) -> None:
    _, lines = await recorded(tmp_path, [turn(crop(), crop(99.0)), turn(fin())])

    succeeded, failed_call = of(lines, "toolbox_call")

    assert succeeded["outcome"] == "succeeded" and "error_code" not in succeeded
    assert failed_call["outcome"] == "failed"
    assert failed_call["error_code"] == "region_out_of_bounds"
    assert failed_call["tool"] == "crop_region" and failed_call["step"] == 1


async def test_a_toolbox_that_could_not_be_reached_is_recorded_as_unreachable(
    tmp_path: Path,
) -> None:
    kit = kit_for(tmp_path, [turn(crop()), turn(fin())])
    kit.toolbox.answer_next("crop_region", ToolboxUnreachable("crop_region: refused"))
    await play_run(kit)
    lines = lines_of(kit)

    (line,) = of(lines, "toolbox_call")

    assert line["outcome"] == "unreachable" and "error_code" not in line
    assert "refused" not in json.dumps(lines)
    assert of(lines, "summary")[0]["cause"] == "toolbox_unreachable"


async def test_a_toolbox_call_abandoned_by_a_stop_is_recorded_as_abandoned(
    tmp_path: Path,
) -> None:
    kit = kit_for(tmp_path, [turn(crop(), crop(1.0)), turn(fin())])
    kit.toolbox.delay_next("crop_region", 10_000.0)
    kit.run.open()
    await until(lambda: kit.toolbox.in_flight == 1)
    kit.run.stop(CANCELLED)
    await kit.run.wait()

    calls = of(lines_of(kit), "toolbox_call")

    # The one in flight; the one after it was never made and has no line.
    assert [(call["tool"], call["outcome"]) for call in calls] == [("crop_region", "abandoned")]


def test_the_kept_calls_know_the_order_they_were_added_in() -> None:
    calls = Calls()
    usage = Usage(input_tokens=1, cached_input_tokens=0, cache_write_tokens=0, output_tokens=1)
    first = ModelCall(1, 1, 1, 0.0, 1.0, "answered", usage, Decimal("0.1"))
    action = ToolboxAction(1, "crop_region", "asked", "succeeded", "given", 1.0, 0.5)
    commit = Commit(1, "walls", accepted=True, item_ids=("w1",))
    second = ModelCall(2, 1, 1, 2.0, 1.0, "answered", usage, Decimal("0.1"))

    for call in (first, action, commit, second):
        calls.add(call)

    assert calls.in_order == [first, action, commit, second]
    assert (calls.model, calls.toolbox, calls.commits) == ([first, second], [action], [commit])

    calls.last_answer_was_unusable()

    # The call that was changed is the one in its place, not the one first added.
    assert [getattr(call, "outcome", None) for call in calls.in_order] == [
        "answered",
        "succeeded",
        None,
        "unusable",
    ]
    assert calls.in_order[3] is calls.model[1]


# --- the summary ------------------------------------------------------------------------------


async def test_the_summary_of_a_completed_trace(tmp_path: Path) -> None:
    light = {"id": "l1", "position": {"x": 0.5, "y": 0.5}}
    script = [
        Timed(2.0, turn(wall("w1"))),
        Timed(3.0, turn(ask("commit_lights", note="A lamp.", lights=[light]))),
        *to_last_phase(),
        turn(fin()),
    ]
    kit, lines = await recorded(tmp_path, script)

    (summary,) = of(lines, "summary")

    assert lines[-1] is summary
    assert summary == {
        "type": "summary",
        "trace_id": "trace-of-the-test",
        "ended_at": "2026-03-04T05:06:12.250Z",
        "ending": "completed",
        # A completed trace has entered every phase: finish is accepted only in the last.
        "phases_reached": len(kit.settings.phases),
        "phases_total": len(kit.settings.phases),
        "steps": 7,
        "counts": {"walls": 1, "portals": 0, "lights": 1},
        "elapsed_seconds": 5.0,
        "cost": money(kit.run.cost.total, "USD"),
        "partial": False,
        "reader_went_away": False,
        "geometry": {
            "walls": [{"id": "w1", "a": {"x": 0.0, "y": 0.0}, "b": {"x": 1.0, "y": 0.0}}],
            "portals": [],
            "lights": [{"id": "l1", "position": {"x": 0.5, "y": 0.5}}],
        },
    }
    assert Decimal(summary["cost"]["amount"]) == sum(
        Decimal(call["cost"]["amount"]) for call in of(lines, "model_call")
    )


async def test_the_summary_of_a_failed_trace_has_the_reason_and_the_finer_cause(
    tmp_path: Path,
) -> None:
    def forever(request: ModelRequest) -> ModelTurn:
        return turn(ask("crop_region", note="Looking.", region=CELL))

    kit, lines = await recorded(tmp_path, forever, step_limit=2)

    (summary,) = of(lines, "summary")
    (event,) = kit.of(Failed)
    assert summary["ending"] == "failed"
    # The screen is told the contract's kind; the record keeps the finer cause beside it.
    assert summary["reason_kind"] == event.reason_kind == "invalid_model_output"
    assert summary["cause"] == "step_limit"
    assert summary["reason"] == event.reason == "The trace took more than the 2 steps allowed."
    assert summary["partial"] is True and summary["partial_because"] == "failed"
    assert summary["steps"] == 2


async def test_the_summary_of_a_capped_trace(tmp_path: Path) -> None:
    kit, lines = await recorded(tmp_path, [turn(wall()), turn(fin())], budget_cap="0.0001")

    (summary,) = of(lines, "summary")
    assert summary["ending"] == "capped"
    assert summary["cause"] == "cap" and "reason_kind" not in summary
    assert summary["reason"] == "The trace reached its budget of 0.0001 USD."
    assert summary["partial"] is True and summary["partial_because"] == "capped"
    assert kit.run.committed.count == 0 and summary["geometry"]["walls"] == []


@pytest.mark.parametrize(
    ("ending", "went_away"), [(CANCELLED, False), (READER_WENT_AWAY, True)], ids=["cancel", "gone"]
)
async def test_the_summary_of_a_cancelled_trace_says_whether_the_reader_went_away(
    tmp_path: Path, ending: Any, went_away: bool
) -> None:
    kit = kit_for(tmp_path, [turn(wall()), Timed(10_000.0, turn(fin()))])
    kit.run.open()
    await until(lambda: len(kit.adapter.requests) == 2 and kit.adapter.in_flight == 1)
    kit.run.stop(ending)
    await kit.run.wait()

    (summary,) = of(lines_of(kit), "summary")

    assert summary["ending"] == "cancelled"
    assert summary["reader_went_away"] is went_away
    assert summary["partial"] is True and summary["partial_because"] == "cancelled"
    assert "reason" not in summary and "cause" not in summary and "reason_kind" not in summary
    assert summary["counts"] == {"walls": 1, "portals": 0, "lights": 0}
    assert [wall["id"] for wall in summary["geometry"]["walls"]] == ["w1"]


# --- what a record never holds ----------------------------------------------------------------


async def test_a_record_holds_no_key_no_image_and_nothing_of_the_conversation(
    tmp_path: Path,
) -> None:
    script = [
        turn(crop(), wall(), text="Words of the model.", reasoning="Thoughts of the model."),
        ProviderFailure("unavailable"),
        turn(fin()),
    ]
    kit, _ = await recorded(tmp_path, script)

    text = (kit.settings.records_dir / FILE_NAME).read_text(encoding="utf-8")

    for absent in (
        FAKE_KEY,
        "A note the record must not hold.",
        "Another note the record must not hold.",
        "Words of the model.",
        "Thoughts of the model.",
        "You trace maps.",  # the system prompt of these tests
        "img-",
        "key_variable",
        "iVBOR",  # a PNG, in base64
    ):
        assert absent not in text, absent


@pytest.mark.parametrize(
    ("amount", "text"),
    [
        (Decimal("0"), "0.000000"),
        (Decimal("12"), "12.000000"),
        (Decimal("0.0000004"), "0.000000"),
        (Decimal("0.0000005"), "0.000001"),
        (Decimal("1.2345678901"), "1.234568"),
        (Decimal("1E-7"), "0.000000"),
        (Decimal("1234567.5"), "1234567.500000"),
    ],
)
def test_an_amount_is_text_with_six_places(amount: Decimal, text: str) -> None:
    assert money(amount, "USD") == {"amount": text, "currency": "USD"}


# --- through the service ----------------------------------------------------------------------


async def test_the_service_writes_a_record_for_each_trace_that_started(tmp_path: Path) -> None:
    clock = HandClock()
    entries, _ = replay_entries(ScriptedModel(), clock)
    settings = settings_for(tmp_path, entries, prompts_dir=None)
    store = Store(tmp_path / "store")
    app = create_app(
        settings, environ_with_keys(), entries, FakeToolbox(store, clock), clock, store=store
    )
    async with Service(app) as service, service.client() as http:
        submitted = await http.post(
            f"{API}/maps", params={"filename": "hall.png"}, content=image_bytes(400, 300)
        )
        map_id = submitted.json()["map_id"]
        await http.put(f"{API}/maps/{map_id}/grid", json={"columns": 4, "crop_consent": False})
        body = {"map_id": map_id, "model_id": "claude-haiku"}

        # A trace cancelled before its stream was opened never started: no record.
        never = await http.post(f"{API}/traces", json=body)
        await http.post(f"{API}/traces/{never.json()['trace_id']}/cancel")
        async with http.stream("GET", never.json()["events_url"]) as response:
            assert [item.data["type"] async for item in iter_sse(response)] == ["cancelled"]
        assert list(settings.records_dir.iterdir()) == []

        started = await http.post(f"{API}/traces", json=body)
        trace_id = started.json()["trace_id"]
        async with http.stream("GET", started.json()["events_url"]) as response:
            events = [item.data async for item in iter_sse(response)]

    assert events[-1]["type"] == "completed"
    (path,) = settings.records_dir.iterdir()
    assert path.name.endswith(f"Z-{trace_id}.jsonl")
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    validator = Draft202012Validator(SCHEMA)
    assert all(validator.is_valid(line) for line in lines)  # pyright: ignore[reportUnknownMemberType]
    assert lines[0]["type"] == "trace" and lines[0]["trace_id"] == trace_id
    assert lines[-1]["ending"] == "completed"
    assert lines[-1]["counts"] == events[-1]["counts"]
    assert lines[-1]["elapsed_seconds"] == events[-1]["elapsed_seconds"]
    assert float(lines[-1]["cost"]["amount"]) == events[-1]["cost"]["amount"]
    placed = [e["id"] for e in events if e["type"].endswith("_placed")]
    geometry = lines[-1]["geometry"]
    assert sorted(placed) == sorted(
        item["id"] for kind in ("walls", "portals", "lights") for item in geometry[kind]
    )
