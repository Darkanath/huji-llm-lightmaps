"""validate_uvtt: core.export.validate_uvtt and tools.validate_uvtt.run.

Written from the spec (FR-043 to FR-045, FR-064, SC-010, user story 3 scenarios 2 and 3, the
edge case "Document that is not a Universal VTT document at all"), data-model.md ("Results and
errors", "Rules by tool", the two export checks stated in pixels), research.md R9 and the
catalogue entry.

Core takes the document's bytes and the Universal VTT schema as a parsed value; it reads no
file. Problems are listed in order of path, then code, then message.

Problem codes, stable and machine-readable:

- ``document.not_json``: the bytes are not a JSON text (one problem, path "").
- ``document.not_uvtt``: JSON, but not an object holding any Universal VTT field (one problem,
  path "").
- ``schema.<keyword>``: the schema keyword that failed, e.g. ``schema.required``. For a
  missing member the path names the member itself.
- ``image.unreadable``: the embedded image does not decode as PNG, JPEG or WebP.
- ``resolution.map_size_mismatch``: ``map_size * pixels_per_grid`` is more than one pixel from
  the image's size, on that axis.
- ``geometry.outside_map``: a point lies outside ``[map_origin, map_origin + map_size]``.
- ``lightmap_tracer.invalid``: the toolbox's own record is not in the shape it writes.

A check that depends on a part the schema rejected is not run, so a damaged part is reported
once by the schema and not again by the checks that would read it.
"""

import inspect
import json
import re
from pathlib import Path
from typing import Any, Final

import pytest

from tests.unit.export.conftest import (
    SAMPLE_MAPS_DIR,
    b64,
    blank_png,
    changed,
    document,
    encoded,
    files_in,
    load_request,
    map_png,
    pt,
    removed,
    to_bytes,
)
from toolbox.core import export as core
from toolbox.core.errors import DocumentNotFound
from toolbox.models import Problem, ValidateUvttInput, ValidateUvttOutput
from toolbox.store.documents import DocumentStore
from toolbox.tools import validate_uvtt

type Schema = dict[str, Any]

VALID_SAMPLES = (
    "tavern_map_grid",
    "tavern_map_grid_no_light",
    "tavern_map_no_grid",
    "tavern_map_no_grid_no_light",
    "castle_map",
)


def check(doc: object, schema: Schema) -> ValidateUvttOutput:
    data = doc if isinstance(doc, bytes) else to_bytes(doc)
    return core.validate_uvtt(data, schema)


def found(result: ValidateUvttOutput) -> list[tuple[str, str]]:
    return [(p.path, p.code) for p in result.problems]


# ------------------------------------------------------------------- valid documents


def test_a_well_formed_document_is_valid(uvtt_schema: Schema) -> None:
    result = check(document(), uvtt_schema)
    assert result == ValidateUvttOutput(valid=True, problems=[], grid_unconfirmed=None)


@pytest.mark.parametrize("name", VALID_SAMPLES)
def test_a_dungeondraft_export_is_valid(name: str, uvtt_schema: Schema) -> None:
    # Files made by other software carry no lightmap_tracer record (FR-064).
    data = (SAMPLE_MAPS_DIR / f"{name}.dd2vtt").read_bytes()
    assert check(data, uvtt_schema) == ValidateUvttOutput(
        valid=True, problems=[], grid_unconfirmed=None
    )


def test_walls_past_the_edge_of_a_real_export_are_each_reported(uvtt_schema: Schema) -> None:
    # The mine's Dungeondraft export has rock walls drawn slightly past the map's left edge.
    data = (SAMPLE_MAPS_DIR / "mine_map.dd2vtt").read_bytes()
    result = check(data, uvtt_schema)
    assert not result.valid
    assert result.problems
    assert {p.code for p in result.problems} == {"geometry.outside_map"}
    assert all(p.path.startswith("/line_of_sight/") for p in result.problems)


@pytest.mark.parametrize("image_format", ["JPEG", "WEBP"])
def test_jpeg_and_webp_images_are_accepted(image_format: str, uvtt_schema: Schema) -> None:
    assert check(document(encoded(map_png(), image_format)), uvtt_schema).valid


