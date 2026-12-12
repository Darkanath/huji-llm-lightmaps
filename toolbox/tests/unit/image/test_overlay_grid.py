"""overlay_grid: core.image.overlay_grid and tools.overlay_grid.run (FR-015, FR-018, FR-051)."""

import math
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

from tests.support import synth
from tests.unit.image.conftest import SAMPLE_MAP, decode, gradient, load_request
from toolbox.core import image as core
from toolbox.core.errors import ImageNotFound, OutputTooLarge, RegionOutOfBounds
from toolbox.models import Grid, OverlayGridInput, OverlayGridOutput, PixelPoint, PixelRect
from toolbox.store.images import ImageStore
from toolbox.tools import overlay_grid


def light() -> tuple[int, int, int]:
    return core.GRID_LINE_LIGHT


def dark() -> tuple[int, int, int]:
    return core.GRID_LINE_DARK


def grid(size: float, ox: float = 0, oy: float = 0, **change: object) -> Grid:
    fields: dict[str, object] = {
        "cell_size_px": size,
        "origin_px": PixelPoint(x_px=ox, y_px=oy),
        "source": "given",
        "confirmed": True,
    }
    return Grid.model_validate(fields | change)


def rect(x: float, y: float, w: float, h: float) -> PixelRect:
    return PixelRect(x_px=x, y_px=y, width_px=w, height_px=h)


def expected_lines(
    start: float, length: float, scale: float, size: float, origin: float
) -> list[int]:
    """Output pixel of every line ``origin + n x size`` inside one axis of the region.

    A map position P appears at output ``(P - start) x scale + (scale - 1) / 2``: the centre
    of the block of output pixels that shows map pixel P. The line is drawn at the nearest
    output pixel, halves rounding up.
    """
    count = math.ceil(length * scale - 1e-9)
    found: list[int] = []
    n = math.floor((start - origin) / size) - 2
    while (position := origin + n * size) < start + length + size:
        u = math.floor((position - start) * scale + (scale - 1) / 2 + 0.5)
        if 0 <= u < count:
            found.append(u)
        n += 1
    return found


def colour_at(image: NDArray[np.uint8], u: int, v: int) -> tuple[int, ...]:
    return tuple(int(c) for c in image[v, u])


def light_columns(image: NDArray[np.uint8], row: int) -> list[int]:
    return [u for u in range(image.shape[1]) if colour_at(image, u, row) == light()]


def light_rows(image: NDArray[np.uint8], column: int) -> list[int]:
    return [v for v in range(image.shape[0]) if colour_at(image, column, v) == light()]


def free(index: int, lines: list[int]) -> bool:
    return all(abs(index - line) > 1 for line in lines)


CASES = [
    (grid(70), None, 1),
    (grid(70, 25, 40), None, 1),
    (grid(95.9, 3, 0), None, 1),
    (grid(33.25, 1.5, 2.5), None, 1),
    (grid(20, 0, 7), rect(13, 17, 101, 77), 3),
    (grid(33.25, 1.5, 2.5), rect(40.5, 10.25, 120, 90), 2.5),
]


# ------------------------------------------------------------------------------ core


@pytest.mark.parametrize(("g", "region", "scale"), CASES)
def test_lines_fall_at_origin_plus_whole_cells(
    g: Grid, region: PixelRect | None, scale: float
) -> None:
    base = synth.blank(400, 300, (128, 128, 128))
    area = region or core.full_region(base)
    result = core.overlay_grid(base, g, area, scale)
    out = result.image
    columns = expected_lines(area.x_px, area.width_px, scale, g.cell_size_px, g.origin_px.x_px)
    rows = expected_lines(area.y_px, area.height_px, scale, g.cell_size_px, g.origin_px.y_px)
    assert columns
    assert rows
    row = next(v for v in range(out.shape[0]) if free(v, rows))
    column = next(u for u in range(out.shape[1]) if free(u, columns))
    assert light_columns(out, row) == columns
    assert light_rows(out, column) == rows
    assert result.lines_drawn == len(columns) + len(rows)
    # Each line has a dark edge on both sides, where there is room for one.
    for u in columns:
        for side in (u - 1, u + 1):
            if 0 <= side < out.shape[1] and side not in columns:
                assert colour_at(out, side, row) == dark()


