"""assemble_uvtt: core.export.assemble_uvtt and tools.assemble_uvtt.run.

Written from the spec (FR-039 to FR-042, FR-052, FR-056, FR-059, FR-062 to FR-063, FR-065,
FR-067, SC-009, user story 3 scenarios 1, 2 and 4 to 7, the edge cases "Fractional cell size
at export", "Unconfirmed grid at export" and "Duplicate identifiers"), research.md R9 "How the
toolbox writes a document", data-model.md (``Grid``, ``Door``, ``Light``, "Coordinate
systems", "Rules by tool") and the catalogue entry.

How the document is read here, from research.md R9:

- ``format`` 0.3. ``pixels_per_grid`` is the whole number the cell size is within 0.01 pixel
  of; the cell size itself is never rounded to reach it: a cell size further away is refused.
- ``map_origin`` is the image's top-left corner in cells, ``(-ox / s, -oy / s)``
  (data-model.md "Coordinate systems"). ``map_size`` is the image's size in the format's
  cells, ``width / pixels_per_grid`` by ``height / pixels_per_grid``, so that the format's
  own reading of it, ``map_size * pixels_per_grid``, is the image's size exactly.
- Each wall is one two-point entry of ``line_of_sight``; each door one portal, ``closed`` from
  its state, ``position`` its midpoint, ``bounds`` its two ends, ``rotation`` the direction
  from ``a`` to ``b`` in radians, ``freestanding`` false; each light keeps its range and
  intensity, its colour written as ``ff`` and the six digits, with shadows. Positions are at
  6 decimals (research.md R10); range and intensity are written as supplied.
- ``environment`` is baked lighting with white ambient light; ``objects_line_of_sight`` is
  empty; ``lightmap_tracer`` records the grid's source, whether it was confirmed and its
  confidence.

Order of the refusals: a cell size that cannot be exported is refused first, confirmed or
not, because its remedy already ends in the user confirming the rounded grid; then an
unconfirmed grid; then geometry outside the map.
"""

import base64
import inspect
import json
import math
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from tests.unit.export.conftest import (
    CELL_PX,
    HEIGHT_PX,
    SAMPLE_MAPS_DIR,
    WIDTH_PX,
    door,
    encoded,
    files_in,
    light,
    load_request,
    make_grid,
    map_png,
    small_set,
    wall,
)
from toolbox.core import export as core
from toolbox.core.errors import (
    DuplicateId,
    GeometryOutOfBounds,
    GridNotExportable,
    GridUnconfirmed,
    ImageNotFound,
    ImageUnreadable,
    InternalError,
)
from toolbox.models import (
    AssembleUvttInput,
    AssembleUvttOutput,
    GeometrySet,
    Grid,
    GridPoint,
    ValidateUvttInput,
)
from toolbox.store import ids
from toolbox.store.documents import DocumentStore
from toolbox.store.images import ImageStore
from toolbox.tools import assemble_uvtt, validate_uvtt

type Schema = dict[str, Any]
SOURCES = ("given", "detected", "estimated")


def assemble(
    schema: Schema,
    geometry: GeometrySet | None = None,
    grid: Grid | None = None,
    image: bytes | None = None,
    **options: Any,
) -> core.AssembledDocument:
    return core.assemble_uvtt(
        map_png() if image is None else image,
        make_grid() if grid is None else grid,
        small_set() if geometry is None else geometry,
        schema,
        **options,
    )


def parsed(result: core.AssembledDocument) -> dict[str, Any]:
    return json.loads(result.data)


def pt(x: float, y: float) -> dict[str, float]:
    return {"x": x, "y": y}


# ------------------------------------------------------ the fields (research.md R9)


def test_the_document_has_exactly_the_fields_the_toolbox_writes(uvtt_schema: Schema) -> None:
    doc = parsed(assemble(uvtt_schema))
    assert set(doc) == {
        "format",
        "resolution",
        "line_of_sight",
        "objects_line_of_sight",
        "portals",
        "environment",
        "lights",
        "image",
        "lightmap_tracer",
    }
    assert doc["format"] == 0.3
    assert doc["objects_line_of_sight"] == []
    assert doc["environment"] == {"baked_lighting": True, "ambient_light": "ffffffff"}


