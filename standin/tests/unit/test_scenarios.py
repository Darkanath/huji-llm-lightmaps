"""The scenario file model (data-model.md, section 4 "Scenario") and the startup checks.

A scenario is data: the tests write small files into a temporary folder. Every refusal must
name the file at fault. The last tests read the committed ``standin/scenarios`` folder.
"""

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from standin import config, scenarios

REPOSITORY = Path(__file__).resolve().parents[3]
COMMITTED_FOLDER = REPOSITORY / "standin" / "scenarios"
COMMITTED_CONFIG = REPOSITORY / "config" / "lightmaps.toml"

PROVIDERS = ("first", "second")

type File = dict[str, Any]


def position(u: float, v: float, snap: int = 1) -> dict[str, float]:
    return {"u": u, "v": v, "snap": snap}


def valid() -> File:
    """A small scenario that loads: every kind of event once."""
    return {
        "description": "A short trace for the tests.",
        "providers_without_key": [],
        "upload": {"reject": None},
        "proposal": {"available": True, "source": "detected", "cell_px": 50},
        "trace": {
            "events": [
                {
                    "at": 0,
                    "event": {"type": "phase_started", "name": "One", "position": 1, "total": 2},
                },
                {"at": 0.1, "event": {"type": "reasoning", "text": "Looking."}},
                {
                    "at": 0.2,
                    "event": {
                        "type": "tool_call",
                        "tool": "a_tool",
                        "request_summary": "asked",
                        "outcome": "failed",
                        "outcome_summary": "refused",
                    },
                },
                {
                    "at": 0.3,
                    "event": {
                        "type": "wall_placed",
                        "id": "w1",
                        "a": position(0, 0),
                        "b": position(1, 0.5, 2),
                    },
                },
                {
                    "at": 0.5,
                    "event": {"type": "phase_started", "name": "Two", "position": 2, "total": 2},
                },
                {
                    "at": 0.5,
                    "event": {
                        "type": "portal_placed",
                        "id": "p1",
                        "a": position(0.25, 1, 4),
                        "b": position(0.5, 1, 2),
                    },
                },
                {
                    "at": 0.8,
                    "event": {
                        "type": "light_placed",
                        "id": "l1",
                        "position": position(0.5, 0.5, 2),
                    },
                },
                {"at": 1, "event": {"type": "completed"}},
            ],
            "cost": {"amount": 0.25, "currency": "USD"},
        },
    }


def folder_of(tmp_path: Path, **files: File | str) -> Path:
    """A scenario folder; a keyword's name is a file's name with ``_`` for ``-``."""
    folder = tmp_path / "scenarios"
    folder.mkdir(exist_ok=True)
    for name, content in files.items():
        text = content if isinstance(content, str) else json.dumps(content)
        (folder / f"{name.replace('_', '-')}.json").write_text(text, encoding="utf-8")
    return folder


def refusal(tmp_path: Path, file: File | str, **others: File) -> str:
    """The message loading stops with when ``broken.json`` holds ``file``."""
    folder = folder_of(tmp_path, broken=file, **others)
    with pytest.raises(scenarios.ScenarioError) as raised:
        scenarios.load_folder(folder, PROVIDERS)
    message = str(raised.value)
    assert str(folder / "broken.json") in message
    return message


def events(file: File) -> list[dict[str, Any]]:
    return file["trace"]["events"]


# A file that can be used


def test_every_field_of_a_scenario_is_read(tmp_path: Path) -> None:
    file = valid()
    file["providers_without_key"] = ["second"]
    file["upload"]["reject"] = "not_an_image"

    loaded = scenarios.load_folder(folder_of(tmp_path, sample=file), PROVIDERS)

    assert list(loaded) == ["sample"]
    scenario = loaded["sample"]
    assert scenario.name == "sample"
    assert scenario.description == "A short trace for the tests."
    assert scenario.providers_without_key == ("second",)
    assert scenario.upload_reject == "not_an_image"
    assert scenario.proposal == scenarios.ProposalAvailable(
        available=True, source="detected", cell_px=50
    )
    assert scenario.cost == scenarios.Cost(amount=0.25, currency="USD")
    assert [timed.at for timed in scenario.events] == [0, 0.1, 0.2, 0.3, 0.5, 0.5, 0.8, 1]
    assert [timed.event.type for timed in scenario.events] == [
        "phase_started",
        "reasoning",
        "tool_call",
        "wall_placed",
        "phase_started",
        "portal_placed",
        "light_placed",
        "completed",
    ]


def test_an_events_fields_are_those_of_the_file(tmp_path: Path) -> None:
    scenario = scenarios.load_folder(folder_of(tmp_path, sample=valid()), PROVIDERS)["sample"]
    phase, reasoning, tool_call, wall, _, portal, light, ending = (
        timed.event for timed in scenario.events
    )

    assert isinstance(phase, scenarios.ScriptedPhase)
    assert (phase.name, phase.position, phase.total) == ("One", 1, 2)
    assert isinstance(reasoning, scenarios.ScriptedReasoning)
    assert reasoning.text == "Looking."
    assert isinstance(tool_call, scenarios.ScriptedToolCall)
    assert (tool_call.tool, tool_call.request_summary) == ("a_tool", "asked")
    assert (tool_call.outcome, tool_call.outcome_summary) == ("failed", "refused")
    assert isinstance(wall, scenarios.ScriptedWall)
    assert wall.id == "w1"
    assert wall.a == scenarios.Position(u=0, v=0, snap=1)
    assert wall.b == scenarios.Position(u=1, v=0.5, snap=2)
    assert isinstance(portal, scenarios.ScriptedPortal)
    assert (portal.id, portal.a.u, portal.b.snap) == ("p1", 0.25, 2)
    assert isinstance(light, scenarios.ScriptedLight)
    assert (light.id, light.position) == ("l1", scenarios.Position(u=0.5, v=0.5, snap=2))
    assert isinstance(ending, scenarios.ScriptedCompleted)


