"""combine_areas: provenance, authorship and stability, for any input.

Written from the requirements, not from the implementation: FR-033 to FR-037 and FR-068 of
the spec, and data-model.md "Provenance", "Identifier rules" and "Rules by tool" (the result
does not depend on the order of ``areas``; identifiers are unique across all areas).

Two sources of input are used. ``wide_areas`` gives any geometry over a wide range, where
items rarely meet. ``crowded_areas`` puts every coordinate on a few values a twentieth of a
cell apart inside a small square, so that items of different areas coincide, nearly coincide,
overlap and continue each other all the time.
"""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tests.conftest import geometry_sets
from toolbox.core import geometry as core
from toolbox.core.errors import DuplicateId
from toolbox.models import (
    AreaGeometry,
    CombineAreasOutput,
    Door,
    GeometrySet,
    GridRect,
    Light,
    Wall,
)

type Item = Wall | Door | Light

MAP = GridRect(x=0, y=0, width=4, height=4)
"""Every area is given this rectangle: combining goes by the geometry, and the areas of a
request may overlap in any way, including entirely."""

crowded = st.sampled_from([0.0, 0.05, 0.1, 0.5, 1.0, 1.05, 1.5, 2.0, 2.05, 2.95, 3.0, 3.5, 4.0])
tolerances = st.sampled_from([0.01, 0.05, 0.1, 0.25, 1.0])


def items_of(geometry: GeometrySet) -> list[Item]:
    return [*geometry.walls, *geometry.doors, *geometry.lights]


def renamed(geometry: GeometrySet, prefix: str) -> GeometrySet:
    """The geometry with ``prefix`` in front of every identifier."""
    return GeometrySet(
        walls=[w.model_copy(update={"id": prefix + w.id}) for w in geometry.walls],
        doors=[d.model_copy(update={"id": prefix + d.id}) for d in geometry.doors],
        lights=[lamp.model_copy(update={"id": prefix + lamp.id}) for lamp in geometry.lights],
    )


@st.composite
def area_lists(
    draw: st.DrawFn, sets: st.SearchStrategy[GeometrySet], max_areas: int = 4
) -> list[AreaGeometry]:
    """Areas whose identifiers are unique across all of them: each area's are prefixed with
    a name of its own, as the catalogue advises. The names are drawn, so the smallest
    identifier can be in any area."""
    names = draw(
        st.lists(st.sampled_from(["a", "b", "c", "d", "e"]), max_size=max_areas, unique=True)
    )
    return [AreaGeometry(area=MAP, geometry=renamed(draw(sets), f"{name}:")) for name in names]


wide_areas = area_lists(geometry_sets(max_items=6))
crowded_areas = area_lists(geometry_sets(max_items=6, values=crowded))
any_areas = st.one_of(crowded_areas, wide_areas)


def given_items(areas: list[AreaGeometry]) -> dict[str, Item]:
    return {item.id: item for held in areas for item in items_of(held.geometry)}


def kind_of(item: Item) -> str:
    return type(item).__name__.lower()


def output_items(result: CombineAreasOutput) -> list[Item]:
    return items_of(result.geometry)


@given(any_areas, tolerances)
def test_every_input_identifier_is_in_the_output_or_removed_and_never_both(
    areas: list[AreaGeometry], tolerance: float
) -> None:
    result = core.combine_areas(areas, tolerance=tolerance)
    output = [item.id for item in output_items(result)]
    removed = [entry.id for entry in result.provenance.removed]
    assert sorted(output + removed) == sorted(given_items(areas))
    assert sorted(entry.id for entry in result.provenance.derived) == sorted(output)


@given(any_areas, tolerances)
def test_every_output_item_is_an_input_item_of_the_same_kind(
    areas: list[AreaGeometry], tolerance: float
) -> None:
    # FR-036, FR-068: nothing is added, and no item changes kind.
    result = core.combine_areas(areas, tolerance=tolerance)
    originals = given_items(areas)
    for item in output_items(result):
        original = originals[item.id]
        assert type(item) is type(original)
        if isinstance(item, Door):
            assert isinstance(original, Door)
            assert item.state == original.state
        if isinstance(item, Light):
            assert item == original


@given(any_areas, tolerances)
def test_provenance_names_sources_and_survivors_of_the_same_kind(
    areas: list[AreaGeometry], tolerance: float
) -> None:
    # FR-037, and "the smallest identifier survives".
    result = core.combine_areas(areas, tolerance=tolerance)
    originals = given_items(areas)
    derived = {entry.id: entry for entry in result.provenance.derived}
    removed = {entry.id: entry for entry in result.provenance.removed}
    assert len(derived) == len(result.provenance.derived)
    assert len(removed) == len(result.provenance.removed)
    for entry in derived.values():
        assert entry.kind == kind_of(originals[entry.id])
        assert entry.id == min(entry.sources)
        assert len(set(entry.sources)) == len(entry.sources)
        assert all(kind_of(originals[source]) == entry.kind for source in entry.sources)
        if len(entry.sources) > 1:
            assert entry.change == "merged"
        else:
            assert entry.change in ("unchanged", "moved")
        for source in entry.sources:
            if source != entry.id:
                assert removed[source].reason == "merged_into"
    for entry in removed.values():
        assert entry.kind == kind_of(originals[entry.id])
        assert entry.reason in ("duplicate", "merged_into", "zero_length")
        if entry.reason == "zero_length":
            assert entry.into is None
            continue
        assert entry.into is not None
        assert entry.into < entry.id
        assert kind_of(originals[entry.into]) == entry.kind
        # The survivor is in the output, unless it was itself left with no length.
        assert entry.into in derived or removed[entry.into].reason == "zero_length"
    for entry in removed.values():
        if entry.reason == "merged_into" and entry.into in derived:
            assert entry.id in derived[entry.into].sources