def test_resolution_for_a_grid_at_the_image_corner(uvtt_schema: Schema) -> None:
    doc = parsed(assemble(uvtt_schema))
    assert doc["resolution"] == {
        "map_origin": pt(0, 0),
        "map_size": pt(WIDTH_PX / CELL_PX, HEIGHT_PX / CELL_PX),
        "pixels_per_grid": CELL_PX,
    }
    assert isinstance(doc["resolution"]["pixels_per_grid"], int)


@pytest.mark.parametrize(
    ("origin_px", "map_origin"),
    [((0, 0), (0, 0)), ((25, 10), (-0.5, -0.2)), ((60, 0), (-1.2, 0)), ((-15, 5), (0.3, -0.1))],
)
def test_map_origin_is_the_image_corner_in_cells(
    origin_px: tuple[float, float], map_origin: tuple[float, float], uvtt_schema: Schema
) -> None:
    # data-model.md Grid.origin_px and "Coordinate systems": (-ox / s, -oy / s).
    geometry = GeometrySet(lights=[light("l1", (map_origin[0] + 1, map_origin[1] + 1))])
    doc = parsed(assemble(uvtt_schema, geometry, make_grid(origin=origin_px)))
    assert doc["resolution"]["map_origin"] == pt(*map_origin)
    assert doc["resolution"]["map_size"] == pt(6, 4)


def test_walls_become_two_point_lines_in_order(uvtt_schema: Schema) -> None:
    doc = parsed(assemble(uvtt_schema))
    assert doc["line_of_sight"] == [[pt(1, 1), pt(5, 1)], [pt(5, 1), pt(5, 3)]]


def test_doors_become_portals(uvtt_schema: Schema) -> None:
    doc = parsed(assemble(uvtt_schema))
    assert doc["portals"] == [
        {
            "position": pt(1, 2),
            "bounds": [pt(1, 1.5), pt(1, 2.5)],
            "rotation": round(math.pi / 2, 6),
            "closed": True,
            "freestanding": False,
        },
        {
            "position": pt(2.5, 3),
            "bounds": [pt(2, 3), pt(3, 3)],
            "rotation": 0,
            "closed": False,
            "freestanding": False,
        },
    ]


@pytest.mark.parametrize(
    ("a", "b", "rotation"),
    [
        ((1, 1), (2, 1), 0.0),
        ((2, 1), (1, 1), math.pi),
        ((1, 1), (1, 2), math.pi / 2),
        ((1, 2), (1, 1), -math.pi / 2),
        ((1, 1), (2, 2), math.pi / 4),
    ],
)
def test_a_portal_rotation_is_the_direction_from_a_to_b(
    a: tuple[float, float], b: tuple[float, float], rotation: float, uvtt_schema: Schema
) -> None:
    doc = parsed(assemble(uvtt_schema, GeometrySet(doors=[door("d", a, b)])))
    assert doc["portals"][0]["rotation"] == round(rotation, 6)


def test_door_state_decides_closed_and_defaults_to_closed(uvtt_schema: Schema) -> None:
    # data-model.md Door.state.
    geometry = GeometrySet.model_validate(
        {
            "doors": [
                {"id": "d1", "a": pt(1, 1), "b": pt(2, 1)},
                {"id": "d2", "a": pt(1, 2), "b": pt(2, 2), "state": "open"},
                {"id": "d3", "a": pt(1, 3), "b": pt(2, 3), "state": "closed"},
            ]
        }
    )
    doc = parsed(assemble(uvtt_schema, geometry))
    assert [p["closed"] for p in doc["portals"]] == [True, False, True]


