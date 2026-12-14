"""The three references are the toolbox's samples, copied unchanged (spec FR-001).

The references under evaluation/references/ are copies, never edited; each must equal the
sample it was copied from, byte for byte.
"""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
REFERENCES = ROOT / "evaluation" / "references"
SAMPLES = ROOT / "toolbox" / "samples" / "maps"

COPIES = {
    "castle.dd2vtt": "castle_map.dd2vtt",
    "mine.dd2vtt": "mine_map.dd2vtt",
    "tavern.dd2vtt": "tavern_map_grid.dd2vtt",
}


@pytest.mark.parametrize(("reference", "sample"), sorted(COPIES.items()))
def test_each_reference_equals_its_sample(reference: str, sample: str) -> None:
    copy = REFERENCES / reference
    assert copy.is_file(), f"{copy} is missing"
    assert copy.read_bytes() == (SAMPLES / sample).read_bytes()


def test_the_folder_holds_only_the_three_references() -> None:
    assert sorted(p.name for p in REFERENCES.iterdir()) == sorted(COPIES)
