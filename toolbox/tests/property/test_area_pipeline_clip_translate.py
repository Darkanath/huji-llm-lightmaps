"""clip_geometry then translate_geometry: clipping to an area, moving the result to that
area's own coordinates and back, returns the clipped set exactly.

Written from the requirements, not from the implementation: FR-031 and FR-032 of the spec,
user story 6 scenarios 1 and 2, and data-model.md "Rules by tool" (``map_to_area`` followed
by ``area_to_map`` with the same origin returns the input exactly). The tools are used as
they are: nothing is adjusted between the two.

Positions are drawn as whole millionths of a cell, the precision at which every tool returns
them (research.md R10), and so are the area's corner and its size. An area is given as its
top-left corner and its size, as an agent gives it, and its top-left corner is the origin
of its own coordinates.

Two sources of geometry are used: any geometry over a wide range, and geometry whose
coordinates are the area's edges, a millionth of a cell inside or outside them, or between
them, where cutting and rounding are hardest to get right.
"""

from hypothesis import given
from hypothesis import strategies as st

from tests.conftest import geometry_sets
from toolbox.core import geometry as core
from toolbox.models import Door, GeometrySet, GridPoint, GridRect, Light, Wall

MILLIONTHS = 10**6


def cells(low: float, high: float) -> st.SearchStrategy[float]:
    """A number of cells with at most 6 decimals."""
    return st.integers(round(low * MILLIONTHS), round(high * MILLIONTHS)).map(
        lambda n: n / MILLIONTHS
    )


@st.composite
def areas(draw: st.DrawFn) -> GridRect:
    return GridRect(
        x=draw(cells(-300, 300)),
        y=draw(cells(-300, 300)),
        width=draw(cells(0.1, 400)),
        height=draw(cells(0.1, 400)),
    )


@st.composite
def near_area_sets(draw: st.DrawFn, area: GridRect) -> GeometrySet:
    """Items whose coordinates are the area's edges, just inside or outside them, or between,
    at 6 decimals."""
    xs = [area.x, area.x + area.width]
    ys = [area.y, area.y + area.height]

    def coordinate(edges: list[float]) -> float:
        edge = draw(st.sampled_from(edges))
        offset = draw(st.sampled_from([0.0, 0.0, 1e-6, -1e-6, 0.3, -0.3, 2.0, -2.0]))
        share = draw(st.sampled_from([0.0, 0.25, 0.5]))
        return round(edge + offset + share * (edges[1] - edges[0]), 6)

    def position() -> GridPoint:
        return GridPoint(x=coordinate(xs), y=coordinate(ys))

    walls: list[Wall] = []
    doors: list[Door] = []
    lights: list[Light] = []
    for index in range(draw(st.integers(0, 10))):
        kind = draw(st.sampled_from(["wall", "wall", "door", "light"]))
        a = position()
        if kind == "light":
            lights.append(Light(id=f"l{index}", position=a, range=4))
            continue
        b = position()
        if a == b:
            continue
        if kind == "wall":
            walls.append(Wall(id=f"w{index}", a=a, b=b))
        else:
            doors.append(Door(id=f"d{index}", a=a, b=b, state="open"))
    return GeometrySet(walls=walls, doors=doors, lights=lights)


@st.composite
def cases(draw: st.DrawFn) -> tuple[GeometrySet, GridRect]:
    area = draw(areas())
    geometry = draw(st.one_of(near_area_sets(area), geometry_sets(values=cells(-500, 500))))
    return geometry, area


def there_and_back(geometry: GeometrySet, area: GridRect) -> GeometrySet:
    origin = GridPoint(x=area.x, y=area.y)
    in_area = core.translate_geometry(geometry, origin, "map_to_area")
    return core.translate_geometry(in_area, origin, "area_to_map")


@given(cases())
def test_clipping_then_translating_to_the_area_and_back_returns_the_clipped_set_exactly(
    case: tuple[GeometrySet, GridRect],
) -> None:
    geometry, area = case
    clipped = core.clip_geometry(geometry, area).geometry
    back = there_and_back(clipped, area)
    assert back == clipped
    assert back.model_dump_json() == clipped.model_dump_json()


@given(cases())
def test_the_clipped_set_in_area_coordinates_keeps_every_identifier_and_kind(
    case: tuple[GeometrySet, GridRect],
) -> None:
    geometry, area = case
    clipped = core.clip_geometry(geometry, area).geometry
    in_area = core.translate_geometry(clipped, GridPoint(x=area.x, y=area.y), "map_to_area")
    assert [w.id for w in in_area.walls] == [w.id for w in clipped.walls]
    assert [(d.id, d.state) for d in in_area.doors] == [(d.id, d.state) for d in clipped.doors]
    assert [(x.id, x.range, x.color, x.intensity) for x in in_area.lights] == [
        (x.id, x.range, x.color, x.intensity) for x in clipped.lights
    ]


def test_a_hand_written_set_clipped_and_translated_there_and_back_is_the_clipped_set() -> None:
    area = GridRect(x=3.5, y=2.25, width=8, height=6)
    geometry = GeometrySet(
        walls=[
            Wall(id="w1", a=GridPoint(x=1, y=4), b=GridPoint(x=14, y=4)),
            Wall(id="w2", a=GridPoint(x=5, y=1), b=GridPoint(x=9, y=10)),
            Wall(id="w3", a=GridPoint(x=6, y=3), b=GridPoint(x=7, y=5.5)),
        ],
        doors=[Door(id="d1", a=GridPoint(x=11, y=5), b=GridPoint(x=12, y=5), state="open")],
        lights=[
            Light(id="l1", position=GridPoint(x=4.1, y=7.333333), range=6),
            Light(id="l2", position=GridPoint(x=20, y=7), range=6),
        ],
    )
    clipped = core.clip_geometry(geometry, area).geometry
    assert [w.id for w in clipped.walls] == ["w1", "w2", "w3"]
    assert [x.id for x in clipped.lights] == ["l1"]
    assert there_and_back(clipped, area) == clipped
