"""The live check of the model identifiers (FR-062; research R15). **Calls a real provider.**

Marked ``live``: it costs money, needs a key in the environment and is never in the default
run. Run it on request, from ``tracer/``, with the keys of ``.env`` in the environment::

    uv run pytest -m live -k identifiers -s

For each configured model whose provider's key is set, one call is made through the service's
own adapter, with the service's own tool definitions and the model's configured effort. The
model is shown the numbered first view of a sample map and asked for the cells of a feature
whose place is known. An answer that asks for the right region shows four things at once:
the identifier is one the provider offers, the model was shown the image, it called a tool
whose strict schema the provider accepted, and it read the numbered edges.

A second check settles the limit on requests with many images: a request with more than 20
pictures, each as large as the configuration allows any picture to be, is answered.

The date and the outcome of a run are written by hand in ``tracer/MODELS.md``. A model whose
provider has no key is skipped, and the skip says so.
"""

import io
import os
import tomllib
from pathlib import Path
from typing import Any, cast

import pytest
from PIL import Image

from tracer.adapters.base import ModelRequest, ModelTurn, Picture, UserEntry
from tracer.adapters.registry import ADAPTERS
from tracer.agent.actions import ToolRequest, offered_tools
from tracer.maps.images import numbered_view

pytestmark = pytest.mark.live

REPOSITORY = Path(__file__).resolve().parents[3]
CONFIGURATION: dict[str, Any] = tomllib.loads(
    (REPOSITORY / "config" / "lightmaps.toml").read_text(encoding="utf-8")
)
TRACER: dict[str, Any] = CONFIGURATION["tracer"]
SAMPLE_MAP = REPOSITORY / "toolbox" / "samples" / "maps" / "tavern_map_grid_no_light.png"
COLUMNS = ROWS = 25
CELL_PX = 70

# The red brick fireplace of the sample map, read from the picture by a person: it fills the
# cells from line 19 to line 21 across and from line 8 to a third of the way past line 9 down.
FEATURE = "the red brick fireplace"
LEFT, TOP, RIGHT, BOTTOM = 19.0, 8.0, 21.0, 9.33
WITHIN = 0.5
"""How far, in cells, each side of the region asked for may be from the feature's own."""

SYSTEM = (
    "You read battle maps. Positions are in grid cells: x to the right, y down, from the "
    "top-left corner of the map. The lines of the grid are numbered along all four edges of "
    "the picture, and a number is a coordinate."
)
QUESTION = (
    f"Find {FEATURE} on the map. Call crop_region once, with the region that covers it and "
    "nothing else, its sides on whole grid lines. Call no other tool."
)


def configured() -> list[Any]:
    """Every configured model with its provider: one check each."""
    return [
        pytest.param(provider["id"], model["id"], id=model["id"])
        for provider in CONFIGURATION["workspace"]["providers"]
        for model in provider["models"]
    ]


def key_of(provider_id: str) -> str:
    """The provider's key from the environment; the test is skipped without one."""
    variable: str = TRACER["providers"][provider_id]["key_variable"]
    key = os.environ.get(variable, "").strip()
    if not key:
        pytest.skip(f"${variable} is not set: {provider_id} is not checked")
    return key


def first_view() -> UserEntry:
    """The sample map as a trace first shows it: its grid drawn and its edges numbered."""
    with Image.open(SAMPLE_MAP) as image:
        image.load()
        view = numbered_view(image, COLUMNS, ROWS, CELL_PX, int(TRACER["model_image_max_px"]))
    out = io.BytesIO()
    view.image.save(out, format="PNG")
    assert not view.orientation_only
    return UserEntry(text=view.text, images=(Picture("image/png", out.getvalue()),))


def request_for(model_id: str, *entries: UserEntry) -> ModelRequest:
    model: dict[str, Any] = TRACER["models"][model_id]
    return ModelRequest(
        provider_model=model["provider_model"],
        system=SYSTEM,
        tools=offered_tools(),
        conversation=entries,
        effort=model["effort"],
        reasoning=False,
        max_output_tokens=int(TRACER["max_output_tokens"]),
        timeout_seconds=float(TRACER["model_call_timeout_seconds"]),
    )


async def ask(provider_id: str, model_id: str, *entries: UserEntry) -> ModelTurn:
    adapter = ADAPTERS[TRACER["providers"][provider_id]["adapter"]].build(key_of(provider_id))
    try:
        return await adapter.call(request_for(model_id, *entries))
    finally:
        await adapter.aclose()


def say(model_id: str, turn: ModelTurn, what: str) -> None:
    """One line for the person who writes MODELS.md (shown with ``-s``)."""
    used = turn.usage
    print(
        f"\n{model_id} ({TRACER['models'][model_id]['provider_model']}): {what}; tokens: "
        f"{used.input_tokens} input, {used.cached_input_tokens} cached, "
        f"{used.cache_write_tokens} cache write, {used.output_tokens} output"
    )


@pytest.mark.parametrize(("provider_id", "model_id"), configured())
async def test_the_identifier_is_offered_sees_an_image_calls_a_tool_and_reads_the_edges(
    provider_id: str, model_id: str
) -> None:
    turn = await ask(provider_id, model_id, first_view(), UserEntry(QUESTION))

    asked: list[ToolRequest] = [r for r in turn.tool_requests if r.name == "crop_region"]
    region: Any = asked[0].arguments.get("region") if asked else None
    say(model_id, turn, f"stop {turn.stop}, asked for {region}")
    assert turn.stop == "actions", "the model called no tool"
    assert len(asked) == 1, [r.name for r in turn.tool_requests]
    assert isinstance(region, dict), region
    sides = cast(dict[str, float], region)
    left, top = sides["x"], sides["y"]
    right, bottom = left + sides["width"], top + sides["height"]
    assert abs(left - LEFT) <= WITHIN, region
    assert abs(top - TOP) <= WITHIN, region
    assert abs(right - RIGHT) <= WITHIN, region
    assert BOTTOM - WITHIN <= bottom <= BOTTOM + 1, region


MANY = 21
"""One more than the number of images from which the provider's stricter limit applies."""


async def test_a_request_with_many_images_of_the_largest_size_is_answered() -> None:
    """Research R8 chose ``model_image_max_px`` to be within Anthropic's limit for requests
    with more than 20 images. Asked of the first configured model of that provider."""
    provider_id = "anthropic"
    model_id: str = next(
        provider["models"][0]["id"]
        for provider in CONFIGURATION["workspace"]["providers"]
        if provider["id"] == provider_id
    )
    side = int(TRACER["model_image_max_px"])
    with Image.open(SAMPLE_MAP) as image:
        image.load()
        # Pillow's stub leaves the type of ``resize`` partly unknown.
        largest = image.convert("RGB").resize((side, side))  # pyright: ignore[reportUnknownMemberType]
    out = io.BytesIO()
    largest.save(out, format="JPEG", quality=80)
    picture = Picture("image/jpeg", out.getvalue())
    entry = UserEntry(
        f"These are {MANY} copies of one map. Call finish, with a note saying how many "
        "pictures you were shown.",
        (picture,) * MANY,
    )

    turn = await ask(provider_id, model_id, entry)

    say(model_id, turn, f"{MANY} images of {side} px: stop {turn.stop}")
    assert turn.stop in ("actions", "end")
