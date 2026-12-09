"""translate_geometry: exact round trips, exact shifts, authorship and stability, for any input.

Written from the requirements, not from the implementation: FR-032, FR-036 and FR-068 of the
spec, data-model.md "Rules by tool" (``map_to_area`` then ``area_to_map`` returns the input
exactly) and research.md R10 (positions are rounded to 6 decimals at the output, geometry is
listed by identifier).

Every tool returns positions at 6 decimals, so ``at_output_precision`` draws coordinates and
origins as whole millionths of a cell: for those, both round trips must be exact. For any
other input the round trip returns the input rounded to 6 decimals. The expected values are
worked out with exact decimal arithmetic, never with the floating-point subtraction a naive
implementation would use.
"""

from decimal import Decimal
from typing import Literal

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from tests.conftest import coordinates, geometry_sets
from toolbox.core import geometry as core
from toolbox.core.errors import InvalidInput
from toolbox.models import Door, GeometrySet, GridPoint, Light, Wall

MILLIONTHS = 10**6

at_output_precision = st.integers(-500 * MILLIONTHS, 500 * MILLIONTHS).map(lambda n: n / MILLIONTHS)
"""A coordinate in cells with at most 6 decimals, as every tool returns."""
origins_at_output_precision = st.builds(GridPoint, x=at_output_precision, y=at_output_precision)
precise_sets = geometry_sets(values=at_output_precision)
directions = st.sampled_from(["map_to_area", "area_to_map"])
type Direction = Literal["map_to_area", "area_to_map"]


def by_identifier(geometry: GeometrySet) -> GeometrySet:
    return GeometrySet(
        walls=sorted(geometry.walls, key=lambda i: i.id),
        doors=sorted(geometry.doors, key=lambda i: i.id),
        lights=sorted(geometry.lights, key=lambda i: i.id),
    )


def reverse(direction: Direction) -> Direction:
    return "area_to_map" if direction == "map_to_area" else "map_to_area"


def shifted(value: float, origin: float, direction: Direction) -> float:
    """The exact decimal result for coordinates at 6 decimals, as the nearest float."""
    a, b = Decimal(repr(value)), Decimal(repr(origin))
    return float(a - b if direction == "map_to_area" else a + b)


def positions(item: Wall | Door | Light) -> list[GridPoint]:
    return [item.position] if isinstance(item, Light) else [item.a, item.b]


def items(geometry: GeometrySet) -> list[Wall | Door | Light]:
    return [*geometry.walls, *geometry.doors, *geometry.lights]


def rounded(geometry: GeometrySet) -> GeometrySet | None:
    """The geometry with every position rounded to 6 decimals, or None when that leaves a
    wall or door with no length."""

    def at(p: GridPoint) -> GridPoint:
        return GridPoint(x=round(p.x, 6) + 0.0, y=round(p.y, 6) + 0.0)

    walls: list[Wall] = []
    doors: list[Door] = []
    for item in [*geometry.walls, *geometry.doors]:
        a, b = at(item.a), at(item.b)
        if a == b:
            return None
        if isinstance(item, Wall):
            walls.append(item.model_copy(update={"a": a, "b": b}))
        else:
            doors.append(item.model_copy(update={"a": a, "b": b}))
    lights = [lamp.model_copy(update={"position": at(lamp.position)}) for lamp in geometry.lights]
    return by_identifier(GeometrySet(walls=walls, doors=doors, lights=lights))


@given(precise_sets, origins_at_output_precision, directions)
def test_a_round_trip_returns_the_input_exactly(
    geometry: GeometrySet, origin: GridPoint, direction: Direction
) -> None:
    # Both orders: map_to_area then area_to_map, and area_to_map then map_to_area.
    there = core.translate_geometry(geometry, origin, direction)
    back = core.translate_geometry(there, origin, reverse(direction))
    assert back == by_identifier(geometry)


