"""The picture of a trace over its map (research R12; data-model.md sections 1 and 7;
plan.md, "Pictures").

The made-up map is 4 by 3 cells, drawn at 40 pixels a cell: 160 by 120 pixels, and the
legend strip under it, which on a map this narrow is five rows of a cell's height, one a
look. Colours are read from the drawn image, before it is encoded: the encoding is lossy.
"""

import dataclasses
from pathlib import Path

import pytest
from PIL import Image

from evaluation.config import MapSettings, PictureSettings
from evaluation.geometry import Piece, Point
from evaluation.items import Items, Light, Portal, Wall
from evaluation.picture import (
    DRAWING_VERSION,
    draw,
    ensure,
    file_name,
    fingerprint,
    picture_settings_sha256,
)
from evaluation.score import Score, score
from evaluation.uvtt import Reference, read_reference
from tests.folders import settings
from tests.made_up import image_text, uvtt, write_json
from tests.support import scoring

type XY = tuple[float, float]

MAP = MapSettings("castle", "castle.dd2vtt", ("castle_map",), 4, 3)
BLOCKED = "#ff00ff"
"""Here the blocked cross has a colour no other look uses, to be told apart in a pixel."""


def rgb(colour: str) -> tuple[int, int, int]:
    return (int(colour[1:3], 16), int(colour[3:5], 16), int(colour[5:7], 16))


def piece(a: XY, b: XY) -> Piece:
    return Piece(Point(*a), Point(*b))


@pytest.fixture
def look(tmp_path: Path) -> PictureSettings:
    return dataclasses.replace(
        settings(tmp_path).picture,
        blocked=dataclasses.replace(settings(tmp_path).picture.blocked, color=BLOCKED),
    )


@pytest.fixture
def reference(tmp_path: Path) -> Reference:
    """A wall along y = 0.5; three portals; two light sources. The image is one colour."""
    write_json(
        tmp_path / "castle.dd2vtt",
        uvtt(
            walls=[[(0, 0.5), (4, 0.5)]],
            portals=[
                ((1.5, 1.5), (2.5, 1.5)),  # traced where it is: found
                ((3.5, 0.9), (3.5, 1.6)),  # not traced: missed
                ((0.5, 2.5), (1.5, 2.5)),  # walled over: missed and blocked
            ],
            lights=[(0.3, 1.2), (3.0, 2.0)],  # traced half a cell off: found; not traced
            image=image_text(colour=(100, 200, 40)),
        ),
    )
    return read_reference(tmp_path, MAP, 1e-9)


TRACED = Items(
    walls=(
        Wall(piece((0, 0.5), (2, 0.5)), "w1"),  # right: on the reference's wall
        Wall(piece((0, 2), (4, 2)), "w2"),  # invented: no reference wall near
        Wall(piece((0.5, 2.5), (1.5, 2.5)), "w3"),  # invented, and across the third portal
    ),
    portals=(
        Portal(piece((1.5, 1.5), (2.5, 1.5)), "p1"),  # right
        Portal(piece((2.5, 2.5), (3.5, 2.5)), "p2"),  # invented
    ),
    lights=(
        Light(Point(0.8, 1.2), "l1"),  # right
        Light(Point(2.0, 2.5), "l2"),  # invented
    ),
)


@pytest.fixture
def scored(reference: Reference) -> Score:
    result = score(reference.items, TRACED, scoring())
    # The made-up trace is what the comments above say it is.
    assert (result.walls.found_length, result.walls.right_length) == (2.25, 2.0)
    assert (len(result.portals.missing), len(result.portals.blocked)) == (2, 1)
    assert (result.portals.matched, result.lights.matched) == (1, 1)
    return result


# --- The drawing ------------------------------------------------------------------------


def test_the_size_is_the_map_at_the_pixels_a_cell_and_the_legend_strip(
    reference: Reference, scored: Score, look: PictureSettings
) -> None:
    # 160 pixels hold one legend entry a row: five rows of a cell's height under the map.
    assert draw(reference, TRACED, scored, look).size == (160, 120 + 5 * 40)
    larger = dataclasses.replace(look, cell_px=50)
    assert draw(reference, TRACED, scored, larger).size == (200, 150 + 5 * 50)


