"""The committed stage list loads and names exactly the trace ids of the committed records
(spec FR-030a; contracts/stage-list.md, "How it is written for the 29 records")."""

import json
from pathlib import Path

from evaluation.stages import read_stages

ROOT = Path(__file__).resolve().parents[3]
TRACES = ROOT / "evaluation" / "traces"


def record_ids() -> list[str]:
    """The trace id of each committed record, read from its first line."""
    ids: list[str] = []
    for path in sorted(TRACES.glob("*.jsonl")):
        with path.open(encoding="utf-8") as lines:
            ids.append(json.loads(lines.readline())["trace_id"])
    return ids


def test_the_stage_list_names_exactly_the_records() -> None:
    stages = read_stages(TRACES / "stages.toml")
    listed = [trace.id for stage in stages.stages for trace in stage.traces]
    assert len(record_ids()) == 29
    assert sorted(listed) == sorted(record_ids())
