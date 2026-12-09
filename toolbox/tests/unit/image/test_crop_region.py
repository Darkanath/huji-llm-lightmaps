"""crop_region: core.image.crop and tools.crop_region.run (FR-012, FR-013, FR-014, FR-009)."""

import math
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray
from pydantic import ValidationError

from tests.support import synth
from tests.unit.image.conftest import SAMPLE_MAP, decode, gradient, load_request
from toolbox import config
from toolbox.core import image as core
from toolbox.core.errors import (
    ImageNotFound,
    ImageTooLarge,
    ImageUnreadable,
    OutputTooLarge,
    RegionOutOfBounds,
)
from toolbox.models import CropRegionInput, CropRegionOutput, PixelRect
from toolbox.store import ids
from toolbox.store.images import ImageStore
from toolbox.tools import crop_region

MAP = gradient(300, 200)


def rect(x: float, y: float, w: float, h: float) -> PixelRect:
    return PixelRect(x_px=x, y_px=y, width_px=w, height_px=h)


# ------------------------------------------------------------------------------ core


def test_crop_at_scale_one_is_exactly_the_region() -> None:
    out = core.crop(MAP, rect(10, 20, 50, 30), 1)
    assert out.shape == (30, 50, 3)
    assert np.array_equal(out, MAP[20:50, 10:60])


def test_crop_of_the_whole_map_is_the_map() -> None:
    assert np.array_equal(core.crop(MAP, core.full_region(MAP), 1), MAP)
    assert core.full_region(MAP) == rect(0, 0, 300, 200)


def test_enlargement_repeats_each_map_pixel() -> None:
    out = core.crop(MAP, rect(10, 20, 50, 30), 3)
    assert out.shape == (90, 150, 3)
    assert np.array_equal(out, np.repeat(np.repeat(MAP[20:50, 10:60], 3, axis=0), 3, axis=1))


@pytest.mark.parametrize(
    ("region", "scale"),
    [
        (rect(10.5, 20.25, 33.3, 17.7), 2.5),
        (rect(0, 0, 7, 3), 1.5),
        (rect(299, 199, 1, 1), 8),
        (rect(3.9, 0, 10, 10), 1),
    ],
)
def test_each_output_pixel_shows_the_stated_map_pixel(region: PixelRect, scale: float) -> None:
    # data-model.md: output pixel (u, v) shows map pixel (x + u / scale, y + v / scale).
    out = core.crop(MAP, region, scale)
    height, width = out.shape[:2]
    assert width == math.ceil(region.width_px * scale)
    assert height == math.ceil(region.height_px * scale)
    for v in range(0, height, 3):
        for u in range(0, width, 3):
            x = math.floor(region.x_px + u / scale)
            y = math.floor(region.y_px + v / scale)
            assert out[v, u].tolist() == MAP[y, x].tolist(), (u, v)


def test_crop_keeps_transparency() -> None:
    rgba = np.zeros((10, 10, 4), dtype=np.uint8)
    rgba[:, :, 3] = 77
    out = core.crop(rgba, rect(2, 2, 4, 4), 2)
    assert out.shape == (8, 8, 4)
    assert (out[:, :, 3] == 77).all()


def test_crop_leaves_the_original_unchanged() -> None:
    original = MAP.copy()
    out = core.crop(MAP, rect(0, 0, 300, 200), 1)
    out[:] = 0
    assert np.array_equal(MAP, original)


# --------------------------------------------------------------------- region errors


@pytest.mark.parametrize(
    "region",
    [
        rect(251, 0, 50, 10),
        rect(0, 191, 10, 10),
        rect(0, 0, 300.5, 200),
        rect(300, 0, 1, 1),
        rect(0, 0, 301, 201),
    ],
)
def test_region_out_of_bounds_states_the_image_size(region: PixelRect) -> None:
    with pytest.raises(RegionOutOfBounds) as caught:
        core.crop(MAP, region, 1)
    body = caught.value.body()
    assert body.code == "region_out_of_bounds"
    assert body.field == "region"
    assert "300 by 200 pixels" in body.message
    assert body.accepted is not None
    assert "300" in body.accepted
    assert "200" in body.accepted