def test_optional_parts_may_be_absent(uvtt_schema: Schema) -> None:
    # Dungeon Alchemist omits objects_line_of_sight (research.md R9).
    doc = removed(removed(document(), "/objects_line_of_sight"), "/environment")
    assert check(doc, uvtt_schema).valid


def test_fields_added_by_other_exporters_are_allowed(uvtt_schema: Schema) -> None:
    doc = document()
    doc["software"] = "Arkenforge"
    doc["resolution"]["extra"] = 1
    assert check(doc, uvtt_schema).valid


def test_empty_geometry_is_valid(uvtt_schema: Schema) -> None:
    doc = document()
    doc["line_of_sight"], doc["portals"], doc["lights"] = [], [], []
    assert check(doc, uvtt_schema).valid


# ---------------------------------------------- documents damaged in one known way (SC-010)

REMOVE: Final = object()
"""Marks a damage that removes the member instead of changing it."""

DAMAGED: list[tuple[str, Any, str, str]] = [
    # (where, the new value or REMOVE, expected path, expected code)
    ("/format", REMOVE, "/format", "schema.required"),
    ("/resolution", REMOVE, "/resolution", "schema.required"),
    ("/line_of_sight", REMOVE, "/line_of_sight", "schema.required"),
    ("/portals", REMOVE, "/portals", "schema.required"),
    ("/lights", REMOVE, "/lights", "schema.required"),
    ("/image", REMOVE, "/image", "schema.required"),
    ("/resolution/pixels_per_grid", REMOVE, "/resolution/pixels_per_grid", "schema.required"),
    ("/resolution/map_size/y", REMOVE, "/resolution/map_size/y", "schema.required"),
    ("/line_of_sight/0/1/y", REMOVE, "/line_of_sight/0/1/y", "schema.required"),
    ("/portals/0/rotation", REMOVE, "/portals/0/rotation", "schema.required"),
    ("/lights/0/shadows", REMOVE, "/lights/0/shadows", "schema.required"),
    ("/format", "0.3", "/format", "schema.type"),
    ("/format", True, "/format", "schema.type"),
    ("/format", 0, "/format", "schema.exclusiveMinimum"),
    ("/resolution/pixels_per_grid", 50.5, "/resolution/pixels_per_grid", "schema.type"),
    ("/resolution/pixels_per_grid", 0, "/resolution/pixels_per_grid", "schema.minimum"),
    ("/resolution/map_size/x", 0, "/resolution/map_size/x", "schema.exclusiveMinimum"),
    ("/resolution/map_origin", "0,0", "/resolution/map_origin", "schema.type"),
    ("/line_of_sight", {}, "/line_of_sight", "schema.type"),
    ("/line_of_sight/0", [pt(1, 1)], "/line_of_sight/0", "schema.minItems"),
    ("/line_of_sight/1/2/x", "1", "/line_of_sight/1/2/x", "schema.type"),
    ("/objects_line_of_sight", [[pt(1, 1)]], "/objects_line_of_sight/0", "schema.minItems"),
    (
        "/portals/0/bounds",
        [pt(1, 1), pt(1, 2), pt(1, 3)],
        "/portals/0/bounds",
        "schema.maxItems",
    ),
    ("/portals/0/closed", "yes", "/portals/0/closed", "schema.type"),
    ("/portals/0/freestanding", None, "/portals/0/freestanding", "schema.type"),
    ("/lights/0/range", 0, "/lights/0/range", "schema.exclusiveMinimum"),
    ("/lights/0/intensity", -1, "/lights/0/intensity", "schema.minimum"),
    ("/lights/0/color", "red", "/lights/0/color", "schema.pattern"),
    ("/environment/ambient_light", "#fff", "/environment/ambient_light", "schema.pattern"),
    ("/environment/baked_lighting", 1, "/environment/baked_lighting", "schema.type"),
    ("/image", "not base64!", "/image", "schema.pattern"),
    # FR-045: checks beyond the structure.
    ("/image", b64(b"plain text, not an image"), "/image", "image.unreadable"),
    ("/image", b64(map_png()[:200]), "/image", "image.unreadable"),
    ("/image", b64(encoded(map_png(), "GIF")), "/image", "image.unreadable"),
    ("/image", "QUJD", "/image", "image.unreadable"),
    ("/image", "QUJ", "/image", "image.unreadable"),
    ("/resolution/map_size/x", 7, "/resolution/map_size/x", "resolution.map_size_mismatch"),
    (
        "/resolution/map_size/y",
        3.9,
        "/resolution/map_size/y",
        "resolution.map_size_mismatch",
    ),
    ("/line_of_sight/0/1", pt(6.5, 1), "/line_of_sight/0/1", "geometry.outside_map"),
    ("/line_of_sight/1/2", pt(1, -0.01), "/line_of_sight/1/2", "geometry.outside_map"),
    (
        "/objects_line_of_sight",
        [[pt(0, 0), pt(9, 0)]],
        "/objects_line_of_sight/0/1",
        "geometry.outside_map",
    ),
    ("/portals/0/position", pt(-1, 2), "/portals/0/position", "geometry.outside_map"),
    ("/portals/0/bounds/1", pt(1, 4.5), "/portals/0/bounds/1", "geometry.outside_map"),
    ("/lights/0/position", pt(3, 40), "/lights/0/position", "geometry.outside_map"),
]


