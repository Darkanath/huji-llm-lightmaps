"""One function per refusal kind of the contract (``README.md``, "Refusals").

The kinds and the status codes are read from the contract's files, so a kind added there
without a function here, or a function with another status code, fails these tests.
"""

import dataclasses
import json
import re
from pathlib import Path
from typing import Any, cast

import jsonschema
import pytest

from standin import config, problems
from standin.contract import models as contract
from standin.grid import GridRefusal

REPOSITORY = Path(__file__).resolve().parents[3]
CONTRACT = REPOSITORY / "contracts" / "workspace" / "v1"

SETTINGS = config.Config(
    path=Path("lightmaps.toml"),
    accepted_formats=(
        config.AcceptedFormat(id="png", label="PNG", media_type="image/png", extensions=(".png",)),
        config.AcceptedFormat(
            id="jpeg", label="JPEG", media_type="image/jpeg", extensions=(".jpeg", ".jpg")
        ),
    ),
    max_file_size_mb=7,
    max_columns=43,
    exact_fit_suggestions=0,
    max_zoom_percent=100,
    default_theme="dark",
    show_tool_calls=True,
    providers=(),
    max_input_image_px=5123,
    scenario="sample",
    duration_seconds=1,
)

REFUSALS: dict[str, problems.Refusal] = {
    "format_not_accepted": problems.format_not_accepted(SETTINGS),
    "file_too_large": problems.file_too_large(SETTINGS),
    "dimension_too_large": problems.dimension_too_large(SETTINGS),
    "not_an_image": problems.not_an_image(),
    "trace_running": problems.trace_running(),
    "columns_out_of_range": problems.columns_out_of_range(SETTINGS),
    "cell_too_small": problems.cell_too_small(),
    "no_complete_row": problems.no_complete_row(),
    "crop_too_large": problems.crop_too_large(58),
    "crop_consent_required": problems.crop_consent_required(),
    "grid_not_confirmed": problems.grid_not_confirmed(),
    "model_unknown": problems.model_unknown("no-such-model"),
    "provider_key_missing": problems.provider_key_missing("Some Provider"),
    "screen_too_old": problems.screen_too_old(),
    "stream_already_opened": problems.stream_already_opened(),
    "nothing_to_export": problems.nothing_to_export(),
    "export_unavailable": problems.export_unavailable(),
    "map_not_found": problems.map_not_found(),
    "trace_not_found": problems.trace_not_found(),
    "invalid_request": problems.invalid_request("columns must be a whole number"),
    "internal_error": problems.internal_error(),
}
"""Each function called once, under the kind it is for."""

WITH_LIMIT: dict[str, tuple[str, object]] = {
    "format_not_accepted": ("accepted_formats", ["PNG", "JPEG"]),
    "file_too_large": ("max_file_size_bytes", 7 * 1_048_576),
    "dimension_too_large": ("max_image_dimension_px", 5123),
    "columns_out_of_range": ("max_columns", 43),
}
"""The kinds the README's table gives a ``limit``, with the limit's name in ``Settings``."""


def kinds_of_the_contract() -> set[str]:
    """Every kind named in the table under "Refusals" in the contract's README."""
    readme = (CONTRACT / "README.md").read_text(encoding="utf-8")
    section = readme.split("### Refusals", 1)[1].split("\n## ", 1)[0]
    rows = [line for line in section.splitlines() if line.startswith("| ")][1:]
    named = {name for row in rows for name in re.findall(r"`([a-z_]+)`", row.split("|")[2])}
    return named - {"limit", "nearest_columns"}


def statuses_of_the_contract() -> dict[str, set[int]]:
    """For each kind, the status codes whose description in ``openapi.json`` names it."""
    document = json.loads((CONTRACT / "openapi.json").read_text(encoding="utf-8"))
    paths = cast(dict[str, dict[str, object]], document["paths"])
    statuses: dict[str, set[int]] = {}
    for operations in paths.values():
        for operation in operations.values():
            if not isinstance(operation, dict) or "responses" not in operation:
                continue
            responses = cast(dict[str, dict[str, str]], operation["responses"])
            for status, response in responses.items():
                for kind in re.findall(r"[a-z]+(?:_[a-z]+)+", response["description"]):
                    statuses.setdefault(kind, set()).add(int(status))
    return statuses


def test_there_is_one_function_for_every_kind_of_the_contract() -> None:
    assert set(REFUSALS) == kinds_of_the_contract()


@pytest.mark.parametrize("kind", REFUSALS)
def test_a_refusal_has_its_kind_and_a_message(kind: str) -> None:
    refusal = REFUSALS[kind]

    assert isinstance(refusal.problem, contract.Problem)
    assert refusal.problem.kind == kind
    assert refusal.problem.message.strip()
    assert refusal.problem.message[0].isupper()
    assert refusal.problem.message.endswith(".")
    assert kind not in refusal.problem.message


