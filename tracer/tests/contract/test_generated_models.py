"""The generated contract models are current (T005, contracts/README.md "Consumed").

The models in ``tracer/contract/models.py`` are generated from ``contracts/workspace/v1/``
and never edited by hand. A change to the contract that is not followed by ``tracer contract``
fails here.
"""

from pathlib import Path
from typing import Any

import pytest

from tracer import cli


def test_generating_again_gives_the_committed_models() -> None:
    assert cli.MODELS_FILE.read_text(encoding="utf-8") == cli.generate_models()


def test_contract_check_passes_on_the_committed_models() -> None:
    assert cli.main(["contract", "--check"]) == 0


def test_contract_check_fails_on_a_stale_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    stale = tmp_path / "models.py"
    stale.write_text("# an older generation\n", encoding="utf-8")
    monkeypatch.setattr(cli, "MODELS_FILE", stale)
    assert cli.main(["contract", "--check"]) == 1
    assert "tracer contract" in capsys.readouterr().err
    assert stale.read_text(encoding="utf-8") == "# an older generation\n"


def test_contract_check_fails_on_a_missing_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(cli, "MODELS_FILE", tmp_path / "absent.py")
    assert cli.main(["contract", "--check"]) == 1


def test_contract_writes_the_models(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    target = tmp_path / "contract" / "models.py"
    monkeypatch.setattr(cli, "MODELS_FILE", target)
    assert cli.main(["contract"]) == 0
    assert target.read_text(encoding="utf-8") == cli.generate_models()


def test_a_definition_named_by_both_schema_files_is_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def read(path: Path) -> dict[str, Any]:
        return {"title": "Both", "$defs": {"Shared": {}}}

    monkeypatch.setattr(cli, "read_schema", read)
    with pytest.raises(ValueError, match="Shared"):
        cli.combined_schema()


def test_the_models_are_the_contracts() -> None:
    from tracer.contract import models

    text = cli.MODELS_FILE.read_text(encoding="utf-8")
    assert "Generated, do not edit" in text
    names = ("Settings", "MapDetails", "GridProposal", "ConfirmedGrid", "Problem", "TraceEvent")
    for name in names:
        assert hasattr(models, name), name
