"""Each model's JSON Schema equals the design schema in specs/001-agent-toolbox/contracts/schemas/.

The models were ported from the design draft without changing any schema. This test is the
proof: it regenerates every schema exactly as the draft's ``export`` did and compares the text.
"""

import json
from pathlib import Path

import pytest
from pydantic import BaseModel

import toolbox
from toolbox.models import CONTRACT_VERSION, TOOLS, ToolErrorBody

DESIGN_SCHEMAS = Path(__file__).resolve().parents[3] / "specs/001-agent-toolbox/contracts/schemas"


def _schema_text(name: str, model: type[BaseModel]) -> str:
    schema = model.model_json_schema()
    schema["$id"] = f"toolbox/{CONTRACT_VERSION}/{name}"
    return json.dumps(schema, indent=2, sort_keys=True) + "\n"


def _all_models() -> list[tuple[str, type[BaseModel]]]:
    pairs: list[tuple[str, type[BaseModel]]] = []
    for tool, (input_model, output_model) in TOOLS.items():
        pairs.append((f"{tool}.input", input_model))
        pairs.append((f"{tool}.output", output_model))
    pairs.append(("tool_error", ToolErrorBody))
    return pairs


def test_contract_version_is_the_package_version() -> None:
    assert CONTRACT_VERSION == toolbox.__version__ == "0.1.0"


def test_there_is_one_model_per_design_schema_and_no_other() -> None:
    names = {name for name, _ in _all_models()}
    files = {path.name.removesuffix(".json") for path in DESIGN_SCHEMAS.glob("*.json")}
    assert len(TOOLS) == 14
    assert len(files) == 29
    assert names == files


@pytest.mark.parametrize(("name", "model"), _all_models(), ids=[name for name, _ in _all_models()])
def test_model_schema_equals_design_schema(name: str, model: type[BaseModel]) -> None:
    expected = (DESIGN_SCHEMAS / f"{name}.json").read_text(encoding="utf-8")
    assert _schema_text(name, model) == expected
