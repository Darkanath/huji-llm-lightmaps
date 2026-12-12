"""The recorded Google trace, replayed from map to a valid export (task T042; FR-079).

The recording is one real trace of the tavern sample map made on 2026-12-12 with
``gemini-neon`` at medium effort, in the screen, kept as the provider-neutral turns the adapter
returned (as ``tests/replay/recorder.py`` keeps them). Here those turns are played by the
replay adapter through the service's own requests, against the **real toolbox**: the same
map, the same grid, the commit checks as they are today, and the file built and validated by
the toolbox. No provider is called.
"""

import json
from pathlib import Path

from tests.conftest import RealToolbox
from tests.replay.recorded import GOOGLE, committed_before, replayed
from tests.replay.recorder import load
from tests.replay.service import API

HEADER = "lightmaps-export-completeness"


def test_the_recording_is_a_whole_trace_of_the_sample_map() -> None:
    recording = load(GOOGLE)

    assert (recording.provider, recording.model_id) == ("google", "gemini-neon")
    assert (recording.map_file, recording.columns) == ("tavern_map_grid.png", 25)
    assert (recording.effort, recording.ending) == ("medium", "completed")
    assert [request.name for request in recording.turns[-1].tool_requests][-1] == "finish"
    assert all(turn.stop == "actions" for turn in recording.turns)
    assert recording.counts["walls"] > 0 and recording.counts["portals"] > 0
    assert committed_before(recording, len(recording.turns)) == recording.counts


async def test_the_recorded_trace_goes_from_map_to_a_valid_export(
    tmp_path: Path, real_toolbox: RealToolbox
) -> None:
    recording = load(GOOGLE)
    async with replayed(tmp_path, real_toolbox, recording) as served:
        map_id = await served.map()
        events = await served.trace(map_id)

        response = await served.http.get(f"{API}/maps/{map_id}/export")

    assert events[-1]["type"] == "completed"
    assert events[-1]["counts"] == recording.counts
    assert len(served.adapter.requests) == len(recording.turns)
    placed = [event for event in events if event["type"].endswith("_placed")]
    assert len(placed) == sum(recording.counts.values())

    # The service gives the file only after the toolbox has validated it.
    assert response.status_code == 200, response.text
    assert response.headers[HEADER] == "complete"
    document = json.loads(response.content)
    assert document["resolution"]["map_size"] == {"x": 25, "y": 25}
    assert document["resolution"]["pixels_per_grid"] == 70
    assert len(document["portals"]) == recording.counts["portals"]
    assert len(document["lights"]) == recording.counts["lights"]
    assert sum(len(line) - 1 for line in document["line_of_sight"]) >= 1


async def test_the_replay_is_the_same_trace_every_time(
    tmp_path: Path, real_toolbox: RealToolbox
) -> None:
    recording = load(GOOGLE)
    seen: list[list[tuple[str, str]]] = []
    for attempt in ("first", "second"):
        folder = tmp_path / attempt
        folder.mkdir()
        async with replayed(folder, real_toolbox, recording) as served:
            events = await served.trace(await served.map())
        seen.append([(e["type"], e.get("id", e.get("tool", ""))) for e in events])

    assert seen[0] == seen[1]
