"""The command line: one sub-command per registry entry, plus moving files in and out of the store
(research.md R12). Every tool call goes through ``invoke``, so its errors are invoke's."""

import json
from pathlib import Path
from typing import Any, Final

import pytest

from tests.conftest import SAMPLE_MAPS_DIR
from toolbox import cli, invoke, registry
from toolbox.models import ToolErrorBody
from toolbox.store.documents import DocumentStore
from toolbox.store.images import ImageStore
from toolbox.tools import snap_points

REQUESTS: Final = Path(__file__).resolve().parents[2] / "samples" / "requests"
TAVERN: Final = SAMPLE_MAPS_DIR / "tavern_map_grid.png"
FILE_COMMANDS: Final = frozenset({"import-image", "export-image", "export-document"})
LATER_COMMANDS: Final = frozenset({"serve", "catalogue", "export-contracts"})
"""Commands later tasks add; they are not tools."""

BAD_INPUTS: Final[dict[str, tuple[str, dict[str, Any]]]] = {
    "missing": ("snap_points", {"tolerance": 0.25}),
    "misspelt": ("snap_points", {"points": [{"x": 1, "y": 1}], "tolrance": 0.1}),
    "mistyped": ("snap_points", {"points": [{"x": 1, "y": 1}], "tolerance": "wide"}),
    "out_of_range": ("snap_points", {"points": [{"x": 1, "y": 1}], "tolerance": 5}),
    "duplicate_id": (
        "merge_segments",
        {
            "geometry": {
                "walls": [
                    {"id": "w1", "a": {"x": 0, "y": 0}, "b": {"x": 1, "y": 0}},
                    {"id": "w1", "a": {"x": 0, "y": 0}, "b": {"x": 1, "y": 0}},
                ]
            }
        },
    ),
    "image_not_found": (
        "crop_region",
        {
            "image_id": "img-0000000000000000",
            "region": {"x_px": 0, "y_px": 0, "width_px": 10, "height_px": 10},
        },
    ),
    "cell_size_missing": ("detect_segments", {"image_id": "img-0000000000000000"}),
}


def sample(name: str) -> dict[str, Any]:
    return json.loads((REQUESTS / f"{name}.json").read_text(encoding="utf-8"))


def write_request(directory: Path, arguments: object) -> Path:
    path = directory / "request.json"
    path.write_text(json.dumps(arguments), encoding="utf-8")
    return path


def run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = cli.main(argv)
    return code, capsys.readouterr().out


