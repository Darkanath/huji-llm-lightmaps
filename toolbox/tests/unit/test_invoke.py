"""``invoke``: the one entry point both adapters call (plan.md "Errors").

Given a tool name and raw arguments, it validates them, runs the tool and returns its output.
Every failure becomes the standard error body (``tool_error.json``), so the command line and the
server cannot report the same failure differently.
"""

import json
import logging
import re
from pathlib import Path
from typing import Any, Final

import numpy as np
import pytest

from tests.conftest import SAMPLE_MAPS_DIR
from toolbox import invoke
from toolbox.core import geometry as core_geometry
from toolbox.core.errors import INTERNAL_ERROR_MESSAGE, CellSizeMissing
from toolbox.models import SnapPointsInput, SnapPointsOutput, ToolErrorBody
from toolbox.tools import snap_points

REQUESTS: Final = Path(__file__).resolve().parents[2] / "samples" / "requests"
TAVERN: Final = SAMPLE_MAPS_DIR / "tavern_map_grid.png"
MISSING_IMAGE: Final = "img-0000000000000000"
CATALOGUE_CELL_SIZE_REMEDY: Final = (
    "Resolve a cell size first (detect it with propose_grids, estimate it, or ask the user), "
    "then call again."
)
PIXEL_TOLERANCE: Final = re.compile(r"pixel[s]? tolerance|tolerance in pixels|_px.*tolerance")


def request(name: str) -> dict[str, Any]:
    return json.loads((REQUESTS / f"{name}.json").read_text(encoding="utf-8"))


def failure(name: str, arguments: object, root: Path) -> ToolErrorBody:
    with pytest.raises(invoke.ToolFailed) as caught:
        invoke.invoke(name, arguments, root)
    body = caught.value.body
    assert not PIXEL_TOLERANCE.search(body.model_dump_json().lower())  # FR-054
    return body


@pytest.fixture
def tavern_root(store_root: Path) -> Path:
    """A store holding the tavern map, the image the sample requests name."""
    images = store_root / "images"
    images.mkdir()
    image_id = request("detect_segments")["image_id"]
    (images / f"{image_id}.png").write_bytes(TAVERN.read_bytes())
    return store_root


# ---------------------------------------------------------------------------------- success


def test_valid_arguments_run_the_tool_and_return_its_output(store_root: Path) -> None:
    arguments = request("snap_points")
    output = invoke.invoke("snap_points", arguments, store_root)
    assert isinstance(output, SnapPointsOutput)
    assert output == snap_points.run(SnapPointsInput.model_validate(arguments), store_root)


def test_omitted_arguments_take_their_defaults(store_root: Path) -> None:
    output = invoke.invoke("snap_points", {"points": [{"x": 2.1, "y": 3.05}]}, store_root)
    assert isinstance(output, SnapPointsOutput)
    assert output.results[0].snapped


def test_a_tool_that_reads_the_store_reads_it_under_the_given_root(tavern_root: Path) -> None:
    output = invoke.invoke("detect_segments", request("detect_segments"), tavern_root)
    assert output.model_dump()["candidates"]


# ------------------------------------------------------------------------- typed core errors


def test_a_typed_core_error_becomes_its_body(store_root: Path) -> None:
    region = {"x_px": 0, "y_px": 0, "width_px": 10, "height_px": 10}
    arguments = {"image_id": MISSING_IMAGE, "region": region}
    body = failure("crop_region", arguments, store_root)
    assert body.code == "image_not_found"
    assert body.field == "image_id"
    assert MISSING_IMAGE in body.message
    assert body.remedy == "Use an identifier returned by a tool or by the upload"


def test_a_validation_error_carrying_an_error_code_keeps_that_code(store_root: Path) -> None:
    wall = {"a": {"x": 0, "y": 0}, "b": {"x": 1, "y": 0}}
    arguments = {"geometry": {"walls": [{"id": "w1", **wall}, {"id": "w1", **wall}]}}
    body = failure("merge_segments", arguments, store_root)
    assert body.code == "duplicate_id"
    assert body.field == "geometry"
    assert "'w1'" in body.message
    assert body.remedy == "Make identifiers unique"