def test_lights_carry_range_colour_and_intensity(uvtt_schema: Schema) -> None:
    # data-model.md Light.range, Light.color, Light.intensity and their defaults.
    doc = parsed(assemble(uvtt_schema))
    assert doc["lights"] == [
        {"position": pt(3, 2), "range": 4, "intensity": 1, "color": "ffffffff", "shadows": True},
        {
            "position": pt(0.5, 0.5),
            "range": 2.5,
            "intensity": 0.5,
            "color": "ffffaa00",
            "shadows": True,
        },
    ]


def test_range_and_intensity_are_written_as_supplied(uvtt_schema: Schema) -> None:
    geometry = GeometrySet(lights=[light("l", (1, 1), range=1e-7, intensity=123.4567891)])
    (lamp,) = parsed(assemble(uvtt_schema, geometry))["lights"]
    assert (lamp["range"], lamp["intensity"]) == (1e-7, 123.4567891)


def test_positions_are_written_at_six_decimals(uvtt_schema: Schema) -> None:
    geometry = GeometrySet(walls=[wall("w", (1.123456789, 2.0000004), (3, -0.0))])
    doc = parsed(assemble(uvtt_schema, geometry))
    assert doc["line_of_sight"] == [[pt(1.123457, 2), pt(3, 0)]]
    assert b"-0.0" not in assemble(uvtt_schema, geometry).data


def test_the_toolbox_record_states_the_grid(uvtt_schema: Schema) -> None:
    doc = parsed(assemble(uvtt_schema, grid_confidence=0.81))
    assert doc["lightmap_tracer"] == {
        "grid": {"source": "given", "confirmed": True, "confidence": 0.81}
    }


# ----------------------------------------------------- the embedded image (FR-041)


@pytest.mark.parametrize("image_format", ["PNG", "JPEG", "WEBP"])
def test_the_image_is_embedded_byte_for_byte(image_format: str, uvtt_schema: Schema) -> None:
    image = map_png() if image_format == "PNG" else encoded(map_png(), image_format)
    doc = parsed(assemble(uvtt_schema, image=image))
    assert base64.b64decode(doc["image"], validate=True) == image


def test_the_sample_map_is_embedded_byte_for_byte(uvtt_schema: Schema) -> None:
    image = (SAMPLE_MAPS_DIR / "tavern_map_grid.png").read_bytes()
    result = assemble(uvtt_schema, GeometrySet(), make_grid(70), image=image)
    assert base64.b64decode(parsed(result)["image"]) == image
    assert result.map_size_cells == GridPoint(x=25, y=25)


# ------------------------------------------------- the result and the summary fields


def test_the_result_summarises_the_document(uvtt_schema: Schema) -> None:
    result = assemble(uvtt_schema, grid_confidence=0.5)
    output = result.output("doc-0123456789abcdef")
    assert output == AssembleUvttOutput(
        document_id="doc-0123456789abcdef",
        map_size_cells=GridPoint(x=6, y=4),
        pixels_per_grid=50,
        walls=2,
        doors=2,
        lights=2,
        grid_unconfirmed=False,
        grid_source="given",
        grid_confidence=0.5,
    )


@pytest.mark.parametrize("source", SOURCES)
@pytest.mark.parametrize("confidence", [None, 0.0, 0.37, 1.0])
def test_source_confirmation_and_confidence_pass_through_exactly(
    source: str, confidence: float | None, uvtt_schema: Schema
) -> None:
    # FR-052 and FR-063: in the result and inside the document.
    result = assemble(uvtt_schema, grid=make_grid(source=source), grid_confidence=confidence)
    assert (result.grid_source, result.grid_unconfirmed, result.grid_confidence) == (
        source,
        False,
        confidence,
    )
    assert parsed(result)["lightmap_tracer"]["grid"] == {
        "source": source,
        "confirmed": True,
        "confidence": confidence,
    }


# -------------------------------------------- the document validates (FR-042, SC-009)


