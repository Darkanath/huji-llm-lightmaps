"""The Universal VTT reader: a reference (data-model.md, section 2; research R10) and an
export (section 3, the export's column; research R8).

A reference at fault stops the command, naming the file (spec FR-002). An export at fault
is a trace that cannot be read; it stops nothing.
"""

import base64
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from evaluation.config import CONFIG_VARIABLE, MapSettings, Settings, load
from evaluation.geometry import Piece, Point
from evaluation.items import Grid, NotScored
from evaluation.uvtt import Export, ReferenceFault, read_export, read_reference, read_references
from tests.made_up import CELL, COLUMNS, ROWS, image_text, uvtt, write_json
from tests.support import evaluation_table, write_config

CASTLE = MapSettings("castle", "castle.dd2vtt", ("castle_map",), COLUMNS, ROWS)
OVERLAP = 1e-9
"""`overlap_tolerance_cells`, for a reference's wall length."""


def settings(tmp_path: Path) -> Settings:
    """Two made-up maps of 4 by 3 cells, their references in `tmp_path / "references"`."""
    table = evaluation_table()
    table["references_dir"] = str(tmp_path / "references")
    table["maps"] = {
        "castle": {
            "reference": "castle.dd2vtt",
            "images": ["castle_map"],
            "columns": COLUMNS,
            "rows": ROWS,
        },
        "tavern": {
            "reference": "tavern.dd2vtt",
            "images": ["tavern_map_grid", "tavern_map_no_grid"],
            "columns": COLUMNS,
            "rows": ROWS,
        },
    }
    (tmp_path / "references").mkdir(exist_ok=True)
    return load({CONFIG_VARIABLE: str(write_config(tmp_path, table))})


CASTLE_IMAGE = image_text(colour=(10, 20, 30))
TAVERN_IMAGE = image_text(colour=(90, 80, 70))


# The made-up references and exports these tests read, by name. The contract test
# (tests/contract/test_consumed.py) holds each to the Universal VTT schema.
REFERENCES: dict[str, dict[str, Any]] = {
    "castle.dd2vtt": uvtt(
        walls=[[(0, 0), (4, 0), (4, 3)], [(1, 1), (1, 1)]],
        portals=[((1, 3), (2, 3))],
        lights=[(2.5, 1.5), (0.5, 0.5)],
        image=CASTLE_IMAGE,
    ),
    "tavern.dd2vtt": uvtt(walls=[[(0, 0), (0, 3)]], image=TAVERN_IMAGE),
}

EXPORTS: dict[str, dict[str, Any]] = {
    "read": uvtt(
        walls=[[(0, 0), (4, 0)], [(4, 0), (4, 3)]],
        portals=[((1, 3), (2, 3))],
        lights=[(2.5, 1.5)],
        origin=(0.5, 0),
        image=CASTLE_IMAGE,
        confirmed=True,
    ),
    "the tavern's image": uvtt(image=TAVERN_IMAGE),
    "another image, grid not said": uvtt(),
    "unconfirmed": uvtt(confirmed=False),
    "another grid": uvtt(columns=5.5, cell=12),
}


def write_references(tmp_path: Path) -> Path:
    folder = tmp_path / "references"
    folder.mkdir(exist_ok=True)
    for name, document in REFERENCES.items():
        write_json(folder / name, document)
    return folder


# --- A reference -----------------------------------------------------------------------


def test_a_reference_is_read(tmp_path: Path) -> None:
    folder = write_references(tmp_path)
    reference = read_reference(folder, CASTLE, OVERLAP)
    raw = (folder / "castle.dd2vtt").read_bytes()
    assert reference.map == "castle"
    assert reference.file == "castle.dd2vtt"
    assert reference.sha256 == hashlib.sha256(raw).hexdigest()
    assert reference.grid == Grid(columns=4, rows=3, cell_size_px=10, origin=Point(0, 0))
    assert [w.piece for w in reference.items.walls] == [
        Piece(Point(0, 0), Point(4, 0)),
        Piece(Point(4, 0), Point(4, 3)),
        Piece(Point(1, 1), Point(1, 1)),
    ]
    assert all(w.id is None for w in reference.items.walls)
    assert [p.piece for p in reference.items.portals] == [Piece(Point(1, 3), Point(2, 3))]
    assert [light.position for light in reference.items.lights] == [
        Point(2.5, 1.5),
        Point(0.5, 0.5),
    ]
    assert reference.image == base64.b64decode(CASTLE_IMAGE)
    assert reference.image_sha256 == hashlib.sha256(reference.image).hexdigest()


def test_a_reference_counts_what_it_read(tmp_path: Path) -> None:
    counts = read_reference(write_references(tmp_path), CASTLE, OVERLAP).counts
    assert (counts.polylines, counts.pieces, counts.pieces_of_no_length) == (2, 3, 1)
    assert counts.wall_length == 7  # 4 along the top, 3 down the side, 0 for the point
    assert (counts.portals, counts.lights) == (1, 2)