@given(precise_sets, origins_at_output_precision, directions)
def test_every_position_moves_by_exactly_the_origin(
    geometry: GeometrySet, origin: GridPoint, direction: Direction
) -> None:
    result = core.translate_geometry(geometry, origin, direction)
    before = {i.id: i for i in items(geometry)}
    for item in items(result):
        for got, given_point in zip(positions(item), positions(before[item.id]), strict=True):
            assert got.x == shifted(given_point.x, origin.x, direction)
            assert got.y == shifted(given_point.y, origin.y, direction)


@given(precise_sets, origins_at_output_precision, directions)
def test_identifiers_kinds_and_other_fields_are_unchanged(
    geometry: GeometrySet, origin: GridPoint, direction: Direction
) -> None:
    # FR-036, FR-068: the same items, of the same kinds, with only their positions moved.
    result = core.translate_geometry(geometry, origin, direction)
    assert [w.id for w in result.walls] == sorted(w.id for w in geometry.walls)
    assert [d.id for d in result.doors] == sorted(d.id for d in geometry.doors)
    assert [lamp.id for lamp in result.lights] == sorted(lamp.id for lamp in geometry.lights)
    doors = {d.id: d for d in geometry.doors}
    for door in result.doors:
        assert door.state == doors[door.id].state
    lights = {lamp.id: lamp for lamp in geometry.lights}
    for lamp in result.lights:
        assert lamp.model_copy(update={"position": lights[lamp.id].position}) == lights[lamp.id]


@given(geometry_sets(), st.builds(GridPoint, x=coordinates, y=coordinates), directions)
def test_any_input_comes_back_rounded_to_six_decimals(
    geometry: GeometrySet, origin: GridPoint, direction: Direction
) -> None:
    expected = rounded(geometry)
    assume(expected is not None)
    there = core.translate_geometry(geometry, origin, direction)
    for item in items(there):
        for p in positions(item):
            assert (round(p.x, 6), round(p.y, 6)) == (p.x, p.y)
    assert core.translate_geometry(there, origin, reverse(direction)) == expected


@given(geometry_sets(), st.builds(GridPoint, x=coordinates, y=coordinates), directions)
def test_an_item_left_with_no_length_is_refused_and_named(
    geometry: GeometrySet, origin: GridPoint, direction: Direction
) -> None:
    # Translation either succeeds, or refuses because some wall or door is shorter than the
    # output precision; it never fails in any other way.
    try:
        core.translate_geometry(geometry, origin, direction)
    except InvalidInput as error:
        short = [
            i.id
            for i in [*geometry.walls, *geometry.doors]
            if abs(i.a.x - i.b.x) < 2e-6 and abs(i.a.y - i.b.y) < 2e-6
        ]
        assert short, error.message
        assert any(item_id in error.message for item_id in short)


@given(st.data(), precise_sets, origins_at_output_precision, directions)
def test_any_permutation_of_the_input_gives_the_same_output(
    data: st.DataObject, geometry: GeometrySet, origin: GridPoint, direction: Direction
) -> None:
    shuffled = GeometrySet(
        walls=data.draw(st.permutations(geometry.walls)),
        doors=data.draw(st.permutations(geometry.doors)),
        lights=data.draw(st.permutations(geometry.lights)),
    )
    assert core.translate_geometry(shuffled, origin, direction) == core.translate_geometry(
        geometry, origin, direction
    )


@pytest.mark.parametrize("direction", ["map_to_area", "area_to_map"])
def test_naive_floating_point_would_not_round_trip(direction: Direction) -> None:
    # Guards the test data: plain subtraction and addition do lose the input here, so the
    # exact round trip above is a real requirement, not one floats meet by themselves.
    assert (0.1 - 0.7) + 0.7 != 0.1
    assert (0.1 + 0.7) - 0.7 != 0.1
    assert (0.2 - 1.1) + 1.1 != 0.2
    assert (0.2 + 1.1) - 1.1 != 0.2
    geometry = GeometrySet(lights=[Light(id="l1", position=GridPoint(x=0.1, y=0.2), range=3)])
    origin = GridPoint(x=0.7, y=1.1)
    back = core.translate_geometry(
        core.translate_geometry(geometry, origin, direction), origin, reverse(direction)
    )
    assert back == geometry
