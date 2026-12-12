"""The adapters, by the name the configuration gives them (task T017; plan.md).

This is the one place a provider is named. ``providers.<id>.adapter`` of the configuration is a
key of ``ADAPTERS``; an entry states the effort levels its provider's parameter takes and builds
the adapter from an API key.

Two things were left open by the configuration task and are settled here:

* **The adapter names given to the configuration loader** are this registry's:
  ``config.load(environ, prompts_dir, effort_levels())``. The loader names no adapter itself.
* **Where a model's effort level is checked**: at startup, by the loader, against the levels of
  the adapter of the model's provider, so a level no model of that provider could take stops
  the service naming the setting. The levels are those of the provider's parameter as the
  installed SDK types it (``output_config.effort``, ``reasoning.effort``,
  ``generation_config.thinking_level``). Whether one particular model takes a level is the
  provider's to say: a level it rejects ends the trace's first call as a rejected request, and
  the live identifier check (FR-062) is where that is found before a user does.

An adapter's module, and with it the provider's SDK, is imported only when the adapter is
built, so a provider without a key is never loaded.
"""

import importlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

from tracer.adapters.base import ModelAdapter


@dataclass(frozen=True, slots=True)
class AdapterEntry:
    """One adapter of the registry."""

    efforts: tuple[str, ...]
    """The effort levels the adapter accepts, lowest first."""
    build: Callable[[str], ModelAdapter]
    """Makes the adapter from its provider's API key. The key goes nowhere else."""


def _lazy(module: str, factory: str) -> Callable[[str], ModelAdapter]:
    """A builder that imports the adapter's module on first use."""

    def build(api_key: str) -> ModelAdapter:
        make: Callable[[str], ModelAdapter] = getattr(importlib.import_module(module), factory)
        return make(api_key)

    return build


ADAPTERS: Final[Mapping[str, AdapterEntry]] = MappingProxyType(
    {
        "anthropic": AdapterEntry(
            efforts=("low", "medium", "high", "xhigh", "max"),
            build=_lazy("tracer.adapters.anthropic", "AnthropicAdapter"),
        ),
        "openai": AdapterEntry(
            efforts=("none", "minimal", "low", "medium", "high", "xhigh", "max"),
            build=_lazy("tracer.adapters.openai", "OpenAIAdapter"),
        ),
        "google": AdapterEntry(
            efforts=("minimal", "low", "medium", "high", "xhigh"),
            build=_lazy("tracer.adapters.google", "GoogleAdapter"),
        ),
    }
)
"""Every adapter of the service, by name."""


def effort_levels(
    adapters: Mapping[str, AdapterEntry] = ADAPTERS,
) -> dict[str, tuple[str, ...]]:
    """Each adapter's name with the levels it accepts: what ``config.load`` is given."""
    return {name: entry.efforts for name, entry in adapters.items()}
