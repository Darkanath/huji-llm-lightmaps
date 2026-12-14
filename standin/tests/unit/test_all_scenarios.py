"""The scenarios the stand-in ships: the six of FR-077 (data-model.md, section 4 "Scenario")
and ``changes``, added with contract 1.1.0 (specs/004-orchestrated-trace/data-model.md,
section 9).

The committed ``standin/scenarios`` folder holds exactly these seven files. All are loaded and
checked at startup whichever one is active, so a broken one stops the service, naming it.
What ``failure``, ``capped`` and ``no-key`` change of the sample is in ``test_scenarios.py``;
what ``estimated-grid`` and ``rejected-upload`` change is here.
"""

import asyncio
import json
import shutil
import tomllib
from pathlib import Path
from typing import Any

import pytest

from standin import config, scenarios
from standin.player import play
from standin.session import Trace

REPOSITORY = Path(__file__).resolve().parents[3]
COMMITTED_FOLDER = REPOSITORY / "standin" / "scenarios"
COMMITTED_CONFIG = REPOSITORY / "config" / "lightmaps.toml"

FR_077 = ("success", "failure", "capped", "no-key", "estimated-grid", "rejected-upload")
"""The named scenarios the stand-in must offer. Stated here once."""
SHIPPED = (*FR_077, "changes")
"""Every file of the committed folder."""
CONTRACT_EXAMPLES = REPOSITORY / "contracts" / "workspace" / "v1" / "examples"

type File = dict[str, Any]


def configuration(tmp_path: Path, scenario: str) -> dict[str, str]:
    """The committed configuration with this scenario active, as a file of its own."""
    text = COMMITTED_CONFIG.read_text(encoding="utf-8")
    committed = tomllib.loads(text)["standin"]["scenario"]
    setting = f'scenario = "{committed}"'
    assert text.count(setting) == 1, "the committed file states the scenario once, on one line"
    path = tmp_path / "lightmaps.toml"
    path.write_text(text.replace(setting, f'scenario = "{scenario}"'), encoding="utf-8")
    return {config.CONFIG_VARIABLE: str(path)}


def committed(name: str) -> File:
    """A committed scenario file as written."""
    path = COMMITTED_FOLDER / f"{name}{config.SCENARIO_SUFFIX}"
    return json.loads(path.read_text(encoding="utf-8"))


def differing(file: File, sample: File) -> set[str]:
    """The fields of the file whose values are not the sample's."""
    assert set(file) == set(sample)
    return {field for field in sample if file[field] != sample[field]}


# The folder


def test_the_committed_folder_holds_exactly_the_six_scenarios_of_fr_077_and_changes() -> None:
    """One file more or one fewer fails this: the folder is what the image ships."""
    held = sorted(entry.name for entry in COMMITTED_FOLDER.iterdir())

    assert held == sorted(f"{name}{config.SCENARIO_SUFFIX}" for name in SHIPPED)
    assert config.scenario_names(COMMITTED_FOLDER) == sorted(SHIPPED)


def test_the_committed_configuration_names_one_of_them() -> None:
    started = scenarios.startup({config.CONFIG_VARIABLE: str(COMMITTED_CONFIG)}, COMMITTED_FOLDER)

    assert started.config.scenario in SHIPPED


# Startup


@pytest.mark.parametrize("active", SHIPPED)
def test_all_load_at_startup_whichever_is_active(tmp_path: Path, active: str) -> None:
    started = scenarios.startup(configuration(tmp_path, active), COMMITTED_FOLDER)

    assert sorted(started.scenarios) == sorted(SHIPPED)
    assert started.config.scenario == active
    assert started.active is started.scenarios[active]
    assert started.active.name == active
    for name, scenario in started.scenarios.items():
        assert scenario.name == name


@pytest.mark.parametrize("broken", SHIPPED)
def test_a_broken_file_stops_startup_naming_it_though_another_is_active(
    tmp_path: Path, broken: str
) -> None:
    """The broken file is a copy of the committed one without its ending event."""
    active = SHIPPED[(SHIPPED.index(broken) + 1) % len(SHIPPED)]
    folder = tmp_path / "scenarios"
    shutil.copytree(COMMITTED_FOLDER, folder)
    path = folder / f"{broken}{config.SCENARIO_SUFFIX}"
    file: File = json.loads(path.read_text(encoding="utf-8"))
    del file["trace"]["events"][-1]
    path.write_text(json.dumps(file), encoding="utf-8")

    with pytest.raises(scenarios.ScenarioError) as raised:
        scenarios.startup(configuration(tmp_path, active), folder)

    message = str(raised.value)
    assert isinstance(raised.value, config.ConfigError)
    assert str(path) in message
    for name in FR_077:
        if name != broken:
            assert str(folder / f"{name}{config.SCENARIO_SUFFIX}") not in message, name


