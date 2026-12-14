"""Made-up files: Universal VTT documents and trace records, small enough to work by hand.

The records follow the committed record schema (specs/003-single-pass-trace/contracts/
trace-record.schema.json) and the documents the Universal VTT schema
(toolbox/contracts/uvtt.schema.json); tests/contract/ holds them to both. A test that needs a
faulty file starts from one of these and breaks it.
"""

import base64
import copy
import io
import json
from pathlib import Path
from typing import Any

from PIL import Image

type Json = dict[str, Any]
type XY = tuple[float, float]

COLUMNS, ROWS, CELL = 4, 3, 10
"""The made-up map: 4 by 3 cells of 10 pixels."""


def png(width: int, height: int, colour: tuple[int, int, int] = (40, 60, 80)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), colour).save(out, format="PNG")
    return out.getvalue()


def image_text(width: int = COLUMNS * CELL, height: int = ROWS * CELL, **kw: Any) -> str:
    return base64.b64encode(png(width, height, **kw)).decode("ascii")


def _point(xy: XY) -> Json:
    return {"x": xy[0], "y": xy[1]}


def uvtt(
    *,
    walls: list[list[XY]] | None = None,
    portals: list[tuple[XY, XY]] | None = None,
    lights: list[XY] | None = None,
    columns: float = COLUMNS,
    rows: float = ROWS,
    cell: int = CELL,
    origin: XY = (0, 0),
    image: str | None = None,
    confirmed: bool | None = None,
) -> Json:
    """A Universal VTT document, format 0.3, as Dungeondraft and the tracer write it."""
    document: Json = {
        "format": 0.3,
        "resolution": {
            "map_origin": _point(origin),
            "map_size": {"x": columns, "y": rows},
            "pixels_per_grid": cell,
        },
        "line_of_sight": [[_point(p) for p in line] for line in (walls or [])],
        "objects_line_of_sight": [],
        "portals": [
            {
                "position": _point(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)),
                "bounds": [_point(a), _point(b)],
                "rotation": 0.0,
                "closed": True,
                "freestanding": False,
            }
            for a, b in (portals or [])
        ],
        "environment": {"baked_lighting": True, "ambient_light": "ffffffff"},
        "lights": [
            {
                "position": _point(p),
                "range": 6.0,
                "intensity": 1.0,
                "color": "ffffffff",
                "shadows": True,
            }
            for p in (lights or [])
        ],
        "image": image if image is not None else image_text(),
    }
    if confirmed is not None:
        document["lightmap_tracer"] = {
            "grid": {"source": "given", "confirmed": confirmed, "confidence": None}
        }
    return document


def write_json(path: Path, document: Json) -> Path:
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


# --- Records ---------------------------------------------------------------------------

PRICES = {"input": "2.00", "cached_input": "0.10", "cache_write": "2.50", "output": "10.00"}


def model(model_id: str = "claude-sonnet", name: str = "Sonnet") -> Json:
    provider = model_id.split("-")[0].replace("claude", "anthropic")
    return {
        "id": model_id,
        "name": name,
        "provider": provider,
        "gen_ai.request.model": f"{model_id}-5-5",
    }


def trace_line(
    trace_id: str,
    *,
    version: str = "1.0.0",
    image: str = "castle_map.png",
    effort: str = "high",
    columns: int = COLUMNS,
    rows: int = ROWS,
    cell: int = CELL,
    team: Json | None = None,
) -> Json:
    """The first line. `team` adds what a 1.1.0 trace of the team carries."""
    line: Json = {
        "type": "trace",
        "record_version": version,
        "trace_id": trace_id,
        "started_at": "2026-12-14T09:00:00.000Z",
        "source": "screen",
        "model": model(),
        "map": {
            "file_name": image,
            "width_px": columns * cell,
            "height_px": rows * cell,
            "working_width_px": columns * cell,
            "working_height_px": rows * cell,
        },
        "grid": {
            "columns": columns,
            "rows": rows,
            "cell_size_px": cell,
            "crop_right_px": 0,
            "crop_bottom_px": 0,
        },
        "grid_measurement": {"status": "found", "source": "detected", "cell_size_px": cell},
        "settings": {
            "budget_cap": "1.00",
            "max_trace_seconds": 600,
            "provider_reasoning": False,
            "effort": effort,
            "prices": PRICES,
        },
    }
    if team is None:
        line["settings"]["step_limit"] = 80
    else:
        line["settings"]["team"] = {"review_rounds": 2}
        line.update(team)
    return line


