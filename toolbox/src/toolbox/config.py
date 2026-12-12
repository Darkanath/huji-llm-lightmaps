"""Every size, limit and tolerance of the toolbox, read once at startup.

The values come from the ``[toolbox]`` table of the shared configuration file named by
``$LIGHTMAPS_CONFIG`` (``config/lightmaps.toml`` in the repository, mounted by Compose). The
file is read when this module is first imported, before any model or tool is built, so the
schemas the server advertises and the refusals it makes follow the file. A setting the file
leaves out keeps its default, the value in ``DEFAULTS``; with ``$LIGHTMAPS_CONFIG`` unset,
every setting does. Other tables in the file belong to other services and are ignored.

A file that names an unknown setting, gives a setting the wrong type or a value that is not
positive, or sets a default outside its own bound, stops the toolbox at startup with
``ConfigError``: a typo never silently falls back to a default.

Tolerances are distances in grid cells (FR-049, FR-050), except those in degrees. The output
rounding and the OpenCV thread count are not settings: research.md R10 fixes them so that the
same input always gives the same output.
"""

import os
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Final

CONFIG_VARIABLE: Final = "LIGHTMAPS_CONFIG"
"""Names the shared configuration file. Unset: every setting has its default."""
SECTION: Final = "toolbox"
"""The file's table that holds the toolbox's settings."""

type Number = int | float

DEFAULTS: Final[Mapping[str, Number]] = {
    # Tolerance defaults, in cells.
    "snap_tolerance": 0.25,
    "join_tolerance": 0.10,
    "merge_gap_tolerance": 0.10,
    "duplicate_tolerance": 0.10,
    "merge_offset_tolerance": 0.05,
    "curve_deviation": 0.05,
    "min_candidate_length": 0.5,
    "merge_angle_tolerance_deg": 2.0,
    # Bounds on what a caller may pass.
    "max_tolerance": 2,
    "max_merge_angle_tolerance_deg": 15,
    "max_candidates": 60,
    "largest_max_candidates": 500,
    "max_proposals": 5,
    "largest_max_proposals": 10,
    "max_areas": 256,
    "max_points": 10000,
    "max_item_id_length": 64,
    # Image limits.
    "max_input_image_px": 8192,
    "max_output_image_px": 4096,
    "max_scale": 8,
    # Export checks stated in pixels.
    "export_cell_size_tolerance_px": 0.01,
    "export_map_size_tolerance_px": 1.0,
    # The grid search range of propose_grids.
    "min_cell_px": 12.0,
    "max_cell_px": 300.0,
    "min_cells_across": 3.0,
    "max_cell_multiples": 12,
    "min_lag_px": 8.0,
}
"""Every setting and its default. A default is written as it appears in the committed JSON
Schemas (``8``, not ``8.0``), so the defaults reproduce them byte for byte."""

WHOLE: Final = frozenset(
    {
        "max_candidates",
        "largest_max_candidates",
        "max_proposals",
        "largest_max_proposals",
        "max_areas",
        "max_points",
        "max_item_id_length",
        "max_input_image_px",
        "max_output_image_px",
        "max_cell_multiples",
    }
)
"""The settings that must be whole numbers. Every other setting may be any number."""

_ORDERED: Final = (
    ("snap_tolerance", "max_tolerance"),
    ("join_tolerance", "max_tolerance"),
    ("merge_gap_tolerance", "max_tolerance"),
    ("duplicate_tolerance", "max_tolerance"),
    ("merge_offset_tolerance", "max_tolerance"),
    ("curve_deviation", "max_tolerance"),
    ("min_candidate_length", "max_tolerance"),
    ("merge_angle_tolerance_deg", "max_merge_angle_tolerance_deg"),
    ("max_candidates", "largest_max_candidates"),
    ("max_proposals", "largest_max_proposals"),
    ("min_cell_px", "max_cell_px"),
)
"""Pairs (default, bound): a default must not exceed the bound that applies to it."""


class ConfigError(Exception):
    """The shared configuration file cannot be used. Raised at startup, never during a call."""


def load(environ: Mapping[str, str]) -> dict[str, Number]:
    """The settings: the defaults, overridden by the file ``environ`` names, if any."""
    settings = dict(DEFAULTS)
    location = environ.get(CONFIG_VARIABLE, "").strip()
    if not location:
        return settings
    path = Path(location)
    try:
        document = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ConfigError(f"${CONFIG_VARIABLE} names {path}, which cannot be read: {exc}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path} is not valid TOML: {exc}") from exc
    table: object = document.get(SECTION, {})
    if not isinstance(table, dict):
        raise ConfigError(f"{path}: [{SECTION}] must be a table")
    for key, value in table.items():  # pyright: ignore[reportUnknownVariableType]
        settings[str(key)] = _checked(path, str(key), value)  # pyright: ignore[reportUnknownArgumentType]
    for default, bound in _ORDERED:
        if settings[default] > settings[bound]:
            raise ConfigError(
                f"{path}: {default} is {settings[default]}, more than {bound}, {settings[bound]}"
            )
    if settings["max_scale"] < 1:
        raise ConfigError(f"{path}: max_scale is {settings['max_scale']}, less than 1")
    return settings


