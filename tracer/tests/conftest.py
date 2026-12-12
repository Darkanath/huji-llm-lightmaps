"""Fixtures shared by the tests of this service.

``real_toolbox`` (task T019; research R11) starts the toolbox as it really is: a separate
process, run by the interpreter of the toolbox's own project and environment, on a free port
of the loopback address and with a temporary store. Nothing of the toolbox is imported into
this process: the launcher below is a text handed to that interpreter. It needs no Docker and
no network beyond the loopback address (``uv`` is told to stay offline and to leave the
toolbox's lock file as it is).

It is started once for a test run, by the first test that asks for it, and stopped at the end.
"""

import os
import shutil
import signal
import socket
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

REPOSITORY = Path(__file__).resolve().parents[2]
TOOLBOX_PROJECT = REPOSITORY / "toolbox"
CONFIG_FILE = REPOSITORY / "config" / "lightmaps.toml"
START_WAIT_SECONDS = 60.0
STOP_WAIT_SECONDS = 10.0

# ``toolbox serve`` listens on a fixed port, which a running stack already holds, so the
# toolbox's ASGI application is started on a port of the test's choosing instead.
LAUNCHER = """
import sys
from pathlib import Path

import uvicorn
from toolbox.server.app import create_app

uvicorn.run(
    create_app(Path(sys.argv[1])), host="127.0.0.1", port=int(sys.argv[2]), log_level="warning"
)
"""


@dataclass(frozen=True)
class RealToolbox:
    """A running toolbox: where it answers MCP and where its store is."""

    url: str
    store_root: Path


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


class ToolboxNotStarted(RuntimeError):
    """The real toolbox could not be started; the text says what it said."""


def answers(health_url: str) -> bool:
    """True when the toolbox's health route answers."""
    try:
        with urllib.request.urlopen(health_url, timeout=1.0) as reply:
            return bool(reply.status == 200)
    except (urllib.error.URLError, OSError):
        return False


def stop_toolbox(process: subprocess.Popen[bytes]) -> None:
    """End the launcher and whatever it started: it runs in a process group of its own."""
    for sent in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(process.pid, sent)
        except ProcessLookupError:
            break
        try:
            process.wait(STOP_WAIT_SECONDS)
            break
        except subprocess.TimeoutExpired:
            continue
    process.wait()


def start_toolbox(
    project: Path, store_root: Path, log_path: Path
) -> tuple[RealToolbox, subprocess.Popen[bytes]]:
    """Start the toolbox of ``project`` and wait until it answers; ``ToolboxNotStarted`` if it
    does not, with nothing left running."""
    uv = shutil.which("uv")
    if uv is None:
        raise ToolboxNotStarted("the real toolbox is started with uv, which is not on the path")
    port = _free_port()
    environ = {name: value for name, value in os.environ.items() if name != "VIRTUAL_ENV"}
    environ |= {"LIGHTMAPS_CONFIG": str(CONFIG_FILE), "TOOLBOX_DATA_DIR": str(store_root)}
    command = [uv, "run", "--offline", "--frozen", "--project", str(project)]
    command += ["python", "-c", LAUNCHER, str(store_root), str(port)]
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            command,
            cwd=project,
            env=environ,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    waited_from = time.monotonic()
    while not answers(f"http://127.0.0.1:{port}/health"):
        said = log_path.read_text(encoding="utf-8", errors="replace")[-2000:]
        if process.poll() is not None:
            stop_toolbox(process)
            raise ToolboxNotStarted(
                f"the toolbox did not start from {project} (exit code {process.returncode}). "
                f"Its environment must exist: run `uv sync` there. It said:\n{said}"
            )
        if time.monotonic() - waited_from > START_WAIT_SECONDS:
            stop_toolbox(process)
            raise ToolboxNotStarted(
                f"the toolbox did not answer within {START_WAIT_SECONDS:g} s:\n{said}"
            )
        time.sleep(0.05)
    return RealToolbox(url=f"http://127.0.0.1:{port}/mcp", store_root=store_root), process


@pytest.fixture(scope="session")
def real_toolbox(tmp_path_factory: pytest.TempPathFactory) -> Iterator[RealToolbox]:
    """The real toolbox on a free loopback port and a temporary store."""
    store_root = tmp_path_factory.mktemp("toolbox-store")
    log_path = tmp_path_factory.mktemp("toolbox-log") / "toolbox.log"
    try:
        running, process = start_toolbox(TOOLBOX_PROJECT, store_root, log_path)
    except ToolboxNotStarted as error:
        pytest.fail(str(error))
    try:
        yield running
    finally:
        stop_toolbox(process)
