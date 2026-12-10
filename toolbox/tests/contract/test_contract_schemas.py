"""The committed JSON Schemas, ``toolbox/contracts/schemas/``, are generated from the models.

There is one file per tool input and output (``<tool>.input.json``, ``<tool>.output.json``) and
one for the error body (``tool_error.json``): 29 files. Each file equals what its model generates,
and generating twice gives identical files, with every object's keys in sorted order. For every
tool, the input and output schema the server advertises through an MCP client equals the
committed file.
"""

import json
from pathlib import Path
from typing import Any, Final

import pytest
from fastmcp import Client

from toolbox import cli, contracts_export, models, registry
from toolbox.server.app import create_server

SCHEMAS: Final = Path(__file__).resolve().parents[2] / "contracts" / "schemas"

EXPECTED_NAMES: Final = sorted(
    [
        *(f"{tool}.{kind}.json" for tool in models.TOOLS for kind in ("input", "output")),
        "tool_error.json",
    ]
)


def committed(name: str) -> dict[str, Any]:
    return json.loads((SCHEMAS / name).read_text(encoding="utf-8"))


# ------------------------------------------------------------------------------- the files


def test_there_are_29_files_one_per_tool_input_and_output_and_the_error() -> None:
    assert len(models.TOOLS) == 14
    assert len(EXPECTED_NAMES) == 29
    assert sorted(path.name for path in SCHEMAS.iterdir()) == EXPECTED_NAMES


def test_the_generator_produces_exactly_those_files() -> None:
    assert sorted(contracts_export.schemas()) == EXPECTED_NAMES


@pytest.mark.parametrize("name", EXPECTED_NAMES)
def test_each_committed_file_is_what_its_model_generates(name: str) -> None:
    assert (SCHEMAS / name).read_text(encoding="utf-8") == contracts_export.schemas()[name]


@pytest.mark.parametrize("name", EXPECTED_NAMES)
def test_each_file_has_its_keys_in_sorted_order(name: str) -> None:
    text = contracts_export.schemas()[name]
    assert text == json.dumps(json.loads(text), indent=2, sort_keys=True) + "\n"


# ---------------------------------------------------------------------------- the command


def test_exporting_twice_gives_identical_files(tmp_path: Path) -> None:
    first, second = tmp_path / "first", tmp_path / "second"
    assert cli.main(["export-contracts", "--output", str(first)]) == 0
    assert cli.main(["export-contracts", "--output", str(second)]) == 0
    names = sorted(path.name for path in first.iterdir())
    assert names == EXPECTED_NAMES
    assert sorted(path.name for path in second.iterdir()) == names
    for name in names:
        assert (first / name).read_bytes() == (second / name).read_bytes(), name
        assert (first / name).read_bytes() == (SCHEMAS / name).read_bytes(), name


def test_export_contracts_is_not_a_tool() -> None:
    assert "export-contracts" in cli.build_parser().commands
    assert "export-contracts" not in registry.BY_NAME


# -------------------------------------------------------------------- what the server says


@pytest.fixture
async def advertised(tmp_path: Path) -> dict[str, tuple[Any, Any]]:
    """Each tool's input and output schema, as an in-process MCP client lists them."""
    async with Client(create_server(tmp_path)) as client:
        return {
            tool.name: (tool.input_schema, tool.output_schema) for tool in await client.list_tools()
        }


def test_the_server_advertises_every_tool(advertised: dict[str, tuple[Any, Any]]) -> None:
    assert list(advertised) == list(models.TOOLS)


@pytest.mark.parametrize("tool", list(models.TOOLS))
def test_the_advertised_input_schema_is_the_committed_one(
    tool: str, advertised: dict[str, tuple[Any, Any]]
) -> None:
    assert advertised[tool][0] == committed(f"{tool}.input.json")


@pytest.mark.parametrize("tool", list(models.TOOLS))
def test_the_advertised_output_schema_is_the_committed_one(
    tool: str, advertised: dict[str, tuple[Any, Any]]
) -> None:
    assert advertised[tool][1] == committed(f"{tool}.output.json")
