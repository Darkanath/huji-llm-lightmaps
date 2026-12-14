"""No record under evaluation/traces/ holds a key (spec FR-037a; research R14).

Every file of the folder is read and fails on the known shapes of a provider key (`sk-…`,
`sk-ant-…`, `AIza…`) and on the words `api_key`, `authorization` and `bearer` as a JSON
key. Nothing of `.env` is read here: its values are searched for once, by the command of
quickstart.md section 6, before the records are committed.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
TRACES = ROOT / "evaluation" / "traces"

KEY_SHAPES = re.compile(
    r"(?<![A-Za-z0-9])(?:sk-(?:ant-)?[A-Za-z0-9_\-]{20,}|AIza[0-9A-Za-z_\-]{35})"
)
KEY_WORDS = re.compile(r'"(?:api_key|authorization|bearer)"\s*:', re.IGNORECASE)


def keys_in(text: str) -> list[str]:
    """What in `text` looks like a key, or names one as a JSON key."""
    return [m.group(0) for m in (*KEY_SHAPES.finditer(text), *KEY_WORDS.finditer(text))]


@pytest.mark.parametrize(
    "text",
    [
        "sk-" + "a1B2" * 8,
        "sk-ant-api03-" + "x9Y8" * 8,
        "AIza" + "S" * 35,
        '{"api_key": "x"}',
        '{"Authorization" : "x"}',
        '{"BEARER":"x"}',
    ],
)
def test_each_shape_of_a_key_is_caught(text: str) -> None:
    assert keys_in(text)


@pytest.mark.parametrize(
    "text",
    [
        "the task-runner and the desk-lamp",
        "sk-short",
        '{"authorization_note": "none"}',
        '"api_key is never written"',
    ],
)
def test_what_is_not_a_key_passes(text: str) -> None:
    assert keys_in(text) == []


def test_the_folder_holds_records() -> None:
    assert any(TRACES.glob("*.jsonl")), f"{TRACES} holds no record"


@pytest.mark.parametrize(
    "path",
    sorted(p for p in TRACES.rglob("*") if p.is_file()) if TRACES.is_dir() else [],
    ids=lambda p: p.name,
)
def test_no_file_holds_a_key(path: Path) -> None:
    assert keys_in(path.read_text(encoding="utf-8", errors="replace")) == []
