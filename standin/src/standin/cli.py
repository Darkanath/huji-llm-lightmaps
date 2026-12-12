"""The command-line adapter: ``standin serve`` and ``standin contract``.

``serve`` runs the application after every startup check has passed; a check that fails is
printed and the command exits with status 1, serving nothing (FR-087). ``contract`` writes
the contract's models, or with ``--check`` says whether the committed ones are current.

``serve`` reads two environment variables: ``$LIGHTMAPS_CONFIG`` names the shared
configuration file, and ``$STANDIN_SCENARIOS`` may name the folder of scenario files, in
place of the ``scenarios`` folder of the project.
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

from standin import __version__, scenarios
from standin.app import create_app
from standin.config import ConfigError

type Command = Callable[[argparse.Namespace], int]
"""Runs one sub-command and returns the exit status."""


PROJECT_DIR = Path(__file__).resolve().parents[2]
"""The stand-in's project folder, which holds ``pyproject.toml``."""

SCENARIOS_VARIABLE = "STANDIN_SCENARIOS"
"""May name the folder of scenario files: the tests and the end-to-end run use their own."""
SCENARIOS_DIR = PROJECT_DIR / "scenarios"
"""The scenario files, in a checkout and in the image: the package is installed editable, so
it runs from ``src`` beside them."""

SERVE_HOST = "0.0.0.0"
SERVE_PORT = 8000
"""The address inside the container. Fixed on purpose, not a setting (data-model.md,
section 5): Compose and the screen's nginx name it."""
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def scenario_folder(environ: Mapping[str, str]) -> Path:
    """The folder ``$STANDIN_SCENARIOS`` names, or the project's own."""
    location = environ.get(SCENARIOS_VARIABLE, "").strip()
    return Path(location) if location else SCENARIOS_DIR


def serve(args: argparse.Namespace) -> int:
    """Run the stand-in's application on port 8000, after every startup check."""
    try:
        startup = scenarios.startup(os.environ, scenario_folder(os.environ))
    except ConfigError as exc:
        print(f"standin: cannot start\n{exc}", file=sys.stderr)
        return 1
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
    # One worker: the session is in memory. The application logs its own line per request.
    uvicorn.run(create_app(startup), host=SERVE_HOST, port=SERVE_PORT, workers=1, access_log=False)
    return 0


SCHEMAS_DIR = PROJECT_DIR.parent / "contracts" / "workspace" / "v1" / "schemas"
"""The contract's two schema files (specs/002-ui-workspace/research.md R5)."""

API_SCHEMA = SCHEMAS_DIR / "api.schema.json"
EVENTS_SCHEMA = SCHEMAS_DIR / "events.schema.json"

MODELS_FILE = Path(__file__).resolve().parent / "contract" / "models.py"
"""The generated module. Never edited by hand."""

MODELS_HEADER = f'''"""The workspace contract's models. Generated, do not edit.

Written by ``standin contract`` from ``{API_SCHEMA.name}`` and ``{EVENTS_SCHEMA.name}`` in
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
    # Imported here: the generator is a development tool, absent where the stand-in only runs.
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
        f"{MODELS_FILE} does not match the schema files in {SCHEMAS_DIR}: run `standin contract`",
        file=sys.stderr,
    )
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="standin", description=__doc__)
    parser.add_argument("--version", action="version", version=f"standin {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, run in (("serve", serve), ("contract", contract)):
        command = commands.add_parser(name, help=run.__doc__)
        command.set_defaults(run=run)
        if run is contract:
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
