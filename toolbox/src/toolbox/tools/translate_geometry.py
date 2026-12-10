"""The ``translate_geometry`` tool: its agent-facing description and its ``run`` function."""

from pathlib import Path
from typing import Final

from toolbox.core import geometry as core
from toolbox.models import ErrorCode, TranslateGeometryInput, TranslateGeometryOutput

DESCRIPTION: Final = (
    "Shift geometry between an area's own coordinates, measured from the area's top-left "
    "corner, and whole-map coordinates. Use it when you worked on a crop and need map "
    "coordinates, or the reverse. It only shifts: nothing is cut or scaled, and pixels are "
    "not converted (use `convert_points` for that). The area's origin is its top-left "
    "corner in whole-map coordinates, in grid cells, not pixels; the geometry is in grid "
    "cells too. Returns the shifted geometry with the same identifiers."
)
ERRORS: Final[tuple[ErrorCode, ...]] = ("invalid_input",)
INPUT: Final = TranslateGeometryInput
OUTPUT: Final = TranslateGeometryOutput
WRITES_TO_STORE: Final = False


def run(request: TranslateGeometryInput, root: Path) -> TranslateGeometryOutput:
    """Translate the request's geometry. Nothing is read from or written to the store at
    ``root``."""
    return TranslateGeometryOutput(
        geometry=core.translate_geometry(request.geometry, request.area_origin, request.direction)
    )