def test_a_scenario_cannot_be_changed(tmp_path: Path) -> None:
    scenario = scenarios.load_folder(folder_of(tmp_path, sample=valid()), PROVIDERS)["sample"]

    with pytest.raises(AttributeError):
        scenario.description = "Other"  # pyright: ignore[reportAttributeAccessIssue]
    with pytest.raises(ValueError, match="frozen"):
        scenario.events[0].at = 0.5  # pyright: ignore[reportAttributeAccessIssue]
    assert isinstance(scenario.events, tuple)


def test_a_scenarios_name_is_its_files_name(tmp_path: Path) -> None:
    folder = folder_of(tmp_path, no_key=valid(), success=valid())
    (folder / "notes.txt").write_text("not a scenario", encoding="utf-8")

    loaded = scenarios.load_folder(folder, PROVIDERS)

    assert sorted(loaded) == ["no-key", "success"]
    assert loaded["no-key"].name == "no-key"


def test_a_proposal_may_be_unavailable_with_a_reason(tmp_path: Path) -> None:
    file = valid()
    file["proposal"] = {"available": False, "reason": "No grid could be found."}

    scenario = scenarios.load_folder(folder_of(tmp_path, sample=file), PROVIDERS)["sample"]

    assert scenario.proposal == scenarios.ProposalUnavailable(
        available=False, reason="No grid could be found."
    )


@pytest.mark.parametrize("ending", ["failed", "capped"])
def test_a_trace_may_end_partway(tmp_path: Path, ending: str) -> None:
    file = valid()
    reasons = {"reason": "It stopped."} | (
        {"reason_kind": "provider_error"} if ending == "failed" else {}
    )
    events(file)[-1]["event"] = {"type": ending, **reasons}

    scenario = scenarios.load_folder(folder_of(tmp_path, sample=file), PROVIDERS)["sample"]

    assert scenario.events[-1].event.type == ending


def test_a_failed_trace_may_report_no_cost(tmp_path: Path) -> None:
    file = valid()
    events(file)[-1]["event"] = {"type": "failed", "reason_kind": "x", "reason": "It stopped."}
    file["trace"]["cost"] = None

    scenario = scenarios.load_folder(folder_of(tmp_path, sample=file), PROVIDERS)["sample"]

    assert scenario.cost is None


# Positions


@pytest.mark.parametrize(
    ("u", "v", "snap", "columns", "rows", "expected"),
    [
        (0, 0, 1, 40, 30, (0, 0)),
        (1, 1, 1, 40, 30, (40, 30)),
        (0.5, 0.5, 1, 40, 30, (20, 15)),
        (0.5, 0.5, 2, 7, 5, (3.5, 2.5)),
        (0.3, 0.7, 1, 10, 10, (3, 7)),
        (0.33, 0.66, 4, 10, 10, (3.25, 6.5)),
        (0.999, 0.001, 1, 3, 3, (3, 0)),
        (0.125, 0.875, 8, 1, 1, (0.125, 0.875)),
    ],
)
def test_a_position_is_scaled_to_the_grid_and_snapped(
    u: float, v: float, snap: int, columns: int, rows: int, expected: tuple[float, float]
) -> None:
    assert scenarios.Position(u=u, v=v, snap=snap).in_grid(columns, rows) == expected


@pytest.mark.parametrize(("columns", "rows"), [(1, 1), (3, 200), (60, 1), (37, 23)])
def test_a_position_always_lies_inside_the_grid(columns: int, rows: int) -> None:
    for step in range(101):
        for snap in (1, 2, 3, 4, 8):
            x, y = scenarios.Position(u=step / 100, v=1 - step / 100, snap=snap).in_grid(
                columns, rows
            )
            assert 0 <= x <= columns
            assert 0 <= y <= rows
            assert (x * snap).is_integer()
            assert (y * snap).is_integer()


# Files that are refused


def test_a_file_that_is_not_json_is_named(tmp_path: Path) -> None:
    assert "JSON" in refusal(tmp_path, "{not json")


@pytest.mark.parametrize(
    ("keys", "named"),
    [
        ((), "note"),
        (("upload",), "upload.note"),
        (("proposal",), "proposal.note"),
        (("trace",), "trace.note"),
        (("trace", "cost"), "trace.cost.note"),
        (("trace", "events", 1), "trace.events[1].note"),
        (("trace", "events", 1, "event"), "trace.events[1].event"),
        (("trace", "events", 3, "event", "a"), "trace.events[3].event"),
    ],
)
def test_an_unknown_field_is_refused(
    tmp_path: Path, keys: tuple[str | int, ...], named: str
) -> None:
    file = valid()
    target: Any = file
    for key in keys:
        target = target[key]
    target["note"] = "x"

    message = refusal(tmp_path, file)

    assert named in message
    assert "note" in message


def test_a_fault_in_an_event_is_reported_once(tmp_path: Path) -> None:
    file = valid()
    events(file)[3]["event"]["a"]["u"] = 1.5

    message = refusal(tmp_path, file)

    assert message.count("\n") == 0
    assert "trace.events[3].event.wall_placed.a.u" in message
    assert "1.5" in message


def test_the_name_is_not_a_field_of_the_file(tmp_path: Path) -> None:
    file = valid()
    file["name"] = "other"

    assert "name" in refusal(tmp_path, file)


