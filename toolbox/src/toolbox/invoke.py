"""The one entry point both adapters call: validate the arguments, run the tool, map failures.

The command line and the MCP server hand every call to ``invoke`` and report what it returns or
raises, so they cannot report the same failure differently (plan.md "Errors"). This module is
the only place where input is validated and failures become the standard error body of
``tool_error.json``. The server's middleware hands any exception raised outside ``invoke`` to
``failure``, which applies the same rules.

Rules, in order:

1. A typed error from core or the store is reported as its own body.
2. A validation error whose type is a tool error code (``duplicate_id``) keeps that code.
3. ``detect_segments`` given no grid is ``cell_size_missing``, as core reports it (FR-053).
4. Any other validation error is ``invalid_input``, naming the value at fault as a path, why it
   was rejected and what is accepted, read from the tool's input schema (FR-003).
5. Anything else is ``internal_error``: a fixed message for the caller. The traceback travels
   beside the body, as ``ToolFailed.detail``, for the adapter to record; it never reaches the
   caller.

Every code a tool can return is declared (research.md R4): the tool's module lists the codes
its ``run`` raises, and ``added_codes`` lists those these rules add. ``failed`` checks each code
it is about to return against the tool's list. An undeclared code is returned unchanged, but the
failure is marked ``undeclared``, the call's record says so, and the test suite fails.

Nothing here writes a log: each adapter records the call once, with any detail (research.md R13).
"""

import json
import os
import traceback
import types
import typing
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Final, cast

from pydantic import ValidationError
from pydantic_core import ErrorDetails

from toolbox import models
from toolbox.core import geometry
from toolbox.core.errors import ERRORS, CellSizeMissing, InternalError, InvalidInput, ToolError
from toolbox.models import ErrorCode, GeometrySet, Model, ToolErrorBody
from toolbox.registry import BY_NAME

DATA_DIR_VARIABLE: Final = "TOOLBOX_DATA_DIR"
DEFAULT_DATA_DIR: Final = Path("/data")

_TOOLS_NEEDING_A_GRID: Final = frozenset({"detect_segments"})
"""Rule 3: tools whose core refuses a missing grid with ``cell_size_missing`` (FR-053). Every
other tool that takes a grid reports a missing one as ``invalid_input``."""

_VALIDATOR_CODES: Final[dict[type[Model], ErrorCode]] = {GeometrySet: "duplicate_id"}
"""Rule 2: models whose validators refuse a value with a tool error code, and that code."""

UNDECLARED_OBSERVERS: Final[list[Callable[[str, ErrorCode], None]]] = []
"""Called with the tool's name and the code whenever an undeclared code is returned. The test
suite registers one, to fail any test during which that happens."""


def added_codes(name: str) -> tuple[ErrorCode, ...]:
    """The codes these rules can return for the tool ``name``, beyond those its ``run`` raises:
    ``invalid_input`` (rule 4) and ``internal_error`` (rule 5) for every tool, the validator
    codes of the models its input holds (rule 2), and ``cell_size_missing`` (rule 3)."""
    input_model = models.TOOLS[name][0]
    codes: list[ErrorCode] = ["invalid_input"]
    if name in _TOOLS_NEEDING_A_GRID:
        codes.append("cell_size_missing")
    held = _models_held(input_model)
    codes.extend(code for model, code in _VALIDATOR_CODES.items() if model in held)
    codes.append("internal_error")
    return tuple(codes)


def _models_held(annotation: object) -> set[type[Model]]:
    """Every model a value of this type can hold, at any depth, itself included."""
    found: set[type[Model]] = set()
    pending: list[object] = [annotation]
    while pending:
        current = pending.pop()
        if isinstance(current, type) and issubclass(current, Model):
            if current not in found:
                found.add(current)
                pending.extend(field.annotation for field in current.model_fields.values())
        elif isinstance(current, types.UnionType) or typing.get_origin(current) is not None:
            pending.extend(typing.get_args(current))
    return found


def _cell_size_missing() -> ToolErrorBody:
    """The body core gives ``detect_segments`` called with no grid.

    The input model requires a grid, so validation refuses a missing one before core could. Its
    wording lives in core, so core is asked for it: core refuses a missing grid before it looks
    at the image, and no image is passed.
    """
    try:
        geometry.detect_segments(cast(Any, None), None)
    except CellSizeMissing as refused:
        return refused.body()
    raise AssertionError("core detected segments without a grid")


_CELL_SIZE_MISSING: Final = _cell_size_missing()

type Schema = dict[str, Any]


class ToolFailed(Exception):
    """A tool call that failed. ``body`` is what the caller receives; ``text`` is it as JSON.

    ``detail`` is the traceback of an ``internal_error``, for the record of the call, and None
    for every other failure. It may quote argument values; it is never sent to the caller.

    ``undeclared`` is True when the tool has not declared the code, False when it has, and None
    until ``failed`` has checked it.
    """

    def __init__(self, body: ToolErrorBody, detail: str | None = None) -> None:
        super().__init__(body.message)
        self.body = body
        self.text = error_text(body)
        self.detail = detail
        self.undeclared: bool | None = None


