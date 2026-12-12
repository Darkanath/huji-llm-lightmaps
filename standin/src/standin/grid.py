"""The grid rule of the workspace contract (``contracts/workspace/v1/README.md``, CR-002).

A pure calculation: no request, no image, no setting is read here. The maximum number of
columns is always given by the caller, who has it from the configuration.

Consent to a crop (step 6 of the rule) is not decided here: it depends on what the request
says, not on the numbers. The caller compares ``UsableGrid.exact`` with the consent given.

``proposed_columns`` is not of the contract's rule. It is how this service turns the cell
size a proposal aims at into a number of columns the rule accepts.
"""

from dataclasses import dataclass
from typing import Literal

RefusalKind = Literal[
    "columns_out_of_range",
    "cell_too_small",
    "no_complete_row",
    "crop_too_large",
]


@dataclass(frozen=True, slots=True)
class UsableGrid:
    """A grid that can be confirmed, with the crop that confirming it would make."""

    columns: int
    rows: int
    cell_size_px: int
    crop_right_px: int
    crop_bottom_px: int
    exact: bool
    """Both crops are zero."""


@dataclass(frozen=True, slots=True)
class GridRefusal:
    """Why a number of columns cannot be used."""

    kind: RefusalKind
    nearest_columns: int | None = None
    """Only with ``crop_too_large``: the nearest usable number of columns, if there is one."""


def calculate_grid(
    *, width: int, height: int, columns: int, max_columns: int
) -> UsableGrid | GridRefusal:
    """Apply the grid rule to an original image of ``width`` by ``height`` pixels.

    The steps are applied in the rule's order, so the first refusal that applies is given.
    """
    result = _apply_steps(width, height, columns, max_columns)
    if isinstance(result, GridRefusal) and result.kind == "crop_too_large":
        return GridRefusal(
            kind=result.kind,
            nearest_columns=_nearest_usable_columns(width, height, columns, max_columns),
        )
    return result


def proposed_columns(*, width: int, height: int, cell_px: int, max_columns: int) -> int | None:
    """The usable number of columns whose cells are nearest to ``cell_px`` pixels wide.

    1. The aim is ``width / cell_px`` rounded to the nearest whole number, a half upwards.
    2. An aim below 1 is 1, and an aim above ``max_columns`` is ``max_columns``.
    3. If the grid rule accepts the aim for this image, it is the answer.
    4. Otherwise the answer is the usable number of columns nearest to the aim; of two
       equally near, the smaller: the rule's own choice of ``nearest_columns``.

    ``None`` when no number of columns from 1 to ``max_columns`` is usable for this image.
    """
    aim = (2 * width + cell_px) // (2 * cell_px)  # Whole numbers only: no rounding of a float.
    aim = min(max(aim, 1), max_columns)
    if isinstance(_apply_steps(width, height, aim, max_columns), UsableGrid):
        return aim
    return _nearest_usable_columns(width, height, aim, max_columns)


def _apply_steps(
    width: int, height: int, columns: int, max_columns: int
) -> UsableGrid | GridRefusal:
    """Steps 1 to 5 of the rule, without looking for the nearest usable number of columns."""
    # Step 1.
    if not 1 <= columns <= max_columns:
        return GridRefusal(kind="columns_out_of_range")

    # Step 2.
    cell = width // columns
    if cell < 1:
        return GridRefusal(kind="cell_too_small")

    # Step 3.
    rows = height // cell
    if rows < 1:
        return GridRefusal(kind="no_complete_row")

    # Step 4.
    crop_right = width - columns * cell
    crop_bottom = height - rows * cell

    # Step 5.
    if crop_right >= cell or crop_bottom >= cell:
        return GridRefusal(kind="crop_too_large")

    return UsableGrid(
        columns=columns,
        rows=rows,
        cell_size_px=cell,
        crop_right_px=crop_right,
        crop_bottom_px=crop_bottom,
        exact=crop_right == 0 and crop_bottom == 0,
    )


def _nearest_usable_columns(width: int, height: int, columns: int, max_columns: int) -> int | None:
    """The usable number of columns from 1 to ``max_columns`` nearest to ``columns``.

    Of two equally near, the smaller. ``None`` when no number of columns is usable.
    """
    for distance in range(1, max_columns):
        # The smaller candidate first, so that it wins when both are usable.
        for candidate in (columns - distance, columns + distance):
            if isinstance(_apply_steps(width, height, candidate, max_columns), UsableGrid):
                return candidate
    return None
