"""The settings of `[evaluation]` (data-model.md, section 1; spec FR-022, FR-023).

No setting has a value in code. A setting missing, unknown, of the wrong type or out of its
range stops the command naming the file and the setting, every fault at once.
"""

from pathlib import Path
from typing import Any

import pytest

from evaluation.config import CONFIG_VARIABLE, ConfigError, Settings, load
from tests.support import evaluation_table, write_config

COMMITTED = Path(__file__).resolve().parents[3] / "config" / "lightmaps.toml"


def _load(tmp_path: Path, evaluation: dict[str, Any], **other: Any) -> Settings:
    path = write_config(tmp_path, evaluation, **other)
    return load({CONFIG_VARIABLE: str(path)})


def _refusal(tmp_path: Path, evaluation: dict[str, Any], **other: Any) -> str:
    with pytest.raises(ConfigError) as caught:
        _load(tmp_path, evaluation, **other)
    return str(caught.value)


def _at(table: dict[str, Any], dotted: str) -> tuple[dict[str, Any], str]:
    """The table that holds the setting `dotted` names, and the setting's own name."""
    *parents, name = dotted.split(".")
    for part in parents:
        table = table[part]
    return table, name


# --- What is read ----------------------------------------------------------------------


def test_the_committed_file_loads() -> None:
    settings = load({CONFIG_VARIABLE: str(COMMITTED)})
    assert [m.name for m in settings.maps] == ["castle", "mine", "tavern"]
    assert settings.picture.format == "webp"


def test_a_valid_table_is_read_as_written(tmp_path: Path) -> None:
    settings = _load(tmp_path, evaluation_table())
    scoring = settings.scoring
    assert scoring.wall_distance_cells == 0.25
    assert scoring.portal_distance_cells == 0.25
    assert scoring.portal_length_tolerance == 0.25
    assert scoring.light_distance_cells == 1.0
    assert scoring.blocked_share == 0.5
    assert scoring.walls_off_step_cells == 0.01
    assert scoring.overlap_tolerance_cells == 1e-9
    assert scoring.same_score_tolerance == 1e-9
    assert settings.references_dir == Path("evaluation/references")
    assert settings.stages_file == Path("evaluation/traces/stages.toml")
    assert settings.results_dir == Path("docs/results/evaluation")
    castle = settings.maps[0]
    assert (castle.name, castle.reference, castle.images, castle.columns, castle.rows) == (
        "castle",
        "castle.dd2vtt",
        ("castle_map",),
        25,
        25,
    )
    picture = settings.picture
    assert (picture.quality, picture.cell_px, picture.map_dim) == (80, 40, 0.55)
    assert picture.casing == "#0b0d10"
    assert (picture.portal_width_factor, picture.light_radius_px) == (1.7, 9)
    assert picture.invented.color == "#ffd166"
    assert (picture.invented.width_px, picture.invented.dash_px, picture.invented.gap_px) == (
        3,
        8,
        4,
    )
    assert (picture.blocked.color, picture.blocked.size_px) == ("#ffb4ab", 14)
    assert settings.path == tmp_path / "lightmaps.toml"


def test_the_maps_are_in_order_of_their_names(tmp_path: Path) -> None:
    table = evaluation_table()
    table["maps"] = {"tavern": table["maps"]["tavern"], "castle": table["maps"]["castle"]}
    assert [m.name for m in _load(tmp_path, table).maps] == ["castle", "tavern"]


def test_a_map_is_found_by_its_image(tmp_path: Path) -> None:
    settings = _load(tmp_path, evaluation_table())
    found = settings.map_for_image("tavern_map_no_grid")
    assert found is not None and found.name == "tavern"
    assert settings.map_for_image("map-1000x800") is None


def test_the_settings_are_frozen(tmp_path: Path) -> None:
    settings = _load(tmp_path, evaluation_table())
    with pytest.raises(AttributeError):
        settings.scoring.wall_distance_cells = 1.0  # type: ignore[misc]


def test_other_tables_are_ignored(tmp_path: Path) -> None:
    settings = _load(tmp_path, evaluation_table(), tracer={"anything": 1})
    assert settings.scoring.blocked_share == 0.5


def test_an_integer_is_a_distance(tmp_path: Path) -> None:
    table = evaluation_table()
    table["light_distance_cells"] = 1
    assert _load(tmp_path, table).scoring.light_distance_cells == 1.0


