"""``tracer serve`` (task T031; contracts/cli.md): what the container runs.

It reads the configuration ``$LIGHTMAPS_CONFIG`` names and the providers' keys from the
environment, builds the application with the registry's adapters and the toolbox client, and
runs it on port 8000 with one worker. A configuration or a prompt that cannot be used stops
it with status 1, naming what is wrong, before anything listens. No server is started here:
the test stands in for ``uvicorn.run``.
"""

import shutil
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.replay.service import API, COMMITTED_CONFIG, FAKE_KEY, PROMPTS_DIR
from tracer import cli, config
from tracer.adapters.anthropic import AnthropicAdapter
from tracer.fixed import SERVE_PORT
from tracer.toolbox import ToolboxClient


def configuration(tmp_path: Path, extra: str = "") -> dict[str, str]:
    """An environment naming a copy of the committed file whose records folder exists."""
    records = tmp_path / "records"
    records.mkdir()
    text = COMMITTED_CONFIG.read_text(encoding="utf-8")
    assert 'records_dir = "/records"' in text
    text = text.replace('records_dir = "/records"', f'records_dir = "{records}"{extra}')
    path = tmp_path / "lightmaps.toml"
    path.write_text(text, encoding="utf-8")
    return {config.CONFIG_VARIABLE: str(path)}


class Ran:
    """What ``uvicorn.run`` was given, in place of running anything."""

    def __init__(self) -> None:
        self.calls: list[tuple[Any, dict[str, Any]]] = []

    def __call__(self, app: Any, **options: Any) -> None:
        self.calls.append((app, options))


@pytest.fixture
def ran(monkeypatch: pytest.MonkeyPatch) -> Ran:
    stand_in = Ran()
    monkeypatch.setattr(cli.uvicorn, "run", stand_in)
    return stand_in


def use(monkeypatch: pytest.MonkeyPatch, environ: dict[str, str]) -> None:
    for name in ("LIGHTMAPS_CONFIG", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    for name, value in environ.items():
        monkeypatch.setenv(name, value)


def test_the_prompts_folder_is_the_projects_own() -> None:
    assert cli.PROMPTS_DIR == PROMPTS_DIR
    assert (cli.PROMPTS_DIR / "system.md").is_file()


def test_serve_runs_the_application_on_the_fixed_port_with_one_worker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ran: Ran
) -> None:
    use(monkeypatch, configuration(tmp_path))

    assert cli.main(["serve"]) == 0

    [(app, options)] = ran.calls
    assert isinstance(app, FastAPI)
    assert options == {"host": "0.0.0.0", "port": SERVE_PORT, "workers": 1, "access_log": False}


def test_without_a_configuration_it_stops_before_anything_listens(
    monkeypatch: pytest.MonkeyPatch, ran: Ran, capsys: pytest.CaptureFixture[str]
) -> None:
    use(monkeypatch, {})

    assert cli.main(["serve"]) == 1

    assert ran.calls == []
    said = capsys.readouterr().err
    assert said.startswith("tracer: cannot start\n")
    assert "$LIGHTMAPS_CONFIG" in said


def test_an_unknown_setting_stops_it_naming_the_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ran: Ran, capsys: pytest.CaptureFixture[str]
) -> None:
    use(monkeypatch, configuration(tmp_path, extra="\nno_such_setting = 1"))

    assert cli.main(["serve"]) == 1

    assert ran.calls == []
    assert "no_such_setting" in capsys.readouterr().err


def test_a_prompt_that_cannot_be_used_stops_it_naming_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ran: Ran, capsys: pytest.CaptureFixture[str]
) -> None:
    prompts = tmp_path / "prompts"
    shutil.copytree(PROMPTS_DIR, prompts)
    with (prompts / "system.md").open("a", encoding="utf-8") as file:
        file.write("\nAt most {no_such_limit}.\n")
    monkeypatch.setattr(cli, "PROMPTS_DIR", prompts)
    use(monkeypatch, configuration(tmp_path))

    assert cli.main(["serve"]) == 1

    assert ran.calls == []
    said = capsys.readouterr().err
    assert said.startswith("tracer: cannot start\n")
    assert "system.md" in said and "no_such_limit" in said


def test_the_service_has_the_registrys_adapter_for_each_key_and_the_toolbox_client(
    tmp_path: Path,
) -> None:
    environ = {**configuration(tmp_path), "ANTHROPIC_API_KEY": FAKE_KEY}

    app = cli.service(environ)

    deps = app.state.deps
    assert list(deps.adapters) == ["anthropic"]
    assert isinstance(deps.adapters["anthropic"], AnthropicAdapter)
    assert isinstance(deps.toolbox, ToolboxClient)
    settings = TestClient(app).get(f"{API}/settings").json()
    present = {provider["id"]: provider["key_present"] for provider in settings["providers"]}
    assert present == {"anthropic": True, "openai": False, "google": False}
    assert FAKE_KEY not in str(settings)


def test_a_key_that_is_only_blanks_is_no_key(tmp_path: Path) -> None:
    environ = {**configuration(tmp_path), "ANTHROPIC_API_KEY": "   "}

    assert cli.service(environ).state.deps.adapters == {}
