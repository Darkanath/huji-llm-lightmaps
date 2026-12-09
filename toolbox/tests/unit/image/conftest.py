"""Fixtures for the image tool tests only."""

import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray
from PIL import Image

from tests.support import synth
from toolbox.store.images import ImageStore

REQUESTS_DIR = Path(__file__).resolve().parents[3] / "samples" / "requests"
SAMPLE_MAP = Path(__file__).resolve().parents[3] / "samples" / "maps" / "tavern_map_grid.png"


@pytest.fixture
def put_array(image_store: ImageStore) -> Callable[[NDArray[np.uint8]], str]:
    """Store an RGB array as a PNG and return its identifier."""

    def put(array: NDArray[np.uint8]) -> str:
        return image_store.put(synth.encode_png(array))

    return put


def decode(data: bytes) -> NDArray[np.uint8]:
    with Image.open(io.BytesIO(data)) as image:
        return np.asarray(image.convert("RGB"), dtype=np.uint8).copy()


def load_request(tool: str) -> dict[str, Any]:
    return json.loads((REQUESTS_DIR / f"{tool}.json").read_text(encoding="utf-8"))


def gradient(width: int, height: int) -> NDArray[np.uint8]:
    """An image whose every pixel is different, so any misplaced pixel shows."""
    ys, xs = np.mgrid[0:height, 0:width]
    image = np.stack([xs % 256, ys % 256, (xs // 256 + 16 * (ys // 256)) % 256], axis=2)
    return image.astype(np.uint8)