def test_region_touching_the_far_edges_is_inside() -> None:
    assert core.crop(MAP, rect(250, 150, 50, 50), 1).shape == (50, 50, 3)


@pytest.mark.parametrize("change", [{"width_px": 0}, {"height_px": 0}, {"x_px": -1}])
def test_empty_or_negative_region_is_invalid_input(change: dict[str, float]) -> None:
    fields = {"x_px": 0.0, "y_px": 0.0, "width_px": 10.0, "height_px": 10.0} | change
    with pytest.raises(ValidationError):
        CropRegionInput.model_validate({"image_id": "img-0123456789abcdef", "region": fields})


# --------------------------------------------------------------------- output limits


def test_output_too_large_states_the_largest_scale() -> None:
    big = synth.blank(600, 600)
    with pytest.raises(OutputTooLarge) as caught:
        core.crop(big, rect(0, 0, 600, 600), 8)
    body = caught.value.body()
    assert body.code == "output_too_large"
    assert body.field == "scale"
    assert "4800" in body.message
    assert body.accepted == "scale at most 6.826 for this region"
    # The stated scale works; just above it does not.
    assert core.crop(big, rect(0, 0, 600, 600), 6.826).shape == (4096, 4096, 3)
    with pytest.raises(OutputTooLarge):
        core.crop(big, rect(0, 0, 600, 600), 6.827)


def test_output_too_large_at_scale_one_asks_for_a_smaller_region() -> None:
    wide = synth.blank(config.MAX_OUTPUT_IMAGE_PX + 1, 2)
    with pytest.raises(OutputTooLarge) as caught:
        core.crop(wide, core.full_region(wide), 1)
    accepted = caught.value.body().accepted
    assert accepted is not None
    assert f"at most {config.MAX_OUTPUT_IMAGE_PX} pixels" in accepted


def test_largest_output_and_largest_scale_are_accepted() -> None:
    assert core.crop(synth.blank(512, 4), rect(0, 0, 512, 4), config.MAX_SCALE).shape == (
        32,
        config.MAX_OUTPUT_IMAGE_PX,
        3,
    )


@pytest.mark.parametrize("scale", [0.5, 0.999, config.MAX_SCALE + 0.5])
def test_scale_outside_one_to_eight_is_invalid_input(scale: float) -> None:
    with pytest.raises(ValidationError):
        CropRegionInput.model_validate(
            {"image_id": "img-0123456789abcdef", "region": rect(0, 0, 1, 1), "scale": scale}
        )


def test_scale_defaults_to_one() -> None:
    request = CropRegionInput(image_id="img-0123456789abcdef", region=rect(0, 0, 1, 1))
    assert request.scale == 1


# -------------------------------------------------------------- deterministic encoding


@pytest.mark.parametrize("channels", [3, 4])
def test_png_encoding_of_the_same_array_gives_the_same_bytes(channels: int) -> None:
    array = np.ascontiguousarray(gradient(123, 77)[:, :, [0, 1, 2, 0][:channels]])
    first = core.encode_png(array)
    core.encode_png(gradient(50, 50))  # an unrelated encoding in between changes nothing
    second = core.encode_png(array.copy())
    assert first == second
    assert first.startswith(b"\x89PNG\r\n\x1a\n")
    assert np.array_equal(core.decode(first), array)


def test_png_encoding_carries_no_metadata() -> None:
    data = core.encode_png(gradient(8, 8))
    for chunk in (b"tEXt", b"zTXt", b"iTXt", b"tIME", b"pHYs"):
        assert chunk not in data


def test_decode_gives_rgb_or_rgba() -> None:
    assert core.decode(core.encode_png(gradient(4, 4))).shape == (4, 4, 3)
    assert core.decode(synth.encode_png(gradient(4, 4))).dtype == np.uint8


# ------------------------------------------------------------------------------- run