@pytest.mark.parametrize(
    "field", ["description", "providers_without_key", "upload", "proposal", "trace"]
)
def test_a_missing_field_is_refused(tmp_path: Path, field: str) -> None:
    file = valid()
    del file[field]

    message = refusal(tmp_path, file)

    assert field in message
    assert "missing" in message


@pytest.mark.parametrize("at", [-0.1, 1.01, 2, "0.5", None])
def test_an_at_outside_0_to_1_is_refused(tmp_path: Path, at: object) -> None:
    file = valid()
    events(file)[1]["at"] = at

    assert "trace.events[1].at" in refusal(tmp_path, file)


def test_events_out_of_order_are_refused(tmp_path: Path) -> None:
    file = valid()
    events(file)[2]["at"] = 0.05

    message = refusal(tmp_path, file)

    assert "trace.events[2].at" in message
    assert "0.05" in message


def test_a_trace_with_no_ending_event_is_refused(tmp_path: Path) -> None:
    file = valid()
    del events(file)[-1]

    message = refusal(tmp_path, file)

    assert "trace.events" in message
    assert "ending" in message


def test_a_trace_with_no_events_is_refused(tmp_path: Path) -> None:
    file = valid()
    file["trace"]["events"] = []

    assert "trace.events" in refusal(tmp_path, file)


def test_an_event_after_the_ending_is_refused(tmp_path: Path) -> None:
    file = valid()
    events(file).append({"at": 1, "event": {"type": "reasoning", "text": "Too late."}})

    message = refusal(tmp_path, file)

    assert "trace.events[8]" in message
    assert "ending" in message


def test_a_second_ending_is_refused(tmp_path: Path) -> None:
    file = valid()
    events(file).append({"at": 1, "event": {"type": "completed"}})

    assert "trace.events[8]" in refusal(tmp_path, file)


def test_cancelled_cannot_be_scripted(tmp_path: Path) -> None:
    file = valid()
    events(file)[-1]["event"] = {"type": "cancelled"}

    assert "trace.events[7].event" in refusal(tmp_path, file)


@pytest.mark.parametrize(
    "filled_in", ["trace_id", "seq", "counts", "elapsed_seconds", "cost", "model"]
)
def test_what_the_player_fills_in_cannot_be_scripted(tmp_path: Path, filled_in: str) -> None:
    file = valid()
    events(file)[-1]["event"][filled_in] = 1

    message = refusal(tmp_path, file)

    assert "trace.events[7].event" in message
    assert filled_in in message


@pytest.mark.parametrize(
    ("index", "field", "value"),
    [
        (3, "a", {"x": 1, "y": 1}),
        (3, "a", position(1.5, 0)),
        (3, "b", position(0, -0.1)),
        (3, "b", position(0, 0, 0)),
        (3, "b", {"u": 0, "v": 0}),
        (6, "position", position(0, 0, 1.5)),  # pyright: ignore[reportArgumentType]
        (2, "outcome", "skipped"),
        (0, "position", 0),
        (0, "total", "2"),
        (1, "text", 5),
    ],
)
def test_an_event_that_breaks_its_model_is_refused(
    tmp_path: Path, index: int, field: str, value: object
) -> None:
    file = valid()
    events(file)[index]["event"][field] = value

    message = refusal(tmp_path, file)

    assert f"trace.events[{index}].event" in message
    assert field in message


def test_an_unknown_event_type_is_refused(tmp_path: Path) -> None:
    file = valid()
    events(file)[1]["event"] = {"type": "thinking", "text": "x"}

    assert "trace.events[1].event" in refusal(tmp_path, file)


def test_an_item_id_used_twice_is_refused(tmp_path: Path) -> None:
    file = valid()
    events(file)[5]["event"]["id"] = "w1"

    message = refusal(tmp_path, file)

    assert "trace.events[5].event.id" in message
    assert "'w1'" in message


@pytest.mark.parametrize(
    ("index", "field", "value"),
    [(4, "position", 1), (4, "position", 3), (4, "total", 3), (0, "position", 2)],
)
def test_phases_out_of_step_are_refused(tmp_path: Path, index: int, field: str, value: int) -> None:
    file = valid()
    events(file)[index]["event"][field] = value

    assert f"trace.events[{index}].event.{field}" in refusal(tmp_path, file)


@pytest.mark.parametrize("ending", ["completed", "capped"])
def test_an_ending_that_reports_a_cost_needs_one(tmp_path: Path, ending: str) -> None:
    file = valid()
    events(file)[-1]["event"] = {"type": ending} | (
        {"reason": "The budget was reached."} if ending == "capped" else {}
    )
    file["trace"]["cost"] = None

    assert "trace.cost" in refusal(tmp_path, file)


def test_a_trace_with_events_states_its_cost(tmp_path: Path) -> None:
    file = valid()
    del file["trace"]["cost"]

    assert "trace.cost" in refusal(tmp_path, file)


@pytest.mark.parametrize(
    "cost",
    [{"amount": -1, "currency": "USD"}, {"amount": 1, "currency": "usd"}, {"amount": 1}, 0.42],
)
def test_a_cost_is_an_amount_with_a_currency(tmp_path: Path, cost: object) -> None:
    file = valid()
    file["trace"]["cost"] = cost

    assert "trace.cost" in refusal(tmp_path, file)


