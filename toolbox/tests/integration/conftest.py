"""The container the integration tests run against, and helpers for talking to it.

Every test in this directory is marked ``integration`` and so is deselected by default; run them
with ``uv run pytest -m integration``. The exception is the timing test, marked ``performance``
and run alone with ``uv run pytest -m performance``. They need Docker and Docker Compose.

One container serves the whole session. It is started from the repository's ``compose.yaml``
under a Compose project name of its own, with an override that gives the image a fixed tag and
publishes port 8000 on a free loopback port chosen at run time, so it never collides with a
toolbox already running. Its volume belongs to that project and is removed with it. The sample
maps are loaded into the volume by following ``specs/001-agent-toolbox/contracts/store-layout.md``
(the container is used only to run ``cat`` and ``mv`` inside it).

Once the image is built, nothing here touches the network: the tests talk to the container on
loopback only. If the image cannot be built, for example offline with no base image cached, an
image already tagged is used, with a warning; with neither, the session fails saying so.
"""

import hashlib
import json
import secrets
import socket
import subprocess
import time
import urllib.error
import urllib.request
import warnings
from collections.abc import AsyncIterator, Generator, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import pytest
from fastmcp import Client
from fastmcp.client.client import CallToolResult
from mcp.types import TextContent

from tests.conftest import SAMPLE_MAP_NAMES, SAMPLE_MAPS_DIR, TOOLBOX_DIR
from toolbox import invoke

REPOSITORY_DIR: Final = TOOLBOX_DIR.parent
COMPOSE_FILE: Final = REPOSITORY_DIR / "compose.yaml"
SERVICE: Final = "toolbox"
IMAGE: Final = "lightmap-toolbox:integration"
"""The tag the override gives the built image, so every session reuses one image."""
SCHEMAS_DIR: Final = TOOLBOX_DIR / "contracts" / "schemas"
REQUESTS_DIR: Final = TOOLBOX_DIR / "samples" / "requests"

STARTUP_TIMEOUT_S: Final = 60.0
BUILD_TIMEOUT_S: Final = 1800.0
COMMAND_TIMEOUT_S: Final = 300.0

INTEGRATION_DIR: Final = Path(__file__).resolve().parent


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Mark every test in this directory ``integration``. Runs before ``-m`` deselects.

    A test marked ``performance`` is left out, so ``-m integration`` does not run it: it is
    timed alone, with no other test containers competing for the machine.
    """
    for item in items:
        if INTEGRATION_DIR in item.path.parents and not item.get_closest_marker("performance"):
            item.add_marker(pytest.mark.integration)


# ---------------------------------------------------------------------------- the store


def store_identifier(prefix: str, data: bytes) -> str:
    """``<prefix>`` and the first 16 hexadecimal digits of the SHA-256 of ``data``."""
    return prefix + hashlib.sha256(data).hexdigest()[:16]


_DIRECTORIES: Final = {"img-": "images", "doc-": "documents"}

_WRITE_SCRIPT: Final = """
set -e
directory="/data/$1"
mkdir -p "$directory"
for existing in "$directory/$2".*; do
    [ -e "$existing" ] && exit 0
done
temporary="$directory/.tmp-$3"
cat > "$temporary"
mv "$temporary" "$directory/$2.$4"
"""
"""Steps 2 to 4 of "Writing a file": stop if present, write a temporary file, rename it."""

_READ_SCRIPT: Final = """
set -e
for found in "/data/$1/$2".*; do
    [ -e "$found" ] || exit 3
    cat "$found"
done
"""
""""Reading a file": the one ``<identifier>.*`` in the prefix's directory."""


# -------------------------------------------------------------------------- the service


class IntegrationSetupError(RuntimeError):
    """The container could not be built or started."""


