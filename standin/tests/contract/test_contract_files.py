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


# Contract 1.1.0 (specs/004-orchestrated-trace/contracts/workspace-1.1.0.md)

EVENTS_SCHEMA = read_json(CONTRACT_DIR / "schemas" / "events.schema.json")
API_SCHEMA = read_json(CONTRACT_DIR / "schemas" / "api.schema.json")
EVENT_VALIDATOR = Draft202012Validator(EVENTS_SCHEMA)
NEW_EVENTS = {
    "items_changed": "ItemsChanged",
    "items_removed": "ItemsRemoved",
    "wall_opened": "WallOpened",
    "items_accepted": "ItemsAccepted",
}
A = {"x": 1, "y": 2}
B = {"x": 3, "y": 2}
HEAD = {"trace_id": "t", "seq": 1}


def test_the_version_is_1_1_0_in_the_openapi_document_and_the_readme() -> None:
    readme = (CONTRACT_DIR / "README.md").read_text(encoding="utf-8")

    assert read_json(CONTRACT_DIR / "openapi.json")["info"]["version"] == "1.1.0"
    assert "**Contract version**: 1.1.0" in readme


def test_the_readme_has_the_rules_cr_011_to_cr_016_and_the_versioning_paragraph() -> None:
    readme = (CONTRACT_DIR / "README.md").read_text(encoding="utf-8")

    for number in range(11, 17):
        assert f"**CR-0{number}**" in readme
    assert "changeable_geometry" in readme.split("## Versioning", 1)[1]


def test_the_settings_offer_segmentation_as_an_optional_boolean() -> None:
    settings = API_SCHEMA["$defs"]["Settings"]

    assert settings["properties"]["offers_segmentation"]["type"] == "boolean"
    assert "offers_segmentation" not in settings["required"]


def test_a_start_may_carry_segment_and_changeable_geometry_and_needs_neither() -> None:
    start = API_SCHEMA["$defs"]["TraceStart"]

    assert start["properties"]["segment"]["type"] == "boolean"
    assert start["properties"]["changeable_geometry"]["type"] == "boolean"
    assert start["required"] == ["map_id", "model_id"]


def test_the_refusal_screen_too_old_is_named_in_the_schema_and_the_start_request() -> None:
    kinds = API_SCHEMA["$defs"]["Problem"]["properties"]["kind"]["description"]
    start = read_json(CONTRACT_DIR / "openapi.json")["paths"]["/api/v1/traces"]["post"]

    assert "screen_too_old" in kinds
    assert "screen_too_old" in json.dumps(start["responses"]["409"])


@pytest.mark.parametrize("name", ["WallPlaced", "PortalPlaced", "LightPlaced"])
def test_a_placed_event_may_carry_a_state_of_two_values(name: str) -> None:
    state = EVENTS_SCHEMA["$defs"][name]["properties"]["state"]

    assert state["enum"] == ["provisional", "accepted"]
    assert "state" not in EVENTS_SCHEMA["$defs"][name]["required"]


@pytest.mark.parametrize("event_type", NEW_EVENTS)
def test_each_new_event_is_one_of_the_events_of_the_schema(event_type: str) -> None:
    definition = EVENTS_SCHEMA["$defs"][NEW_EVENTS[event_type]]

    assert definition["properties"]["type"] == {"const": event_type}
    assert {"$ref": f"#/$defs/{NEW_EVENTS[event_type]}"} in EVENTS_SCHEMA["oneOf"]


VALID_EVENTS: list[dict[str, Any]] = [
    {"type": "wall_placed", "id": "w1", "a": A, "b": B, "state": "provisional", **HEAD},
    {"type": "light_placed", "id": "l1", "position": A, "state": "accepted", **HEAD},
    {"type": "portal_placed", "id": "p1", "a": A, "b": B, "state": "provisional", **HEAD},
    {
        "type": "items_changed",
        "items": [{"id": "w1", "a": A, "b": B}, {"id": "l1", "position": B}],
        "by": "Reviewer, tile 2",
        "reason": "The wall is on the line.",
        **HEAD,
    },
    {"type": "items_removed", "ids": ["w1"], "by": "Reviewer", "reason": "Not a wall.", **HEAD},
    {
        "type": "wall_opened",
        "wall_id": "w1",
        "pieces": [{"id": "w2", "a": A, "b": B, "state": "provisional"}],
        "portal": {"id": "p1", "a": A, "b": B, "state": "provisional"},
        "by": "Reviewer",
        "reason": "A door.",
        **HEAD,
    },
    {
        "type": "wall_opened",
        "wall_id": "w1",
        "pieces": [],
        "portal": {"id": "p1", "a": A, "b": B, "state": "accepted"},
        "by": "Reviewer",
        "reason": "A doorway the whole wall wide.",
        **HEAD,
    },
    {"type": "items_accepted", "ids": ["w1", "l1"], **HEAD},
]
INVALID_EVENTS: list[dict[str, Any]] = [
    {"type": "wall_placed", "id": "w1", "a": A, "b": B, "state": "maybe", **HEAD},
    {"type": "items_changed", "items": [], "by": "R", "reason": "x", **HEAD},
    {"type": "items_changed", "items": [{"id": "w1"}], "by": "R", "reason": "x", **HEAD},
    {"type": "items_changed", "items": [{"id": "w1", "a": A, "b": B}], "reason": "x", **HEAD},
    {"type": "items_removed", "ids": [], "by": "R", "reason": "x", **HEAD},
    {"type": "items_removed", "ids": ["w1"], "by": "R", **HEAD},
    {"type": "wall_opened", "wall_id": "w1", "pieces": [], "by": "R", "reason": "x", **HEAD},
    {
        "type": "wall_opened",
        "wall_id": "w1",
        "pieces": [{"id": "a", "a": A, "b": B, "state": "accepted"}] * 3,
        "portal": {"id": "p1", "a": A, "b": B, "state": "accepted"},
        "by": "R",
        "reason": "x",
        **HEAD,
    },
    {"type": "items_accepted", "ids": [], **HEAD},
]


@pytest.mark.parametrize("event", VALID_EVENTS, ids=lambda event: str(event["type"]))
def test_an_event_of_the_new_shapes_is_valid(event: dict[str, Any]) -> None:
    EVENT_VALIDATOR.validate(event)  # pyright: ignore[reportUnknownMemberType]


@pytest.mark.parametrize("event", INVALID_EVENTS, ids=lambda event: str(event["type"]))
def test_an_event_that_breaks_a_new_shape_is_not_valid(event: dict[str, Any]) -> None:
    assert not EVENT_VALIDATOR.is_valid(event)  # pyright: ignore[reportUnknownMemberType]


@pytest.mark.parametrize("line", EXAMPLE_LINES)
def test_the_example_line_is_valid_against_the_event_schema(line: str) -> None:
    EVENT_VALIDATOR.validate(json.loads(line))  # pyright: ignore[reportUnknownMemberType]