@pytest.mark.parametrize(
    ("proposal", "named"),
    [
        ({"available": True, "source": "guessed", "cell_px": 50}, "proposal"),
        ({"available": True, "source": "detected"}, "cell_px"),
        ({"available": True, "source": "detected", "cell_px": 0}, "cell_px"),
        ({"available": True, "source": "detected", "cell_px": 50.5}, "cell_px"),
        ({"available": False}, "reason"),
        ({"available": False, "reason": ""}, "reason"),
        ({"source": "detected", "cell_px": 50}, "proposal"),
    ],
)
def test_a_proposal_that_breaks_its_model_is_refused(
    tmp_path: Path, proposal: dict[str, object], named: str
) -> None:
    file = valid()
    file["proposal"] = proposal

    message = refusal(tmp_path, file)

    assert "proposal" in message
    assert named in message


@pytest.mark.parametrize("reject", ["trace_running", "anything", "", 1])
def test_an_upload_is_rejected_only_with_a_kind_of_submitting_a_map(
    tmp_path: Path, reject: object
) -> None:
    file = valid()
    file["upload"]["reject"] = reject

    assert "upload.reject" in refusal(tmp_path, file)


@pytest.mark.parametrize(
    "reject", ["format_not_accepted", "file_too_large", "dimension_too_large", "not_an_image"]
)
def test_an_upload_may_be_rejected_with_each_kind(tmp_path: Path, reject: str) -> None:
    file = valid()
    file["upload"]["reject"] = reject

    loaded = scenarios.load_folder(folder_of(tmp_path, sample=file), PROVIDERS)

    assert loaded["sample"].upload_reject == reject


def test_a_provider_that_is_not_configured_is_refused(tmp_path: Path) -> None:
    file = valid()
    file["providers_without_key"] = ["first", "third"]

    message = refusal(tmp_path, file)

    assert "providers_without_key[1]" in message
    assert "'third'" in message
    assert "first, second" in message


def test_an_empty_folder_is_refused(tmp_path: Path) -> None:
    folder = folder_of(tmp_path)

    with pytest.raises(scenarios.ScenarioError) as raised:
        scenarios.load_folder(folder, PROVIDERS)

    assert str(folder) in str(raised.value)


def test_a_folder_that_does_not_exist_is_refused(tmp_path: Path) -> None:
    with pytest.raises(scenarios.ScenarioError) as raised:
        scenarios.load_folder(tmp_path / "absent", PROVIDERS)

    assert str(tmp_path / "absent") in str(raised.value)


def test_every_broken_file_is_reported_at_once(tmp_path: Path) -> None:
    first, second = valid(), valid()
    first["note"] = 1
    del events(second)[-1]
    folder = folder_of(tmp_path, one=first, two=second, three=valid())

    with pytest.raises(scenarios.ScenarioError) as raised:
        scenarios.load_folder(folder, PROVIDERS)

    assert str(folder / "one.json") in str(raised.value)
    assert str(folder / "two.json") in str(raised.value)
    assert str(folder / "three.json") not in str(raised.value)


# same_as


def same_as(name: str) -> File:
    file = valid()
    file["description"] = "The same trace as another scenario."
    file["trace"] = {"same_as": name}
    return file


def test_same_as_resolves_to_the_other_scenarios_trace(tmp_path: Path) -> None:
    other = same_as("sample")
    other["proposal"] = {"available": True, "source": "estimated", "cell_px": 64}

    loaded = scenarios.load_folder(folder_of(tmp_path, other=other, sample=valid()), PROVIDERS)

    assert loaded["other"].events == loaded["sample"].events
    assert loaded["other"].cost == loaded["sample"].cost
    assert loaded["other"].description == "The same trace as another scenario."
    assert loaded["other"].proposal != loaded["sample"].proposal


@pytest.mark.parametrize("name", ["absent", "broken", ""])
def test_same_as_must_name_another_scenario(tmp_path: Path, name: str) -> None:
    message = refusal(tmp_path, same_as(name), sample=valid())

    assert "trace.same_as" in message


def test_same_as_must_name_a_scenario_with_events_of_its_own(tmp_path: Path) -> None:
    message = refusal(tmp_path, same_as("middle"), middle=same_as("sample"), sample=valid())

    assert "trace.same_as" in message
    assert "'middle'" in message


@pytest.mark.parametrize("extra", ["events", "cost"])
def test_same_as_stands_alone_in_a_trace(tmp_path: Path, extra: str) -> None:
    file = same_as("sample")
    file["trace"][extra] = copy.deepcopy(valid()["trace"][extra])

    assert "trace" in refusal(tmp_path, file, sample=valid())


def test_a_trace_needs_events_or_same_as(tmp_path: Path) -> None:
    file = valid()
    file["trace"] = {}

    assert "trace" in refusal(tmp_path, file)


# Startup: every check of data-model.md section 5 in one call


def configuration(tmp_path: Path, scenario: str) -> dict[str, str]:
    path = tmp_path / "lightmaps.toml"
    path.write_text(
        f"""
[toolbox]
max_input_image_px = 4000
[workspace]
accepted_formats = [{{ id = "png", label = "PNG", extensions = [".png"] }}]
max_file_size_mb = 3
max_columns = 40
exact_fit_suggestions = 0
max_zoom_percent = 100
default_theme = "light"
show_tool_calls = false
providers = [
    {{ id = "first", name = "First", models = [{{ id = "first-only", name = "Only" }}] }},
    {{ id = "second", name = "Second", models = [] }},
]
[standin]
scenario = "{scenario}"
duration_seconds = 0.5
""",
        encoding="utf-8",
    )
    return {config.CONFIG_VARIABLE: str(path)}


def test_startup_gives_the_settings_every_scenario_and_the_active_one(tmp_path: Path) -> None:
    without_key = valid()
    without_key["providers_without_key"] = ["second"]
    folder = folder_of(tmp_path, sample=valid(), other=without_key)

    started = scenarios.startup(configuration(tmp_path, "other"), folder)

    assert started.config.scenario == "other"
    assert started.config.max_columns == 40
    assert sorted(started.scenarios) == ["other", "sample"]
    assert started.active is started.scenarios["other"]
    assert started.active.providers_without_key == ("second",)


