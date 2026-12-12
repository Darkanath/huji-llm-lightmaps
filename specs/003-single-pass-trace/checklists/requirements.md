# Specification Quality Checklist: Single-Pass Trace

**Purpose**: Validate specification completeness and quality before proceeding to planning
**Created**: 2026-12-12
**Feature**: [spec.md](../spec.md)

## Content Quality

- [x] No implementation details (languages, frameworks, APIs)
- [x] Focused on user value and business needs
- [x] Written for non-technical stakeholders
- [x] All mandatory sections completed

## Requirement Completeness

- [x] No [NEEDS CLARIFICATION] markers remain
- [x] Requirements are testable and unambiguous
- [x] Success criteria are measurable
- [x] Success criteria are technology-agnostic (no implementation details)
- [x] All acceptance scenarios are defined
- [x] Edge cases are identified
- [x] Scope is clearly bounded
- [x] Dependencies and assumptions identified

## Feature Readiness

- [x] All functional requirements have clear acceptance criteria
- [x] User scenarios cover primary flows
- [x] Feature meets measurable outcomes defined in Success Criteria
- [x] No implementation details leak into specification

## Notes

- Validated in one pass on 2026-12-12; all items pass.
- Python, LangGraph and the container boundary appear once, in Assumptions under "Constraints
  carried over". They are fixed by the constitution and the feature description, and are
  stated as constraints, not as design. No requirement or success criterion names them.
- The providers, Roll20, Universal VTT, the workspace contract and the toolbox are named
  because they are what the user chooses, receives and already has, not implementation
  choices. The contract's reason kinds are named only in Open Question OQ-1, where the
  question is which of them to send.
- There is no [NEEDS CLARIFICATION] marker. Four points are listed in the spec under "Open
  Questions" (OQ-1 to OQ-4), as the feature description asked for anything contract 1.0.0
  cannot carry. Each has a choice that keeps the contract unchanged, so planning is not
  blocked; the project owner may decide otherwise through `/speckit-clarify`:
  - OQ-1: the causes of a failed trace are sent under the contract's four known reason kinds.
  - OQ-2: "partial" is marked beside the file and in the trace record, not inside the file,
    because the toolbox's build tool has no input for it.
  - OQ-3: a grid measured with an offset is proposed as columns only.
  - OQ-4: a contract test found to depend on the stand-in is reported, not edited.
- Decided by assumption and open to correction: the suggested defaults table (cap 1.00 USD,
  60 steps, 4 actions a step, the timeouts and retries, the light source and portal defaults,
  the five phase names); the feed bound of 360 lines and the expected range of 30 to 200; a
  limit of 2,000 committed items; refused commits shown in the feed as failed calls and
  accepted commits not shown in it; phases that describe and do not restrict; the agent
  starting only when the stream is opened; an explicit consent to crop on the command line.
- For the plan's Constitution Check, the spec's Assumptions list the deviations to record:
  Principle VI (one pass, no areas, no verification), Principle VII (the working image is
  embedded, not the original, when the user consented to a crop), Principle V (no grid
  offset, carried over), and the evaluation gate of Principle VIII, which cannot apply before
  the evaluation feature exists.
- Re-validated on 2026-12-12 after clarification; all items still pass. The project owner
  accepted OQ-1 to OQ-4 as proposed and every assumption as a placeholder to tune after the
  first real traces, and added to OQ-3 that the trace record notes a measured grid offset
  (FR-083; numbered after FR-082 so that no existing number moves).
- Re-validated on 2026-12-12 after `/speckit-clarify` (four questions); all items still pass.
  Added: FR-084 (recorded responses are played back only from the test suite), FR-085 (one
  setting for provider reasoning, off by default), FR-086 (a limit on a trace's total time,
  placeholder 4 minutes). Confirmed: keys of all three providers for the recordings of FR-079.
- 2026-12-12, after `/speckit-analyze`: FR-085 reworded (the setting controls whether
  reasoning summaries are requested and shown, not whether the model reasons); the per-model
  effort level added to FR-004; the expected range of 30 to 200 feed lines removed from
  SC-010 and the Assumptions, the limit of 500 by construction kept.
