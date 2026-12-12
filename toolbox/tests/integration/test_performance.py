"""Every tool on a 4000 by 4000 pixel map, timed through an MCP client (SC-012).

``propose_grids`` and ``detect_segments`` return within 10 seconds; ``crop_region``,
``overlay_grid`` and ``overlay_geometry`` within 5 seconds, since their time is dominated by
reading and writing the image; every other tool within 2 seconds. A time is the wall-clock
time of one ``call_tool`` from this process to the container and back, so it includes the
transport, as an agent sees it.

The map is generated: a sand-coloured texture with a grid of 80 pixel cells (50 by 50 cells),
ten by ten rooms of 5 by 5 cells drawn as thick walls, and a round tower. The geometry matches
the drawing: every room side cut into one-cell pieces, each a little off true so merging and
joining have work to do, one door in each side and one light in each room, about 1200 items,
more than any sample map. The point tools get 10000 points, the most they accept. Every image
tool works on the whole map at scale 1, the largest output the limits allow.

All 14 tools are called once each, in one test, and the time of each is printed in a table
before any limit is checked, so a slow tool does not hide the others.

The test is marked ``performance``, not ``integration``, so it runs alone
(``uv run pytest -m performance``) with no other test containers active.
"""

import time
from typing import Any, Final

import cv2
import pytest
from fastmcp import Client

from tests.integration.conftest import StartedToolbox
from tests.support.synth import INK, ImageArray, encode_png, grid_image, textured_image
from toolbox.registry import TOOLS

SIZE_PX: Final = 4000
CELL_PX: Final = 80
CELLS: Final = SIZE_PX // CELL_PX
ROOM_CELLS: Final = 5
WALL_PX: Final = 6
TOWER: Final = (2000, 2000, 280)
"""Centre x, centre y and radius of the round tower, in pixels."""
POINT_COUNT: Final = 10_000

pytestmark = pytest.mark.performance

LIMIT_S: Final = 10.0
IMAGE_LIMIT_S: Final = 5.0
FAST_LIMIT_S: Final = 2.0
SLOW_TOOLS: Final = frozenset({"propose_grids", "detect_segments"})
IMAGE_TOOLS: Final = frozenset({"crop_region", "overlay_grid", "overlay_geometry"})

GRID: Final = {
    "cell_size_px": CELL_PX,
    "origin_px": {"x_px": 0, "y_px": 0},
    "source": "given",
    "confirmed": True,
}


# ------------------------------------------------------------------------------ the map


def _jitter(index: int) -> float:
    """A small fixed offset, -0.03 to 0.03 of a cell, that differs from piece to piece."""
    return ((index * 7919) % 7 - 3) / 100


def _on_map(value: float) -> float:
    return min(max(value, 0.0), float(CELLS))