# What the two scenarios about a map change of the sample


def test_the_estimated_grid_file_differs_from_the_sample_only_in_the_proposals_source() -> None:
    """The file holds a copy of the sample trace: this is what keeps the two from drifting."""
    success = committed("success")
    estimated = committed("estimated-grid")

    assert differing(estimated, success) == {"description", "proposal"}
    assert differing(estimated["proposal"], success["proposal"]) == {"source"}


def test_the_estimated_grid_scenario_proposes_an_estimated_grid() -> None:
    started = scenarios.startup({config.CONFIG_VARIABLE: str(COMMITTED_CONFIG)}, COMMITTED_FOLDER)
    proposal = started.scenarios["estimated-grid"].proposal

    assert isinstance(proposal, scenarios.ProposalAvailable)
    assert proposal.source == "estimated"


def test_the_rejected_upload_file_differs_from_the_sample_only_in_rejecting_uploads() -> None:
    """The file holds a copy of the sample trace: this is what keeps the two from drifting."""
    success = committed("success")
    rejected = committed("rejected-upload")

    assert differing(rejected, success) == {"description", "upload"}
    assert differing(rejected["upload"], success["upload"]) == {"reject"}


def test_the_rejected_upload_scenario_rejects_with_the_kind_that_states_no_limit() -> None:
    """Not a kind of the real limits, so the rejection cannot be taken for one of theirs."""
    started = scenarios.startup({config.CONFIG_VARIABLE: str(COMMITTED_CONFIG)}, COMMITTED_FOLDER)

    assert started.scenarios["rejected-upload"].upload_reject == "not_an_image"


# Contract 1.1.0 changed the player; the six play as they did


class _NoWait:
    """A clock on which every event is due at once."""

    def now(self) -> float:
        return 0.0

    async def sleep(self, seconds: float) -> None:
        raise AssertionError("nothing to wait for")


PLACED = {"wall_placed": "walls", "portal_placed": "portals", "light_placed": "lights"}
COLUMNS, ROWS = 40, 30


def _expected(file: File, model: config.Model) -> list[File]:
    """The events of a file as 1.0.0 played them, worked out from the file alone."""

    def point(position: File) -> File:
        snap = position["snap"]
        return {
            "x": round(position["u"] * COLUMNS * snap) / snap,
            "y": round(position["v"] * ROWS * snap) / snap,
        }

    counts = dict.fromkeys(PLACED.values(), 0)
    expected = list[File]()
    for seq, timed in enumerate(file["trace"]["events"], start=1):
        event: File = {**timed["event"], "trace_id": "t", "seq": seq}
        for field in ("a", "b", "position"):
            if field in event and event["type"] in PLACED:
                event[field] = point(event[field])
        if event["type"] in PLACED:
            counts[PLACED[event["type"]]] += 1
        if event["type"] in ("completed", "failed", "capped"):
            event |= {"counts": dict(counts), "elapsed_seconds": 0.0}
            event["cost"] = file["trace"]["cost"]
        if event["type"] == "completed":
            event["model"] = {"id": model.id, "name": model.name}
        expected.append(event)
    return expected


@pytest.mark.parametrize("name", FR_077)
def test_each_of_the_six_plays_the_same_events_as_before(name: str) -> None:
    started = scenarios.startup({config.CONFIG_VARIABLE: str(COMMITTED_CONFIG)}, COMMITTED_FOLDER)
    model = started.config.providers[0].models[0]
    file = committed(name)
    if "same_as" in file["trace"]:
        file = committed(file["trace"]["same_as"])
    trace = Trace("t", model)
    trace.open_stream()

    async def collect() -> list[File]:
        return [
            event.model_dump(mode="json", exclude_unset=True)
            async for event in play(
                started.scenarios[name],
                trace,
                columns=COLUMNS,
                rows=ROWS,
                duration_seconds=0,
                clock=_NoWait(),
            )
        ]

    events = asyncio.run(collect())

    assert events == _expected(file, model)
    assert not any("state" in event for event in events)
    assert not started.scenarios[name].changes_geometry