def data_root() -> Path:
    """The store root: ``$TOOLBOX_DATA_DIR``, or ``/data``, the shared volume's mount point."""
    value = os.environ.get(DATA_DIR_VARIABLE)
    return Path(value) if value else DEFAULT_DATA_DIR


def error_text(body: ToolErrorBody) -> str:
    """The error body as the JSON text both adapters send."""
    return body.model_dump_json()


def parse_arguments(text: str) -> object:
    """Arguments given as JSON text, as the command line reads them from its input file."""
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ToolFailed(
            InvalidInput(
                f"the input is not valid JSON: {exc.msg} at line {exc.lineno}, column {exc.colno}",
                accepted="a JSON object holding the tool's arguments",
            ).body()
        ) from exc


def invoke(name: str, arguments: object, root: Path) -> Model:
    """Validate ``arguments`` for the tool ``name``, run it on the store at ``root`` and return
    its output. Raises ``ToolFailed`` with the standard error body on any failure."""
    entry = BY_NAME[name]
    try:
        return entry.run(_validate(name, arguments), root)
    except Exception as exc:
        raise failed(name, exc) from exc


def failed(name: str, exc: BaseException) -> ToolFailed:
    """The failure of the tool ``name`` that raised ``exc``: its body, for an ``internal_error``
    the traceback, and whether the tool declared the code."""
    if isinstance(exc, ToolFailed):
        result = exc
    else:
        body = failure(name, exc)
        detail = None
        if body.code == "internal_error":
            detail = "".join(traceback.format_exception(exc)).rstrip()
        result = ToolFailed(body, detail)
    if result.undeclared is None:
        _check_declared(name, result)
    return result


def _check_declared(name: str, result: ToolFailed) -> None:
    entry = BY_NAME.get(name)
    if entry is None:
        # Not a tool: a command such as import-image, which declares nothing.
        return
    code = result.body.code
    result.undeclared = code not in entry.errors
    if result.undeclared:
        for observer in UNDECLARED_OBSERVERS:
            observer(name, code)


def rejection(name: str, arguments: object) -> ToolFailed | None:
    """The failure for ``arguments`` the tool ``name`` would refuse, or None when they are
    valid. Nothing is run. The server uses it for a call FastMCP refused before any tool ran."""
    try:
        _validate(name, arguments)
    except ValidationError as exc:
        return failed(name, exc)
    return None


def _validate(name: str, arguments: object) -> Model:
    return BY_NAME[name].input_model.model_validate({} if arguments is None else arguments)


def failure(name: str, exc: BaseException) -> ToolErrorBody:
    """The error body for any exception raised while calling the tool ``name``. ``failed``
    adds the traceback an adapter records."""
    if isinstance(exc, ToolFailed):
        return exc.body
    if isinstance(exc, ToolError):
        return exc.body()
    if isinstance(exc, ValidationError):
        return _validation_failure(name, exc.errors(include_url=False))
    return InternalError.from_exception(exc).body()


# ------------------------------------------------------------------------- validation errors


def _validation_failure(name: str, errors: Sequence[ErrorDetails]) -> ToolErrorBody:
    if name in _TOOLS_NEEDING_A_GRID and any(
        error["loc"] == ("grid",) and (error["type"] == "missing" or error["input"] is None)
        for error in errors
    ):
        return _CELL_SIZE_MISSING
    # A misspelt name also leaves its field missing; the name is what to correct.
    first = min(errors, key=lambda error: error["type"] != "extra_forbidden")
    error_type = first["type"]
    field = _path(first["loc"]) or None
    if error_type in ERRORS and error_type != "invalid_input":
        return ERRORS[error_type](first["msg"], field=field).body()
    schema = BY_NAME[name].input_model.model_json_schema()
    message, accepted = _explain(name, first, schema)
    more = len(errors) - 1
    if more:
        message += f" ({more} more {'problem' if more == 1 else 'problems'} not shown)"
    return InvalidInput(message, field=field, accepted=accepted).body()


def _explain(name: str, error: ErrorDetails, root: Schema) -> tuple[str, str | None]:
    """Why the value was rejected, and what is accepted."""
    loc = error["loc"]
    where = f"`{_path(loc)}`" if loc else "the arguments"
    error_type = error["type"]
    if error_type == "extra_forbidden":
        parent = _schema_at(root, loc[:-1])
        owner = f"an argument of {name}" if len(loc) == 1 else "a field of this object"
        fields = _field_names(parent, root)
        accepted = f"only these names: {', '.join(fields)}" if fields else None
        return f"{where} is not {owner}", accepted
    schema = _schema_at(root, loc)
    accepted = _describe(schema, root) if schema is not None else None
    if error_type == "missing":
        return f"{where} is required and was not given", accepted
    if error_type in ("model_type", "model_attributes_type", "dict_type"):
        return f"{where} must be an object", accepted
    message = error["msg"].removeprefix("Value error, ")
    return f"{where} was rejected: {message}", accepted