def damage(where: str, value: Any) -> dict[str, Any]:
    if value is REMOVE:
        return removed(document(), where)
    return changed(document(), where, value)


@pytest.mark.parametrize(
    ("where", "value", "path", "code"), DAMAGED, ids=[f"{d[2]} {d[3]}" for d in DAMAGED]
)
def test_one_damage_is_reported_once_with_its_path_and_code(
    where: str, value: Any, path: str, code: str, uvtt_schema: Schema
) -> None:
    result = check(damage(where, value), uvtt_schema)
    assert result.valid is False
    assert found(result) == [(path, code)]
    assert result.problems[0].message


def test_an_empty_image_breaks_two_schema_rules(uvtt_schema: Schema) -> None:
    doc = changed(document(), "/image", "")
    assert found(check(doc, uvtt_schema)) == [
        ("/image", "schema.minLength"),
        ("/image", "schema.pattern"),
    ]


def test_a_document_that_is_not_an_object_inside_is_reported_by_place(
    uvtt_schema: Schema,
) -> None:
    doc = changed(document(), "/portals/0", "a door")
    assert found(check(doc, uvtt_schema)) == [("/portals/0", "schema.type")]


def test_a_wrong_pixels_per_grid_disagrees_on_both_axes(uvtt_schema: Schema) -> None:
    doc = changed(document(), "/resolution/pixels_per_grid", 60)
    assert found(check(doc, uvtt_schema)) == [
        ("/resolution/map_size/x", "resolution.map_size_mismatch"),
        ("/resolution/map_size/y", "resolution.map_size_mismatch"),
    ]


def test_the_mismatch_message_states_both_sizes(uvtt_schema: Schema) -> None:
    doc = changed(document(), "/resolution/map_size/x", 7)
    (problem,) = check(doc, uvtt_schema).problems
    assert "350" in problem.message
    assert "300" in problem.message


@pytest.mark.parametrize(("size", "valid"), [(6.02, True), (5.98, True), (6.03, False)])
def test_the_map_size_may_be_off_by_at_most_one_pixel(
    size: float, valid: bool, uvtt_schema: Schema
) -> None:
    # 6.02 cells of 50 pixels is 301 pixels: one pixel more than the image.
    assert check(changed(document(), "/resolution/map_size/x", size), uvtt_schema).valid is valid


def test_a_point_on_the_edge_of_the_map_is_inside(uvtt_schema: Schema) -> None:
    doc = changed(document(), "/line_of_sight/0", [pt(0, 0), pt(6, 4)])
    assert check(doc, uvtt_schema).valid


