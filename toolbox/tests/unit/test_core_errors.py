"""One typed error per code in ``ToolErrorBody.code``, each producing the full error body."""

import json
import re
from pathlib import Path
from typing import get_args

import pytest

from toolbox.core import errors
from toolbox.core.errors import ERRORS, ToolError
from toolbox.models import ErrorCode, ToolErrorBody

CODES: tuple[ErrorCode, ...] = get_args(ErrorCode)
CATALOGUE = (
    Path(__file__).resolve().parents[3] / "specs/001-agent-toolbox/contracts/tool-catalogue.md"
)
BODY_KEYS = {"code", "field", "message", "accepted", "remedy"}


def _catalogue_remedies() -> dict[str, str]:
    text = CATALOGUE.read_text(encoding="utf-8").split("## Error codes", 1)[1]
    rows = re.findall(r"^\| `(\w+)` \| [^|]+ \| ([^|]+) \|$", text, flags=re.M)
    return {code: remedy.strip() for code, remedy in rows}


def test_there_are_thirteen_codes_and_the_catalogue_lists_each() -> None:
    assert len(CODES) == 13
    assert set(_catalogue_remedies()) == set(CODES)


def test_one_error_class_per_code() -> None:
    assert set(ERRORS) == set(CODES)
    assert len(set(ERRORS.values())) == len(CODES)
    for code, error_class in ERRORS.items():
        assert issubclass(error_class, ToolError)
        assert error_class.code == code
        # Each class is importable from the module by its own name.
        assert getattr(errors, error_class.__name__) is error_class


@pytest.mark.parametrize("code", CODES)
def test_error_produces_full_body_from_what_it_was_given(code: ErrorCode) -> None:
    error = ERRORS[code]("what went wrong", field="a.b[0]", accepted="what is fine", remedy="do x")
    body = error.body()
    assert isinstance(body, ToolErrorBody)
    assert set(body.model_dump()) == BODY_KEYS
    if code == "internal_error":
        # No detail ever reaches the caller; it goes to the log.
        assert body.message == errors.INTERNAL_ERROR_MESSAGE
        assert (body.field, body.accepted) == (None, None)
    else:
        assert body.model_dump() == {
            "code": code,
            "field": "a.b[0]",
            "message": "what went wrong",
            "accepted": "what is fine",
            "remedy": "do x",
        }


@pytest.mark.parametrize("code", CODES)
def test_remedy_defaults_to_the_catalogue(code: ErrorCode) -> None:
    body = ERRORS[code]("what went wrong").body()
    assert body.code == code
    assert body.remedy == _catalogue_remedies()[code]
    assert body.field is None
    assert body.accepted is None


@pytest.mark.parametrize("code", CODES)
def test_error_is_an_exception_carrying_its_message(code: ErrorCode) -> None:
    with pytest.raises(ToolError) as caught:
        raise ERRORS[code]("what went wrong")
    assert caught.value.code == code
    if code != "internal_error":
        assert str(caught.value) == "what went wrong"


@pytest.mark.parametrize("code", CODES)
def test_body_is_identical_on_repeat_and_round_trips_as_json(code: ErrorCode) -> None:
    first = ERRORS[code]("m", field="f", accepted="a").body().model_dump_json()
    second = ERRORS[code]("m", field="f", accepted="a").body().model_dump_json()
    assert first == second
    assert ToolErrorBody.model_validate(json.loads(first)).model_dump_json() == first


def test_internal_error_hides_the_cause() -> None:
    cause = RuntimeError("secret path /data/images/x.png")
    error = errors.InternalError.from_exception(cause)
    assert error.__cause__ is cause
    assert "secret" not in error.body().model_dump_json()


def test_cell_size_missing_never_suggests_a_pixel_tolerance() -> None:
    # FR-054.
    body = errors.CellSizeMissing("no grid").body().model_dump_json().lower()
    assert "pixel" not in body
    assert "px" not in body


def test_grid_unconfirmed_never_mentions_the_override() -> None:
    # FR-056: the refusal must not tell the agent how to get round it.
    error = errors.GridUnconfirmed(
        "the grid has not been confirmed by the user", field="grid.confirmed"
    )
    assert "allow_unconfirmed_grid" not in error.body().model_dump_json()
    with pytest.raises(ValueError, match="allow_unconfirmed_grid"):
        errors.GridUnconfirmed("set allow_unconfirmed_grid to true")