@pytest.mark.parametrize("origin", [(0, 0), (25, 10), (-15, 49.5)])
def test_an_assembled_document_validates(origin: tuple[float, float], uvtt_schema: Schema) -> None:
    grid = make_grid(origin=origin)
    ox, oy = -origin[0] / CELL_PX, -origin[1] / CELL_PX
    geometry = GeometrySet(
        walls=[wall("w1", (ox, oy), (ox + 6, oy + 4))],
        doors=[door("d1", (ox + 6, oy), (ox + 5, oy))],
        lights=[light("l1", (ox, oy + 4))],
    )
    result = assemble(uvtt_schema, geometry, grid)
    report = core.validate_uvtt(result.data, uvtt_schema)
    assert report.problems == []
    assert report.valid is True
    assert report.grid_unconfirmed is False


def test_empty_geometry_gives_a_valid_document(uvtt_schema: Schema) -> None:
    result = assemble(uvtt_schema, GeometrySet())
    assert core.validate_uvtt(result.data, uvtt_schema).valid
    assert (result.walls, result.doors, result.lights) == (0, 0, 0)


def test_a_document_that_fails_validation_is_never_returned(uvtt_schema: Schema) -> None:
    # The document is checked against the schema it is handed before it is returned. A
    # schema the builder cannot satisfy shows that the check runs: the caller gets an error.
    stricter = json.loads(json.dumps(uvtt_schema))
    stricter["required"] = [*stricter["required"], "software"]
    with pytest.raises(InternalError) as caught:
        assemble(stricter)
    assert caught.value.code == "internal_error"


# -------------------------------- exactly the geometry supplied (FR-065, FR-067)


def test_every_item_supplied_appears_once_and_nothing_is_added(uvtt_schema: Schema) -> None:
    geometry = GeometrySet(
        walls=[wall(f"w{i}", (0.5 * i, 0), (0.5 * i, 4)) for i in range(13)],
        doors=[door(f"d{i}", (0, 0.5 * i), (1, 0.5 * i)) for i in range(9)],
        lights=[light(f"l{i}", (0.25 * i, 2)) for i in range(25)],
    )
    doc = parsed(assemble(uvtt_schema, geometry))
    assert doc["line_of_sight"] == [[pt(w.a.x, w.a.y), pt(w.b.x, w.b.y)] for w in geometry.walls]
    assert [p["bounds"] for p in doc["portals"]] == [
        [pt(d.a.x, d.a.y), pt(d.b.x, d.b.y)] for d in geometry.doors
    ]
    assert [lamp["position"] for lamp in doc["lights"]] == [
        pt(lamp.position.x, lamp.position.y) for lamp in geometry.lights
    ]
    assert doc["objects_line_of_sight"] == []


def test_walls_meeting_end_to_end_stay_separate(uvtt_schema: Schema) -> None:
    # Nothing is merged or joined at export: two walls stay two entries.
    geometry = GeometrySet(walls=[wall("w1", (1, 1), (2, 1)), wall("w2", (2, 1), (3, 1))])
    assert len(parsed(assemble(uvtt_schema, geometry))["line_of_sight"]) == 2


# ---------------------------------------------- cell size not whole pixels (FR-059)


@pytest.mark.parametrize("cell_size", [50.5, 50.02, 49.98, 50.0101, 49.9899, 70.25, 0.004])
def test_a_cell_size_more_than_a_hundredth_from_whole_is_refused(
    cell_size: float, uvtt_schema: Schema
) -> None:
    with pytest.raises(GridNotExportable) as caught:
        assemble(uvtt_schema, GeometrySet(), make_grid(cell_size))
    error = caught.value
    assert error.code == "grid_not_exportable"
    assert error.field == "grid.cell_size_px"
    assert f"{cell_size:g}" in error.message
    assert "round" in error.remedy.lower()
    assert "confirm" in error.remedy.lower()


