"""The data file's committed schema is the model's, and a written data file follows it
(contracts/data-file.md).

`evaluation/contracts/data-file.schema.json` is written from the code's own model: when the
model changes, write it again with

    uv run python -c "from evaluation.datafile import schema_text; print(schema_text(), end='')" \\
        > contracts/data-file.schema.json
"""

import json
from pathlib import Path
from typing import Any, cast

from jsonschema import Draft202012Validator

from evaluation.datafile import schema_text
from tests.unit.test_datafile import a_folder, made

SCHEMA = Path(__file__).resolve().parents[2] / "contracts" / "data-file.schema.json"


def faults(document: Any) -> list[str]:
    """What the committed schema finds wrong with a data file; the cli tests use it too."""
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    # jsonschema's own types are partly unknown; the tracer's contract tests do the same.
    return [e.message for e in cast(Any, Draft202012Validator(schema)).iter_errors(document)]


def test_the_committed_schema_is_the_models() -> None:
    assert SCHEMA.read_text(encoding="utf-8") == schema_text()


def test_a_written_data_file_follows_the_schema(tmp_path: Path) -> None:
    from evaluation.datafile import dumps

    a_folder(tmp_path)
    document = json.loads(dumps(made(tmp_path)))
    assert faults(document) == []
    del document["rows"][0]["walls"]["found_length"]
    document["not_scored"][0]["reason"] = "no time"
    assert len(faults(document)) == 2
