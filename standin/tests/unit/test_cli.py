"""The ``standin`` command line: both sub-commands parse; ``contract --check`` passes."""

import pytest

from standin import cli


@pytest.mark.parametrize("command", ["serve", "contract"])
def test_the_command_parses(command: str) -> None:
    assert cli.build_parser().parse_args([command]).command == command


def test_the_committed_contract_models_are_current(capsys: pytest.CaptureFixture[str]) -> None:
    # --check compares without writing, so the test never rewrites the generated module.
    assert cli.main(["contract", "--check"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""


def test_an_unknown_command_is_a_usage_error() -> None:
    with pytest.raises(SystemExit) as raised:
        cli.main(["unknown"])

    assert raised.value.code == 2