# --- The file itself -------------------------------------------------------------------


@pytest.mark.parametrize("value", [None, "", "   "], ids=["absent", "empty", "blank"])
def test_the_variable_not_set_is_refused(value: str | None) -> None:
    environ = {} if value is None else {CONFIG_VARIABLE: value}
    with pytest.raises(ConfigError, match=rf"\${CONFIG_VARIABLE} is not set"):
        load(environ)


def test_a_file_that_cannot_be_read_is_refused(tmp_path: Path) -> None:
    missing = tmp_path / "absent.toml"
    with pytest.raises(ConfigError, match=f"names {missing}, which cannot be read"):
        load({CONFIG_VARIABLE: str(missing)})


def test_a_file_that_is_not_toml_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "lightmaps.toml"
    path.write_text("[evaluation\n", encoding="utf-8")
    with pytest.raises(ConfigError, match=f"{path} is not valid TOML"):
        load({CONFIG_VARIABLE: str(path)})


def test_no_evaluation_table_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "lightmaps.toml"
    path.write_text("[tracer]\nagent = 'team'\n", encoding="utf-8")
    with pytest.raises(ConfigError) as caught:
        load({CONFIG_VARIABLE: str(path)})
    assert str(caught.value) == f"{path}: [evaluation] is missing"


# --- One kind of fault at a time -------------------------------------------------------


@pytest.mark.parametrize(
    "setting",
    [
        "wall_distance_cells",
        "results_dir",
        "maps.castle.rows",
        "picture.cell_px",
        "picture.found.color",
        "picture.blocked.size_px",
    ],
)
def test_a_missing_setting_is_named(tmp_path: Path, setting: str) -> None:
    table = evaluation_table()
    holder, name = _at(table, setting)
    del holder[name]
    path = tmp_path / "lightmaps.toml"
    assert _refusal(tmp_path, table) == f"{path}: [evaluation].{setting} is missing"


@pytest.mark.parametrize("setting", ["walls_distance", "maps.castle.origin", "picture.right.shade"])
def test_an_unknown_setting_is_named(tmp_path: Path, setting: str) -> None:
    table = evaluation_table()
    holder, name = _at(table, setting)
    holder[name] = 1
    path = tmp_path / "lightmaps.toml"
    assert _refusal(tmp_path, table) == (
        f"{path}: [evaluation].{setting} is unknown: there is no such setting"
    )


@pytest.mark.parametrize(
    ("setting", "value"),
    [
        ("wall_distance_cells", "0.25"),
        ("blocked_share", True),
        ("references_dir", 3),
        ("maps.castle.columns", 25.0),
        ("maps.castle.images", "castle_map"),
        ("picture.quality", 80.5),
        ("picture.cell_px", True),
        ("picture.format", "png"),
    ],
)
def test_a_value_of_the_wrong_type_is_named(tmp_path: Path, setting: str, value: object) -> None:
    table = evaluation_table()
    holder, name = _at(table, setting)
    holder[name] = value
    message = _refusal(tmp_path, table)
    assert message.startswith(f"{tmp_path / 'lightmaps.toml'}: [evaluation].{setting} must be")
    assert message.endswith(f"got {value!r}")
    assert "\n" not in message


# Each range rule of data-model.md section 1, by a value just outside it and the boundary
# value inside it, where the range includes its boundary.
OUT_OF_RANGE: list[tuple[str, object, object | None]] = [
    ("wall_distance_cells", 0, None),
    ("portal_distance_cells", -0.25, None),
    ("portal_length_tolerance", -0.01, 0),
    ("light_distance_cells", 0.0, None),
    ("blocked_share", 0, 1),
    ("blocked_share", 1.01, None),
    ("walls_off_step_cells", 0, None),
    ("overlap_tolerance_cells", 0, None),
    ("same_score_tolerance", -1e-9, 0),
    ("references_dir", "", None),
    ("stages_file", "", None),
    ("results_dir", "", None),
    ("maps.castle.reference", "", None),
    ("maps.castle.images", [], None),
    ("maps.castle.columns", 0, None),
    ("maps.castle.rows", -1, None),
    ("picture.quality", 0, 1),
    ("picture.quality", 101, 100),
    ("picture.cell_px", 0, 1),
    ("picture.map_dim", -0.1, 0),
    ("picture.map_dim", 1.1, 1),
    ("picture.casing", "#0b0d1", None),
    ("picture.casing", "0b0d10", None),
    ("picture.found.color", "green", None),
    ("picture.missed.width_px", 0, 1),
    ("picture.right.dash_px", -1, 0),
    ("picture.invented.gap_px", -1, 0),
    ("picture.blocked.color", "#ffb4abff", None),
    ("picture.blocked.size_px", 0, 1),
    ("picture.portal_width_factor", 0, None),
    ("picture.light_radius_px", 0, 1),
]


