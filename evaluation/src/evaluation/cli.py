"""The command `evaluate` (specs/005-trace-evaluation/contracts/command.md): `score` and
`compare`.

Exit status 0 when the run was written or the comparison printed, 2 when the command refuses
(a setting, a reference, the stage list, the arguments, a path that does not exist, a file
name that exists, a data file that is not one, a comparison that cannot be made) and nothing
was written or printed, 1 for anything unforeseen.
"""

import argparse
import datetime
import os
import re
import sys
import traceback
from collections.abc import Sequence
from pathlib import Path

from evaluation.compare import CompareFault, compare_files
from evaluation.config import ConfigError
from evaluation.datafile import DataFileFault
from evaluation.run import Refusal, score_run
from evaluation.stages import StageFault
from evaluation.uvtt import ReferenceFault

_LABEL = re.compile(r"[a-z0-9-]{1,40}")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _label(text: str) -> str:
    if _LABEL.fullmatch(text) is None:
        raise argparse.ArgumentTypeError(
            f"must be lower-case letters, digits and hyphens, at most 40 characters, got {text!r}"
        )
    return text


def _date(text: str) -> str:
    try:
        return datetime.date.fromisoformat(text if _DATE.fullmatch(text) else "").isoformat()
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"must be a date written YYYY-MM-DD, got {text!r}"
        ) from None


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="evaluate",
        description="Scores traces against the owner's own lightmaps of the same maps.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    score = commands.add_parser("score", help="score every trace under the paths")
    score.add_argument(
        "paths",
        metavar="PATH",
        nargs="+",
        type=Path,
        help="files or folders of traces, relative to the repository root",
    )
    score.add_argument(
        "--label",
        required=True,
        type=_label,
        help="the run's label: lower-case letters, digits and hyphens, at most 40 characters",
    )
    score.add_argument(
        "--date",
        type=_date,
        default=None,
        help="the date in the run's file names, YYYY-MM-DD; without it, today's",
    )
    compare = commands.add_parser(
        "compare", help="print the difference between two runs, or between two traces"
    )
    for position in ("first", "second"):
        compare.add_argument(
            position.upper(),
            help="a data file: a path, or a name in the results folder",
        )
    for position in ("first", "second"):
        compare.add_argument(
            f"--{position}-trace",
            help=f"narrow the {position} file to one row: a trace id, the first characters of "
            "one that name one row only, or an export's file name",
        )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command; the exit status."""
    try:
        arguments = _parser().parse_args(argv)
    except SystemExit as exit_:
        # argparse has said what is wrong with the arguments (status 2), or printed its help.
        return exit_.code if isinstance(exit_.code, int) else 2
    try:
        if arguments.command == "compare":
            compare_files(
                arguments.FIRST,
                arguments.SECOND,
                arguments.first_trace,
                arguments.second_trace,
                os.environ,
                print,
            )
        else:
            day = arguments.date or datetime.date.today().isoformat()
            score_run(arguments.paths, arguments.label, day, os.environ, print)
    except (
        ConfigError,
        ReferenceFault,
        StageFault,
        Refusal,
        CompareFault,
        DataFileFault,
    ) as refusal:
        print(f"evaluate: refused\n{refusal}", file=sys.stderr)
        return 2
    except Exception:
        print("evaluate: unforeseen", file=sys.stderr)
        traceback.print_exc()
        return 1
    return 0
