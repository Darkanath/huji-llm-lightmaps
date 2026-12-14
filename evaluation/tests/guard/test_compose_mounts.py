"""The evaluation's service in the committed compose.yaml (plan.md, "The container").

The container is given five folders and nothing else, read only except the results, no
network and no environment file, so that `.env` and the network are never in it (spec
FR-025). The project has no YAML library (research R2), so the service's block is read by
its indentation, which is all this file's own layout needs.
"""

from pathlib import Path

import pytest

COMPOSE = Path(__file__).resolve().parents[3] / "compose.yaml"

EXPECTED_MOUNTS = {
    "./config:/repo/config:ro",
    "./evaluation:/repo/evaluation:ro",
    "./docs/results:/repo/docs/results",
    "./out:/repo/out:ro",
    "./data/records:/repo/data/records:ro",
}


def _service_block(text: str, name: str) -> list[str]:
    """The lines of one service under `services:`, comments and blank lines left out."""
    lines = text.splitlines()
    try:
        start = lines.index(f"  {name}:")
    except ValueError:
        pytest.fail(f"compose.yaml has no service {name!r}")
    block: list[str] = []
    for line in lines[start + 1 :]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if len(line) - len(line.lstrip(" ")) <= 2:
            break
        block.append(line)
    return block


def _key_lines(block: list[str]) -> dict[str, list[str]]:
    """Each key of the service (indent 4) with the lines below it."""
    keys: dict[str, list[str]] = {}
    current = ""
    for line in block:
        if len(line) - len(line.lstrip(" ")) == 4:
            key, _, value = line.strip().partition(":")
            current = key
            keys[current] = [value.strip()] if value.strip() else []
        else:
            keys[current].append(line.strip())
    return keys


def _service() -> dict[str, list[str]]:
    return _key_lines(_service_block(COMPOSE.read_text(encoding="utf-8"), "evaluation"))


def _mounts(text: str) -> list[str]:
    """The evaluation service's mounts; fails unless there is at least one, each a list item."""
    keys = _key_lines(_service_block(text, "evaluation"))
    if "volumes" not in keys:
        pytest.fail("the evaluation service has no volumes block")
    lines = keys["volumes"]
    if not lines:
        pytest.fail("the evaluation service's volumes block is empty")
    mounts: list[str] = []
    for line in lines:
        if not line.startswith("- "):
            pytest.fail(f"the evaluation service's volumes hold {line!r}, not a list item")
        mounts.append(line.removeprefix("- ").strip().strip('"'))
    return mounts


# The guard must never pass having read no mounts: a missing service, a missing volumes
# block or an empty one fails it.
SERVICE_WITHOUT_VOLUMES = """\
services:
  evaluation:
    network_mode: none
"""

SERVICE_WITH_EMPTY_VOLUMES = """\
services:
  evaluation:
    volumes:
    network_mode: none
"""

NO_SERVICE = """\
services:
  toolbox:
    volumes:
      - ./config:/config:ro
"""


@pytest.mark.parametrize(
    "text",
    [NO_SERVICE, SERVICE_WITHOUT_VOLUMES, SERVICE_WITH_EMPTY_VOLUMES],
    ids=["no service", "no volumes", "empty volumes"],
)
def test_the_guard_fails_when_it_reads_no_mounts(text: str) -> None:
    with pytest.raises(pytest.fail.Exception):
        _mounts(text)


def test_the_committed_file_gives_five_mounts() -> None:
    assert len(_mounts(COMPOSE.read_text(encoding="utf-8"))) == 5


def test_the_service_mounts_exactly_the_five_folders() -> None:
    assert set(_mounts(COMPOSE.read_text(encoding="utf-8"))) == EXPECTED_MOUNTS


def test_only_the_results_are_writable() -> None:
    for mount in _mounts(COMPOSE.read_text(encoding="utf-8")):
        if mount.startswith("./docs/results:"):
            assert not mount.endswith(":ro")
        else:
            assert mount.endswith(":ro"), mount


def test_the_service_has_no_network() -> None:
    assert _service()["network_mode"] == ["none"]


def test_the_service_has_no_environment_file() -> None:
    assert "env_file" not in _service()


def test_the_service_is_in_its_own_profile() -> None:
    assert _service()["profiles"] == ["[evaluation]"]
