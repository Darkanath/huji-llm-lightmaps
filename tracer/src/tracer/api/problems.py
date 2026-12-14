"""The Problems of the contract's refusals (task T016; contracts/workspace/v1).

A Problem is built from a kind and a plain-language message written here; nothing from outside
(a request, an exception, a provider) is put in a message. The status of each kind is the one
``openapi.json`` gives it (a test reads that file). This module has no web import: the route
layer, a later task, turns a Problem and its status into a response.
"""

from typing import Final

from tracer.contract.models import Limit, Problem

_MESSAGES: Final[dict[str, tuple[int, str]]] = {
    # Submit a map
    "format_not_accepted": (415, "This file is not in a format the application accepts."),
    "file_too_large": (413, "This file is larger than the application accepts."),
    "dimension_too_large": (422, "This image is wider or taller than the application accepts."),
    "not_an_image": (422, "This file could not be read as an image."),
    # Confirm a grid
    "columns_out_of_range": (422, "The number of columns is outside the range allowed."),
    "cell_too_small": (422, "With this number of columns a cell would be smaller than one pixel."),
    "no_complete_row": (422, "With this number of columns the image has no complete row."),
    "crop_too_large": (
        422,
        "With this number of columns too much of the image's edge would be cut off.",
    ),
    "crop_consent_required": (
        422,
        "This grid cuts off part of the image, and the cut has not been agreed to.",
    ),
    # Start a trace
    "grid_not_confirmed": (409, "The grid of this map has not been confirmed."),
    "model_unknown": (422, "The model chosen is not one the application offers."),
    "provider_key_missing": (409, "The key for this model's provider is not set."),
    "screen_too_old": (
        409,
        "This screen is older than the service and cannot show its traces; reload the page.",
    ),
    # Several requests
    "trace_running": (409, "A trace is running, and this cannot be done until it ends."),
    # Stream
    "stream_already_opened": (409, "The events of this trace have already been opened."),
    # Export
    "nothing_to_export": (
        409,
        "Nothing has been traced on this map yet, so there is nothing to export.",
    ),
    "export_unavailable": (503, "The application cannot produce a valid file for this map."),
    # Any request
    "map_not_found": (404, "This map does not exist."),
    "trace_not_found": (404, "This trace does not exist."),
    "invalid_request": (422, "The request could not be understood."),
    "internal_error": (500, "The application failed while handling the request."),
}

KINDS: Final[tuple[str, ...]] = tuple(_MESSAGES)
"""Every kind of the contract."""

KINDS_WITH_LIMIT: Final[tuple[str, ...]] = (
    "format_not_accepted",
    "file_too_large",
    "dimension_too_large",
    "columns_out_of_range",
)
"""The kinds the contract gives a ``limit``."""

UNKNOWN_ADDRESS_STATUSES: Final[tuple[int, ...]] = (404, 405)
"""Statuses ``invalid_request`` may also have, for an address or method not in the contract."""


def _known(kind: str) -> tuple[int, str]:
    try:
        return _MESSAGES[kind]
    except KeyError:
        raise ValueError(f"unknown kind: {kind!r}") from None


def status_for(kind: str) -> int:
    """The HTTP status the contract gives ``kind``."""
    return _known(kind)[0]


def problem(
    kind: str,
    message: str | None = None,
    limit: Limit | None = None,
    nearest_columns: int | None = None,
) -> Problem:
    """The contract's Problem for ``kind``, with the fixed message unless one is given.

    The kinds with a limit require it and the others refuse it; ``nearest_columns`` belongs to
    ``crop_too_large`` alone.
    """
    _, fixed_message = _known(kind)
    if kind in KINDS_WITH_LIMIT:
        if limit is None:
            raise ValueError(f"{kind} needs a limit")
    elif limit is not None:
        raise ValueError(f"{kind} takes no limit")
    if nearest_columns is not None and kind != "crop_too_large":
        raise ValueError(f"{kind} takes no nearest_columns")
    return Problem(
        kind=kind,
        message=fixed_message if message is None else message,
        limit=limit,
        nearest_columns=nearest_columns,
    )
