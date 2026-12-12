# LLM Lightmaps Constitution

## Core Principles

### I. Container-First Architecture

- Every component MUST run in its own Docker container, orchestrated with Docker Compose.
- The whole system MUST start with a single command on a CPU-only laptop.
- The frontend MUST be exactly one container, built with React and TypeScript.
- All backend services MUST be written in Python.
- Containers MUST communicate only through documented, versioned API contracts.
- Containers MUST NOT share code or state except through those contracts and through volumes
  declared in the Compose file.

**Rationale**: Hard container boundaries keep each component independently replaceable and
testable, and a one-command start on commodity hardware makes the system reproducible for
anyone evaluating it.

### II. No Model Training

- All visual understanding MUST come from hosted multimodal LLMs.
- The system MUST NOT depend on a GPU at build time, test time or run time.
- The project MUST NOT fine-tune any model.
- The repository and the container images MUST NOT contain or download local model weights.

**Rationale**: The project's question is what hosted multimodal models can do unaided. Training
and local inference would add hardware requirements and time the project does not have, and
would break the CPU-only laptop guarantee of Principle I.

### III. Provider-Agnostic Models

- OpenAI, Google Gemini and Anthropic Claude MUST all be supported behind a single internal
  model interface.
- The user MUST be able to pick the model for each agent role in the UI.
- Provider-specific logic MUST NOT exist outside the adapter layer.
- Adding a model from a supported provider MUST be a configuration change, not a code change.

**Rationale**: Comparing providers is a core goal (Principle VIII), and it is only a fair
comparison if everything outside the adapter is identical. Confining provider differences to
one layer also keeps model churn from rippling through the codebase.

### IV. Agents Propose, Code Decides

- Multi-agent orchestration MUST use LangGraph with explicit, typed state.
- LLM agents MUST return schema-validated structured output only; output that fails validation
  MUST be rejected, never passed downstream.
- All deterministic work MUST be plain, unit-tested Python. This includes grid math, image
  tiling, coordinate transforms, merging and deduplicating geometry across tile seams, and UVTT
  serialization.
- An LLM MUST NOT write the final output file directly.

**Rationale**: LLMs are unreliable at arithmetic and exact formats, and reliable code is cheap.
Restricting agents to validated proposals makes failures detectable at the boundary and keeps
every deterministic step testable and repeatable.

### V. Human-Overridable Pipeline

- Every inferred value (including grid size, grid origin and area segmentation) MUST be
  suppliable or correctable by the user.
- A user-supplied value MUST always take precedence over an inferred one, and inference MUST
  NOT overwrite it later in the pipeline.
- The result of each pipeline stage MUST be inspectable in the UI.

**Rationale**: Inference will sometimes be wrong, and an error in an early stage such as grid
detection corrupts everything after it. The user needs to see where the pipeline went wrong and
fix it there, instead of discarding the whole run.

### VI. Segment, Verify, Merge

- Large maps MUST be split into areas, each processed by an independent agent.
- Each area result MUST be verified before it is merged.
- A failed area MUST fail alone: it MUST be retryable on its own and MUST NOT discard or
  invalidate the results of other areas.

**Rationale**: Smaller areas keep each LLM call within the resolution and attention a model
handles well. Isolating failures means a single bad area costs one retry, not the tokens and
time already spent on the rest of the map.

### VII. Output Correctness

- Every exported file MUST validate against the Universal VTT schema.
- Coordinates in the exported file MUST be in grid units derived from the confirmed grid.
  A grid confirmed by the user is the default and the rule.
- A file MAY be exported from an unconfirmed grid only when both of these hold: the user or
  the run configuration explicitly requested it, and the result is flagged as unconfirmed
  wherever it is returned, shown or stored. An agent MUST NOT choose this on its own.
- The exported file MUST embed the original image.
- A file that fails validation MUST NOT be offered for download.

**Rationale**: The export is the product. A file that a virtual tabletop rejects or misaligns
is worth less than no file, because the user finds out only after importing it. The one
exception exists for runs with no user present to confirm, such as evaluation and batch
runs, and the flag keeps such a file from being mistaken for a confirmed one.

### VIII. Evaluation Is a Feature

- A fixed set of reference maps with ground-truth geometry MUST live in the repository.
- A repeatable evaluation run MUST score any model configuration on quality, latency and cost.
- Evaluation results MUST be saved to disk in a form that allows providers and models to be
  compared across runs.
- Changes to prompts or agent graphs MUST be judged by this evaluation run, not by visual
  inspection alone.

**Rationale**: Prompt and graph changes that look better on one map routinely regress others.
A fixed, scored benchmark is the only way to know whether a change helped and to compare
providers on equal terms.

### IX. Observability and Cost Control

- Every LLM call MUST be traced with model, token counts, latency and cost.
- Traces MUST be grouped per job.
- Each job MUST have a configurable budget cap.
- When the cap is reached, the job MUST stop cleanly: no further LLM calls are made, and
  results completed so far are preserved and reported.

**Rationale**: Multi-agent pipelines over large images can spend money quickly and invisibly.
Per-job tracing explains where the cost and time went, and a hard cap bounds the worst case.

