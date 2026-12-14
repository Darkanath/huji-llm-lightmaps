"""The stand-in's contract tests, run unchanged against this service (task T027; research
R11; spec OQ-4).

The contract's own test suite lives with the stand-in, in ``standin/tests/contract``. It
addresses a backend only through HTTP, and with ``$CONTRACT_BASE_URL`` set it addresses the
backend at that address instead of starting the stand-in. Here it is run that way, as a
separate process of the stand-in's own project, against this service: under Uvicorn in this
test process, with a scripted model behind the replay adapter for all three providers, and
the **real toolbox** of the fixture of T019. No provider is called and no key is needed: each
provider's variable holds a made-up key so that every configured model can start a trace.

It is run twice: with the team tracing, which is what the service ships with, and with the
single agent, which one setting still selects (orchestrated trace, T036; spec FR-002). The
team changes, removes and opens, so with it the suite's checks of changing geometry (the
contract's CR-011 to CR-014) have something to look at; this test holds that they did.

Nothing under ``standin/`` is edited and nothing of it is imported. Every test of the suite
then falls in one of three groups, and this test holds the sorting:

- **run**: it passed against this service;
- **skipped by the suite itself**: the suite's own ``pytest.skip``, for a reason it states
  (a test that chooses a scenario or a setting, reads the stand-in's log, lists its routes);
- **not applicable**: it compares this service's answer with the stand-in's own data, so it
  fails here by design. These are named below with the reason, and with the test of this
  service that holds what else it asserts. They are run all the same, so that the list can
  never go stale: one that began to pass would fail this test.
"""

import asyncio
import os
import shutil
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

import pytest

from tests.conftest import RealToolbox
from tests.replay.adapter import Script
from tests.replay.scripted import ScriptedModel, ScriptedTeam
from tests.replay.service import (
    REPOSITORY,
    Service,
    environ_with_keys,
    replay_entries,
    settings_for,
)
from tracer.api.app import create_app
from tracer.clock import RealClock
from tracer.store import Store
from tracer.toolbox import ToolboxClient
from tracer.trace.record import write_record
from tracer.trace.run import TraceRun

STANDIN = REPOSITORY / "standin"
SUITE_SECONDS = 600.0

NOT_APPLICABLE: dict[str, str] = {
    "tests/contract/test_traces.py::test_the_ending_reports_what_was_sent_and_the_model_chosen": (
        "It compares the ending's cost with the amount in the stand-in's own success.json. "
        "This service's cost is an estimate made from the token counts of its model calls "
        "(FR-066), so the two amounts are not the same number. As decided by the project "
        "owner. What else it asserts (the counts, the elapsed time, the model chosen) is "
        "held by tests/agent/test_run.py::"
        "test_a_finished_trace_ends_as_completed_with_what_the_contract_asks."
    ),
    "tests/contract/test_export.py::test_the_file_is_the_same_bytes_for_every_map": (
        "It compares the exported bytes with the stand-in's one sample file, which the "
        "stand-in gives for every map. This service's file is built by the toolbox from "
        "the map and the committed items, so it differs for every map. That the file is "
        "valid and holds what was committed is held by tests/api/test_export.py."
    ),
    "tests/contract/test_grid.py::"
    "test_the_proposal_has_the_scenarios_source_and_columns_for_its_cell_size": (
        "It compares the proposal with the cell size and source written in the stand-in's "
        "scenario file. This service's proposal is the toolbox's measurement of the image "
        "(FR-011), and the test's plain image has no grid to find. The source and the "
        "columns of a proposal are held by tests/unit/test_proposal.py and "
        "tests/api/test_map_and_grid.py."
    ),
}
"""Each test that depends on the stand-in's own data, with why it does not apply here."""

NOT_APPLICABLE_TO_THE_TEAM: dict[str, str] = {
    "tests/contract/test_traces.py::test_the_sample_trace_holds_what_fr_081_asks_for": (
        "It requires of the sample trace that each phase_started has the position after "
        "the one before, and that there are as many as the total. That is how the "
        "stand-in's sample and the single agent report phases; the contract states no such "
        "rule. The team's positions are the brief, each tile and the final check, and "
        "phase_started is sent again at a tile's position each time the role at work "
        "changes (specs/004-orchestrated-trace/research.md, R3). What else it asserts (at "
        "least three phases, one total, reasoning, a toolbox call that succeeded and one "
        "that failed, an item of each kind placed) is held by tests/api/test_team_start.py::"
        "test_with_the_team_configured_a_started_trace_is_the_teams."
    ),
}
"""What does not apply when the team traces, besides the tests above."""

SUITES_OWN_REASONS = frozenset(
    {
        "$CONTRACT_BASE_URL is set: the test cannot choose a scenario or a setting",
        "the routes of another backend cannot be listed",
        "the log of another backend cannot be read",
        "only the stand-in must report simulated: true",
        "only the stand-in's scenario says which keys are present",
        "every configured model has a description",
    }
)
"""Every reason the suite itself gives for skipping a test at another backend."""

