"""Fixtures and generated, labelled images for the grid tool tests only.

Every image here is generated, so its grid is known exactly, and every image carries a label
written by hand next to the code that draws it: its true cell size, whether grid lines are
drawn on it, and whether a pattern repeats at the cell size. As for the sample maps (spec
SC-004 "Labels"), the label alone decides which clause an image is tested under. No test
groups images by what the detector returns.

The seeded generators below make test images only. The tool itself uses no randomness.
"""

import functools
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import cv2
import numpy as np
import pytest
from numpy.typing import NDArray

from tests.support import synth
from toolbox.store.images import ImageStore

TOOLBOX_DIR: Final = Path(__file__).resolve().parents[3]
REQUESTS_DIR: Final = TOOLBOX_DIR / "samples" / "requests"
SAMPLE_MAPS_DIR: Final = TOOLBOX_DIR / "samples" / "maps"

type Image = NDArray[np.uint8]
type Pair = tuple[float, float]


@pytest.fixture
def put_array(image_store: ImageStore) -> Callable[[Image], str]:
    """Store an RGB array as a PNG and return its identifier."""

    def put(array: Image) -> str:
        return image_store.put(synth.encode_png(array))

    return put


def load_request(tool: str) -> dict[str, Any]:
    return json.loads((REQUESTS_DIR / f"{tool}.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------------------------ labels


@dataclass(frozen=True)
class Labelled:
    """A generated image and its label. The label is fixed here, before any detector runs."""

    name: str
    build: Callable[[], Image]
    cell_size_px: float | None
    """The true cell size; None when the image has none."""
    origin_px: Pair | None
    """Any intersection of the true grid; None when the image has no cell size."""
    drawn_grid: bool
    pattern_at_cell_size: bool

    @property
    def image(self) -> Image:
        return _built(self)


@functools.cache
def _built(case: Labelled) -> Image:
    image = case.build()
    image.flags.writeable = False
    return image


# ----------------------------------------------------------------------------- drawing


def size_for(cell: float) -> tuple[int, int]:
    """An image size, wider than tall, holding at least four cells each way."""
    if cell <= 50:
        return (640, 480)
    if cell <= 100:
        return (900, 700)
    return (1200, 900)


def content(width: int, height: int, seed: int, base: Image | None = None) -> Image:
    """Walls and round towers at positions that follow no grid."""
    rng = np.random.default_rng(1000 + seed)
    segments: list[synth.Segment] = []
    for _ in range(7):
        x0, y0 = float(rng.uniform(0, width)), float(rng.uniform(0, height))
        length = float(rng.uniform(0.2, 0.6)) * min(width, height)
        if rng.uniform() < 0.7:  # most walls run along an axis
            dx, dy = (length, 0.0) if rng.uniform() < 0.5 else (0.0, length)
        else:
            angle = float(rng.uniform(0, np.pi))
            dx, dy = length * float(np.cos(angle)), length * float(np.sin(angle))
        segments.append(synth.Segment(x0, y0, x0 + dx, y0 + dy))
    arcs = [
        synth.Arc(
            float(rng.uniform(0, width)),
            float(rng.uniform(0, height)),
            float(rng.uniform(0.08, 0.2)) * min(width, height),
            0,
            360,
        )
        for _ in range(2)
    ]
    image = synth.lines_image(width, height, segments, thickness=5, base=base)
    return synth.arcs_image(width, height, arcs, thickness=5, base=image)


def blobs(width: int, height: int, seed: int, sigma: float = 12.0) -> Image:
    """Coarse grey-brown patches, like ground seen from above. Repeats at no cell size."""
    rng = np.random.default_rng(2000 + seed)
    noise = cv2.GaussianBlur(rng.standard_normal((height, width)), (0, 0), sigmaX=sigma)
    noise = (noise - noise.mean()) / noise.std()
    tone = np.array([120.0, 125.0, 110.0])
    image = tone + 35.0 * noise[:, :, np.newaxis]
    return np.clip(np.rint(image), 0, 255).astype(np.uint8)


def ramp(width: int, height: int) -> Image:
    """A smooth change of brightness from one corner to the other."""
    ys, xs = np.mgrid[0:height, 0:width]
    level = 60.0 + 150.0 * (xs / width + ys / height) / 2.0
    return np.repeat(np.rint(level)[:, :, np.newaxis], 3, axis=2).astype(np.uint8)


def faint_grid(base: Image, cell: float, origin: Pair, alpha: float, line_px: int = 2) -> Image:
    """Grid lines blended into the image at ``alpha``, as a half-transparent grid layer."""
    height, width = base.shape[:2]
    mask = np.zeros((height, width), dtype=bool)
    for x in synth.grid_line_positions(width, cell, origin[0]):
        mask[:, x : x + line_px] = True
    for y in synth.grid_line_positions(height, cell, origin[1]):
        mask[y : y + line_px, :] = True
    out = base.astype(np.float64)
    out[mask] = (1.0 - alpha) * out[mask] + alpha * np.array(synth.INK, dtype=np.float64)
    return np.rint(out).astype(np.uint8)


def covered(image: Image, seed: int, share: float = 0.25) -> Image:
    """The image with filled shapes painted over about ``share`` of it, hiding what is under
    them: roofs, rocks and furniture lying over a drawn grid."""
    rng = np.random.default_rng(3000 + seed)
    height, width = image.shape[:2]
    out = image.copy()
    hidden = np.zeros((height, width), dtype=bool)
    while hidden.mean() < share:
        w, h = (
            int(rng.integers(width // 10, width // 4)),
            int(rng.integers(height // 10, height // 4)),
        )
        x, y = int(rng.integers(0, width - w)), int(rng.integers(0, height - h))
        shade = int(rng.integers(60, 200))
        out[y : y + h, x : x + w] = (shade, shade - 10, shade - 25)
        hidden[y : y + h, x : x + w] = True
    return out


def checkerboard(
    width: int, height: int, cell: float, origin: Pair, base: Image | None = None, step: int = 14
) -> Image:
    """Floor tiles one cell across, alternately lighter and darker by ``step`` levels. The
    tiles meet edge to edge: no line is drawn between them."""
    ys, xs = np.mgrid[0:height, 0:width]
    column = np.floor((xs - origin[0]) / cell + 1e-9)
    row = np.floor((ys - origin[1]) / cell + 1e-9)
    sign = np.where((column + row) % 2 == 0, 1.0, -1.0)
    ground = (synth.blank(width, height, (150, 140, 120)) if base is None else base).astype(
        np.float64
    )
    out = ground + (step / 2.0) * sign[:, :, np.newaxis]
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)


def tiled_texture(width: int, height: int, cell: int, seed: int) -> Image:
    """One textured tile, one cell across, repeated over the whole image."""
    tile = synth.textured_image(cell, cell, seed=seed)
    repeats = (height // cell + 1, width // cell + 1, 1)
    return np.tile(tile, repeats)[:height, :width].copy()


def tiled_room(width: int, height: int, cell: float, origin: Pair, seed: int) -> Image:
    """A tiled floor inside one room on textured ground: thin dark joints at the cell size,
    but only inside the room, which covers about a third of the image."""
    out = synth.textured_image(width, height, seed=seed)
    x0, x1 = int(width * 0.2), int(width * 0.75)
    y0, y1 = int(height * 0.25), int(height * 0.85)
    floor = np.array([170, 160, 150], dtype=np.uint8)
    joint = np.array([140, 130, 120], dtype=np.uint8)
    out[y0:y1, x0:x1] = floor
    for x in synth.grid_line_positions(width, cell, origin[0]):
        if x0 <= x < x1:
            out[y0:y1, x] = joint
    for y in synth.grid_line_positions(height, cell, origin[1]):
        if y0 <= y < y1:
            out[y, x0:x1] = joint
    return out


def aligned_walls(width: int, height: int, cell: int, seed: int) -> Image:
    """Rooms whose walls lie on multiples of the cell size, on textured ground. Nothing is
    drawn or repeated at the cell size itself."""
    rng = np.random.default_rng(4000 + seed)
    segments: list[synth.Segment] = []
    for _ in range(4):
        cx, cy = int(rng.integers(0, width // cell - 3)), int(rng.integers(0, height // cell - 3))
        w, h = int(rng.integers(2, 5)), int(rng.integers(2, 4))
        x0, y0, x1, y1 = cx * cell, cy * cell, (cx + w) * cell, (cy + h) * cell
        segments += [
            synth.Segment(x0, y0, x1, y0),
            synth.Segment(x1, y0, x1, y1),
            synth.Segment(x1, y1, x0, y1),
            synth.Segment(x0, y1, x0, y0),
        ]
    return synth.lines_image(
        width, height, segments, thickness=5, base=synth.textured_image(width, height, seed=seed)
    )


# ---------------------------------------------------------------- images with a drawn grid

# (cell size, origin, line width). Whole and fractional sizes from 20 to 200 pixels (SC-003),
# including the sizes research.md R5 found returned as their double (42, 95.9, 98.64).
_GRIDS: Final[list[tuple[float, Pair, int]]] = [
    (20, (0.0, 0.0), 1),
    (25, (7.0, 11.0), 1),
    (32, (5.5, 20.25), 2),
    (33.25, (1.5, 2.5), 1),
    (42, (10.0, 30.0), 2),
    (48.5, (12.3, 40.9), 1),
    (50, (0.0, 0.0), 3),
    (64, (63.0, 1.0), 1),
    (70, (35.0, 35.0), 2),
    (95.9, (0.0, 0.0), 2),
    (98.64, (50.2, 3.7), 1),
    (100, (99.5, 0.5), 3),
    (128, (17.0, 90.0), 2),
    (150.25, (75.1, 20.0), 1),
    (200, (60.0, 140.0), 3),
    (200, (0.0, 0.0), 2),
]


def _drawn(name: str, cell: float, origin: Pair, build: Callable[[], Image]) -> Labelled:
    return Labelled(name, build, cell, origin, drawn_grid=True, pattern_at_cell_size=False)


def _gridded() -> list[Labelled]:
    cases: list[Labelled] = []
    for index, (cell, origin, line_px) in enumerate(_GRIDS):
        width, height = size_for(cell)
        cases.append(
            _drawn(
                f"plain-{cell}-{index}",
                cell,
                origin,
                lambda w=width, h=height, c=cell, o=origin, p=line_px: synth.grid_image(
                    w, h, c, o, line_px=p
                ),
            )
        )
        if index % 2 == 0:
            cases.append(
                _drawn(
                    f"textured-{cell}-{index}",
                    cell,
                    origin,
                    lambda w=width, h=height, c=cell, o=origin, p=line_px, s=index: (
                        synth.grid_image(
                            w, h, c, o, line_px=p, base=synth.textured_image(w, h, seed=s)
                        )
                    ),
                )
            )
        if index % 3 == 0:
            cases.append(
                _drawn(
                    f"walls-{cell}-{index}",
                    cell,
                    origin,
                    lambda w=width, h=height, c=cell, o=origin, p=line_px, s=index: (
                        synth.grid_image(
                            w,
                            h,
                            c,
                            o,
                            line_px=p,
                            base=content(w, h, s, synth.textured_image(w, h, seed=s)),
                        )
                    ),
                )
            )
        if index % 3 == 1:
            cases.append(
                _drawn(
                    f"faint-{cell}-{index}",
                    cell,
                    origin,
                    lambda w=width, h=height, c=cell, o=origin, s=index: faint_grid(
                        content(w, h, s, synth.textured_image(w, h, seed=s)), c, o, alpha=0.35
                    ),
                )
            )
        if index % 4 == 2:
            cases.append(
                _drawn(
                    f"covered-{cell}-{index}",
                    cell,
                    origin,
                    lambda w=width, h=height, c=cell, o=origin, p=line_px, s=index: covered(
                        synth.grid_image(
                            w, h, c, o, line_px=p, base=synth.textured_image(w, h, seed=s)
                        ),
                        s,
                    ),
                )
            )
    return cases


GRIDDED: Final = _gridded()
"""Images with a drawn grid, for SC-003."""


def heavy_lines_image(cell: float, origin: Pair, every: int) -> Image:
    """A grid whose every ``every``-th line is drawn three pixels wide, the others one. The
    cell size is the spacing of all the lines, not of the heavy ones."""
    width, height = size_for(cell)
    heavy = synth.grid_image(width, height, cell * every, origin, line_px=3)
    return synth.grid_image(width, height, cell, origin, line_px=1, base=heavy)


HEAVY_LINES: Final = [
    _drawn("heavy-2nd-50", 50, (10.0, 20.0), lambda: heavy_lines_image(50, (10.0, 20.0), 2)),
    _drawn("heavy-5th-32", 32, (0.0, 0.0), lambda: heavy_lines_image(32, (0.0, 0.0), 5)),
    _drawn("heavy-2nd-70", 70, (35.0, 0.0), lambda: heavy_lines_image(70, (35.0, 0.0), 2)),
]

# -------------------------------------------------------------- images with no drawn grid


def _bare(name: str, build: Callable[[], Image], cell: float | None = None) -> Labelled:
    """No drawn grid and no pattern at any cell size: SC-004 clause (b)."""
    origin = None if cell is None else (0.0, 0.0)
    return Labelled(name, build, cell, origin, drawn_grid=False, pattern_at_cell_size=False)


def _no_pattern() -> list[Labelled]:
    cases: list[Labelled] = []
    for seed, (width, height) in enumerate(
        [(800, 600), (640, 640), (1000, 700), (600, 900), (800, 600), (1200, 900)]
    ):
        cases.append(
            _bare(
                f"texture-{seed}",
                lambda w=width, h=height, s=seed: synth.textured_image(w, h, seed=s),
            )
        )
        cases.append(
            _bare(
                f"texture-walls-{seed}",
                lambda w=width, h=height, s=seed: content(
                    w, h, s, synth.textured_image(w, h, seed=10 + s)
                ),
            )
        )
        cases.append(_bare(f"blobs-{seed}", lambda w=width, h=height, s=seed: blobs(w, h, s)))
    cases += [
        _bare("blank", lambda: synth.blank(800, 600)),
        _bare("ramp", lambda: ramp(800, 600)),
        _bare("walls-0", lambda: content(800, 600, 20)),
        _bare("walls-1", lambda: content(1000, 700, 21)),
        _bare("fine-blobs", lambda: blobs(800, 600, 30, sigma=5.0)),
        _bare("blobs-walls", lambda: content(900, 700, 22, blobs(900, 700, 31))),
        # These two have a true cell size (their walls follow it) but nothing repeats at it.
        _bare("aligned-walls-70", lambda: aligned_walls(980, 700, 70, 0), cell=70),
        _bare("aligned-walls-50", lambda: aligned_walls(800, 600, 50, 1), cell=50),
    ]
    return cases


NO_PATTERN: Final = _no_pattern()
"""No drawn grid, no pattern at the cell size: SC-004 clauses (a) and (b)."""


def _pattern(name: str, cell: float, origin: Pair, build: Callable[[], Image]) -> Labelled:
    return Labelled(name, build, cell, origin, drawn_grid=False, pattern_at_cell_size=True)


PATTERN: Final = [
    _pattern("checker-50", 50, (0.0, 0.0), lambda: checkerboard(800, 600, 50, (0.0, 0.0))),
    _pattern("checker-70", 70, (20.0, 45.0), lambda: checkerboard(980, 700, 70, (20.0, 45.0))),
    _pattern(
        "checker-64.5-textured",
        64.5,
        (10.0, 3.0),
        lambda: checkerboard(
            900, 700, 64.5, (10.0, 3.0), base=synth.textured_image(900, 700, seed=3), step=40
        ),
    ),
    _pattern("tiles-70", 70, (0.0, 0.0), lambda: tiled_texture(980, 700, 70, 1)),
    _pattern("tiles-100", 100, (0.0, 0.0), lambda: tiled_texture(1000, 800, 100, 2)),
    _pattern("room-70", 70, (0.0, 0.0), lambda: tiled_room(1050, 840, 70, (0.0, 0.0), 4)),
    _pattern("room-50", 50, (25.0, 10.0), lambda: tiled_room(900, 700, 50, (25.0, 10.0), 5)),
]
"""No drawn grid, but a pattern repeats at the cell size: SC-004 clauses (a) and (c)."""
