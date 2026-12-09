"""Fixtures and helpers for the export tool tests only."""

import base64
import copy
import io
import json
from pathlib import Path
from typing import Any, Final, cast

import numpy as np
from PIL import Image

from tests.support import synth
from toolbox.models import Door, GeometrySet, Grid, GridPoint, Light, PixelPoint, Wall

TOOLBOX_DIR: Final = Path(__file__).resolve().parents[3]
REQUESTS_DIR: Final = TOOLBOX_DIR / "samples" / "requests"
SAMPLE_MAPS_DIR: Final = TOOLBOX_DIR / "samples" / "maps"

WIDTH_PX: Final = 300
HEIGHT_PX: Final = 200
CELL_PX: Final = 50
"""The small test map: 300 by 200 pixels, 50 pixel cells, so 6 by 4 cells."""

type Point = tuple[float, float]


def load_request(tool: str) -> dict[str, Any]:
    return json.loads((REQUESTS_DIR / f"{tool}.json").read_text(encoding="utf-8"))


def map_png(width: int = WIDTH_PX, height: int = HEIGHT_PX) -> bytes:
    """A small textured map as PNG bytes. The same size always gives the same bytes."""
    return synth.encode_png(synth.textured_image(width, height))


def encoded(image: bytes, image_format: str) -> bytes:
    """A small map re-encoded in another format (``JPEG``, ``WEBP``, ``GIF``)."""
    with Image.open(io.BytesIO(image)) as source:
        buffer = io.BytesIO()
        source.convert("RGB").save(buffer, format=image_format)
    return buffer.getvalue()


def blank_png(width: int, height: int) -> bytes:
    return synth.encode_png(np.full((height, width, 3), 128, dtype=np.uint8))


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def pt(x: float, y: float) -> dict[str, float]:
    return {"x": x, "y": y}


def document(image: bytes | None = None, **lightmap_tracer: Any) -> dict[str, Any]:
    """A valid Universal VTT document for the small test map, written by hand.

    Pass ``confirmed=...`` (and ``source``, ``confidence``) to add a ``lightmap_tracer`` record.
    """
    doc: dict[str, Any] = {
        "format": 0.3,
        "resolution": {
            "map_origin": pt(0, 0),
            "map_size": pt(6, 4),
            "pixels_per_grid": CELL_PX,
        },
        "line_of_sight": [[pt(1, 1), pt(5, 1)], [pt(5, 1), pt(5, 3), pt(1, 3)]],
        "objects_line_of_sight": [],
        "portals": [
            {
                "position": pt(1, 2),
                "bounds": [pt(1, 1.5), pt(1, 2.5)],
                "rotation": 1.570796,
                "closed": True,
                "freestanding": False,
            }
        ],
        "environment": {"baked_lighting": True, "ambient_light": "ffffffff"},
        "lights": [
            {
                "position": pt(3, 2),
                "range": 4,
                "intensity": 1,
                "color": "ffffcc88",
                "shadows": True,
            }
        ],
        "image": b64(map_png() if image is None else image),
    }
    if lightmap_tracer:
        record = {"source": "given", "confirmed": True, "confidence": None}
        record.update(lightmap_tracer)
        doc["lightmap_tracer"] = {"grid": record}
    return doc


def to_bytes(doc: object) -> bytes:
    return json.dumps(doc).encode("utf-8")


def changed(doc: dict[str, Any], pointer: str, value: Any) -> dict[str, Any]:
    """A deep copy of ``doc`` with the value at a JSON Pointer replaced."""
    result = copy.deepcopy(doc)
    *parents, last = _steps(pointer)
    target = _walk(result, parents)
    if isinstance(target, list):
        target[int(last)] = value
    else:
        target[last] = value
    return result


def removed(doc: dict[str, Any], pointer: str) -> dict[str, Any]:
    """A deep copy of ``doc`` without the member at a JSON Pointer."""
    result = copy.deepcopy(doc)
    *parents, last = _steps(pointer)
    target = _walk(result, parents)
    if isinstance(target, list):
        del target[int(last)]
    else:
        del target[last]
    return result


def _steps(pointer: str) -> list[str]:
    return [step.replace("~1", "/").replace("~0", "~") for step in pointer.split("/")[1:]]


def _walk(value: Any, steps: list[str]) -> Any:
    for step in steps:
        if isinstance(value, list):
            value = cast(list[Any], value)[int(step)]
        else:
            value = cast(dict[str, Any], value)[step]
    return value


# -------------------------------------------------------------------------- geometry


def make_grid(
    cell_size_px: float = CELL_PX,
    origin: Point = (0.0, 0.0),
    source: str = "given",
    confirmed: bool = True,
) -> Grid:
    return Grid.model_validate(
        {
            "cell_size_px": cell_size_px,
            "origin_px": PixelPoint(x_px=origin[0], y_px=origin[1]),
            "source": source,
            "confirmed": confirmed,
        }
    )


def wall(item_id: str, a: Point, b: Point) -> Wall:
    return Wall(id=item_id, a=GridPoint(x=a[0], y=a[1]), b=GridPoint(x=b[0], y=b[1]))


def door(item_id: str, a: Point, b: Point, state: str = "closed") -> Door:
    return Door.model_validate(
        {"id": item_id, "a": {"x": a[0], "y": a[1]}, "b": {"x": b[0], "y": b[1]}, "state": state}
    )


def light(item_id: str, at: Point, **fields: Any) -> Light:
    return Light.model_validate(
        {"id": item_id, "position": {"x": at[0], "y": at[1]}, "range": 4, **fields}
    )


def small_set() -> GeometrySet:
    """Two walls, an open and a closed door and two lights, all inside the 6 by 4 map."""
    return GeometrySet(
        walls=[wall("w1", (1, 1), (5, 1)), wall("w2", (5, 1), (5, 3))],
        doors=[door("d1", (1, 1.5), (1, 2.5)), door("d2", (2, 3), (3, 3), state="open")],
        lights=[
            light("l1", (3, 2)),
            light("l2", (0.5, 0.5), color="#FFAA00", intensity=0.5, range=2.5),
        ],
    )


def files_in(root: Path) -> list[str]:
    return sorted(str(path.relative_to(root)) for path in root.rglob("*") if path.is_file())