@pytest.mark.parametrize(
    ("cell_size", "pixels_per_grid"), [(50.01, 50), (49.99, 50), (50.004, 50), (69.995, 70)]
)
def test_a_cell_size_within_a_hundredth_of_whole_is_exported(
    cell_size: float, pixels_per_grid: int, uvtt_schema: Schema
) -> None:
    result = assemble(uvtt_schema, GeometrySet(), make_grid(cell_size))
    assert result.pixels_per_grid == pixels_per_grid
    assert core.validate_uvtt(result.data, uvtt_schema).valid


def test_the_cell_size_is_never_rounded_in_the_coordinates(uvtt_schema: Schema) -> None:
    # Positions are the agent's, in cells of the supplied grid; the grid record is the
    # supplied grid, and the map origin uses the supplied cell size.
    grid = make_grid(50.004, origin=(10, 0))
    geometry = GeometrySet(lights=[light("l", (1.2345, 1))])
    doc = parsed(assemble(uvtt_schema, geometry, grid))
    assert doc["lights"][0]["position"] == pt(1.2345, 1)
    assert doc["resolution"]["map_origin"]["x"] == round(-10 / 50.004, 6)


def test_a_fractional_unconfirmed_grid_is_refused_for_its_cell_size(uvtt_schema: Schema) -> None:
    with pytest.raises(GridNotExportable):
        assemble(uvtt_schema, GeometrySet(), make_grid(50.5, confirmed=False))


# -------------------------------------------------------- unconfirmed grid (FR-056)


@pytest.mark.parametrize("source", SOURCES)
def test_an_unconfirmed_grid_is_refused_whatever_its_source(
    source: str, uvtt_schema: Schema
) -> None:
    grid = make_grid(origin=(12.5, 7), source=source, confirmed=False)
    with pytest.raises(GridUnconfirmed) as caught:
        assemble(uvtt_schema, grid=grid, grid_confidence=0.9)
    error = caught.value
    assert error.code == "grid_unconfirmed"
    assert error.field == "grid.confirmed"
    assert error.remedy == (
        "Ask the user to confirm the grid, showing its cell size, origin and source"
    )
    # The message shows what the user is to confirm.
    assert "50" in error.message
    assert "12.5" in error.message
    assert source in error.message
    body = error.body().model_dump_json()
    assert "allow_unconfirmed_grid" not in body
    assert "unconfirmed export" not in body.lower()


@pytest.mark.parametrize("source", SOURCES)
def test_an_explicit_request_exports_an_unconfirmed_grid_and_flags_it(
    source: str, uvtt_schema: Schema
) -> None:
    # FR-062, FR-063 and user story 3 scenario 7.
    grid = make_grid(source=source, confirmed=False)
    result = assemble(uvtt_schema, grid=grid, grid_confidence=0.42, allow_unconfirmed_grid=True)
    assert (result.grid_unconfirmed, result.grid_source, result.grid_confidence) == (
        True,
        source,
        0.42,
    )
    assert parsed(result)["lightmap_tracer"] == {
        "grid": {"source": source, "confirmed": False, "confidence": 0.42}
    }
    report = core.validate_uvtt(result.data, uvtt_schema)
    assert (report.valid, report.grid_unconfirmed) == (True, True)


def test_the_override_changes_nothing_for_a_confirmed_grid(uvtt_schema: Schema) -> None:
    plain = assemble(uvtt_schema)
    overridden = assemble(uvtt_schema, allow_unconfirmed_grid=True)
    assert plain == overridden
    assert overridden.grid_unconfirmed is False


# ------------------------------------------------------ geometry outside the map


@pytest.mark.parametrize(
    ("geometry", "named"),
    [
        (GeometrySet(walls=[wall("w9", (1, 1), (6.5, 1))]), "wall 'w9'"),
        (GeometrySet(walls=[wall("w9", (-0.01, 1), (2, 1))]), "wall 'w9'"),
        (GeometrySet(doors=[door("d9", (1, 4), (1, 4.2))]), "door 'd9'"),
        (GeometrySet(lights=[light("l9", (3, -2))]), "light 'l9'"),
    ],
)
def test_geometry_outside_the_map_is_refused(
    geometry: GeometrySet, named: str, uvtt_schema: Schema
) -> None:
    with pytest.raises(GeometryOutOfBounds) as caught:
        assemble(uvtt_schema, geometry)
    error = caught.value
    assert error.code == "geometry_out_of_bounds"
    assert error.field == "geometry"
    assert named in error.message
    assert "0 to 6" in (error.accepted or "")
    assert "0 to 4" in (error.accepted or "")


