"""overlay_geometry: core.image.overlay_geometry and tools.overlay_geometry.run.

FR-016 (each kind in its own colour, drawn at its position), FR-017 (identifiers exactly as
supplied), FR-018 (region and scale), FR-009 (original unchanged), duplicate_id.
"""

from __future__ import annotations

import math
import re
import string
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray
from pydantic import ValidationError

from tests.support import synth
from tests.unit.image.conftest import SAMPLE_MAP, decode, load_request
from toolbox.core import image as core
from toolbox.core.errors import DuplicateId, ImageNotFound, OutputTooLarge, RegionOutOfBounds
from toolbox.models import (
    Door,
    GeometrySet,
    Grid,
    GridPoint,
    Light,
    OverlayGeometryInput,
    OverlayGeometryOutput,
    OverlayLegend,
    PixelPoint,
    PixelRect,
    Wall,
)
from toolbox.store.images import ImageStore
from toolbox.tools import overlay_geometry

BACKGROUND = (235, 225, 200)


def grid(size: float = 50, ox: float = 0, oy: float = 0) -> Grid:
    return Grid(
        cell_size_px=size, origin_px=PixelPoint(x_px=ox, y_px=oy), source="given", confirmed=True
    )


def rect(x: float, y: float, w: float, h: float) -> PixelRect:
    return PixelRect(x_px=x, y_px=y, width_px=w, height_px=h)


def p(x: float, y: float) -> GridPoint:
    return GridPoint(x=x, y=y)


def output_pixel(point: GridPoint, g: Grid, region: PixelRect, scale: float) -> tuple[int, int]:
    """Where a point in cells appears in the returned image."""
    x_px = point.x * g.cell_size_px + g.origin_px.x_px
    y_px = point.y * g.cell_size_px + g.origin_px.y_px
    u = (x_px - region.x_px) * scale + (scale - 1) / 2
    v = (y_px - region.y_px) * scale + (scale - 1) / 2
    return math.floor(u + 0.5), math.floor(v + 0.5)


def colour_at(image: NDArray[np.uint8], at: tuple[int, int]) -> tuple[int, ...]:
    return tuple(int(c) for c in image[at[1], at[0]])


def along(a: GridPoint, b: GridPoint, t: float) -> GridPoint:
    return GridPoint(x=a.x + t * (b.x - a.x), y=a.y + t * (b.y - a.y))


