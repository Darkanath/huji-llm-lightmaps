"""The area pipeline end to end (SC-008): a geometry set clipped into overlapping areas,
translated to each area's own coordinates and back, then combined, equals the original set,
with nothing duplicated and nothing missing.

Written from the requirements, not from the implementation: SC-008, user story 6 and its
Independent Test, FR-031 to FR-035. The four tools are used as they are, in the order of
data-model.md "Flow": ``clip_geometry``, ``translate_geometry`` there and back,
``combine_areas``. Nothing is adjusted between them.

What is drawn:

- The original set, with positions at 6 decimals, the precision at which every tool returns
  them (research.md R10). ``on_lattice`` puts them on half cells, so that walls share
  corners, end on each other, cross, and run along and through the borders of areas;
  ``anywhere`` uses any millionth of a cell.
- The areas: the map cut into up to 3 by 3 tiles, each widened so that neighbours overlap by
  at least a quarter of a cell, more than the tolerance, plus up to two rectangles placed
  anywhere. Together they cover the map. Each area's identifiers get a prefix of its own,
  as the catalogue asks, and the prefixes are dealt out in any order.

Which originals the property is asked of (decided by the project owner on 2026-12-10): those
in which no two items of the same kind are within the tolerance of each other. Combining
keeps one of any two items it takes for the same (FR-035) and makes one wall of walls that
continue each other (FR-034), so a set that already holds two such items cannot come back
as it was: once they are in different areas, nothing tells them from one item seen twice.
"Within the tolerance of each other" is read as combining reads it, since walls that meet
at a corner are at no distance from each other and must stay two walls:

- two lights no further apart than the tolerance;
- two walls, or two doors, one of which lies along the other, both its ends within the
  tolerance of it;
- two walls that ``merge_segments`` makes one, bridging a gap of the tolerance;
- two doors one of which has an end within the tolerance of the other's length, away from
  the other's ends: doors meet only end to end.

The original is also one that ``join_endpoints`` leaves alone, as every area's geometry is
before it is combined (data-model.md "Flow"): combining joins ends, so a set with ends
nearly meeting, or with an item shorter than the tolerance, would come back joined.

Such originals are built, not selected: ``spaced`` goes through a drawn set and leaves out
each item that would break one of these rules with the items already taken. No example is
rejected with ``assume``.
"""

import itertools
import math

from hypothesis import given
from hypothesis import strategies as st

from tests.conftest import geometry_sets
from toolbox import config
from toolbox.core import geometry as core
from toolbox.models import AreaGeometry, Door, GeometrySet, GridPoint, GridRect, Light, Wall

MILLIONTHS = 10**6
SIZE = 12
"""The map is ``SIZE`` cells square."""
MAP = GridRect(x=0, y=0, width=SIZE, height=SIZE)
PREFIXES = "abcdefghijk"


def cells(low: float, high: float) -> st.SearchStrategy[float]:
    """A number of cells with at most 6 decimals."""
    return st.integers(round(low * MILLIONTHS), round(high * MILLIONTHS)).map(
        lambda n: n / MILLIONTHS
    )


TOLERANCE = config.DUPLICATE_TOLERANCE

type Segment = Wall | Door


def distance(p: GridPoint, q: GridPoint) -> float:
    return math.hypot(p.x - q.x, p.y - q.y)


def distance_to(p: GridPoint, item: Segment) -> float:
    """From a point to the nearest point of a wall or door."""
    dx, dy = item.b.x - item.a.x, item.b.y - item.a.y
    t = ((p.x - item.a.x) * dx + (p.y - item.a.y) * dy) / (dx * dx + dy * dy)
    t = min(1.0, max(0.0, t))
    return math.hypot(p.x - (item.a.x + t * dx), p.y - (item.a.y + t * dy))


def lies_along(part: Segment, whole: Segment) -> bool:
    return distance_to(part.a, whole) <= TOLERANCE and distance_to(part.b, whole) <= TOLERANCE


def ends_within_the_length(one: Segment, other: Segment) -> bool:
    """Whether an end of ``one`` is within the tolerance of ``other`` away from its ends."""
    return any(
        distance_to(end, other) <= TOLERANCE
        and distance(end, other.a) > TOLERANCE
        and distance(end, other.b) > TOLERANCE
        for end in (one.a, one.b)
    )