def test_startup_refuses_a_configuration_that_cannot_be_used(tmp_path: Path) -> None:
    folder = folder_of(tmp_path, sample=valid())

    with pytest.raises(config.ConfigError, match=r"\[standin\]\.scenario"):
        scenarios.startup(configuration(tmp_path, "absent"), folder)


def test_startup_refuses_a_broken_scenario_that_is_not_the_active_one(tmp_path: Path) -> None:
    broken = valid()
    del events(broken)[-1]
    folder = folder_of(tmp_path, sample=valid(), other=broken)

    with pytest.raises(config.ConfigError) as raised:
        scenarios.startup(configuration(tmp_path, "sample"), folder)

    assert str(folder / "other.json") in str(raised.value)


def test_startup_refuses_a_provider_the_configuration_does_not_hold(tmp_path: Path) -> None:
    without_key = valid()
    without_key["providers_without_key"] = ["third"]
    folder = folder_of(tmp_path, sample=valid(), other=without_key)

    with pytest.raises(config.ConfigError) as raised:
        scenarios.startup(configuration(tmp_path, "sample"), folder)

    message = str(raised.value)
    assert str(folder / "other.json") in message
    assert "providers_without_key[0]" in message
    assert str(tmp_path / "lightmaps.toml") in message


# The committed folder


def test_the_committed_scenarios_load_with_the_committed_configuration() -> None:
    started = scenarios.startup({config.CONFIG_VARIABLE: str(COMMITTED_CONFIG)}, COMMITTED_FOLDER)

    assert started.active.name == started.config.scenario
    assert {"success", "failure", "capped", "no-key"} <= set(started.scenarios)


def test_the_sample_trace_has_everything_fr_081_asks_for() -> None:
    started = scenarios.startup({config.CONFIG_VARIABLE: str(COMMITTED_CONFIG)}, COMMITTED_FOLDER)
    success = started.scenarios["success"]
    scripted = [timed.event for timed in success.events]

    def count(kind: type[object]) -> int:
        return sum(isinstance(event, kind) for event in scripted)

    phases = [event for event in scripted if isinstance(event, scenarios.ScriptedPhase)]
    tool_calls = [event for event in scripted if isinstance(event, scenarios.ScriptedToolCall)]
    assert len(phases) >= 3
    assert [phase.position for phase in phases] == list(range(1, phases[0].total + 1))
    assert count(scenarios.ScriptedReasoning) >= 3
    assert any(call.outcome == "succeeded" for call in tool_calls)
    assert any(call.outcome == "failed" for call in tool_calls)
    assert count(scenarios.ScriptedWall) >= 1
    assert count(scenarios.ScriptedPortal) >= 1
    assert count(scenarios.ScriptedLight) >= 1
    assert isinstance(scripted[-1], scenarios.ScriptedCompleted)
    assert success.events[0].at == 0
    assert success.events[-1].at == 1
    assert success.cost is not None
    assert isinstance(success.proposal, scenarios.ProposalAvailable)
    assert success.proposal.source == "detected"
    assert success.providers_without_key == ()
    assert success.upload_reject is None


def test_the_failure_scenario_ends_partway_with_failed_after_some_walls() -> None:
    started = scenarios.startup({config.CONFIG_VARIABLE: str(COMMITTED_CONFIG)}, COMMITTED_FOLDER)
    failure = started.scenarios["failure"]
    scripted = [timed.event for timed in failure.events]

    ending = scripted[-1]
    assert isinstance(ending, scenarios.ScriptedFailed)
    assert ending.reason_kind
    assert ending.reason
    assert failure.events[-1].at < 1
    assert any(isinstance(event, scenarios.ScriptedWall) for event in scripted)


def test_the_capped_scenario_ends_partway_with_capped_after_some_items_and_has_a_cost() -> None:
    started = scenarios.startup({config.CONFIG_VARIABLE: str(COMMITTED_CONFIG)}, COMMITTED_FOLDER)
    capped = started.scenarios["capped"]
    scripted = [timed.event for timed in capped.events]

    ending = scripted[-1]
    assert isinstance(ending, scenarios.ScriptedCapped)
    assert ending.reason
    assert capped.events[-1].at < 1
    assert any(
        isinstance(
            event, scenarios.ScriptedWall | scenarios.ScriptedPortal | scenarios.ScriptedLight
        )
        for event in scripted
    )
    assert capped.cost is not None


def test_the_failure_and_capped_scenarios_place_different_things() -> None:
    started = scenarios.startup({config.CONFIG_VARIABLE: str(COMMITTED_CONFIG)}, COMMITTED_FOLDER)

    def placed(name: str) -> tuple[int, int, int]:
        scripted = [timed.event for timed in started.scenarios[name].events]
        return (
            sum(isinstance(event, scenarios.ScriptedWall) for event in scripted),
            sum(isinstance(event, scenarios.ScriptedPortal) for event in scripted),
            sum(isinstance(event, scenarios.ScriptedLight) for event in scripted),
        )

    assert placed("failure") != placed("capped")


@pytest.mark.parametrize("name", ["failure", "capped"])
def test_a_scenario_that_ends_partway_is_the_sample_trace_cut_short(name: str) -> None:
    started = scenarios.startup({config.CONFIG_VARIABLE: str(COMMITTED_CONFIG)}, COMMITTED_FOLDER)
    success = started.scenarios["success"]
    partway = started.scenarios[name]

    before_the_ending = partway.events[:-1]
    assert len(partway.events) < len(success.events)
    assert before_the_ending == success.events[: len(before_the_ending)]
    assert partway.events[-1].at >= before_the_ending[-1].at


