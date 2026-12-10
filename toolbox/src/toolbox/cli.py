"""The command-line adapter: one sub-command per tool in the registry (research.md R12).

``toolbox <tool> --input request.json`` runs one tool through ``invoke`` and prints its output
as JSON. A failure prints the standard error body, also on standard output, and exits with 1.
A usage error (an unknown command, a missing or unreadable input file) exits with 2. An internal
error also prints its traceback on standard error.

``toolbox catalogue`` writes the tool catalogue. ``toolbox export-contracts`` writes the JSON
Schemas in ``toolbox/contracts/schemas/``. ``toolbox serve`` runs the MCP server.
``toolbox import-image``, ``export-image`` and ``export-document`` move files in and out of the
store. The store root is ``--data-dir``,
else ``$TOOLBOX_DATA_DIR``, else ``/data``.
"""

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Final

from toolbox import __version__, catalogue, contracts_export, invoke
from toolbox.registry import TOOLS
from toolbox.store.documents import DocumentStore
from toolbox.store.images import ImageStore

EXIT_OK: Final = 0
EXIT_FAILED: Final = 1

type Command = Callable[[argparse.Namespace, Path], str]
"""Runs one sub-command on the store at the given root and returns what to print."""


class Parser(argparse.ArgumentParser):
    """The ``toolbox`` parser, with its sub-command parsers by name."""

    commands: dict[str, argparse.ArgumentParser]


def build_parser() -> Parser:
    parser = Parser(
        prog="toolbox",
        description="Deterministic tools for tracing walls and doors on a battlemap.",
    )
    parser.add_argument("--version", action="version", version=f"toolbox {__version__}")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help=f"the store root (default: ${invoke.DATA_DIR_VARIABLE}, else "
        f"{invoke.DEFAULT_DATA_DIR})",
    )
    subparsers = parser.add_subparsers(dest="command", required=True, metavar="<command>")
    parser.commands = {}

    for entry in TOOLS:
        command = subparsers.add_parser(
            entry.name, help=_first_sentence(entry.description), description=entry.description
        )
        command.add_argument(
            "--input",
            required=True,
            type=Path,
            metavar="FILE",
            help="JSON file holding the tool's arguments; - reads standard input",
        )
        command.set_defaults(handler=_tool(entry.name))
        parser.commands[entry.name] = command

    command = subparsers.add_parser(
        "catalogue", help="Write the tool catalogue, generated from the registry."
    )
    command.add_argument(
        "--output",
        type=Path,
        metavar="FILE",
        help="file to write, such as docs/tool-catalogue.md (default: standard output)",
    )
    command.set_defaults(handler=_catalogue)
    parser.commands["catalogue"] = command

    command = subparsers.add_parser(
        "export-contracts",
        help="Write the JSON Schemas of the contract, generated from the models.",
    )
    command.add_argument(
        "--output",
        type=Path,
        default=contracts_export.SCHEMAS_DIR,
        metavar="DIR",
        help="directory to write (default: toolbox/contracts/schemas/)",
    )
    command.set_defaults(handler=_export_contracts)
    parser.commands["export-contracts"] = command

    command = subparsers.add_parser("serve", help="Run the MCP server on port 8000.")
    command.set_defaults(handler=_serve)
    parser.commands["serve"] = command

    command = subparsers.add_parser("import-image", help="Put an image in the store.")
    command.add_argument("file", type=Path, help="PNG, JPEG or WebP image")
    command.set_defaults(handler=_import_image)
    parser.commands["import-image"] = command

    command = subparsers.add_parser("export-image", help="Copy a stored image to a file.")
    command.add_argument("image_id")
    command.add_argument("file", type=Path)
    command.set_defaults(handler=_export_image)
    parser.commands["export-image"] = command

    command = subparsers.add_parser("export-document", help="Copy a stored document to a file.")
    command.add_argument("document_id")
    command.add_argument("file", type=Path)
    command.set_defaults(handler=_export_document)
    parser.commands["export-document"] = command

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    arguments = build_parser().parse_args(argv)
    root: Path = arguments.data_dir or invoke.data_root()
    handler: Command = arguments.handler
    try:
        text = handler(arguments, root)
        if text:
            print(text)
    except Exception as exc:
        failed = invoke.failed(arguments.command, exc)
        print(failed.text)
        if failed.detail is not None:
            # An internal error's traceback, for the developer running the command.
            print(failed.detail, file=sys.stderr)
        return EXIT_FAILED
    return EXIT_OK


def _tool(name: str) -> Command:
    def run(arguments: argparse.Namespace, root: Path) -> str:
        path: Path = arguments.input
        text = sys.stdin.read() if str(path) == "-" else _read(path).decode("utf-8")
        output = invoke.invoke(name, invoke.parse_arguments(text), root)
        return output.model_dump_json()

    return run


def _catalogue(arguments: argparse.Namespace, root: Path) -> str:
    text = catalogue.render()
    path: Path | None = arguments.output
    if path is None:
        # Printed with one newline added, so standard output is exactly the document.
        return text.removesuffix("\n")
    path.write_text(text, encoding="utf-8")
    return ""


def _export_contracts(arguments: argparse.Namespace, root: Path) -> str:
    directory: Path = arguments.output
    return "\n".join(str(path) for path in contracts_export.export(directory))


def _serve(arguments: argparse.Namespace, root: Path) -> str:
    # Imported here, so the tool commands do not load the server.
    from toolbox.server import app

    app.serve(root)
    return ""


def _import_image(arguments: argparse.Namespace, root: Path) -> str:
    path: Path = arguments.file
    return ImageStore(root).put(_read(path))


def _export_image(arguments: argparse.Namespace, root: Path) -> str:
    path: Path = arguments.file
    path.write_bytes(ImageStore(root).get(arguments.image_id).data)
    return str(path)


def _export_document(arguments: argparse.Namespace, root: Path) -> str:
    path: Path = arguments.file
    path.write_bytes(DocumentStore(root).get(arguments.document_id))
    return str(path)


def _read(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as exc:
        build_parser().error(f"cannot read {path}: {exc.strerror}")


def _first_sentence(text: str) -> str:
    return text.split(". ", 1)[0].rstrip(".") + "."


if __name__ == "__main__":
    sys.exit(main())
