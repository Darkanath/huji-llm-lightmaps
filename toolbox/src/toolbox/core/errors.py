"""Typed errors, one class per tool error code.

Core and the store raise these. The adapters turn any of them into the JSON body of
``tool_error.json`` with ``body()``, so a failure is reported the same way everywhere. Each
class's meaning and default remedy are the "Meaning" and "What the caller should do" columns of
the tool catalogue.
"""

from typing import ClassVar, Final, Self

from toolbox import config
from toolbox.models import ErrorCode, ToolErrorBody

INTERNAL_ERROR_MESSAGE: Final = "An unexpected failure occurred; details are in the server log."


class ToolError(Exception):
    """A failure a tool reports to its caller."""

    code: ClassVar[ErrorCode]
    meaning: ClassVar[str]
    """What the code means, in one line. Text for the catalogue only: it is not part of the
    error body and changes no behaviour."""
    default_remedy: ClassVar[str]

    def __init__(
        self,
        message: str,
        *,
        field: str | None = None,
        accepted: str | None = None,
        remedy: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.field = field
        self.accepted = accepted
        self.remedy = self.default_remedy if remedy is None else remedy

    def body(self) -> ToolErrorBody:
        return ToolErrorBody(
            code=self.code,
            field=self.field,
            message=self.message,
            accepted=self.accepted,
            remedy=self.remedy,
        )


class InvalidInput(ToolError):
    code = "invalid_input"
    meaning = "A value is missing, misspelt, of the wrong type or out of range"
    default_remedy = "Correct the named field"


class ImageNotFound(ToolError):
    code = "image_not_found"
    meaning = "No image has that identifier"
    default_remedy = "Use an identifier returned by a tool or by the upload"


class DocumentNotFound(ToolError):
    code = "document_not_found"
    meaning = "No document has that identifier"
    default_remedy = "Use an identifier returned by `assemble_uvtt`"


class ImageUnreadable(ToolError):
    code = "image_unreadable"
    meaning = "The file is not a readable PNG, JPEG or WebP"
    default_remedy = "Supply another image"


class ImageTooLarge(ToolError):
    code = "image_too_large"
    meaning = f"The image exceeds {config.MAX_INPUT_IMAGE_PX} pixels on its longer side"
    default_remedy = "Supply a smaller image"


class RegionOutOfBounds(ToolError):
    code = "region_out_of_bounds"
    meaning = "The region is not inside the image"
    default_remedy = "Use a region within the stated image size"


class OutputTooLarge(ToolError):
    code = "output_too_large"
    meaning = f"The enlarged image would exceed {config.MAX_OUTPUT_IMAGE_PX} pixels"
    default_remedy = "Use the stated largest scale, or a smaller region"


class DuplicateId(ToolError):
    code = "duplicate_id"
    meaning = "Two items share an identifier"
    default_remedy = "Make identifiers unique"


class CellSizeMissing(ToolError):
    """No grid where one is required. Never suggests a pixel tolerance instead (FR-054)."""

    code = "cell_size_missing"
    meaning = "No grid was supplied where one is required"
    default_remedy = "Resolve a cell size: detect, estimate or ask the user"


class GridUnconfirmed(ToolError):
    """The grid is not confirmed. Never names the override that would bypass this (FR-056)."""

    code = "grid_unconfirmed"
    meaning = "The grid is not confirmed, whatever its source"
    default_remedy = "Ask the user to confirm the grid, showing its cell size, origin and source"

    def __init__(
        self,
        message: str,
        *,
        field: str | None = None,
        accepted: str | None = None,
        remedy: str | None = None,
    ) -> None:
        for text in (message, accepted, remedy):
            if text is not None and "allow_unconfirmed_grid" in text:
                raise ValueError("a grid_unconfirmed error must not mention allow_unconfirmed_grid")
        super().__init__(message, field=field, accepted=accepted, remedy=remedy)


class GridNotExportable(ToolError):
    code = "grid_not_exportable"
    meaning = "The cell size is not a whole number of pixels"
    default_remedy = (
        "Round the cell size to a whole number and ask the user to confirm the rounded grid, "
        "then export. Never round without confirmation"
    )


class GeometryOutOfBounds(ToolError):
    code = "geometry_out_of_bounds"
    meaning = "An item lies outside the map"
    default_remedy = "Clip the geometry to the map"


class InternalError(ToolError):
    """An unexpected failure. The caller sees a fixed message; the detail goes to the log."""

    code = "internal_error"
    meaning = "An unexpected failure; details are in the server log"
    default_remedy = "Report it; retrying will not help"

    def __init__(
        self,
        message: str = INTERNAL_ERROR_MESSAGE,
        *,
        field: str | None = None,
        accepted: str | None = None,
        remedy: str | None = None,
    ) -> None:
        # Whatever is passed, nothing but the fixed message reaches the caller.
        del message, field, accepted
        super().__init__(INTERNAL_ERROR_MESSAGE, remedy=remedy)

    @classmethod
    def from_exception(cls, cause: BaseException) -> Self:
        error = cls()
        error.__cause__ = cause
        return error


ERRORS: Final[dict[ErrorCode, type[ToolError]]] = {
    error.code: error
    for error in (
        InvalidInput,
        ImageNotFound,
        DocumentNotFound,
        ImageUnreadable,
        ImageTooLarge,
        RegionOutOfBounds,
        OutputTooLarge,
        DuplicateId,
        CellSizeMissing,
        GridUnconfirmed,
        GridNotExportable,
        GeometryOutOfBounds,
        InternalError,
    )
}
"""Each error class by its code."""