@pytest.mark.parametrize("name", ["failure", "capped"])
def test_a_scenario_that_ends_partway_changes_nothing_else_of_the_sample(name: str) -> None:
    started = scenarios.startup({config.CONFIG_VARIABLE: str(COMMITTED_CONFIG)}, COMMITTED_FOLDER)
    success = started.scenarios["success"]
    partway = started.scenarios[name]

    assert partway.proposal == success.proposal
    assert partway.providers_without_key == success.providers_without_key
    assert partway.upload_reject == success.upload_reject


def test_the_no_key_scenario_leaves_only_the_last_provider_without_a_key() -> None:
    """The last, so that the model the screen selects first, the first listed, has a key."""
    started = scenarios.startup({config.CONFIG_VARIABLE: str(COMMITTED_CONFIG)}, COMMITTED_FOLDER)
    providers = started.config.providers
    assert len(providers) >= 2, "with one provider, no model could start a trace"

    assert started.scenarios["no-key"].providers_without_key == (providers[-1].id,)
    assert providers[-1].models, "the provider without a key has no model to refuse"


def test_the_no_key_scenario_plays_the_sample_trace() -> None:
    started = scenarios.startup({config.CONFIG_VARIABLE: str(COMMITTED_CONFIG)}, COMMITTED_FOLDER)
    success = started.scenarios["success"]
    no_key = started.scenarios["no-key"]

    assert no_key.events == success.events
    assert no_key.cost == success.cost
    assert no_key.ending == success.ending


def test_the_no_key_file_differs_from_the_sample_only_in_who_has_a_key() -> None:
    """The file holds a copy of the sample trace: this is what keeps the two from drifting."""
    its_own = {"description", "providers_without_key"}
    success: File = json.loads((COMMITTED_FOLDER / "success.json").read_text(encoding="utf-8"))
    no_key: File = json.loads((COMMITTED_FOLDER / "no-key.json").read_text(encoding="utf-8"))

    assert set(no_key) == set(success)
    for field in set(success) - its_own:
        assert no_key[field] == success[field], field
    assert no_key["providers_without_key"] != success["providers_without_key"]
    assert no_key["description"] != success["description"]


def test_every_committed_scenario_has_a_description_of_its_own() -> None:
    started = scenarios.startup({config.CONFIG_VARIABLE: str(COMMITTED_CONFIG)}, COMMITTED_FOLDER)
    descriptions = [scenario.description for scenario in started.scenarios.values()]

    assert len(set(descriptions)) == len(descriptions)


@pytest.mark.parametrize("name", ["success", "failure", "capped", "no-key"])
@pytest.mark.parametrize(("columns", "rows"), [(1, 1), (2, 9), (40, 30), (60, 7), (33, 47)])
def test_the_sample_trace_keeps_its_shape_in_any_grid(name: str, columns: int, rows: int) -> None:
    started = scenarios.startup({config.CONFIG_VARIABLE: str(COMMITTED_CONFIG)}, COMMITTED_FOLDER)

    for timed in started.scenarios[name].events:
        event = timed.event
        if isinstance(event, scenarios.ScriptedWall | scenarios.ScriptedPortal):
            a, b = event.a.in_grid(columns, rows), event.b.in_grid(columns, rows)
            assert a != b, event.id
            points = [a, b]
        elif isinstance(event, scenarios.ScriptedLight):
            points = [event.position.in_grid(columns, rows)]
        else:
            continue
        for x, y in points:
            assert 0 <= x <= columns
            assert 0 <= y <= rows


# Geometry that changes (contract 1.1.0; specs/004-orchestrated-trace/data-model.md, section 9)


def changing() -> File:
    """``valid`` with its three items provisional and one of each of the four new events."""
    file = valid()
    for index in (3, 5, 6):
        events(file)[index]["event"]["state"] = "provisional"
    ending = events(file).pop()
    events(file).extend(
        [
            {
                "at": 0.85,
                "event": {
                    "type": "items_changed",
                    "items": [
                        {"id": "w1", "a": position(0, 0), "b": position(1, 0)},
                        {"id": "l1", "position": position(0.25, 0.5, 2)},
                    ],
                    "by": "Reviewer",
                    "reason": "The wall runs along the line.",
                },
            },
            {
                "at": 0.9,
                "event": {
                    "type": "wall_opened",
                    "wall_id": "w1",
                    "pieces": [
                        {
                            "id": "w2",
                            "a": position(0, 0),
                            "b": position(0.25, 0),
                            "state": "provisional",
                        },
                        {
                            "id": "w3",
                            "a": position(0.5, 0),
                            "b": position(1, 0),
                            "state": "provisional",
                        },
                    ],
                    "portal": {
                        "id": "p2",
                        "a": position(0.25, 0),
                        "b": position(0.5, 0),
                        "state": "provisional",
                    },
                    "by": "Portals",
                    "reason": "A door.",
                },
            },
            {
                "at": 0.95,
                "event": {
                    "type": "items_removed",
                    "ids": ["p1"],
                    "by": "Reviewer",
                    "reason": "Not a door.",
                },
            },
            {"at": 0.97, "event": {"type": "items_accepted", "ids": ["w2", "w3", "p2", "l1"]}},
            ending,
        ]
    )
    return file


CHANGED, OPENED, REMOVED, ACCEPTED = 7, 8, 9, 10
"""Where the four new events are in ``changing``."""