CHANGING_GEOMETRY = (
    "tests/contract/test_traces.py::test_a_trace_holds_the_rules_of_changing_geometry"
)
"""The suite's test of CR-011 to CR-014 against whatever trace the backend gives. It replays
every event onto a map and fails at one that names an item not on it (CR-011), compares the
ending's counts and the export with that map (CR-012, CR-013), and, when the trace changed,
removed or opened, requires a start that does not state ``changeable_geometry`` to be
refused with ``screen_too_old`` (CR-014). With the single agent, which only places, the last
and the changing part of the first have nothing to look at; with the team they do."""

CHANGING_EVENTS = frozenset({"items_changed", "items_removed", "wall_opened"})

EXPECTED: dict[str, tuple[int, int]] = {"team": (330, 230), "single": (331, 230)}
"""For each agent, how many tests ran and how many the suite skipped, when this was last
looked at. A change of the stand-in's suite shows here first. The suite's tests of the
stand-in's ``changes`` scenario choose a scenario, so the suite skips them here itself."""


@dataclass(frozen=True)
class Outcome:
    test: str
    """``tests/contract/<file>.py::<test>``, with its parameters."""
    kind: str
    """passed, failed, error or skipped."""
    message: str


def outcomes(junit: Path) -> list[Outcome]:
    found: list[Outcome] = []
    for case in ET.parse(junit).getroot().iter("testcase"):
        module = (case.get("classname") or "").replace(".", "/")
        kind, message = "passed", ""
        for child in case:
            if child.tag in ("failure", "error", "skipped"):
                kind = "failed" if child.tag == "failure" else child.tag
                message = child.get("message") or ""
        found.append(Outcome(f"{module}.py::{case.get('name')}", kind, message))
    return found


async def run_the_suite(base_url: str, config: Path, junit: Path) -> tuple[int, str]:
    """Run ``standin/tests/contract`` in the stand-in's own environment against ``base_url``.

    ``uv`` is told to stay offline and to leave the stand-in's lock file as it is.
    """
    uv = shutil.which("uv")
    assert uv is not None, "the stand-in's tests are run with uv, which is not on the path"
    environ = {name: value for name, value in os.environ.items() if name != "VIRTUAL_ENV"}
    environ |= {"CONTRACT_BASE_URL": base_url, "LIGHTMAPS_CONFIG": str(config)}
    process = await asyncio.create_subprocess_exec(
        uv,
        *("run", "--offline", "--frozen", "--project", str(STANDIN)),
        *("pytest", "tests/contract", "-q", "-p", "no:cacheprovider", f"--junitxml={junit}"),
        cwd=STANDIN,
        env=environ,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    said, _ = await asyncio.wait_for(process.communicate(), SUITE_SECONDS)
    assert process.returncode is not None
    return process.returncode, said.decode("utf-8", errors="replace")


@pytest.mark.parametrize("agent", ["team", "single"])
async def test_the_stand_ins_contract_tests_hold_for_this_service(
    tmp_path: Path, real_toolbox: RealToolbox, agent: str
) -> None:
    clock = RealClock()
    script: Script = ScriptedTeam() if agent == "team" else ScriptedModel()
    entries, adapter = replay_entries(script, clock)
    settings = settings_for(tmp_path, entries, prompts_dir=None, agent=agent)
    toolbox = ToolboxClient(real_toolbox.url, settings.toolbox_call_timeout_seconds, clock)
    sent: list[set[str]] = []
    """The types of the events of each trace that ended while the suite ran."""

    def record(run: TraceRun) -> None:
        sent.append({event.type for event in run.events.events})
        write_record(run)

    app = create_app(
        settings,
        environ_with_keys(),
        entries,
        toolbox,
        clock,
        store=Store(real_toolbox.store_root),
        record=record,
    )
    not_applicable = NOT_APPLICABLE | (NOT_APPLICABLE_TO_THE_TEAM if agent == "team" else {})
    junit = tmp_path / "contract-tests.xml"
    try:
        async with Service(app) as service:
            _, said = await run_the_suite(service.base_url, settings.path, junit)
    finally:
        await toolbox.aclose()

    assert junit.exists(), said[-4000:]
    found = outcomes(junit)
    by_kind: dict[str, list[Outcome]] = {"passed": [], "failed": [], "error": [], "skipped": []}
    for outcome in found:
        by_kind[outcome.kind].append(outcome)

    assert by_kind["error"] == [], said[-4000:]
    # Not applicable: exactly the tests named, each failing as its reason says it must.
    assert sorted(o.test for o in by_kind["failed"]) == sorted(not_applicable), said[-6000:]
    # Skipped: by the suite itself, for a reason of its own.
    assert {o.message for o in by_kind["skipped"]} <= SUITES_OWN_REASONS
    # Run: everything else, and something of every request of the contract.
    assert (len(by_kind["passed"]), len(by_kind["skipped"])) == EXPECTED[agent]
    # CR-011 to CR-014: the suite's test passed, and with the team every trace it read
    # changed, removed and opened, so all of its checks ran; the single agent only places.
    assert CHANGING_GEOMETRY in {o.test for o in by_kind["passed"]}
    assert sent, "no trace ended while the suite ran"
    completed = [types for types in sent if "completed" in types]
    assert completed, "no trace was read to its end"
    for types in completed:
        assert types & CHANGING_EVENTS == (CHANGING_EVENTS if agent == "team" else set())
        assert ("items_accepted" in types) is (agent == "team")
    assert len(adapter.requests) > 0, "no trace was run through the scripted model"
