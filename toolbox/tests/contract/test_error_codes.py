"""Every error code a tool lists is one it can return: no stale codes.

For every tool and every code in its declared list (``registry`` entry ``errors``: the codes its
module declares plus those ``invoke`` adds), one request below makes ``invoke`` return that code.
The set of codes the requests below produce is the tool's list, so a code is listed only if a
request can produce it. A code returned but not listed is caught by the ``undeclared_error_codes``
fixture in ``tests/conftest.py``, in this and every other test.
"""

import dataclasses
import io
import json
import math
from pathlib import Path
from typing import Any, Final, get_args

import pytest
from PIL import Image

from tests.conftest import SAMPLE_MAPS_DIR
from toolbox import invoke, registry
from toolbox.models import ErrorCode
from toolbox.store import ids
from toolbox.store.images import ImageStore

REQUESTS: Final = Path(__file__).resolve().parents[2] / "samples" / "requests"
TAVERN: Final = SAMPLE_MAPS_DIR / "tavern_map_grid.png"
"""1750 by 1750 pixels: 25 cells of 70 pixels. The image every sample request names."""
UNREADABLE: Final = b"this is not an image"
MISSING_IMAGE: Final = "img-0000000000000000"
WALL: Final = {"id": "w1", "a": {"x": 1, "y": 1}, "b": {"x": 2, "y": 1}}


def _too_large_png() -> bytes:
    buffer = io.BytesIO()
    Image.new("L", (8193, 1)).save(buffer, format="PNG")
    return buffer.getvalue()


TOO_LARGE: Final = _too_large_png()


def sample(name: str, **changes: Any) -> dict[str, Any]:
    """The tool's sample request with top-level ``changes``; a value of ``...`` removes a key."""
    arguments = json.loads((REQUESTS / f"{name}.json").read_text(encoding="utf-8"))
    for key, value in changes.items():
        if value is ...:
            del arguments[key]
        else:
            arguments[key] = value
    return arguments


def grid_with(name: str, **changes: Any) -> dict[str, Any]:
    return {**sample(name)["grid"], **changes}


type Arguments = dict[str, Any]

# ------------------------------------------------------------------------------ the requests

IMAGE_TOOLS: Final = (
    "crop_region",
    "overlay_grid",
    "overlay_geometry",
    "propose_grids",
    "detect_segments",
    "assemble_uvtt",
)
REGION_TOOLS: Final = ("crop_region", "overlay_grid", "overlay_geometry", "detect_segments")
SCALED_TOOLS: Final = ("crop_region", "overlay_grid", "overlay_geometry")
GEOMETRY_TOOLS: Final = (
    "overlay_geometry",
    "merge_segments",
    "join_endpoints",
    "clip_geometry",
    "translate_geometry",
    "assemble_uvtt",
)


def _cases() -> dict[tuple[str, ErrorCode], Arguments]:
    cases: dict[tuple[str, ErrorCode], Arguments] = {}
    for entry in registry.TOOLS:
        # An argument no tool has: refused by validation, for every tool.
        cases[entry.name, "invalid_input"] = {**sample(entry.name), "no_such_argument": 1}
    for name in IMAGE_TOOLS:
        cases[name, "image_not_found"] = sample(name, image_id=MISSING_IMAGE)
        cases[name, "image_unreadable"] = sample(name, image_id=ids.image_id(UNREADABLE))
        cases[name, "image_too_large"] = sample(name, image_id=ids.image_id(TOO_LARGE))
    for name in REGION_TOOLS:
        region = {"x_px": 0, "y_px": 0, "width_px": 5000, "height_px": 100}
        cases[name, "region_out_of_bounds"] = sample(name, region=region)
    for name in SCALED_TOOLS:
        region = {"x_px": 0, "y_px": 0, "width_px": 1000, "height_px": 1000}
        cases[name, "output_too_large"] = sample(name, region=region, scale=8)
    for name in GEOMETRY_TOOLS:
        cases[name, "duplicate_id"] = sample(name, geometry={"walls": [WALL, WALL]})
    # Unique within each area, repeated across two: refused by core, not by validation.
    area = {"x": 0, "y": 0, "width": 5, "height": 5}
    cases["combine_areas", "duplicate_id"] = sample(
        "combine_areas",
        areas=[
            {"area": area, "geometry": {"walls": [WALL]}},
            {"area": {**area, "x": 5}, "geometry": {"walls": [WALL]}},
        ],
    )
    cases["detect_segments", "cell_size_missing"] = sample("detect_segments", grid=...)
    cases["assemble_uvtt", "grid_unconfirmed"] = sample(
        "assemble_uvtt", grid=grid_with("assemble_uvtt", confirmed=False)
    )
    cases["assemble_uvtt", "grid_not_exportable"] = sample(
        "assemble_uvtt", grid=grid_with("assemble_uvtt", cell_size_px=70.5)
    )
    outside = {"id": "w1", "a": {"x": 1, "y": 1}, "b": {"x": 30, "y": 1}}
    cases["assemble_uvtt", "geometry_out_of_bounds"] = sample(
        "assemble_uvtt", geometry={"walls": [outside]}
    )
    cases["validate_uvtt", "document_not_found"] = {"document_id": "doc-0000000000000000"}
    for entry in registry.TOOLS:
        cases[entry.name, "internal_error"] = sample(entry.name)  # with ``run`` made to fail
    return cases


