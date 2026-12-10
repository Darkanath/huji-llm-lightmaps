"""The startup checks of the configuration (data-model.md, section 5 "Startup checks").

Every refusal must name the file and the setting at fault (FR-087). The tests build a valid
file, change one thing, and read the message.
"""

import copy
import json
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from standin import config

REPOSITORY = Path(__file__).resolve().parents[3]
COMMITTED = REPOSITORY / "config" / "lightmaps.toml"

type Document = dict[str, dict[str, Any]]
type Change = Callable[[Document], None]

MISSING = object()
"""As a value in ``put``: the setting is taken out of the file."""


def valid() -> Document:
    """A file that loads, with values that differ from the committed ones."""
    return {
        "toolbox": {"max_input_image_px": 4000},
        "workspace": {
            "accepted_formats": [
                {"id": "png", "label": "PNG", "extensions": [".png"]},
                {"id": "jpeg", "label": "JPG", "extensions": [".jpg", ".jpeg"]},
            ],
            "max_file_size_mb": 3,
            "max_columns": 40,
            "exact_fit_suggestions": 0,
            "max_zoom_percent": 100,
            "default_theme": "light",
            "show_tool_calls": False,
            "providers": [
                {
                    "id": "first",
                    "name": "First provider",
                    "models": [
                        {"id": "first-small", "name": "Small", "description": "Quick"},
                        {"id": "first-large", "name": "Large"},
                    ],
                },
                {
                    "id": "second",
                    "name": "Second provider",
                    "models": [{"id": "second-only", "name": "Only"}],
                },
            ],
        },
        "standin": {"scenario": "sample", "duration_seconds": 0.5},
    }


