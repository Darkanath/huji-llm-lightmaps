"""Generated test images with exactly known content (plan.md "Testing").

These images carry SC-003, SC-005, SC-006 and SC-014, so what they contain must be known to
the pixel, and must be the same bytes every time.
"""

import io
import math

import numpy as np
import pytest
from numpy.typing import NDArray
from PIL import Image

from tests.support import synth
from tests.support.synth import Arc, Segment

BG = synth.BACKGROUND
INK = synth.INK


def is_ink(image: NDArray[np.uint8], x: int, y: int) -> bool:
    return tuple(int(v) for v in image[y, x]) == INK


def is_background(image: NDArray[np.uint8], x: int, y: int) -> bool:
    return tuple(int(v) for v in image[y, x]) == BG


# ------------------------------------------------------------------------------- grid


@pytest.mark.parametrize(
    ("size", "origin", "expected"),
    [
        (70, 0, [0, 70, 140, 210]),
        (70, 10, [10, 80, 150, 220]),
        (70, -60, [10, 80, 150, 220]),  # the same grid, given by another intersection
        (70, 150, [10, 80, 150, 220]),
        (95.9, 0, [0, 95, 191]),  # floor(n x 95.9): 0, 95.9, 191.8
        (33.25, 1.5, [1, 34, 68, 101, 134, 167, 201, 234]),
    ],
)
def test_grid_line_positions(size: float, origin: float, expected: list[int]) -> None:
    assert synth.grid_line_positions(250, size, origin) == expected


@pytest.mark.parametrize(
    ("size", "ox", "oy"), [(70, 0, 0), (70, 25, 40), (95.9, 3, 0), (20, 0, 7), (33.25, 1.5, 2.5)]
)
def test_grid_image_has_ink_exactly_on_the_grid_lines(size: float, ox: float, oy: float) -> None:
    width, height = 400, 300
    image = synth.grid_image(width, height, size, (ox, oy))
    assert image.shape == (height, width, 3)
    assert image.dtype == np.uint8
    columns = synth.grid_line_positions(width, size, ox)
    rows = synth.grid_line_positions(height, size, oy)
    # Along a row that is not a grid line, ink is exactly at the vertical lines.
    free_row = next(y for y in range(height) if y not in rows)
    ink_columns = [x for x in range(width) if is_ink(image, x, free_row)]
    assert ink_columns == columns
    free_column = next(x for x in range(width) if x not in columns)
    ink_rows = [y for y in range(height) if is_ink(image, free_column, y)]
    assert ink_rows == rows
    # Every pixel is either ink or background.
    assert {tuple(int(v) for v in pixel) for pixel in image.reshape(-1, 3)} == {BG, INK}


def test_grid_line_width() -> None:
    image = synth.grid_image(100, 100, 50, (10, 10), line_px=3)
    assert [x for x in range(100) if is_ink(image, x, 30)] == [10, 11, 12, 60, 61, 62]


def test_fractional_grid_lines_average_the_cell_size() -> None:
    positions = synth.grid_line_positions(10_000, 95.9, 0)
    assert (positions[-1] - positions[0]) / (len(positions) - 1) == pytest.approx(95.9, abs=0.01)


# ------------------------------------------------------------------------------ lines


SEGMENTS = [
    Segment(20, 30, 180, 30),  # horizontal
    Segment(200, 20, 200, 180),  # vertical
    Segment(20, 60, 140, 180),  # 45 degrees
    Segment(230, 190, 290, 40),  # steep, arbitrary angle
]


