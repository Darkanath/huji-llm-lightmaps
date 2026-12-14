"""Reasons of a failed or capped trace and Problems of refusals (task T016).

The sentences are those of data-model.md section 6 (OQ-1); the statuses and kinds are those of
``contracts/workspace/v1/openapi.json``, which the tests read so a contract change is caught.
"""

import inspect
import json
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from tracer.api import problems
from tracer.api.problems import problem, status_for
from tracer.contract.models import Limit, Problem
from tracer.trace import reasons
from tracer.trace.reasons import Cause, Reason, reason_for, tile_failed

ROOT = Path(__file__).resolve().parents[3]
OPENAPI = json.loads((ROOT / "contracts/workspace/v1/openapi.json").read_text())
API_SCHEMA = json.loads((ROOT / "contracts/workspace/v1/schemas/api.schema.json").read_text())

# Cause -> (reason_kind, a limit or None, the sentence of the table with {n} put in)
TABLE: list[tuple[str, str, float | None, str]] = [
    (
        "provider_error_after_retries",
        "provider_error",
        None,
        "The model provider returned an error.",
    ),
    ("key_not_accepted", "provider_error", None, "The model provider did not accept the API key."),
    ("refusal", "provider_error", None, "The model provider declined to process this map."),
    (
        "timeout_after_retries",
        "provider_unavailable",
        None,
        "The model provider did not answer in time.",
    ),
    ("output_unusable", "invalid_model_output", None, "The model's output could not be used."),
    ("step_limit", "invalid_model_output", 40, "The trace took more than the 40 steps allowed."),
    (
        "most_committed_items",
        "invalid_model_output",
        500,
        "The trace placed the most items allowed, 500.",
    ),
    (
        "total_time_limit",
        "invalid_model_output",
        600.0,
        "The trace took longer than the 600 seconds allowed.",
    ),
    (
        "toolbox_unreachable",
        "internal_error",
        None,
        "A part of the application could not be reached.",
    ),
    ("unexpected", "internal_error", None, "The trace stopped because of an internal error."),
]


@pytest.mark.parametrize(("cause", "kind", "limit", "text"), TABLE)
def test_each_cause_gives_the_sentence_and_kind_of_the_table(
    cause: str, kind: str, limit: float | None, text: str
) -> None:
    assert reason_for(Cause(cause), limit) == Reason(kind=kind, text=text)  # type: ignore[arg-type]


def test_every_cause_of_the_table_is_a_cause_and_no_other() -> None:
    assert {c.value for c in Cause} == {row[0] for row in TABLE} | {"cap"}


def test_the_cap_has_no_kind_and_puts_amount_and_currency_in() -> None:
    assert reason_for(Cause.CAP, 1, currency="USD") == Reason(
        kind=None, text="The trace reached its budget of 1.00 USD."
    )


def test_the_cap_keeps_a_finer_amount() -> None:
    assert reason_for(Cause.CAP, 0.125, currency="EUR").text == (
        "The trace reached its budget of 0.125 EUR."
    )


def test_a_whole_limit_has_no_point_zero() -> None:
    assert (
        reason_for(Cause.STEP_LIMIT, 40.0).text == "The trace took more than the 40 steps allowed."
    )


def test_a_fractional_time_keeps_its_fraction() -> None:
    assert reason_for(Cause.TOTAL_TIME_LIMIT, 2.5).text == (
        "The trace took longer than the 2.5 seconds allowed."
    )


def test_one_second_is_singular() -> None:
    assert reason_for(Cause.TOTAL_TIME_LIMIT, 1).text == (
        "The trace took longer than the 1 second allowed."
    )


@pytest.mark.parametrize(
    "cause", [Cause.STEP_LIMIT, Cause.MOST_COMMITTED_ITEMS, Cause.TOTAL_TIME_LIMIT]
)
def test_a_cause_with_a_limit_requires_it(cause: Cause) -> None:
    with pytest.raises(ValueError, match="needs a limit"):
        reason_for(cause)