@pytest.mark.parametrize(
    ("x", "inside"),
    [(6.000001, True), (6.000002, False), (-0.000001, True), (-0.000002, False)],
)
def test_a_point_within_a_millionth_of_the_edge_is_on_it(
    x: float, inside: bool, uvtt_schema: Schema
) -> None:
    # map_origin + map_size is two rounded values, so the edge as written can fall one
    # millionth of a cell short of a position on it (see test_assemble_uvtt.py,
    # test_a_wall_ending_on_the_far_edge_is_inside_after_rounding).
    doc = changed(document(), "/line_of_sight/0/1", pt(x, 1))
    assert check(doc, uvtt_schema).valid is inside


def test_a_number_too_large_for_a_float_is_outside(uvtt_schema: Schema) -> None:
    data = to_bytes(document()).replace(
        b'"lights": [{"position": {"x": 3', b'"lights": [{"position": {"x": 3e400'
    )
    assert found(check(data, uvtt_schema)) == [("/lights/0/position", "geometry.outside_map")]


def test_the_map_extends_from_its_origin(uvtt_schema: Schema) -> None:
    # The image's top-left corner is at map_origin: here the grid starts half a cell in.
    doc = changed(document(), "/resolution/map_origin", pt(-0.5, -0.5))
    doc["line_of_sight"] = [[pt(-0.5, -0.5), pt(5.5, 3.5)]]
    assert check(doc, uvtt_schema).valid
    doc["line_of_sight"] = [[pt(-0.5, -0.5), pt(5.6, 3.5)]]
    assert found(check(doc, uvtt_schema)) == [("/line_of_sight/0/1", "geometry.outside_map")]


def test_geometry_is_not_checked_against_a_map_the_schema_rejected(uvtt_schema: Schema) -> None:
    doc = changed(document(), "/resolution/map_size", pt(-6, 4))
    assert found(check(doc, uvtt_schema)) == [("/resolution/map_size/x", "schema.exclusiveMinimum")]


def test_the_map_size_is_not_compared_with_an_image_that_does_not_decode(
    uvtt_schema: Schema,
) -> None:
    doc = changed(document(), "/image", b64(b"not an image"))
    doc["resolution"]["map_size"]["x"] = 9
    assert found(check(doc, uvtt_schema)) == [("/image", "image.unreadable")]


def test_the_image_is_decoded_against_its_own_size(uvtt_schema: Schema) -> None:
    doc = document(blank_png(150, 100))
    doc["line_of_sight"], doc["portals"], doc["lights"] = [], [], []
    assert found(check(doc, uvtt_schema)) == [
        ("/resolution/map_size/x", "resolution.map_size_mismatch"),
        ("/resolution/map_size/y", "resolution.map_size_mismatch"),
    ]
    doc["resolution"]["map_size"] = pt(3, 2)
    assert check(doc, uvtt_schema).valid


# ------------------------------------------------------- several problems (FR-044)


def test_every_problem_is_reported_not_only_the_first(uvtt_schema: Schema) -> None:
    # User story 3 scenario 3.
    doc = removed(document(), "/format")
    doc["portals"][0]["closed"] = "yes"
    doc["lights"][0]["color"] = "red"
    doc["lights"][0]["position"] = pt(-3, 1)
    doc["line_of_sight"][0][0] = pt(100, 1)
    doc["resolution"]["map_size"]["y"] = 5
    result = check(doc, uvtt_schema)
    assert result.valid is False
    assert sorted(found(result)) == sorted(
        [
            ("/format", "schema.required"),
            ("/portals/0/closed", "schema.type"),
            ("/lights/0/color", "schema.pattern"),
            ("/lights/0/position", "geometry.outside_map"),
            ("/line_of_sight/0/0", "geometry.outside_map"),
            ("/resolution/map_size/y", "resolution.map_size_mismatch"),
        ]
    )


def test_every_missing_member_is_reported_by_its_own_path(uvtt_schema: Schema) -> None:
    doc = removed(removed(document(), "/portals/0/closed"), "/portals/0/bounds")
    assert found(check(doc, uvtt_schema)) == [
        ("/portals/0/bounds", "schema.required"),
        ("/portals/0/closed", "schema.required"),
    ]