def unchanged_by[T: (Wall, Door, Light)](before: list[T], after: list[T]) -> bool:
    return sorted(before, key=lambda i: i.id) == sorted(after, key=lambda i: i.id)


def is_spaced(geometry: GeometrySet) -> bool:
    """Whether no two items of a kind are within the tolerance of each other, as the module
    docstring reads it, and joining leaves the set alone."""
    for one, other in itertools.combinations(geometry.lights, 2):
        if distance(one.position, other.position) <= TOLERANCE:
            return False
    for one, other in itertools.combinations(geometry.walls, 2):
        if lies_along(one, other) or lies_along(other, one):
            return False
    for one, other in itertools.combinations(geometry.doors, 2):
        if lies_along(one, other) or lies_along(other, one):
            return False
        if ends_within_the_length(one, other) or ends_within_the_length(other, one):
            return False
    merged = core.merge_segments(GeometrySet(walls=geometry.walls), gap_tolerance=TOLERANCE)
    if not unchanged_by(geometry.walls, merged.geometry.walls):
        return False
    joined = core.join_endpoints(geometry, TOLERANCE).geometry
    return unchanged_by(geometry.walls, joined.walls) and unchanged_by(geometry.doors, joined.doors)


def spaced(geometry: GeometrySet) -> GeometrySet:
    """The set without the items that are within the tolerance of an item of their kind
    taken before them, or that joining would move: each item is taken only if the items
    taken so far, with it, are still spaced."""
    taken = GeometrySet()
    for item in [*geometry.walls, *geometry.doors, *geometry.lights]:
        if isinstance(item, Wall):
            wider = taken.model_copy(update={"walls": [*taken.walls, item]})
        elif isinstance(item, Door):
            wider = taken.model_copy(update={"doors": [*taken.doors, item]})
        else:
            wider = taken.model_copy(update={"lights": [*taken.lights, item]})
        if is_spaced(wider):
            taken = wider
    return taken


on_lattice = st.integers(0, 2 * SIZE).map(lambda n: n / 2)
anywhere = cells(0, SIZE)
near_one_spot = st.integers(0, 40).map(lambda n: 3 + n / 20)
"""Twentieths of a cell within two cells: items crowd each other, so the rules of ``spaced``
are exercised at their limits."""
originals = st.one_of(
    geometry_sets(max_items=8, values=on_lattice),
    geometry_sets(max_items=8, values=anywhere),
    geometry_sets(max_items=8, values=near_one_spot),
).map(spaced)


@st.composite
def edges(draw: st.DrawFn) -> list[tuple[float, float]]:
    """The map cut along one axis into one to three stretches that overlap: each stretch
    as its start and its length."""
    cuts = sorted(
        draw(st.lists(st.one_of(on_lattice, anywhere), max_size=2, unique=True).map(set))
        - {0.0, float(SIZE)}
    )
    bounds = [0.0, *cuts, float(SIZE)]
    stretches: list[tuple[float, float]] = []
    for low, high in itertools.pairwise(bounds):
        before, after = draw(cells(0.25, 2)), draw(cells(0.25, 2))
        start = round(low - before, 6)
        stretches.append((start, round(high + after - start, 6)))
    return stretches


@st.composite
def overlapping_areas(draw: st.DrawFn) -> list[GridRect]:
    """Rectangles that overlap and together cover the map."""
    tiles = [
        GridRect(x=x, y=y, width=width, height=height)
        for x, width in draw(edges())
        for y, height in draw(edges())
    ]
    extra = draw(
        st.lists(
            st.builds(
                GridRect,
                x=cells(-2, SIZE),
                y=cells(-2, SIZE),
                width=cells(0.5, SIZE),
                height=cells(0.5, SIZE),
            ),
            max_size=2,
        )
    )
    return draw(st.permutations([*tiles, *extra]))


def renamed(geometry: GeometrySet, prefix: str) -> GeometrySet:
    return GeometrySet(
        walls=[w.model_copy(update={"id": prefix + w.id}) for w in geometry.walls],
        doors=[d.model_copy(update={"id": prefix + d.id}) for d in geometry.doors],
        lights=[x.model_copy(update={"id": prefix + x.id}) for x in geometry.lights],
    )


def without_prefix(geometry: GeometrySet) -> GeometrySet:
    """The geometry with the two-character area prefix taken off every identifier, listed
    by identifier."""
    return by_identifier(
        GeometrySet(
            walls=[w.model_copy(update={"id": w.id[2:]}) for w in geometry.walls],
            doors=[d.model_copy(update={"id": d.id[2:]}) for d in geometry.doors],
            lights=[x.model_copy(update={"id": x.id[2:]}) for x in geometry.lights],
        )
    )


