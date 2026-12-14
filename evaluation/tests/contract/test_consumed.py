"""The evaluation's made-up inputs follow the formats it consumes (contracts/README.md,
"Consumed").

The made-up records of the record reader's tests validate, line by line, against the
record's committed schema; the made-up references and exports of the Universal VTT reader's
tests against the toolbox's. Both schemas are read from where they are committed: no code of
the tracer or the toolbox is imported. So the readers are tested on what the tracer and the
toolbox really write, not on a shape of their own.
"""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest
from jsonschema import Draft202012Validator

from tests.made_up import VALID_RECORDS, summary_without_geometry
from tests.unit.test_uvtt import EXPORTS, REFERENCES

ROOT = Path(__file__).resolve().parents[3]
RECORD_SCHEMA = ROOT / "specs" / "003-single-pass-trace" / "contracts" / "trace-record.schema.json"
UVTT_SCHEMA = ROOT / "toolbox" / "contracts" / "uvtt.schema.json"


def validator(path: Path) -> Draft202012Validator:
    schema = json.loads(path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


RECORDS = validator(RECORD_SCHEMA)
UVTT = validator(UVTT_SCHEMA)


def faults(checker: Draft202012Validator, document: Any) -> list[str]:
    # jsonschema's own types are partly unknown; the tracer's contract tests do the same.
    return [error.message for error in cast(Any, checker).iter_errors(document)]


@pytest.mark.parametrize("name", sorted(VALID_RECORDS))
def test_each_made_up_record_follows_the_record_schema(name: str) -> None:
    build: Callable[[], list[dict[str, Any]]] = VALID_RECORDS[name]
    for number, line in enumerate(build(), 1):
        assert faults(RECORDS, line) == [], f"{name}, line {number}"


def test_the_summary_without_geometry_does_not_follow_it() -> None:
    # This record is the reader's case of a summary the schema would not allow: it is
    # listed as not scorable, never scored as empty (spec FR-007).
    _, summary = summary_without_geometry()
    assert faults(RECORDS, summary) != []


@pytest.mark.parametrize("name", sorted(REFERENCES))
def test_each_made_up_reference_follows_the_uvtt_schema(name: str) -> None:
    assert faults(UVTT, REFERENCES[name]) == []


@pytest.mark.parametrize("name", sorted(EXPORTS))
def test_each_made_up_export_follows_the_uvtt_schema(name: str) -> None:
    assert faults(UVTT, EXPORTS[name]) == []
