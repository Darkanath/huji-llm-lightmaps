"""assemble_uvtt on each sample map: one golden document per map.

The golden files (``samples/golden/assemble_uvtt_<map>.json``) pin the whole document the
tool stores, so any change to how a document is written shows up as a diff to review
(research.md R14). The ``image`` field is replaced by the image's identifier: the embedded
image is checked separately to be the map's bytes exactly (FR-041), and the golden file stays
readable.

Every request is the same apart from the image and the geometry: the map's labelled cell size
as a confirmed ``given`` grid at the origin every sample map shares (samples/maps/README.md),
and no confidence. The geometry is the map's own walls, doors and lights, read from its
Dungeondraft export as an agent would write them:

- each straight piece of a ``line_of_sight`` polyline is one wall, ``w<line>.<piece>``;
  pieces of no length are left out, as a wall must have two different ends;
- each portal is one door, ``d<n>``, from its two bounds, open or closed as it was;
- each light is one light, ``l<n>``, with its range, intensity and colour.

An item with a point outside the map is left out: the tool refuses such geometry, and
clipping is not under test here. Only the mine has any, rock walls drawn a little past the
map's left edge.
"""

import base64
import itertools
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, Final

import pytest

from tests.conftest import SAMPLE_MAP_NAMES, SAMPLE_MAPS_DIR
from toolbox.models import (
    AssembleUvttInput,
    Door,
    GeometrySet,
    Grid,
    GridPoint,
    Light,
    PixelPoint,
    Wall,
)
from toolbox.store.documents import DocumentStore
from toolbox.store.images import ImageStore
from toolbox.tools import assemble_uvtt

MAP_ORIGIN_PX: Final = PixelPoint(x_px=0, y_px=0)
"""Every sample map's grid starts at its top-left corner (samples/maps/README.md)."""


def reference_geometry(name: str) -> GeometrySet:
    """The map's walls, doors and lights from its export, those inside the map only."""
    export: dict[str, Any] = json.loads(
        (SAMPLE_MAPS_DIR / f"{name}.dd2vtt").read_text(encoding="utf-8")
    )
    resolution = export["resolution"]
    left, top = resolution["map_origin"]["x"], resolution["map_origin"]["y"]
    right, bottom = left + resolution["map_size"]["x"], top + resolution["map_size"]["y"]

    def point(value: dict[str, float]) -> GridPoint:
        return GridPoint(x=value["x"], y=value["y"])

    def inside(*points: GridPoint) -> bool:
        return all(left <= p.x <= right and top <= p.y <= bottom for p in points)

    walls = [
        Wall(id=f"w{i}.{j}", a=point(a), b=point(b))
        for i, line in enumerate(export["line_of_sight"])
        for j, (a, b) in enumerate(itertools.pairwise(line))
        if a != b and inside(point(a), point(b))
    ]
    doors = [
        Door(
            id=f"d{i}",
            a=point(portal["bounds"][0]),
            b=point(portal["bounds"][1]),
            state="closed" if portal["closed"] else "open",
        )
        for i, portal in enumerate(export["portals"])
        if inside(point(portal["bounds"][0]), point(portal["bounds"][1]))
    ]
    lights = [
        Light(
            id=f"l{i}",
            position=point(lamp["position"]),
            range=lamp["range"],
            intensity=lamp["intensity"],
            color="#" + lamp["color"][-6:],
        )
        for i, lamp in enumerate(export["lights"])
        if inside(point(lamp["position"]))
    ]
    return GeometrySet(walls=walls, doors=doors, lights=lights)


@pytest.fixture
def assemble_on(
    store_root: Path,
    image_store: ImageStore,
    document_store: DocumentStore,
    sample_map_bytes: dict[str, bytes],
    sample_labels: dict[str, dict[str, Any]],
    label_of: dict[str, str],
) -> Callable[[str], dict[str, Any]]:
    def assemble(name: str) -> dict[str, Any]:
        grid = Grid(
            cell_size_px=sample_labels[label_of[name]]["cell_size_px"],
            origin_px=MAP_ORIGIN_PX,
            source="given",
            confirmed=True,
        )
        image_id = image_store.put(sample_map_bytes[name])
        request = AssembleUvttInput(image_id=image_id, grid=grid, geometry=reference_geometry(name))
        result = assemble_uvtt.run(request, store_root)
        document = json.loads(document_store.get(result.document_id))
        assert base64.b64decode(document["image"], validate=True) == sample_map_bytes[name]
        document["image"] = image_id
        return document

    return assemble


@pytest.mark.parametrize("name", SAMPLE_MAP_NAMES)
def test_document_matches_the_golden_file(
    name: str,
    assemble_on: Callable[[str], dict[str, Any]],
    golden: Callable[[str, object], None],
) -> None:
    golden(f"assemble_uvtt_{name}", assemble_on(name))


def test_only_the_mine_loses_items_outside_the_map() -> None:
    # Guards the note above: were another map to lose items, its golden file would no longer
    # hold all of that map's geometry.
    for name in SAMPLE_MAP_NAMES:
        export = json.loads((SAMPLE_MAPS_DIR / f"{name}.dd2vtt").read_text(encoding="utf-8"))
        geometry = reference_geometry(name)
        pieces = sum(
            1 for line in export["line_of_sight"] for a, b in itertools.pairwise(line) if a != b
        )
        complete = (
            len(geometry.walls) == pieces
            and len(geometry.doors) == len(export["portals"])
            and len(geometry.lights) == len(export["lights"])
        )
        assert complete is (name != "mine_map"), name
