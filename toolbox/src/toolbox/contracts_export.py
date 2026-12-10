"""Generates the committed JSON Schemas, ``toolbox/contracts/schemas/``, from the models.

Nothing in that directory is written by hand. There is one file per tool input and output,
``<tool>.input.json`` and ``<tool>.output.json``, and one for the error body,
``tool_error.json``. Each is the model's own ``model_json_schema()``, exactly as the server
advertises it, written with two-space indentation, every object's keys sorted and a final
newline, so the same models always give the same bytes.
"""

import json
from pathlib import Path
from typing import Final

from toolbox.models import TOOLS, Model, ToolErrorBody

SCHEMAS_DIR: Final = Path(__file__).resolve().parents[2] / "contracts" / "schemas"
"""``toolbox/contracts/schemas/``, where the committed schemas live."""


def schemas() -> dict[str, str]:
    """Every schema file's text, by file name, in sorted order of name."""
    files = {
        f"{tool}.{kind}.json": _text(model)
        for tool, (input_model, output_model) in TOOLS.items()
        for kind, model in (("input", input_model), ("output", output_model))
    }
    files["tool_error.json"] = _text(ToolErrorBody)
    return dict(sorted(files.items()))


def export(directory: Path = SCHEMAS_DIR) -> list[Path]:
    """Write every schema file to ``directory``, creating it if needed; return the paths."""
    directory.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, text in schemas().items():
        path = directory / name
        path.write_text(text, encoding="utf-8")
        written.append(path)
    return written


def _text(model: type[Model]) -> str:
    return json.dumps(model.model_json_schema(), indent=2, sort_keys=True) + "\n"
