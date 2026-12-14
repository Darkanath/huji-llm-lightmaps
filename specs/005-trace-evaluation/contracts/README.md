# Contracts of the trace evaluation

The evaluation talks to no other container. Its interfaces are files and one command.

## Added

| What | Described in | For whom |
|------|--------------|----------|
| The command `evaluate` | [command.md](command.md) | The owner, and any later script that scores traces |
| The data file of a run, `data_version` 1.0.0 | [data-file.md](data-file.md) | `evaluate compare`, charts, a later feature that reads scores |
| The stage list | [stage-list.md](stage-list.md) | The owner, who corrects it; `evaluate score`, which reads it |
| `[evaluation]` of the shared configuration | [../data-model.md](../data-model.md), section 1 | The owner |

The report (`<date>-<label>.md`) is for reading and has no contract: nothing parses it.

## Consumed, unchanged

| What | Where | Versions | What is read |
|------|-------|----------|--------------|
| The trace record | `specs/003-single-pass-trace/contracts/trace-record.schema.json` | 1.0.0, 1.1.0 | The `trace` line and the `summary` line only ([../data-model.md](../data-model.md), section 3). Every other line is passed over |
| Universal VTT | `toolbox/contracts/uvtt.schema.json` | format 0.3 | `resolution`, `line_of_sight`, `portals[].bounds`, `lights[].position`, `image`; of an export also `lightmap_tracer.grid.confirmed` |
| The shared configuration | `config/lightmaps.toml` | | `[evaluation]` only; other tables are ignored |

Two contract tests hold the evaluation to what it consumes: the made-up records of its
tests validate against the record's committed schema, and the made-up exports against the
Universal VTT schema. Both schemas are read from where they are committed; no code of the
tracer or the toolbox is imported.

## Versioning

- **The data file**: a field added raises the minor version; a field removed or a meaning
  changed raises the major. `evaluate compare` refuses two files whose major versions
  differ and accepts unknown fields.
- **The record**: the evaluation reads major version 1. A record of another major version
  is listed as not scored.
- **The stage list and the command** carry no version: they change with the code that
  reads them, in the same change.