@given(any_areas, tolerances)
def test_an_item_that_is_reported_unchanged_is_returned_exactly_as_given(
    areas: list[AreaGeometry], tolerance: float
) -> None:
    result = core.combine_areas(areas, tolerance=tolerance)
    originals = given_items(areas)
    change = {entry.id: entry.change for entry in result.provenance.derived}
    for item in output_items(result):
        if change[item.id] == "unchanged":
            assert item == originals[item.id]


@given(st.data(), any_areas, tolerances)
def test_any_permutation_of_areas_and_items_gives_the_same_output(
    data: st.DataObject, areas: list[AreaGeometry], tolerance: float
) -> None:
    shuffled = [
        AreaGeometry(
            area=held.area,
            geometry=GeometrySet(
                walls=data.draw(st.permutations(held.geometry.walls)),
                doors=data.draw(st.permutations(held.geometry.doors)),
                lights=data.draw(st.permutations(held.geometry.lights)),
            ),
        )
        for held in data.draw(st.permutations(areas))
    ]
    assert core.combine_areas(shuffled, tolerance=tolerance) == core.combine_areas(
        areas, tolerance=tolerance
    )


@given(any_areas, tolerances)
def test_a_repeated_call_gives_identical_output(
    areas: list[AreaGeometry], tolerance: float
) -> None:
    first = core.combine_areas(areas, tolerance=tolerance)
    assert (
        first.model_dump_json() == core.combine_areas(areas, tolerance=tolerance).model_dump_json()
    )


@given(any_areas, tolerances)
def test_output_lists_are_ordered_by_identifier(
    areas: list[AreaGeometry], tolerance: float
) -> None:
    result = core.combine_areas(areas, tolerance=tolerance)
    geometry, provenance = result.geometry, result.provenance
    for listed in (geometry.walls, geometry.doors, geometry.lights):
        assert [item.id for item in listed] == sorted(item.id for item in listed)
    assert [entry.id for entry in provenance.derived] == sorted(e.id for e in provenance.derived)
    assert [entry.id for entry in provenance.removed] == sorted(e.id for e in provenance.removed)


@given(
    st.one_of(geometry_sets(max_items=8, values=crowded), geometry_sets(max_items=8)),
    st.integers(2, 4),
    tolerances,
)
def test_an_area_seen_again_in_full_adds_nothing(
    geometry: GeometrySet, copies: int, tolerance: float
) -> None:
    # FR-035: every item of the later copies is present in the first, so each is kept once,
    # under the identifier of the first copy, the smallest.
    once = core.combine_areas(
        [AreaGeometry(area=MAP, geometry=renamed(geometry, "0:"))], tolerance=tolerance
    )
    several = core.combine_areas(
        [
            AreaGeometry(area=MAP, geometry=renamed(geometry, f"{index}:"))
            for index in range(copies)
        ],
        tolerance=tolerance,
    )
    assert several.geometry == once.geometry
    assert several.provenance.derived == once.provenance.derived
    extra = [entry for entry in several.provenance.removed if not entry.id.startswith("0:")]
    assert len(extra) == (copies - 1) * len(items_of(geometry))
    assert all(entry.reason == "duplicate" for entry in extra)


@given(any_areas, tolerances)
def test_lights_are_never_moved_and_never_merged(
    areas: list[AreaGeometry], tolerance: float
) -> None:
    result = core.combine_areas(areas, tolerance=tolerance)
    for entry in result.provenance.derived:
        if entry.kind == "light":
            assert entry.sources == [entry.id]
            assert entry.change == "unchanged"
    for entry in result.provenance.removed:
        if entry.kind == "light":
            assert entry.reason == "duplicate"


@given(st.data(), any_areas.filter(lambda areas: len(areas) >= 2 and len(given_items(areas)) >= 1))
def test_an_identifier_repeated_across_areas_is_refused(
    data: st.DataObject, areas: list[AreaGeometry]
) -> None:
    holder = data.draw(
        st.sampled_from([i for i, held in enumerate(areas) if items_of(held.geometry)])
    )
    repeated = data.draw(st.sampled_from(items_of(areas[holder].geometry)))
    other = data.draw(st.sampled_from([i for i in range(len(areas)) if i != holder]))
    held = areas[other].geometry
    if isinstance(repeated, Wall):
        again = held.model_copy(update={"walls": [*held.walls, repeated]})
    elif isinstance(repeated, Door):
        again = held.model_copy(update={"doors": [*held.doors, repeated]})
    else:
        again = held.model_copy(update={"lights": [*held.lights, repeated]})
    clashing = list(areas)
    clashing[other] = AreaGeometry(area=MAP, geometry=again)
    with pytest.raises(DuplicateId) as error:
        core.combine_areas(clashing)
    assert error.value.body().code == "duplicate_id"
    assert repeated.id in error.value.message