def inline(value: object) -> str:
    """A value as TOML, on one line."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, int | float):
        return repr(value)
    if isinstance(value, list):
        items: list[object] = value  # pyright: ignore[reportUnknownVariableType]
        return "[" + ", ".join(inline(item) for item in items) + "]"
    if isinstance(value, dict):
        table: dict[str, object] = value  # pyright: ignore[reportUnknownVariableType]
        return "{" + ", ".join(f"{key} = {inline(item)}" for key, item in table.items()) + "}"
    raise TypeError(value)


def written(tmp_path: Path, document: Document) -> Path:
    lines: list[str] = []
    for table, settings in document.items():
        lines.append(f"[{table}]")
        lines.extend(f"{key} = {inline(value)}" for key, value in settings.items())
    path = tmp_path / "lightmaps.toml"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


@pytest.fixture
def scenario_folder(tmp_path: Path) -> Path:
    """A scenario folder holding ``sample.json``; the configuration only looks at the name."""
    folder = tmp_path / "scenarios"
    folder.mkdir()
    (folder / "sample.json").write_text("{}", encoding="utf-8")
    return folder


def load(tmp_path: Path, scenario_folder: Path, document: Document) -> config.Config:
    path = written(tmp_path, document)
    return config.load({config.CONFIG_VARIABLE: str(path)}, scenario_folder)


def put(table: str, setting: str, value: object) -> Change:
    def change(document: Document) -> None:
        if value is MISSING:
            del document[table][setting]
        else:
            document[table][setting] = value

    return change


def refusal(tmp_path: Path, scenario_folder: Path, change: Change) -> str:
    """The message the stand-in stops with after ``change`` is made to a valid file."""
    document = copy.deepcopy(valid())
    change(document)
    with pytest.raises(config.ConfigError) as raised:
        load(tmp_path, scenario_folder, document)
    message = str(raised.value)
    assert str(tmp_path / "lightmaps.toml") in message
    return message


WORKSPACE = [
    "accepted_formats",
    "max_file_size_mb",
    "max_columns",
    "exact_fit_suggestions",
    "max_zoom_percent",
    "default_theme",
    "show_tool_calls",
    "providers",
]
STANDIN = ["scenario", "duration_seconds"]
SETTINGS = [
    *(("workspace", setting) for setting in WORKSPACE),
    *(("standin", setting) for setting in STANDIN),
    ("toolbox", "max_input_image_px"),
]


# A file that can be used


def test_a_valid_file_gives_every_setting(tmp_path: Path, scenario_folder: Path) -> None:
    settings = load(tmp_path, scenario_folder, valid())

    assert [accepted.id for accepted in settings.accepted_formats] == ["png", "jpeg"]
    assert settings.max_file_size_mb == 3
    assert settings.max_file_size_bytes == 3 * 1_048_576
    assert settings.max_columns == 40
    assert settings.exact_fit_suggestions == 0
    assert settings.max_zoom_percent == 100
    assert settings.default_theme == "light"
    assert settings.show_tool_calls is False
    assert [provider.id for provider in settings.providers] == ["first", "second"]
    assert [model.id for model in settings.providers[0].models] == ["first-small", "first-large"]
    assert settings.providers[0].models[0].description == "Quick"
    assert settings.providers[0].models[1].description is None
    assert settings.max_input_image_px == 4000
    assert settings.scenario == "sample"
    assert settings.duration_seconds == 0.5
    assert settings.path == tmp_path / "lightmaps.toml"


def test_an_accepted_format_carries_what_the_contract_shows(
    tmp_path: Path, scenario_folder: Path
) -> None:
    png, jpeg = load(tmp_path, scenario_folder, valid()).accepted_formats

    # The label and the extensions are the configured ones, in the configured order; only
    # the media type comes from the image library.
    assert (png.id, png.label, png.media_type) == ("png", "PNG", "image/png")
    assert png.extensions == (".png",)
    assert (jpeg.label, jpeg.media_type) == ("JPG", "image/jpeg")
    assert jpeg.extensions == (".jpg", ".jpeg")


def test_the_settings_cannot_be_changed(tmp_path: Path, scenario_folder: Path) -> None:
    settings = load(tmp_path, scenario_folder, valid())

    with pytest.raises(AttributeError):
        settings.max_columns = 1  # pyright: ignore[reportAttributeAccessIssue]
    with pytest.raises(AttributeError):
        settings.providers[0].name = "Other"  # pyright: ignore[reportAttributeAccessIssue]
    assert isinstance(settings.providers, tuple)
    assert isinstance(settings.providers[0].models, tuple)
    assert isinstance(settings.accepted_formats, tuple)


def test_a_model_is_found_by_its_id_with_its_provider(
    tmp_path: Path, scenario_folder: Path
) -> None:
    settings = load(tmp_path, scenario_folder, valid())

    found = settings.model("second-only")
    assert found is not None
    provider, model = found
    assert (provider.id, model.name) == ("second", "Only")
    assert settings.model("unknown") is None


def test_the_committed_file_loads(tmp_path: Path) -> None:
    document = tomllib.loads(COMMITTED.read_text(encoding="utf-8"))
    folder = tmp_path / "scenarios"
    folder.mkdir()
    (folder / f"{document['standin']['scenario']}.json").write_text("{}", encoding="utf-8")

    settings = config.load({config.CONFIG_VARIABLE: str(COMMITTED)}, folder)

    workspace = document["workspace"]
    megabytes = workspace["max_file_size_mb"]
    configured = workspace["accepted_formats"]
    assert [
        {"id": accepted.id, "label": accepted.label, "extensions": list(accepted.extensions)}
        for accepted in settings.accepted_formats
    ] == configured
    assert settings.max_file_size_bytes == megabytes * 1_048_576
    assert settings.max_columns == workspace["max_columns"]
    assert settings.exact_fit_suggestions == workspace["exact_fit_suggestions"]
    assert settings.max_zoom_percent == workspace["max_zoom_percent"]
    assert settings.default_theme == workspace["default_theme"]
    assert settings.show_tool_calls == workspace["show_tool_calls"]
    assert [
        (provider.id, provider.name, [(m.id, m.name, m.description) for m in provider.models])
        for provider in settings.providers
    ] == [
        (
            provider["id"],
            provider["name"],
            [(m["id"], m["name"], m.get("description")) for m in provider["models"]],
        )
        for provider in workspace["providers"]
    ]
    assert settings.max_input_image_px == document["toolbox"]["max_input_image_px"]
    assert settings.scenario == document["standin"]["scenario"]
    assert settings.duration_seconds == document["standin"]["duration_seconds"]


def test_other_tables_and_other_toolbox_settings_are_ignored(
    tmp_path: Path, scenario_folder: Path
) -> None:
    document = valid()
    document["toolbox"]["max_scale"] = 8
    document["another_service"] = {"anything": 1}

    assert load(tmp_path, scenario_folder, document).max_input_image_px == 4000


# The file itself


def test_the_variable_must_be_set(scenario_folder: Path) -> None:
    for environ in ({}, {config.CONFIG_VARIABLE: "  "}):
        with pytest.raises(config.ConfigError, match=r"\$LIGHTMAPS_CONFIG"):
            config.load(environ, scenario_folder)


def test_a_missing_file_is_named(tmp_path: Path, scenario_folder: Path) -> None:
    path = tmp_path / "absent.toml"

    with pytest.raises(config.ConfigError) as raised:
        config.load({config.CONFIG_VARIABLE: str(path)}, scenario_folder)

    assert str(path) in str(raised.value)
    assert "$LIGHTMAPS_CONFIG" in str(raised.value)


def test_a_file_that_is_not_toml_is_named(tmp_path: Path, scenario_folder: Path) -> None:
    path = tmp_path / "lightmaps.toml"
    path.write_text("[workspace\nmax_columns = ", encoding="utf-8")

    with pytest.raises(config.ConfigError) as raised:
        config.load({config.CONFIG_VARIABLE: str(path)}, scenario_folder)

    assert str(path) in str(raised.value)
    assert "TOML" in str(raised.value)


@pytest.mark.parametrize("table", ["workspace", "standin", "toolbox"])
def test_a_missing_table_is_named(tmp_path: Path, scenario_folder: Path, table: str) -> None:
    def change(document: Document) -> None:
        del document[table]

    message = refusal(tmp_path, scenario_folder, change)

    assert f"[{table}]" in message
    assert "missing" in message


# Missing and unknown settings


@pytest.mark.parametrize(("table", "setting"), SETTINGS)
def test_a_missing_setting_is_named(
    tmp_path: Path, scenario_folder: Path, table: str, setting: str
) -> None:
    message = refusal(tmp_path, scenario_folder, put(table, setting, MISSING))

    assert f"[{table}].{setting}" in message
    assert "missing" in message


@pytest.mark.parametrize("table", ["workspace", "standin"])
def test_an_unknown_setting_is_named(tmp_path: Path, scenario_folder: Path, table: str) -> None:
    message = refusal(tmp_path, scenario_folder, put(table, "max_colums", 60))

    assert f"[{table}].max_colums" in message
    assert "unknown" in message


# Mistyped settings: the wrong type of value


@pytest.mark.parametrize(
    ("table", "setting", "value"),
    [
        ("workspace", "accepted_formats", "png"),
        ("workspace", "accepted_formats", [1, 2]),
        ("workspace", "accepted_formats", ["png", "jpeg"]),
        ("workspace", "accepted_formats", [{"id": "png", "label": 1, "extensions": [".png"]}]),
        ("workspace", "accepted_formats", [{"id": "png", "label": "PNG", "extensions": ".png"}]),
        ("workspace", "accepted_formats", [{"id": "png", "label": "PNG"}]),
        ("workspace", "accepted_formats", [{"id": "png", "extensions": [".png"]}]),
        (
            "workspace",
            "accepted_formats",
            [{"id": "png", "label": "PNG", "extensions": [".png"], "mime": "image/png"}],
        ),
        ("workspace", "max_file_size_mb", "25"),
        ("workspace", "max_file_size_mb", 2.5),
        ("workspace", "max_file_size_mb", True),
        ("workspace", "max_columns", "60"),
        ("workspace", "max_columns", 60.0),
        ("workspace", "max_columns", True),
        ("workspace", "exact_fit_suggestions", "6"),
        ("workspace", "exact_fit_suggestions", 1.5),
        ("workspace", "max_zoom_percent", "800"),
        ("workspace", "max_zoom_percent", 800.5),
        ("workspace", "default_theme", 1),
        ("workspace", "default_theme", True),
        ("workspace", "show_tool_calls", "true"),
        ("workspace", "show_tool_calls", 1),
        ("workspace", "providers", "first"),
        ("workspace", "providers", ["first"]),
        ("standin", "scenario", 1),
        ("standin", "scenario", ["sample"]),
        ("standin", "duration_seconds", "30"),
        ("standin", "duration_seconds", True),
        ("toolbox", "max_input_image_px", "8192"),
        ("toolbox", "max_input_image_px", 8192.5),
        ("toolbox", "max_input_image_px", True),
    ],
)
def test_a_mistyped_setting_is_named(
    tmp_path: Path, scenario_folder: Path, table: str, setting: str, value: object
) -> None:
    message = refusal(tmp_path, scenario_folder, put(table, setting, value))

    assert f"[{table}].{setting}" in message


# Settings that break their rule


@pytest.mark.parametrize(
    ("table", "setting", "value"),
    [
        ("workspace", "accepted_formats", list[object]()),
        (
            "workspace",
            "accepted_formats",
            [{"id": "not-a-format", "label": "Other", "extensions": [".other"]}],
        ),
        ("workspace", "accepted_formats", [{"id": "PNG", "label": "PNG", "extensions": [".png"]}]),
        (
            "workspace",
            "accepted_formats",
            [
                {"id": "png", "label": "PNG", "extensions": [".png"]},
                {"id": "png", "label": "PNG", "extensions": [".png"]},
            ],
        ),
        ("workspace", "accepted_formats", [{"id": "png", "label": "", "extensions": [".png"]}]),
        (
            "workspace",
            "accepted_formats",
            [{"id": "png", "label": "PNG", "extensions": list[str]()}],
        ),
        ("workspace", "accepted_formats", [{"id": "png", "label": "PNG", "extensions": ["png"]}]),
        ("workspace", "accepted_formats", [{"id": "png", "label": "PNG", "extensions": [".PNG"]}]),
        ("workspace", "accepted_formats", [{"id": "png", "label": "PNG", "extensions": [".jpg"]}]),
        (
            "workspace",
            "accepted_formats",
            [{"id": "png", "label": "PNG", "extensions": [".png", ".png"]}],
        ),
        ("workspace", "max_file_size_mb", 0),
        ("workspace", "max_file_size_mb", -1),
        ("workspace", "max_columns", 0),
        ("workspace", "exact_fit_suggestions", -1),
        ("workspace", "max_zoom_percent", 99),
        ("workspace", "default_theme", "blue"),
        ("workspace", "default_theme", "Dark"),
        ("standin", "scenario", "absent"),
        ("standin", "scenario", ""),
        ("standin", "scenario", "../scenarios/sample"),
        ("standin", "duration_seconds", 0),
        ("standin", "duration_seconds", -1.5),
        ("toolbox", "max_input_image_px", 0),
    ],
)
def test_a_setting_that_breaks_its_rule_is_named(
    tmp_path: Path, scenario_folder: Path, table: str, setting: str, value: object
) -> None:
    message = refusal(tmp_path, scenario_folder, put(table, setting, value))

    assert f"[{table}].{setting}" in message


def test_the_boundary_values_are_accepted(tmp_path: Path, scenario_folder: Path) -> None:
    document = valid()
    document["workspace"] |= {
        "max_file_size_mb": 1,
        "max_columns": 1,
        "exact_fit_suggestions": 0,
        "max_zoom_percent": 100,
    }
    document["standin"]["duration_seconds"] = 30
    document["toolbox"]["max_input_image_px"] = 1

    settings = load(tmp_path, scenario_folder, document)

    assert settings.max_file_size_bytes == 1_048_576
    assert settings.duration_seconds == 30


def test_a_scenario_with_no_file_names_the_folder_too(
    tmp_path: Path, scenario_folder: Path
) -> None:
    message = refusal(tmp_path, scenario_folder, put("standin", "scenario", "absent"))

    assert "'absent'" in message
    assert str(scenario_folder) in message


# The providers


type Keys = tuple[str | int, ...]


def in_providers(keys: Keys, value: object) -> Change:
    """Sets, or with ``MISSING`` removes, what ``keys`` lead to inside the providers."""

    def change(document: Document) -> None:
        target: Any = document["workspace"]["providers"]
        for key in keys[:-1]:
            target = target[key]
        if value is MISSING:
            del target[keys[-1]]
        else:
            target[keys[-1]] = value

    return change


PROVIDER_FAULTS: dict[str, tuple[Keys, object]] = {
    "provider without id": ((0, "id"), MISSING),
    "provider without name": ((1, "name"), MISSING),
    "provider without models": ((0, "models"), MISSING),
    "model without id": ((0, "models", 1, "id"), MISSING),
    "model without name": ((0, "models", 0, "name"), MISSING),
    "empty provider id": ((0, "id"), ""),
    "empty provider name": ((0, "name"), ""),
    "provider name not text": ((0, "name"), 7),
    "models not a list": ((0, "models"), "small"),
    "empty model id": ((0, "models", 0, "id"), ""),
    "empty model name": ((0, "models", 0, "name"), ""),
    "empty description": ((0, "models", 0, "description"), ""),
    "description not text": ((0, "models", 0, "description"), 3),
    "unknown provider field": ((0, "key_present"), True),
    "unknown model field": ((1, "models", 0, "note"), "x"),
    "provider id used twice": ((1, "id"), "first"),
    "model id used twice in a provider": ((0, "models", 1, "id"), "first-small"),
    "model id used twice across providers": ((1, "models", 0, "id"), "first-small"),
}


@pytest.mark.parametrize("fault", PROVIDER_FAULTS)
def test_a_provider_that_breaks_its_rule_is_named(
    tmp_path: Path, scenario_folder: Path, fault: str
) -> None:
    keys, value = PROVIDER_FAULTS[fault]
    named = "[workspace].providers" + "".join(
        f"[{key}]" if isinstance(key, int) else f".{key}" for key in keys
    )

    message = refusal(tmp_path, scenario_folder, in_providers(keys, value))

    assert named in message


def test_every_fault_is_reported_at_once(tmp_path: Path, scenario_folder: Path) -> None:
    def change(document: Document) -> None:
        document["workspace"]["max_columns"] = 0
        del document["standin"]["duration_seconds"]

    message = refusal(tmp_path, scenario_folder, change)

    assert "[workspace].max_columns" in message
    assert "[standin].duration_seconds" in message


def test_a_format_the_image_library_does_not_know_is_named_with_those_it_does(
    tmp_path: Path, scenario_folder: Path
) -> None:
    unknown = [{"id": "tga2", "label": "Targa", "extensions": [".tga"]}]

    message = refusal(tmp_path, scenario_folder, put("workspace", "accepted_formats", unknown))

    assert "[workspace].accepted_formats[0].id" in message
    assert "'tga2'" in message
    assert "png" in message  # the formats that can be read are listed


def test_an_extension_of_another_format_is_named(tmp_path: Path, scenario_folder: Path) -> None:
    wrong = [{"id": "png", "label": "PNG", "extensions": [".png", ".jpg"]}]

    message = refusal(tmp_path, scenario_folder, put("workspace", "accepted_formats", wrong))

    assert "[workspace].accepted_formats[0].extensions[1]" in message
    assert "'.jpg'" in message