def by_identifier(geometry: GeometrySet) -> GeometrySet:
    return GeometrySet(
        walls=sorted(geometry.walls, key=lambda i: i.id),
        doors=sorted(geometry.doors, key=lambda i: i.id),
        lights=sorted(geometry.lights, key=lambda i: i.id),
    )


def split(original: GeometrySet, areas: list[GridRect]) -> list[AreaGeometry]:
    """What each area holds after the original is clipped to it, moved to its own
    coordinates and back, and given the area's prefix."""
    held: list[AreaGeometry] = []
    for prefix, area in zip(PREFIXES, areas, strict=False):
        origin = GridPoint(x=area.x, y=area.y)
        clipped = core.clip_geometry(original, area).geometry
        in_area = core.translate_geometry(clipped, origin, "map_to_area")
        on_map = core.translate_geometry(in_area, origin, "area_to_map")
        held.append(AreaGeometry(area=area, geometry=renamed(on_map, f"{prefix}:")))
    return held


def round_trip(original: GeometrySet, areas: list[GridRect]) -> GeometrySet:
    return without_prefix(core.combine_areas(split(original, areas)).geometry)


@given(originals, overlapping_areas())
def test_split_translated_and_combined_equals_the_original(
    original: GeometrySet, areas: list[GridRect]
) -> None:
    assert round_trip(original, areas) == by_identifier(original)


@given(originals, overlapping_areas())
def test_nothing_is_duplicated_and_nothing_is_missing(
    original: GeometrySet, areas: list[GridRect]
) -> None:
    result = core.combine_areas(split(original, areas))
    given_ids = sorted(i.id for i in [*original.walls, *original.doors, *original.lights])
    geometry = result.geometry
    output_ids = [i.id[2:] for i in [*geometry.walls, *geometry.doors, *geometry.lights]]
    assert sorted(output_ids) == given_ids


@given(originals, overlapping_areas())
def test_the_order_of_areas_does_not_change_the_result(
    original: GeometrySet, areas: list[GridRect]
) -> None:
    held = split(original, areas)
    assert core.combine_areas(held[::-1]) == core.combine_areas(held)


def room() -> GeometrySet:
    """Two rooms side by side with a door between them, a diagonal wall, an inner wall that
    ends on another, a double door and three lights."""

    def wall(item_id: str, a: tuple[float, float], b: tuple[float, float]) -> Wall:
        return Wall(id=item_id, a=GridPoint(x=a[0], y=a[1]), b=GridPoint(x=b[0], y=b[1]))

    def door(item_id: str, a: tuple[float, float], b: tuple[float, float], state: str) -> Door:
        return Door.model_validate(
            {
                "id": item_id,
                "a": {"x": a[0], "y": a[1]},
                "b": {"x": b[0], "y": b[1]},
                "state": state,
            }
        )

    return GeometrySet(
        walls=[
            wall("w01", (1, 1), (11, 1)),
            wall("w02", (11, 1), (11, 11)),
            wall("w03", (11, 11), (1, 11)),
            wall("w04", (1, 11), (1, 1)),
            wall("w05", (6, 1), (6, 4)),
            wall("w06", (6, 5), (6, 11)),
            wall("w07", (1, 7), (4.5, 7)),
            wall("w08", (7.5, 7), (11, 7)),
            wall("w09", (2.25, 2.5), (9.75, 10.333333)),
            wall("w10", (3, 7), (3, 11)),
        ],
        doors=[
            door("d1", (6, 4), (6, 5), "closed"),
            door("d2", (4.5, 7), (6, 7), "open"),
            door("d3", (6, 7), (7.5, 7), "open"),
        ],
        lights=[
            Light(id="l1", position=GridPoint(x=3.5, y=4), range=6),
            Light(id="l2", position=GridPoint(x=6, y=6), range=3, color="#ffcc88"),
            Light(id="l3", position=GridPoint(x=8.5, y=9.123456), range=6, intensity=0.5),
        ],
    )


