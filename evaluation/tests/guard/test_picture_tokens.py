"""Each colour of `[evaluation.picture]` in the committed configuration is its token of the
design system's dark theme (research R12; data-model.md section 1).

`frontend/src/design/tokens.css` is read, never changed (spec FR-039).
"""

import re
from pathlib import Path

import pytest

from evaluation.config import CONFIG_VARIABLE, load

ROOT = Path(__file__).resolve().parents[3]
TOKENS = ROOT / "frontend" / "src" / "design" / "tokens.css"

TOKEN_OF = {
    "casing": "--color-map-casing",
    "found": "--color-success-text",
    "missed": "--color-error-text",
    "right": "--color-wall",
    "invented": "--color-warning-text",
    "blocked": "--color-text",
}


def dark_tokens() -> dict[str, str]:
    css = TOKENS.read_text(encoding="utf-8")
    block = re.search(r'\[data-theme="dark"\]\s*\{(.*?)\}', css, re.DOTALL)
    assert block is not None, "tokens.css has no dark theme block"
    return dict(re.findall(r"(--[\w-]+):\s*(#[0-9a-fA-F]{6})\s*;", block.group(1)))


@pytest.mark.parametrize("setting", sorted(TOKEN_OF))
def test_a_picture_colour_is_its_token(setting: str) -> None:
    picture = load({CONFIG_VARIABLE: str(ROOT / "config" / "lightmaps.toml")}).picture
    value = getattr(picture, setting)
    colour = value if isinstance(value, str) else value.color
    assert colour.lower() == dark_tokens()[TOKEN_OF[setting]].lower()
