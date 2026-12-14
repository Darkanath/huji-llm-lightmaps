"""The committed records scored again give the committed data file of the latest run, byte
for byte (spec SC-005, SC-007). Run on request: `uv run pytest -m first_report`.

The latest run is `final`: the 31 records of `evaluation/traces`, scored with the portals
measured, listed and drawn by length (`data_version` 1.2.0). The earlier runs are kept beside
it and are not made again: `first` (1.0.0, portals by count), `portals-by-length` (1.1.0,
found and right by length, the lists by the matching) and `portals-drawn-by-length` (1.2.0,
the 29 records of the first report).

The committed configuration is used with only its three paths made absolute and the
results written to a folder of the test's own; the data file holds no path.
"""

import json
from pathlib import Path

import pytest

from evaluation import cli
from evaluation.config import CONFIG_VARIABLE

ROOT = Path(__file__).resolve().parents[3]
COMMITTED = ROOT / "docs" / "results" / "evaluation"
LABEL = "final"
DAY = "2026-12-14"


@pytest.mark.first_report
def test_scoring_the_records_gives_the_latest_committed_data_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = (ROOT / "config" / "lightmaps.toml").read_text(encoding="utf-8")
    for key, relative, absolute in (
        ("references_dir", "evaluation/references", ROOT / "evaluation" / "references"),
        (
            "stages_file",
            "evaluation/traces/stages.toml",
            ROOT / "evaluation" / "traces" / "stages.toml",
        ),
        ("results_dir", "docs/results/evaluation", tmp_path / "results"),
    ):
        line = f'{key} = "{relative}"'
        assert config.count(line) == 1, line
        config = config.replace(line, f'{key} = "{absolute}"')
    (tmp_path / "lightmaps.toml").write_text(config, encoding="utf-8")
    monkeypatch.setenv(CONFIG_VARIABLE, str(tmp_path / "lightmaps.toml"))

    arguments = ["score", str(ROOT / "evaluation" / "traces"), "--label", LABEL, "--date", DAY]
    assert cli.main(arguments) == 0

    name = f"{DAY}-{LABEL}.json"
    assert (tmp_path / "results" / name).read_bytes() == (COMMITTED / name).read_bytes()
    # The pictures drawn are those the committed run names, each of them committed; the
    # committed folder also holds the earlier runs' pictures.
    named = sorted(row["picture"] for row in json.loads((COMMITTED / name).read_bytes())["rows"])
    drawn = (tmp_path / "results" / "pictures").iterdir()
    assert sorted(f"pictures/{p.name}" for p in drawn) == named
    assert all((COMMITTED / picture).is_file() for picture in named)
