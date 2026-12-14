# Contracts of the orchestrated trace

## Changed

| What | Where it lives | What this feature does | Described in |
|------|----------------|------------------------|--------------|
| Workspace contract | `contracts/workspace/v1/` | 1.0.0 → 1.1.0, additions only | [workspace-1.1.0.md](workspace-1.1.0.md) |
| The trace record | `specs/003-single-pass-trace/contracts/trace-record.schema.json` | `record_version` 1.0.0 → 1.1.0, additions only. The schema file is extended in place, with the test that validates a team record against it | [../data-model.md](../data-model.md), section 10 |

## Added, internal to the tracer

| What | Described in | For whom |
|------|--------------|----------|
| The actions offered to each agent of the team | [team-actions.md](team-actions.md) | The prompts and the hand-written turns of the tests; not another container |

## Consumed, unchanged

| What | Where | Version |
|------|-------|---------|
| The toolbox's tools | `toolbox/contracts/`, `docs/tool-catalogue.md` | 0.1.0 |
| The store's layout | `toolbox/contracts/` | as Feature 3 uses it |
| The single agent's actions | `specs/003-single-pass-trace/contracts/model-actions.md` | unchanged |

Six of the toolbox's fourteen tools are used by the team: `crop_region`, `overlay_geometry`,
`detect_segments`, `snap_points`, `merge_segments`, `join_endpoints`. The backend itself
calls `crop_region`, `detect_segments` and `overlay_geometry` for hand-overs, and
`propose_grids`, `assemble_uvtt` and `validate_uvtt` as in Feature 3. A test builds every
input the team can send and validates it against the toolbox's committed schemas, as
Feature 3's does.

## Versioning

- The workspace contract follows its own README. This is a minor version.
- The record: a field or a line type added raises the minor version; readers accept unknown
  properties and pass over line types they do not know.
- The team's actions carry no version: they are not exposed to another container, and a
  change to them changes the prompts and the tests in the same change.
