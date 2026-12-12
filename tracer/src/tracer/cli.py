"""The command line of the tracer: ``tracer serve`` and ``tracer contract``.

A ``trace`` command was planned and dropped by the project owner on 2026-12-13.

``serve`` runs the service on port 8000 until stopped; it is what the container runs. It reads
the configuration ``$LIGHTMAPS_CONFIG`` names and each provider's key from the environment,
and stops with status 1, naming what is wrong, when the configuration or a prompt cannot be
used (contracts/cli.md).

``contract`` writes the workspace contract's models from ``contracts/workspace/v1/``, or with
``--check`` says whether the committed ones are current (contracts/cli.md, "Commands").
"""

import argparse
import json
import logging
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI

from tracer import __version__, config
from tracer.adapters.registry import ADAPTERS, effort_levels
from tracer.api.app import create_app
from tracer.clock import RealClock
from tracer.fixed import SERVE_PORT
from tracer.toolbox import ToolboxClient

type Command = Callable[[argparse.Namespace], int]
"""Runs one sub-command and returns the exit status."""

PROJECT_DIR = Path(__file__).resolve().parents[2]
"""The tracer's project folder, which holds ``pyproject.toml``."""

PROMPTS_DIR = PROJECT_DIR / "prompts"
"""The prompt files: beside ``src`` in a checkout and in the image alike."""

SERVE_HOST = "0.0.0.0"
"""Every address of the container; the port is ``SERVE_PORT``. Fixed on purpose: Compose and
the screen's proxy name them."""

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"

SCHEMAS_DIR = PROJECT_DIR.parent / "contracts" / "workspace" / "v1" / "schemas"
"""The contract's two schema files."""

API_SCHEMA = SCHEMAS_DIR / "api.schema.json"
EVENTS_SCHEMA = SCHEMAS_DIR / "events.schema.json"

MODELS_FILE = Path(__file__).resolve().parent / "contract" / "models.py"
"""The generated module. Never edited by hand."""

MODELS_HEADER = f'''"""The workspace contract's models. Generated, do not edit.

Written by ``tracer contract`` from ``{API_SCHEMA.name}`` and ``{EVENTS_SCHEMA.name}`` in
``{SCHEMAS_DIR.relative_to(PROJECT_DIR.parent).as_posix()}``.
To change it, change the schema files and run the command again.
"""'''


def read_schema(path: Path) -> dict[str, Any]:
    schema: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return schema


def combined_schema() -> dict[str, Any]:
    """Both schema files as one schema, so that they become one module.

    The event schema stays the root, so its union becomes ``TraceEvent``; the definitions of
    the API schema are added beside its own. A name defined by both files is an error.
    """
    api = read_schema(API_SCHEMA)
    events = read_schema(EVENTS_SCHEMA)
    api_defs: dict[str, Any] = api["$defs"]
    event_defs: dict[str, Any] = events["$defs"]
    reserved = {*event_defs, str(events["title"])}
    shared = sorted(reserved & set(api_defs))
    if shared:
        raise ValueError(
            f"{API_SCHEMA.name} and {EVENTS_SCHEMA.name} both define: {', '.join(shared)}"
        )
    combined = {key: value for key, value in events.items() if key != "$id"}
    combined["$defs"] = {**api_defs, **event_defs}
    return combined


def generate_models() -> str:
    """The text of the generated module, for the schema files as they are now."""
    # Imported here: the generator is a development tool, absent where the service only runs.
    from datamodel_code_generator import (
        DataModelType,
        Formatter,
        InputFileType,
        LiteralType,
        PythonVersion,
        generate,
    )

    text = generate(
        json.dumps(combined_schema()),
        input_file_type=InputFileType.JsonSchema,
        output_model_type=DataModelType.PydanticV2BaseModel,
        target_python_version=PythonVersion.PY_312,
        use_standard_collections=True,
        use_union_operator=True,
        enum_field_as_literal=LiteralType.All,
        use_annotated=True,
        field_constraints=True,
        use_schema_description=True,
        use_field_description=True,
        use_single_line_docstring=True,
        disable_future_imports=True,
        disable_timestamp=True,
        custom_file_header=MODELS_HEADER,
        formatters=[Formatter.RUFF_CHECK, Formatter.RUFF_FORMAT],
        settings_path=PROJECT_DIR / "pyproject.toml",
    )
    if not isinstance(text, str):
        raise TypeError("the generator did not return one module")
    return text if text.endswith("\n") else text + "\n"


def contract(args: argparse.Namespace) -> int:
    """Write the contract's models from the schema files; --check compares without writing."""
    text = generate_models()
    check: bool = args.check
    if not check:
        MODELS_FILE.parent.mkdir(parents=True, exist_ok=True)
        MODELS_FILE.write_text(text, encoding="utf-8")
        return 0
    if MODELS_FILE.is_file() and MODELS_FILE.read_text(encoding="utf-8") == text:
        return 0
    print(
        f"{MODELS_FILE} does not match the schema files in {SCHEMAS_DIR}: run `tracer contract`",
        file=sys.stderr,
    )
    return 1


def service(environ: Mapping[str, str]) -> FastAPI:
    """The application as it is served: the settings of the file ``environ`` names, the
    registry's adapters for the providers whose key ``environ`` holds, and the toolbox client.

    Raises ``ConfigError`` when the configuration cannot be used and ``ValueError`` when a
    prompt cannot. Nothing is connected to yet: the toolbox is reached at its first call.
    """
    settings = config.load(environ, PROMPTS_DIR, effort_levels())
    clock = RealClock()
    toolbox = ToolboxClient(settings.toolbox_url, settings.toolbox_call_timeout_seconds, clock)
    return create_app(settings, environ, ADAPTERS, toolbox, clock)


def serve(args: argparse.Namespace) -> int:
    """Run the service on port 8000 until stopped, after every check at startup."""
    try:
        app = service(os.environ)
    except (config.ConfigError, ValueError) as error:
        print(f"tracer: cannot start\n{error}", file=sys.stderr)
        return 1
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
    # One worker: the session is in memory. The application logs its own line per request.
    uvicorn.run(app, host=SERVE_HOST, port=SERVE_PORT, workers=1, access_log=False)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tracer", description=__doc__)
    parser.add_argument("--version", action="version", version=f"tracer {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("serve", help=serve.__doc__)
    command.set_defaults(run=serve)
    command = commands.add_parser("contract", help=contract.__doc__)
    command.set_defaults(run=contract)
    command.add_argument(
        "--check",
        action="store_true",
        help="compare the committed models with a fresh generation; write nothing",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run: Command = args.run
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
