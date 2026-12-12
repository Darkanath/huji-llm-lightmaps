"""The ``standin`` command line: both sub-commands parse; ``contract --check`` passes;
``serve`` checks the configuration, then runs the application on the fixed address."""

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI

from standin import cli

REPOSITORY = Path(__file__).resolve().parents[3]
COMMITTED_CONFIG = REPOSITORY / "config" / "lightmaps.toml"


@pytest.mark.parametrize("command", ["serve", "contract"])
def test_the_command_parses(command: str) -> None:
    assert cli.build_parser().parse_args([command]).command == command


def test_the_committed_contract_models_are_current(capsys: pytest.CaptureFixture[str]) -> None:
    # --check compares without writing, so the test never rewrites the generated module.
    assert cli.main(["contract", "--check"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""


def test_an_unknown_command_is_a_usage_error() -> None:
    with pytest.raises(SystemExit) as raised:
        cli.main(["unknown"])

    assert raised.value.code == 2


def must_not_serve(*args: Any, **options: Any) -> None:
    pytest.fail("the application was served")


def test_serve_refuses_to_start_without_a_configuration(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("LIGHTMAPS_CONFIG", raising=False)
    monkeypatch.setattr(cli.uvicorn, "run", must_not_serve)

    status = cli.main(["serve"])

    captured = capsys.readouterr()
    assert status == 1
    assert "$LIGHTMAPS_CONFIG is not set" in captured.err
    assert "Traceback" not in captured.err
    assert captured.out == ""


def test_serve_refuses_to_start_when_the_scenario_has_no_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # The folder the variable names is the one used: it is empty, so no scenario is found.
    monkeypatch.setenv("LIGHTMAPS_CONFIG", str(COMMITTED_CONFIG))
    monkeypatch.setenv("STANDIN_SCENARIOS", str(tmp_path))
    monkeypatch.setattr(cli.uvicorn, "run", must_not_serve)

    status = cli.main(["serve"])

    captured = capsys.readouterr()
    assert status == 1
    assert f"{COMMITTED_CONFIG}: [standin].scenario" in captured.err
    assert str(tmp_path) in captured.err
    assert "Traceback" not in captured.err


def test_serve_runs_one_worker_on_port_8000_with_the_projects_scenarios(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    served = list[tuple[Any, dict[str, Any]]]()
    monkeypatch.setenv("LIGHTMAPS_CONFIG", str(COMMITTED_CONFIG))
    monkeypatch.delenv("STANDIN_SCENARIOS", raising=False)

    def run(app: Any, **options: Any) -> None:
        served.append((app, options))

    def configure_no_logging(**options: Any) -> None:
        return None

    monkeypatch.setattr(cli.uvicorn, "run", run)
    monkeypatch.setattr(cli.logging, "basicConfig", configure_no_logging)

    status = cli.main(["serve"])

    assert status == 0
    ((app, options),) = served
    assert isinstance(app, FastAPI)
    assert options == {"host": "0.0.0.0", "port": 8000, "workers": 1, "access_log": False}
    assert cli.SCENARIOS_DIR == REPOSITORY / "standin" / "scenarios"
