"""One typed error per code in ``ToolErrorBody.code``, each producing the full error body."""

import json
from typing import Final, get_args

import pytest

from toolbox.core import errors
from toolbox.core.errors import ERRORS, ToolError
from toolbox.models import ErrorCode, ToolErrorBody

CODES: tuple[ErrorCode, ...] = get_args(ErrorCode)
BODY_KEYS = {"code", "field", "message", "accepted", "remedy"}

# The remedy each code gives when none is passed, as the design catalogue fixed them. Written out
# here so the test is independent of both the code and the generated catalogue.
REMEDIES: Final[dict[str, str]] = {
    "invalid_input": "Correct the named field",
    "image_not_found": "Use an identifier returned by a tool or by the upload",
    "document_not_found": "Use an identifier returned by `assemble_uvtt`",
    "image_unreadable": "Supply another image",
    "image_too_large": "Supply a smaller image",
    "region_out_of_bounds": "Use a region within the stated image size",
    "output_too_large": "Use the stated largest scale, or a smaller region",
    "duplicate_id": "Make identifiers unique",
    "cell_size_missing": "Resolve a cell size: detect, estimate or ask the user",
    "grid_unconfirmed": (
        "Ask the user to confirm the grid, showing its cell size, origin and source"
    ),
    "grid_not_exportable": (
        "Round the cell size to a whole number and ask the user to confirm the rounded "
        "grid, then export. Never round without confirmation"
    ),
    "geometry_out_of_bounds": "Clip the geometry to the map",
    "internal_error": "Report it; retrying will not help",
}


def test_there_are_thirteen_codes_and_each_has_a_remedy() -> None:
    assert len(CODES) == 13
    assert set(REMEDIES) == set(CODES)


@pytest.mark.parametrize("code", CODES)
def test_every_code_has_a_one_line_meaning(code: ErrorCode) -> None:
    meaning = ERRORS[code].meaning
    assert meaning.strip()
    assert "\n" not in meaning


@pytest.mark.parametrize("code", CODES)
def test_the_meaning_is_not_part_of_the_body(code: ErrorCode) -> None:
    body = ERRORS[code]("what went wrong").body()
    assert ERRORS[code].meaning not in body.model_dump_json()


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
def test_remedy_defaults_to_the_fixed_text(code: ErrorCode) -> None:
    body = ERRORS[code]("what went wrong").body()
    assert body.code == code
    assert body.remedy == REMEDIES[code]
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
