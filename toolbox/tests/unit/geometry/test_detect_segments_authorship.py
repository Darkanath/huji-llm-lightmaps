"""detect_segments gives hints and authors nothing (FR-065 to FR-067, acceptance scenario 15).

With a map and a Universal VTT document already in the store, detection leaves every stored
file as it was, adds none, and labels no candidate as a wall, a door or a light.
"""

import json
from pathlib import Path
from typing import Any

from tests.unit.geometry.conftest import SAMPLE_MAPS_DIR, TOOLBOX_DIR, make_grid
from toolbox.models import DetectSegmentsInput, DetectSegmentsOutput, PixelRect
from toolbox.store.documents import DocumentStore
from toolbox.store.images import ImageStore
from toolbox.tools import detect_segments

SAMPLE = "castle_map"
CONTRACT_SCHEMA = (
    TOOLBOX_DIR.parent
    / "specs"
    / "001-agent-toolbox"
    / "contracts"
    / "schemas"
    / "detect_segments.output.json"
)
CLASSIFYING = {"walls", "doors", "portals", "lights", "kind", "type"}


def stored_files(root: Path) -> dict[str, bytes]:
    """Every file under the store, by its path relative to the store, with its bytes."""
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def directories(root: Path) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_dir())


def test_detection_leaves_the_store_byte_for_byte_unchanged(
    store_root: Path, image_store: ImageStore, document_store: DocumentStore
) -> None:
    image_id = image_store.put((SAMPLE_MAPS_DIR / f"{SAMPLE}.png").read_bytes())
    document = (SAMPLE_MAPS_DIR / f"{SAMPLE}.dd2vtt").read_bytes()
    document_id = document_store.put(document)
    files_before = stored_files(store_root)
    directories_before = directories(store_root)
    assert len(files_before) == 2

    request = DetectSegmentsInput(
        image_id=image_id,
        grid=make_grid(70),
        region=PixelRect(x_px=0, y_px=0, width_px=560, height_px=560),
    )
    result = detect_segments.run(request, store_root)

    assert result.candidates, "detection must have run for the check to mean anything"
    assert stored_files(store_root) == files_before
    assert directories(store_root) == directories_before
    assert document_store.get(document_id) == document


def test_the_tool_declares_that_it_does_not_write_to_the_store() -> None:
    assert detect_segments.WRITES_TO_STORE is False


def property_names(schema: Any) -> set[str]:
    """Every property name anywhere in a JSON Schema, including its definitions."""
    names: set[str] = set()
    if isinstance(schema, dict):
        for key, value in schema.items():  # pyright: ignore[reportUnknownVariableType]
            if key == "properties" and isinstance(value, dict):
                names.update(str(name) for name in value)  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
            names |= property_names(value)
    elif isinstance(schema, list):
        for item in schema:  # pyright: ignore[reportUnknownVariableType]
            names |= property_names(item)
    return names


def test_no_property_of_the_output_classifies_a_candidate() -> None:
    # FR-066: nothing in the result may label a candidate as a wall, a door or a light.
    committed = json.loads(CONTRACT_SCHEMA.read_text(encoding="utf-8"))
    for schema in (
        DetectSegmentsOutput.model_json_schema(),
        detect_segments.OUTPUT.model_json_schema(),
        committed,
    ):
        names = property_names(schema)
        assert {"candidates", "chains", "id", "a", "b", "strength"} <= names
        assert not names & CLASSIFYING


def test_a_result_holds_candidates_and_chains_only() -> None:
    assert set(DetectSegmentsOutput.model_fields) == {
        "unit",
        "candidates",
        "chains",
        "truncated",
        "total_found",
    }