### X. Secrets and Data

- API keys MUST come only from environment variables or the user's session.
- API keys MUST NOT be logged, written to disk or committed to the repository.
- Uploaded maps MUST stay on the local machine; the only permitted outbound transfer of map
  data is the call to the LLM provider the user chose.

**Rationale**: The user supplies their own paid keys and their own, possibly licensed, map
artwork. Neither may leak through logs, files, the repository or third-party services.

### XI. Testing Discipline

- Deterministic code MUST be written test-first: the test exists and fails before the
  implementation is written.
- Agent nodes MUST be tested against recorded LLM responses.
- The test suite MUST run offline and MUST NOT incur any API cost.
- Contract tests MUST cover every inter-container API.

**Rationale**: Test-first keeps the deterministic core (Principle IV) trustworthy. Recorded
responses make agent tests fast, free and repeatable, and contract tests are what make the
container boundaries of Principle I safe to rely on.

### XII. Simplicity

- Designs MUST be the smallest that satisfies the spec.
- Every additional service, dependency or abstraction MUST be justified in the plan.
- Where two designs both satisfy the spec, the one with fewer moving parts SHOULD be chosen.

**Rationale**: This is a solo, time-boxed project. Every extra part costs time to build,
test and debug that is then unavailable for the features that matter.

### XIII. Interface Quality

- The UI MUST follow one design system: tokens for colour, type and spacing, plus a set of
  shared components.
- The design system MUST be defined in the first feature and reused by every later feature.
- Every long-running action (one that waits on an LLM call, or may otherwise take longer than
  one second) MUST show live progress.
- Every failure MUST show an error state the user can recover from in place, by retrying,
  correcting input or going back, without reloading the page or losing completed work.
- Every view MUST be fully operable with the keyboard alone.
- Every view MUST work at laptop width: viewports 1280 px wide and wider. Tablet and other
  widths are out of scope and are not tested.
- A feature MUST NOT introduce a one-off style or component unless the plan justifies why the
  design system cannot serve.

**Rationale**: The pipeline is slow, fallible and meant to be inspected and corrected by the
user (Principles V and VI), so progress, error recovery and consistency are part of the
function, not polish. One design system set up once is also the cheapest way for a solo
developer to keep later features consistent (Principle XII).

## Technology Constraints

The following stack is fixed by the principles above and MUST NOT be changed without an
amendment:

- **Runtime**: Docker containers orchestrated with Docker Compose, CPU-only (Principles I, II).
- **Frontend**: one container, React with TypeScript (Principle I), built on one design system
  (Principle XIII).
- **Backend**: Python services only (Principle I).
- **Agent orchestration**: LangGraph with explicit, typed state (Principle IV).
- **Model providers**: OpenAI, Google Gemini and Anthropic Claude, accessed through one adapter
  layer (Principle III).
- **Output format**: Universal VTT, schema-validated before download (Principle VII).

Choices not listed here (libraries, frameworks within a service, storage) are left to the plan
and are subject to Principle XII.

## Development Workflow and Quality Gates

- Every implementation plan MUST include a Constitution Check that assesses the design against
  each principle before work begins, and again after the design is complete.
- A change MUST NOT be considered complete unless the full test suite passes offline
  (Principle XI).
- A change to a prompt or an agent graph MUST include the evaluation results from before and
  after the change (Principle VIII).
- A change to an inter-container API MUST update the contract's version, its documentation and
  its contract tests in the same change (Principles I, XI).
- A change that adds a service, dependency or abstraction MUST point to its justification in
  the plan (Principle XII).
- A change that adds a style or component outside the design system MUST point to its
  justification in the plan (Principle XIII).

## Governance

- This constitution overrides all other project guidance. Where another document conflicts
  with it, the constitution wins.
- Any deviation from a principle MUST be recorded, with its justification, in the Complexity
  Tracking section of the relevant plan. An unrecorded deviation is a defect.
- Amendments MUST be made by editing this file, and MUST update the version and the Last
  Amended date in the same change.
- Versions follow semantic versioning:
  - **MAJOR**: a principle is removed or redefined in a backward-incompatible way.
  - **MINOR**: a principle or section is added, or guidance is materially expanded.
  - **PATCH**: clarifications, wording and other non-semantic refinements.
- Compliance MUST be reviewed at each plan's Constitution Check and again before a feature is
  considered complete.

**Version**: 2.0.0 | **Ratified**: 2026-12-09 | **Last Amended**: 2026-12-12

**Amendment 2.0.0 (2026-12-12)**: Principle XIII requires laptop width (1280 px and wider)
and no longer names tablet widths. Reason: this is a single-user course project, run on one
laptop; supporting and testing a second width costs time the project does not have and serves
no user it has. The version is MAJOR, as the project owner decided: a requirement of a
principle is redefined, and a feature planned under the earlier text (tablet width) is no
longer bound by it. The scope applies to this feature and to all later ones; no feature adds
checks, tests or validations for other widths. (It was first numbered 1.3.0, as a MINOR
change; corrected the same day.)