@dataclass(frozen=True)
class ToolboxService:
    """One toolbox container, started with Compose under its own project name."""

    project: str
    port: int
    override: Path

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def mcp_url(self) -> str:
        return f"{self.base_url}/mcp"

    @property
    def volume(self) -> str:
        """The Docker volume the store lives on, as Compose names it for this project."""
        return f"{self.project}_lightmap-data"

    def compose(
        self,
        *arguments: str,
        stdin: bytes | None = None,
        timeout: float = COMMAND_TIMEOUT_S,
    ) -> subprocess.CompletedProcess[bytes]:
        """Run ``docker compose`` for this project; raises if it fails."""
        command = [
            "docker",
            "compose",
            "--project-name",
            self.project,
            "--file",
            str(COMPOSE_FILE),
            "--file",
            str(self.override),
            *arguments,
        ]
        return _run(command, stdin=stdin, timeout=timeout)

    # The store, by the layout contract.

    def put(self, data: bytes, prefix: str, extension: str) -> str:
        """Write ``data`` to the volume as store-layout.md says; return its identifier."""
        identifier = store_identifier(prefix, data)
        self.compose(
            "exec",
            "--no-TTY",
            SERVICE,
            "sh",
            "-c",
            _WRITE_SCRIPT,
            "sh",
            _DIRECTORIES[prefix],
            identifier,
            secrets.token_hex(8),
            extension,
            stdin=data,
        )
        return identifier

    def read(self, identifier: str) -> bytes:
        """The bytes stored under ``identifier``, found as store-layout.md says."""
        prefix = identifier[:4]
        return self.compose(
            "exec", "--no-TTY", SERVICE, "sh", "-c", _READ_SCRIPT, "sh",
            _DIRECTORIES[prefix], identifier,
        ).stdout  # fmt: skip

    def stored_names(self, directory: str) -> list[str]:
        """The file names in one directory of the store, sorted, hidden ones included."""
        listing = self.compose("exec", "--no-TTY", SERVICE, "ls", "-A", f"/data/{directory}")
        return sorted(listing.stdout.decode().split())

    def run_offline(self, tool: str, request: bytes) -> subprocess.CompletedProcess[bytes]:
        """Run one tool from the command line, its request on standard input, in a new
        container on this project's volume with networking disabled."""
        return self.run_offline_command("toolbox", tool, "--input", "-", stdin=request)

    def run_offline_command(
        self, *command: str, stdin: bytes | None = None
    ) -> subprocess.CompletedProcess[bytes]:
        """Run ``command`` in a new container of the tested image, on this project's volume,
        with networking disabled (``--network none``). Does not raise when it fails."""
        docker = [
            "docker", "run", "--rm", "--interactive", "--network", "none",
            "--volume", f"{self.volume}:/data", IMAGE, *command,
        ]  # fmt: skip
        return subprocess.run(
            docker, input=stdin, capture_output=True, timeout=COMMAND_TIMEOUT_S, check=False
        )

    def health(self) -> tuple[int, dict[str, Any]]:
        """``GET /health``: the status and the parsed body."""
        with urllib.request.urlopen(f"{self.base_url}/health", timeout=5) as response:
            return response.status, json.loads(response.read())


def _run(
    command: Sequence[str], *, stdin: bytes | None = None, timeout: float
) -> subprocess.CompletedProcess[bytes]:
    result = subprocess.run(command, input=stdin, capture_output=True, timeout=timeout, check=False)
    if result.returncode != 0:
        raise IntegrationSetupError(
            f"{' '.join(command[:8])} ... exited with {result.returncode}:\n"
            + result.stderr.decode(errors="replace")[-4000:]
        )
    return result


def free_port() -> int:
    """A TCP port free on loopback now."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _write_override(directory: Path, port: int) -> Path:
    path = directory / "compose.integration.yaml"
    path.write_text(
        "services:\n"
        f"  {SERVICE}:\n"
        f"    image: {IMAGE}\n"
        "    ports: !override\n"
        f'      - "127.0.0.1:{port}:8000"\n',
        encoding="utf-8",
    )
    return path


def _image_present() -> bool:
    result = subprocess.run(
        ["docker", "image", "inspect", IMAGE], capture_output=True, timeout=60, check=False
    )
    return result.returncode == 0


def _build(service: ToolboxService) -> None:
    try:
        service.compose("build", SERVICE, timeout=BUILD_TIMEOUT_S)
    except IntegrationSetupError as failure:
        if not _image_present():
            raise IntegrationSetupError(
                f"the toolbox image could not be built and {IMAGE} is not present; build it "
                "once with network access (docker compose build), then the tests run "
                f"offline.\n{failure}"
            ) from failure
        warnings.warn(
            f"the toolbox image could not be built; testing the existing {IMAGE}, which may "
            f"not match the source.\n{failure}",
            stacklevel=1,
        )


def _wait_for_health(service: ToolboxService) -> None:
    deadline = time.monotonic() + STARTUP_TIMEOUT_S
    last: object = None
    while time.monotonic() < deadline:
        try:
            status, _ = service.health()
            if status == 200:
                return
            last = status
        except (OSError, urllib.error.URLError, ValueError) as exc:
            last = exc
        time.sleep(0.2)
    raise IntegrationSetupError(
        f"/health did not answer 200 within {STARTUP_TIMEOUT_S:g} s (last: {last!r})"
    )


def load_samples(service: ToolboxService) -> dict[str, str]:
    """Every sample map's image and document, written to the volume; identifiers by file name."""
    loaded: dict[str, str] = {}
    for name in SAMPLE_MAP_NAMES:
        image = SAMPLE_MAPS_DIR / f"{name}.png"
        document = SAMPLE_MAPS_DIR / f"{name}.dd2vtt"
        loaded[image.name] = service.put(image.read_bytes(), "img-", "png")
        loaded[document.name] = service.put(document.read_bytes(), "doc-", "dd2vtt")
    return loaded


