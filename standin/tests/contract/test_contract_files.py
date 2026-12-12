"""The contract's files: the models are current, the files are valid, the examples parse.

Nothing here needs a running stand-in (specs/002-ui-workspace/research.md R5).
"""

import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from openapi_spec_validator import validate
from pydantic import ValidationError

from standin import cli
from standin.contract.models import Model, TraceEvent

CONTRACT_DIR = Path(__file__).resolve().parents[3] / "contracts" / "workspace" / "v1"
SCHEMA_FILES = sorted((CONTRACT_DIR / "schemas").glob("*.schema.json"))
EXAMPLE_FILES = sorted((CONTRACT_DIR / "examples").glob("*.jsonl"))
EXAMPLE_LINES = [
    pytest.param(line, id=f"{path.name}:{number}")
    for path in EXAMPLE_FILES
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
    if line.strip()
]


def read_json(path: Path) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return document


def test_the_committed_models_are_current(capsys: pytest.CaptureFixture[str]) -> None:
    status = cli.main(["contract", "--check"])

    assert capsys.readouterr().err == ""
    assert status == 0


def test_the_check_names_a_stale_file_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    stale = tmp_path / "models.py"
    stale.write_text("# not what the schemas say\n", encoding="utf-8")
    monkeypatch.setattr(cli, "MODELS_FILE", stale)

    status = cli.main(["contract", "--check"])

    assert status == 1
    assert str(stale) in capsys.readouterr().err
    assert stale.read_text(encoding="utf-8") == "# not what the schemas say\n"


def test_the_models_say_they_are_generated() -> None:
    assert "Generated, do not edit" in cli.MODELS_FILE.read_text(encoding="utf-8")


def test_the_contract_has_both_schema_files_and_examples() -> None:
    assert [path.name for path in SCHEMA_FILES] == ["api.schema.json", "events.schema.json"]
    assert {path for path in SCHEMA_FILES} == {cli.API_SCHEMA, cli.EVENTS_SCHEMA}
    assert EXAMPLE_FILES
    assert EXAMPLE_LINES


def test_the_openapi_document_is_valid() -> None:
    # The folder is the base address, so references into the schema files resolve.
    validate(read_json(CONTRACT_DIR / "openapi.json"), base_uri=f"{CONTRACT_DIR.as_uri()}/")


def test_the_openapi_document_is_version_3_1() -> None:
    assert str(read_json(CONTRACT_DIR / "openapi.json")["openapi"]).startswith("3.1.")


@pytest.mark.parametrize("path", SCHEMA_FILES, ids=lambda path: path.name)
def test_the_schema_file_is_valid_json_schema_2020_12(path: Path) -> None:
    schema = read_json(path)

    assert schema["$schema"] == Draft202012Validator.META_SCHEMA["$id"]
    Draft202012Validator.check_schema(schema)


@pytest.mark.parametrize("line", EXAMPLE_LINES)
def test_the_example_line_parses_as_a_trace_event(line: str) -> None:
    event = TraceEvent.model_validate_json(line)

    assert event.root.type == json.loads(line)["type"]


def test_an_event_of_an_unknown_type_does_not_parse() -> None:
    with pytest.raises(ValidationError):
        TraceEvent.model_validate({"type": "not_in_the_contract", "trace_id": "t", "seq": 1})


def test_a_model_may_carry_a_description() -> None:
    assert Model(id="m", name="M").description is None
    assert Model(id="m", name="M", description="Fast").description == "Fast"
