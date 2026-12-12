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
| The command-line entry | [cli.md](cli.md) | **Not built** (dropped on 2026-12-13): `tracer trace` does not exist; `tracer serve` and `tracer contract` do |
| The trace record | [trace-record.schema.json](trace-record.schema.json) | The evaluation feature; any tool that reads structured logs |
| The actions offered to the model | [model-actions.md](model-actions.md) | The prompts and the recorded traces; not another container |

The third is internal: it is written down because the prompts, the recordings and the tool
contract all depend on it.

### The trace record, as built

[trace-record.schema.json](trace-record.schema.json) is the description of what a full record
holds. What is written today (`tracer/src/tracer/trace/record.py`):

| Line | Written today |
|------|---------------|
| `trace` | Yes: the model, the map, the confirmed grid, the grid measurement with its offset, the settings that governed the trace. `source` is always the service: there is no command line |
| `model_call` | Yes, one for every try of every step, whatever its outcome |
| `toolbox_call` | For every toolbox action of the model. **Not** for the service's own calls outside a step (the grid measurement, the export): the run does not keep them |
| `commit` | Yes, accepted and refused |
| `summary` | Yes, for every ending of a trace that started |

No test validates a record against the schema file: that test was task T045, dropped by the
project owner on 2026-12-13. The records of the eight real traces of 2026-12-12 that were
kept (traces 6 to 13 of `docs/results/single-pass-baseline/`) were checked against it by
hand on 2026-12-13, and every line was valid. The tests of the record are those of
`tracer/tests/agent/test_record.py`, which compare its lines with what the trace did.

## Versioning

The command's options and exit statuses, and the record's schema, carry a version of their
own, `1.0.0`, written in the record's first line as `record_version`. A field added to the
record raises the minor version; a field removed or changed in meaning raises the major.