@pytest.mark.parametrize("background", [(255, 255, 255), (0, 0, 0), (128, 128, 128), (255, 255, 0)])
def test_lines_are_visible_on_light_and_dark_maps(background: tuple[int, int, int]) -> None:
    # FR-015: every line has a pixel far from the background in brightness.
    def luminance(rgb: tuple[int, ...]) -> float:
        return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]

    out = core.overlay_grid(
        synth.blank(200, 200, background), grid(50), rect(0, 0, 200, 200), 1
    ).image
    for u in [0, 50, 100, 150]:
        line = [colour_at(out, x, 25) for x in range(max(0, u - 1), u + 2)]
        assert max(abs(luminance(c) - luminance(background)) for c in line) >= 128, u


def test_overlay_on_a_drawn_grid_lies_on_its_lines() -> None:
    # A whole-pixel grid lines up exactly; a fractional one within one pixel.
    for g in (grid(70, 10, 20), grid(95.9, 3, 5)):
        assert g.origin_px.x_px is not None
        drawn = synth.grid_image(500, 400, g.cell_size_px, (g.origin_px.x_px, g.origin_px.y_px))
        out = core.overlay_grid(drawn, g, core.full_region(drawn), 1).image
        ink = synth.grid_line_positions(500, g.cell_size_px, g.origin_px.x_px)
        row = 1 + next(
            v
            for v in range(1, 400)
            if free(v, synth.grid_line_positions(400, g.cell_size_px, g.origin_px.y_px))
        )
        overlay = light_columns(out, row)
        assert len(overlay) == len(ink)
        tolerance = 0 if float(g.cell_size_px).is_integer() else 1
        assert all(abs(a - b) <= tolerance for a, b in zip(overlay, ink, strict=True))


def test_any_intersection_may_be_the_origin() -> None:
    base = gradient(300, 200)
    area = core.full_region(base)
    one = core.overlay_grid(base, grid(70, 10, 20), area, 1)
    other = core.overlay_grid(base, grid(70, 10 - 3 * 70, 20 + 5 * 70), area, 1)
    assert np.array_equal(one.image, other.image)
    assert one.lines_drawn == other.lines_drawn


@pytest.mark.parametrize(
    "change",
    [
        {"source": "detected", "confirmed": False},
        {"source": "estimated", "confirmed": False},
        {"source": "estimated", "confirmed": True},
        {"source": "given", "confirmed": False},
    ],
)
def test_every_grid_source_is_drawn_the_same_way(change: dict[str, object]) -> None:
    # FR-051: a given, detected or estimated grid, confirmed or not, is equally valid.
    base = gradient(300, 200)
    area = core.full_region(base)
    reference = core.overlay_grid(base, grid(33.25, 1.5, 2.5), area, 2)
    other = core.overlay_grid(base, grid(33.25, 1.5, 2.5, **change), area, 2)
    assert np.array_equal(reference.image, other.image)


def test_outside_the_lines_the_map_is_unchanged() -> None:
    base = gradient(300, 200)
    out = core.overlay_grid(base, grid(70), rect(5, 5, 60, 60), 1).image
    assert np.array_equal(out[10:50, 10:50], base[15:55, 15:55])


def test_overlay_is_rgb_and_leaves_the_input_unchanged() -> None:
    rgba = np.zeros((50, 50, 4), dtype=np.uint8)
    rgba[:, :, 3] = 255
    before = rgba.copy()
    out = core.overlay_grid(rgba, grid(10), rect(0, 0, 50, 50), 1).image
    assert out.shape == (50, 50, 3)
    assert np.array_equal(rgba, before)


