"""clip_geometry: containment, provenance, authorship and stability, for any input.

Written from the requirements, not from the implementation: FR-031, FR-036, FR-037 and FR-068
of the spec, the "Segments that vanish" edge case, and data-model.md "Provenance",
"Identifier rules" and "Rules by tool". The rectangle is closed: its edge is inside. "Inside"
is stated against the area's edges at output precision, 6 decimals, which is what the tool
clips to (decided by the project owner on 2026-12-10).

Two sources of input are used. ``geometry_sets`` gives any geometry over a wide range, and
``near_area_sets`` puts ends on, near and across the edges and corners of the area, where
cutting is hardest to get right.
"""

import math

from hypothesis import given
from hypothesis import strategies as st

from tests.conftest import geometry_sets
from toolbox.core import geometry as core
from toolbox.models import ClipGeometryOutput, Door, GeometrySet, GridPoint, GridRect, Light, Wall

PRECISION = 1e-6
"""Output positions are rounded to 6 decimals of a cell (research.md R10)."""

sides = st.floats(0.1, 400, allow_nan=False, allow_infinity=False)
corners = st.floats(-300, 300, allow_nan=False, allow_infinity=False)


@st.composite
def areas(draw: st.DrawFn) -> GridRect:
    return GridRect(x=draw(corners), y=draw(corners), width=draw(sides), height=draw(sides))


@st.composite
def near_area_sets(draw: st.DrawFn, area: GridRect) -> GeometrySet:
    """Items whose coordinates are the area's edges, just inside or outside them, or between."""
    xs = [area.x, area.x + area.width]
    ys = [area.y, area.y + area.height]

    def coordinate(edges: list[float]) -> float:
        edge = draw(st.sampled_from(edges))
        offset = draw(st.sampled_from([0.0, 0.0, 1e-7, -1e-7, 0.3, -0.3, 2.0, -2.0]))
        share = draw(st.sampled_from([0.0, 0.25, 0.5]))
        return edge + offset + share * (edges[1] - edges[0])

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
    geometry = draw(st.one_of(near_area_sets(area), geometry_sets()))
    return geometry, area


def edges(area: GridRect) -> tuple[float, float, float, float]:
    """The area's left, top, right and bottom at output precision, 6 decimals: the edges the
    tool clips to (decided by the project owner on 2026-12-10). The far edges are sums, and
    the sum of two values at 6 decimals is not always the float nearest the value meant."""
    return (
        round(area.x, 6) + 0.0,
        round(area.y, 6) + 0.0,
        round(area.x + area.width, 6) + 0.0,
        round(area.y + area.height, 6) + 0.0,
    )


def inside(p: GridPoint, area: GridRect) -> bool:
    left, top, right, bottom = edges(area)
    return left <= p.x <= right and top <= p.y <= bottom


def strictly_inside(p: GridPoint, area: GridRect, margin: float) -> bool:
    left, top, right, bottom = edges(area)
    return left + margin < p.x < right - margin and top + margin < p.y < bottom - margin


def at_output_precision(value: float) -> bool:
    return round(value, 6) == value


def segments(geometry: GeometrySet) -> list[Wall | Door]:
    return [*geometry.walls, *geometry.doors]


def output_items(result: ClipGeometryOutput) -> list[Wall | Door | Light]:
    return [*result.geometry.walls, *result.geometry.doors, *result.geometry.lights]


def distance_to_line(p: GridPoint, item: Wall | Door) -> float:
    dx, dy = item.b.x - item.a.x, item.b.y - item.a.y
    return abs((p.x - item.a.x) * dy - (p.y - item.a.y) * dx) / math.hypot(dx, dy)


@given(cases())
def test_every_output_point_lies_inside_the_area(case: tuple[GeometrySet, GridRect]) -> None:
    geometry, area = case
    result = core.clip_geometry(geometry, area)
    for item in segments(result.geometry):
        assert inside(item.a, area), (item, area)
        assert inside(item.b, area), (item, area)
    for lamp in result.geometry.lights:
        assert inside(lamp.position, area), (lamp, area)


@given(cases())
def test_every_coordinate_the_tool_computes_is_at_output_precision(
    case: tuple[GeometrySet, GridRect],
) -> None:
    # research.md R10. A coordinate the tool did not change is returned as given, whatever
    # its precision, which keeps a horizontal or vertical item exactly so; a coordinate it
    # computed is at 6 decimals.
    geometry, area = case
    result = core.clip_geometry(geometry, area)
    given_items = {i.id: i for i in segments(geometry)}
    for item in segments(result.geometry):
        original = given_items[item.id]
        for end, given_end in ((item.a, original.a), (item.b, original.b)):
            if end.x != given_end.x:
                assert at_output_precision(end.x), item
            if end.y != given_end.y:
                assert at_output_precision(end.y), item


def test_a_cut_at_a_far_edge_that_is_an_inexact_sum_is_at_output_precision() -> None:
    # Found by Hypothesis in the area pipeline: 0.000001 + 0.100001 is 0.10000200000000001
    # in floating point, and the cut end used to take that value.
    area = GridRect(x=1e-06, y=0.0, width=0.100001, height=0.1)
    geometry = GeometrySet(
        walls=[Wall(id="w0", a=GridPoint(x=0.125002, y=0.0), b=GridPoint(x=1e-06, y=0.0))]
    )
    (cut,) = core.clip_geometry(geometry, area).geometry.walls
    assert cut.a == GridPoint(x=0.100002, y=0.0)
    assert cut.b == GridPoint(x=1e-06, y=0.0)