@pytest.fixture(autouse=True)
def data_dir(store_root: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv(invoke.DATA_DIR_VARIABLE, str(store_root))
    return store_root


# -------------------------------------------------------------------------------- commands


def test_there_is_one_sub_command_per_registry_entry() -> None:
    commands = set(cli.build_parser().commands)
    tools = commands - FILE_COMMANDS - LATER_COMMANDS
    assert tools == {entry.name for entry in registry.TOOLS}
    assert commands >= FILE_COMMANDS


def test_help_lists_every_tool(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as caught:
        cli.main(["--help"])
    assert caught.value.code == 0
    out = capsys.readouterr().out
    for entry in registry.TOOLS:
        assert entry.name in out


def test_each_tool_takes_input(capsys: pytest.CaptureFixture[str]) -> None:
    for entry in registry.TOOLS:
        with pytest.raises(SystemExit):
            cli.main([entry.name, "--help"])
        assert "--input" in capsys.readouterr().out


def test_a_tool_without_input_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as caught:
        cli.main(["snap_points"])
    assert caught.value.code == 2
    assert "--input" in capsys.readouterr().err


# ----------------------------------------------------------------------------------- tools


def test_a_tool_prints_its_output_as_json(
    tmp_path: Path, data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = sample("snap_points")
    code, out = run(["snap_points", "--input", str(write_request(tmp_path, arguments))], capsys)
    assert code == 0
    expected = invoke.invoke("snap_points", arguments, data_dir).model_dump(mode="json")
    assert json.loads(out) == expected


def test_a_tool_reads_the_store_named_by_the_environment(
    tmp_path: Path, data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ImageStore(data_dir).put(TAVERN.read_bytes())
    path = write_request(tmp_path, sample("propose_grids"))
    code, out = run(["propose_grids", "--input", str(path)], capsys)
    assert code == 0
    assert json.loads(out)["found"] is True


def test_data_dir_overrides_the_environment(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    other = tmp_path / "other"
    other.mkdir()
    ImageStore(other).put(TAVERN.read_bytes())
    path = write_request(tmp_path, sample("propose_grids"))
    code, out = run(["--data-dir", str(other), "propose_grids", "--input", str(path)], capsys)
    assert code == 0
    assert json.loads(out)["found"] is True


@pytest.mark.parametrize("case", sorted(BAD_INPUTS))
def test_an_error_prints_the_body_invoke_gives_and_exits_non_zero(
    case: str, tmp_path: Path, data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    name, arguments = BAD_INPUTS[case]
    code, out = run([name, "--input", str(write_request(tmp_path, arguments))], capsys)
    assert code == 1
    with pytest.raises(invoke.ToolFailed) as caught:
        invoke.invoke(name, arguments, data_dir)
    assert out.strip() == caught.value.text
    body = ToolErrorBody.model_validate_json(out)
    invalid = ("missing", "misspelt", "mistyped", "out_of_range")
    assert body.code == ("invalid_input" if case in invalid else case)


def test_an_input_file_that_is_not_json_is_invalid_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "request.json"
    path.write_text("{not json", encoding="utf-8")
    code, out = run(["snap_points", "--input", str(path)], capsys)
    assert code == 1
    body = ToolErrorBody.model_validate_json(out)
    assert body.code == "invalid_input"
    assert body.accepted is not None
    assert "JSON" in body.accepted


def test_a_missing_input_file_is_a_usage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as caught:
        cli.main(["snap_points", "--input", str(tmp_path / "absent.json")])
    assert caught.value.code == 2
    assert "absent.json" in capsys.readouterr().err


# ------------------------------------------------------------------------------ the store


def test_import_image_stores_the_file_and_prints_its_identifier(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = run(["import-image", str(TAVERN)], capsys)
    assert code == 0
    image_id = out.strip()
    assert image_id == sample("propose_grids")["image_id"]
    assert ImageStore(data_dir).get(image_id).data == TAVERN.read_bytes()


def test_import_image_refuses_a_file_that_is_not_an_image(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("not an image", encoding="utf-8")
    code, out = run(["import-image", str(path)], capsys)
    assert code == 1
    assert ToolErrorBody.model_validate_json(out).code == "image_unreadable"


def test_export_image_copies_the_stored_bytes(
    tmp_path: Path, data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    image_id = ImageStore(data_dir).put(TAVERN.read_bytes())
    target = tmp_path / "out.png"
    code, _ = run(["export-image", image_id, str(target)], capsys)
    assert code == 0
    assert target.read_bytes() == TAVERN.read_bytes()


def test_export_image_of_an_unknown_identifier_is_image_not_found(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = run(["export-image", "img-0000000000000000", str(tmp_path / "x.png")], capsys)
    assert code == 1
    assert ToolErrorBody.model_validate_json(out).code == "image_not_found"
    assert not (tmp_path / "x.png").exists()


def test_export_document_copies_the_stored_bytes(
    tmp_path: Path, data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = (SAMPLE_MAPS_DIR / "tavern_map_grid.dd2vtt").read_bytes()
    document_id = DocumentStore(data_dir).put(data)
    target = tmp_path / "tavern.dd2vtt"
    code, _ = run(["export-document", document_id, str(target)], capsys)
    assert code == 0
    assert target.read_bytes() == data


def test_export_document_of_an_unknown_identifier_is_document_not_found(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "x.dd2vtt"
    code, out = run(["export-document", "doc-0000000000000000", str(target)], capsys)
    assert code == 1
    assert ToolErrorBody.model_validate_json(out).code == "document_not_found"


def test_an_internal_error_prints_its_traceback_on_standard_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def explode(*_: object) -> None:
        raise RuntimeError("secret detail")

    monkeypatch.setattr(snap_points.core, "snap_points", explode)
    path = write_request(tmp_path, sample("snap_points"))
    assert cli.main(["snap_points", "--input", str(path)]) == 1
    captured = capsys.readouterr()
    assert ToolErrorBody.model_validate_json(captured.out).code == "internal_error"
    assert "secret detail" not in captured.out
    assert "RuntimeError: secret detail" in captured.err