@pytest.mark.parametrize("kind", REFUSALS)
def test_a_refusal_has_the_status_code_the_contract_gives_its_kind(kind: str) -> None:
    stated = statuses_of_the_contract()

    assert 400 <= REFUSALS[kind].status <= 599
    if kind in stated:
        assert stated[kind] == {REFUSALS[kind].status}
    else:
        assert kind in {"invalid_request", "internal_error"}


def test_the_two_kinds_of_any_request_have_a_client_and_a_server_status() -> None:
    assert 400 <= REFUSALS["invalid_request"].status <= 499
    assert 500 <= REFUSALS["internal_error"].status <= 599


@pytest.mark.parametrize("kind", REFUSALS)
def test_a_refusals_body_is_a_problem_of_the_contract(kind: str) -> None:
    schema: dict[str, Any] = json.loads(
        (CONTRACT / "schemas" / "api.schema.json").read_text(encoding="utf-8")
    )
    body = REFUSALS[kind].body()

    jsonschema.validate(
        json.loads(json.dumps(body)), {"$ref": "#/$defs/Problem", "$defs": schema["$defs"]}
    )
    assert body["kind"] == kind
    assert None not in body.values()


@pytest.mark.parametrize("kind", REFUSALS)
def test_a_limit_is_given_where_the_table_says_so_and_nowhere_else(kind: str) -> None:
    body = REFUSALS[kind].body()

    if kind in WITH_LIMIT:
        name, value = WITH_LIMIT[kind]
        assert body["limit"] == {"name": name, "value": value}
    else:
        assert "limit" not in body


@pytest.mark.parametrize("kind", REFUSALS)
def test_nearest_columns_is_given_with_crop_too_large_only(kind: str) -> None:
    body = REFUSALS[kind].body()

    if kind == "crop_too_large":
        assert body["nearest_columns"] == 58
    else:
        assert "nearest_columns" not in body


def test_crop_too_large_without_a_usable_number_of_columns_gives_none() -> None:
    refusal = problems.crop_too_large(None)

    assert "nearest_columns" not in refusal.body()
    assert refusal.problem.message != REFUSALS["crop_too_large"].problem.message


@pytest.mark.parametrize(
    ("kind", "shown"),
    [
        ("format_not_accepted", "PNG, JPEG"),
        ("file_too_large", "7 MB"),
        ("dimension_too_large", "5123"),
        ("columns_out_of_range", "43"),
        ("crop_too_large", "58"),
        ("model_unknown", "no-such-model"),
        ("provider_key_missing", "Some Provider"),
        ("invalid_request", "columns must be a whole number"),
    ],
)
def test_a_message_states_the_value_it_is_about(kind: str, shown: str) -> None:
    assert shown in REFUSALS[kind].problem.message


def test_a_changed_limit_changes_the_refusal() -> None:
    changed = dataclasses.replace(SETTINGS, max_file_size_mb=2, max_columns=9)

    too_large = problems.file_too_large(changed)
    assert too_large.body()["limit"] == {"name": "max_file_size_bytes", "value": 2 * 1_048_576}
    assert "2 MB" in too_large.problem.message
    out_of_range = problems.columns_out_of_range(changed)
    assert out_of_range.body()["limit"]["value"] == 9
    assert "9" in out_of_range.problem.message


@pytest.mark.parametrize(
    "kind", ["format_not_accepted", "file_too_large", "dimension_too_large", "not_an_image"]
)
def test_a_scenarios_upload_rejection_is_the_refusal_of_that_kind(kind: str) -> None:
    refusal = problems.upload_rejection(kind, SETTINGS)  # pyright: ignore[reportArgumentType]

    assert refusal == REFUSALS[kind]


@pytest.mark.parametrize(
    "kind", ["columns_out_of_range", "cell_too_small", "no_complete_row", "crop_too_large"]
)
def test_a_refusal_of_the_grid_rule_is_the_refusal_of_that_kind(kind: str) -> None:
    refused = GridRefusal(kind=kind)  # pyright: ignore[reportArgumentType]

    refusal = problems.grid_refusal(refused, SETTINGS)

    assert refusal.problem.kind == kind
    assert refusal.status == REFUSALS[kind].status
    assert refusal.body().get("limit") == REFUSALS[kind].body().get("limit")
    assert "nearest_columns" not in refusal.body()


def test_a_crop_too_large_of_the_grid_rule_keeps_its_nearest_columns() -> None:
    refused = GridRefusal(kind="crop_too_large", nearest_columns=58)

    assert problems.grid_refusal(refused, SETTINGS) == problems.crop_too_large(58)
