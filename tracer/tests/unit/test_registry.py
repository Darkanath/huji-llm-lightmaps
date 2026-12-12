"""The adapter registry (task T017): the one place a provider is named.

It gives the configuration loader the adapter names and the effort levels each accepts, and
builds an adapter from a key. It imports no provider SDK until an adapter is built.
"""

import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

from tracer.adapters import registry
from tracer.adapters.registry import ADAPTERS, AdapterEntry, effort_levels

REPOSITORY = Path(__file__).resolve().parents[3]
COMMITTED: dict[str, Any] = tomllib.loads(
    (REPOSITORY / "config" / "lightmaps.toml").read_text(encoding="utf-8")
)


def test_the_registry_holds_the_adapters_the_shipped_configuration_names() -> None:
    named = {table["adapter"] for table in COMMITTED["tracer"]["providers"].values()}

    assert set(ADAPTERS) == named == {"anthropic", "openai", "google"}
    assert all(isinstance(entry, AdapterEntry) for entry in ADAPTERS.values())


def test_each_adapter_states_the_effort_levels_its_providers_parameter_takes() -> None:
    """Read in the installed SDKs' own types (research R4): anthropic ``output_config.effort``,
    openai ``reasoning.effort``, google-genai ``generation_config.thinking_level``."""
    assert effort_levels() == {
        "anthropic": ("low", "medium", "high", "xhigh", "max"),
        "openai": ("none", "minimal", "low", "medium", "high", "xhigh", "max"),
        "google": ("minimal", "low", "medium", "high", "xhigh"),
    }


def test_every_effort_of_the_shipped_configuration_is_one_its_adapter_accepts() -> None:
    tracer = COMMITTED["tracer"]
    levels = effort_levels()

    for provider in COMMITTED["workspace"]["providers"]:
        adapter = tracer["providers"][provider["id"]]["adapter"]
        for model in provider["models"]:
            assert tracer["models"][model["id"]]["effort"] in levels[adapter], model["id"]


def test_the_levels_of_other_adapters_can_be_asked_for() -> None:
    """Tests give ``create_app`` adapters of their own under the configured names."""

    def build(api_key: str) -> Any:
        raise AssertionError("not built here")

    assert effort_levels({"mine": AdapterEntry(("a", "b"), build)}) == {"mine": ("a", "b")}


def test_the_registry_cannot_be_changed() -> None:
    try:
        ADAPTERS["other"] = ADAPTERS["anthropic"]  # type: ignore[index]
    except TypeError:
        return
    raise AssertionError("the registry accepted a new adapter")


def test_importing_the_interface_and_the_registry_imports_no_provider_sdk() -> None:
    """An SDK is imported when its adapter is built, so a provider without a key costs nothing
    and the suite never loads one."""
    code = (
        "import sys\n"
        "import tracer.adapters.base, tracer.adapters.registry\n"
        "loaded = [n for n in ('anthropic', 'openai', 'google.genai') if n in sys.modules]\n"
        "print(','.join(loaded))\n"
    )

    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == ""


def test_nothing_in_the_package_refers_to_the_replay_adapter() -> None:
    package = Path(registry.__file__).resolve().parents[1]

    found = [
        str(path.relative_to(package))
        for path in sorted(package.rglob("*.py"))
        if "replay" in path.read_text(encoding="utf-8").lower()
    ]

    assert found == []