def test_every_item_outside_is_named(uvtt_schema: Schema) -> None:
    geometry = GeometrySet(
        walls=[wall("w1", (1, 1), (2, 1)), wall("w2", (1, 1), (9, 1))],
        lights=[light("l1", (7, 7))],
    )
    with pytest.raises(GeometryOutOfBounds) as caught:
        assemble(uvtt_schema, geometry)
    assert "wall 'w2'" in caught.value.message
    assert "light 'l1'" in caught.value.message
    assert "w1" not in caught.value.message


def test_the_map_edges_are_inside(uvtt_schema: Schema) -> None:
    geometry = GeometrySet(
        walls=[wall("w1", (0, 0), (6, 4)), wall("w2", (6, 0), (0, 4))],
        lights=[light("l1", (6, 4))],
    )
    assert core.validate_uvtt(assemble(uvtt_schema, geometry).data, uvtt_schema).valid


def test_a_wall_ending_on_the_far_edge_is_inside_after_rounding(uvtt_schema: Schema) -> None:
    # Found by test_every_assembled_document_validates (tests/property/
    # test_assemble_uvtt_properties.py), kept as an example. The grid starts one pixel down,
    # so the image spans y -1/6 to 33 1/6 cells. Written at 6 decimals, the map's far edge is
    # -0.166667 + 33.333333 = 33.166666, but the wall's end, rounded on its own, is 33.166667:
    # one millionth beyond. It was refused as geometry_out_of_bounds.
    grid = make_grid(6.0, origin=(0.0, 1.0), confirmed=False)
    geometry = GeometrySet(
        walls=[wall("w0", (0.0, -0.16666666666666666), (0.0, 33.16666666666667))]
    )
    result = assemble(uvtt_schema, geometry, grid, allow_unconfirmed_grid=True)
    doc = parsed(result)
    assert doc["line_of_sight"] == [[pt(0, -0.166667), pt(0, 33.166667)]]
    assert doc["resolution"]["map_origin"]["y"] + doc["resolution"]["map_size"]["y"] < 33.166667
    assert core.validate_uvtt(result.data, uvtt_schema).valid


def test_a_millionth_of_slack_is_all_there_is(uvtt_schema: Schema) -> None:
    # Two millionths beyond the far edge, as written, is outside.
    grid = make_grid(6.0, origin=(0.0, 1.0))
    geometry = GeometrySet(walls=[wall("w0", (0.0, 0.0), (0.0, 33.166668))])
    with pytest.raises(GeometryOutOfBounds):
        assemble(uvtt_schema, geometry, grid)


def test_the_map_moves_with_the_grid_origin(uvtt_schema: Schema) -> None:
    # Grid origin 60 pixels in: the image spans x -1.2 to 4.8 cells.
    grid = make_grid(origin=(60, 0))
    inside = GeometrySet(walls=[wall("w1", (-1.2, 0), (4.8, 4))])
    assert core.validate_uvtt(assemble(uvtt_schema, inside, grid).data, uvtt_schema).valid
    with pytest.raises(GeometryOutOfBounds):
        assemble(uvtt_schema, GeometrySet(walls=[wall("w1", (0, 0), (4.9, 1))]), grid)


# ------------------------------------------------------------- duplicate identifiers