def _path(loc: tuple[int | str, ...]) -> str:
    """``("points", 1, "x")`` as ``points[1].x``."""
    text = ""
    for part in loc:
        if isinstance(part, int):
            text += f"[{part}]"
        else:
            text += f".{part}" if text else part
    return text


# ----------------------------------------------------------------------- reading the schema


def _resolve(schema: Schema, root: Schema) -> Schema:
    while "$ref" in schema:
        name = str(schema["$ref"]).rpartition("/")[2]
        schema = cast(Schema, root["$defs"][name])
    return schema


def _variants(schema: Schema, root: Schema) -> list[Schema]:
    """The schemas a value may match: the branches of an ``anyOf``, or the schema itself."""
    schema = _resolve(schema, root)
    branches = cast(list[Schema] | None, schema.get("anyOf"))
    if branches is None:
        return [schema]
    return [_resolve(branch, root) for branch in branches]


def _schema_at(root: Schema, loc: tuple[int | str, ...]) -> Schema | None:
    """The schema of the value at ``loc`` in the input, or None when the path leaves it."""
    schema: Schema = root
    for part in loc:
        child: Schema | None = None
        for variant in _variants(schema, root):
            if isinstance(part, int):
                items = cast(list[Schema], variant.get("prefixItems", []))
                if part < len(items):
                    child = items[part]
                elif "items" in variant:
                    child = cast(Schema, variant["items"])
            else:
                child = cast(dict[str, Schema], variant.get("properties", {})).get(part)
            if child is not None:
                break
        if child is None:
            return None
        schema = child
    return schema


def _field_names(schema: Schema | None, root: Schema) -> list[str]:
    if schema is None:
        return []
    for variant in _variants(schema, root):
        if "properties" in variant:
            return list(cast(dict[str, Schema], variant["properties"]))
    return []


def describe(schema: Schema, root: Schema) -> str:
    """What a value matching ``schema``, part of the schema ``root``, looks like, in words: the
    ``accepted`` text of an error body. The catalogue describes inputs and outputs with it."""
    return _describe(schema, root)


def _describe(schema: Schema, root: Schema) -> str:
    """What a value matching ``schema`` looks like, in words."""
    description = cast(
        str | None, schema.get("description") or _resolve(schema, root).get("description")
    )
    shapes = [_shape(variant, root) for variant in _variants(schema, root)]
    text = " or ".join(dict.fromkeys(shapes))
    return f"{text} ({description.rstrip('.')})" if description else text


def _shape(schema: Schema, root: Schema) -> str:
    if "const" in schema:
        return json.dumps(schema["const"])
    if "enum" in schema:
        return "one of " + ", ".join(json.dumps(value) for value in schema["enum"])
    kind = schema.get("type")
    if kind == "null":
        return "null"
    if kind == "boolean":
        return "true or false"
    if kind in ("number", "integer"):
        return _number(schema, "a whole number" if kind == "integer" else "a number")
    if kind == "string":
        pattern = schema.get("pattern")
        return f"a string matching {pattern}" if pattern else "a string"
    if kind == "array":
        return _array(schema, root)
    if kind == "object" or "properties" in schema:
        return _object(schema)
    return "any value"


def _number(schema: Schema, noun: str) -> str:
    bounds = [
        f"{word} {_figure(schema[key])}"
        for key, word in (
            ("exclusiveMinimum", "greater than"),
            ("minimum", "at least"),
            ("exclusiveMaximum", "less than"),
            ("maximum", "at most"),
        )
        if key in schema
    ]
    return f"{noun} {' and '.join(bounds)}" if bounds else noun


def _figure(value: object) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _array(schema: Schema, root: Schema) -> str:
    prefix = cast(list[Schema] | None, schema.get("prefixItems"))
    if prefix is not None:
        return "a list of exactly " + ", ".join(_describe(item, root) for item in prefix)
    low, high = schema.get("minItems"), schema.get("maxItems")
    if low is not None and high is not None:
        size = f" of {low} to {high} items"
    elif low is not None:
        size = f" of at least {low} {'item' if low == 1 else 'items'}"
    elif high is not None:
        size = f" of at most {high} items"
    else:
        size = ""
    items = cast(Schema | None, schema.get("items"))
    each = f", each {_describe(items, root)}" if items is not None else ""
    return f"a list{size}{each}"


def _object(schema: Schema) -> str:
    properties = list(cast(Mapping[str, Schema], schema.get("properties", {})))
    if not properties:
        return "an object"
    required = set(cast(list[str], schema.get("required", [])))
    names = [name if name in required else f"{name} (optional)" for name in properties]
    return "an object with " + ", ".join(names)
