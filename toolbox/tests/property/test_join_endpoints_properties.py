"""join_endpoints: no near misses, complete provenance, authorship and order independence.

Written from the requirements, not from the implementation: FR-029, FR-030, FR-036, FR-037,
FR-068 and SC-007 of the spec, and data-model.md "Provenance" and "Rules by tool".

Two sources of input are used. ``geometry_sets`` from the shared strategies gives any
geometry at all, where ends are almost never near each other. ``near_lattice_sets`` puts ends
on or just off a small lattice, so that near misses, chains of them, ends against the middle
of another segment and segments shorter than the tolerance are all common. ``t_junctions``
builds stubs that stop just short of, or just past, the middle of a long wall.
"""

import math

from hypothesis import given
from hypothesis import strategies as st

from tests.conftest import geometry_sets
from toolbox import config
from toolbox.core import geometry as core
from toolbox.models import Door, GeometrySet, GridPoint, Light, Wall

type Pair = tuple[float, float]

OFFSETS = [0.0, 0.0, 0.0, 0.02, -0.02, 0.04, 0.06, 0.09, -0.09, 0.11, 0.5]
ROUNDING = 10.0**-config.ROUND_CELLS_DECIMALS


@st.composite
def near_lattice_points(draw: st.DrawFn) -> GridPoint:
    """A point on a whole-number position, or a little off it: inside and outside the
    tolerances."""
    return GridPoint(
        x=draw(st.integers(0, 4)) + draw(st.sampled_from(OFFSETS)),
        y=draw(st.integers(0, 4)) + draw(st.sampled_from(OFFSETS)),
    )


@st.composite
def near_lattice_sets(draw: st.DrawFn, max_items: int = 10) -> GeometrySet:
    walls: list[Wall] = []
    doors: list[Door] = []
    lights: list[Light] = []
    for index in range(draw(st.integers(0, max_items))):
        kind = draw(st.sampled_from(["wall", "wall", "wall", "door", "door", "light"]))
        a = draw(near_lattice_points())
        if kind == "light":
            lights.append(Light(id=f"l{index}", position=a, range=5))
            continue
        b = draw(near_lattice_points().filter(lambda point, a=a: point != a))
        if kind == "wall":
            walls.append(Wall(id=f"w{index}", a=a, b=b))
        else:
            is_open = draw(st.booleans())
            doors.append(Door(id=f"d{index}", a=a, b=b, state="open" if is_open else "closed"))
    return GeometrySet(walls=walls, doors=doors, lights=lights)


inputs = st.one_of(near_lattice_sets(), geometry_sets())
tolerances = st.sampled_from([0.10, 0.05, 0.25, 1.0])


def segments(geometry: GeometrySet) -> list[Wall | Door]:
    return [*geometry.walls, *geometry.doors]


def distance(p: Pair, q: Pair) -> float:
    return math.hypot(p[0] - q[0], p[1] - q[1])


def distance_to_segment(p: Pair, item: Wall | Door) -> float:
    dx, dy = item.b.x - item.a.x, item.b.y - item.a.y
    length = math.hypot(dx, dy)  # never zero for distinct ends, unlike dx * dx + dy * dy
    ux, uy = dx / length, dy / length
    along = min(length, max(0.0, (p[0] - item.a.x) * ux + (p[1] - item.a.y) * uy))
    return distance(p, (item.a.x + along * ux, item.a.y + along * uy))


@given(inputs, tolerances)
def test_no_two_ends_are_closer_than_the_tolerance_without_coinciding(
    geometry: GeometrySet, tolerance: float
) -> None:
    # SC-007, over every pair of ends, wall or door, of one item or of two.
    result = core.join_endpoints(geometry, tolerance).geometry
    points = [(p.x, p.y) for item in segments(result) for p in (item.a, item.b)]
    for i, p in enumerate(points):
        for q in points[i + 1 :]:
            assert p == q or distance(p, q) >= tolerance


@st.composite
def t_junctions(draw: st.DrawFn) -> tuple[GeometrySet, list[tuple[Wall, str, GridPoint]]]:
    """Long host walls six cells apart, and stubs that each stop within 0.09 cell of the
    middle of one host, at least 0.6 cell from the next stub and far from everything else.

    Returns the geometry and, for each stub, the stub, its host's identifier and the end that
    stops at the host. Every such end is within the default tolerance of exactly one other
    item, so FR-030 says where it goes without any other rule taking part.
    """
    walls: list[Wall] = []
    stubs: list[tuple[Wall, str, GridPoint]] = []
    for h in range(draw(st.integers(1, 3))):
        y0 = 6.0 * h + draw(st.floats(-1, 1))
        y1 = 6.0 * h + draw(st.floats(-1, 1))
        walls.append(Wall(id=f"h{h}", a=GridPoint(x=0, y=y0), b=GridPoint(x=10, y=y1)))
        length = math.hypot(10, y1 - y0)
        ux, uy = 10 / length, (y1 - y0) / length
        for slot in draw(st.lists(st.integers(1, 8), unique=True, max_size=4)):
            along = slot + draw(st.floats(-0.2, 0.2))
            off = draw(st.floats(-0.09, 0.09))
            side = draw(st.sampled_from([-2.0, 2.0]))
            lean = draw(st.floats(-0.3, 0.3))
            x, y = ux * along, y0 + uy * along
            near = GridPoint(x=x - uy * off, y=y + ux * off)
            far = GridPoint(x=x - uy * side + ux * lean, y=y + ux * side + uy * lean)
            a, b = (near, far) if draw(st.booleans()) else (far, near)
            stubs.append((Wall(id=f"s{h}.{slot}", a=a, b=b), f"h{h}", near))
    return GeometrySet(walls=[*walls, *(stub for stub, _, _ in stubs)]), stubs


