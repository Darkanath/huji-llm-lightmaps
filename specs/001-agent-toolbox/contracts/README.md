# Contracts: Agent Toolbox

**Contract version**: 0.1.0

The toolbox has two interfaces to other containers. Both are documented here and covered by
contract tests (constitution Principles I and XI).

| Interface | Contract | Tested by |
|-----------|----------|-----------|
| MCP tools over streamable HTTP | [tool-catalogue.md](tool-catalogue.md) and [schemas/](schemas/) | Integration tests calling every tool through an MCP client |
| Shared volume | [store-layout.md](store-layout.md) | Store tests, and an integration test that writes a file by the contract and reads it through a tool |

Files:

- [tool-catalogue.md](tool-catalogue.md): each tool's name, agent-facing description, inputs,
  outputs and errors.
- [schemas/](schemas/): one JSON Schema per tool input and output
  (`<tool>.input.json`, `<tool>.output.json`), plus `tool_error.json`. 29 files.
- [models.py](models.py): the Pydantic models the schemas are generated from.
- [uvtt.schema.json](uvtt.schema.json): the Universal VTT format, used by `assemble_uvtt` and
  `validate_uvtt`.
- [store-layout.md](store-layout.md): how images and documents are named and stored on the
  shared volume.

## How the schemas are produced

The schemas are generated, never edited by hand.

- **Now (design)**: from the draft models in `models.py`, with the command in that file's
  header.
- **After implementation**: the models live in `toolbox/src/toolbox/models/`, and
  `toolbox export-contracts` writes the schemas to `toolbox/contracts/`. The copies here are
  then replaced by a pointer to that directory.

Three tests keep the contract honest:

1. The committed schemas equal what the models generate.
2. For every tool, the input and output schema the running server advertises equals the
   committed schema.
3. The committed tool catalogue equals what the registered tools generate.

## Versioning

- The contract version is the server's version, reported in the MCP `initialize` response and
  by `/health`.
- It follows semantic versioning. Removing or renaming a tool or field, tightening an input,
  or changing a default is a major change. Adding a tool or an optional field is minor.
- A change to any file here updates the version, the schemas, the catalogue and the contract
  tests in the same change (constitution, Development Workflow).

## Health

`GET /health` returns `200` with `{"status": "ok", "version": "<contract version>"}`. It is
used by the Compose health check and needs no MCP client.
