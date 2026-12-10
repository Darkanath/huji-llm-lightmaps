"""Imports point inward only: the table in plan.md "Layers", enforced on every module.

| Layer | May import |
|-------|------------|
| models | config, Pydantic, the standard library |
| core | models, config, NumPy, OpenCV, Pillow, Shapely, jsonschema (no files, environment) |
| store | models, config, core.errors, Pillow, the standard library |
| tools, registry, invoke, catalogue, contracts_export | models, config, core, store |
| server, cli | everything above |

Two readings of the table are encoded here. The standard library is allowed in every layer,
except that core may not import the modules that read or write files, read the environment or
start processes, and may not call ``open``. The tools layer may import Pydantic, because it
handles the models' validation errors. Anything not allowed is forbidden, and a module that
belongs to no layer fails the test.
"""

import ast
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import pytest

SRC: Final = Path(__file__).resolve().parents[2] / "src"

TOOLS_LAYER: Final = ("tools", "registry", "invoke", "catalogue", "contracts_export")
ADAPTERS: Final = ("server", "cli")


@dataclass(frozen=True)
class Rule:
    internal: tuple[str, ...]
    """Package modules this layer may import (each with its submodules)."""
    external: tuple[str, ...] | None
    """Third-party top-level packages it may import; None means any."""
    forbidden_stdlib: tuple[str, ...] = ()
    may_call_open: bool = True


RULES: Final = {
    "root": Rule(internal=(), external=()),
    "config": Rule(internal=(), external=()),
    "models": Rule(
        internal=("toolbox.models", "toolbox.config"), external=("pydantic", "pydantic_core")
    ),
    "core": Rule(
        internal=("toolbox.models", "toolbox.config", "toolbox.core"),
        external=("numpy", "cv2", "PIL", "shapely", "jsonschema"),
        forbidden_stdlib=(
            "os",
            "pathlib",
            "shutil",
            "tempfile",
            "glob",
            "fileinput",
            "sqlite3",
            "subprocess",
            "socket",
            "urllib",
            "http",
        ),
        may_call_open=False,
    ),
    "store": Rule(
        internal=("toolbox.models", "toolbox.config", "toolbox.core.errors", "toolbox.store"),
        external=("PIL",),
    ),
    "tools": Rule(
        internal=(
            "toolbox",
            "toolbox.models",
            "toolbox.config",
            "toolbox.core",
            "toolbox.store",
            *(f"toolbox.{name}" for name in TOOLS_LAYER),
        ),
        external=("pydantic", "pydantic_core"),
    ),
    "adapters": Rule(internal=("toolbox",), external=None),
}


def layer_of(module: str) -> str | None:
    parts = module.split(".")
    if parts[0] != "toolbox":
        return None
    if len(parts) == 1:
        return "root"
    head = parts[1]
    if head == "config" and len(parts) == 2:
        return "config"
    if head in ("models", "core", "store"):
        return head
    if head in TOOLS_LAYER:
        return "tools"
    if head in ADAPTERS:
        return "adapters"
    return None


def _module_name(path: Path, src: Path) -> tuple[str, bool]:
    parts = list(path.relative_to(src).with_suffix("").parts)
    is_package = parts[-1] == "__init__"
    if is_package:
        parts.pop()
    return ".".join(parts), is_package


def _is_package_module(name: str, src: Path) -> bool:
    base = src.joinpath(*name.split("."))
    return base.with_suffix(".py").is_file() or (base / "__init__.py").is_file()


def _imports(path: Path, src: Path) -> list[tuple[int, str]]:
    """Every module ``path`` imports, as (line, absolute module name)."""
    name, is_package = _module_name(path, src)
    package = name if is_package else name.rpartition(".")[0]
    found: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
        if isinstance(node, ast.Import):
            found.extend((node.lineno, alias.name) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                anchor = package.split(".")[: len(package.split(".")) - (node.level - 1)]
                base = ".".join([*anchor, *([node.module] if node.module else [])])
            else:
                base = node.module or ""
            for alias in node.names:
                # `from toolbox import config` imports the module toolbox.config.
                candidate = f"{base}.{alias.name}"
                target = candidate if _is_package_module(candidate, src) else base
                found.append((node.lineno, target))
    return found


def _calls_open(path: Path) -> list[int]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "open"
    ]