@dataclass(frozen=True)
class StartedToolbox:
    service: ToolboxService
    samples: dict[str, str]
    """The identifier of each sample file loaded, by file name."""


def start_toolbox(directory: Path) -> Generator[StartedToolbox]:
    """Build, start, wait for ``/health``, load the samples; yield; always tear down.

    A generator, so the fixture and a script can both use it: everything after the ``yield``
    runs whether the tests passed, failed or were interrupted.
    """
    _require_docker()
    port = free_port()
    service = ToolboxService(
        project=f"toolbox-it-{secrets.token_hex(4)}",
        port=port,
        override=_write_override(directory, port),
    )
    try:
        _build(service)
        service.compose("up", "--detach", "--no-build", SERVICE)
        _wait_for_health(service)
        samples = load_samples(service)
        yield StartedToolbox(service, samples)
    except IntegrationSetupError:
        _print_logs(service)
        raise
    finally:
        service.compose("down", "--volumes", "--remove-orphans", "--timeout", "5")


def _require_docker() -> None:
    try:
        _run(["docker", "compose", "version"], timeout=30)
        _run(["docker", "info", "--format", "{{.ServerVersion}}"], timeout=30)
    except (OSError, IntegrationSetupError) as exc:
        raise IntegrationSetupError(
            f"the integration tests need Docker with Compose, and it is not available: {exc}"
        ) from exc


def _print_logs(service: ToolboxService) -> None:
    try:
        logs = service.compose("logs", "--no-color", SERVICE).stdout.decode(errors="replace")
    except IntegrationSetupError as exc:
        logs = str(exc)
    print(f"--- logs of {service.project} ---\n{logs[-8000:]}")


# ----------------------------------------------------------------------------- fixtures


@pytest.fixture(scope="session")
def toolbox(tmp_path_factory: pytest.TempPathFactory) -> Iterator[StartedToolbox]:
    """The running toolbox container, with the sample maps in its volume."""
    started = start_toolbox(tmp_path_factory.mktemp("compose"))
    try:
        yield next(started)
    except IntegrationSetupError as exc:
        pytest.fail(str(exc), pytrace=False)
    finally:
        started.close()


@pytest.fixture
def service(toolbox: StartedToolbox) -> ToolboxService:
    return toolbox.service


@pytest.fixture
async def client(toolbox: StartedToolbox) -> AsyncIterator[Client[Any]]:
    """A FastMCP client, connected to the container over streamable HTTP."""
    async with Client(toolbox.service.mcp_url, timeout=120) as connected:
        yield connected


# ------------------------------------------------------------------------------ helpers


def contract_schema(tool: str, kind: str) -> dict[str, Any]:
    """The committed schema ``<tool>.<kind>.json``, ``kind`` being ``input`` or ``output``."""
    return json.loads((SCHEMAS_DIR / f"{tool}.{kind}.json").read_text(encoding="utf-8"))


def sample_request(tool: str) -> dict[str, Any]:
    """The tool's example request in ``samples/requests/``."""
    return json.loads((REQUESTS_DIR / f"{tool}.json").read_text(encoding="utf-8"))


def in_process(tool: str, arguments: dict[str, Any], root: Path) -> dict[str, Any]:
    """What the tool returns in this process on the store at ``root``, as JSON."""
    return invoke.invoke(tool, arguments, root).model_dump(mode="json")


def local_samples(root: Path) -> None:
    """The sample maps in a local store, as the container's volume holds them."""
    for name in SAMPLE_MAP_NAMES:
        for prefix, extension in (("img-", "png"), ("doc-", "dd2vtt")):
            data = (SAMPLE_MAPS_DIR / f"{name}.{extension}").read_bytes()
            directory = root / _DIRECTORIES[prefix]
            directory.mkdir(parents=True, exist_ok=True)
            (directory / f"{store_identifier(prefix, data)}.{extension}").write_bytes(data)


def error_body(result: CallToolResult) -> dict[str, Any]:
    """The standard error body a failed call carries, its one text block parsed."""
    assert result.is_error, f"the call succeeded: {result.structured_content}"
    [block] = result.content
    assert isinstance(block, TextContent)
    return json.loads(block.text)
