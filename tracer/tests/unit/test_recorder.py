"""The recorder of real traces (task T035; FR-079). Test code testing test code.

A recording holds the provider-neutral turns an adapter returned, not raw HTTP and not the
provider's own items: it holds no header, no key and no signed thinking block.
"""

import json
from pathlib import Path

import pytest

from tests.conftest import RealToolbox
from tests.replay.adapter import ReplayAdapter, ask, turn
from tests.replay.recorder import (
    FORMAT,
    Recording,
    RecordingAdapter,
    RecordingError,
    load,
    record_trace,
    save,
)
from tests.replay.scripted import ScriptedModel
from tracer.adapters.base import ModelRequest, ModelTurn, ProviderFailure, UserEntry
from tracer.clock import RealClock
from tracer.trace.cost import Usage

REPOSITORY = Path(__file__).resolve().parents[3]
TAVERN = REPOSITORY / "toolbox" / "samples" / "maps" / "tavern_map_grid.png"
SIGNED = "c2lnbmF0dXJlLW9mLWEtdGhpbmtpbmctYmxvY2stdGhhdC1tdXN0LW5vdC1iZS1rZXB0"
USED = Usage(input_tokens=4, cached_input_tokens=1200, cache_write_tokens=300, output_tokens=57)


def request() -> ModelRequest:
    return ModelRequest(
        provider_model="some-model",
        system="You trace maps.",
        tools=(),
        conversation=(UserEntry(text="The map."),),
        effort="medium",
        reasoning=False,
        max_output_tokens=1000,
        timeout_seconds=30.0,
    )


def provider_turn() -> ModelTurn:
    """A turn as a provider's adapter gives it: its own items in the continuation."""
    return turn(
        ask("crop_region", "toolu_1", note="Looking.", region={"x": 0.0, "y": 0.0}),
        ask("end_phase", "toolu_2", note="Read."),
        text="Some words outside the actions.",
        usage=USED,
        continuation={"content": [{"type": "thinking", "signature": SIGNED}]},
    )


def recording(*turns: ModelTurn) -> Recording:
    return Recording(
        provider="anthropic",
        model_id="claude-opus",
        provider_model="claude-opus-5-5",
        effort="medium",
        map_file="tavern_map_grid.png",
        columns=25,
        recorded_on="2026-12-12",
        ending="completed",
        counts={"walls": 2, "portals": 1, "lights": 1},
        turns=turns,
    )


async def test_the_recording_adapter_gives_the_inner_turn_unchanged_and_keeps_it() -> None:
    given = provider_turn()
    adapter = RecordingAdapter(ReplayAdapter([given], RealClock()))

    answered = await adapter.call(request())

    assert answered is given
    assert adapter.turns == [given]


async def test_a_failure_of_the_inner_adapter_passes_through_and_is_not_a_turn() -> None:
    adapter = RecordingAdapter(ReplayAdapter([ProviderFailure("unavailable")], RealClock()))

    with pytest.raises(ProviderFailure):
        await adapter.call(request())

    assert adapter.turns == []


async def test_closing_the_recording_adapter_closes_the_inner_one() -> None:
    inner = ReplayAdapter([], RealClock())

    await RecordingAdapter(inner).aclose()

    assert inner.closed is True


def test_a_saved_recording_is_read_back_with_its_turns(tmp_path: Path) -> None:
    path = tmp_path / "a.json"
    save(path, recording(provider_turn(), turn(ask("finish", "toolu_3", note="Done."))))

    read = load(path)

    assert (read.provider, read.model_id, read.map_file, read.columns) == (
        "anthropic",
        "claude-opus",
        "tavern_map_grid.png",
        25,
    )
    assert read.counts == {"walls": 2, "portals": 1, "lights": 1}
    first, last = read.turns
    assert [(r.id, r.name) for r in first.tool_requests] == [
        ("toolu_1", "crop_region"),
        ("toolu_2", "end_phase"),
    ]
    assert first.tool_requests[0].arguments == {"note": "Looking.", "region": {"x": 0.0, "y": 0.0}}
    assert (first.text, first.stop, first.usage) == (
        "Some words outside the actions.",
        "actions",
        USED,
    )
    assert last.tool_requests[0].name == "finish"


def test_the_providers_own_items_are_not_kept(tmp_path: Path) -> None:
    """The continuation may hold signed blocks: the file names the requests in its place."""
    path = tmp_path / "a.json"
    save(path, recording(provider_turn()))

    assert SIGNED not in path.read_text(encoding="utf-8")
    assert "signature" not in path.read_text(encoding="utf-8")
    assert load(path).turns[0].continuation == {"replayed": ["toolu_1", "toolu_2"]}


def test_a_recording_is_readable_json_ending_with_a_new_line(tmp_path: Path) -> None:
    path = tmp_path / "a.json"
    save(path, recording(provider_turn()))

    text = path.read_text(encoding="utf-8")
    assert text.endswith("}\n") and json.loads(text)["format"] == FORMAT


def test_a_file_of_another_format_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "a.json"
    path.write_text(json.dumps({"format": FORMAT + 1, "turns": []}), encoding="utf-8")

    with pytest.raises(RecordingError, match="format"):
        load(path)


async def test_a_trace_is_recorded_from_map_to_export_and_plays_back_the_same(
    tmp_path: Path, real_toolbox: RealToolbox
) -> None:
    """The whole path of the recorder with the scripted model in a provider's place: the
    adapter the registry would build is wrapped, the trace runs through the service's
    requests, and the recording holds every turn and how the trace ended."""
    built: list[str] = []

    def build(key: str) -> ReplayAdapter:
        built.append(key)
        return ReplayAdapter(ScriptedModel(), RealClock())

    made = await record_trace(
        build=build,
        # Another provider's variable is in the environment too: its adapter is not built.
        environ={
            "ANTHROPIC_API_KEY": "sk-test-RECOGNISABLE-0123456789",
            "OPENAI_API_KEY": "sk-test-ANOTHER-0123456789",
        },
        toolbox=real_toolbox,
        map_path=TAVERN,
        columns=25,
        model_id="claude-opus",
        recorded_on="2026-12-12",
        work_dir=tmp_path,
    )

    assert (made.provider, made.model_id, made.provider_model, made.effort) == (
        "anthropic",
        "claude-opus",
        "claude-opus-5-5",
        "medium",
    )
    assert (made.map_file, made.columns, made.ending) == ("tavern_map_grid.png", 25, "completed")
    assert made.counts == {"walls": 2, "portals": 1, "lights": 1}
    assert [r.name for r in made.turns[-1].tool_requests] == ["end_phase", "finish"]
    assert len(made.turns) == 8
    assert built == ["sk-test-RECOGNISABLE-0123456789"]
    path = tmp_path / "made.json"
    save(path, made)
    assert "RECOGNISABLE" not in path.read_text(encoding="utf-8")