def test_a_repeated_identifier_is_refused_as_duplicate_id() -> None:
    request = load_request("assemble_uvtt")
    request["geometry"]["lights"].append(
        {"id": request["geometry"]["walls"][0]["id"], "position": pt(1, 1), "range": 3}
    )
    with pytest.raises(ValidationError) as caught:
        AssembleUvttInput.model_validate(request)
    assert [e["type"] for e in caught.value.errors()] == ["duplicate_id"]


def test_core_refuses_a_repeated_identifier_it_is_handed(uvtt_schema: Schema) -> None:
    # A set built without validation still cannot reach a document.
    geometry = GeometrySet.model_construct(
        unit="grid", walls=[wall("x", (1, 1), (2, 1))], doors=[], lights=[light("x", (1, 1))]
    )
    with pytest.raises(DuplicateId) as caught:
        assemble(uvtt_schema, geometry)
    assert "'x'" in caught.value.message


# --------------------------------------------------------------- input validation


@pytest.mark.parametrize(
    "change",
    [
        {"grid_confidence": 1.5},
        {"grid_confidence": -0.1},
        {"allow_unconfirmed_grid": "sometimes"},
        {"image_id": "doc-0123456789abcdef"},
        {"geometry": {"unit": "px", "walls": [], "doors": [], "lights": []}},
        {"grid": None},
        {"pixels_per_grid": 70},
    ],
)
def test_invalid_input_is_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        AssembleUvttInput.model_validate({**load_request("assemble_uvtt"), **change})


def test_a_missing_grid_is_refused() -> None:
    # User story 3 scenario 5: no grid, no document.
    request = load_request("assemble_uvtt")
    del request["grid"]
    with pytest.raises(ValidationError):
        AssembleUvttInput.model_validate(request)


def test_defaults() -> None:
    request = AssembleUvttInput.model_validate(
        {k: v for k, v in load_request("assemble_uvtt").items() if k in ("image_id", "grid")}
        | {"geometry": {}}
    )
    assert request.grid_confidence is None
    assert request.allow_unconfirmed_grid is False


# ------------------------------------------------------------------- repeatability


def test_a_repeated_call_gives_identical_bytes(uvtt_schema: Schema) -> None:
    assert assemble(uvtt_schema, grid_confidence=0.3) == assemble(uvtt_schema, grid_confidence=0.3)


def test_core_reads_no_file() -> None:
    source = inspect.getsource(core)
    for forbidden in ("read_text", "read_bytes", "pathlib", "toolbox.store", "import os"):
        assert forbidden not in source


# ----------------------------------------------------------------------- the tool


def put_map(image_store: ImageStore) -> str:
    return image_store.put(map_png())


def request_for(image_id: str, **changes: Any) -> AssembleUvttInput:
    fields: dict[str, Any] = {"image_id": image_id, "grid": make_grid(), "geometry": small_set()}
    return AssembleUvttInput.model_validate(fields | changes)


def test_run_stores_the_document_and_returns_its_identifier(
    store_root: Path,
    image_store: ImageStore,
    document_store: DocumentStore,
    uvtt_schema: Schema,
) -> None:
    request = request_for(put_map(image_store), grid_confidence=0.6)
    result = assemble_uvtt.run(request, store_root)
    data = document_store.get(result.document_id)
    assert result.document_id == ids.document_id(data)
    expected = core.assemble_uvtt(
        map_png(), request.grid, request.geometry, uvtt_schema, grid_confidence=0.6
    )
    assert data == expected.data
    assert result == expected.output(result.document_id)


def test_run_output_passes_validate_uvtt(store_root: Path, image_store: ImageStore) -> None:
    # SC-009, through both tools as an agent would call them.
    result = assemble_uvtt.run(request_for(put_map(image_store)), store_root)
    report = validate_uvtt.run(ValidateUvttInput(document_id=result.document_id), store_root)
    assert report.valid is True
    assert report.grid_unconfirmed is False


def test_run_embeds_the_stored_image_unchanged(
    store_root: Path, image_store: ImageStore, document_store: DocumentStore
) -> None:
    image = encoded(map_png(), "JPEG")
    image_id = image_store.put(image)
    result = assemble_uvtt.run(request_for(image_id), store_root)
    doc = json.loads(document_store.get(result.document_id))
    assert base64.b64decode(doc["image"]) == image == image_store.get(image_id).data