@pytest.mark.parametrize(("setting", "outside", "boundary"), OUT_OF_RANGE)
def test_a_value_out_of_range_is_named(
    tmp_path: Path, setting: str, outside: object, boundary: object | None
) -> None:
    table = evaluation_table()
    holder, name = _at(table, setting)
    holder[name] = outside
    message = _refusal(tmp_path, table)
    assert message.startswith(f"{tmp_path / 'lightmaps.toml'}: [evaluation].{setting}")
    assert f"got {outside!r}" in message
    if boundary is not None:
        holder[name] = boundary
        _load(tmp_path, table)


def test_an_empty_image_name_is_named_by_its_place(tmp_path: Path) -> None:
    table = evaluation_table()
    table["maps"]["castle"]["images"] = ["castle_map", ""]
    assert _refusal(tmp_path, table) == (
        f"{tmp_path / 'lightmaps.toml'}: [evaluation].maps.castle.images[1] must not be empty, "
        "got ''"
    )


def test_an_empty_text_is_named_as_empty(tmp_path: Path) -> None:
    table = evaluation_table()
    table["results_dir"] = ""
    assert _refusal(tmp_path, table) == (
        f"{tmp_path / 'lightmaps.toml'}: [evaluation].results_dir must not be empty, got ''"
    )


def test_a_colour_fault_says_how_a_colour_is_written(tmp_path: Path) -> None:
    table = evaluation_table()
    table["picture"]["right"]["color"] = "blue"
    assert _refusal(tmp_path, table) == (
        f"{tmp_path / 'lightmaps.toml'}: [evaluation].picture.right.color must be a colour "
        "written #rrggbb, got 'blue'"
    )


def test_no_maps_is_refused(tmp_path: Path) -> None:
    table = evaluation_table()
    table["maps"] = {}
    assert "[evaluation].maps must not be empty" in _refusal(tmp_path, table)


def test_an_image_of_two_maps_is_refused(tmp_path: Path) -> None:
    table = evaluation_table()
    table["maps"]["tavern"]["images"].append("castle_map")
    assert _refusal(tmp_path, table) == (
        f"{tmp_path / 'lightmaps.toml'}: [evaluation].maps.tavern.images names 'castle_map', "
        "an image of [evaluation].maps.castle: an image is the image of one map"
    )


def test_every_fault_is_reported_at_once(tmp_path: Path) -> None:
    table = evaluation_table()
    del table["wall_distance_cells"]
    table["blocked_share"] = 2
    table["picture"]["found"]["shade"] = 1
    lines = _refusal(tmp_path, table).splitlines()
    assert len(lines) == 3, lines
    assert any("wall_distance_cells is missing" in line for line in lines)
    assert any("blocked_share" in line for line in lines)
    assert any("picture.found.shade is unknown" in line for line in lines)


def test_two_maps_sharing_an_image_are_judged_once_every_table_has_its_shape(
    tmp_path: Path,
) -> None:
    # As in the tracer: the checks across tables run on a file whose tables are each right,
    # so a fault of shape is never reported as, or beside, a fault between maps.
    table = evaluation_table()
    table["blocked_share"] = 2
    table["maps"]["tavern"]["images"].append("castle_map")
    lines = _refusal(tmp_path, table).splitlines()
    assert len(lines) == 1 and "blocked_share" in lines[0]


def test_every_pair_of_maps_sharing_an_image_is_reported(tmp_path: Path) -> None:
    table = evaluation_table()
    table["maps"]["mine"] = {
        "reference": "mine.dd2vtt",
        "images": ["mine_map", "castle_map", "tavern_map_grid"],
        "columns": 25,
        "rows": 25,
    }
    lines = _refusal(tmp_path, table).splitlines()
    assert len(lines) == 2, lines
