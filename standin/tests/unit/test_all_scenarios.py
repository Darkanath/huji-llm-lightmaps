"""The six scenarios the stand-in ships (FR-077; data-model.md, section 4 "Scenario").

The committed ``standin/scenarios`` folder holds exactly six files. All six are loaded and
checked at startup whichever one is active, so a broken one stops the service, naming it.
What ``failure``, ``capped`` and ``no-key`` change of the sample is in ``test_scenarios.py``;
what ``estimated-grid`` and ``rejected-upload`` change is here.
"""

import json
import shutil
import tomllib
from pathlib import Path
from typing import Any

import pytest

from standin import config, scenarios

REPOSITORY = Path(__file__).resolve().parents[3]
COMMITTED_FOLDER = REPOSITORY / "standin" / "scenarios"
COMMITTED_CONFIG = REPOSITORY / "config" / "lightmaps.toml"

FR_077 = ("success", "failure", "capped", "no-key", "estimated-grid", "rejected-upload")
"""The named scenarios the stand-in must offer. Stated here once."""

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


def test_the_committed_folder_holds_exactly_the_six_scenarios_of_fr_077() -> None:
    """One file more or one fewer fails this: the folder is what the image ships."""
    held = sorted(entry.name for entry in COMMITTED_FOLDER.iterdir())

    assert held == sorted(f"{name}{config.SCENARIO_SUFFIX}" for name in FR_077)
    assert config.scenario_names(COMMITTED_FOLDER) == sorted(FR_077)


def test_the_committed_configuration_names_one_of_the_six() -> None:
    started = scenarios.startup({config.CONFIG_VARIABLE: str(COMMITTED_CONFIG)}, COMMITTED_FOLDER)

    assert started.config.scenario in FR_077


# Startup


@pytest.mark.parametrize("active", FR_077)
def test_all_six_load_at_startup_whichever_is_active(tmp_path: Path, active: str) -> None:
    started = scenarios.startup(configuration(tmp_path, active), COMMITTED_FOLDER)

    assert sorted(started.scenarios) == sorted(FR_077)
    assert started.config.scenario == active
    assert started.active is started.scenarios[active]
    assert started.active.name == active
    for name, scenario in started.scenarios.items():
        assert scenario.name == name


@pytest.mark.parametrize("broken", FR_077)
def test_a_broken_file_stops_startup_naming_it_though_another_is_active(
    tmp_path: Path, broken: str
) -> None:
    """The broken file is a copy of the committed one without its ending event."""
    active = FR_077[(FR_077.index(broken) + 1) % len(FR_077)]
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
