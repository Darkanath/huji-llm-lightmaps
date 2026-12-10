"""The tool catalogue, ``docs/tool-catalogue.md``, is generated entirely from the registry.

It opens with the conventions every tool follows, held once in ``catalogue.CONVENTIONS``. For
each of the 14 tools it gives the name, the description, the inputs, the outputs and every
error code the tool can return (its registry list, which ``test_error_codes.py`` proves). The
committed file must equal what ``toolbox catalogue`` generates, and generating twice gives the
same text.
"""

import re
from pathlib import Path
from typing import Final, get_args

import pytest

from toolbox import catalogue, cli, registry
from toolbox.core.errors import ERRORS
from toolbox.models import ErrorCode, ToolErrorBody

REPOSITORY: Final = Path(__file__).resolve().parents[3]
CATALOGUE: Final = REPOSITORY / "docs" / "tool-catalogue.md"


def sections(text: str) -> dict[str, str]:
    """Each tool's section, by tool name, in document order."""
    parts = re.split(r"^## `([a-z_]+)`$", text, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def subsection(section: str, title: str) -> str:
    match = re.search(rf"^### {title}\n(.*?)(?=^### |\Z)", section, flags=re.MULTILINE | re.DOTALL)
    assert match is not None, title
    return match.group(1)


def table_names(text: str) -> list[str]:
    """The names in the first column of a table, written as code."""
    return re.findall(r"^\| `([A-Za-z_]+)` \|", text, flags=re.MULTILINE)


# ----------------------------------------------------------------------------- the document


def test_the_committed_catalogue_is_what_the_registry_generates() -> None:
    assert CATALOGUE.read_text(encoding="utf-8") == catalogue.render()


def test_generating_twice_gives_the_same_text() -> None:
    assert catalogue.render() == catalogue.render()


def test_the_catalogue_command_writes_the_document(tmp_path: Path) -> None:
    first, second = tmp_path / "first.md", tmp_path / "second.md"
    assert cli.main(["catalogue", "--output", str(first)]) == 0
    assert cli.main(["catalogue", "--output", str(second)]) == 0
    assert first.read_bytes() == second.read_bytes()
    assert first.read_text(encoding="utf-8") == catalogue.render()


def test_the_catalogue_command_prints_the_document_without_output(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert cli.main(["catalogue"]) == 0
    assert capsys.readouterr().out == catalogue.render()


def test_the_catalogue_is_not_a_tool() -> None:
    assert "catalogue" in cli.build_parser().commands
    assert "catalogue" not in registry.BY_NAME


def test_the_document_says_it_is_generated() -> None:
    assert "toolbox catalogue" in catalogue.render().split("\n## ", 1)[0]


# ---------------------------------------------------------------------------- conventions


def conventions(text: str) -> str:
    """The conventions section: from its heading to the next heading of the same level."""
    match = re.search(r"^## Conventions\n(.*?)(?=^## )", text, flags=re.MULTILINE | re.DOTALL)
    assert match is not None
    return match.group(1)


def test_the_conventions_come_first_and_are_the_package_text() -> None:
    text = catalogue.render()
    assert text.count(catalogue.CONVENTIONS) == 1
    headings = re.findall(r"^## (.+)$", text, flags=re.MULTILINE)
    assert headings[:2] == ["Conventions", "Tools"]


def test_the_conventions_cover_the_five_subjects() -> None:
    section = conventions(catalogue.render())
    covered = re.findall(r"^- \*\*(.+?)\*\*:", section, flags=re.MULTILINE)
    assert covered == ["Units", "Coordinate origin", "Identifiers", "Tolerances", "Errors"]


def test_the_conventions_give_the_shape_of_an_error() -> None:
    section = conventions(catalogue.render())
    for name in ToolErrorBody.model_fields:
        assert f"`{name}`" in section, name


def test_the_conventions_name_the_endpoint() -> None:
    assert "`http://toolbox:8000/mcp` over streamable\nHTTP" in catalogue.CONVENTIONS


def test_the_conventions_state_the_rules_the_design_fixed() -> None:
    section = " ".join(conventions(catalogue.render()).split())
    assert "forbids unknown fields, so a misspelt field is an error" in section
    assert "`convert_points` exchanges bare `[x, y]` pairs" in section
    assert "one of the two accepted exceptions to labelled points" in section
    assert "No error message suggests a pixel tolerance as a way round a missing grid" in section
    assert "the `grid_unconfirmed` message does not mention `allow_unconfirmed_grid`" in section


def test_the_conventions_present_a_tolerance_as_an_override() -> None:
    # FR-055: a fraction of a cell, an override of a default, not a substitute for a grid.
    section = " ".join(conventions(catalogue.render()).split())
    assert "a distance tolerance is a fraction of one grid cell" in section
    assert "a deliberate override of that default, not a substitute for a grid" in section


# --------------------------------------------------------------------------------- each tool


def test_every_tool_has_a_section_in_registry_order() -> None:
    assert list(sections(catalogue.render())) == [entry.name for entry in registry.TOOLS]


def test_each_section_gives_the_tool_description_verbatim() -> None:
    found = sections(catalogue.render())
    for entry in registry.TOOLS:
        assert entry.description.strip()
        assert entry.description in found[entry.name].replace("\n> ", " ")


def test_each_section_lists_every_input() -> None:
    found = sections(catalogue.render())
    for entry in registry.TOOLS:
        names = table_names(subsection(found[entry.name], "Inputs"))
        assert names, entry.name
        assert names == list(entry.input_model.model_fields), entry.name


def test_each_section_marks_required_inputs_and_gives_defaults() -> None:
    found = sections(catalogue.render())
    inputs = subsection(found["snap_points"], "Inputs")
    assert re.search(r"^\| `points` \| yes \|", inputs, flags=re.MULTILINE)
    assert re.search(r"^\| `tolerance` \| no, default `0\.25` \|", inputs, flags=re.MULTILINE)


def test_each_section_lists_every_output() -> None:
    found = sections(catalogue.render())
    for entry in registry.TOOLS:
        names = table_names(subsection(found[entry.name], "Outputs"))
        assert names, entry.name
        assert names == list(entry.output_model.model_fields), entry.name


def test_each_section_lists_exactly_the_codes_the_tool_can_return() -> None:
    found = sections(catalogue.render())
    for entry in registry.TOOLS:
        listed = re.findall(r"^- `([a-z_]+)`", subsection(found[entry.name], "Errors"), re.M)
        assert listed, entry.name
        assert tuple(listed) == entry.errors, entry.name


def test_each_section_says_whether_the_tool_changes_the_store() -> None:
    found = sections(catalogue.render())
    for entry in registry.TOOLS:
        expected = "yes" if entry.writes_to_store else "no"
        assert f"**Changes the store**: {expected}" in found[entry.name], entry.name


# ------------------------------------------------------------------------------ error codes


def test_every_error_code_is_explained_with_its_meaning_and_remedy() -> None:
    text = catalogue.render()
    table = text.rsplit("\n## Error codes\n", 1)[1]
    assert "| Code | Meaning | What the caller should do |" in table
    codes: tuple[ErrorCode, ...] = get_args(ErrorCode)
    assert table_names(table) == list(codes)
    for code in codes:
        row = f"| `{code}` | {ERRORS[code].meaning} | {ERRORS[code].default_remedy} |"
        assert row in table, code