# The seventh scenario: geometry that changes


def _changes() -> scenarios.Scenario:
    started = scenarios.startup({config.CONFIG_VARIABLE: str(COMMITTED_CONFIG)}, COMMITTED_FOLDER)
    return started.scenarios["changes"]


def _of[Scripted](kind: type[Scripted]) -> list[Scripted]:
    return [timed.event for timed in _changes().events if isinstance(timed.event, kind)]


def test_changes_places_about_twenty_items_all_provisional_in_three_phases() -> None:
    walls, portals, lights = (
        _of(scenarios.ScriptedWall),
        _of(scenarios.ScriptedPortal),
        _of(scenarios.ScriptedLight),
    )

    assert 18 <= len(walls) + len(portals) + len(lights) <= 22
    assert min(len(walls), len(portals), len(lights)) >= 2
    assert {item.state for item in (*walls, *portals, *lights)} == {"provisional"}
    assert [(phase.position, phase.total) for phase in _of(scenarios.ScriptedPhase)] == [
        (1, 3),
        (2, 3),
        (3, 3),
    ]


def test_changes_holds_two_changes_two_removals_one_opened_wall_and_two_acceptances() -> None:
    changed = _of(scenarios.ScriptedItemsChanged)
    removed = _of(scenarios.ScriptedItemsRemoved)
    opened = _of(scenarios.ScriptedWallOpened)

    assert (len(changed), len(removed), len(opened)) == (2, 2, 1)
    assert len(_of(scenarios.ScriptedItemsAccepted)) == 2
    assert isinstance(_changes().ending, scenarios.ScriptedCompleted)
    assert _changes().changes_geometry
    # A wall and a light source each move, and each leave: both shapes of an item are shown.
    assert sorted(item.position is None for event in changed for item in event.items) == [
        False,
        True,
    ]
    assert len(opened[0].pieces) == 2
    for event in (*changed, *removed, *opened):
        assert event.by.strip()
        assert event.reason.strip()


def test_changes_ends_with_every_item_on_the_map_accepted() -> None:
    state = dict[str, str]()
    for timed in _changes().events:
        event = timed.event
        if isinstance(
            event, scenarios.ScriptedWall | scenarios.ScriptedPortal | scenarios.ScriptedLight
        ):
            assert event.state is not None
            state[event.id] = event.state
        elif isinstance(event, scenarios.ScriptedItemsRemoved):
            for item_id in event.ids:
                del state[item_id]
        elif isinstance(event, scenarios.ScriptedWallOpened):
            del state[event.wall_id]
            for piece in (*event.pieces, event.portal):
                state[piece.id] = piece.state
        elif isinstance(event, scenarios.ScriptedItemsAccepted):
            for item_id in event.ids:
                assert state[item_id] == "provisional", f"{item_id} is accepted once"
                state[item_id] = "accepted"

    assert set(state.values()) == {"accepted"}


def test_the_contracts_example_is_the_changes_scenario_as_played() -> None:
    """``examples/changes.jsonl`` is recorded from the scenario: on the grid of the contract's
    worked example, 40 by 30, over 30 seconds, by the model of the other examples."""
    model = config.Model(id="example-model", name="Example Model", description=None)
    trace = Trace("trace-0001", model)
    trace.open_stream()

    class Clock:
        time = 0.0

        def now(self) -> float:
            return self.time

        async def sleep(self, seconds: float) -> None:
            self.time += seconds

    async def collect() -> list[str]:
        return [
            event.model_dump_json(exclude_unset=True)
            async for event in play(
                _changes(), trace, columns=COLUMNS, rows=ROWS, duration_seconds=30, clock=Clock()
            )
        ]

    played = asyncio.run(collect())
    recorded = (CONTRACT_EXAMPLES / "changes.jsonl").read_text(encoding="utf-8").splitlines()

    assert [json.loads(line) for line in recorded[:-1]] == [
        json.loads(line) for line in played[:-1]
    ]
    ending, played_ending = json.loads(recorded[-1]), json.loads(played[-1])
    assert ending.pop("elapsed_seconds") == pytest.approx(played_ending.pop("elapsed_seconds"))  # pyright: ignore[reportUnknownMemberType]
    assert ending == played_ending