def test_a_reference_wall_drawn_twice_is_its_length_once(tmp_path: Path) -> None:
    # The top wall, 4 cells, and its first 3 cells drawn again: 4 cells, not 7 (research R4).
    folder = tmp_path / "references"
    folder.mkdir()
    write_json(folder / "castle.dd2vtt", uvtt(walls=[[(0, 0), (4, 0)], [(0, 0), (3, 0)]]))
    counts = read_reference(folder, CASTLE, OVERLAP).counts
    assert counts.pieces == 2
    assert counts.wall_length == 4


def test_every_reference_is_read_in_the_order_of_the_maps(tmp_path: Path) -> None:
    write_references(tmp_path)
    assert [r.map for r in read_references(settings(tmp_path))] == ["castle", "tavern"]


def _refused(tmp_path: Path, document: Any, *, raw: str | None = None) -> str:
    folder = tmp_path / "references"
    folder.mkdir(exist_ok=True)
    path = folder / "castle.dd2vtt"
    path.write_text(raw if raw is not None else json.dumps(document), encoding="utf-8")
    with pytest.raises(ReferenceFault) as caught:
        read_reference(folder, CASTLE, OVERLAP)
    message = str(caught.value)
    assert message.startswith(f"{path}: "), message
    return message.removeprefix(f"{path}: ")


def _broken(change: str) -> dict[str, Any]:
    """The made-up reference with one change, written as `member = value` in Python."""
    document = uvtt(walls=[[(0, 0), (4, 0)]], portals=[((1, 3), (2, 3))], lights=[(1, 1)])
    exec(change, {}, {"d": document})
    return document


@pytest.mark.parametrize(
    ("change", "fault"),
    [
        ("del d['resolution']", "resolution is missing or not an object"),
        ("del d['resolution']['map_size']", "resolution.map_size is missing or not a size"),
        ("d['resolution']['map_size']['x'] = 0", "resolution.map_size is missing or not a size"),
        ("del d['resolution']['map_origin']", "resolution.map_origin is missing or not a point"),
        ("d['resolution']['pixels_per_grid'] = 10.5", "resolution.pixels_per_grid"),
        ("d['resolution']['pixels_per_grid'] = True", "resolution.pixels_per_grid"),
        ("d['resolution']['pixels_per_grid'] = 0", "resolution.pixels_per_grid"),
        ("d['line_of_sight'] = {}", "line_of_sight is missing or not a list"),
        (
            "d['line_of_sight'] = [[{'x': 0, 'y': 0}]]",
            "line_of_sight[0] must be two points or more",
        ),
        ("d['line_of_sight'][0][1] = {'x': 1}", "line_of_sight[0][1] is not a point"),
        ("d['line_of_sight'][0][1] = {'x': 1, 'y': True}", "line_of_sight[0][1] is not a point"),
        ("d['line_of_sight'][0][1] = {'x': 1, 'y': float('nan')}", "line_of_sight[0][1]"),
        ("del d['portals']", "portals is missing or not a list"),
        ("d['portals'][0]['bounds'].pop()", "portals[0].bounds must be two points"),
        ("d['portals'][0]['bounds'][1] = None", "portals[0].bounds must be two points"),
        ("d['portals'][0] = 'door'", "portals[0] is not an object"),
        ("del d['lights']", "lights is missing or not a list"),
        ("del d['lights'][0]['position']", "lights[0].position is missing or not a point"),
        ("d['lights'][0] = 3", "lights[0] is not an object"),
        ("del d['image']", "image is missing or not text"),
        ("d['image'] = 'not base64!'", "image is not base64"),
        ("d['image'] = 'aGVsbG8='", "image is not a picture"),
    ],
)
def test_a_reference_of_the_wrong_shape_is_refused(tmp_path: Path, change: str, fault: str) -> None:
    assert fault in _refused(tmp_path, _broken(change))


def test_a_reference_that_is_not_json_is_refused(tmp_path: Path) -> None:
    assert _refused(tmp_path, None, raw="{not json").startswith("not JSON")


def test_a_reference_that_is_not_an_object_is_refused(tmp_path: Path) -> None:
    assert _refused(tmp_path, [1, 2]) == "not a Universal VTT document: not an object"


def test_a_reference_of_another_size_than_its_map_is_refused(tmp_path: Path) -> None:
    document = uvtt(columns=5, image=image_text(width=5 * CELL))
    assert _refused(tmp_path, document) == (
        "map_size is 5 by 3 cells, but the map castle is 4 by 3"
    )


def test_a_reference_whose_image_is_not_its_grid_is_refused(tmp_path: Path) -> None:
    document = uvtt(image=image_text(width=41))
    assert _refused(tmp_path, document) == (
        "the image is 41 by 30 pixels, but 4 by 3 cells of 10 pixels are 40 by 30"
    )


def test_a_map_with_no_reference_file_is_refused(tmp_path: Path) -> None:
    folder = tmp_path / "references"
    folder.mkdir()
    with pytest.raises(ReferenceFault, match=rf"^{folder / 'castle.dd2vtt'}: cannot be read: "):
        read_reference(folder, CASTLE, OVERLAP)


