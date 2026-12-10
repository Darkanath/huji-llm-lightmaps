"""The single table of tools, built from the modules in ``toolbox.tools``.

Each module in ``toolbox/tools/`` is one tool: it defines ``DESCRIPTION``, ``ERRORS``,
``INPUT``, ``OUTPUT``, ``WRITES_TO_STORE`` and ``run(request, root)``. The command line, the MCP
server, the catalogue and the contracts are all built from this table, so a tool cannot exist in
one and not another (plan.md "One registry, two adapters").
"""

import importlib
import pkgutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any, Final, cast, get_args

from toolbox import models, tools
from toolbox.models import ErrorCode, Model

_CODE_ORDER: Final[tuple[ErrorCode, ...]] = get_args(ErrorCode)


@dataclass(frozen=True)
class ToolEntry:
    name: str
    description: str
    input_model: type[Model]
    output_model: type[Model]
    run: Callable[[Any, Path], Model]
    """``run(request, root)``: the request is an instance of ``input_model``; ``root`` is the
    store root."""
    writes_to_store: bool
    tool_errors: tuple[ErrorCode, ...]
    """The codes the tool's ``run`` raises, as its module declares them."""

    @property
    def errors(self) -> tuple[ErrorCode, ...]:
        """Every code the tool can return: those its module declares and those ``invoke`` adds,
        in the order of ``ErrorCode``. The catalogue lists these."""
        # Imported here: invoke imports this module.
        from toolbox import invoke

        codes = {*self.tool_errors, *invoke.added_codes(self.name)}
        return tuple(code for code in _CODE_ORDER if code in codes)


def _entry(module: ModuleType) -> ToolEntry:
    name = module.__name__.rpartition(".")[2]
    entry = ToolEntry(
        name=name,
        description=cast(str, module.DESCRIPTION),
        input_model=cast(type[Model], module.INPUT),
        output_model=cast(type[Model], module.OUTPUT),
        run=cast(Callable[[Any, Path], Model], module.run),
        writes_to_store=cast(bool, module.WRITES_TO_STORE),
        tool_errors=cast(tuple[ErrorCode, ...], module.ERRORS),
    )
    unknown = set(entry.tool_errors) - set(_CODE_ORDER)
    if unknown:
        raise RuntimeError(
            f"tool module {module.__name__} declares unknown codes {sorted(unknown)}"
        )
    if (entry.input_model, entry.output_model) != models.TOOLS.get(name):
        raise RuntimeError(f"tool module {module.__name__} does not use the models of {name!r}")
    return entry


def _load() -> tuple[ToolEntry, ...]:
    modules = [
        importlib.import_module(f"{tools.__name__}.{info.name}")
        for info in pkgutil.iter_modules(tools.__path__)
    ]
    found = {entry.name: entry for entry in map(_entry, modules)}
    if set(found) != set(models.TOOLS):
        raise RuntimeError(
            f"tool modules {sorted(found)} do not match the contract's tools {sorted(models.TOOLS)}"
        )
    # Catalogue order, as the contract lists the tools.
    return tuple(found[name] for name in models.TOOLS)


TOOLS: Final = _load()
"""Every tool, in catalogue order."""

BY_NAME: Final = {entry.name: entry for entry in TOOLS}
"""Every tool by name, in catalogue order."""