def test_the_cap_requires_a_limit_and_a_currency() -> None:
    with pytest.raises(ValueError, match="needs a limit"):
        reason_for(Cause.CAP, currency="USD")
    with pytest.raises(ValueError, match="needs a currency"):
        reason_for(Cause.CAP, 1)


@pytest.mark.parametrize(
    "cause",
    [
        Cause.PROVIDER_ERROR_AFTER_RETRIES,
        Cause.KEY_NOT_ACCEPTED,
        Cause.REFUSAL,
        Cause.TIMEOUT_AFTER_RETRIES,
        Cause.OUTPUT_UNUSABLE,
        Cause.TOOLBOX_UNREACHABLE,
        Cause.UNEXPECTED,
    ],
)
def test_a_cause_without_a_limit_refuses_one(cause: Cause) -> None:
    with pytest.raises(ValueError, match="takes no limit"):
        reason_for(cause, 3)


def test_a_currency_is_refused_outside_the_cap() -> None:
    with pytest.raises(ValueError, match="currency"):
        reason_for(Cause.STEP_LIMIT, 3, currency="USD")


def test_reason_for_takes_no_exception_or_provider_text() -> None:
    assert list(inspect.signature(reason_for).parameters) == ["cause", "limit", "currency"]


def test_no_sentence_says_door() -> None:
    for cause in Cause:
        limit = 1 if cause in reasons.CAUSES_WITH_LIMIT else None
        currency = "USD" if cause is Cause.CAP else None
        assert "door" not in reason_for(cause, limit, currency=currency).text.lower()


# ---- Problems ----------------------------------------------------------------------------


def _problem_kinds_of_the_contract() -> set[str]:
    description = API_SCHEMA["$defs"]["Problem"]["properties"]["kind"]["description"]
    return set(re.findall(r"\b[a-z]+(?:_[a-z]+)+\b", description))


def _statuses_in_openapi() -> dict[str, set[int]]:
    found: dict[str, set[int]] = {kind: set() for kind in _problem_kinds_of_the_contract()}
    for operations in OPENAPI["paths"].values():
        for operation in operations.values():
            for code, response in operation["responses"].items():
                schema = response.get("content", {}).get("application/json", {}).get("schema", {})
                if not schema.get("$ref", "").endswith("/Problem"):
                    continue
                words = set(re.findall(r"\b[a-z]+(?:_[a-z]+)+\b", response["description"]))
                for kind in words & found.keys():
                    found[kind].add(int(code))
    return found


def test_the_contract_lists_the_kinds_the_table_expects() -> None:
    assert len(_problem_kinds_of_the_contract()) == 21


def test_every_kind_has_the_one_status_openapi_gives_it() -> None:
    from_openapi = _statuses_in_openapi()
    for kind, codes in from_openapi.items():
        assert len(codes) == 1, kind
    assert {k: next(iter(v)) for k, v in from_openapi.items()} == {
        k: status_for(k) for k in problems.KINDS
    }


def test_the_kinds_are_the_contracts_kinds() -> None:
    assert set(problems.KINDS) == _problem_kinds_of_the_contract()


@pytest.mark.parametrize("kind", sorted(_problem_kinds_of_the_contract()))
def test_every_kind_builds_a_valid_problem_with_a_message(kind: str) -> None:
    built = _build(kind)
    assert isinstance(built, Problem)
    assert built.kind == kind
    assert built.message.strip()
    assert "door" not in built.message.lower()
    assert Problem.model_validate(built.model_dump(mode="json", exclude_none=True)) == built


def _build(kind: str) -> Problem:
    if kind in problems.KINDS_WITH_LIMIT:
        return problem(kind, limit=Limit(name="max_columns", value=100))
    return problem(kind)


def test_messages_are_fixed_and_distinct_per_kind() -> None:
    messages = [_build(k).message for k in problems.KINDS]
    assert len(set(messages)) == len(messages)
    assert problem("map_not_found").message == problem("map_not_found").message


def test_the_limit_is_carried_for_the_kinds_with_a_limit() -> None:
    limit = Limit(name="accepted_formats", value=["png", "jpg"])
    built = problem("format_not_accepted", limit=limit)
    assert built.limit == limit
    assert built.model_dump(mode="json", exclude_none=True)["limit"] == {
        "name": "accepted_formats",
        "value": ["png", "jpg"],
    }