def test_a_wall_held_whole_by_one_area_and_cut_a_hair_short_by_another_comes_back_whole() -> None:
    # Found by Hypothesis. The cut piece has the smaller identifier and is within the
    # tolerance of the whole wall at both ends; it must not stand in for it.
    original = GeometrySet(
        walls=[Wall(id="0", a=GridPoint(x=0.0, y=0.0), b=GridPoint(x=0.0, y=0.100001))],
        lights=[Light(id="00", position=GridPoint(x=0.0, y=0.0), range=1.0)],
    )
    areas = [
        GridRect(x=0.0, y=1e-06, width=0.5, height=0.5),
        GridRect(x=-0.25, y=-0.25, width=12.5, height=12.5),
    ]
    assert is_spaced(original)
    assert round_trip(original, areas) == by_identifier(original)
    assert round_trip(original, areas[::-1]) == by_identifier(original)


def test_a_cut_piece_within_the_tolerance_of_another_wall_is_not_taken_for_that_wall() -> None:
    # Found by Hypothesis. Wall "0" leaves wall "00" at a shallow angle; the piece of it in
    # the first area is within the tolerance of "00" over its whole length.
    def at(x: float, y: float) -> GridPoint:
        return GridPoint(x=x, y=y)

    original = GeometrySet(
        walls=[
            Wall(id="1", a=at(0.0, 0.0), b=at(0.0, 0.5)),
            Wall(id="0", a=at(0.5, 0.0), b=at(2.0, 0.5)),
            Wall(id="00", a=at(1.0, 0.0), b=at(0.0, 0.0)),
        ],
        doors=[Door(id="01", a=at(0.0, 0.0), b=at(0.0, 0.5), state="open")],
        lights=[Light(id="000", position=at(0.0, 0.0), range=1.0)],
    )
    areas = [
        GridRect(x=-0.25, y=-0.25, width=1.0, height=12.5),
        GridRect(x=0.25, y=-0.25, width=12.0, height=12.5),
    ]
    assert is_spaced(original)
    assert round_trip(original, areas) == by_identifier(original)
    assert round_trip(original, areas[::-1]) == by_identifier(original)


def test_a_plain_set_is_spaced() -> None:
    assert is_spaced(room())
    assert spaced(room()) == room()
    assert is_spaced(GeometrySet())


def test_lights_on_one_spot_in_different_areas_become_one() -> None:
    # Found by Hypothesis, and the documented limit of combining (data-model.md "Rules by
    # tool"): five lights within the tolerance of each other. The first area holds one of
    # them and cannot tell which of the five it holds, so the five become one.
    spot = GridPoint(x=0.0, y=0.0)
    original = GeometrySet(
        lights=[
            Light(id="2", position=spot, range=1.0),
            Light(id="000", position=spot, range=1.0),
            Light(id="0000", position=spot, range=1.0),
            Light(id="4", position=spot, range=1.0),
            Light(id="1", position=GridPoint(x=0.000126, y=1e-06), range=1.0),
        ]
    )
    areas = [
        GridRect(x=3e-06, y=0.0, width=0.5, height=0.5),
        GridRect(x=-0.250125, y=-0.25, width=12.500127, height=12.5077),
    ]
    assert not is_spaced(original)
    assert len(spaced(original).lights) == 1
    held = split(original, areas)
    assert [len(area.geometry.lights) for area in held] == [1, 5]
    result = core.combine_areas(held)
    assert [x.id for x in result.geometry.lights] == ["a:1"]
    assert {r.id: (r.reason, r.into) for r in result.provenance.removed} == {
        f"b:{item_id}": ("duplicate", "a:1") for item_id in ("000", "0000", "1", "2", "4")
    }


def test_a_hand_written_set_split_into_two_overlapping_areas_comes_back() -> None:
    # The spec's Independent Test for user story 6.
    areas = [
        GridRect(x=0, y=0, width=7, height=12),
        GridRect(x=5, y=0, width=7, height=12),
    ]
    assert round_trip(room(), areas) == room()
    assert round_trip(room(), areas[::-1]) == room()


def test_a_hand_written_set_split_into_nine_overlapping_areas_comes_back() -> None:
    areas = [
        GridRect(x=x, y=y, width=5, height=5.5) for x in (-0.5, 3.5, 7.5) for y in (-0.25, 3.5, 7)
    ]
    held = split(room(), areas)
    result = core.combine_areas(held)
    assert without_prefix(result.geometry) == room()
    given_count = sum(
        len(a.geometry.walls) + len(a.geometry.doors) + len(a.geometry.lights) for a in held
    )
    assert given_count - len(result.provenance.removed) == 16
