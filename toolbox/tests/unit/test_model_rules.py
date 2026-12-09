"""Rules on the models that a JSON Schema cannot hold, and FR-058 on every geometry input.

Also covers the constraints the schemas do carry for Grid, Door and Light, and that the
models' tolerance defaults equal the values in ``toolbox.config``.
"""

import copy
from collections.abc import Iterator
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from toolbox import config
from toolbox.models import (
    TOOLS,
    Candidate,
    Chain,
    CombineAreasInput,
    DetectSegmentsInput,
    Door,
    GeometrySet,
    Grid,
    JoinEndpointsInput,
    Light,
    MergeSegmentsInput,
    ProposeGridsInput,
    SnapPointsInput,
    Wall,
)

IMG = "img-0123456789abcdef"
DOC = "doc-0123456789abcdef"
P0 = {"x": 0, "y": 0}
P1 = {"x": 1, "y": 0}
GRID = {
    "cell_size_px": 70,
    "origin_px": {"x_px": 0, "y_px": 0},
    "source": "given",
    "confirmed": True,
}
GEOMETRY = {
    "unit": "grid",
    "walls": [{"id": "w1", "a": P0, "b": P1}],
    "doors": [{"id": "d1", "a": {"x": 0, "y": 1}, "b": {"x": 1, "y": 1}}],
    "lights": [{"id": "l1", "position": {"x": 0.5, "y": 0.5}, "range": 4}],
}
REGION = {"x_px": 0, "y_px": 0, "width_px": 10, "height_px": 10}
AREA = {"x": 0, "y": 0, "width": 2, "height": 2}

# A minimal valid input for every tool, with every optional `unit` field written out.
VALID_INPUTS: dict[str, dict[str, Any]] = {
    "crop_region": {"image_id": IMG, "region": REGION},
    "overlay_grid": {"image_id": IMG, "grid": GRID},
    "overlay_geometry": {"image_id": IMG, "grid": GRID, "geometry": GEOMETRY},
    "propose_grids": {"image_id": IMG},
    "convert_points": {"grid": GRID, "from_unit": "px", "points": [[0, 0]]},
    "snap_points": {"unit": "grid", "points": [P0]},
    "detect_segments": {"image_id": IMG, "grid": GRID},
    "merge_segments": {"geometry": GEOMETRY},
    "join_endpoints": {"geometry": GEOMETRY},
    "clip_geometry": {"unit": "grid", "geometry": GEOMETRY, "area": AREA},
    "translate_geometry": {
        "unit": "grid",
        "geometry": GEOMETRY,
        "area_origin": P0,
        "direction": "area_to_map",
    },
    "combine_areas": {"unit": "grid", "areas": [{"area": AREA, "geometry": GEOMETRY}]},
    "assemble_uvtt": {"image_id": IMG, "grid": GRID, "geometry": GEOMETRY},
    "validate_uvtt": {"document_id": DOC},
}

# Inputs that carry geometry in grid units (FR-058). The others carry none.
GEOMETRY_INPUTS = {
    "overlay_geometry",
    "snap_points",
    "merge_segments",
    "join_endpoints",
    "clip_geometry",
    "translate_geometry",
    "combine_areas",
    "assemble_uvtt",
}


def _unit_paths(value: Any, path: tuple[str | int, ...] = ()) -> Iterator[tuple[str | int, ...]]:
    if isinstance(value, dict):
        for key, item in value.items():  # pyright: ignore[reportUnknownVariableType]
            if key == "unit":
                yield (*path, key)
            else:
                yield from _unit_paths(item, (*path, key))  # pyright: ignore[reportUnknownArgumentType]
    elif isinstance(value, list):
        for index, item in enumerate(value):  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
            yield from _unit_paths(item, (*path, index))


def _set(payload: dict[str, Any], path: tuple[str | int, ...], value: object) -> dict[str, Any]:
    changed = copy.deepcopy(payload)
    target: Any = changed
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return changed


def _error_types(error: pytest.ExceptionInfo[ValidationError]) -> list[str]:
    return [item["type"] for item in error.value.errors()]


# --------------------------------------------------------------------------- FR-058


def test_every_tool_has_a_valid_example() -> None:
    assert set(VALID_INPUTS) == set(TOOLS)
    for tool, payload in VALID_INPUTS.items():
        TOOLS[tool][0].model_validate(payload)


