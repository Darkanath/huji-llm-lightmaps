# Contracts: Single-Pass Trace

This service adds no contract between containers and changes none. It consumes three that
exist and exposes three things of its own.

## Consumed, unchanged

| Contract | Version | Where | How this service is held to it |
|----------|---------|-------|--------------------------------|
| Workspace contract | 1.0.0 | [contracts/workspace/v1/](../../../contracts/workspace/v1/) | Its models are generated from the contract, with a test that generates again and compares. The stand-in's contract tests run against this service, unchanged |
| Toolbox tools over MCP | 0.1.0 | [docs/tool-catalogue.md](../../../docs/tool-catalogue.md), [toolbox/contracts/schemas/](../../../toolbox/contracts/schemas/) | Every input this service can send is validated in a test against the committed input schemas; a round-trip test calls the real toolbox |
| Store layout | 0.1.0 | [specs/001-agent-toolbox/contracts/store-layout.md](../../001-agent-toolbox/contracts/store-layout.md) | Implemented independently in `tracer/src/tracer/store.py`; a test writes a file by the layout and reads it through a tool, and reads back a file a tool wrote |

The service reports `contract_version: "1.0.0"` and `simulated: false`.

## Exposed

| What | Where | For whom |
|------|-------|----------|
| The command-line entry | [cli.md](cli.md) | The project owner and the evaluation feature |
| The trace record | [trace-record.schema.json](trace-record.schema.json) | The evaluation feature; any tool that reads structured logs |
| The actions offered to the model | [model-actions.md](model-actions.md) | The prompts and the recorded traces; not another container |

The first two are covered by tests in `tracer/tests/contract/`. The third is internal: it is
written down because the prompts, the recordings and the tool contract all depend on it.

## Versioning

The command's options and exit statuses, and the record's schema, carry a version of their
own, `1.0.0`, written in the record's first line as `record_version`. A field added to the
record raises the minor version; a field removed or changed in meaning raises the major.
