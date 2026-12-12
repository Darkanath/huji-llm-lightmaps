---

description: "Task list for feature 003, the single-pass trace"
---

# Tasks: Single-Pass Trace

**Input**: Design documents from `/specs/003-single-pass-trace/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: Requested. Deterministic code is written test-first: the test exists and fails
before the code, error branches included. Tests are proportionate: one test per behaviour at
the cheapest level that shows it (plan.md, "Testing"). No test for any screen width.

**Organization**: By user story, in the order of work of plan.md. The task list is coarse on
purpose: a task names its files and the documents that define it, not every case.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: The user story of spec.md the task serves
- Paths are from the repository root. "DM" is `specs/003-single-pass-trace/data-model.md`

## Rules for every task

- Nothing in `frontend/`, `contracts/workspace/v1/`, `toolbox/` or `standin/` is changed
  (the one exception is the `standin` service's profile in `compose.yaml`, T004).
- No code is imported from `standin/` or `toolbox/`.
- No provider SDK is imported and no provider is named outside `tracer/src/tracer/adapters/`.
- A key is never logged, recorded, returned or put in an event; a provider's message is
  never passed on.
- A task that calls a real provider says so, costs money and needs a key in `.env`.

---

## Phase 1: Setup

**Purpose**: The project, its container and its place in the stack

- [X] T001 Create `tracer/` as a uv project shaped like `standin/`: `tracer/pyproject.toml` with the pinned dependencies of research R1 and the stand-in's ruff, pyright (strict) and pytest settings, the `live` marker excluded by default, `tracer/uv.lock`, the `src/tracer/` and `tests/` folders of plan.md
- [X] T002 [P] Add the `[tracer]` table to `config/lightmaps.toml` with every setting of DM section 1 at its placeholder value: the limits and timing table, `light.*`, `portal.state`, `phases`, `providers.<id>` and `models.<id>` with the identifiers and prices of research R4
- [X] T003 [P] Create `tracer/Dockerfile` after `standin/Dockerfile` (uid 10001, owning `/data` and `/records`), `.env.example` with the three key variables empty, and the `.env` entry in `.gitignore`
- [X] T004 Change `compose.yaml` and `compose.dev.yaml`: the `tracer` service with alias `backend`, its health check on `GET /api/v1/settings`, volumes `lightmap-data` and `lightmap-records`, optional `env_file`; profile `standin` on the stand-in; `frontend` no longer depending on it (research R10); records under `./data/records` in the development override
- [X] T005 [P] Generate `tracer/src/tracer/contract/models.py` from `contracts/workspace/v1/` with the `tracer contract` command in `tracer/src/tracer/cli.py`, and a test in `tracer/tests/contract/test_generated_models.py` that generates again and compares

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The deterministic parts every story stands on. Each task writes its failing
tests first, in `tracer/tests/unit/`, then the code.

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T006 [P] Configuration in `tracer/src/tracer/config.py` and `tracer/src/tracer/fixed.py`, tests in `tracer/tests/unit/test_config.py`: every setting of DM section 1 required and typed as its table says (`budget_cap`, `currency`, `step_limit`, `max_trace_seconds`, `max_actions_per_step`, `max_committed_items`, `max_feed_lines`, `max_note_chars`, `max_reasoning_chars`, `model_call_timeout_seconds`, `toolbox_call_timeout_seconds`, `provider_retries`, `provider_retry_pause_seconds` (added before T020), `output_corrections`, `quiet_stream_seconds`, `max_output_tokens`, `model_image_max_px`, `provider_reasoning`, `toolbox_url`, `records_dir`, `light.range`, `light.color`, `light.intensity`, `portal.state`, `phases[].name`, `phases[].prompt`, `providers.<id>.adapter`, `providers.<id>.key_variable`, `models.<id>.provider_model`, `models.<id>.effort`, `models.<id>.prices.*`, `models.<id>.long_context`); every check of DM "Checks at startup", one test each, the refusal naming the setting; `[workspace]` and `max_input_image_px` read unchanged; the values of DM "Fixed on purpose"
- [X] T007 [P] The clock in `tracer/src/tracer/clock.py` (now, sleep, deadline) and a hand-advanced clock in `tracer/tests/replay/clock.py`, tests in `tracer/tests/unit/test_clock.py` (research R14)
- [X] T008 [P] The grid rule in `tracer/src/tracer/maps/grid.py`, tests in `tracer/tests/unit/test_grid.py` run over `contracts/workspace/v1/examples/grid-cases.json`; produces DM "Confirmed grid" (`columns`, `rows`, `cell_size_px`, `crop_right_px`, `crop_bottom_px`)
- [X] T009 [P] Image checks, the crop to the working image and the reduction in `tracer/src/tracer/maps/images.py`, tests in `tracer/tests/unit/test_images.py`: format, file size and dimension refusals by the contract's kinds; DM "Map" (`format`, `width_px`, `height_px`)
- [X] T010 [P] The numbered view in `tracer/src/tracer/maps/images.py` and the stated range of cells in `tracer/src/tracer/agent/summaries.py`, tests in `tracer/tests/unit/test_numbered_view.py`: layout within `model_image_max_px`, numbering from 0, the steps 1, 2, 5, 10, the range from a reported pixel region (contracts/model-actions.md, "Reading coordinates off a picture"; research R8)
- [X] T011 [P] The shared store in `tracer/src/tracer/store.py`, tests in `tracer/tests/unit/test_store.py`: identifier from the bytes, temporary file and rename, skip when present, read with the bytes checked (research R7)
- [X] T012 [P] The event queue in `tracer/src/tracer/trace/events.py`, tests in `tracer/tests/unit/test_events.py`: `seq` assigned in one place, each event validated against the generated contract model, the translation of committed items to `wall_placed`, `portal_placed`, `light_placed` (DM section 5, "Committed item")
- [X] T013 [P] Committed items and commit checks in `tracer/src/tracer/trace/committed.py` and `tracer/src/tracer/agent/commit.py`, tests in `tracer/tests/unit/test_commit.py`: each refusal of DM section 5 with its actionable reason, whole-batch acceptance, `max_committed_items`; a test that the adding method has exactly one caller in `tracer/src/`
- [X] T014 [P] Cost in `tracer/src/tracer/trace/cost.py`, tests in `tracer/tests/unit/test_cost.py`: the four counts of DM `ModelTurn.usage` priced in `Decimal` with `models.<id>.prices.*`, six places, comparison with `budget_cap` (research R13)
- [X] T015 [P] Action shapes, door and portal, and summaries in `tracer/src/tracer/agent/actions.py`, `tracer/src/tracer/agent/terms.py`, `tracer/src/tracer/agent/summaries.py`, tests in `tracer/tests/unit/test_actions.py`: every shape of contracts/model-actions.md with its required `note`; a usable answer as DM section 5 defines it; shortening to `max_note_chars` and `max_reasoning_chars`; summaries that say "portal" and hold no image identifier
- [X] T016 [P] Reasons and refusals in `tracer/src/tracer/trace/reasons.py` and `tracer/src/tracer/api/problems.py`, tests in `tracer/tests/unit/test_reasons.py`: one fixed sentence per cause of DM section 6 with its `reason_kind`, the limit put in; a Problem per contract kind
- [X] T017 The adapter interface in `tracer/src/tracer/adapters/base.py` (DM section 4: `ModelRequest`, `ModelTurn`, `ModelTurn.stop`, `ProviderFailure`) and `tracer/src/tracer/adapters/registry.py`; the replay adapter and a scripted model that works on any map in `tracer/tests/replay/`; `ProviderFailure.kind` as DM section 4 defines it (`unavailable`, `rejected`, `refused`)
- [X] T018 The toolbox client in `tracer/src/tracer/toolbox.py` (one MCP session, typed errors from the five-field JSON, the call timeout from `toolbox_call_timeout_seconds`, research R6) and model action to MCP call in `tracer/src/tracer/agent/toolbox_actions.py` (grid and image supplied, cells to pixels, light range filled); tests in `tracer/tests/contract/test_toolbox_inputs.py` validating every producible input against `toolbox/contracts/schemas/*.input.json`; a fake toolbox behind the client's interface in `tracer/tests/replay/`
- [X] T019 A fixture in `tracer/tests/conftest.py` that starts the real toolbox from `toolbox/`'s own environment on a free port and a temporary store with a launcher (research R11), and a round-trip test in `tracer/tests/contract/test_store_layout.py`: a file written by `store.py` is accepted by a tool, and an image a tool wrote is read back

**Checkpoint**: The deterministic parts pass their tests; nothing calls a model yet

---

## Phase 3: User Story 1 - Trace a map with a real model and import the result (Priority: P1) 🎯 MVP

**Goal**: Load a map, get a grid proposal, trace it with an Anthropic model while watching
geometry and the feed, download a valid file that imports into Roll20.

**Independent Test**: With recorded responses of an Anthropic model for a sample map, run the
whole flow in the existing screen and get a file the toolbox validated, holding exactly what
the screen showed.

### Step 1 of the order of work: the walking skeleton, proven by tests only

- [X] T020 [US1] The session and the map and grid routes in `tracer/src/tracer/session.py`, `tracer/src/tracer/api/app.py`, `tracer/src/tracer/api/routes.py`: `create_app(settings, environ, adapters, toolbox, clock)`, settings with key presence and `simulated: false`, submit a map, confirm a grid with consent, the working image written to the store (DM section 2); tests in `tracer/tests/api/test_map_and_grid.py`
- [X] T021 [US1] The grid proposal in `tracer/src/tracer/maps/proposal.py` and its route: the first proposal of `propose_grids`, Detected or Estimated, the nearest usable columns, "not available" with a reason; DM "Grid measurement" (`status`, `source`, `cell_size_px`, `origin_px`, `offset_px`, `offset_from_corner`, `confidence`); tests first in `tracer/tests/unit/test_proposal.py`
- [X] T022 [US1] The agent's state and graph in `tracer/src/tracer/agent/state.py` and `tracer/src/tracer/agent/graph.py`: DM section 3 (`phase_index`, `step_count`, `corrections_used`, `conversation`, `pending`, `phase_ended`, `finished`), the nodes `enter_phase`, `call_model` (the adapter called through `call_with_retries` of `tracer/src/tracer/adapters/retry.py`, built before T020 with its tests in `tracer/tests/agent/test_retry.py`: the pause `provider_retry_pause_seconds` on the injected clock, abandoned by a stop), `act` of plan.md, corrections up to `output_corrections`, `end_phase` and `finish` (accepted only in the last phase, since 2026-12-13; a phase is reported only when it is entered), the recursion limit from the settings; prompts as files in `tracer/prompts/` (`system.md` and one per phase), first drafts; tests in `tracer/tests/agent/test_graph.py` with hand-written turns
- [X] T023 [US1] The trace run in `tracer/src/tracer/trace/run.py`: DM "Trace" and section 6, the task, `stop(ending)` where the first call wins, the one ending event, the feed lines of DM section 7, the first view with numbered edges, each call kept for the record; tests in `tracer/tests/agent/test_run.py`; the trace's `state` (`started`, `running`, then final) and its `ending` (`completed`, `cancelled`, `failed`, `capped`) as DM section 6 defines them
- [X] T024 [US1] The trace routes and the stream in `tracer/src/tracer/api/routes.py` and `tracer/src/tracer/api/stream.py`: start a trace (refused for a model whose provider has no key), the agent started when the stream is opened, a second opening refused, comment lines after `quiet_stream_seconds`, cancel; tests in `tracer/tests/api/test_stream.py` with the injected clock; settle whether FastAPI sends keep-alive comments itself (research R15)
- [X] T025 [US1] The export in `tracer/src/tracer/export.py` and its route: geometry from committed items only, `assemble_uvtt`, `validate_uvtt`, the document read from the store, the completeness header, `export_unavailable` otherwise, "nothing to export"; tests in `tracer/tests/api/test_export.py` against the real toolbox
- [X] T026 [US1] Drafts never reach the screen or the export: a test in `tracer/tests/agent/test_drafts.py` running a trace whose model drafts, previews and never commits, expecting no placed event and "nothing to export"
- [X] T027 [US1] The stand-in's contract tests against this service in `tracer/tests/contract/test_workspace_contract.py`: the service under Uvicorn in the test process with the replay adapter, `uv run --project ../standin pytest tests/contract` with `CONTRACT_BASE_URL` and `LIGHTMAPS_CONFIG` (research R11). **Report to the project owner**: tests run, tests skipped by the suite itself, and any test that depends on the stand-in, unedited (OQ-4). The stand-in's test that compares the ending cost with the stand-in's own `success.json` does not apply to this service, whose cost is an estimate from real token counts (FR-066): it is left untouched and listed by name as not applicable, with that reason
- [X] T028 [US1] Replay is test code only (FR-084): a test in `tracer/tests/unit/test_no_replay_in_package.py` that `tracer/src/` has no reference to replay and that no setting, environment variable, compose file or command-line option names it
- [X] T029 [US1] A minimal trace record in `tracer/src/tracer/trace/record.py`: the `trace`, `model_call` and `summary` lines of contracts/trace-record.schema.json, written once at the end by a temporary file and a rename; enough to read each step's duration and cost; and the `commit` lines, so that refused commits and their reasons can be reported at T034

**Checkpoint, step 1**: the whole contract answered in process; the suite offline with no key

### Step 2 of the order of work: Anthropic for real

- [X] T030 [US1] The Anthropic adapter in `tracer/src/tracer/adapters/anthropic.py`: images, strict tool definitions with `tool_choice` auto, adaptive thinking with summaries per `provider_reasoning`, `models.<id>.effort`, usage to the four counts, the opaque continuation, refusal as a stop reason, failures classed as unavailable, rejected or refused, `max_retries=0`, no fallback model (research R4); tests in `tracer/tests/agent/test_anthropic_adapter.py` against a local fake server
- [X] T031 [US1] `tracer serve` in `tracer/src/tracer/cli.py`, the image built and the stack started as quickstart.md section 2; the checks of quickstart.md section 3 that need no key
- [X] T032 [US1] The live check of the three Claude identifiers in `tracer/tests/live/test_identifiers.py` (FR-062), run once with a key, its date and outcome written in `tracer/MODELS.md`; the input and output prices of the three models confirmed against the pricing page, and no other price check; the open points of research R15 for Anthropic settled (the many-image limit, whether the model reads the numbered edges). **Calls a real provider**
- [X] T033 [US1] One real trace of a small sample map with the Sonnet model (`claude-sonnet`) in the existing screen, to a downloaded file (quickstart.md section 4); the prompts in `tracer/prompts/` revised until it completes, within a limit of ten real traces or 5 USD in total, whichever comes first. If the trace still does not complete, **stop and report** what the model does wrong, with the trace records, instead of trying further. Once the sample map completes, **ask the project owner which of their own maps to trace**, and trace it with Sonnet to a second downloaded file; then run the Opus model (`claude-opus`) once on the owner's map. **Calls a real provider**
- [X] T034 [US1] **STOP for the project owner**: hand over both files, the sample map's and the owner's map's, for import into Roll20 (SC-004). Report from the trace records, for each trace (Sonnet on the sample map, Sonnet on the owner's map, Opus on the owner's map, the last two side by side): the duration of each step, the number of steps in total and in each phase, the total time against the 10-minute limit, the estimated cost (FR-066), how many walls, portals and light sources were committed, how many commits were refused and why, and, from the `toolbox_call` lines, how many times each toolbox tool was called and how many of those calls failed. Report also how many real traces and how much money T033 used. Nothing after this task is built until the owner answers; the placeholder limits in `config/lightmaps.toml` are then set from these numbers

**Checkpoint**: User Story 1 works with a real model; the owner has imported a file

---

## Phase 4: User Story 2 - Stop, fail or run out of budget without losing work (Priority: P1)

**Goal**: Cancel, a failure, the cap, the time limit and a dropped stream each stop the trace
within 2 seconds, keep what was committed, and leave a partial export.

**Independent Test**: With recorded responses, cancel a trace mid-way and run traces that
fail, reach the cap and lose their reader; each ends as the spec says with its items kept.

- [X] T035 [US2] Record the real Anthropic trace of T033 (Sonnet on the small sample map) as provider-neutral turns in `tracer/tests/recordings/anthropic/`, a recorder in `tracer/tests/replay/`, a test in `tracer/tests/unit/test_recordings_hold_no_key.py` scanning every recording for anything shaped like a key, and the replayed map-to-valid-export test in `tracer/tests/agent/test_recorded_anthropic.py` (FR-079)
- [X] T036 [US2] Cancel and a dropped stream in `tracer/tests/api/test_stopping.py`, tests first, replaying the recorded trace of T035 altered at the point of stopping (FR-080): the cancel run 20 times, 20 of 20 ending within 2 seconds on the injected clock with one `cancelled` event, including during a model call that would last 60 seconds on that clock and during a toolbox call (SC-005); the reader going away stops the trace and is noted in the record; cancel before the stream is opened; a new trace can start afterwards; in every case an assertion that no model call and no toolbox call starts after the ending (SC-006)
- [X] T037 [US2] The limits in `tracer/tests/agent/test_limits.py`, tests first, replaying the recorded trace of T035 altered at the point of failure (FR-080), then what is missing in `tracer/src/tracer/trace/run.py` and `tracer/src/tracer/agent/graph.py`: `budget_cap` ends as capped after the call that reached it, `step_limit`, `max_committed_items` and `max_trace_seconds` end as failed with the reason of DM section 6, `max_actions_per_step` answers the rest as not carried out; for every ending an assertion that no model call and no toolbox call starts after it (SC-006)
- [X] T038 [US2] The failures in `tracer/tests/agent/test_failures.py`, tests first, replaying the recorded trace of T035 altered at the point of failure (FR-080): provider error and timeout after `provider_retries` with the pause `provider_retry_pause_seconds` between them, key not accepted, refusal, output unusable after `output_corrections`, toolbox unreachable or timed out, an unexpected error; each with its `reason_kind` and fixed sentence, and nothing of the provider's text or the key in any event, response, log or record
- [X] T039 [US2] The partial export in `tracer/tests/api/test_export.py`: after cancelled, failed and capped the file holds what was committed with the header `partial`; with nothing committed it is refused as the contract says

**Checkpoint**: User Stories 1 and 2 work; every ending keeps its items

---

## Phase 5: User Story 3 - Use any of the three providers (Priority: P2)

**Goal**: OpenAI and Google models trace through the same interface.

**Independent Test**: With recorded responses of one OpenAI model and one Google model, the
same flow gives a valid export; no code outside the adapters differs.

- [X] T040 [P] [US3] The OpenAI adapter in `tracer/src/tracer/adapters/openai.py`: the Responses API with `store=False`, images, function tools, reasoning items passed back, summaries per `provider_reasoning`, `models.<id>.effort`, usage with cached tokens (research R4); tests in `tracer/tests/agent/test_openai_adapter.py` against a local fake server
- [X] T041 [P] [US3] The Google adapter in `tracer/src/tracer/adapters/google.py`: the Interactions API with `store=False`, every model step resent unchanged, images in function results, thinking level and summaries, usage (research R4); begins with one live call to settle the open points of research R15; tests in `tracer/tests/agent/test_google_adapter.py`
- [X] T042 [US3] The live identifier check for the five OpenAI and Google models in `tracer/tests/live/test_identifiers.py`, outcomes in `tracer/MODELS.md`; the input and output prices of the five models confirmed against their pricing pages, and no other price check; one real trace each, recorded in `tracer/tests/recordings/openai/` and `tracer/tests/recordings/google/` with replayed tests beside the Anthropic one. **Calls real providers**
- [X] T043 [US3] A test in `tracer/tests/unit/test_provider_isolation.py` that no file outside `tracer/src/tracer/adapters/` imports a provider SDK or names a provider, and that adding a model is a configuration change only

**Checkpoint**: All eight configured models can be chosen

---

## Phase 6: User Story 4 - Know what a trace cost and keep its record (Priority: P2)

**Goal**: The reported cost is the estimate FR-066 describes, and every trace leaves a
complete record.

**Independent Test**: Each ended trace has one record that passes its schema and holds no key;
its cost is the one the stream reported.

- T044 **Dropped** (owner's decision, 2026-12-12): cost is an estimate from the reported tokens and the configured list prices, as T014 built it. No long-context prices, no hand calculations; the `long_context` setting is removed so that no setting exists that is not applied
- [ ] T045 **Not done: dropped by the project owner on 2026-12-13.** [US4] The complete record in `tracer/src/tracer/trace/record.py`, tests first in `tracer/tests/contract/test_trace_record.py`: every line of DM section 8 (`toolbox_call`, already written for the model's toolbox actions by the owner's decision before T030, here also for the service's own calls outside a step; `commit`; the full `trace` settings and grid measurement with its offset, the full `summary`), validated against contracts/trace-record.schema.json for each ending; a failure to write changes nothing else; for each ending, the record's calls, counts and ending compared with the events sent on the stream, and its cost the same estimate the stream reported (SC-012)
- [ ] T046 **Not done: dropped by the project owner on 2026-12-13.** [US4] No key and no image data anywhere: a test in `tracer/tests/api/test_no_secrets.py` that sets each provider's variable to a recognisable value, runs traces to every ending, and searches logs, records, responses and events for it (SC-013); scans every record for image data (base64 image content or an image's bytes); and scans every model request the adapters were given for the key value (FR-063, FR-071)

---

## Phase 7: User Story 5 - Run a trace from the command line (Priority: P2)

**Goal**: The same trace without the screen, for the evaluation feature.

**Independent Test**: With recorded responses, the command's export and record equal those
of the same trace run through the service.

- [ ] T047 **Not done: dropped by the project owner on 2026-12-13.** [US5] `tracer trace` in `tracer/src/tracer/cli.py` as contracts/cli.md: the options, the printed lines, the file names, interruption as a cancel; tests first in `tracer/tests/api/test_cli.py` for each exit status, and for equality with the service's result
- [ ] T048 **Not done: dropped by the project owner on 2026-12-13.** [US5] Run the command in the container as quickstart.md section 6 on a sample map. **Calls a real provider**

---

## Phase 8: User Story 6 - Get a useful grid proposal on a map without a visible grid (Priority: P3)

**Goal**: An Estimated proposal that is usable, or a clear "not available".

**Independent Test**: Proposals for the gridless sample maps and for an image with no
structure are usable columns marked Estimated, or "not available" with a reason.

- [ ] T049 **Deferred, not dropped** (the project owner, 2026-12-13): not done in this feature. [US6] Proposal quality in `tracer/tests/contract/test_proposal_samples.py` over `toolbox/samples/maps/` and `labels.json`: the maps with a grid give Detected at the labelled columns (SC-021); the maps without give Estimated usable columns or "not available"; an image with no structure gives "not available"
- [ ] T050 **Deferred, not dropped** (the project owner, 2026-12-13): not done in this feature. [US6] What T049 shows to be missing in `tracer/src/tracer/maps/proposal.py`, within the toolbox's measurement as it is; anything that would need a toolbox change is reported to the project owner, not built

---

## Phase 9: Polish & Cross-Cutting Concerns

- [X] T051 [P] `README.md` and `tracer/README.md`: starting either backend, never both; keys in `.env`; the records (the command line was dropped with T047)
- [ ] T052 **Not done: dropped by the project owner on 2026-12-13.** [P] A test in `tracer/tests/unit/test_fixed_values.py` that scans `tracer/src/` for bare limits outside `fixed.py` (SC-019)
- [X] T053 Set the limits, effort levels and prices in `config/lightmaps.toml` from the numbers of T034 and T042, and check the consistency of the timeouts with the total time (plan.md, difference 11). As closed on 2026-12-13: confirmed that the file holds what the real traces used (80 steps, 600 seconds, 1.00 USD; Sonnet high; Opus, Sol and Neon medium); nothing was changed
- [X] T054 The whole suite offline with no key and the providers blocked, ruff, pyright; then the screen's end-to-end suite against the stand-in from a stopped stack (quickstart.md sections 1 and 8), unchanged at 256 tests. As closed on 2026-12-13: with no key set; access to the providers was not blocked by other means; the toolbox's and the stand-in's suites were run too
- [ ] T055 **Not done: dropped by the project owner on 2026-12-13.** Walk through quickstart.md sections 2 to 9 on the real stack and correct the guide where it differs

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: none
- **Foundational (Phase 2)**: after Setup; blocks every story
- **US1 (Phase 3)**: after Foundational. T020 to T029 are the skeleton; T030 to T034 need a key
- **Everything after T034 waits for the project owner's answer**
- **US2 (Phase 4)**: after US1 (it records US1's trace and stops US1's run)
- **US3 (Phase 5)**: after US1; independent of US2
- **US4 (Phase 6)**: after US1
- **US5 (Phase 7)**: after US1; its exit statuses for endings need US2
- **US6 (Phase 8)**: after T021; independent of the rest
- **Polish (Phase 9)**: after the stories wanted

### Within Each Story

- A test is written and fails before its code
- T022 before T023 before T024; T025 needs T023; T027 needs T020 to T025
- T030 before T031 to T033; T033 before T034 and T035

### Parallel Opportunities

- T002, T003, T005 after T001
- All of T006 to T016: different files, no dependency on each other
- T040 and T041: one adapter each
- T051 beside T052
- US3, US4, US5 and US6 can proceed side by side once US1 is accepted

## Parallel Example: Foundational

```text
Task: "T008 The grid rule in tracer/src/tracer/maps/grid.py"
Task: "T011 The shared store in tracer/src/tracer/store.py"
Task: "T012 The event queue in tracer/src/tracer/trace/events.py"
Task: "T014 Cost in tracer/src/tracer/trace/cost.py"
```

## Implementation Strategy

### MVP: User Story 1

1. Setup, then Foundational
2. The skeleton (T020 to T029), proven by tests with no key; report T027's numbers
3. Anthropic for real (T030 to T033)
4. **Stop at T034**: the owner imports both files into Roll20 and sets the limits

### Then

5. US2: record the trace, then every way of stopping
6. US3: OpenAI and Google
7. US4 and US5: cost, records, the command line
8. US6: proposals on gridless maps
9. Polish

## Notes

- 55 tasks, by the planning prompt's "well under 80"
- Tasks that call a real provider: T032, T033 (at most ten traces or 5 USD on prompt revision, then two traces of the owner's map), T041 (one call), T042, T048
- Commit after each task or logical group