def test_the_kinds_with_a_limit_are_those_of_the_contract() -> None:
    assert set(problems.KINDS_WITH_LIMIT) == {
        "format_not_accepted",
        "file_too_large",
        "dimension_too_large",
        "columns_out_of_range",
    }


@pytest.mark.parametrize("kind", ["format_not_accepted", "columns_out_of_range"])
def test_a_kind_with_a_limit_requires_it(kind: str) -> None:
    with pytest.raises(ValueError, match="needs a limit"):
        problem(kind)


def test_a_kind_without_a_limit_refuses_one() -> None:
    with pytest.raises(ValueError, match="takes no limit"):
        problem("map_not_found", limit=Limit(name="max_columns", value=1))


def test_nearest_columns_is_carried_by_crop_too_large() -> None:
    assert problem("crop_too_large", nearest_columns=58).nearest_columns == 58


def test_nearest_columns_may_be_left_out() -> None:
    assert problem("crop_too_large").nearest_columns is None


def test_nearest_columns_is_refused_for_other_kinds() -> None:
    with pytest.raises(ValueError, match="nearest_columns"):
        problem("cell_too_small", nearest_columns=3)


def test_nearest_columns_below_one_is_refused() -> None:
    with pytest.raises(ValidationError):
        problem("crop_too_large", nearest_columns=0)


def test_an_unknown_kind_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown kind"):
        problem("no_such_kind")
    with pytest.raises(ValueError, match="unknown kind"):
        status_for("no_such_kind")


def test_a_message_may_be_given_but_not_empty() -> None:
    assert problem("internal_error", message="Something broke.").message == "Something broke."
    with pytest.raises(ValidationError):
        problem("internal_error", message="")


def test_the_unknown_address_statuses_are_allowed_for_invalid_request() -> None:
    assert status_for("invalid_request") == 422
    assert problems.UNKNOWN_ADDRESS_STATUSES == (404, 405)


def test_problems_has_no_web_import() -> None:
    source = Path(problems.__file__).read_text()
    assert not re.search(r"^\s*(import|from)\s+(fastapi|starlette)", source, re.MULTILINE)


# --- a failed tile (orchestrated trace, T045; spec FR-052) ------------------------------------


def test_a_tile_failed_by_its_steps_names_who_the_limit_and_the_tile() -> None:
    assert tile_failed("out_of_steps", "Walls, tile 2", tile=2, steps=20) == (
        "Walls, tile 2 used up its 20 steps before its work was done. Tile 2 is recorded as "
        "failed; the trace goes on with what is placed."
    )


def test_a_tile_failed_by_unusable_output_names_who_and_the_tile() -> None:
    assert tile_failed("unusable_output", "Reviewer, tile 3", tile=3) == (
        "Reviewer, tile 3 gave output that could not be used. Tile 3 is recorded as failed; "
        "the trace goes on with what is placed."
    )


def test_a_map_of_one_tile_is_named_as_the_map() -> None:
    assert tile_failed("unusable_output", "Portals", tile=None) == (
        "Portals gave output that could not be used. The map is recorded as failed; the "
        "trace goes on with what is placed."
    )


def test_one_step_is_singular() -> None:
    assert tile_failed("out_of_steps", "Walls", tile=None, steps=1).startswith(
        "Walls used up its 1 step before its work was done."
    )


def test_a_tile_failed_by_its_steps_requires_the_limit() -> None:
    with pytest.raises(ValueError, match="needs the steps"):
        tile_failed("out_of_steps", "Walls", tile=None)


def test_a_tile_failed_by_unusable_output_refuses_a_limit() -> None:
    with pytest.raises(ValueError, match="takes no steps"):
        tile_failed("unusable_output", "Walls", tile=None, steps=20)


def test_every_way_a_tile_fails_has_a_sentence_and_no_other() -> None:
    assert set(reasons.TILE_FAILURES) == {"out_of_steps", "unusable_output"}
