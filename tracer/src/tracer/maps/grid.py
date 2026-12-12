"""The grid rule (task T008; contracts/workspace/v1/README.md "The grid rule", data-model.md
section 2 "Confirmed grid", FR-010, FR-015).

A pure calculation: it takes the original image's size, the columns asked for, the configured
``max_columns`` and the consent to a crop, and returns the grid or raises ``GridRefusal``
carrying the contract's ``kind``. It reads no settings and touches no image.
"""

from dataclasses import dataclass

MAX_COLUMNS_NAME = "max_columns"
"""The name of the limit in the contract's ``Limit`` (the same name as in Settings)."""


class GridRefusal(Exception):
    """A refusal of the grid rule, with the fields the contract's ``Problem`` carries."""

    def __init__(
        self,
        kind: str,
        *,
        limit_name: str | None = None,
        limit_value: int | None = None,
        nearest_columns: int | None = None,
    ) -> None:
        super().__init__(kind)
        self.kind = kind
        self.limit_name = limit_name
        self.limit_value = limit_value
        self.nearest_columns = nearest_columns


@dataclass(frozen=True)
class ConfirmedGrid:
    """The grid the rule gives (the first five fields of the data model's "Confirmed grid")."""

    columns: int
    rows: int
    cell_size_px: int
    crop_right_px: int
    crop_bottom_px: int

    @property
    def exact(self) -> bool:
        """True when nothing is cropped."""
        return self.crop_right_px == 0 and self.crop_bottom_px == 0


def _calculate(width: int, height: int, columns: int) -> ConfirmedGrid | str:
    """Steps 2 to 5: the grid, or the kind of the refusal (no consent involved)."""
    cell = width // columns
    if cell < 1:
        return "cell_too_small"
    rows = height // cell
    if rows < 1:
        return "no_complete_row"
    crop_right = width - columns * cell
    crop_bottom = height - rows * cell
    if crop_right >= cell or crop_bottom >= cell:
        return "crop_too_large"
    return ConfirmedGrid(columns, rows, cell, crop_right, crop_bottom)


def _nearest_usable(width: int, height: int, columns: int, max_columns: int) -> int | None:
    """The usable number of columns from 1 to ``max_columns`` nearest to ``columns``.

    Of two equally near, the smaller; ``None`` when none is usable."""
    best: int | None = None
    for candidate in range(1, max_columns + 1):
        if not isinstance(_calculate(width, height, candidate), ConfirmedGrid):
            continue
        if best is None or abs(candidate - columns) < abs(best - columns):
            best = candidate
    return best


def confirm_grid(
    width: int, height: int, columns: int, max_columns: int, *, crop_consent: bool
) -> ConfirmedGrid:
    """Apply the seven steps in order; the first refusal that applies is raised."""
    if isinstance(columns, bool) or not 1 <= columns <= max_columns:
        raise GridRefusal(
            "columns_out_of_range", limit_name=MAX_COLUMNS_NAME, limit_value=max_columns
        )
    result = _calculate(width, height, columns)
    if isinstance(result, str):
        if result == "crop_too_large":
            raise GridRefusal(
                result, nearest_columns=_nearest_usable(width, height, columns, max_columns)
            )
        raise GridRefusal(result)
    if not result.exact and not crop_consent:
        raise GridRefusal("crop_consent_required")
    return result


def crop_box(grid: ConfirmedGrid) -> tuple[int, int, int, int]:
    """The working image's box in the original (step 7): left, top, right, bottom."""
    return (0, 0, grid.columns * grid.cell_size_px, grid.rows * grid.cell_size_px)
