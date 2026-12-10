"""The command-line adapter: ``standin serve`` and ``standin contract``.

Both commands exist and do nothing yet. T022 fills ``serve``; T009 fills ``contract``.
"""

import argparse
import sys
from collections.abc import Callable, Sequence

from standin import __version__

type Command = Callable[[argparse.Namespace], int]
"""Runs one sub-command and returns the exit status."""


def serve(args: argparse.Namespace) -> int:
    """Run the stand-in's application. Does nothing yet: task T022 fills it."""
    return 0


def contract(args: argparse.Namespace) -> int:
    """Work with the workspace contract. Does nothing yet: task T009 fills it."""
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="standin", description=__doc__)
    parser.add_argument("--version", action="version", version=f"standin {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, run in (("serve", serve), ("contract", contract)):
        commands.add_parser(name, help=run.__doc__).set_defaults(run=run)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run: Command = args.run
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
