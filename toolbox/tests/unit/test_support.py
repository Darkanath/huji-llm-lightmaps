"""The shared test support works: fixtures in tests/conftest.py and tests/support/golden.py."""

from pathlib import Path
from typing import Any

import jsonschema
import numpy as np
import pytest
from hypothesis import given
from numpy.typing import NDArray

from tests.conftest import SAMPLE_MAP_NAMES, geometry_sets, grids
from tests.support import synth
from tests.support.golden import check_golden, serialise
from toolbox.models import GeometrySet, Grid
from toolbox.store.images import ImageStore


def test_golden_fails_when_missing_and_is_written_only_on_update(tmp_path: Path) -> None:
    with pytest.raises(pytest.fail.Exception, match="--update-golden"):
        check_golden("x", {"b": 1, "a": [1.5]}, update=False, directory=tmp_path)
    assert not (tmp_path / "x.json").exists()
    check_golden("x", {"b": 1, "a": [1.5]}, update=True, directory=tmp_path)
    assert (tmp_path / "x.json").read_text() == '{\n  "a": [\n    1.5\n  ],\n  "b": 1\n}\n'
    check_golden("x", {"a": [1.5], "b": 1}, update=False, directory=tmp_path)


def test_golden_fails_on_a_difference_without_rewriting(tmp_path: Path) -> None:
    check_golden("x", {"a": 1}, update=True, directory=tmp_path)
    with pytest.raises(AssertionError):
        check_golden("x", {"a": 2}, update=False, directory=tmp_path)
    assert (tmp_path / "x.json").read_text() == serialise({"a": 1})


def test_temporary_store_is_empty_and_usable(store_root: Path, image_store: ImageStore) -> None:
    assert list(store_root.iterdir()) == []
    data = synth.encode_png(synth.grid_image(20, 20, 7))
    assert image_store.get(image_store.put(data)).data == data
    assert [path.parent.name for path in store_root.rglob("*.png")] == ["images"]


def test_sample_maps_are_arrays(sample_maps: dict[str, NDArray[np.uint8]]) -> None:
    assert tuple(sample_maps) == SAMPLE_MAP_NAMES
    for array in sample_maps.values():
        assert array.shape == (1750, 1750, 3)
        assert array.dtype == np.uint8
        assert not array.flags.writeable


def test_every_sample_map_has_one_label(
    label_of: dict[str, str], sample_labels: dict[str, dict[str, Any]]
) -> None:
    assert sorted(label_of) == sorted(SAMPLE_MAP_NAMES)
    for entry in sample_labels.values():
        assert set(entry) == {"cell_size_px", "drawn_grid", "pattern_at_cell_size", "files"}


def test_uvtt_schema_is_a_valid_schema(uvtt_schema: dict[str, Any]) -> None:
    jsonschema.Draft202012Validator.check_schema(uvtt_schema)


@given(grids(), geometry_sets())
def test_strategies_give_valid_models(grid: Grid, geometry: GeometrySet) -> None:
    assert Grid.model_validate(grid.model_dump()) == grid
    assert GeometrySet.model_validate(geometry.model_dump()) == geometry
