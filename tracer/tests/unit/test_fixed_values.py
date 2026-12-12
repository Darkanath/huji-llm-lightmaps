"""The values fixed on purpose (task T006; data-model.md section 1, "Fixed on purpose").

Every row of that table must be present in ``tracer.fixed`` with the value it states, and every
constant of the module must say why it is fixed. The scan of the rest of the source for bare
limits (SC-019) is a later task.
"""

import ast
import re
from pathlib import Path

import pytest

from tracer import fixed

SOURCE = Path(fixed.__file__)

EXPECTED: dict[str, object] = {
    # The contract version
    "CONTRACT_VERSION": "1.0.0",
    # Port and address prefix
    "SERVE_PORT": 8000,
    "API_PREFIX": "/api/v1",
    # Six decimal places for a reported cost
    "COST_DECIMAL_PLACES": 6,
    # The store's paths and identifiers
    "STORE_ROOT": "/data",
    "STORE_IMAGES_DIR": "images",
    "STORE_DOCUMENTS_DIR": "documents",
    "IMAGE_ID_PREFIX": "img-",
    "DOCUMENT_ID_PREFIX": "doc-",
    "ID_HEX_DIGITS": 16,
    "IMAGE_EXTENSIONS": ("png", "jpg", "webp"),
    "DOCUMENT_EXTENSION": "dd2vtt",
    "TEMPORARY_FILE_PREFIX": ".tmp-",
    # The pattern of an item's identifier
    "ITEM_ID_MAX_LENGTH": 64,
    # The stop deadline in tests
    "STOP_DEADLINE_SECONDS": 2.0,
    # Exit statuses
    "EXIT_COMPLETED": 0,
    "EXIT_CONFIGURATION": 1,
    "EXIT_REFUSED": 2,
    "EXIT_CANCELLED": 3,
    "EXIT_FAILED": 4,
    "EXIT_CAPPED": 5,
    # The numbered view's drawing
    "NUMBER_SIZE_PX": 12,
    "NUMBER_LEAST_SIZE_PX": 9,
    "NUMBER_STEPS": (1, 2, 5, 10),
    "VIEW_MARGIN_PX": 32,
    "GRID_LINE_WIDTH_PX": 1,
    "GRID_NUMBERED_LINE_WIDTH_PX": 2,
    # Colours, gap and orientation threshold of the numbered view (added with T010)
    "VIEW_BACKGROUND": (255, 255, 255),
    "VIEW_NUMBER_COLOUR": (20, 40, 160),
    "VIEW_LINE_DARK": (20, 40, 160, 255),
    "VIEW_LINE_LIGHT": (20, 40, 160, 90),
    "VIEW_LABEL_GAP_PX": 3,
    "VIEW_ORIENTATION_CELL_PX": 8,
    # Names and units the settings and the store refer to
    "SYSTEM_PROMPT_FILE": "system.md",
    "BYTES_PER_MEGABYTE": 1_048_576,
    # The toolbox's default for its own setting, when the shared file leaves it out (T021)
    "TOOLBOX_SNAP_TOLERANCE_CELLS": 0.25,
}


def constants() -> dict[str, str | None]:
    """Each module-level constant of ``fixed.py`` with the docstring that follows it."""
    body = ast.parse(SOURCE.read_text(encoding="utf-8")).body
    found: dict[str, str | None] = {}
    for index, node in enumerate(body):
        if not (isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)):
            continue
        following = body[index + 1] if index + 1 < len(body) else None
        doc = None
        if (
            isinstance(following, ast.Expr)
            and isinstance(following.value, ast.Constant)
            and isinstance(following.value.value, str)
        ):
            doc = following.value.value
        found[node.target.id] = doc
    return found


@pytest.mark.parametrize(("name", "value"), list(EXPECTED.items()), ids=list(EXPECTED))
def test_a_fixed_value_is_present_with_the_value_the_table_states(name: str, value: object) -> None:
    assert getattr(fixed, name) == value
    assert type(getattr(fixed, name)) is type(value)


def test_the_pattern_of_an_item_identifier_is_the_tool_contracts() -> None:
    pattern = fixed.ITEM_ID_PATTERN
    for good in ("a", "wall_1", "A.b:c-d", "x" * 64):
        assert pattern.fullmatch(good), good
    for bad in ("", "x" * 65, "has space", "tab\t", "slash/", "new\n", "ü", "a\n"):
        assert not pattern.fullmatch(bad), bad


def test_every_constant_has_a_docstring_giving_its_reason() -> None:
    found = constants()

    assert set(EXPECTED) | {"ITEM_ID_PATTERN"} <= set(found)
    missing = [name for name, doc in found.items() if not doc or not doc.strip()]
    assert missing == []


def test_every_constant_is_in_the_list_of_this_test() -> None:
    assert set(constants()) == set(EXPECTED) | {"ITEM_ID_PATTERN"}


def test_the_numbered_view_steps_and_sizes_are_consistent() -> None:
    assert fixed.NUMBER_LEAST_SIZE_PX <= fixed.NUMBER_SIZE_PX
    assert list(fixed.NUMBER_STEPS) == sorted(fixed.NUMBER_STEPS)
    assert fixed.NUMBER_STEPS[0] == 1
    assert fixed.GRID_LINE_WIDTH_PX < fixed.GRID_NUMBERED_LINE_WIDTH_PX
    assert re.fullmatch(r"\d+\.\d+\.\d+", fixed.CONTRACT_VERSION)
