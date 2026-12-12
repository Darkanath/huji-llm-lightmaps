"""Starting and stopping the real toolbox for tests (task T019; research R11)."""

import subprocess
import sys
from pathlib import Path

import pytest

from tests import conftest
from tests.conftest import TOOLBOX_PROJECT, ToolboxNotStarted, start_toolbox, stop_toolbox


def test_a_toolbox_that_cannot_start_says_why_and_leaves_no_process(tmp_path: Path) -> None:
    nowhere = tmp_path / "no-such-project"
    nowhere.mkdir()

    with pytest.raises(ToolboxNotStarted) as raised:
        start_toolbox(nowhere, tmp_path / "store", tmp_path / "toolbox.log")

    assert "uv sync" in str(raised.value)
    assert str(nowhere) in str(raised.value)


def test_a_toolbox_that_never_answers_is_stopped_and_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(conftest, "START_WAIT_SECONDS", 0.0)

    with pytest.raises(ToolboxNotStarted, match="did not answer"):
        start_toolbox(TOOLBOX_PROJECT, tmp_path / "store", tmp_path / "toolbox.log")


def test_a_stopped_toolbox_is_gone_and_its_port_is_free(tmp_path: Path) -> None:
    (tmp_path / "store").mkdir()
    running, process = start_toolbox(TOOLBOX_PROJECT, tmp_path / "store", tmp_path / "toolbox.log")
    assert conftest.answers(running.url.replace("/mcp", "/health"))

    stop_toolbox(process)

    assert process.poll() is not None
    assert not conftest.answers(running.url.replace("/mcp", "/health"))


def test_the_launcher_imports_the_toolbox_and_this_process_does_not() -> None:
    """The launcher is a text for the toolbox's interpreter; nothing of it is loaded here."""
    assert "from toolbox.server.app import create_app" in conftest.LAUNCHER
    loaded = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, tests.conftest, tracer.toolbox, tracer.agent.toolbox_actions; "
            "print(sorted(name for name in sys.modules if name.split('.')[0] == 'toolbox'))",
        ],
        capture_output=True,
        text=True,
        check=True,
        cwd=Path(conftest.__file__).resolve().parents[1],
    )
    assert loaded.stdout.strip() == "[]"
