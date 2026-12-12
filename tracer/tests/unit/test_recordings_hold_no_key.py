"""No committed recording holds anything shaped like a key (task T035; FR-079; plan.md,
Testing). Recordings hold provider-neutral turns, so none should; this is the check."""

import re
from pathlib import Path

import pytest

RECORDINGS = Path(__file__).resolve().parents[1] / "recordings"

KEY_SHAPES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("a key beginning sk-", re.compile(r"sk-[A-Za-z0-9_\-]{8,}")),
    ("a Google key", re.compile(r"AIza[0-9A-Za-z_\-]{20,}")),
    ("a bearer token", re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{8,}")),
    ("a header that carries a key", re.compile(r"(?i)x-api-key|x-goog-api-key|authorization")),
    ("a key's variable", re.compile(r"(?i)api[_-]?key")),
    ("a long unbroken token", re.compile(r"[A-Za-z0-9+/_\-]{40,}={0,2}")),
)
"""Shapes no recording may hold. The last one is any run of 40 or more characters of a key's
alphabet: keys, tokens and signed blocks are all such runs, and a turn's notes, identifiers
and numbers are not."""


def shapes_in(text: str) -> list[str]:
    """The names of the shapes found in ``text``."""
    return [name for name, pattern in KEY_SHAPES if pattern.search(text)]


def recordings() -> list[Path]:
    return sorted(path for path in RECORDINGS.rglob("*") if path.is_file())


@pytest.mark.parametrize(
    "text",
    [
        "sk-ant-api03-abcdefgh",
        "sk-proj-0123456789abcdef",
        "AIzaSyA-0123456789abcdefghij",
        "Authorization: Bearer abc.def-ghi",
        '"x-api-key": "anything"',
        "ANTHROPIC_API_KEY",
        "c2lnbmF0dXJlLW9mLWEtdGhpbmtpbmctYmxvY2stdGhhdC1tdXN0LW5vdC1iZS1rZXB0",
    ],
)
def test_the_scan_finds_what_is_shaped_like_a_key(text: str) -> None:
    assert shapes_in(f'{{"note": "{text}"}}') != []


@pytest.mark.parametrize(
    "text",
    [
        '{"id": "toolu_01E2f7X4jxcodCw2yGwpXy5z", "name": "commit_walls"}',
        '{"note": "Placing the walls of the north-west bedrooms."}',
        '{"a": {"x": 12.333333333333334, "y": 0.5}}',
    ],
)
def test_the_scan_leaves_a_turns_own_content_alone(text: str) -> None:
    assert shapes_in(text) == []


def test_there_is_a_recording_to_scan() -> None:
    assert [path for path in recordings() if path.suffix == ".json"] != []


def test_no_recording_holds_anything_shaped_like_a_key() -> None:
    found = {
        str(path.relative_to(RECORDINGS)): shapes_in(path.read_text(encoding="utf-8"))
        for path in recordings()
    }
    assert {name: shapes for name, shapes in found.items() if shapes} == {}