def test_run_stores_the_crop_and_states_region_and_scale(
    store_root: Path, image_store: ImageStore, put_array: Callable[[NDArray[np.uint8]], str]
) -> None:
    source = put_array(MAP)
    request = CropRegionInput(image_id=source, region=rect(10, 20, 50, 30), scale=2)
    result = crop_region.run(request, store_root)
    assert isinstance(result, CropRegionOutput)
    assert result.image_id != source
    assert (result.width_px, result.height_px) == (100, 60)
    assert (result.region, result.scale) == (request.region, 2)
    stored = image_store.get(result.image_id)
    assert stored.format == "png"
    assert np.array_equal(decode(stored.data), core.crop(MAP, request.region, 2))


def test_run_gives_the_same_identifier_for_the_same_request(
    store_root: Path, put_array: Callable[[NDArray[np.uint8]], str]
) -> None:
    request = CropRegionInput(image_id=put_array(MAP), region=rect(1.5, 2, 30, 40), scale=3)
    first = crop_region.run(request, store_root)
    second = crop_region.run(request, store_root)
    assert first == second
    files = sorted((store_root / "images").iterdir())
    assert len(files) == 2


def test_run_leaves_the_original_unchanged(
    store_root: Path, image_store: ImageStore, put_array: Callable[[NDArray[np.uint8]], str]
) -> None:
    source = put_array(MAP)
    before = image_store.get(source).data
    crop_region.run(CropRegionInput(image_id=source, region=rect(0, 0, 300, 200)), store_root)
    assert image_store.get(source).data == before


def test_run_region_out_of_bounds_states_the_stored_image_size(
    store_root: Path, put_array: Callable[[NDArray[np.uint8]], str]
) -> None:
    request = CropRegionInput(image_id=put_array(MAP), region=rect(0, 0, 301, 10))
    with pytest.raises(RegionOutOfBounds, match="300 by 200 pixels"):
        crop_region.run(request, store_root)


def test_run_output_too_large(
    store_root: Path, put_array: Callable[[NDArray[np.uint8]], str]
) -> None:
    request = CropRegionInput(
        image_id=put_array(synth.blank(600, 600)), region=rect(0, 0, 600, 600), scale=8
    )
    with pytest.raises(OutputTooLarge) as caught:
        crop_region.run(request, store_root)
    assert caught.value.accepted == "scale at most 6.826 for this region"


def test_run_image_not_found(store_root: Path) -> None:
    request = CropRegionInput(image_id="img-0123456789abcdef", region=rect(0, 0, 1, 1))
    with pytest.raises(ImageNotFound):
        crop_region.run(request, store_root)


def test_run_image_unreadable(store_root: Path) -> None:
    damaged = synth.encode_png(MAP)[:100]
    identifier = ids.image_id(damaged)
    (store_root / "images").mkdir()
    (store_root / "images" / f"{identifier}.png").write_bytes(damaged)
    request = CropRegionInput(image_id=identifier, region=rect(0, 0, 1, 1))
    with pytest.raises(ImageUnreadable):
        crop_region.run(request, store_root)


def test_run_image_too_large(store_root: Path) -> None:
    data = synth.encode_png(synth.blank(config.MAX_INPUT_IMAGE_PX + 1, 1))
    identifier = ids.image_id(data)
    (store_root / "images").mkdir()
    (store_root / "images" / f"{identifier}.png").write_bytes(data)
    request = CropRegionInput(image_id=identifier, region=rect(0, 0, 1, 1))
    with pytest.raises(ImageTooLarge):
        crop_region.run(request, store_root)


def test_example_request_runs_on_the_sample_map(store_root: Path, image_store: ImageStore) -> None:
    sample_id = image_store.put(SAMPLE_MAP.read_bytes())
    request = CropRegionInput.model_validate(load_request("crop_region"))
    assert request.image_id == sample_id
    result = crop_region.run(request, store_root)
    assert result.region == request.region


def test_tool_module_describes_itself() -> None:
    assert crop_region.INPUT is CropRegionInput
    assert crop_region.OUTPUT is CropRegionOutput
    assert crop_region.WRITES_TO_STORE is True
    assert crop_region.DESCRIPTION.startswith("Cut a rectangle out of the map")
