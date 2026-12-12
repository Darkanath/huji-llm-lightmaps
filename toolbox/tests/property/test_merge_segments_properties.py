"""merge_segments: idempotence, order independence, provenance and authorship, for any input.

Written from the requirements, not from the implementation: FR-028, FR-036, FR-037 and FR-068
of the spec, and data-model.md "Provenance", "Identifier rules" and "Rules by tool".

Two sources of input are used. ``geometry_sets`` from the shared strategies gives any
geometry at all, where walls almost never line up. ``near_lattice_sets`` puts ends on or just
off a small lattice, so that overlapping, touching, nearly touching and nearly collinear
walls are common.
"""

from hypothesis import given
from hypothesis import strategies as st

from tests.conftest import geometry_sets
from toolbox.core import geometry as core
from toolbox.models import Door, GeometrySet, GridPoint, Light, MergeSegmentsOutput, Wall

OFFSETS = [0.0, 0.0, 0.0, 0.02, -0.02, 0.04, 0.06, 0.09, -0.09, 0.11, 0.5]


@st.composite
def near_lattice(draw: st.DrawFn) -> float:
    """A coordinate on a whole number, or a little off it: inside and outside the tolerances."""
    return draw(st.integers(0, 4)) + draw(st.sampled_from(OFFSETS))


@st.composite
def near_lattice_points(draw: st.DrawFn) -> GridPoint:
    return GridPoint(x=draw(near_lattice()), y=draw(near_lattice()))


@st.composite
def near_lattice_sets(draw: st.DrawFn, max_items: int = 10) -> GeometrySet:
    walls: list[Wall] = []
    doors: list[Door] = []
    lights: list[Light] = []
    count = draw(st.integers(0, max_items))
    for index in range(count):
        kind = draw(st.sampled_from(["wall", "wall", "wall", "wall", "door", "light"]))
        a = draw(near_lattice_points())
        if kind == "light":
            lights.append(Light(id=f"l{index}", position=a, range=5))
            continue
        b = draw(near_lattice_points().filter(lambda point, a=a: point != a))
        if kind == "wall":
            walls.append(Wall(id=f"w{index}", a=a, b=b))
        else:
            doors.append(Door(id=f"d{index}", a=a, b=b))
    return GeometrySet(
        walls=draw(st.permutations(walls)),
        doors=draw(st.permutations(doors)),
        lights=draw(st.permutations(lights)),
    )


inputs = st.one_of(near_lattice_sets(), geometry_sets())
gaps = st.sampled_from([0.10, 0.05, 0.3, 1.0])
offsets = st.sampled_from([0.05, 0.01, 0.1, 0.5])
angles = st.sampled_from([2.0, 0.5, 5.0, 15.0])


def merge(geometry: GeometrySet, gap: float, offset: float, angle: float) -> MergeSegmentsOutput:
    return core.merge_segments(
        geometry, gap_tolerance=gap, offset_tolerance=offset, angle_tolerance_deg=angle
    )


@given(inputs, gaps, offsets, angles)
def test_merging_twice_equals_merging_once(
    geometry: GeometrySet, gap: float, offset: float, angle: float
) -> None:
    once = merge(geometry, gap, offset, angle)
    twice = merge(once.geometry, gap, offset, angle)
    assert twice.geometry == once.geometry
    assert all(d.change == "unchanged" for d in twice.provenance.derived)
    assert twice.provenance.removed == []


@given(st.data(), inputs, gaps, offsets, angles)
def test_any_permutation_of_the_input_gives_the_same_output(
    data: st.DataObject, geometry: GeometrySet, gap: float, offset: float, angle: float
) -> None:
    shuffled = GeometrySet(
        walls=data.draw(st.permutations(geometry.walls)),
        doors=data.draw(st.permutations(geometry.doors)),
        lights=data.draw(st.permutations(geometry.lights)),
    )
    assert merge(shuffled, gap, offset, angle) == merge(geometry, gap, offset, angle)


@given(inputs, gaps, offsets, angles)
def test_every_input_identifier_is_accounted_for_in_provenance(
    geometry: GeometrySet, gap: float, offset: float, angle: float
) -> None:
    result = merge(geometry, gap, offset, angle)
    kind_of = {
        **{w.id: "wall" for w in geometry.walls},
        **{d.id: "door" for d in geometry.doors},
        **{x.id: "light" for x in geometry.lights},
    }
    output_ids = [
        item.id
        for item in (*result.geometry.walls, *result.geometry.doors, *result.geometry.lights)
    ]
    derived = {d.id: d for d in result.provenance.derived}
    removed = {r.id: r for r in result.provenance.removed}

    # One derivation per output item, one removal per input item that is not in the output.
    assert sorted(derived) == sorted(output_ids)
    assert len(derived) == len(result.provenance.derived)
    assert len(removed) == len(result.provenance.removed)
    assert sorted(removed) == sorted(set(kind_of) - set(output_ids))

    # Every input identifier is the source of exactly one output item, and nothing else is.
    sources = [source for d in result.provenance.derived for source in d.sources]
    assert sorted(sources) == sorted(kind_of)

    for derivation in derived.values():
        assert derivation.kind == kind_of[derivation.id]
        assert derivation.id in derivation.sources
        # Kinds never mix (FR-036), and the smallest source identifier survives.
        assert all(kind_of[source] == derivation.kind for source in derivation.sources)
        assert derivation.id == min(derivation.sources)
        assert derivation.change == ("merged" if len(derivation.sources) > 1 else "unchanged")
        if derivation.kind != "wall":
            assert derivation.sources == [derivation.id]
    for removal in removed.values():
        assert removal.kind == "wall"
        assert removal.reason == "merged_into"
        assert removal.into is not None
        assert removal.id in derived[removal.into].sources


@given(inputs, gaps, offsets, angles)
def test_no_item_is_added_and_doors_and_lights_are_untouched(
    geometry: GeometrySet, gap: float, offset: float, angle: float
) -> None:
    result = merge(geometry, gap, offset, angle).geometry
    by_id = {w.id: w for w in geometry.walls}
    # FR-068: every output wall carries the identifier of an input wall.
    assert {w.id for w in result.walls} <= set(by_id)
    # FR-036: a door is never merged into a wall, and nothing happens to doors or lights.
    assert result.doors == sorted(geometry.doors, key=lambda d: d.id)
    assert result.lights == sorted(geometry.lights, key=lambda x: x.id)
    # A wall no other was merged into is exactly the wall given, and every end of every
    # output wall is an end the caller supplied.
    supplied = {(p.x, p.y) for w in geometry.walls for p in (w.a, w.b)}
    for wall in result.walls:
        assert {(wall.a.x, wall.a.y), (wall.b.x, wall.b.y)} <= supplied


@given(inputs, gaps, offsets, angles)
def test_unmerged_walls_are_returned_exactly_as_given(
    geometry: GeometrySet, gap: float, offset: float, angle: float
) -> None:
    result = merge(geometry, gap, offset, angle)
    by_id = {w.id: w for w in geometry.walls}
    unchanged = {d.id for d in result.provenance.derived if d.change == "unchanged"}
    for wall in result.geometry.walls:
        if wall.id in unchanged:
            assert wall == by_id[wall.id]
