"""The stand-in's sample file, ``standin/fixtures/sample.dd2vtt``, is a valid Universal VTT file.

The stand-in backend of the workspace screen gives this one file for every download
(specs/002-ui-workspace: FR-092, SC-017, research.md R15). The stand-in does not import the
toolbox, so it cannot check the file itself, and the toolbox's validation is the one definition
of "valid". The proof therefore lives here: the file's bytes go into a store and through the
``validate_uvtt`` tool, exactly as a document the toolbox assembled would. The end-to-end test
of the screen then checks that every downloaded file is this file, byte for byte.

The file is made by ``standin/scripts/make_sample.sh``, with the toolbox's own command line,
from a small generated image. If the validation changes and the file no longer passes, run that
script again and commit the result.

A missing file fails these tests. It never skips them: a skipped test would let a missing
sample pass unnoticed.
"""

import json
from pathlib import Path
from typing import Any, Final

from toolbox.models import ValidateUvttInput, ValidateUvttOutput
from toolbox.store.documents import DocumentStore
from toolbox.tools import validate_uvtt

REPOSITORY: Final = Path(__file__).resolve().parents[3]
SAMPLE_PATH: Final = REPOSITORY / "standin" / "fixtures" / "sample.dd2vtt"

SMALL_BYTES: Final = 100_000
"""What "small" means here. research.md R15 asks for a small file and names what it is not:
the existing exports, 2 to 3 megabytes each because they embed a drawn map. A plain generated
image of a few cells, with a few walls, a portal and a light, is far below this bound."""


def _sample_bytes() -> bytes:
    assert SAMPLE_PATH.is_file(), (
        f"the stand-in's sample file is missing: {SAMPLE_PATH}. "
        "Make it with standin/scripts/make_sample.sh and commit it."
    )
    return SAMPLE_PATH.read_bytes()


def _sample_document() -> dict[str, Any]:
    return json.loads(_sample_bytes())


def _listed(result: ValidateUvttOutput) -> str:
    """The problems found, one per line, for an assertion message."""
    lines = [f"  {p.path or '/'} {p.code}: {p.message}" for p in result.problems]
    return "\n".join(lines) or "  (none listed)"


def test_the_sample_passes_validate_uvtt(tmp_path: Path) -> None:
    document_id = DocumentStore(tmp_path).put(_sample_bytes())
    result = validate_uvtt.run(ValidateUvttInput(document_id=document_id), tmp_path)
    remedy = "Make it again with standin/scripts/make_sample.sh."
    assert result.valid is True, (
        f"{SAMPLE_PATH} is not a valid Universal VTT file:\n{_listed(result)}\n{remedy}"
    )
    assert result.problems == [], (
        f"{SAMPLE_PATH} is reported valid, with problems:\n{_listed(result)}\n{remedy}"
    )


def test_the_sample_records_a_confirmed_grid(tmp_path: Path) -> None:
    # A document built from an unconfirmed grid is flagged as such, and is not what an export
    # from a confirmed grid gives (constitution, Principle VII). Null would mean the file
    # carries no record, so it was not made by the toolbox.
    document_id = DocumentStore(tmp_path).put(_sample_bytes())
    result = validate_uvtt.run(ValidateUvttInput(document_id=document_id), tmp_path)
    assert result.grid_unconfirmed is False, (
        f"{SAMPLE_PATH} must record a confirmed grid; "
        f"validate_uvtt reports grid_unconfirmed={result.grid_unconfirmed}"
    )


def test_the_sample_holds_walls_a_portal_a_light_and_an_image() -> None:
    document = _sample_document()
    assert len(document["line_of_sight"]) >= 1, "the sample holds no wall"
    assert len(document["portals"]) >= 1, "the sample holds no portal"
    assert len(document["lights"]) >= 1, "the sample holds no light"
    assert document["image"], "the sample embeds no image"


def test_the_sample_is_small() -> None:
    size = len(_sample_bytes())
    assert size < SMALL_BYTES, (
        f"{SAMPLE_PATH} is {size} bytes; the sample is made from a small generated image "
        f"and stays under {SMALL_BYTES} bytes"
    )
