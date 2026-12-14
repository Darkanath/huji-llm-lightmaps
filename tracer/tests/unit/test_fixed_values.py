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
    "CONTRACT_VERSION": "1.1.0",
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
    # The team (orchestrated trace, data-model.md section 1, "Fixed on purpose")
    "TEAM_ROLE_ORDER": ("walls", "portals", "lights", "reviewer"),
    "TILE_ORDER": "rows from the top, each from the left",
    "PIECE_SUFFIXES": (".1", ".2"),
    "LARGEST_ENLARGEMENT": 8,
    # The six toolbox actions a role may be offered, and the toolbox's own bound on candidates
    "TEAM_TOOLS": (
        "crop_region",
        "overlay_geometry",
        "detect_segments",
        "snap_points",
        "merge_segments",
        "join_endpoints",
    ),
    # A hand-over's picture beyond the toolbox's largest, drawn in parts and joined
    "JOIN_OVERLAP_PX": 256,
    # What an ending skipped (spec FR-019a)
    "SKIPPED_LISTED": 8,
    "TOUCHING_CELLS": 1e-6,
    "USER_MODEL": "user",
}


PATTERNS = {"ITEM_ID_PATTERN", "CANDIDATE_ID_PATTERN"}
"""The fixed values that are patterns: each has a test of what it matches."""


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

    assert set(EXPECTED) | PATTERNS <= set(found)
    missing = [name for name, doc in found.items() if not doc or not doc.strip()]
    assert missing == []


def test_every_constant_is_in_the_list_of_this_test() -> None:
    assert set(constants()) == set(EXPECTED) | PATTERNS


def test_the_numbered_view_steps_and_sizes_are_consistent() -> None:
    assert fixed.NUMBER_LEAST_SIZE_PX <= fixed.NUMBER_SIZE_PX
    assert list(fixed.NUMBER_STEPS) == sorted(fixed.NUMBER_STEPS)
    assert fixed.NUMBER_STEPS[0] == 1
    assert fixed.GRID_LINE_WIDTH_PX < fixed.GRID_NUMBERED_LINE_WIDTH_PX
    assert re.fullmatch(r"\d+\.\d+\.\d+", fixed.CONTRACT_VERSION)


def test_the_identifier_of_a_candidate_is_c_and_digits() -> None:
    pattern = fixed.CANDIDATE_ID_PATTERN
    for reserved in ("c1", "c12", "c007", "c1234567890"):
        assert pattern.fullmatch(reserved), reserved
    for free in ("c", "C1", "c1a", "ac1", "c-1", "c1.1", "c 1", "c1\n", "1", "wall-c1"):
        assert not pattern.fullmatch(free), free


def test_the_largest_enlargement_is_the_toolboxs_bound_on_scale() -> None:
    import json

    schema = json.loads(
        (SOURCE.parents[3] / "toolbox/contracts/schemas/crop_region.input.json").read_text("utf-8")
    )
    assert schema["properties"]["scale"]["maximum"] == fixed.LARGEST_ENLARGEMENT


def test_the_teams_tools_are_tools_of_the_toolbox_and_the_roles_are_in_their_order() -> None:
    schemas = SOURCE.parents[3] / "toolbox/contracts/schemas"
    for tool in fixed.TEAM_TOOLS:
        assert (schemas / f"{tool}.input.json").is_file(), tool
    assert len(set(fixed.TEAM_TOOLS)) == 6
    assert fixed.TEAM_ROLE_ORDER[-1] == "reviewer"