def test_problems_are_listed_by_path_then_code(uvtt_schema: Schema) -> None:
    doc = document()
    doc["lights"][0]["color"] = "red"
    doc["line_of_sight"][1][0] = pt(8, 8)
    doc["format"] = "x"
    result = check(doc, uvtt_schema)
    keys = [(p.path, p.code, p.message) for p in result.problems]
    assert keys == sorted(keys)
    assert len(keys) == 3


def test_every_point_outside_is_reported(uvtt_schema: Schema) -> None:
    doc = document()
    doc["line_of_sight"] = [[pt(-1, 0), pt(1, 0), pt(7, 0)]]
    assert found(check(doc, uvtt_schema)) == [
        ("/line_of_sight/0/0", "geometry.outside_map"),
        ("/line_of_sight/0/2", "geometry.outside_map"),
    ]


def test_problems_are_valid_problem_models(uvtt_schema: Schema) -> None:
    result = check(removed(document(), "/image"), uvtt_schema)
    assert all(isinstance(p, Problem) for p in result.problems)


# --------------------------------------------------- something that is not a document


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"", "document.not_json"),
        (b"hello", "document.not_json"),
        (b"\xff\xfe\x00", "document.not_json"),
        (b'{"format": 0.3,', "document.not_json"),
        (b'{"format": NaN}', "document.not_json"),
        (map_png(), "document.not_json"),
        (b"null", "document.not_uvtt"),
        (b"42", "document.not_uvtt"),
        (b'"a string"', "document.not_uvtt"),
        (b"[1, 2, 3]", "document.not_uvtt"),
        (b"{}", "document.not_uvtt"),
        (b'{"name": "a shopping list", "items": ["eggs"]}', "document.not_uvtt"),
    ],
)
def test_something_that_is_not_a_uvtt_document_is_one_problem(
    data: bytes, code: str, uvtt_schema: Schema
) -> None:
    result = core.validate_uvtt(data, uvtt_schema)
    assert result.valid is False
    assert found(result) == [("", code)]
    assert result.grid_unconfirmed is None


def test_a_document_with_one_uvtt_field_is_judged_as_a_document(uvtt_schema: Schema) -> None:
    result = core.validate_uvtt(b'{"format": 0.3}', uvtt_schema)
    assert {p.code for p in result.problems} == {"schema.required"}
    assert len(result.problems) == 5


# ------------------------------------------------------- grid_unconfirmed (FR-064)


@pytest.mark.parametrize(("confirmed", "expected"), [(False, True), (True, False)])
@pytest.mark.parametrize("source", ["given", "detected", "estimated"])
def test_grid_unconfirmed_reads_the_lightmap_tracer_record(
    confirmed: bool, expected: bool, source: str, uvtt_schema: Schema
) -> None:
    doc = document(confirmed=confirmed, source=source, confidence=0.42)
    result = check(doc, uvtt_schema)
    assert result.valid is True
    assert result.grid_unconfirmed is expected


def test_grid_unconfirmed_is_null_without_a_record(uvtt_schema: Schema) -> None:
    assert check(document(), uvtt_schema).grid_unconfirmed is None


def test_grid_unconfirmed_is_read_even_from_an_invalid_document(uvtt_schema: Schema) -> None:
    doc = removed(document(confirmed=False), "/format")
    result = check(doc, uvtt_schema)
    assert result.valid is False
    assert result.grid_unconfirmed is True


@pytest.mark.parametrize(
    ("record", "path"),
    [
        ("unconfirmed", "/lightmap_tracer"),
        ({}, "/lightmap_tracer/grid"),
        ({"grid": {"source": "given", "confidence": None}}, "/lightmap_tracer/grid/confirmed"),
        (
            {"grid": {"source": "given", "confirmed": "no", "confidence": None}},
            "/lightmap_tracer/grid/confirmed",
        ),
        (
            {"grid": {"source": "guessed", "confirmed": True, "confidence": None}},
            "/lightmap_tracer/grid/source",
        ),
        (
            {"grid": {"source": "given", "confirmed": True, "confidence": 2}},
            "/lightmap_tracer/grid/confidence",
        ),
    ],
)
def test_a_damaged_lightmap_tracer_record_is_reported(
    record: Any, path: str, uvtt_schema: Schema
) -> None:
    doc = document()
    doc["lightmap_tracer"] = record
    result = check(doc, uvtt_schema)
    assert found(result) == [(path, "lightmap_tracer.invalid")]
    assert result.grid_unconfirmed is None