def test_grid_unconfirmed_never_mentions_the_override(tavern_root: Path) -> None:
    arguments = request("assemble_uvtt")
    arguments["grid"]["confirmed"] = False
    body = failure("assemble_uvtt", arguments, tavern_root)
    assert body.code == "grid_unconfirmed"
    assert "allow_unconfirmed_grid" not in body.model_dump_json()  # FR-056


# ---------------------------------------------------------------------------- invalid input


def test_a_missing_argument_is_named_with_what_is_accepted(store_root: Path) -> None:
    body = failure("snap_points", {"tolerance": 0.25}, store_root)
    assert body.code == "invalid_input"
    assert body.field == "points"
    assert "required" in body.message
    assert body.accepted is not None
    assert "list" in body.accepted
    assert body.remedy == "Correct the named field"


def test_a_misspelt_argument_is_named_and_the_accepted_names_listed(store_root: Path) -> None:
    body = failure("snap_points", {"points": [{"x": 1, "y": 1}], "tolrance": 0.1}, store_root)
    assert body.code == "invalid_input"
    assert body.field == "tolrance"
    assert "tolrance" in body.message
    assert body.accepted is not None
    for name in ("unit", "points", "targets", "tolerance"):
        assert name in body.accepted


def test_a_mistyped_argument_is_named_with_what_is_accepted(store_root: Path) -> None:
    body = failure("snap_points", {"points": [{"x": 1, "y": 1}], "tolerance": "wide"}, store_root)
    assert body.code == "invalid_input"
    assert body.field == "tolerance"
    assert body.accepted is not None
    assert "number" in body.accepted


def test_an_out_of_range_argument_is_named_with_its_range(store_root: Path) -> None:
    body = failure("snap_points", {"points": [{"x": 1, "y": 1}], "tolerance": 5}, store_root)
    assert body.code == "invalid_input"
    assert body.field == "tolerance"
    assert body.accepted is not None
    assert "greater than 0" in body.accepted
    assert "at most 2" in body.accepted
    assert "cell" in body.accepted


def test_a_nested_value_is_named_by_its_path(store_root: Path) -> None:
    arguments = {"points": [{"x": 1, "y": 1}, {"x": "left", "y": 1}]}
    body = failure("snap_points", arguments, store_root)
    assert body.code == "invalid_input"
    assert body.field == "points[1].x"
    assert body.accepted is not None
    assert "number" in body.accepted


def test_a_misspelt_nested_field_lists_the_fields_of_its_object(store_root: Path) -> None:
    body = failure("snap_points", {"points": [{"x": 1, "why": 1}]}, store_root)
    assert body.code == "invalid_input"
    assert body.field == "points[0].why"
    assert body.accepted is not None
    assert "x" in body.accepted


def test_a_value_outside_a_fixed_set_lists_the_set(store_root: Path) -> None:
    arguments = {"points": [{"x": 1, "y": 1}], "targets": ["corner"]}
    body = failure("snap_points", arguments, store_root)
    assert body.code == "invalid_input"
    assert body.field == "targets[0]"
    assert body.accepted is not None
    for target in ("intersection", "edge", "centre"):
        assert target in body.accepted


def test_arguments_that_are_not_an_object_are_refused(store_root: Path) -> None:
    body = failure("snap_points", [1, 2, 3], store_root)
    assert body.code == "invalid_input"
    assert body.accepted is not None
    assert "object" in body.accepted


def test_a_rule_a_schema_cannot_hold_is_reported_with_its_reason(store_root: Path) -> None:
    wall = {"id": "w1", "a": {"x": 1, "y": 1}, "b": {"x": 1, "y": 1}}
    arguments = {"geometry": {"walls": [wall]}}
    body = failure("merge_segments", arguments, store_root)
    assert body.code == "invalid_input"
    assert body.field == "geometry.walls[0]"
    assert "zero length" in body.message
    assert not body.message.startswith("Value error")


