"""The limits come from the shared configuration file, read once at startup.

``config.load`` is tested directly. That a changed setting changes what the toolbox refuses is
tested end to end: each case starts a new ``toolbox`` process, so the file is read at startup
exactly as the container reads it, and the models and tools are built from it.
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Final

import pytest

from tests.support import synth
from toolbox import config

SHARED_FILE: Final = Path(__file__).resolve().parents[3] / "config" / "lightmaps.toml"
PROGRAM: Final = "import sys; from toolbox.cli import main; sys.exit(main())"
WIDTH: Final = 300
HEIGHT: Final = 200


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "lightmaps.toml"
    path.write_text(text, encoding="utf-8")
    return path


# ---------------------------------------------------------------------------- load()


def test_without_a_file_every_setting_has_its_default() -> None:
    assert config.load({}) == config.DEFAULTS
    assert config.load({config.CONFIG_VARIABLE: ""}) == config.DEFAULTS


def test_the_suite_runs_at_the_defaults() -> None:
    # tests/__init__.py clears the variable, so every other test sees the data-model.md values.
    assert config.CONFIG_VARIABLE not in os.environ
    assert dict(config.DEFAULTS)["max_input_image_px"] == config.MAX_INPUT_IMAGE_PX


def test_the_file_overrides_only_the_settings_it_names(tmp_path: Path) -> None:
    path = write(tmp_path, "[toolbox]\nmax_input_image_px = 1000\nsnap_tolerance = 0.5\n")
    settings = config.load({config.CONFIG_VARIABLE: str(path)})
    assert settings["max_input_image_px"] == 1000
    assert settings["snap_tolerance"] == 0.5
    unchanged = {key: value for key, value in settings.items() if key in config.DEFAULTS}
    del unchanged["max_input_image_px"], unchanged["snap_tolerance"]
    assert all(value == config.DEFAULTS[key] for key, value in unchanged.items())


def test_other_services_tables_are_ignored(tmp_path: Path) -> None:
    path = write(tmp_path, '[agents]\nmodel = "x"\n\n[toolbox]\nmax_scale = 4\n')
    assert config.load({config.CONFIG_VARIABLE: str(path)})["max_scale"] == 4


def test_a_file_without_a_toolbox_table_gives_the_defaults(tmp_path: Path) -> None:
    path = write(tmp_path, '[agents]\nmodel = "x"\n')
    assert config.load({config.CONFIG_VARIABLE: str(path)}) == config.DEFAULTS


def test_a_bound_written_as_a_whole_number_may_be_set_to_a_fraction(tmp_path: Path) -> None:
    path = write(tmp_path, "[toolbox]\nmax_tolerance = 1.5\nmax_scale = 2.5\n")
    settings = config.load({config.CONFIG_VARIABLE: str(path)})
    assert (settings["max_tolerance"], settings["max_scale"]) == (1.5, 2.5)


def test_every_whole_number_setting_has_a_whole_default() -> None:
    assert set(config.DEFAULTS) >= config.WHOLE
    assert all(type(config.DEFAULTS[key]) is int for key in config.WHOLE)


def test_the_shared_file_lists_every_setting_and_loads() -> None:
    # The repository's file is the one Compose mounts. It may change any value, but it names
    # every setting, so it is the complete list of what can be configured. Only the [toolbox]
    # table is read: the tables after it belong to other services.
    whole = SHARED_FILE.read_text(encoding="utf-8")
    text = whole.split("[toolbox]\n", 1)[1].split("\n[", 1)[0]
    named = {line.lstrip("# ").split(" = ")[0] for line in text.splitlines() if " = " in line}
    assert named == set(config.DEFAULTS)
    config.load({config.CONFIG_VARIABLE: str(SHARED_FILE)})


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[toolbox]\nmax_input_px = 10\n", "no setting 'max_input_px'"),
        ('[toolbox]\nmax_scale = "4"\n', "max_scale must be a number"),
        ("[toolbox]\nmax_scale = true\n", "max_scale must be a number"),
        ("[toolbox]\nmax_input_image_px = 1000.5\n", "must be a whole number"),
        ("[toolbox]\nmax_output_image_px = 0\n", "must be greater than 0"),
        ("[toolbox]\nsnap_tolerance = -0.1\n", "must be greater than 0"),
        ("[toolbox]\nsnap_tolerance = 3\n", "snap_tolerance is 3, more than max_tolerance"),
        ("[toolbox]\nmax_candidates = 600\n", "more than largest_max_candidates"),
        ("[toolbox]\nmin_cell_px = 400\n", "min_cell_px is 400, more than max_cell_px"),
        ("[toolbox]\nmax_scale = 0.5\n", "max_scale is 0.5, less than 1"),
        ("toolbox = 3\n", "[toolbox] must be a table"),
        ("[toolbox\n", "not valid TOML"),
    ],
)
def test_a_bad_file_is_refused(tmp_path: Path, text: str, message: str) -> None:
    path = write(tmp_path, text)
    with pytest.raises(config.ConfigError) as caught:
        config.load({config.CONFIG_VARIABLE: str(path)})
    assert message in str(caught.value)


def test_a_missing_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(config.ConfigError, match="cannot be read"):
        config.load({config.CONFIG_VARIABLE: str(tmp_path / "absent.toml")})


# ------------------------------------------------- a changed setting changes the refusals


def toolbox(tmp_path: Path, settings: str | None, *argv: str, stdin: str = "") -> tuple[int, str]:
    """Run ``toolbox --data-dir <store> argv...`` in a new process; its exit code and output."""
    env = {key: value for key, value in os.environ.items() if key != config.CONFIG_VARIABLE}
    if settings is not None:
        env[config.CONFIG_VARIABLE] = str(write(tmp_path, settings))
    done = subprocess.run(
        [sys.executable, "-c", PROGRAM, "--data-dir", str(tmp_path / "store"), *argv],
        input=stdin,
        capture_output=True,
        text=True,
        env=env,
        cwd=tmp_path,
        check=False,
        timeout=60,
    )
    return done.returncode, done.stdout + done.stderr


@pytest.fixture
def map_file(tmp_path: Path) -> Path:
    path = tmp_path / "map.png"
    path.write_bytes(synth.encode_png(synth.textured_image(WIDTH, HEIGHT)))
    return path


@pytest.fixture
def image_id(tmp_path: Path, map_file: Path) -> str:
    """The map, imported with the default settings."""
    code, output = toolbox(tmp_path, None, "import-image", str(map_file))
    assert code == 0, output
    return output.strip()


def crop(tmp_path: Path, settings: str | None, image_id: str, scale: float) -> tuple[int, Any]:
    request = {
        "image_id": image_id,
        "region": {"x_px": 0, "y_px": 0, "width_px": 100, "height_px": 50},
        "scale": scale,
    }
    code, output = toolbox(
        tmp_path, settings, "crop_region", "--input", "-", stdin=json.dumps(request)
    )
    return code, json.loads(output.splitlines()[0])


def test_max_input_image_px_changes_which_images_are_refused(
    tmp_path: Path, map_file: Path, image_id: str
) -> None:
    assert crop(tmp_path, None, image_id, 1)[0] == 0
    smaller = f"[toolbox]\nmax_input_image_px = {WIDTH - 1}\n"

    code, output = toolbox(tmp_path, smaller, "import-image", str(map_file))
    assert code == 1
    assert json.loads(output.splitlines()[0])["code"] == "image_too_large"
    assert f"at most {WIDTH - 1} pixels" in output

    # An image already in the store is checked again when a tool reads it.
    code, error = crop(tmp_path, smaller, image_id, 1)
    assert code == 1
    assert error["code"] == "image_too_large"


def test_max_scale_changes_the_largest_accepted_scale(tmp_path: Path, image_id: str) -> None:
    assert crop(tmp_path, None, image_id, 3)[0] == 0
    code, error = crop(tmp_path, "[toolbox]\nmax_scale = 2\n", image_id, 3)
    assert code == 1
    assert error["code"] == "invalid_input"
    assert error["field"] == "scale"
    assert "at most 2" in error["accepted"]


def test_max_output_image_px_changes_which_enlargements_are_refused(
    tmp_path: Path, image_id: str
) -> None:
    assert crop(tmp_path, None, image_id, 3)[0] == 0
    code, error = crop(tmp_path, "[toolbox]\nmax_output_image_px = 250\n", image_id, 3)
    assert code == 1
    assert error["code"] == "output_too_large"
    assert "more than 250 on its longer side" in error["message"]


def test_the_advertised_schemas_follow_the_settings(tmp_path: Path) -> None:
    out = tmp_path / "schemas"
    code, output = toolbox(
        tmp_path,
        "[toolbox]\nmax_scale = 2\nlargest_max_candidates = 100\nsnap_tolerance = 0.125\n",
        "export-contracts",
        "--output",
        str(out),
    )
    assert code == 0, output
    crop_schema = json.loads((out / "crop_region.input.json").read_text(encoding="utf-8"))
    assert crop_schema["properties"]["scale"]["maximum"] == 2
    detect = json.loads((out / "detect_segments.input.json").read_text(encoding="utf-8"))
    assert detect["properties"]["max_candidates"]["maximum"] == 100
    snap = json.loads((out / "snap_points.input.json").read_text(encoding="utf-8"))
    assert snap["properties"]["tolerance"]["default"] == 0.125
    assert snap["properties"]["tolerance"]["description"] == "Default 0.125 of a cell."


def test_a_bad_file_stops_the_toolbox_at_startup(tmp_path: Path) -> None:
    code, output = toolbox(tmp_path, "[toolbox]\nmax_scael = 2\n", "catalogue")
    assert code != 0
    assert "ConfigError" in output
    assert "no setting 'max_scael'" in output