def test_on_a_map_of_25_cells_the_legend_is_one_row(tmp_path: Path, look: PictureSettings) -> None:
    write_json(tmp_path / "wide.dd2vtt", uvtt(columns=25, rows=25, image=image_text(250, 250)))
    wide = read_reference(
        tmp_path, MapSettings("castle", "wide.dd2vtt", ("castle_map",), 25, 25), 1e-9
    )
    nothing = Items((), (), ())
    image = draw(wide, nothing, score(wide.items, nothing, scoring()), look)
    assert image.size == (1000, 1000 + 40)


def test_each_look_is_drawn_where_its_item_is(
    reference: Reference, scored: Score, look: PictureSettings
) -> None:
    image = draw(reference, TRACED, scored, look)
    casing = rgb(look.casing)
    found, missed, right, invented = (
        rgb(v.color) for v in (look.found, look.missed, look.right, look.invented)
    )
    seen = {
        # The map, darkened by map_dim 0.55: (100, 200, 40) x 0.45.
        "the map": image.getpixel((150, 110)),
        # Walls, by length. The reference's wall is found as far as 0.25 past the trace's
        # end at x = 2 (pixel 90) and missed from there; the trace lies over the found part.
        "wall right": image.getpixel((40, 20)),
        "wall found": image.getpixel((86, 20)),
        "wall missed": image.getpixel((130, 20)),
        "the casing beside the missed wall": image.getpixel((130, 23)),
        # The invented wall along y = 2 (pixel 80) is broken: 8 pixels drawn, 4 not.
        "wall invented, a dash": image.getpixel((4, 80)),
        "wall invented, a gap": image.getpixel((10, 80)),
        # Portals.
        "portal right": image.getpixel((80, 60)),
        "portal missed": image.getpixel((140, 50)),
        "portal invented": image.getpixel((104, 100)),
        "portal blocked, the cross at its middle": image.getpixel((40, 100)),
        # Light sources: the reference's are rings, the trace's discs.
        "light found, its ring": image.getpixel((2, 48)),
        "light found, inside the ring": image.getpixel((7, 48)),
        "light right": image.getpixel((32, 48)),
        "light missed, its ring": image.getpixel((120, 69)),
        "light invented": image.getpixel((86, 100)),
        "light invented, its middle": image.getpixel((80, 100)),
    }
    assert seen == {
        "the map": (45, 90, 18),
        "wall right": right,
        "wall found": found,
        "wall missed": missed,
        "the casing beside the missed wall": casing,
        "wall invented, a dash": invented,
        "wall invented, a gap": (45, 90, 18),
        "portal right": right,
        "portal missed": missed,
        "portal invented": invented,
        "portal blocked, the cross at its middle": rgb(BLOCKED),
        "light found, its ring": found,
        "light found, inside the ring": (45, 90, 18),
        "light right": right,
        "light missed, its ring": missed,
        "light invented": invented,
        "light invented, its middle": casing,
    }


def test_a_portal_is_wider_than_a_wall_and_has_end_ticks(
    reference: Reference, scored: Score, look: PictureSettings
) -> None:
    image = draw(reference, TRACED, scored, look)
    right = rgb(look.right.color)
    # The right wall is 3 pixels wide: 2 off its middle is its casing. The right portal is
    # 3 x 1.7, 5 pixels wide: 2 off its middle is still the portal.
    assert image.getpixel((40, 22)) == rgb(look.casing)
    assert image.getpixel((80, 62)) == right
    # A tick across each end, where the line itself does not reach.
    assert image.getpixel((60, 66)) == right
    assert image.getpixel((80, 66)) == (45, 90, 18)


def test_a_reference_portal_is_drawn_found_and_missed_by_length(
    reference: Reference, look: PictureSettings
) -> None:
    # The traced portal (1.5, 1.5)-(1.9, 1.5) on the first reference portal, (1.5, 1.5)-
    # (2.5, 1.5): the reference portal is found up to x 2.15 (pixel 86) and missed beyond.
    # The traced portal's tick at pixel 76 and its casing reach pixel 80.
    traced = Items((), (Portal(piece((1.5, 1.5), (1.9, 1.5)), "p1"),), ())
    image = draw(reference, traced, score(reference.items, traced, scoring()), look)
    assert image.getpixel((83, 60)) == rgb(look.found.color)
    assert image.getpixel((96, 60)) == rgb(look.missed.color)
    # A tick at the portal's own end, x 2.5 (pixel 100), and none where found meets missed.
    assert image.getpixel((100, 70)) == rgb(look.missed.color)
    assert image.getpixel((86, 70)) == (45, 90, 18)


