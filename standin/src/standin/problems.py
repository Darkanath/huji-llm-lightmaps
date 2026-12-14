"""The refusals of the contract: one function per kind (``README.md``, "Refusals").

Each function returns a ``Refusal``: the status code the contract's ``openapi.json`` gives
the kind, and the generated ``Problem`` with the kind, a plain-language message, and the
``limit`` or ``nearest_columns`` where the contract's table says so. A limit's value comes
from the settings passed in, never from here, and its name is the name of the same value in
``Settings``.

The screen writes its own sentence for every kind it knows, from ``kind`` and ``limit``; the
messages here are what it shows for a kind it does not know. The two kinds of any request
have the codes the contract states: ``invalid_request`` 422 and ``internal_error`` 500.
"""

from dataclasses import dataclass
from http import HTTPStatus
from typing import Any, assert_never

from standin.config import Config
from standin.contract.models import Limit, Problem
from standin.grid import GridRefusal
from standin.scenarios import UploadRejection


@dataclass(frozen=True, slots=True)
class Refusal:
    """A refusal as the service answers it."""

    status: int
    problem: Problem

    def body(self) -> dict[str, Any]:
        """The response body: ``limit`` and ``nearest_columns`` are absent when not given."""
        body = self.problem.model_dump(exclude_none=True)
        limit = body.get("limit")
        if limit is not None and isinstance(limit["value"], float) and limit["value"].is_integer():
            limit["value"] = int(limit["value"])  # A whole limit is written as a whole number.
        return body


def _refusal(
    status: HTTPStatus,
    kind: str,
    message: str,
    *,
    limit: Limit | None = None,
    nearest_columns: int | None = None,
) -> Refusal:
    return Refusal(
        status=status.value,
        problem=Problem(kind=kind, message=message, limit=limit, nearest_columns=nearest_columns),
    )


# Submit a map


def format_not_accepted(settings: Config) -> Refusal:
    labels = [accepted.label for accepted in settings.accepted_formats]
    return _refusal(
        HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
        "format_not_accepted",
        f"The file is not in an accepted format. Accepted formats: {', '.join(labels)}.",
        limit=Limit(name="accepted_formats", value=labels),
    )


def file_too_large(settings: Config) -> Refusal:
    return _refusal(
        HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
        "file_too_large",
        f"The file is larger than {settings.max_file_size_mb} MB, the largest accepted.",
        limit=Limit(name="max_file_size_bytes", value=settings.max_file_size_bytes),
    )


def dimension_too_large(settings: Config) -> Refusal:
    return _refusal(
        HTTPStatus.UNPROCESSABLE_ENTITY,
        "dimension_too_large",
        f"The image is larger than {settings.max_input_image_px} pixels on its longer side, "
        "the largest accepted.",
        limit=Limit(name="max_image_dimension_px", value=settings.max_input_image_px),
    )


def not_an_image() -> Refusal:
    return _refusal(
        HTTPStatus.UNPROCESSABLE_ENTITY,
        "not_an_image",
        "The file could not be read as an image.",
    )


def upload_rejection(kind: UploadRejection, settings: Config) -> Refusal:
    """The refusal a scenario's ``upload.reject`` names."""
    match kind:
        case "format_not_accepted":
            return format_not_accepted(settings)
        case "file_too_large":
            return file_too_large(settings)
        case "dimension_too_large":
            return dimension_too_large(settings)
        case "not_an_image":
            return not_an_image()
        case _:
            assert_never(kind)


# Several requests


def trace_running() -> Refusal:
    return _refusal(
        HTTPStatus.CONFLICT,
        "trace_running",
        "A trace is running. Cancel it, or wait for it to end.",
    )


# Confirm a grid


def columns_out_of_range(settings: Config) -> Refusal:
    return _refusal(
        HTTPStatus.UNPROCESSABLE_ENTITY,
        "columns_out_of_range",
        f"The number of columns must be a whole number from 1 to {settings.max_columns}.",
        limit=Limit(name="max_columns", value=settings.max_columns),
    )


