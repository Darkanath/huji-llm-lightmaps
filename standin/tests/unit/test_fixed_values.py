"""Fixed values of the stand-in (SC-015, T119).

A named numeric constant in the stand-in's source must be named in data-model.md section 5,
"Fixed on purpose", with its reason. The contract version the stand-in states must be the
contract's own.
"""

import json
import re
from pathlib import Path

import pytest

from standin import app

REPOSITORY = Path(__file__).resolve().parents[3]
SOURCE = REPOSITORY / "standin" / "src" / "standin"
CONSTANT = re.compile(
    r"^([A-Z][A-Z0-9_]*)(?: *: *[\w\[\]]+)? *= *(-?[0-9][0-9_.]*) *(?:#.*)?$", re.MULTILINE
)
TRIVIAL = {"0", "1", "-1"}


def section_five() -> str:
    text = (REPOSITORY / "specs/002-ui-workspace/data-model.md").read_text(encoding="utf-8")
    start = text.index("### Fixed on purpose")
    return text[start:]


def constants() -> list[tuple[str, str, str]]:
    found: list[tuple[str, str, str]] = []
    for path in sorted(SOURCE.rglob("*.py")):
        for match in CONSTANT.finditer(path.read_text(encoding="utf-8")):
            if match.group(2) not in TRIVIAL:
                found.append((match.group(1), path.name, match.group(2)))
    return found


def test_the_scan_finds_the_constants_it_is_meant_to_find() -> None:
    assert {"CANCEL_CHECK_SECONDS", "SERVE_PORT"} <= {name for name, _, _ in constants()}


@pytest.mark.parametrize(("name", "file", "value"), constants())
def test_a_named_constant_is_listed_in_section_5(name: str, file: str, value: str) -> None:
    assert f"`{name}`" in section_five(), f"{file}: {name} = {value}"


def test_the_contract_version_is_the_contracts_own() -> None:
    document = json.loads(
        (REPOSITORY / "contracts/workspace/v1/openapi.json").read_text(encoding="utf-8")
    )
    assert document["info"]["version"] == app.CONTRACT_VERSION