@pytest.mark.parametrize("tool", sorted(GEOMETRY_INPUTS))
@pytest.mark.parametrize("unit", ["px", "pixels", "cells", ""])
def test_geometry_in_any_unit_but_grid_is_rejected(tool: str, unit: str) -> None:
    input_model = TOOLS[tool][0]
    payload = VALID_INPUTS[tool]
    paths = list(_unit_paths(payload))
    assert paths, f"{tool} carries geometry but no unit field"
    for path in paths:
        with pytest.raises(ValidationError) as error:
            input_model.model_validate(_set(payload, path, unit))
        assert _error_types(error) == ["literal_error"]


@pytest.mark.parametrize("tool", sorted(GEOMETRY_INPUTS))
def test_geometry_unit_defaults_to_grid(tool: str) -> None:
    payload = copy.deepcopy(VALID_INPUTS[tool])
    for path in list(_unit_paths(payload)):
        target: Any = payload
        for key in path[:-1]:
            target = target[key]
        del target[path[-1]]
    model = TOOLS[tool][0].model_validate(payload)
    assert '"unit":"grid"' in model.model_dump_json()


# ------------------------------------------------------------------------- Wall, Door


@pytest.mark.parametrize("model", [Wall, Door])
def test_segment_ends_must_differ(model: type[BaseModel]) -> None:
    with pytest.raises(ValidationError) as error:
        model.model_validate({"id": "s", "a": {"x": 1.5, "y": 2}, "b": {"x": 1.5, "y": 2.0}})
    assert _error_types(error) == ["value_error"]
    assert "differ" in str(error.value)


@pytest.mark.parametrize("model", [Wall, Door])
def test_segment_ends_that_differ_slightly_are_accepted(model: type[BaseModel]) -> None:
    model.model_validate({"id": "s", "a": {"x": 1, "y": 2}, "b": {"x": 1, "y": 2.000001}})


def test_door_state_defaults_to_closed_and_takes_only_open_or_closed() -> None:
    door = Door.model_validate({"id": "d", "a": P0, "b": P1})
    assert door.state == "closed"
    assert Door.model_validate({"id": "d", "a": P0, "b": P1, "state": "open"}).state == "open"
    with pytest.raises(ValidationError):
        Door.model_validate({"id": "d", "a": P0, "b": P1, "state": "locked"})


# ------------------------------------------------------------------------------ Light


def test_light_defaults() -> None:
    light = Light.model_validate({"id": "l", "position": P0, "range": 3})
    assert (light.color, light.intensity) == ("#ffffff", 1.0)


