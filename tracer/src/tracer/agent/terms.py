"""The toolbox says "door", the contract and the user say "portal" (task T015; FR-032).

This is the one place that translates, in both directions. What is rewritten, exactly:

* A **text** (a ``str`` given directly): every whole word ``door`` or ``doors``
  (``portal``/``portals`` in the other direction), in any case; the case is kept (``Door`` becomes
  ``Portal``, ``DOORS`` becomes ``PORTALS``). A word is whole when no letter, digit or underscore
  touches it, so ``doorway``, ``outdoor`` and an identifier such as ``door_1`` are left alone,
  while ``doors[0].a``, ``a door.`` and ``door-frame`` are rewritten.
* A **structure** (a ``dict`` or ``list`` of JSON values): every key that is exactly ``door``,
  ``doors``, ``portal`` or ``portals``, at any depth, and the value of a key named ``kind`` when
  it is exactly ``door`` or ``portal``. No other string value is touched: such values are
  identifiers the model chose or enumerations of the toolbox, and an identifier must reach the
  store exactly as it was given.

A structure given in is never changed: a new one is returned.
"""

import re
from collections.abc import Mapping
from typing import Final, cast

_WORD: Final[re.Pattern[str]] = re.compile(
    r"(?<![A-Za-z0-9_])(?:doors?|portals?)(?![A-Za-z0-9_])", re.IGNORECASE
)
_TO_TOOLBOX: Final[dict[str, str]] = {"portal": "door", "portals": "doors"}
_TO_USER: Final[dict[str, str]] = {"door": "portal", "doors": "portals"}
_KIND_KEY: Final[str] = "kind"


def _with_case(replacement: str, original: str) -> str:
    """The replacement written in the case of the word it replaces."""
    if original.isupper():
        return replacement.upper()
    if original[0].isupper():
        return replacement.capitalize()
    return replacement


def _translate_text(text: str, table: Mapping[str, str]) -> str:
    def swap(match: re.Match[str]) -> str:
        word = match.group(0)
        replacement = table.get(word.lower())
        return word if replacement is None else _with_case(replacement, word)

    return _WORD.sub(swap, text)


def _translate_structure(value: object, table: Mapping[str, str]) -> object:
    if isinstance(value, Mapping):
        translated: dict[object, object] = {}
        entries = cast(Mapping[object, object], value)
        for key, item in entries.items():
            new_key: object = table.get(key, key) if isinstance(key, str) else key
            if key == _KIND_KEY and isinstance(item, str):
                translated[new_key] = table.get(item, item)
            else:
                translated[new_key] = _translate_structure(item, table)
        return translated
    if isinstance(value, list):
        return [_translate_structure(item, table) for item in cast(list[object], value)]
    return value


def _translate(value: object, table: Mapping[str, str]) -> object:
    if isinstance(value, str):
        return _translate_text(value, table)
    return _translate_structure(value, table)


def to_toolbox_terms[T](value: T) -> T:
    """Say "door" where the user's terms say "portal" (see the module docstring)."""
    return _translate(value, _TO_TOOLBOX)  # type: ignore[return-value]  # same shape, new words


def to_user_terms[T](value: T) -> T:
    """Say "portal" where the toolbox says "door" (see the module docstring)."""
    return _translate(value, _TO_USER)  # type: ignore[return-value]  # same shape, new words