@given(cases())
def test_provenance_accounts_for_every_input_identifier_exactly_once(
    case: tuple[GeometrySet, GridRect],
) -> None:
    geometry, area = case
    result = core.clip_geometry(geometry, area)
    given_ids = sorted(i.id for i in [*segments(geometry), *geometry.lights])
    derived = [s for d in result.provenance.derived for s in d.sources]
    removed = [r.id for r in result.provenance.removed]
    assert sorted(derived + removed) == given_ids
    assert sorted(d.id for d in result.provenance.derived) == sorted(
        i.id for i in output_items(result)
    )
    for entry in result.provenance.derived:
        assert entry.sources == [entry.id]
        assert entry.change in ("unchanged", "cut")
    for entry in result.provenance.removed:
        assert entry.reason in ("outside_area", "zero_length")
        assert entry.into is None


@given(cases())
def test_every_output_item_is_an_input_item_of_the_same_kind(
    case: tuple[GeometrySet, GridRect],
) -> None:
    # FR-036, FR-068: nothing is added, and no item changes kind.
    geometry, area = case
    result = core.clip_geometry(geometry, area)
    given_items = {i.id: i for i in [*segments(geometry), *geometry.lights]}
    kinds = {d.id: d.kind for d in result.provenance.derived}
    for item in output_items(result):
        original = given_items[item.id]
        assert type(item) is type(original)
        assert kinds[item.id] == type(item).__name__.lower()
        if isinstance(item, Door):
            assert isinstance(original, Door)
            assert item.state == original.state
        if isinstance(item, Light):
            assert item == original


@given(cases())
def test_items_wholly_inside_are_returned_exactly_and_unchanged(
    case: tuple[GeometrySet, GridRect],
) -> None:
    geometry, area = case
    result = core.clip_geometry(geometry, area)
    out = {i.id: i for i in output_items(result)}
    change = {d.id: d.change for d in result.provenance.derived}
    for item in segments(geometry):
        if inside(item.a, area) and inside(item.b, area):
            assert out[item.id] == item
            assert change[item.id] == "unchanged"
    for lamp in geometry.lights:
        if inside(lamp.position, area):
            assert out[lamp.id] == lamp
        else:
            assert lamp.id not in out


@given(cases())
def test_a_cut_item_lies_on_the_original_and_points_the_same_way(
    case: tuple[GeometrySet, GridRect],
) -> None:
    geometry, area = case
    result = core.clip_geometry(geometry, area)
    given_items = {i.id: i for i in segments(geometry)}
    change = {d.id: d.change for d in result.provenance.derived}
    for item in segments(result.geometry):
        original = given_items[item.id]
        if change[item.id] == "unchanged":
            assert item == original
            continue
        assert change[item.id] == "cut"
        assert item != original
        # Rounding moves a cut end by at most half the output precision in each coordinate.
        for end in (item.a, item.b):
            assert distance_to_line(end, original) <= PRECISION
        along = (item.b.x - item.a.x) * (original.b.x - original.a.x) + (item.b.y - item.a.y) * (
            original.b.y - original.a.y
        )
        assert along > 0


@given(cases())
def test_an_item_with_a_point_well_inside_is_kept(case: tuple[GeometrySet, GridRect]) -> None:
    geometry, area = case
    result = core.clip_geometry(geometry, area)
    kept = {i.id for i in output_items(result)}
    for item in segments(geometry):
        middle = GridPoint(x=(item.a.x + item.b.x) / 2, y=(item.a.y + item.b.y) / 2)
        if strictly_inside(middle, area, margin=0.01):
            assert item.id in kept, item


@given(cases())
def test_an_item_wholly_beyond_one_edge_is_removed_as_outside(
    case: tuple[GeometrySet, GridRect],
) -> None:
    geometry, area = case
    result = core.clip_geometry(geometry, area)
    reasons = {r.id: r.reason for r in result.provenance.removed}
    left, top, right, bottom = edges(area)
    for item in segments(geometry):
        xs, ys = (item.a.x, item.b.x), (item.a.y, item.b.y)
        if max(xs) < left or min(xs) > right or max(ys) < top or min(ys) > bottom:
            assert reasons[item.id] == "outside_area"


@given(cases())
def test_clipping_twice_equals_clipping_once(case: tuple[GeometrySet, GridRect]) -> None:
    geometry, area = case
    once = core.clip_geometry(geometry, area)
    twice = core.clip_geometry(once.geometry, area)
    assert twice.geometry == once.geometry
    assert twice.provenance.removed == []


@given(st.data(), cases())
def test_any_permutation_of_the_input_gives_the_same_output(
    data: st.DataObject, case: tuple[GeometrySet, GridRect]
) -> None:
    geometry, area = case
    shuffled = GeometrySet(
        walls=data.draw(st.permutations(geometry.walls)),
        doors=data.draw(st.permutations(geometry.doors)),
        lights=data.draw(st.permutations(geometry.lights)),
    )
    assert core.clip_geometry(shuffled, area) == core.clip_geometry(geometry, area)