def map_geometry() -> dict[str, Any]:
    """The rooms' walls, doors and lights, in grid cells."""
    walls: list[dict[str, Any]] = []
    doors: list[dict[str, Any]] = []
    lights: list[dict[str, Any]] = []
    piece = 0
    for line in range(0, CELLS + 1, ROOM_CELLS):
        for step in range(CELLS):
            piece += 1
            along_a, along_b = step + _jitter(piece) / 2, step + 1 - _jitter(piece + 1) / 2
            across_a, across_b = _on_map(line + _jitter(piece)), _on_map(line + _jitter(piece + 2))
            for direction in ("h", "v"):
                if direction == "h":
                    a = {"x": _on_map(along_a), "y": across_a}
                    b = {"x": _on_map(along_b), "y": across_b}
                else:
                    a = {"x": across_a, "y": _on_map(along_a)}
                    b = {"x": across_b, "y": _on_map(along_b)}
                if step % ROOM_CELLS == 2:
                    doors.append({"id": f"d-{direction}{piece}", "a": a, "b": b, "state": "closed"})
                else:
                    walls.append({"id": f"w-{direction}{piece}", "a": a, "b": b})
    for row in range(CELLS // ROOM_CELLS):
        for column in range(CELLS // ROOM_CELLS):
            lights.append(
                {
                    "id": f"l-{row}-{column}",
                    "position": {
                        "x": column * ROOM_CELLS + ROOM_CELLS / 2,
                        "y": row * ROOM_CELLS + ROOM_CELLS / 2,
                    },
                    "range": 4,
                }
            )
    return {"unit": "grid", "walls": walls, "doors": doors, "lights": lights}


def map_image() -> ImageArray:
    """The texture, the grid, the room walls and the tower, drawn without antialiasing."""
    image = grid_image(SIZE_PX, SIZE_PX, CELL_PX, base=textured_image(SIZE_PX, SIZE_PX, seed=12))
    for line in range(0, CELLS + 1, ROOM_CELLS):
        at = min(line * CELL_PX, SIZE_PX - 1)
        cv2.line(image, (0, at), (SIZE_PX - 1, at), INK, WALL_PX, cv2.LINE_8)
        cv2.line(image, (at, 0), (at, SIZE_PX - 1), INK, WALL_PX, cv2.LINE_8)
    x, y, radius = TOWER
    cv2.circle(image, (x, y), radius, INK, WALL_PX, cv2.LINE_8)
    return image


def points_in_cells() -> list[dict[str, float]]:
    return [{"x": (i * 37 % 5000) / 100, "y": (i * 53 % 5000) / 100} for i in range(POINT_COUNT)]


def points_in_pixels() -> list[list[float]]:
    return [[(i * 37 % 40000) / 10, (i * 53 % 40000) / 10] for i in range(POINT_COUNT)]


def quadrants(geometry: dict[str, Any]) -> list[dict[str, Any]]:
    """Four areas of 26 by 26 cells that overlap by two cells in the middle of the map.

    An item goes into every area that holds both its ends (or its position), its identifier
    prefixed with the area's name, so the items in the overlap are found twice.
    """
    half, overlap = CELLS // 2, 1
    start = half - overlap
    corners = (("nw", 0, 0), ("ne", start, 0), ("sw", 0, start), ("se", start, start))
    areas: list[dict[str, Any]] = []
    for name, x0, y0 in corners:
        area: dict[str, float] = {
            "x": x0, "y": y0, "width": half + overlap, "height": half + overlap,
        }  # fmt: skip

        def inside(point: dict[str, float], area: dict[str, float] = area) -> bool:
            return (
                area["x"] <= point["x"] <= area["x"] + area["width"]
                and area["y"] <= point["y"] <= area["y"] + area["height"]
            )

        areas.append(
            {
                "area": area,
                "geometry": {
                    "unit": "grid",
                    "walls": [
                        {**w, "id": f"{name}:{w['id']}"}
                        for w in geometry["walls"]
                        if inside(w["a"]) and inside(w["b"])
                    ],
                    "doors": [
                        {**d, "id": f"{name}:{d['id']}"}
                        for d in geometry["doors"]
                        if inside(d["a"]) and inside(d["b"])
                    ],
                    "lights": [
                        {**light, "id": f"{name}:{light['id']}"}
                        for light in geometry["lights"]
                        if inside(light["position"])
                    ],
                },
            }
        )
    return areas


# ------------------------------------------------------------------------------- timing


async def _timed(client: Client[Any], tool: str, arguments: dict[str, Any]) -> tuple[float, Any]:
    started = time.perf_counter()
    result = await client.call_tool(tool, arguments, raise_on_error=False)
    elapsed = time.perf_counter() - started
    assert not result.is_error, f"{tool} failed: {result.content}"
    return elapsed, result.structured_content


def _limit(tool: str) -> float:
    if tool in SLOW_TOOLS:
        return LIMIT_S
    return IMAGE_LIMIT_S if tool in IMAGE_TOOLS else FAST_LIMIT_S


def _report(request: pytest.FixtureRequest, timings: dict[str, float]) -> None:
    lines = [
        f"SC-012 on a {SIZE_PX} by {SIZE_PX} pixel map, one call each through MCP:",
        f"  {'tool':<20} {'seconds':>8} {'limit':>6}",
    ]
    for tool, seconds in timings.items():
        verdict = "" if seconds <= _limit(tool) else "  OVER"
        lines.append(f"  {tool:<20} {seconds:8.3f} {_limit(tool):6.1f}{verdict}")
    writer = request.config.get_terminal_writer()
    writer.line()
    for line in lines:
        writer.line(line)


# -------------------------------------------------------------------------------- tests


async def test_every_tool_returns_within_its_limit_on_a_4000_pixel_map(
    toolbox: StartedToolbox, client: Client[Any], request: pytest.FixtureRequest
) -> None:
    image_id = toolbox.service.put(encode_png(map_image()), "img-", "png")
    geometry = map_geometry()
    whole_map = {"x_px": 0, "y_px": 0, "width_px": SIZE_PX, "height_px": SIZE_PX}

    timings: dict[str, float] = {}

    async def run(tool: str, arguments: dict[str, Any]) -> Any:
        timings[tool], output = await _timed(client, tool, arguments)
        return output

    found = await run("propose_grids", {"image_id": image_id})
    await run("overlay_grid", {"image_id": image_id, "grid": GRID})
    await run("crop_region", {"image_id": image_id, "region": whole_map, "scale": 1})
    await run("detect_segments", {"image_id": image_id, "grid": GRID})
    await run("overlay_geometry", {"image_id": image_id, "grid": GRID, "geometry": geometry})
    await run("convert_points", {"grid": GRID, "from_unit": "px", "points": points_in_pixels()})
    await run("snap_points", {"points": points_in_cells()})
    await run("merge_segments", {"geometry": geometry})
    await run("join_endpoints", {"geometry": geometry})
    await run(
        "clip_geometry", {"geometry": geometry, "area": {"x": 0, "y": 0, "width": 25, "height": 25}}
    )
    await run(
        "translate_geometry",
        {"geometry": geometry, "area_origin": {"x": 12, "y": 7}, "direction": "map_to_area"},
    )
    await run("combine_areas", {"areas": quadrants(geometry)})
    assembled = await run(
        "assemble_uvtt", {"image_id": image_id, "grid": GRID, "geometry": geometry}
    )
    validated = await run("validate_uvtt", {"document_id": assembled["document_id"]})

    _report(request, timings)

    assert set(timings) == {entry.name for entry in TOOLS}
    assert found["image_width_px"] == SIZE_PX
    assert validated["valid"] is True
    over = {tool: round(s, 3) for tool, s in timings.items() if s > _limit(tool)}
    assert not over, f"over the SC-012 limit: {over}"
