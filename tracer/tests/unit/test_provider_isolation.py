"""Providers are known to the adapters only, and a model is configuration (task T043; FR-059,
FR-061, SC-017; constitution, Principle III).

Three things are held here:

* no file of the package outside ``tracer/adapters/`` imports a provider's SDK;
* no file of the package outside the provider adapters, and no prompt, names a provider, a
  model or a key's variable. The names searched for are not written here: they are read from
  the shared configuration (the providers, their models, the identifiers, the variables) and
  from the registry, so a provider or a model added later is searched for as well;
* a model added to the configuration, and nothing else changed, is offered and can trace.

Inside ``tracer/adapters/`` the interface, the retries and the package's own file name no
provider either; only the registry and each provider's own module do.
"""

import ast
import re
import tomllib
from pathlib import Path
from typing import Any

import httpx

from tests.replay.clock import HandClock
from tests.replay.scripted import ScriptedTeam
from tests.replay.service import (
    API,
    COMMITTED_CONFIG,
    Service,
    environ_with_keys,
    image_bytes,
    iter_sse,
    replay_entries,
    team_prompts,
)
from tests.replay.toolbox import FakeToolbox
from tracer import config
from tracer.adapters.registry import ADAPTERS, effort_levels
from tracer.api.app import create_app
from tracer.store import Store

PACKAGE = Path(config.__file__).resolve().parent
ADAPTERS_DIR = PACKAGE / "adapters"
PROMPTS = PACKAGE.parents[1] / "prompts"
COMMITTED: dict[str, Any] = tomllib.loads(COMMITTED_CONFIG.read_text(encoding="utf-8"))

SDK_PACKAGES = ("anthropic", "openai", "google")
"""The import names of the three SDKs' top packages (research R1)."""

SHARED_BY_ALL_ADAPTERS = ("__init__.py", "base.py", "retry.py")
"""The files of ``tracer/adapters/`` that belong to no provider."""


def provider_words() -> set[str]:
    """Every word that names a provider or one of its models, in lower case: from the shared
    configuration and the registry."""
    words: set[str] = set(SDK_PACKAGES) | set(ADAPTERS)
    for provider in COMMITTED["workspace"]["providers"]:
        words.add(provider["id"])
        words.update(provider["name"].split())
        for model in provider["models"]:
            words.add(model["id"])
            words.update(model["name"].split())
    for table in COMMITTED["tracer"]["providers"].values():
        words.add(table["key_variable"])
    for table in COMMITTED["tracer"]["models"].values():
        words.add(table["provider_model"])
    return {word.lower() for word in words}


def names_in(text: str, words: set[str]) -> list[str]:
    """The words found in ``text`` as whole words, whatever their case."""
    return sorted(
        word
        for word in words
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(word)}(?![A-Za-z0-9])", text, re.IGNORECASE)
    )


def outside_the_provider_adapters() -> list[Path]:
    """Every file of the package that belongs to no provider, and every prompt."""
    in_package = [
        path
        for path in sorted(PACKAGE.rglob("*"))
        if path.is_file()
        and "__pycache__" not in path.parts
        and (ADAPTERS_DIR not in path.parents or path.name in SHARED_BY_ALL_ADAPTERS)
    ]
    return in_package + sorted(path for path in PROMPTS.iterdir() if path.is_file())