def geometry(
    walls: list[tuple[XY, XY]] | None = None,
    portals: list[tuple[XY, XY]] | None = None,
    lights: list[XY] | None = None,
) -> Json:
    return {
        "walls": [
            {"id": f"w{i}", "a": _point(a), "b": _point(b)}
            for i, (a, b) in enumerate(walls or [], 1)
        ],
        "portals": [
            {"id": f"p{i}", "a": _point(a), "b": _point(b)}
            for i, (a, b) in enumerate(portals or [], 1)
        ],
        "lights": [{"id": f"l{i}", "position": _point(p)} for i, p in enumerate(lights or [], 1)],
    }


def summary_line(
    trace_id: str,
    *,
    ending: str = "completed",
    items: Json | None = None,
    failed_tiles: list[int] | None = None,
    elapsed: float = 123.5,
    cost: str = "0.380564",
) -> Json:
    """The last line, with a copy of `items` as its geometry, so a test may change it."""
    shown = copy.deepcopy(items) if items is not None else geometry()
    line: Json = {
        "type": "summary",
        "trace_id": trace_id,
        "ended_at": "2026-12-14T09:02:03.500Z",
        "ending": ending,
        "phases_reached": 5,
        "phases_total": 5,
        "steps": 12,
        "counts": {k: len(shown[k]) for k in ("walls", "portals", "lights")},
        "elapsed_seconds": elapsed,
        "cost": {"amount": cost, "currency": "USD"},
        "partial": ending != "completed",
        "reader_went_away": False,
        "geometry": shown,
    }
    if ending != "completed":
        line["partial_because"] = ending
    if failed_tiles is not None:
        line["failed_tiles"] = failed_tiles
    return line


ITEMS = geometry(
    walls=[((0, 0), (4, 0)), ((0, 0), (0, 3))],
    portals=[((1, 3), (2, 3))],
    lights=[(2.5, 1.5)],
)


def _role(name: str, role_model: Json, effort: str, tools: Any) -> Json:
    return {"name": name, "model": role_model, "effort": effort, "prices": PRICES, "tools": tools}


def single_agent_1_0_0() -> list[Json]:
    """A trace of the single agent, record version 1.0.0: no `agent`."""
    return [trace_line("single100"), summary_line("single100", items=ITEMS)]


def team_1_0_0_without_agent() -> list[Json]:
    """A trace of the team before version 1.1.0: it says nothing of the team (research R9)."""
    return [
        trace_line("team100", image="tavern_map_grid.png"),
        summary_line("team100", items=ITEMS, elapsed=300.25, cost="0.462058"),
    ]


def team_1_1_0_segmented() -> list[Json]:
    """A segmented trace of the team, version 1.1.0, its roles of two models; tile 2 failed."""
    sonnet, opus = model(), model("claude-opus", "Opus")
    team: Json = {
        "agent": "team",
        "segment_requested": True,
        "tiles": [
            {"number": 1, "x": 0, "y": 0, "width": 2, "height": 3, "scale": 2.0},
            {"number": 2, "x": 2, "y": 0, "width": 2, "height": 3, "scale": 2.0},
        ],
        "roles": {
            "orchestrator": _role(
                "Orchestrator", opus, "medium", {"brief": [], "final_check": ["crop_region"]}
            ),
            "walls": _role("Walls", sonnet, "high", ["crop_region", "detect_segments"]),
            "portals": _role("Portals", sonnet, "high", ["crop_region"]),
            "lights": _role("Light sources", sonnet, "high", ["crop_region"]),
            "reviewer": _role("Reviewer", opus, "medium", ["crop_region"]),
        },
        "candidates_handed_over": True,
    }
    return [
        trace_line("team110", version="1.1.0", effort="medium", team=team),
        summary_line("team110", items=ITEMS, failed_tiles=[2], cost="2.458811"),
    ]


def cancelled_without_summary() -> list[Json]:
    """A trace that ended before its summary was written: only its first line."""
    return [trace_line("cancelled")]


def summary_without_geometry() -> list[Json]:
    """A summary with no geometry. The schema requires it, so this one is not a valid record."""
    summary = summary_line("nogeometry")
    del summary["geometry"]
    return [trace_line("nogeometry"), summary]


VALID_RECORDS = {
    "single agent 1.0.0": single_agent_1_0_0,
    "team 1.0.0 without agent": team_1_0_0_without_agent,
    "team 1.1.0 segmented": team_1_1_0_segmented,
    "cancelled without summary": cancelled_without_summary,
}
"""The made-up records that follow the record schema, by name."""


def write_record(path: Path, lines: list[Json]) -> Path:
    path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    return path