def test_lines_are_drawn_from_end_to_end() -> None:
    image = synth.lines_image(300, 200, SEGMENTS, thickness=1)
    for segment in SEGMENTS:
        for t in [0.0, 0.25, 0.5, 0.75, 1.0]:
            x = round(segment.x0 + t * (segment.x1 - segment.x0))
            y = round(segment.y0 + t * (segment.y1 - segment.y0))
            near = [is_ink(image, x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
            assert any(near), (segment, t)


def test_nothing_is_drawn_away_from_the_lines() -> None:
    image = synth.lines_image(300, 200, SEGMENTS, thickness=3)
    for y in range(0, 200, 5):
        for x in range(0, 300, 5):
            if min(_distance_to_segment(x, y, s) for s in SEGMENTS) > 3:
                assert is_background(image, x, y), (x, y)


def test_line_thickness() -> None:
    image = synth.lines_image(100, 100, [Segment(10, 50, 90, 50)], thickness=5)
    assert [y for y in range(100) if is_ink(image, 50, y)] == [48, 49, 50, 51, 52]


def _distance_to_segment(x: float, y: float, s: Segment) -> float:
    dx, dy = s.x1 - s.x0, s.y1 - s.y0
    t = max(0.0, min(1.0, ((x - s.x0) * dx + (y - s.y0) * dy) / (dx * dx + dy * dy)))
    return math.hypot(x - (s.x0 + t * dx), y - (s.y0 + t * dy))


# ------------------------------------------------------------------------ arcs, circles


def test_circle_is_drawn_all_round_and_nowhere_else() -> None:
    circle = Arc(150, 100, 60, 0, 360)
    image = synth.arcs_image(300, 200, [circle], thickness=3)
    for degrees in range(0, 360, 10):
        x, y = _on_circle(circle, degrees)
        assert is_ink(image, x, y), degrees
    assert is_background(image, 150, 100)
    assert is_background(image, 150 + 70, 100)
    assert is_background(image, 150 + 50, 100)


def test_arc_covers_only_its_angles() -> None:
    # Angles in degrees, clockwise from the +x axis, as on the image (y down).
    arc = Arc(150, 100, 60, 0, 90)
    image = synth.arcs_image(300, 200, [arc], thickness=3)
    for degrees in [5, 30, 45, 60, 85]:
        assert is_ink(image, *_on_circle(arc, degrees)), degrees
    for degrees in [120, 180, 225, 270, 330]:
        assert is_background(image, *_on_circle(arc, degrees)), degrees


def _on_circle(arc: Arc, degrees: float) -> tuple[int, int]:
    radians = math.radians(degrees)
    return round(arc.cx + arc.radius * math.cos(radians)), round(
        arc.cy + arc.radius * math.sin(radians)
    )


# ------------------------------------------------------------------- gridless texture


def test_texture_varies_but_repeats_at_no_cell_size() -> None:
    image = synth.textured_image(800, 600)
    gray = image.astype(np.float64).mean(axis=2)
    assert gray.std() > 10
    # Neither the column nor the row profile correlates with itself at any lag a grid
    # could have (SC-003 range: 20 to 200 pixels).
    for profile in (gray.mean(axis=0), gray.mean(axis=1)):
        centred = profile - profile.mean()
        energy = float(np.dot(centred, centred))
        for lag in range(20, 201):
            correlation = float(np.dot(centred[:-lag], centred[lag:])) / energy
            assert correlation < 0.5, lag


def test_texture_depends_on_its_seed() -> None:
    a = synth.textured_image(64, 64, seed=1)
    b = synth.textured_image(64, 64, seed=2)
    assert a.tobytes() != b.tobytes()


# ----------------------------------------------------------------------- determinism


def _all_images() -> list[NDArray[np.uint8]]:
    return [
        synth.grid_image(300, 200, 33.25, (1.5, 2.5)),
        synth.lines_image(300, 200, SEGMENTS),
        synth.arcs_image(300, 200, [Arc(150, 100, 60, 0, 360), Arc(50, 50, 30, 45, 200)]),
        synth.textured_image(300, 200),
    ]


def test_generation_gives_identical_bytes_every_time() -> None:
    first = [image.tobytes() for image in _all_images()]
    second = [image.tobytes() for image in _all_images()]
    assert first == second
    assert [synth.encode_png(image) for image in _all_images()] == [
        synth.encode_png(image) for image in _all_images()
    ]


def test_png_encoding_round_trips_exactly() -> None:
    for image in _all_images():
        decoded = np.asarray(Image.open(io.BytesIO(synth.encode_png(image))).convert("RGB"))
        assert decoded.tobytes() == image.tobytes()


def test_textured_grid_overlays_lines_on_texture() -> None:
    # A drawn grid over a texture: grid lines are ink, the rest is the texture.
    texture = synth.textured_image(200, 200)
    image = synth.grid_image(200, 200, 50, (0, 0), base=texture)
    assert is_ink(image, 50, 25)
    assert image[25, 25].tolist() == texture[25, 25].tolist()