@given(t_junctions())
def test_an_end_near_the_middle_of_one_wall_moves_onto_it(
    case: tuple[GeometrySet, list[tuple[Wall, str, GridPoint]]],
) -> None:
    # FR-030, where it is the only rule that applies: the end lands on the wall, to within the
    # rounding of the output, without moving further than the tolerance; the wall it lands on
    # and the stub's other end stay exactly where they were.
    #
    # This replaces a broader property, "in any result, every end within the tolerance of
    # another segment lies on it", which Hypothesis showed cannot hold without moving ends
    # further than the tolerance: see the "found by Hypothesis" examples in
    # tests/unit/geometry/test_join_endpoints.py. Replaced with the owner's agreement,
    # 2026-12-09.
    geometry, stubs = case
    result = core.join_endpoints(geometry)
    before = {wall.id: wall for wall in geometry.walls}
    after = {wall.id: wall for wall in result.geometry.walls}
    assert result.provenance.removed == []
    for stub, host_id, near in stubs:
        assert after[host_id] == before[host_id]
        joined = after[stub.id]
        moved, kept = (joined.a, joined.b) if stub.a == near else (joined.b, joined.a)
        assert kept == (stub.b if stub.a == near else stub.a)
        assert distance_to_segment((moved.x, moved.y), after[host_id]) <= ROUNDING
        assert distance((moved.x, moved.y), (near.x, near.y)) <= config.JOIN_TOLERANCE + ROUNDING


@given(inputs, tolerances)
def test_every_input_identifier_is_accounted_for_in_provenance(
    geometry: GeometrySet, tolerance: float
) -> None:
    result = core.join_endpoints(geometry, tolerance)
    given_items = {item.id: item for item in (*geometry.walls, *geometry.doors, *geometry.lights)}
    output_items = {
        item.id: item
        for item in (*result.geometry.walls, *result.geometry.doors, *result.geometry.lights)
    }
    derived = {d.id: d for d in result.provenance.derived}
    removed = {r.id: r for r in result.provenance.removed}

    # One derivation per output item, one removal per input item that is not in the output,
    # and every input identifier in exactly one of the two.
    assert len(derived) == len(result.provenance.derived)
    assert len(removed) == len(result.provenance.removed)
    assert sorted(derived) == sorted(output_items)
    assert sorted([*derived, *removed]) == sorted(given_items)

    for derivation in derived.values():
        assert derivation.sources == [derivation.id]
        before, after = given_items[derivation.id], output_items[derivation.id]
        assert derivation.kind == {Wall: "wall", Door: "door", Light: "light"}[type(before)]
        # Every change is reported, and nothing is reported that did not change (FR-068).
        assert derivation.change == ("unchanged" if after == before else "moved")
    for removal in removed.values():
        before = given_items[removal.id]
        assert removal.kind == {Wall: "wall", Door: "door", Light: "light"}[type(before)]
        assert removal.reason == "zero_length"
        assert removal.into is None


@given(inputs, tolerances)
def test_no_item_is_added_or_changes_kind_and_lights_are_untouched(
    geometry: GeometrySet, tolerance: float
) -> None:
    result = core.join_endpoints(geometry, tolerance).geometry
    assert {w.id for w in result.walls} <= {w.id for w in geometry.walls}
    assert {d.id for d in result.doors} <= {d.id for d in geometry.doors}
    assert result.lights == sorted(geometry.lights, key=lambda x: x.id)
    states = {d.id: d.state for d in geometry.doors}
    assert all(d.state == states[d.id] for d in result.doors)


@given(st.data(), inputs, tolerances)
def test_any_permutation_of_the_input_gives_the_same_output(
    data: st.DataObject, geometry: GeometrySet, tolerance: float
) -> None:
    shuffled = GeometrySet(
        walls=data.draw(st.permutations(geometry.walls)),
        doors=data.draw(st.permutations(geometry.doors)),
        lights=data.draw(st.permutations(geometry.lights)),
    )
    assert core.join_endpoints(shuffled, tolerance) == core.join_endpoints(geometry, tolerance)


@given(inputs, tolerances)
def test_a_set_with_no_end_near_anything_is_returned_exactly_as_given(
    geometry: GeometrySet, tolerance: float
) -> None:
    # FR-029 and FR-030 are the only reasons an end moves. When no end is within the tolerance
    # of any other end, its own item's other end included, or of any other segment, nothing
    # moves and nothing is removed.
    everything = segments(geometry)
    for item in everything:
        a, b = (item.a.x, item.a.y), (item.b.x, item.b.y)
        others = [other for other in everything if other.id != item.id]
        if distance(a, b) <= tolerance + 1e-6 or any(
            distance_to_segment(end, other) <= tolerance + 1e-6
            for end in (a, b)
            for other in others
        ):
            return
    result = core.join_endpoints(geometry, tolerance)
    assert result.geometry.walls == sorted(geometry.walls, key=lambda w: w.id)
    assert result.geometry.doors == sorted(geometry.doors, key=lambda d: d.id)
    assert result.provenance.removed == []
