"""detect_segments on each sample map: one golden file per map.

The golden files (``samples/golden/detect_segments_<map>.json``) pin the tool's whole output
for the whole map, so any change to detection shows up as a diff to review (research.md R14).

Every request is the same apart from the image: the map's labelled cell size as a ``given``
grid, at the origin every sample map shares (samples/maps/README.md), with the region, the
shortest length, the candidate limit and the curve deviation left at their defaults. A map
with no drawn grid is detected the same way (FR-051).
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any, Final

import pytest

from tests.conftest import SAMPLE_MAP_NAMES
from toolbox.models import DetectSegmentsInput, DetectSegmentsOutput, Grid, PixelPoint
from toolbox.store.images import ImageStore
from toolbox.tools import detect_segments

MAP_ORIGIN_PX: Final = PixelPoint(x_px=0, y_px=0)
"""Every sample map's grid starts at its top-left corner (samples/maps/README.md)."""


@pytest.fixture
def run_on(
    store_root: Path,
    image_store: ImageStore,
    sample_map_bytes: dict[str, bytes],
    sample_labels: dict[str, dict[str, Any]],
    label_of: dict[str, str],
) -> Callable[[str], DetectSegmentsOutput]:
    def run(name: str) -> DetectSegmentsOutput:
        grid = Grid(
            cell_size_px=sample_labels[label_of[name]]["cell_size_px"],
            origin_px=MAP_ORIGIN_PX,
            source="given",
            confirmed=True,
        )
        image_id = image_store.put(sample_map_bytes[name])
        return detect_segments.run(DetectSegmentsInput(image_id=image_id, grid=grid), store_root)

    return run


@pytest.mark.parametrize("name", SAMPLE_MAP_NAMES)
def test_output_matches_the_golden_file(
    name: str,
    run_on: Callable[[str], DetectSegmentsOutput],
    golden: Callable[[str, object], None],
) -> None:
    golden(f"detect_segments_{name}", run_on(name).model_dump(mode="json"))
