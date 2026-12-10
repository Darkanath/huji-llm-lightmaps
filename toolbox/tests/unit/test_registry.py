"""The registry: the single table of tools both adapters are built from (plan.md "One registry,
two adapters")."""

import inspect
from typing import Final

from toolbox import registry
from toolbox.models import TOOLS, Model

TOOL_NAMES: Final = (
    "crop_region",
    "overlay_grid",
    "overlay_geometry",
    "propose_grids",
    "convert_points",
    "snap_points",
    "detect_segments",
    "merge_segments",
    "join_endpoints",
    "clip_geometry",
    "translate_geometry",
    "combine_areas",
    "assemble_uvtt",
    "validate_uvtt",
)
"""The 14 tools of the spec, in catalogue order. None detects doors or lights (FR-069)."""

WRITERS: Final = frozenset({"crop_region", "overlay_grid", "overlay_geometry", "assemble_uvtt"})
"""The tools that add a file to the store."""


def test_the_registry_lists_exactly_the_fourteen_tools_in_catalogue_order() -> None:
    assert tuple(entry.name for entry in registry.TOOLS) == TOOL_NAMES


def test_lookup_by_name_returns_the_same_entries() -> None:
    assert tuple(registry.BY_NAME) == TOOL_NAMES
    for entry in registry.TOOLS:
        assert registry.BY_NAME[entry.name] is entry


def test_no_tool_detects_doors_or_lights() -> None:
    for entry in registry.TOOLS:
        assert "door" not in entry.name
        assert "light" not in entry.name


def test_every_entry_has_a_description_models_a_run_function_and_a_store_flag() -> None:
    for entry in registry.TOOLS:
        assert isinstance(entry.description, str)
        assert entry.description.strip(), entry.name
        assert issubclass(entry.input_model, Model), entry.name
        assert issubclass(entry.output_model, Model), entry.name
        assert callable(entry.run), entry.name
        assert list(inspect.signature(entry.run).parameters) == ["request", "root"], entry.name
        assert isinstance(entry.writes_to_store, bool), entry.name


def test_each_entry_uses_the_models_of_its_contract() -> None:
    for entry in registry.TOOLS:
        assert (entry.input_model, entry.output_model) == TOOLS[entry.name], entry.name


def test_only_the_image_tools_and_assemble_write_to_the_store() -> None:
    assert {entry.name for entry in registry.TOOLS if entry.writes_to_store} == WRITERS


def test_detect_segments_is_registered_as_not_writing_to_the_store() -> None:
    # Candidates are hints, never a geometry set or a document (FR-066).
    assert registry.BY_NAME["detect_segments"].writes_to_store is False


def test_each_entry_is_built_from_its_module_in_tools() -> None:
    for entry in registry.TOOLS:
        module = inspect.getmodule(entry.run)
        assert module is not None
        assert module.__name__ == f"toolbox.tools.{entry.name}"
        assert entry.description == module.DESCRIPTION