# ------------------------------------------------------------------- repeatability


def test_a_repeated_call_gives_identical_output(uvtt_schema: Schema) -> None:
    doc = to_bytes(removed(changed(document(), "/lights/0/color", "x"), "/format"))
    assert core.validate_uvtt(doc, uvtt_schema) == core.validate_uvtt(doc, uvtt_schema)


def test_core_reads_no_file() -> None:
    source = inspect.getsource(core)
    assert re.search(r"(?<![.\w])open\(", source) is None
    for forbidden in ("read_text", "read_bytes", "pathlib", "toolbox.store", "import os"):
        assert forbidden not in source


def test_the_schema_is_used_as_given(uvtt_schema: Schema) -> None:
    # Core uses the schema it is handed, not one of its own.
    stricter = json.loads(json.dumps(uvtt_schema))
    stricter["required"] = [*stricter["required"], "software"]
    assert check(document(), uvtt_schema).valid
    assert found(check(document(), stricter)) == [("/software", "schema.required")]


# ----------------------------------------------------------------------- the tool


def test_run_reads_the_document_by_identifier(
    store_root: Path, document_store: DocumentStore, uvtt_schema: Schema
) -> None:
    data = to_bytes(removed(document(confirmed=False), "/format"))
    document_id = document_store.put(data)
    result = validate_uvtt.run(ValidateUvttInput(document_id=document_id), store_root)
    assert result == core.validate_uvtt(data, uvtt_schema)
    assert result.grid_unconfirmed is True
    assert found(result) == [("/format", "schema.required")]


def test_run_on_a_valid_document(store_root: Path, document_store: DocumentStore) -> None:
    document_id = document_store.put(to_bytes(document()))
    result = validate_uvtt.run(ValidateUvttInput(document_id=document_id), store_root)
    assert result == ValidateUvttOutput(valid=True, problems=[], grid_unconfirmed=None)


def test_run_reports_a_stored_file_that_is_not_a_document(
    store_root: Path, document_store: DocumentStore
) -> None:
    document_id = document_store.put(b"not json at all")
    result = validate_uvtt.run(ValidateUvttInput(document_id=document_id), store_root)
    assert found(result) == [("", "document.not_json")]


def test_run_document_not_found(store_root: Path) -> None:
    with pytest.raises(DocumentNotFound) as caught:
        validate_uvtt.run(ValidateUvttInput(document_id="doc-0123456789abcdef"), store_root)
    assert caught.value.field == "document_id"


def test_run_changes_nothing_and_repeats_exactly(
    store_root: Path, document_store: DocumentStore
) -> None:
    data = to_bytes(changed(document(), "/lights/0/color", "x"))
    document_id = document_store.put(data)
    before = files_in(store_root)
    request = ValidateUvttInput(document_id=document_id)
    first = validate_uvtt.run(request, store_root)
    second = validate_uvtt.run(request, store_root)
    assert first == second
    assert files_in(store_root) == before
    assert document_store.get(document_id) == data


def test_example_request_runs_on_the_sample_export(
    store_root: Path, document_store: DocumentStore
) -> None:
    sample_id = document_store.put((SAMPLE_MAPS_DIR / "tavern_map_grid.dd2vtt").read_bytes())
    request = ValidateUvttInput.model_validate(load_request("validate_uvtt"))
    assert request.document_id == sample_id
    result = validate_uvtt.run(request, store_root)
    assert result == ValidateUvttOutput(valid=True, problems=[], grid_unconfirmed=None)


def test_tool_module_describes_itself() -> None:
    assert validate_uvtt.INPUT is ValidateUvttInput
    assert validate_uvtt.OUTPUT is ValidateUvttOutput
    assert validate_uvtt.WRITES_TO_STORE is False
    assert validate_uvtt.DESCRIPTION.startswith("Check a Universal VTT file")
    assert "An invalid document is a normal answer, not an error." in validate_uvtt.DESCRIPTION
