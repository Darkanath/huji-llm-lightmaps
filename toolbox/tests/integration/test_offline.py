"""Every example request runs from the command line in a container with no network
(SC-001, FR-007).

Each call starts a new container from the tested image with ``--network none`` on the session's
volume, where the sample maps are stored.
"""

import json
from pathlib import Path

import jsonschema
import pytest

from tests.integration.conftest import (
    REQUESTS_DIR,
    ToolboxService,
    contract_schema,
    in_process,
    local_samples,
    sample_request,
)
from toolbox.registry import TOOLS


def test_the_container_has_no_network_but_loopback(service: ToolboxService) -> None:
    probe = service.run_offline_command("ls", "/sys/class/net")
    assert probe.returncode == 0, probe.stderr.decode()
    assert probe.stdout.decode().split() == ["lo"]


@pytest.mark.parametrize("tool", [entry.name for entry in TOOLS])
def test_example_request_succeeds_offline(
    service: ToolboxService, tool: str, store_root: Path
) -> None:
    completed = service.run_offline(tool, (REQUESTS_DIR / f"{tool}.json").read_bytes())

    assert completed.returncode == 0, completed.stdout.decode() + completed.stderr.decode()
    output = json.loads(completed.stdout)
    jsonschema.validate(output, contract_schema(tool, "output"))
    local_samples(store_root)
    assert output == in_process(tool, sample_request(tool), store_root)
