"""Replay is test code only (task T028; FR-084).

The replay adapter and the scripted model live in ``tracer/tests/replay`` and reach the
service only as an argument of ``create_app``, given by a test. A deployed service has no way
to them: nothing in the package refers to them, the image is built without the tests, and no
setting, environment variable, compose file or command-line option names them. Each of those
is looked at here.

"replay" and "scripted" are the two words by which that code is known, and neither may be in
the package, its prompts or its image. The files the whole stack shares speak of the
stand-in's "scripted scenarios", which are another thing; in those the words looked for are
"replay" and "scripted model".
"""

import ast
import re
from pathlib import Path

import pytest

from tracer import cli
from tracer.adapters.registry import ADAPTERS
from tracer.config import Settings

REPOSITORY = Path(__file__).resolve().parents[3]
TRACER = REPOSITORY / "tracer"
PACKAGE = TRACER / "src" / "tracer"
WORDS = re.compile(r"replay|scripted", re.IGNORECASE)
"""For what belongs to this service alone."""
SHARED_WORDS = re.compile(r"replay|scripted[ _-]?model", re.IGNORECASE)
"""For the files the stack shares, where the stand-in's scripted scenarios are spoken of."""


def mentions(path: Path, words: re.Pattern[str] = WORDS) -> list[str]:
    """The lines of the file that hold one of the words, with their numbers."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return [f"{path}:{n}: {line.strip()}" for n, line in enumerate(lines, 1) if words.search(line)]


def test_the_words_looked_for_are_the_ones_the_test_code_goes_by() -> None:
    for name in ("ReplayAdapter", "tests.replay.adapter", "ScriptedModel", "scripted_model"):
        assert WORDS.search(name) and SHARED_WORDS.search(name), name
    assert not SHARED_WORDS.search("the workspace contract from scripted scenarios")


def test_the_test_code_it_guards_against_exists() -> None:
    """So that this file fails when the code moves instead of passing emptily."""
    assert (TRACER / "tests" / "replay" / "adapter.py").is_file()
    assert (TRACER / "tests" / "replay" / "scripted.py").is_file()
    assert mentions(TRACER / "tests" / "replay" / "adapter.py")


def test_no_file_of_the_package_names_it() -> None:
    """Every file under ``src``, whatever its kind: code, comments and data."""
    files = [path for path in sorted((TRACER / "src").rglob("*")) if path.is_file()]
    files = [path for path in files if "__pycache__" not in path.parts]
    assert len(files) > 20

    assert [line for path in files for line in mentions(path)] == []


def test_the_package_imports_nothing_of_the_tests() -> None:
    imported: list[str] = []
    for path in sorted(PACKAGE.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module]
            imported += [f"{path.name}: {m}" for m in modules if m.split(".")[0] == "tests"]

    assert imported == []


def test_the_prompts_do_not_name_it() -> None:
    prompts = sorted(path for path in (TRACER / "prompts").rglob("*") if path.is_file())
    assert len(prompts) >= 6

    assert [line for path in prompts for line in mentions(path)] == []


def test_no_adapter_of_the_registry_is_it() -> None:
    assert sorted(ADAPTERS) == ["anthropic", "google", "openai"]


def test_no_setting_names_it() -> None:
    """Neither the shared configuration file nor a field of the checked settings."""
    assert mentions(REPOSITORY / "config" / "lightmaps.toml", SHARED_WORDS) == []
    assert [name for name in Settings.__dataclass_fields__ if WORDS.search(name)] == []


@pytest.mark.parametrize(
    "name", ["compose.yaml", "compose.dev.yaml", "compose.e2e.yaml", ".env.example"]
)
def test_no_compose_file_and_no_environment_variable_names_it(name: str) -> None:
    path = REPOSITORY / name
    assert path.is_file()

    assert mentions(path, SHARED_WORDS) == []


def test_the_image_is_built_without_the_tests() -> None:
    """The Dockerfile copies the source and the prompts, and never the tests."""
    dockerfile = TRACER / "Dockerfile"
    copied = [
        line.split()
        for line in dockerfile.read_text(encoding="utf-8").splitlines()
        if line.startswith("COPY ") and "--from=" not in line
    ]

    assert mentions(dockerfile) == []
    sources = sorted(source for line in copied for source in line[1:-1])
    assert sources == ["prompts", "pyproject.toml", "src", "uv.lock"]


def test_no_option_of_the_command_line_names_it() -> None:
    parser = cli.build_parser()
    helps = [parser.format_help()]
    for action in parser._actions:  # pyright: ignore[reportPrivateUsage]
        choices = getattr(action, "choices", None)
        if isinstance(choices, dict):
            helps += [sub.format_help() for sub in choices.values()]  # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
    assert len(helps) >= 2  # the command itself and at least one of its commands

    assert [line for text in helps for line in text.splitlines() if WORDS.search(line)] == []