CASES: Final = _cases()


@pytest.fixture
def root(store_root: Path) -> Path:
    """A store holding the tavern, an unreadable image and one too large to open."""
    ImageStore(store_root).put(TAVERN.read_bytes())
    images = store_root / "images"
    (images / f"{ids.image_id(UNREADABLE)}.png").write_bytes(UNREADABLE)
    (images / f"{ids.image_id(TOO_LARGE)}.png").write_bytes(TOO_LARGE)
    return store_root


def _break_run(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: object) -> None:
        raise RuntimeError("unexpected")

    broken = dataclasses.replace(registry.BY_NAME[name], run=fail)
    monkeypatch.setitem(registry.BY_NAME, name, broken)


# --------------------------------------------------------------------------------- the tests


@pytest.mark.parametrize(("name", "code"), sorted(CASES), ids=lambda value: str(value))
def test_each_listed_code_is_produced_by_a_request(
    name: str, code: ErrorCode, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if code == "internal_error":
        _break_run(name, monkeypatch)
    with pytest.raises(invoke.ToolFailed) as caught:
        invoke.invoke(name, CASES[name, code], root)
    assert caught.value.body.code == code
    assert caught.value.undeclared is False


@pytest.mark.parametrize("name", [entry.name for entry in registry.TOOLS])
def test_a_tool_lists_exactly_the_codes_its_requests_produce(name: str) -> None:
    produced = {code for tool, code in CASES if tool == name}
    assert set(registry.BY_NAME[name].errors) == produced


def test_each_list_is_in_the_order_of_the_error_codes() -> None:
    order: tuple[ErrorCode, ...] = get_args(ErrorCode)
    for entry in registry.TOOLS:
        assert list(entry.errors) == sorted(entry.errors, key=order.index), entry.name


def test_every_tool_can_return_invalid_input_and_internal_error() -> None:
    for entry in registry.TOOLS:
        assert {"invalid_input", "internal_error"} <= set(entry.errors), entry.name


def test_invoke_adds_the_codes_of_its_own_rules() -> None:
    assert invoke.added_codes("snap_points") == ("invalid_input", "internal_error")
    assert invoke.added_codes("detect_segments") == (
        "invalid_input",
        "cell_size_missing",
        "internal_error",
    )
    # GeometrySet's validator refuses a repeated identifier before the tool runs.
    assert invoke.added_codes("merge_segments") == (
        "invalid_input",
        "duplicate_id",
        "internal_error",
    )
    assert invoke.added_codes("combine_areas") == (
        "invalid_input",
        "duplicate_id",
        "internal_error",
    )


def test_the_list_combines_the_module_and_invoke() -> None:
    order: tuple[ErrorCode, ...] = get_args(ErrorCode)
    for entry in registry.TOOLS:
        combined = set(entry.tool_errors) | set(invoke.added_codes(entry.name))
        assert entry.errors == tuple(sorted(combined, key=order.index)), entry.name


def test_a_tool_module_declares_only_codes_its_run_raises() -> None:
    # Codes invoke adds are listed by invoke, not repeated by the module, except where the
    # tool's run raises the same code itself after validation.
    raised_by_run_too: dict[str, set[ErrorCode]] = {
        "translate_geometry": {"invalid_input"},
        "assemble_uvtt": {"invalid_input"},
        "combine_areas": {"duplicate_id"},
    }
    for entry in registry.TOOLS:
        overlap = set(entry.tool_errors) & set(invoke.added_codes(entry.name))
        assert overlap == raised_by_run_too.get(entry.name, set()), entry.name


def test_core_raises_invalid_input_for_translate_and_assemble(root: Path) -> None:
    # The two module-declared invalid_input codes come from core, after validation passed.
    tiny = {"id": "w1", "a": {"x": 1, "y": 1}, "b": {"x": 1, "y": 1.0000001}}
    with pytest.raises(invoke.ToolFailed) as caught:
        invoke.invoke(
            "translate_geometry", sample("translate_geometry", geometry={"walls": [tiny]}), root
        )
    assert caught.value.body.code == "invalid_input"
    assert caught.value.body.field == "geometry"
    light = {"id": "l1", "position": {"x": 3, "y": 3}, "range": math.inf}
    request = sample("assemble_uvtt", geometry={"lights": [light]})
    with pytest.raises(invoke.ToolFailed) as caught:
        invoke.invoke("assemble_uvtt", request, root)
    assert caught.value.body.code == "invalid_input"
    assert caught.value.body.field == "geometry.lights"