def test_region_smaller_than_a_cell_may_have_no_lines() -> None:
    result = core.overlay_grid(gradient(300, 200), grid(70), rect(5, 5, 50, 50), 1)
    assert result.lines_drawn == 0


def test_region_out_of_bounds() -> None:
    with pytest.raises(RegionOutOfBounds, match="300 by 200 pixels"):
        core.overlay_grid(gradient(300, 200), grid(70), rect(0, 0, 300, 201), 1)


def test_output_too_large() -> None:
    with pytest.raises(OutputTooLarge) as caught:
        core.overlay_grid(synth.blank(600, 600), grid(70), rect(0, 0, 600, 600), 8)
    assert caught.value.accepted == "scale at most 6.826 for this region"


# ------------------------------------------------------------------------------- run


def test_run_stores_the_overlay_of_the_whole_map(
    store_root: Path, image_store: ImageStore, put_array: Callable[[NDArray[np.uint8]], str]
) -> None:
    base = gradient(300, 200)
    request = OverlayGridInput(image_id=put_array(base), grid=grid(70, 10, 20))
    result = overlay_grid.run(request, store_root)
    assert isinstance(result, OverlayGridOutput)
    assert result.region == core.full_region(base)
    assert (result.width_px, result.height_px, result.scale) == (300, 200, 1)
    expected = core.overlay_grid(base, request.grid, core.full_region(base), 1)
    assert result.lines_drawn == expected.lines_drawn == 5 + 3
    assert np.array_equal(decode(image_store.get(result.image_id).data), expected.image)


def test_run_with_region_and_scale(
    store_root: Path, put_array: Callable[[NDArray[np.uint8]], str]
) -> None:
    request = OverlayGridInput(
        image_id=put_array(gradient(300, 200)),
        grid=grid(20, 0, 7),
        region=rect(13, 17, 101, 77),
        scale=3,
    )
    result = overlay_grid.run(request, store_root)
    assert (result.width_px, result.height_px) == (303, 231)
    assert (result.region, result.scale) == (request.region, 3)


def test_run_is_repeatable_and_leaves_the_original_unchanged(
    store_root: Path, image_store: ImageStore, put_array: Callable[[NDArray[np.uint8]], str]
) -> None:
    source = put_array(gradient(300, 200))
    before = image_store.get(source).data
    request = OverlayGridInput(image_id=source, grid=grid(33.25, 1.5, 2.5), scale=2)
    assert overlay_grid.run(request, store_root) == overlay_grid.run(request, store_root)
    assert image_store.get(source).data == before


def test_run_image_not_found(store_root: Path) -> None:
    with pytest.raises(ImageNotFound):
        overlay_grid.run(
            OverlayGridInput(image_id="img-0123456789abcdef", grid=grid(70)), store_root
        )


def test_run_region_out_of_bounds(
    store_root: Path, put_array: Callable[[NDArray[np.uint8]], str]
) -> None:
    request = OverlayGridInput(
        image_id=put_array(gradient(300, 200)), grid=grid(70), region=rect(250, 0, 51, 10)
    )
    with pytest.raises(RegionOutOfBounds):
        overlay_grid.run(request, store_root)


def test_example_request_runs_on_the_sample_map(store_root: Path, image_store: ImageStore) -> None:
    sample_id = image_store.put(SAMPLE_MAP.read_bytes())
    request = OverlayGridInput.model_validate(load_request("overlay_grid"))
    assert request.image_id == sample_id
    assert overlay_grid.run(request, store_root).lines_drawn > 0


def test_tool_module_describes_itself() -> None:
    assert overlay_grid.INPUT is OverlayGridInput
    assert overlay_grid.OUTPUT is OverlayGridOutput
    assert overlay_grid.WRITES_TO_STORE is True
    assert overlay_grid.DESCRIPTION.startswith("Draw a grid over the map")