def test_the_events_that_change_the_map_are_read(tmp_path: Path) -> None:
    scenario = scenarios.load_folder(folder_of(tmp_path, sample=changing()), PROVIDERS)["sample"]
    scripted = [timed.event for timed in scenario.events]
    changed, opened, removed, accepted = scripted[CHANGED : ACCEPTED + 1]

    assert isinstance(changed, scenarios.ScriptedItemsChanged)
    segment, light = changed.items
    assert (segment.id, segment.a, segment.b, segment.position) == (
        "w1",
        scenarios.Position(u=0, v=0, snap=1),
        scenarios.Position(u=1, v=0, snap=1),
        None,
    )
    assert (light.id, light.a, light.b, light.position) == (
        "l1",
        None,
        None,
        scenarios.Position(u=0.25, v=0.5, snap=2),
    )
    assert (changed.by, changed.reason) == ("Reviewer", "The wall runs along the line.")
    assert isinstance(opened, scenarios.ScriptedWallOpened)
    assert opened.wall_id == "w1"
    assert [(piece.id, piece.state) for piece in opened.pieces] == [
        ("w2", "provisional"),
        ("w3", "provisional"),
    ]
    assert (opened.portal.id, opened.portal.a.u, opened.portal.state) == ("p2", 0.25, "provisional")
    assert (opened.by, opened.reason) == ("Portals", "A door.")
    assert isinstance(removed, scenarios.ScriptedItemsRemoved)
    assert (removed.ids, removed.by, removed.reason) == (("p1",), "Reviewer", "Not a door.")
    assert isinstance(accepted, scenarios.ScriptedItemsAccepted)
    assert accepted.ids == ("w2", "w3", "p2", "l1")


def test_a_placed_item_may_state_its_state_and_has_none_when_the_file_gives_none(
    tmp_path: Path,
) -> None:
    file = changing()
    del events(file)[5]["event"]["state"]
    events(file)[6]["event"]["state"] = "accepted"

    scenario = scenarios.load_folder(folder_of(tmp_path, sample=file), PROVIDERS)["sample"]

    wall, portal, light = (scenario.events[index].event for index in (3, 5, 6))
    assert isinstance(wall, scenarios.ScriptedWall)
    assert isinstance(portal, scenarios.ScriptedPortal)
    assert isinstance(light, scenarios.ScriptedLight)
    assert (wall.state, portal.state, light.state) == ("provisional", None, "accepted")


def test_a_wall_may_be_opened_with_no_piece_left(tmp_path: Path) -> None:
    file = changing()
    events(file)[OPENED]["event"]["pieces"] = []
    events(file)[ACCEPTED]["event"]["ids"] = ["p2", "l1"]

    scenario = scenarios.load_folder(folder_of(tmp_path, sample=file), PROVIDERS)["sample"]

    opened = scenario.events[OPENED].event
    assert isinstance(opened, scenarios.ScriptedWallOpened)
    assert opened.pieces == ()


@pytest.mark.parametrize(
    ("index", "field", "value"),
    [
        (3, "state", "maybe"),
        (CHANGED, "items", []),
        (CHANGED, "items", [{"id": "w1"}]),
        (CHANGED, "items", [{"id": "w1", "a": position(0, 0)}]),
        (
            CHANGED,
            "items",
            [{"id": "w1", "a": position(0, 0), "b": position(1, 0), "position": position(0, 0)}],
        ),
        (CHANGED, "items", [{"id": "w1", "a": {"x": 0, "y": 0}, "b": position(1, 0)}]),
        (CHANGED, "by", 3),
        (REMOVED, "ids", []),
        (REMOVED, "reason", None),
        (OPENED, "portal", None),
        (OPENED, "wall_id", ""),
        (ACCEPTED, "ids", []),
        (ACCEPTED, "ids", "w2"),
    ],
)
def test_an_event_that_changes_the_map_and_breaks_its_model_is_refused(
    tmp_path: Path, index: int, field: str, value: object
) -> None:
    file = changing()
    events(file)[index]["event"][field] = value

    message = refusal(tmp_path, file)

    assert f"trace.events[{index}].event" in message
    assert field in message


@pytest.mark.parametrize(
    ("index", "field"),
    [
        (CHANGED, "items_changed.by"),
        (CHANGED, "items_changed.reason"),
        (REMOVED, "items_removed.by"),
        (OPENED, "wall_opened.reason"),
    ],
)
def test_a_change_without_who_or_why_is_refused(tmp_path: Path, index: int, field: str) -> None:
    file = changing()
    del events(file)[index]["event"][field.split(".")[1]]

    assert f"trace.events[{index}].event.{field} is missing" in refusal(tmp_path, file)


def test_a_wall_opened_into_more_than_two_pieces_is_refused(tmp_path: Path) -> None:
    file = changing()
    pieces = events(file)[OPENED]["event"]["pieces"]
    pieces.append({**pieces[0], "id": "w4"})

    assert f"trace.events[{OPENED}].event.wall_opened.pieces" in refusal(tmp_path, file)


def test_a_piece_of_an_opened_wall_states_its_state(tmp_path: Path) -> None:
    file = changing()
    del events(file)[OPENED]["event"]["pieces"][0]["state"]

    assert f"trace.events[{OPENED}].event.wall_opened.pieces[0].state is missing" in refusal(
        tmp_path, file
    )


# The scripted map: what an event names is on it at that point