def imported_packages(source: str) -> set[str]:
    """The top package of every import of a Python source."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.add(node.module.split(".")[0])
    return found


# --- the search itself ------------------------------------------------------------------------


def test_the_words_searched_for_come_from_the_configuration_and_the_registry() -> None:
    words = provider_words()

    assert len(COMMITTED["workspace"]["providers"]) == 3
    for provider in COMMITTED["workspace"]["providers"]:
        assert provider["id"] in words
        for model in provider["models"]:
            assert model["id"] in words
            assert COMMITTED["tracer"]["models"][model["id"]]["provider_model"] in words
    assert set(SDK_PACKAGES) <= words


def test_the_search_finds_a_name_whatever_its_case_and_leaves_other_words_alone() -> None:
    words = {"sol", "opus", "gpt-6.2-sol", "openai_api_key"}

    assert names_in("uses Sol for this", words) == ["sol"]
    assert names_in('model = "gpt-6.2-sol"', words) == ["gpt-6.2-sol", "sol"]
    assert names_in("os.environ['OPENAI_API_KEY']", words) == ["openai_api_key"]
    assert names_in("the solid walls of a magnum opusculum, resolved", words) == []


def test_the_search_covers_the_package_and_the_prompts_and_not_the_provider_adapters() -> None:
    searched = {
        path.relative_to(PACKAGE.parents[1]).as_posix()
        for path in (outside_the_provider_adapters())
    }

    assert "src/tracer/agent/graph.py" in searched
    assert "src/tracer/config.py" in searched
    assert "src/tracer/adapters/base.py" in searched
    assert "prompts/system.md" in searched
    assert "src/tracer/adapters/registry.py" not in searched
    assert not any(name.startswith("src/tracer/adapters/google") for name in searched)


# --- what is held -----------------------------------------------------------------------------


def test_no_file_outside_the_adapters_imports_a_provider_sdk() -> None:
    found = {
        path.relative_to(PACKAGE).as_posix(): sorted(imported)
        for path in sorted(PACKAGE.rglob("*.py"))
        if ADAPTERS_DIR not in path.parents
        and (imported := imported_packages(path.read_text(encoding="utf-8")) & set(SDK_PACKAGES))
    }

    assert found == {}


def test_the_files_all_adapters_share_import_no_provider_sdk() -> None:
    for name in (*SHARED_BY_ALL_ADAPTERS, "registry.py"):
        imported = imported_packages((ADAPTERS_DIR / name).read_text(encoding="utf-8"))
        assert imported & set(SDK_PACKAGES) == set(), name


def test_no_file_outside_the_provider_adapters_names_a_provider_or_a_model() -> None:
    words = provider_words()

    found = {
        path.relative_to(PACKAGE.parents[1]).as_posix(): named
        for path in outside_the_provider_adapters()
        if (named := names_in(path.read_text(encoding="utf-8", errors="replace"), words))
    }

    assert found == {}


# --- a model is configuration -----------------------------------------------------------------

NEW_MODEL = "a-model-added-later"
NEW_IDENTIFIER = "its-providers-own-identifier-9"


def configuration_with_one_more_model(folder: Path) -> Path:
    """The committed configuration with one model added to its first provider, and the
    records folder of the test. Nothing else differs."""
    text = COMMITTED_CONFIG.read_text(encoding="utf-8")
    first_models = text.index("models = [", text.index("[[workspace.providers]]"))
    opening = first_models + len("models = [")
    text = (
        text[:opening]
        + f'\n    {{ id = "{NEW_MODEL}", name = "Added", description = "By a test" }},'
        + text[opening:]
    )
    records = folder / "records"
    records.mkdir()
    text, replaced = re.subn(
        r"^records_dir = .*$", f'records_dir = "{records}"', text, count=1, flags=re.M
    )
    assert replaced == 1
    text += (
        f"\n[tracer.models.{NEW_MODEL}]\n"
        f'provider_model = "{NEW_IDENTIFIER}"\n'
        'effort = "medium"\n'
        f"[tracer.models.{NEW_MODEL}.prices]\n"
        'input = "1.00"\ncached_input = "0.10"\ncache_write = "1.25"\noutput = "5.00"\n'
    )
    path = folder / "lightmaps.toml"
    path.write_text(text, encoding="utf-8")
    return path


async def test_a_model_added_to_the_configuration_is_offered_and_traces(tmp_path: Path) -> None:
    """SC-017: the configuration is edited and the service started again; no code differs."""
    path = configuration_with_one_more_model(tmp_path)
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    (prompts / "system.md").write_text("You trace maps.\n", encoding="utf-8")
    for phase in COMMITTED["tracer"]["phases"]:
        (prompts / phase["prompt"]).write_text(f"Phase: {phase['name']}.\n", encoding="utf-8")
    team_prompts(prompts)
    settings = config.load({config.CONFIG_VARIABLE: str(path)}, prompts, effort_levels())
    clock = HandClock()
    # The committed configuration says the team traces.
    entries, adapter = replay_entries(ScriptedTeam(), clock)
    store = Store(tmp_path / "store")
    toolbox = FakeToolbox(store, clock)
    app = create_app(settings, environ_with_keys(), entries, toolbox, clock, store=store)
    first_provider: str = COMMITTED["workspace"]["providers"][0]["id"]

    async with Service(app) as service, service.client() as http:
        listed = (await http.get(f"{API}/settings")).json()
        offered = {
            provider["id"]: [model["id"] for model in provider["models"]]
            for provider in listed["providers"]
        }
        submitted = await http.post(
            f"{API}/maps", params={"filename": "map.png"}, content=image_bytes(400, 300)
        )
        map_id = submitted.json()["map_id"]
        grid = await http.put(
            f"{API}/maps/{map_id}/grid", json={"columns": 4, "crop_consent": False}
        )
        start = {"map_id": map_id, "model_id": NEW_MODEL, "changeable_geometry": True}
        started = await http.post(f"{API}/traces", json=start)
        events = await _events(http, started)

    assert NEW_MODEL in offered[first_provider]
    assert (submitted.status_code, grid.status_code, started.status_code) == (201, 200, 201)
    assert events[-1]["type"] == "completed"
    assert events[-1]["model"]["id"] == NEW_MODEL
    assert {request.provider_model for request in adapter.requests} == {NEW_IDENTIFIER}
    assert {request.effort for request in adapter.requests} == {"medium"}


async def _events(http: httpx.AsyncClient, started: httpx.Response) -> list[dict[str, Any]]:
    async with http.stream("GET", started.json()["events_url"]) as stream:
        return [item.data async for item in iter_sse(stream) if item.comment is None]