def test_a_traced_portal_is_drawn_right_and_invented_by_length(
    reference: Reference, look: PictureSettings
) -> None:
    # The traced portal (1.5, 1.5)-(3, 1.5) over the first reference portal: right up to
    # x 2.75 (pixel 110), invented beyond it, broken, its first dash from 110 to 118.
    traced = Items((), (Portal(piece((1.5, 1.5), (3.0, 1.5)), "p1"),), ())
    image = draw(reference, traced, score(reference.items, traced, scoring()), look)
    assert image.getpixel((90, 60)) == rgb(look.right.color)
    assert image.getpixel((113, 60)) == rgb(look.invented.color)
    # A tick at the traced portal's own end, x 3 (pixel 120), and none at pixel 110; looked
    # at above the line, away from the missed light source's ring at (120, 80).
    assert image.getpixel((120, 52)) == rgb(look.invented.color)
    assert image.getpixel((110, 52)) == (45, 90, 18)


def test_the_drawing_is_version_2() -> None:
    # Portals drawn by length (the owner's decision after T031): new pictures beside the old.
    assert DRAWING_VERSION == 2


def test_the_legend_strip_holds_the_five_looks(
    reference: Reference, scored: Score, look: PictureSettings
) -> None:
    strip = draw(reference, TRACED, scored, look).crop((0, 120, 160, 320))
    colours = {colour for _, colour in strip.getcolors(maxcolors=160 * 200)}  # type: ignore[union-attr]
    assert {
        rgb(v) for v in (look.found.color, look.missed.color, look.right.color, look.invented.color)
    } <= colours
    assert rgb(BLOCKED) in colours
    # The strip is not the map: its ground is the casing.
    assert strip.getpixel((0, 0)) == rgb(look.casing)


def test_an_empty_trace_draws_every_reference_item_as_missed(
    reference: Reference, look: PictureSettings
) -> None:
    nothing = Items((), (), ())
    image = draw(reference, nothing, score(reference.items, nothing, scoring()), look)
    assert image.getpixel((40, 20)) == rgb(look.missed.color)
    assert image.getpixel((80, 60)) == rgb(look.missed.color)


# --- The name ---------------------------------------------------------------------------


def test_the_fingerprint_is_twelve_digits_of_the_reference_and_the_settings(
    look: PictureSettings,
) -> None:
    first = fingerprint("a" * 64, scoring(), look)
    assert len(first) == 12 and set(first) <= set("0123456789abcdef")
    assert fingerprint("a" * 64, scoring(), look) == first
    others = {
        fingerprint("b" * 64, scoring(), look),
        fingerprint("a" * 64, scoring(wall_distance_cells=0.3), look),
        fingerprint("a" * 64, scoring(), dataclasses.replace(look, quality=70)),
        fingerprint("a" * 64, scoring(), dataclasses.replace(look, cell_px=30)),
    }
    assert len(others | {first}) == 5


def test_the_name_is_the_trace_and_the_fingerprint(look: PictureSettings) -> None:
    name = file_name("8ee54db9", "a" * 64, scoring(), look)
    assert name == f"8ee54db9-{fingerprint('a' * 64, scoring(), look)}.webp"


def test_the_picture_settings_have_a_fingerprint_of_their_own(look: PictureSettings) -> None:
    first = picture_settings_sha256(look)
    assert len(first) == 64
    assert picture_settings_sha256(dataclasses.replace(look, map_dim=0.5)) != first


# --- The file ---------------------------------------------------------------------------


def test_it_is_written_as_webp_and_never_rewritten(
    tmp_path: Path, reference: Reference, scored: Score, look: PictureSettings
) -> None:
    path = tmp_path / "pictures" / "one.webp"
    path.parent.mkdir()
    assert ensure(path, reference, TRACED, scored, look) is True
    with Image.open(path) as written:
        assert (written.format, written.size) == ("WEBP", (160, 320))
    path.write_bytes(b"kept")
    assert ensure(path, reference, TRACED, scored, look) is False
    assert path.read_bytes() == b"kept"


def test_a_lower_quality_is_a_smaller_file(
    tmp_path: Path, reference: Reference, scored: Score, look: PictureSettings
) -> None:
    ensure(tmp_path / "80.webp", reference, TRACED, scored, look)
    ensure(tmp_path / "5.webp", reference, TRACED, scored, dataclasses.replace(look, quality=5))
    assert (tmp_path / "5.webp").stat().st_size < (tmp_path / "80.webp").stat().st_size
