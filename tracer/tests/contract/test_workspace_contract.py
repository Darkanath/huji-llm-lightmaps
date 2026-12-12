"""The stand-in's contract tests, run unchanged against this service (task T027; research
R11; spec OQ-4).

The contract's own test suite lives with the stand-in, in ``standin/tests/contract``. It
addresses a backend only through HTTP, and with ``$CONTRACT_BASE_URL`` set it addresses the
backend at that address instead of starting the stand-in. Here it is run that way, as a
separate process of the stand-in's own project, against this service: under Uvicorn in this
test process, with the scripted model behind the replay adapter for all three providers, and
the **real toolbox** of the fixture of T019. No provider is called and no key is needed: each
provider's variable holds a made-up key so that every configured model can start a trace.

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

from tests.conftest import RealToolbox
from tests.replay.scripted import ScriptedModel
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

RUN, SKIPPED = 197, 204
"""How many tests ran and how many the suite skipped, when this was last looked at. A change
of the stand-in's suite shows here first."""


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


async def test_the_stand_ins_contract_tests_hold_for_this_service(
    tmp_path: Path, real_toolbox: RealToolbox
) -> None:
    clock = RealClock()
    entries, adapter = replay_entries(ScriptedModel(), clock)
    settings = settings_for(tmp_path, entries, prompts_dir=None)
    toolbox = ToolboxClient(real_toolbox.url, settings.toolbox_call_timeout_seconds, clock)
    app = create_app(
        settings,
        environ_with_keys(),
        entries,
        toolbox,
        clock,
        store=Store(real_toolbox.store_root),
    )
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
    assert sorted(o.test for o in by_kind["failed"]) == sorted(NOT_APPLICABLE), said[-6000:]
    # Skipped: by the suite itself, for a reason of its own.
    assert {o.message for o in by_kind["skipped"]} <= SUITES_OWN_REASONS
    # Run: everything else, and something of every request of the contract.
    assert (len(by_kind["passed"]), len(by_kind["skipped"])) == (RUN, SKIPPED)
    assert len(adapter.requests) > 0, "no trace was run through the scripted model"
