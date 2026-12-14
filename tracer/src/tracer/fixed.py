"""The values fixed on purpose, each with its reason (task T006; data-model.md section 1).

Everything else that is a limit, a default, a price or a name is a setting of
``config/lightmaps.toml``, read by ``tracer.config``. A value is here only when changing it
would break a contract or a measured drawing, not a choice of the operator. A later task
scans the source for bare limits that are neither here nor in the settings (SC-019).
"""

import re
from typing import Final

CONTRACT_VERSION: Final[str] = "1.1.0"
"""The workspace contract version this code implements, so it is what the code states."""

SERVE_PORT: Final[int] = 8000
"""The port the service listens on: the contract and the frontend's proxy name it."""

API_PREFIX: Final[str] = "/api/v1"
"""The address prefix of every route: the contract and the frontend's proxy name it."""

COST_DECIMAL_PLACES: Final[int] = 6
"""A reported cost is rounded to this many decimal places: SC-011's precision."""

BYTES_PER_MEGABYTE: Final[int] = 1_048_576
"""The megabyte of ``[workspace].max_file_size_mb``: the workspace contract's own unit."""

SYSTEM_PROMPT_FILE: Final[str] = "system.md"
"""The system prompt's file in the prompts folder, which every trace needs (data-model.md)."""

STORE_ROOT: Final[str] = "/data"
"""Where the shared store's volume is mounted in every container (the store layout contract)."""

STORE_IMAGES_DIR: Final[str] = "images"
"""The store's folder for images: the store layout contract names it."""

STORE_DOCUMENTS_DIR: Final[str] = "documents"
"""The store's folder for documents: the store layout contract names it."""

IMAGE_ID_PREFIX: Final[str] = "img-"
"""An image's identifier begins with this, by the store layout contract."""

DOCUMENT_ID_PREFIX: Final[str] = "doc-"
"""A document's identifier begins with this, by the store layout contract."""

ID_HEX_DIGITS: Final[int] = 16
"""An identifier ends with the first 16 hexadecimal digits of the file's SHA-256 (store layout)."""

IMAGE_EXTENSIONS: Final[tuple[str, ...]] = ("png", "jpg", "webp")
"""The extensions an image is stored under, by its real type (store layout contract)."""

DOCUMENT_EXTENSION: Final[str] = "dd2vtt"
"""The extension of a stored document (store layout contract)."""

TEMPORARY_FILE_PREFIX: Final[str] = ".tmp-"
"""A file being written is named with this prefix, then renamed whole (store layout contract)."""

ITEM_ID_MAX_LENGTH: Final[int] = 64
"""The longest identifier of a wall, portal or light source: the toolbox's tool contract."""

ITEM_ID_PATTERN: Final[re.Pattern[str]] = re.compile(r"[A-Za-z0-9_.:\-]{1,64}")
"""An item's identifier is 1 to 64 letters, digits, ``_``, ``.``, ``:`` or ``-`` (the toolbox's
tool contract, model-actions.md). Use ``fullmatch``: ``match`` would let a newline follow."""

STOP_DEADLINE_SECONDS: Final[float] = 2.0
"""How long after a cancel request the trace must have ended, as tests check it: FR-043's own
number, not a choice."""

EXIT_COMPLETED: Final[int] = 0
"""Exit status: the trace completed (contracts/cli.md)."""

EXIT_CONFIGURATION: Final[int] = 1
"""Exit status: the configuration could not be used, or the command was given wrongly."""

EXIT_REFUSED: Final[int] = 2
"""Exit status: refused before any model call (map, columns, crop, model or its key)."""

EXIT_CANCELLED: Final[int] = 3
"""Exit status: the trace was cancelled."""

EXIT_FAILED: Final[int] = 4
"""Exit status: the trace failed."""

EXIT_CAPPED: Final[int] = 5
"""Exit status: the trace was stopped at the budget cap."""

NUMBER_SIZE_PX: Final[int] = 12
"""The size of the numbers on the numbered view's edges: legible on every line (research R8)."""

NUMBER_LEAST_SIZE_PX: Final[int] = 9
"""The numbers are never drawn smaller: at 9 px they were legible but close (research R8)."""

