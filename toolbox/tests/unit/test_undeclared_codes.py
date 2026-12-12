"""An error code a tool has not declared is still returned, but flagged.

``invoke`` checks every code it is about to return against the tool's declared list
(``registry`` entry ``errors``). An undeclared code reaches the caller unchanged; the failure is
marked ``undeclared``, the call's log record says so, and the ``undeclared_error_codes`` fixture
in ``tests/conftest.py`` fails the test during which it happened. The tests here produce one on
purpose, so they empty that fixture's list once they have checked it.
"""

import json
import logging
from pathlib import Path
from typing import Any, Final

import pytest
from fastmcp import Client

from toolbox import cli, invoke
from toolbox.core.errors import GridUnconfirmed
from toolbox.models import CONTRACT_VERSION
from toolbox.server.middleware import CALL_LOGGER, install_middleware
from toolbox.server.register import new_server, register_tools
from toolbox.tools import snap_points

REQUEST: Final = {"points": [{"x": 1, "y": 1}]}


@pytest.fixture
def snap_points_refuses_the_grid(monkeypatch: pytest.MonkeyPatch) -> None:
    """Makes ``snap_points``, which declares no ``grid_unconfirmed``, return one."""

    def refuse(*_: object) -> None:
        raise GridUnconfirmed("the grid is not confirmed", field="grid")

    monkeypatch.setattr(snap_points.core, "snap_points", refuse)


def test_snap_points_does_not_declare_grid_unconfirmed() -> None:
    from toolbox.registry import BY_NAME

    assert "grid_unconfirmed" not in BY_NAME["snap_points"].errors


@pytest.mark.usefixtures("snap_points_refuses_the_grid")
def test_an_undeclared_code_is_returned_unchanged_and_flagged(
    store_root: Path, undeclared_error_codes: list[tuple[str, str]]
) -> None:
    with pytest.raises(invoke.ToolFailed) as caught:
        invoke.invoke("snap_points", REQUEST, store_root)
    assert caught.value.body.code == "grid_unconfirmed"
    assert caught.value.body.message == "the grid is not confirmed"
    assert caught.value.undeclared is True
    assert undeclared_error_codes == [("snap_points", "grid_unconfirmed")]
    undeclared_error_codes.clear()


def test_a_declared_code_is_not_flagged(
    store_root: Path, undeclared_error_codes: list[tuple[str, str]]
) -> None:
    with pytest.raises(invoke.ToolFailed) as caught:
        invoke.invoke("snap_points", {"tolerance": 9}, store_root)
    assert caught.value.undeclared is False
    assert undeclared_error_codes == []


def test_failed_checks_every_failure_it_builds(
    undeclared_error_codes: list[tuple[str, str]],
) -> None:
    failed = invoke.failed("snap_points", GridUnconfirmed("no", field="grid"))
    assert failed.undeclared is True
    assert undeclared_error_codes == [("snap_points", "grid_unconfirmed")]
    undeclared_error_codes.clear()


def test_a_rejection_is_checked_too(undeclared_error_codes: list[tuple[str, str]]) -> None:
    rejected = invoke.rejection("snap_points", [1, 2])
    assert rejected is not None
    assert rejected.body.code == "invalid_input"
    assert rejected.undeclared is False
    assert invoke.rejection("snap_points", REQUEST) is None
    assert undeclared_error_codes == []


@pytest.mark.usefixtures("snap_points_refuses_the_grid")
async def test_the_call_record_carries_an_undeclared_flag(
    store_root: Path,
    caplog: pytest.LogCaptureFixture,
    undeclared_error_codes: list[tuple[str, str]],
) -> None:
    server = new_server("test", CONTRACT_VERSION)
    register_tools(server, store_root)
    install_middleware(server)
    caplog.set_level(logging.INFO)
    async with Client(server) as client:
        result = await client.call_tool("snap_points", REQUEST, raise_on_error=False)
    assert result.is_error
    [record] = [record for record in caplog.records if record.name == CALL_LOGGER]
    line: dict[str, Any] = json.loads(record.getMessage())
    assert line["outcome"] == "grid_unconfirmed"
    assert line["undeclared"] is True
    undeclared_error_codes.clear()


async def test_a_declared_failure_has_no_undeclared_flag_in_its_record(
    store_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    server = new_server("test", CONTRACT_VERSION)
    register_tools(server, store_root)
    install_middleware(server)
    caplog.set_level(logging.INFO)
    async with Client(server) as client:
        await client.call_tool("snap_points", {"tolerance": 9}, raise_on_error=False)
    [record] = [record for record in caplog.records if record.name == CALL_LOGGER]
    assert "undeclared" not in json.loads(record.getMessage())


@pytest.mark.usefixtures("snap_points_refuses_the_grid")
def test_the_command_line_returns_an_undeclared_code_unchanged(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    undeclared_error_codes: list[tuple[str, str]],
) -> None:
    path = tmp_path / "request.json"
    path.write_text(json.dumps(REQUEST), encoding="utf-8")
    assert cli.main(["--data-dir", str(tmp_path), "snap_points", "--input", str(path)]) == 1
    assert json.loads(capsys.readouterr().out)["code"] == "grid_unconfirmed"
    assert undeclared_error_codes == [("snap_points", "grid_unconfirmed")]
    undeclared_error_codes.clear()
