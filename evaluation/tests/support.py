"""Helpers the tests share: TOML written from a dict, and a valid `[evaluation]` table.

The table here is the tests' own, not the committed file: a test changes one setting of it
and sees what the command makes of that one change. That the committed file loads is a
test of its own (tests/unit/test_config.py).
"""

import copy
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from evaluation.config import Scoring
from evaluation.geometry import Piece, Point

type Table = dict[str, Any]


def _value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, int | float):
        return repr(value)
    if isinstance(value, list):
        return "[" + ", ".join(_value(v) for v in value) + "]"  # type: ignore[reportUnknownVariableType]
    raise TypeError(f"no TOML for {value!r}")


def toml(document: Mapping[str, Any]) -> str:
    """TOML for nested tables of strings, numbers, booleans and lists of them."""
    lines: list[str] = []

    def table(name: str, body: Mapping[str, Any]) -> None:
        plain = {k: v for k, v in body.items() if not isinstance(v, Mapping)}
        if name:
            lines.append(f"[{name}]")
        lines.extend(f"{k} = {_value(v)}" for k, v in plain.items())
        for key, sub in body.items():
            if isinstance(sub, Mapping):
                table(f"{name}.{key}" if name else key, sub)  # type: ignore[reportUnknownArgumentType]

    table("", document)
    return "\n".join(lines) + "\n"


def _look(color: str, width: int, dash: int, gap: int) -> Table:
    return {"color": color, "width_px": width, "dash_px": dash, "gap_px": gap}


VALID_EVALUATION: Table = {
    "wall_distance_cells": 0.25,
    "portal_distance_cells": 0.25,
    "portal_length_tolerance": 0.25,
    "light_distance_cells": 1.0,
    "blocked_share": 0.5,
    "walls_off_step_cells": 0.01,
    "overlap_tolerance_cells": 1e-9,
    "same_score_tolerance": 1e-9,
    "references_dir": "evaluation/references",
    "stages_file": "evaluation/traces/stages.toml",
    "results_dir": "docs/results/evaluation",
    "maps": {
        "castle": {
            "reference": "castle.dd2vtt",
            "images": ["castle_map"],
            "columns": 25,
            "rows": 25,
        },
        "tavern": {
            "reference": "tavern.dd2vtt",
            "images": ["tavern_map_grid", "tavern_map_no_grid"],
            "columns": 25,
            "rows": 25,
        },
    },
    "picture": {
        "format": "webp",
        "quality": 80,
        "cell_px": 40,
        "map_dim": 0.55,
        "casing": "#0b0d10",
        "portal_width_factor": 1.7,
        "light_radius_px": 9,
        "found": _look("#8fe0b4", 2, 0, 0),
        "missed": _look("#ffb4ab", 5, 0, 0),
        "right": _look("#4fc3f7", 3, 0, 0),
        "invented": _look("#ffd166", 3, 8, 4),
        "blocked": {"color": "#ffb4ab", "size_px": 14},
    },
}


def evaluation_table() -> Table:
    """A fresh copy of the valid table, for a test to change."""
    return copy.deepcopy(VALID_EVALUATION)


def write_config(folder: Path, evaluation: Mapping[str, Any], **other: Any) -> Path:
    """The configuration file with this `[evaluation]` and any other tables, in `folder`."""
    path = folder / "lightmaps.toml"
    path.write_text(toml({**other, "evaluation": evaluation}), encoding="utf-8")
    return path


def scoring(**changed: float) -> Scoring:
    """The scoring settings at the starting values of data-model.md section 1, or changed."""
    values: dict[str, float] = {
        "wall_distance_cells": 0.25,
        "portal_distance_cells": 0.25,
        "portal_length_tolerance": 0.25,
        "light_distance_cells": 1.0,
        "blocked_share": 0.5,
        "walls_off_step_cells": 0.01,
        "overlap_tolerance_cells": 1e-9,
        "same_score_tolerance": 1e-9,
    }
    return Scoring(**{**values, **changed})


def piece(ax: float, ay: float, bx: float, by: float) -> Piece:
    return Piece(Point(ax, ay), Point(bx, by))