def hex_colour(rgb: tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def contains_colour(image: NDArray[np.uint8], rgb: tuple[int, int, int]) -> bool:
    return bool(np.all(image == np.array(rgb, dtype=np.uint8), axis=2).any())


# A map 600 by 400 pixels, 12 by 8 cells of 50 pixels; items well apart.
GEOMETRY = GeometrySet(
    walls=[
        Wall(id="w1", a=p(1, 1), b=p(5, 1)),  # horizontal
        Wall(id="w2", a=p(1, 2), b=p(1, 7)),  # vertical
        Wall(id="w3", a=p(2, 2), b=p(6, 6)),  # diagonal
    ],
    doors=[
        Door(id="d1", a=p(7, 1), b=p(11, 1)),
        Door(id="d2", a=p(10, 3), b=p(7, 6.5), state="open"),
    ],
    lights=[
        Light(id="l1", position=p(9, 5), range=4),
        Light(id="l2", position=p(3.5, 7.25), range=2),
    ],
)
MAP = synth.blank(600, 400, BACKGROUND)


def draw(
    geometry: GeometrySet = GEOMETRY,
    g: Grid | None = None,
    region: PixelRect | None = None,
    scale: float = 1,
    base: NDArray[np.uint8] = MAP,
) -> core.GeometryOverlay:
    return core.overlay_geometry(
        base, g or grid(), geometry, region or core.full_region(base), scale
    )


# ---------------------------------------------------------------------------- colours


def test_three_distinct_fixed_colours_reported_in_the_legend() -> None:
    colours = {core.WALL_COLOUR, core.DOOR_COLOUR, core.LIGHT_COLOUR}
    assert len(colours) == 3
    assert (
        OverlayLegend(
            walls=hex_colour(core.WALL_COLOUR),
            doors=hex_colour(core.DOOR_COLOUR),
            lights=hex_colour(core.LIGHT_COLOUR),
        )
        == core.LEGEND
    )
    for value in (core.LEGEND.walls, core.LEGEND.doors, core.LEGEND.lights):
        assert re.fullmatch(r"#[0-9a-f]{6}", value)


def test_colours_stay_distinct_without_red_green_vision() -> None:
    # Deuteranopia flattens red and green; the blue channel and brightness still separate
    # the three colours (a simple check, not a full simulation).
    def seen(rgb: tuple[int, int, int]) -> tuple[float, float]:
        red_green = (rgb[0] + rgb[1]) / 2
        return red_green, float(rgb[2])

    points = [seen(c) for c in (core.WALL_COLOUR, core.DOOR_COLOUR, core.LIGHT_COLOUR)]
    for i in range(3):
        for j in range(i + 1, 3):
            assert math.dist(points[i], points[j]) > 60


# -------------------------------------------------------------------------- positions


@pytest.mark.parametrize(
    ("g", "region", "scale"),
    [
        (grid(), None, 1),
        (grid(50, 0, 0), None, 2),
        (grid(33.25, 7.5, -4.25), None, 1),
        (grid(50), rect(20, 10, 560, 380), 1.5),
    ],
)
def test_each_item_is_drawn_at_its_position_in_its_kind_colour(
    g: Grid, region: PixelRect | None, scale: float
) -> None:
    area = region or core.full_region(MAP)
    out = draw(g=g, region=area, scale=scale).image
    for wall in GEOMETRY.walls:
        for t in (0.2, 0.5, 0.8):
            assert colour_at(out, output_pixel(along(wall.a, wall.b, t), g, area, scale)) == (
                core.WALL_COLOUR
            ), (wall.id, t)
    for door in GEOMETRY.doors:
        for t in (0.2, 0.5, 0.8):
            assert colour_at(out, output_pixel(along(door.a, door.b, t), g, area, scale)) == (
                core.DOOR_COLOUR
            ), (door.id, t)
    for light in GEOMETRY.lights:
        assert colour_at(out, output_pixel(light.position, g, area, scale)) == core.LIGHT_COLOUR


def test_walls_and_doors_differ_in_width_as_well_as_colour() -> None:
    out = draw(
        GeometrySet(
            walls=[Wall(id="w", a=p(1, 2), b=p(5, 2))], doors=[Door(id="d", a=p(7, 2), b=p(11, 2))]
        )
    ).image

    def width(x: int, colour: tuple[int, int, int]) -> int:
        return sum(colour_at(out, (x, y)) == colour for y in range(80, 120))

    assert width(150, core.WALL_COLOUR) < width(450, core.DOOR_COLOUR)


def test_away_from_the_items_the_map_is_unchanged() -> None:
    out = draw().image
    assert np.array_equal(out[100:300, 560:600], MAP[100:300, 560:600])


def test_overlay_leaves_the_input_unchanged() -> None:
    base = MAP.copy()
    draw(base=base)
    assert np.array_equal(base, MAP)


# ----------------------------------------------------------------------------- labels


def test_every_item_is_labelled_with_its_identifier_exactly() -> None:
    result = draw()
    assert [label.item_id for label in result.labels] == result.drawn_ids
    for label in result.labels:
        text = core.render_label(label.item_id)
        height, width = text.shape[:2]
        assert (label.width_px, label.height_px) == (width, height)
        box = result.image[label.top : label.top + height, label.left : label.left + width]
        assert np.array_equal(box, text), label.item_id


def test_label_sits_next_to_its_item() -> None:
    result = draw()
    anchors = {
        "w1": output_pixel(p(3, 1), grid(), core.full_region(MAP), 1),
        "l1": output_pixel(p(9, 5), grid(), core.full_region(MAP), 1),
    }
    for label in result.labels:
        if label.item_id in anchors:
            x, y = anchors[label.item_id]
            centre = (label.left + label.width_px / 2, label.top + label.height_px / 2)
            assert math.dist(centre, (x, y)) < 40, label.item_id


def test_labels_keep_case_and_every_allowed_character() -> None:
    # FR-017: drawn exactly as supplied. Identifiers that differ only in case differ.
    assert not np.array_equal(core.render_label("a"), core.render_label("A"))
    allowed = string.ascii_letters + string.digits + "_.:-"
    blank = core.render_label("")
    glyphs: set[bytes] = set()
    for character in allowed:
        image = core.render_label(character)
        assert image.shape != blank.shape or not np.array_equal(image, blank), character
        glyphs.add(image.tobytes())
    assert len(glyphs) == len(allowed)
    # Longer identifiers make longer labels: nothing is cut short.
    assert core.render_label("x" * 64).shape[1] > core.render_label("x" * 32).shape[1]


def test_labels_stay_inside_the_image() -> None:
    corner = GeometrySet(
        lights=[Light(id="corner-light-with-a-long-name", position=p(11.9, 7.9), range=1)]
    )
    result = draw(corner)
    (label,) = result.labels
    assert label.left >= 0
    assert label.left + label.width_px <= 600
    assert label.top >= 0
    assert label.top + label.height_px <= 400


# ---------------------------------------------------------------------------- regions


def test_drawn_ids_are_every_item_in_identifier_order() -> None:
    assert draw().drawn_ids == ["d1", "d2", "l1", "l2", "w1", "w2", "w3"]


def test_region_shows_only_items_inside_it() -> None:
    # Pixels 300..600 by 0..200: cells 6..12 by 0..4.
    region = rect(300, 0, 300, 200)
    result = draw(region=region)
    # d1 lies inside; d2 crosses into it; l1 (9, 5), and w3 and everything else at x < 6,
    # lie outside.
    assert result.drawn_ids == ["d1", "d2"]
    assert [label.item_id for label in result.labels] == ["d1", "d2"]
    assert not contains_colour(result.image, core.LIGHT_COLOUR)


def test_label_of_an_item_crossing_the_region_is_inside_it() -> None:
    region = rect(300, 0, 300, 200)
    result = draw(region=region)
    (label,) = [label for label in result.labels if label.item_id == "d2"]
    assert 0 <= label.left < 300
    assert 0 <= label.top < 200


def test_region_with_no_items() -> None:
    result = draw(region=rect(560, 360, 40, 40))
    assert result.drawn_ids == []
    assert np.array_equal(result.image, MAP[360:400, 560:600])


def test_empty_geometry_draws_nothing() -> None:
    result = draw(GeometrySet())
    assert result.drawn_ids == []
    assert np.array_equal(result.image, MAP)


def test_region_out_of_bounds() -> None:
    with pytest.raises(RegionOutOfBounds, match="600 by 400 pixels"):
        draw(region=rect(0, 0, 600, 401))


def test_output_too_large() -> None:
    with pytest.raises(OutputTooLarge):
        draw(scale=8)


# ----------------------------------------------------------------------- duplicate_id


def test_duplicate_identifier_is_rejected_by_the_input() -> None:
    payload = {
        "image_id": "img-0123456789abcdef",
        "grid": grid().model_dump(),
        "geometry": {
            "walls": [{"id": "x", "a": {"x": 0, "y": 0}, "b": {"x": 1, "y": 0}}],
            "lights": [{"id": "x", "position": {"x": 0, "y": 0}, "range": 1}],
        },
    }
    with pytest.raises(ValidationError) as caught:
        OverlayGeometryInput.model_validate(payload)
    assert [error["type"] for error in caught.value.errors()] == ["duplicate_id"]


def test_duplicate_identifier_is_refused_by_core_too() -> None:
    # A set built without validation must still never be drawn with two items sharing a label.
    unchecked = GeometrySet.model_construct(
        unit="grid",
        walls=[Wall(id="x", a=p(0, 0), b=p(1, 0))],
        doors=[Door(id="x", a=p(0, 1), b=p(1, 1))],
        lights=[],
    )
    with pytest.raises(DuplicateId) as caught:
        draw(unchecked)
    body = caught.value.body()
    assert body.code == "duplicate_id"
    assert "'x'" in body.message


# -------------------------------------------------------------------------------- run


def test_run_stores_the_overlay_and_reports_legend_and_drawn_ids(
    store_root: Path, image_store: ImageStore, put_array: Callable[[NDArray[np.uint8]], str]
) -> None:
    request = OverlayGeometryInput(
        image_id=put_array(MAP),
        grid=grid(),
        geometry=GEOMETRY,
        region=rect(300, 0, 300, 200),
        scale=2,
    )
    result = overlay_geometry.run(request, store_root)
    assert isinstance(result, OverlayGeometryOutput)
    assert (result.width_px, result.height_px, result.scale) == (600, 400, 2)
    assert result.region == request.region
    assert result.legend == core.LEGEND
    assert result.drawn_ids == ["d1", "d2"]
    expected = draw(region=request.region, scale=2).image
    assert np.array_equal(decode(image_store.get(result.image_id).data), expected)


def test_run_of_the_whole_map(
    store_root: Path, put_array: Callable[[NDArray[np.uint8]], str]
) -> None:
    request = OverlayGeometryInput(image_id=put_array(MAP), grid=grid(), geometry=GEOMETRY)
    result = overlay_geometry.run(request, store_root)
    assert result.region == core.full_region(MAP)
    assert len(result.drawn_ids) == 7


def test_run_is_repeatable_and_leaves_the_original_unchanged(
    store_root: Path, image_store: ImageStore, put_array: Callable[[NDArray[np.uint8]], str]
) -> None:
    source = put_array(MAP)
    before = image_store.get(source).data
    request = OverlayGeometryInput(image_id=source, grid=grid(33.25, 7.5, 1), geometry=GEOMETRY)
    assert overlay_geometry.run(request, store_root) == overlay_geometry.run(request, store_root)
    assert image_store.get(source).data == before


def test_run_image_not_found(store_root: Path) -> None:
    request = OverlayGeometryInput(image_id="img-0123456789abcdef", grid=grid(), geometry=GEOMETRY)
    with pytest.raises(ImageNotFound):
        overlay_geometry.run(request, store_root)


def test_example_request_runs_on_the_sample_map(store_root: Path, image_store: ImageStore) -> None:
    sample_id = image_store.put(SAMPLE_MAP.read_bytes())
    request = OverlayGeometryInput.model_validate(load_request("overlay_geometry"))
    assert request.image_id == sample_id
    result = overlay_geometry.run(request, store_root)
    assert result.drawn_ids


def test_tool_module_describes_itself() -> None:
    assert overlay_geometry.INPUT is OverlayGeometryInput
    assert overlay_geometry.OUTPUT is OverlayGeometryOutput
    assert overlay_geometry.WRITES_TO_STORE is True
    assert overlay_geometry.DESCRIPTION.startswith("Draw walls, doors and lights over the map")