NUMBER_STEPS: Final[tuple[int, ...]] = (1, 2, 5, 10)
"""Every 1st, 2nd, 5th or 10th line is numbered, the first that keeps numbers apart (R8)."""

VIEW_MARGIN_PX: Final[int] = 32
"""The margin outside the map that holds the numbers: room for three digits at the size above."""

GRID_LINE_WIDTH_PX: Final[int] = 1
"""The width of a grid line that is not numbered, so that the map shows through (research R8)."""

GRID_NUMBERED_LINE_WIDTH_PX: Final[int] = 2
"""The width of a numbered grid line, drawn heavier than the others when lines are skipped."""

VIEW_BACKGROUND: Final[tuple[int, int, int]] = (255, 255, 255)
"""The colour of the margins of the numbered view: plain, so that the numbers stand out."""

VIEW_NUMBER_COLOUR: Final[tuple[int, int, int]] = (20, 40, 160)
"""The colour of the numbers on the numbered view: the same blue as its grid lines."""

VIEW_LINE_DARK: Final[tuple[int, int, int, int]] = (20, 40, 160, 255)
"""A numbered grid line (RGBA): fully opaque, the darker shade of research R8."""

VIEW_LINE_LIGHT: Final[tuple[int, int, int, int]] = (20, 40, 160, 90)
"""A grid line that is not numbered (RGBA): the same blue, translucent, the lighter shade."""

VIEW_LABEL_GAP_PX: Final[int] = 3
"""The least clear space between two neighbouring numbers, and between a number and the map."""

VIEW_ORIENTATION_CELL_PX: Final[int] = 8
"""A cell drawn narrower than this cannot be told apart from its neighbours (R8: 6.4 px was not)."""

TEAM_ROLE_ORDER: Final[tuple[str, ...]] = ("walls", "portals", "lights", "reviewer")
"""The order in which the roles work on a tile: the design of the team, not a tuning."""

TILE_ORDER: Final[str] = "rows from the top, each from the left"
"""The order in which the tiles are worked on, which the spec states (FR-009). It is what the
cutting rule's numbering follows; there is no other order to choose."""

CANDIDATE_ID_PATTERN: Final[re.Pattern[str]] = re.compile(r"c[0-9]+")
"""``c`` and digits is the identifier of a candidate line handed to the walls role, and is
reserved: no item may be placed under it (the team's actions contract). Use ``fullmatch``."""

PIECE_SUFFIXES: Final[tuple[str, str]] = (".1", ".2")
"""What is added to a wall's identifier to name the pieces an opening leaves of it: part of
the team's actions contract, which the prompts and the results of ``open_wall`` state."""

LARGEST_ENLARGEMENT: Final[int] = 8
"""The most a tile is enlarged for a model: the toolbox's own bound on ``scale``."""

TEAM_TOOLS: Final[tuple[str, ...]] = (
    "crop_region",
    "overlay_geometry",
    "detect_segments",
    "snap_points",
    "merge_segments",
    "join_endpoints",
)
"""The six toolbox actions a role of the team may be offered: the table of the team's actions
contract. Which of them each role is offered is a setting."""

JOIN_OVERLAP_PX: Final[int] = 256
"""How many pixels of the map two neighbouring parts share at least, when a hand-over's
picture is beyond the toolbox's largest and is drawn in parts (``tracer.team.pictures``). The
two may differ only where the toolbox wrote a label; the join goes around such a difference,
and the overlap is many labels high, so that a difference never reaches from its first line
to its last. Fixed because it follows from how the toolbox draws, not from anything a user
would tune."""

USER_MODEL: Final[str] = "user"
"""What a role's ``model`` setting says to mean the model the user picked. It is a word of the
configuration's own format, as a table's name is."""


SKIPPED_LISTED: Final[int] = 8
"""The most areas, or near misses, listed in the answer to an ending that skipped something
(spec FR-019a): the answer is a short list, and says how many more there are."""

TOUCHING_CELLS: Final[float] = 1e-6
"""Nearer than this, in cells, an end of a wall touches what it lies at: two ends computed
to the same point may differ in their last digits."""