def _checked(path: Path, key: str, value: object) -> Number:
    if key not in DEFAULTS:
        raise ConfigError(f"{path}: [{SECTION}] has no setting {key!r}")
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ConfigError(f"{path}: {key} must be a number, got {value!r}")
    if key in WHOLE and not isinstance(value, int):
        raise ConfigError(f"{path}: {key} must be a whole number, got {value!r}")
    if not value > 0:
        raise ConfigError(f"{path}: {key} must be greater than 0, got {value!r}")
    return value


_SETTINGS: Final = load(os.environ)


def _float(key: str) -> float:
    return _SETTINGS[key]


def _int(key: str) -> int:
    value = _SETTINGS[key]
    assert isinstance(value, int)
    return value


# Tolerances, in cells.
SNAP_TOLERANCE: Final = _float("snap_tolerance")
"""``snap_points``: farthest a point moves to a target."""
JOIN_TOLERANCE: Final = _float("join_tolerance")
"""``join_endpoints``: farthest apart two ends may be and still be joined."""
MERGE_GAP_TOLERANCE: Final = _float("merge_gap_tolerance")
"""``merge_segments``: largest gap bridged between collinear walls."""
DUPLICATE_TOLERANCE: Final = _float("duplicate_tolerance")
"""``combine_areas``: how close two items must be to count as one."""
MERGE_OFFSET_TOLERANCE: Final = _float("merge_offset_tolerance")
"""``merge_segments``: largest sideways distance still treated as collinear."""
CURVE_DEVIATION: Final = _float("curve_deviation")
"""``detect_segments``: how far a chain may stray from the curve it follows."""
MIN_CANDIDATE_LENGTH: Final = _float("min_candidate_length")
"""``detect_segments``: shortest straight candidate."""

MERGE_ANGLE_TOLERANCE_DEG: Final = _float("merge_angle_tolerance_deg")
"""``merge_segments``: largest difference in direction still treated as collinear, in degrees."""

# Bounds on what a caller may pass.
MAX_TOLERANCE: Final = _float("max_tolerance")
"""Largest distance tolerance any tool accepts, in cells."""
MAX_MERGE_ANGLE_TOLERANCE_DEG: Final = _float("max_merge_angle_tolerance_deg")
"""Largest ``angle_tolerance_deg`` ``merge_segments`` accepts, in degrees."""

# Counts.
MAX_CANDIDATES: Final = _int("max_candidates")
"""``detect_segments``: candidates returned by default."""
LARGEST_MAX_CANDIDATES: Final = _int("largest_max_candidates")
"""``detect_segments``: largest ``max_candidates`` accepted."""
MAX_PROPOSALS: Final = _int("max_proposals")
"""``propose_grids``: proposals returned by default."""
LARGEST_MAX_PROPOSALS: Final = _int("largest_max_proposals")
"""``propose_grids``: largest ``max_proposals`` accepted."""
MAX_AREAS: Final = _int("max_areas")
"""``combine_areas``: most areas in one call."""
MAX_POINTS: Final = _int("max_points")
"""``convert_points`` and ``snap_points``: most points in one call."""
MAX_ITEM_ID_LENGTH: Final = _int("max_item_id_length")
"""Longest identifier of a wall, door or light, in characters."""

# Output rounding (research.md R10): floats are rounded once, at the output boundary. Fixed.
ROUND_CELLS_DECIMALS: Final = 6
ROUND_PX_DECIMALS: Final = 3

# Image limits.
MAX_INPUT_IMAGE_PX: Final = _int("max_input_image_px")
"""Largest image any tool reads, in pixels on the longer side."""
MAX_OUTPUT_IMAGE_PX: Final = _int("max_output_image_px")
"""Largest image an image tool returns, in pixels on the longer side."""
MAX_SCALE: Final = _float("max_scale")
"""Largest enlargement an image tool applies."""

# The two export checks stated in pixels (data-model.md "Coordinate systems").
EXPORT_CELL_SIZE_TOLERANCE_PX: Final = _float("export_cell_size_tolerance_px")
"""Farthest a cell size may be from a whole number and still be exported (FR-059)."""
EXPORT_MAP_SIZE_TOLERANCE_PX: Final = _float("export_map_size_tolerance_px")
"""Largest disagreement between ``map_size * pixels_per_grid`` and the image size."""

# The grid search range of ``propose_grids`` (research.md R5).
MIN_CELL_PX: Final = _float("min_cell_px")
MAX_CELL_PX: Final = _float("max_cell_px")
"""The cell sizes looked for, in pixels. SC-003 asks for 20 to 200 pixels."""
MIN_CELLS_ACROSS: Final = _float("min_cells_across")
"""No cell size of which fewer than this many fit across the image's shorter side."""
MAX_CELL_MULTIPLES: Final = _int("max_cell_multiples")
"""Most multiples of a candidate size used to measure it to a fraction of a pixel."""
MIN_LAG_PX: Final = _float("min_lag_px")
"""Autocorrelation below this lag shows the width of single lines, not their spacing."""

# Determinism (research.md R10). Fixed.
OPENCV_THREADS: Final = 1
"""Fixed, so results do not depend on the number of processor cores."""
