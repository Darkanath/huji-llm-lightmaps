"""The committed records scored again give the committed data file of the latest run, byte
for byte (spec SC-005, SC-007). Run on request: `uv run pytest -m first_report`.

The latest run is `portals-by-length` (the owner's decision of T031). The run `first`, of
`data_version` 1.0.0 with portals by count, is kept beside it and is not made again.

The committed configuration is used with only its three paths made absolute and the
results written to a folder of the test's own; the data file holds no path.
"""

from pathlib import Path

import pytest

from evaluation import cli
from evaluation.config import CONFIG_VARIABLE

ROOT = Path(__file__).resolve().parents[3]
COMMITTED = ROOT / "docs" / "results" / "evaluation"
LABEL = "portals-by-length"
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
    assert sorted(p.name for p in (tmp_path / "results" / "pictures").iterdir()) == sorted(
        p.name for p in (COMMITTED / "pictures").iterdir()
    )
