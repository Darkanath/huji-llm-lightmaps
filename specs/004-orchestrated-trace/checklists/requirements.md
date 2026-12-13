# Specification Quality Checklist: Orchestrated Trace

**Purpose**: Validate specification completeness and quality before proceeding to planning
**Created**: 2026-12-13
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

- Validated in one pass on 2026-12-13; all items pass.
- Toolbox tools are named (`snap_points`, `join_endpoints`, `detect_segments` and others)
  because the feature description names them and asks that the roles be pushed onto them.
  They are what the project already has, not a design choice of this feature. SC-018 names
  `join_endpoints` for the same reason.
- The workspace contract, its version and its version rule are named because the feature
  description asks the spec to say what changes in it and how the version check protects an
  older screen.
- There is no [NEEDS CLARIFICATION] marker. Seven points are listed in the spec under "Open
  Questions" (OQ-1 to OQ-7), each with a choice made so that planning is not blocked:
  - OQ-1: the contract's existing version check lets a 1.0 screen use a 1.1 backend. Decided
    on 2026-12-13: the version stays 1.1.0 and the real backend checks the screen at the
    start of a trace (FR-057).
  - OQ-2: opening a wall is backend code; the toolbox has no tool for it.
  - OQ-3: the backend adds cell numbers to the toolbox's pictures.
  - OQ-4: candidates and placed walls share a colour in the toolbox's overlay.
  - OQ-5: the toolbox's own description of `snap_points` contradicts the walls role's rule.
  - OQ-6: decided on 2026-12-13: a trace with a failed tile ends as completed and its export
    is reported as partial.
  - OQ-7: no sample map is wider than 40 columns; the owner supplies one.
- Clarified on 2026-12-13 (five questions, see the spec's Clarifications): OQ-1; OQ-6; the
  roles after a failed role still work on the tile; the feed limit is 2,000 lines, checked
  once; a role may change or remove its own items in its first turn. Re-validated after
  the session: all items still pass.
- The suggested defaults, the tool subset of each role, and how phases are reported without
  a screen change are in Assumptions, as placeholders for the plan.
- Six deviations from the constitution (Principles III, IV, V, VI, VII, VIII) are recorded
  in Assumptions for the plan's Constitution Check.
