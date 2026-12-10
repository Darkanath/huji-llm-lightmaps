"""Shared fixtures and Hypothesis strategies for every test.

Tool groups add their own fixtures only in ``tests/unit/<group>/conftest.py``, never here.
Import the strategies with ``from tests.conftest import grids, geometry_sets``.
"""

import io
import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, Final

import numpy as np
import pytest
from hypothesis import strategies as st
from numpy.typing import NDArray
from PIL import Image

from tests.support.golden import check_golden
from toolbox import invoke
from toolbox.models import Door, GeometrySet, Grid, GridPoint, Light, PixelPoint, Wall
from toolbox.store.documents import DocumentStore
from toolbox.store.images import ImageStore

TOOLBOX_DIR: Final = Path(__file__).resolve().parents[1]
SAMPLE_MAPS_DIR: Final = TOOLBOX_DIR / "samples" / "maps"
UVTT_SCHEMA_PATH: Final = TOOLBOX_DIR / "contracts" / "uvtt.schema.json"
SAMPLE_MAP_NAMES: Final = (
    "tavern_map_grid",
    "tavern_map_grid_no_light",
    "tavern_map_no_grid",
    "tavern_map_no_grid_no_light",
    "mine_map",
    "castle_map",
)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--update-golden",
        action="store_true",
        default=False,
        help="rewrite golden files in samples/golden/ instead of comparing with them",
    )


# ---------------------------------------------------------------------- declared codes


@pytest.fixture(autouse=True)
def undeclared_error_codes() -> Iterator[list[tuple[str, str]]]:
    """Fails any test during which ``invoke`` returned an error code its tool has not declared.

    Yields the (tool, code) pairs returned so far. A test that returns an undeclared code on
    purpose asks for this fixture, checks the list and empties it.
    """
    returned: list[tuple[str, str]] = []

    def observe(name: str, code: str) -> None:
        returned.append((name, code))

    invoke.UNDECLARED_OBSERVERS.append(observe)
    try:
        yield returned
    finally:
        invoke.UNDECLARED_OBSERVERS.remove(observe)
    if returned:
        pytest.fail(
            "error codes returned that the tool has not declared: "
            + ", ".join(f"{code} from {name}" for name, code in returned)
            + "; declare each in the tool module's ERRORS, or in invoke.added_codes"
        )


# ----------------------------------------------------------------------------- store


@pytest.fixture
def store_root(tmp_path: Path) -> Path:
    """An empty store, laid out as the shared volume is (store-layout.md)."""
    root = tmp_path / "data"
    root.mkdir()
    return root


@pytest.fixture
def image_store(store_root: Path) -> ImageStore:
    return ImageStore(store_root)


@pytest.fixture
def document_store(store_root: Path) -> DocumentStore:
    return DocumentStore(store_root)


# --------------------------------------------------------------------------- samples


@pytest.fixture(scope="session")
def sample_map_bytes() -> dict[str, bytes]:
    """Each sample map's PNG bytes, by name (file name without extension)."""
    return {name: (SAMPLE_MAPS_DIR / f"{name}.png").read_bytes() for name in SAMPLE_MAP_NAMES}


@pytest.fixture(scope="session")
def sample_maps(sample_map_bytes: dict[str, bytes]) -> dict[str, NDArray[np.uint8]]:
    """Each sample map as an RGB array of shape (height, width, 3), by name. Read-only."""
    maps: dict[str, NDArray[np.uint8]] = {}
    for name, data in sample_map_bytes.items():
        with Image.open(io.BytesIO(data)) as image:
            array = np.asarray(image.convert("RGB"), dtype=np.uint8).copy()
        array.flags.writeable = False
        maps[name] = array
    return maps


@pytest.fixture(scope="session")
def sample_labels() -> dict[str, dict[str, Any]]:
    """``samples/maps/labels.json``: each label, by label name."""
    return json.loads((SAMPLE_MAPS_DIR / "labels.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def label_of(sample_labels: dict[str, dict[str, Any]]) -> dict[str, str]:
    """The label name each sample map falls under, by map name."""
    return {file: label for label, entry in sample_labels.items() for file in entry["files"]}


@pytest.fixture(scope="session")
def uvtt_schema() -> dict[str, Any]:
    """The Universal VTT JSON Schema, parsed: what the adapters hand to ``core.export``."""
    return json.loads(UVTT_SCHEMA_PATH.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------- golden


@pytest.fixture
def golden(request: pytest.FixtureRequest) -> Callable[[str, object], None]:
    """``golden(name, actual)`` compares with ``samples/golden/<name>.json``."""
    update = bool(request.config.getoption("--update-golden"))

    def compare(name: str, actual: object) -> None:
        check_golden(name, actual, update=update)

    return compare


# ------------------------------------------------------------------------ strategies

coordinates = st.floats(min_value=-500, max_value=500, allow_nan=False, allow_infinity=False)
"""A coordinate in cells."""

item_ids = st.from_regex(r"[A-Za-z0-9_.:-]{1,16}", fullmatch=True)
"""An identifier of one geometry item (``ItemId``)."""


@st.composite
def grid_points(draw: st.DrawFn, values: st.SearchStrategy[float] = coordinates) -> GridPoint:
    return GridPoint(x=draw(values), y=draw(values))


@st.composite
def grids(
    draw: st.DrawFn,
    min_cell_size_px: float = 1,
    max_cell_size_px: float = 1000,
) -> Grid:
    """Any grid: whole or fractional cell size, origin anywhere, any source."""
    offsets = st.floats(-10_000, 10_000, allow_nan=False, allow_infinity=False)
    return Grid(
        cell_size_px=draw(
            st.floats(min_cell_size_px, max_cell_size_px, allow_nan=False, allow_infinity=False)
        ),
        origin_px=PixelPoint(x_px=draw(offsets), y_px=draw(offsets)),
        source=draw(st.sampled_from(["given", "detected", "estimated"])),
        confirmed=draw(st.booleans()),
    )


@st.composite
def _ends(draw: st.DrawFn, values: st.SearchStrategy[float]) -> tuple[GridPoint, GridPoint]:
    a = draw(grid_points(values))
    b = draw(grid_points(values).filter(lambda point: point != a))
    return a, b


@st.composite
def geometry_sets(
    draw: st.DrawFn,
    max_items: int = 12,
    values: st.SearchStrategy[float] = coordinates,
) -> GeometrySet:
    """Walls, doors and lights with identifiers unique across all three, ends that differ."""
    ids = draw(st.lists(item_ids, max_size=max_items, unique=True))
    kinds = draw(
        st.lists(st.sampled_from(["wall", "door", "light"]), min_size=len(ids), max_size=len(ids))
    )
    walls: list[Wall] = []
    doors: list[Door] = []
    lights: list[Light] = []
    for item_id, kind in zip(ids, kinds, strict=True):
        if kind == "light":
            lights.append(
                Light(
                    id=item_id,
                    position=draw(grid_points(values)),
                    range=draw(st.floats(0.1, 30, allow_nan=False)),
                )
            )
            continue
        a, b = draw(_ends(values))
        if kind == "wall":
            walls.append(Wall(id=item_id, a=a, b=b))
        else:
            doors.append(
                Door(id=item_id, a=a, b=b, state=draw(st.sampled_from(["open", "closed"])))
            )
    return GeometrySet(walls=walls, doors=doors, lights=lights)