def test_every_faulty_reference_is_named_at_once(tmp_path: Path) -> None:
    folder = tmp_path / "references"
    folder.mkdir()
    (folder / "castle.dd2vtt").write_text("{", encoding="utf-8")
    with pytest.raises(ReferenceFault) as caught:
        read_references(settings(tmp_path))
    lines = str(caught.value).splitlines()
    assert [line.split(": ")[0] for line in lines] == [
        str(folder / "castle.dd2vtt"),
        str(folder / "tavern.dd2vtt"),
    ]


# --- An export -------------------------------------------------------------------------


def _export(tmp_path: Path, name: str, document: dict[str, Any]) -> Export | NotScored:
    write_references(tmp_path)
    found = settings(tmp_path)
    path = write_json(tmp_path / name, document)
    return read_export(path, found, read_references(found))


def test_an_export_is_read(tmp_path: Path) -> None:
    export = _export(tmp_path, "made_up.dd2vtt", EXPORTS["read"])
    assert isinstance(export, Export)
    assert export.export_file == "made_up.dd2vtt"
    assert export.grid == Grid(columns=4, rows=3, cell_size_px=10, origin=Point(0.5, 0))
    assert [w.piece for w in export.items.walls] == [
        Piece(Point(0, 0), Point(4, 0)),
        Piece(Point(4, 0), Point(4, 3)),
    ]
    assert [p.piece for p in export.items.portals] == [Piece(Point(1, 3), Point(2, 3))]
    assert [light.position for light in export.items.lights] == [Point(2.5, 1.5)]
    assert export.grid_unconfirmed is False


def test_an_export_is_the_map_whose_image_it_embeds(tmp_path: Path) -> None:
    export = _export(tmp_path, "anything.dd2vtt", EXPORTS["the tavern's image"])
    assert isinstance(export, Export) and export.map == "tavern"


def test_an_export_with_another_image_is_the_map_of_its_file_name(tmp_path: Path) -> None:
    export = _export(tmp_path, "tavern_map_no_grid.dd2vtt", EXPORTS["another image, grid not said"])
    assert isinstance(export, Export) and export.map == "tavern"


def test_an_export_of_no_map_has_none(tmp_path: Path) -> None:
    export = _export(tmp_path, "map-1000x800.dd2vtt", EXPORTS["another image, grid not said"])
    assert isinstance(export, Export) and export.map is None


@pytest.mark.parametrize(
    ("name", "unconfirmed"),
    [("read", False), ("unconfirmed", True), ("another image, grid not said", None)],
)
def test_whether_the_grid_was_confirmed(
    tmp_path: Path, name: str, unconfirmed: bool | None
) -> None:
    export = _export(tmp_path, "castle_map.dd2vtt", EXPORTS[name])
    assert isinstance(export, Export) and export.grid_unconfirmed is unconfirmed


def test_a_confirmation_that_is_not_true_or_false_is_not_known(tmp_path: Path) -> None:
    document = uvtt()
    document["lightmap_tracer"] = {"grid": {"confirmed": "yes"}}
    export = _export(tmp_path, "castle_map.dd2vtt", document)
    assert isinstance(export, Export) and export.grid_unconfirmed is None


def test_an_export_of_another_grid_is_read_as_it_is(tmp_path: Path) -> None:
    # Its grid against its reference's is judged when traces are joined (T019), not here.
    export = _export(tmp_path, "castle_map.dd2vtt", EXPORTS["another grid"])
    assert isinstance(export, Export)
    assert (export.grid.columns, export.grid.cell_size_px) == (5.5, 12)


def test_an_export_that_is_not_json_cannot_be_read(tmp_path: Path) -> None:
    write_references(tmp_path)
    found = settings(tmp_path)
    path = tmp_path / "castle_map.dd2vtt"
    path.write_text("{", encoding="utf-8")
    result = read_export(path, found, read_references(found))
    assert isinstance(result, NotScored)
    assert (result.trace, result.file, result.reason) == (
        "castle_map.dd2vtt",
        "castle_map.dd2vtt",
        "cannot be read",
    )
    assert result.detail is not None and result.detail.startswith("not JSON")


def test_an_export_with_an_item_without_coordinates_cannot_be_read(tmp_path: Path) -> None:
    document = uvtt(lights=[(1, 1)])
    del document["lights"][0]["position"]["y"]
    result = _export(tmp_path, "castle_map.dd2vtt", document)
    assert isinstance(result, NotScored) and result.reason == "cannot be read"
    assert result.detail == "lights[0].position is missing or not a point"


def test_an_export_that_is_not_there_cannot_be_read(tmp_path: Path) -> None:
    write_references(tmp_path)
    found = settings(tmp_path)
    result = read_export(tmp_path / "castle_map.dd2vtt", found, read_references(found))
    assert isinstance(result, NotScored)
    assert (result.trace, result.reason) == ("castle_map.dd2vtt", "cannot be read")