def test_run_repeats_exactly_and_stores_one_document(
    store_root: Path, image_store: ImageStore
) -> None:
    request = request_for(put_map(image_store))
    first = assemble_uvtt.run(request, store_root)
    second = assemble_uvtt.run(request, store_root)
    assert first == second
    assert len(list((store_root / "documents").iterdir())) == 1


def test_run_leaves_the_image_unchanged(store_root: Path, image_store: ImageStore) -> None:
    image_id = put_map(image_store)
    assemble_uvtt.run(request_for(image_id), store_root)
    assert image_store.get(image_id).data == map_png()


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"grid": make_grid(confirmed=False)}, GridUnconfirmed),
        ({"grid": make_grid(50.5)}, GridNotExportable),
        ({"geometry": GeometrySet(walls=[wall("w", (0, 0), (7, 0))])}, GeometryOutOfBounds),
    ],
)
def test_run_stores_nothing_when_it_refuses(
    changes: dict[str, Any],
    error: type[Exception],
    store_root: Path,
    image_store: ImageStore,
) -> None:
    request = request_for(put_map(image_store), **changes)
    before = files_in(store_root)
    with pytest.raises(error):
        assemble_uvtt.run(request, store_root)
    assert files_in(store_root) == before


def test_run_never_stores_an_invalid_document(
    store_root: Path,
    image_store: ImageStore,
    uvtt_schema: Schema,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stricter = json.loads(json.dumps(uvtt_schema))
    stricter["required"] = [*stricter["required"], "software"]
    monkeypatch.setattr(assemble_uvtt, "uvtt_schema", lambda: stricter)
    request = request_for(put_map(image_store))
    before = files_in(store_root)
    with pytest.raises(InternalError):
        assemble_uvtt.run(request, store_root)
    assert files_in(store_root) == before
    assert not (store_root / "documents").exists()


def test_run_image_not_found(store_root: Path) -> None:
    with pytest.raises(ImageNotFound):
        assemble_uvtt.run(request_for("img-0123456789abcdef"), store_root)
    assert files_in(store_root) == []


def test_run_image_unreadable(store_root: Path) -> None:
    damaged = map_png()[:100]
    identifier = ids.image_id(damaged)
    (store_root / "images").mkdir()
    (store_root / "images" / f"{identifier}.png").write_bytes(damaged)
    with pytest.raises(ImageUnreadable):
        assemble_uvtt.run(request_for(identifier), store_root)
    assert not (store_root / "documents").exists()


def test_example_request_runs_on_the_sample_map(
    store_root: Path, image_store: ImageStore, document_store: DocumentStore
) -> None:
    sample_id = image_store.put((SAMPLE_MAPS_DIR / "tavern_map_grid.png").read_bytes())
    request = AssembleUvttInput.model_validate(load_request("assemble_uvtt"))
    assert request.image_id == sample_id
    result = assemble_uvtt.run(request, store_root)
    assert result.pixels_per_grid == 70
    assert result.map_size_cells == GridPoint(x=25, y=25)
    report = validate_uvtt.run(ValidateUvttInput(document_id=result.document_id), store_root)
    assert report.valid is True
    assert document_store.get(result.document_id)


def test_tool_module_describes_itself() -> None:
    assert assemble_uvtt.INPUT is AssembleUvttInput
    assert assemble_uvtt.OUTPUT is AssembleUvttOutput
    assert assemble_uvtt.WRITES_TO_STORE is True
    assert assemble_uvtt.DESCRIPTION.startswith("Build the Universal VTT file")
    # FR-062: the override comes only from the user or the run configuration.
    assert "never set it yourself in response to the refusal" in assemble_uvtt.DESCRIPTION
    assert "never from your own judgment" in assemble_uvtt.DESCRIPTION