@pytest.mark.parametrize(
    "change",
    [
        {"range": 0},
        {"range": -1},
        {"intensity": 0},
        {"color": "ffffff"},
        {"color": "#fff"},
        {"color": "#ffffffff"},
        {"color": "#gggggg"},
    ],
)
def test_light_rejects(change: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Light.model_validate({"id": "l", "position": P0, "range": 3} | change)


# ------------------------------------------------------------------------ GeometrySet


@pytest.mark.parametrize(
    ("walls", "doors", "lights"),
    [
        (["a", "a"], [], []),
        ([], ["a", "a"], []),
        ([], [], ["a", "a"]),
        (["a"], ["a"], []),
        (["a"], [], ["a"]),
        ([], ["a"], ["a"]),
    ],
)
def test_identifiers_are_unique_across_walls_doors_and_lights(
    walls: list[str], doors: list[str], lights: list[str]
) -> None:
    payload = {
        "walls": [{"id": i, "a": P0, "b": P1} for i in walls],
        "doors": [{"id": i, "a": P0, "b": P1} for i in doors],
        "lights": [{"id": i, "position": P0, "range": 1} for i in lights],
    }
    with pytest.raises(ValidationError) as error:
        GeometrySet.model_validate(payload)
    # A distinct error type, so the adapters can report the `duplicate_id` code.
    assert _error_types(error) == ["duplicate_id"]
    assert "'a'" in str(error.value)


def test_identifiers_differing_only_in_case_are_distinct() -> None:
    GeometrySet.model_validate(
        {"walls": [{"id": "a", "a": P0, "b": P1}, {"id": "A", "a": P0, "b": P1}]}
    )


def test_empty_geometry_set_is_valid_and_in_grid_units() -> None:
    assert GeometrySet().model_dump() == {"unit": "grid", "walls": [], "doors": [], "lights": []}


# ---------------------------------------------------------------------- Candidate, Chain


def _candidate(**change: object) -> dict[str, object]:
    return {"id": "c-00000000", "a": P0, "b": P1, "strength": 0.5} | change


def test_candidate_outside_a_chain_has_neither_chain_field() -> None:
    candidate = Candidate.model_validate(_candidate())
    assert (candidate.chain_id, candidate.chain_index) == (None, None)


def test_candidate_in_a_chain_has_both_chain_fields() -> None:
    Candidate.model_validate(_candidate(chain_id="ch-00000000", chain_index=0))


@pytest.mark.parametrize(
    "change", [{"chain_id": "ch-00000000"}, {"chain_index": 0}, {"chain_index": 3}]
)
def test_candidate_chain_fields_are_both_set_or_both_absent(change: dict[str, object]) -> None:
    with pytest.raises(ValidationError) as error:
        Candidate.model_validate(_candidate(**change))
    assert _error_types(error) == ["value_error"]


@pytest.mark.parametrize("members", [[], ["c-1"]])
def test_chain_has_at_least_two_members(members: list[str]) -> None:
    with pytest.raises(ValidationError) as error:
        Chain.model_validate(
            {"id": "ch-1", "strength": 0.5, "closed": False, "candidate_ids": members}
        )
    assert _error_types(error) == ["value_error"]


def test_chain_of_two_is_valid() -> None:
    Chain.model_validate(
        {"id": "ch-1", "strength": 0.5, "closed": False, "candidate_ids": ["c-1", "c-2"]}
    )


# ------------------------------------------------------------------------------- Grid


@pytest.mark.parametrize(
    "change",
    [
        {"cell_size_px": 0},
        {"cell_size_px": -70},
        {"source": "guessed"},
        {"confirmed": "maybe"},
        {"origin_px": {"x": 0, "y": 0}},
    ],
)
def test_grid_rejects(change: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Grid.model_validate(GRID | change)


def test_grid_takes_fractional_cell_size_and_any_origin() -> None:
    grid = Grid.model_validate(
        GRID | {"cell_size_px": 95.9, "origin_px": {"x_px": -3, "y_px": 400}}
    )
    assert grid.cell_size_px == 95.9
    assert (grid.origin_px.x_px, grid.origin_px.y_px) == (-3, 400)


@pytest.mark.parametrize("field", ["cell_size_px", "origin_px", "source", "confirmed"])
def test_grid_has_no_default_for_any_field(field: str) -> None:
    payload = dict(GRID)
    del payload[field]
    with pytest.raises(ValidationError):
        Grid.model_validate(payload)


# ----------------------------------------------------------------------------- general


@pytest.mark.parametrize("tool", sorted(VALID_INPUTS))
def test_unknown_fields_are_rejected(tool: str) -> None:
    with pytest.raises(ValidationError) as error:
        TOOLS[tool][0].model_validate(VALID_INPUTS[tool] | {"tolerence": 0.1})
    assert _error_types(error) == ["extra_forbidden"]


def test_models_are_frozen() -> None:
    wall = Wall.model_validate({"id": "w", "a": P0, "b": P1})
    with pytest.raises(ValidationError):
        wall.id = "v"  # pyright: ignore[reportAttributeAccessIssue]


# ------------------------------------------------------------- defaults equal config.py


@pytest.mark.parametrize(
    ("model", "field", "value"),
    [
        (SnapPointsInput, "tolerance", config.SNAP_TOLERANCE),
        (JoinEndpointsInput, "tolerance", config.JOIN_TOLERANCE),
        (MergeSegmentsInput, "gap_tolerance", config.MERGE_GAP_TOLERANCE),
        (MergeSegmentsInput, "offset_tolerance", config.MERGE_OFFSET_TOLERANCE),
        (MergeSegmentsInput, "angle_tolerance_deg", config.MERGE_ANGLE_TOLERANCE_DEG),
        (CombineAreasInput, "tolerance", config.DUPLICATE_TOLERANCE),
        (DetectSegmentsInput, "max_deviation", config.CURVE_DEVIATION),
        (DetectSegmentsInput, "min_length", config.MIN_CANDIDATE_LENGTH),
        (DetectSegmentsInput, "max_candidates", config.MAX_CANDIDATES),
        (ProposeGridsInput, "max_proposals", config.MAX_PROPOSALS),
    ],
)
def test_model_default_equals_config(model: type[BaseModel], field: str, value: float) -> None:
    assert model.model_fields[field].default == value


@pytest.mark.parametrize("tool", ["crop_region", "overlay_grid", "overlay_geometry"])
def test_largest_scale_equals_config(tool: str) -> None:
    input_model = TOOLS[tool][0]
    base = VALID_INPUTS[tool]
    input_model.model_validate(base | {"scale": config.MAX_SCALE})
    with pytest.raises(ValidationError):
        input_model.model_validate(base | {"scale": config.MAX_SCALE + 0.001})
    with pytest.raises(ValidationError):
        input_model.model_validate(base | {"scale": 0.999})