@pytest.mark.parametrize(
    ("index", "path", "name"),
    [
        (CHANGED, ("items", 0, "id"), "items[0].id"),
        (CHANGED, ("items", 1, "id"), "items[1].id"),
        (REMOVED, ("ids", 0), "ids[0]"),
        (OPENED, ("wall_id",), "wall_id"),
        (ACCEPTED, ("ids", 2), "ids[2]"),
    ],
)
def test_an_event_naming_an_item_never_placed_is_refused(
    tmp_path: Path, index: int, path: tuple[str | int, ...], name: str
) -> None:
    file = changing()
    holder: Any = events(file)[index]["event"]
    for part in path[:-1]:
        holder = holder[part]
    holder[path[-1]] = "x9"

    message = refusal(tmp_path, file)

    assert f"trace.events[{index}].event.{name} is 'x9'" in message
    assert "not on the map" in message


def test_an_item_placed_later_is_not_yet_on_the_map(tmp_path: Path) -> None:
    file = changing()
    events(file).insert(3, {"at": 0.3, "event": {"type": "items_accepted", "ids": ["w1"]}})

    assert "trace.events[3].event.ids[0] is 'w1'" in refusal(tmp_path, file)


@pytest.mark.parametrize("event_type", ["items_changed", "items_removed", "items_accepted"])
def test_a_removed_item_is_no_longer_on_the_map(tmp_path: Path, event_type: str) -> None:
    file = changing()
    late: dict[str, Any] = {"type": event_type, "by": "Reviewer", "reason": "Again."}
    if event_type == "items_changed":
        late["items"] = [{"id": "p1", "a": position(0, 0), "b": position(1, 1)}]
    elif event_type == "items_removed":
        late["ids"] = ["p1"]
    else:
        late = {"type": event_type, "ids": ["p1"]}
    events(file).insert(ACCEPTED + 1, {"at": 0.98, "event": late})

    message = refusal(tmp_path, file)

    assert f"trace.events[{ACCEPTED + 1}].event" in message
    assert "'p1'" in message
    assert "not on the map" in message


def test_an_opened_wall_is_no_longer_on_the_map(tmp_path: Path) -> None:
    file = changing()
    events(file)[ACCEPTED]["event"]["ids"] = ["w1"]

    assert f"trace.events[{ACCEPTED}].event.ids[0] is 'w1'" in refusal(tmp_path, file)


def test_an_item_named_twice_by_one_removal_is_refused(tmp_path: Path) -> None:
    file = changing()
    events(file)[REMOVED]["event"]["ids"] = ["p1", "p1"]

    assert f"trace.events[{REMOVED}].event.ids[1] is 'p1'" in refusal(tmp_path, file)


@pytest.mark.parametrize("wall_id", ["p1", "l1"])
def test_only_a_wall_is_opened(tmp_path: Path, wall_id: str) -> None:
    file = changing()
    events(file)[OPENED]["event"]["wall_id"] = wall_id

    message = refusal(tmp_path, file)

    assert f"trace.events[{OPENED}].event.wall_id is {wall_id!r}" in message
    assert "not a wall" in message


def test_a_change_gives_an_item_the_shape_of_its_kind(tmp_path: Path) -> None:
    file = changing()
    items = events(file)[CHANGED]["event"]["items"]
    items[0]["id"], items[1]["id"] = "l1", "w1"

    message = refusal(tmp_path, file)

    assert f"trace.events[{CHANGED}].event.items[0].id is 'l1'" in message
    assert f"trace.events[{CHANGED}].event.items[1].id is 'w1'" in message
    assert "a light source has a position" in message
    assert "a wall has two ends" in message


@pytest.mark.parametrize(
    ("path", "name", "reused"),
    [
        (("pieces", 0), "pieces[0].id", "p1"),
        (("pieces", 1), "pieces[1].id", "w2"),
        (("portal",), "portal.id", "l1"),
        (("portal",), "portal.id", "w1"),
    ],
)
def test_an_opened_wall_reusing_an_identifier_is_refused(
    tmp_path: Path, path: tuple[str | int, ...], name: str, reused: str
) -> None:
    file = changing()
    holder: Any = events(file)[OPENED]["event"]
    for part in path:
        holder = holder[part]
    holder["id"] = reused
    events(file)[ACCEPTED]["event"]["ids"] = ["l1"]

    message = refusal(tmp_path, file)

    assert (
        f"trace.events[{OPENED}].event.{name} is {reused!r}, the id of an earlier item" in message
    )


def test_the_identifier_of_a_removed_item_is_not_used_again(tmp_path: Path) -> None:
    file = changing()
    events(file).insert(
        ACCEPTED + 1,
        {
            "at": 0.98,
            "event": {"type": "light_placed", "id": "p1", "position": position(0.5, 0.5)},
        },
    )

    assert f"trace.events[{ACCEPTED + 1}].event.id is 'p1', the id of an earlier item" in refusal(
        tmp_path, file
    )


def test_a_scenario_says_whether_it_changes_the_map(tmp_path: Path) -> None:
    only_accepts = changing()
    del events(only_accepts)[CHANGED:ACCEPTED]
    events(only_accepts)[CHANGED]["event"]["ids"] = ["w1", "p1", "l1"]
    loaded = scenarios.load_folder(
        folder_of(tmp_path, plain=valid(), accepts=only_accepts, changes=changing()), PROVIDERS
    )

    assert not loaded["plain"].changes_geometry
    assert not loaded["accepts"].changes_geometry
    assert loaded["changes"].changes_geometry


@pytest.mark.parametrize("kept", [CHANGED, OPENED, REMOVED])
def test_each_of_the_three_events_alone_changes_the_map(tmp_path: Path, kept: int) -> None:
    file = changing()
    keep = events(file)[kept]
    del events(file)[CHANGED : ACCEPTED + 1]
    events(file).insert(CHANGED, keep)

    loaded = scenarios.load_folder(folder_of(tmp_path, sample=file), PROVIDERS)

    assert loaded["sample"].changes_geometry
