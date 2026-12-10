"""The ``standin`` command line: both sub-commands parse, print nothing and return 0."""

import pytest

from standin import cli


@pytest.mark.parametrize("command", ["serve", "contract"])
def test_the_command_parses_and_does_nothing(
    command: str, capsys: pytest.CaptureFixture[str]
) -> None:
    args = cli.build_parser().parse_args([command])

    assert args.command == command
    assert cli.main([command]) == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_an_unknown_command_is_a_usage_error() -> None:
    with pytest.raises(SystemExit) as raised:
        cli.main(["unknown"])

    assert raised.value.code == 2