# ------------------------------------------------------------------------- cell size missing


@pytest.mark.parametrize("grid", ["omitted", None])
def test_detect_segments_without_a_grid_is_cell_size_missing(
    tavern_root: Path, grid: str | None
) -> None:
    arguments = request("detect_segments")
    if grid == "omitted":
        del arguments["grid"]
    else:
        arguments["grid"] = grid
    body = failure("detect_segments", arguments, tavern_root)
    assert body.code == "cell_size_missing"
    assert body.field == "grid"
    assert body.remedy == CATALOGUE_CELL_SIZE_REMEDY  # FR-054


def test_cell_size_missing_is_the_body_core_gives(tavern_root: Path) -> None:
    arguments = request("detect_segments")
    del arguments["grid"]
    body = failure("detect_segments", arguments, tavern_root)
    with pytest.raises(CellSizeMissing) as caught:
        core_geometry.detect_segments(np.zeros((4, 4, 3), dtype=np.uint8), None)
    assert body == caught.value.body()


def test_other_tools_report_a_missing_grid_as_invalid_input(store_root: Path) -> None:
    body = failure("convert_points", {"from_unit": "px", "points": [[1, 2]]}, store_root)
    assert body.code == "invalid_input"
    assert body.field == "grid"


# -------------------------------------------------------------------------- internal errors


def test_an_unexpected_exception_is_internal_error_with_no_detail(
    store_root: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def explode(*_: object) -> None:
        raise RuntimeError("secret detail /data/images")

    monkeypatch.setattr(snap_points.core, "snap_points", explode)
    caplog.set_level(logging.DEBUG)
    with pytest.raises(invoke.ToolFailed) as caught:
        invoke.invoke("snap_points", request("snap_points"), store_root)
    assert caught.value.body == ToolErrorBody(
        code="internal_error",
        message=INTERNAL_ERROR_MESSAGE,
        remedy="Report it; retrying will not help",
    )
    assert "secret detail" not in caught.value.text
    # The traceback travels beside the body, for the adapter's one record of the call
    # (research.md R13); invoke itself logs nothing.
    assert caught.value.detail is not None
    assert "RuntimeError: secret detail /data/images" in caught.value.detail
    assert caplog.records == []


def test_only_an_internal_error_carries_a_traceback(store_root: Path) -> None:
    with pytest.raises(invoke.ToolFailed) as caught:
        invoke.invoke("snap_points", {"tolerance": 5}, store_root)
    assert caught.value.detail is None


def test_failed_gives_the_same_body_as_failure() -> None:
    error = RuntimeError("boom")
    assert invoke.failed("snap_points", error).body == invoke.failure("snap_points", error)


# ------------------------------------------------------------------------------ error text


def test_the_error_text_is_the_body_as_json(store_root: Path) -> None:
    with pytest.raises(invoke.ToolFailed) as caught:
        invoke.invoke("snap_points", {}, store_root)
    text = caught.value.text
    assert ToolErrorBody.model_validate_json(text) == caught.value.body
    assert invoke.error_text(caught.value.body) == text


def test_failure_maps_any_exception_the_same_way_invoke_does(store_root: Path) -> None:
    # The server's middleware hands exceptions raised outside ``invoke`` to ``failure``.
    with pytest.raises(invoke.ToolFailed) as caught:
        invoke.invoke("snap_points", {"tolerance": 5, "points": [{"x": 0, "y": 0}]}, store_root)
    try:
        SnapPointsInput.model_validate({"tolerance": 5, "points": [{"x": 0, "y": 0}]})
    except Exception as exc:
        assert invoke.failure("snap_points", exc) == caught.value.body
    else:
        pytest.fail("the model accepted an out-of-range tolerance")
