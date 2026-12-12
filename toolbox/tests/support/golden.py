"""Compare tool output with a committed golden file in ``samples/golden/``.

A golden file is rewritten only when pytest runs with ``--update-golden``, and the rewrite is
then reviewed as a diff (research.md R14). Without the flag a missing or different file fails.
"""

import json
from pathlib import Path
from typing import Final

import pytest

GOLDEN_DIR: Final = Path(__file__).resolve().parents[2] / "samples" / "golden"


def serialise(value: object) -> str:
    """The one text form of a golden file: sorted keys, two-space indent, final newline."""
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def check_golden(name: str, actual: object, *, update: bool, directory: Path = GOLDEN_DIR) -> None:
    """Fail unless ``actual`` equals the golden file ``<directory>/<name>.json``.

    With ``update`` the file is written instead, and only when its content changes.
    """
    path = directory / f"{name}.json"
    text = serialise(actual)
    if update:
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return
    if not path.exists():
        pytest.fail(
            f"golden file {path.name} does not exist; run pytest with --update-golden "
            "to create it, then review it",
            pytrace=False,
        )
    expected = path.read_text(encoding="utf-8")
    assert text == expected, f"output differs from golden file {path.name}"
