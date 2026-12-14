"""A made-up repository in a temporary folder: settings, references, and folders of traces.

Two maps of 4 by 3 cells of 10 pixels, castle and tavern, each with a reference of its own
image. The traces are the made-up records and exports of tests/made_up.py.
"""

from pathlib import Path
from typing import Any

from evaluation.config import CONFIG_VARIABLE, Settings, load
from tests.made_up import (
    COLUMNS,
    ROWS,
    XY,
    Json,
    geometry,
    image_text,
    summary_line,
    trace_line,
    uvtt,
    write_json,
    write_record,
)
from tests.support import evaluation_table, write_config

CASTLE_IMAGE = image_text(colour=(10, 20, 30))
TAVERN_IMAGE = image_text(colour=(90, 80, 70))
OTHER_IMAGE = image_text(colour=(1, 2, 3))
"""The image of no reference."""

# The castle: a wall along the top and down the right side, a door in the bottom, a light.
CASTLE_WALLS: list[tuple[XY, XY]] = [((0, 0), (4, 0)), ((4, 0), (4, 3))]
CASTLE_PORTALS: list[tuple[XY, XY]] = [((1, 3), (2, 3))]
CASTLE_LIGHTS: list[XY] = [(2.5, 1.5)]
CASTLE_ITEMS = geometry(CASTLE_WALLS, CASTLE_PORTALS, CASTLE_LIGHTS)
"""The castle's own items as a record holds them: a trace that got everything."""


def castle_document(**changed: Any) -> Json:
    """The castle as a Universal VTT document: its reference, or an export that got it all."""
    document: dict[str, Any] = {
        "walls": [[a, b] for a, b in CASTLE_WALLS],
        "portals": CASTLE_PORTALS,
        "lights": CASTLE_LIGHTS,
        "image": CASTLE_IMAGE,
        **changed,
    }
    return uvtt(**document)


def repository(root: Path) -> Path:
    """Write the configuration and the two references under `root`; the configuration's path."""
    table = evaluation_table()
    table["references_dir"] = str(root / "references")
    table["stages_file"] = str(root / "traces" / "stages.toml")
    table["results_dir"] = str(root / "results")
    for name, images in (("castle", ["castle_map"]), ("tavern", ["tavern_map_grid"])):
        table["maps"][name] = {
            "reference": f"{name}.dd2vtt",
            "images": images,
            "columns": COLUMNS,
            "rows": ROWS,
        }
    (root / "references").mkdir(parents=True, exist_ok=True)
    write_json(root / "references" / "castle.dd2vtt", castle_document())
    write_json(
        root / "references" / "tavern.dd2vtt", uvtt(walls=[[(0, 0), (0, 3)]], image=TAVERN_IMAGE)
    )
    return write_config(root, table)


def settings(root: Path) -> Settings:
    return load({CONFIG_VARIABLE: str(repository(root))})


def record(path: Path, trace_id: str, *, items: Json | None = CASTLE_ITEMS, **trace: Any) -> Path:
    """A record of the castle at `path`; `items` None leaves it without a summary."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [trace_line(trace_id, **trace)]
    if items is not None:
        lines.append(summary_line(trace_id, items=items))
    return write_record(path, lines)


def export(path: Path, **changed: Any) -> Path:
    """An export of the castle at `path`, with everything the reference has."""
    path.parent.mkdir(parents=True, exist_ok=True)
    return write_json(path, castle_document(**changed))