def cell_too_small() -> Refusal:
    return _refusal(
        HTTPStatus.UNPROCESSABLE_ENTITY,
        "cell_too_small",
        "With this many columns a cell would be narrower than one pixel.",
    )


def no_complete_row() -> Refusal:
    return _refusal(
        HTTPStatus.UNPROCESSABLE_ENTITY,
        "no_complete_row",
        "With this number of columns the map is not tall enough for one complete row.",
    )


def crop_too_large(nearest_columns: int | None) -> Refusal:
    """``nearest_columns`` is None when no number of columns is usable."""
    nearest = (
        "No number of columns fits this map."
        if nearest_columns is None
        else f"The nearest usable number of columns is {nearest_columns}."
    )
    return _refusal(
        HTTPStatus.UNPROCESSABLE_ENTITY,
        "crop_too_large",
        f"This number of columns would crop a whole cell or more from the map. {nearest}",
        nearest_columns=nearest_columns,
    )


def grid_refusal(refused: GridRefusal, settings: Config) -> Refusal:
    """The refusal of the contract for a refusal of the grid rule."""
    match refused.kind:
        case "columns_out_of_range":
            return columns_out_of_range(settings)
        case "cell_too_small":
            return cell_too_small()
        case "no_complete_row":
            return no_complete_row()
        case "crop_too_large":
            return crop_too_large(refused.nearest_columns)
        case _:
            assert_never(refused.kind)


def crop_consent_required() -> Refusal:
    return _refusal(
        HTTPStatus.UNPROCESSABLE_ENTITY,
        "crop_consent_required",
        "This number of columns crops the map at its right or bottom edge. "
        "Agree to the crop to use it.",
    )


# Start a trace


def grid_not_confirmed() -> Refusal:
    return _refusal(
        HTTPStatus.CONFLICT,
        "grid_not_confirmed",
        "The map has no confirmed grid yet.",
    )


def model_unknown(model_id: str) -> Refusal:
    return _refusal(
        HTTPStatus.UNPROCESSABLE_ENTITY,
        "model_unknown",
        f"The model {model_id!r} is not one of the models offered.",
    )


def provider_key_missing(provider_name: str) -> Refusal:
    return _refusal(
        HTTPStatus.CONFLICT,
        "provider_key_missing",
        f"There is no API key for {provider_name}.",
    )


def screen_too_old() -> Refusal:
    """The trace may change or remove items and the start did not state
    ``changeable_geometry`` (contract 1.1.0, CR-014)."""
    return _refusal(
        HTTPStatus.CONFLICT,
        "screen_too_old",
        "This screen is older than the service and cannot show its traces. Reload the page.",
    )


# Stream


def stream_already_opened() -> Refusal:
    return _refusal(
        HTTPStatus.CONFLICT,
        "stream_already_opened",
        "The events of this trace were already requested. A trace cannot be rejoined.",
    )


# Export


def nothing_to_export() -> Refusal:
    return _refusal(
        HTTPStatus.CONFLICT,
        "nothing_to_export",
        "Nothing has been placed on the map, so there is nothing to export.",
    )


def export_unavailable() -> Refusal:
    return _refusal(
        HTTPStatus.SERVICE_UNAVAILABLE,
        "export_unavailable",
        "A valid file could not be produced.",
    )


# Any request


def map_not_found() -> Refusal:
    return _refusal(
        HTTPStatus.NOT_FOUND,
        "map_not_found",
        "This map is no longer held. Load it again.",
    )


def trace_not_found() -> Refusal:
    return _refusal(
        HTTPStatus.NOT_FOUND,
        "trace_not_found",
        "This trace is no longer held.",
    )


def invalid_request(detail: str) -> Refusal:
    """``detail`` says, in plain language and without a full stop, what is wrong."""
    return _refusal(
        HTTPStatus.UNPROCESSABLE_ENTITY,
        "invalid_request",
        f"The request cannot be used: {detail}.",
    )


def internal_error() -> Refusal:
    return _refusal(
        HTTPStatus.INTERNAL_SERVER_ERROR,
        "internal_error",
        "The service failed while handling the request.",
    )