def _within(target: str, allowed: str) -> bool:
    if allowed == "toolbox":
        # The root package itself (its version), never everything below it.
        return target == allowed
    return target == allowed or target.startswith(allowed + ".")


def violations(src: Path) -> list[str]:
    """Every import in the package under ``src`` that breaks the table, as readable lines."""
    found: list[str] = []
    for path in sorted((src / "toolbox").rglob("*.py")):
        module, _ = _module_name(path, src)
        where = path.relative_to(src)
        layer = layer_of(module)
        if layer is None:
            found.append(f"{where}: module {module} belongs to no layer")
            continue
        rule = RULES[layer]
        for line, target in _imports(path, src):
            top = target.split(".")[0]
            if top == "toolbox":
                if layer == "adapters" or layer_of(target) == layer:
                    continue
                if not any(_within(target, allowed) for allowed in rule.internal):
                    found.append(f"{where}:{line}: {layer} imports {target}")
            elif top in sys.stdlib_module_names:
                if top in rule.forbidden_stdlib:
                    found.append(f"{where}:{line}: {layer} imports {target}")
            elif rule.external is not None and top not in rule.external:
                found.append(f"{where}:{line}: {layer} imports {target}")
        if not rule.may_call_open:
            found.extend(f"{where}:{line}: {layer} calls open()" for line in _calls_open(path))
    return found


def test_imports_point_inward() -> None:
    assert violations(SRC) == []


# ------------------------------------------------- the test detects what it should


def _package(root: Path, files: dict[str, str]) -> Path:
    for name in ("toolbox/__init__.py", "toolbox/core/__init__.py", "toolbox/store/__init__.py"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("", encoding="utf-8")
    for name in ("toolbox/config.py", "toolbox/store/ids.py", "toolbox/core/coords.py"):
        (root / name).write_text("", encoding="utf-8")
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    return root


@pytest.mark.parametrize(
    ("name", "text", "expected"),
    [
        (
            "toolbox/core/bad.py",
            "from toolbox.store import ids\n",
            "core imports toolbox.store.ids",
        ),
        ("toolbox/core/bad.py", "from ..store import ids\n", "core imports toolbox.store.ids"),
        ("toolbox/core/bad.py", "import os\n", "core imports os"),
        ("toolbox/core/bad.py", "x = open('f')\n", "core calls open()"),
        ("toolbox/core/bad.py", "import fastmcp\n", "core imports fastmcp"),
        (
            "toolbox/models/bad.py",
            "from toolbox.store import ids\n",
            "models imports toolbox.store",
        ),
        ("toolbox/models/bad.py", "import numpy\n", "models imports numpy"),
        (
            "toolbox/store/bad.py",
            "from toolbox.core import coords\n",
            "imports toolbox.core.coords",
        ),
        ("toolbox/store/bad.py", "import toolbox.server.app\n", "store imports toolbox.server"),
        ("toolbox/tools/bad.py", "from toolbox.cli import main\n", "tools imports toolbox.cli"),
        ("toolbox/config.py", "import toolbox.models\n", "config imports toolbox.models"),
        ("toolbox/stray.py", "", "belongs to no layer"),
    ],
)
def test_detects_a_forbidden_import(tmp_path: Path, name: str, text: str, expected: str) -> None:
    found = violations(_package(tmp_path, {name: text}))
    assert len(found) == 1
    assert expected in found[0]


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("toolbox/core/ok.py", "import numpy\nfrom toolbox import config\nimport io, math\n"),
        ("toolbox/store/ok.py", "from toolbox.core.errors import ImageNotFound\nimport os\n"),
        ("toolbox/store/ok.py", "from PIL import Image\nfrom . import ids\n"),
        ("toolbox/tools/ok.py", "from toolbox.core import coords\nfrom toolbox.store import ids\n"),
        ("toolbox/server/ok.py", "import fastmcp\nfrom toolbox.tools import ok\n"),
    ],
)
def test_allows_what_the_table_allows(tmp_path: Path, name: str, text: str) -> None:
    assert violations(_package(tmp_path, {name: text})) == []
