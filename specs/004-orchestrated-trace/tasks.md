---

description: "Task list for feature 004, the orchestrated trace"
---

# Tasks: Orchestrated Trace

**Input**: Design documents from `/specs/004-orchestrated-trace/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: Requested. Deterministic code is written test-first: the test exists and fails
before the code, error branches included. A task that names a test file and a source file
means the test first. Tests are proportionate: one test per behaviour at the cheapest level
that shows it (plan.md, "Testing"). No test for any width other than 1280 px.

**Organization**: By user story, in the order of work of plan.md. The task list is coarse on
purpose: a task names its files and the documents that define it, not every case.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: The user story of spec.md the task serves
- Paths are from the repository root
- "DM" is `specs/004-orchestrated-trace/data-model.md`; "DM §3 `Item.state`" cites that
  section's field, whose definition there is the rule to implement
- "WC" is `specs/004-orchestrated-trace/contracts/workspace-1.1.0.md`; "TA" is
  `specs/004-orchestrated-trace/contracts/team-actions.md`; "R7" is section R7 of
  `specs/004-orchestrated-trace/research.md`

## Rules for every task

- Nothing in `toolbox/` is changed. A tool that is missing or must change is written into
  spec.md as an open question instead.
- The screen changes in two ways only: geometry that can change, and the switch (spec
  FR-056).
- The single agent's behaviour, its tests in `tracer/tests/agent/` and its three recorded
  traces in `tracer/tests/recordings/` are not edited. If one fails, the change is wrong.
- The six existing files in `standin/scenarios/` are not edited.
- No code is shared between `frontend/`, `standin/`, `tracer/` and `toolbox/`. No provider is
  named outside `tracer/src/tracer/adapters/`.
- A key is never logged, recorded, returned or put in an event; a provider's message is
  never passed on.
- No setting has a default in code. No model, tool or backend code creates, moves or
  removes an item by itself (spec FR-041).
- A task that calls a real provider says so, costs money and needs a key in `.env`.
- End-to-end tests are run at two points in the feature: when its screen work is complete,
  and at its end (T057). `npm run e2e` is never run at a task checkpoint.

---

## Phase 1: Setup

**Purpose**: The places the feature's code goes, and a known green start

- [X] T001 Run the three unit suites of quickstart.md section 1 and `npm run check` in
  `frontend/` on the untouched branch and note that all pass; this is the state the guard
  tests protect. Note, on the untouched branch: the end-to-end scenario `rejected-upload`
  failed (`rejected-upload.spec.ts:176` and `:218`), and one stand-in test,
  `test_one_line_is_logged_when_a_trace_ends_with_how`, failed once and passed on re-run.
  Both are pre-existing and undiagnosed.
- [X] T002 [P] Create the empty packages `tracer/src/tracer/team/__init__.py` and
  `tracer/tests/team/__init__.py`, and the folder `tracer/prompts/team/`

---

## Phase 2: Foundational (contract 1.1.0)

**Purpose**: The one contract change that the screen and both backends depend on. Schemas,
README, generated code of all three sides and the contract tests change in one change.

**⚠️ CRITICAL**: No user story can start before this phase is complete

- [X] T003 Extend `standin/tests/contract/test_contract_files.py` to expect version 1.1.0,
  the fields, refusal kind and four events of WC, and every line of every file in
  `contracts/workspace/v1/examples/` valid against the event schema; see it fail
- [X] T004 Write the additions of WC into `contracts/workspace/v1/schemas/api.schema.json`
  (`offers_segmentation`, `segment`, `changeable_geometry`, `screen_too_old`),
  `contracts/workspace/v1/schemas/events.schema.json` (`state` on placed events;
  `items_changed`, `items_removed`, `wall_opened`, `items_accepted`),
  `contracts/workspace/v1/openapi.json` and `contracts/workspace/v1/README.md` (version
  1.1.0, CR-011 to CR-016, the versioning paragraph)
- [X] T005 Regenerate `standin/src/standin/contract/models.py`,
  `tracer/src/tracer/contract/models.py` and `frontend/src/contract/generated/` (`npm run
  contract`), and change only what is needed for all three suites to pass with both
  backends reporting 1.1.0: the tracer sends nothing new and reports `offers_segmentation:
  false`; the stand-in still plays its six scenarios as before

**Checkpoint**: Contract 1.1.0 is in place; every suite is green

---

## Phase 3: User Story 1 - See geometry that can still change (Priority: P1) 🎯 MVP

**Goal**: The screen draws provisional items, applies changes, removals, opened walls and
acceptances as they arrive, and says each in the feed. Tested offline against the stand-in.

**Independent Test**: With the stand-in in its `changes` scenario, start a trace and check,
event by event, that the map, the counts and the feed follow (quickstart.md section 2).

### The stand-in

- [X] T006 [P] [US1] The scripted events of DM §9 (a placed item's optional `state`;
  `items_changed.items`, `.by`, `.reason`; `items_removed.ids`, `.by`, `.reason`;
  `wall_opened.wall_id`, `.pieces`, `.portal`, `.by`, `.reason`; `items_accepted.ids`) and
  the faults that refuse a scenario file (an item not on the scripted map at that point, a
  reused identifier) in
  `standin/src/standin/scenarios.py`, test-first in `standin/tests/unit/test_scenarios.py`
- [X] T007 [US1] The player keeps the scripted map and takes the ending's counts from it
  (WC CR-012) in `standin/src/standin/player.py`, test-first in
  `standin/tests/unit/test_player.py`; add to `standin/tests/unit/test_all_scenarios.py`
  that each of the six old scenarios plays the same events as before
- [X] T008 [US1] `offers_segmentation: true`, the start's `segment` and
  `changeable_geometry` accepted, and `screen_too_old` (409) for a scenario that changes,
  removes or opens without `changeable_geometry` (WC CR-014) in
  `standin/src/standin/app.py` and `standin/src/standin/problems.py`, test-first in
  `standin/tests/unit/test_app.py`
- [X] T009 [US1] Write `standin/scenarios/changes.json` as DM §9 describes it, and record
  `contracts/workspace/v1/examples/changes.jsonl` from it; T003's test covers its lines
- [X] T010 [US1] The shared contract suite for 1.1.0 in `standin/tests/contract/`:
  `conftest.py` sends `changeable_geometry: true` in every start; `test_traces.py` and
  `test_scenarios.py` gain the four checks of WC "Contract tests" (CR-011 to CR-014)

### The screen

- [X] T011 [P] [US1] The trace machine of DM §8 (`Item.state`, lists that can be replaced
  and filtered, `feed` entry kind `change` with `change.what`, `.by`, `.reason` and
  `.count`, `ignoredIds`) in
  `frontend/src/trace/machine.ts`, test-first in `frontend/src/trace/machine.test.ts`: each
  of the four events, an absent `state` read as accepted, an unknown identifier ending the
  trace as a lost stream does (WC CR-015), an ignored identifier passed over, one copy of
  each list per batch
- [X] T012 [P] [US1] The provisional marks (a broken line; a hollow marker for a light
  source) and one legend row in `frontend/src/design/components/Legend/marks.tsx` and
  `Legend.tsx`, and the `change` variant of
  `frontend/src/design/components/FeedLine/FeedLine.tsx`, each test-first in its
  `*.test.tsx`, and both shown in `frontend/src/design/gallery/Gallery.tsx`; the difference
  must not rely on colour alone: one assertion in `Legend.test.tsx` that the provisional
  mark of each kind differs from the accepted one in its dash or its shape, not in a colour
  (spec SC-002)
- [X] T013 [US1] `frontend/src/screen/map/GeometryLayer.tsx` keys items by identifier and
  passes `state` to the marks, test-first in `GeometryLayer.test.tsx`; an item that only
  changes state or position is not remounted
- [X] T014 [US1] The `change` line in `frontend/src/screen/Feed.tsx`, shown whatever the
  tool-call checkbox, with its text composed in `frontend/src/workspace/messages.ts` from
  `by`, what happened, the count and the reason; test-first in `Feed.test.tsx` and
  `messages.test.ts`
- [X] T015 [US1] The controller always sends `changeable_geometry: true` and shows the
  message of `screen_too_old` in `frontend/src/contract/client.ts`,
  `frontend/src/workspace/controller.ts` and `frontend/src/workspace/state.ts`, test-first
  in `client.test.ts` and `controller.trace.test.ts`; counts while running stay the lengths
  of the lists (spec FR-035)
- [X] T018 [US1] Run `npm run check` and `npm test` in `frontend/`, and fix what fails

**Checkpoint**: The unit suites are green, and the owner walks quickstart.md section 2 by
hand with the `changes` scenario.

---

## Phase 4: User Story 2 - A team traces the whole map (Priority: P1)

**Goal**: A trace started from the screen is traced by the orchestrator, the three placing
roles and the reviewer, on the whole map as one tile.

**Independent Test**: With hand-written turns for each role on a sample map, the
conversations run in order, each is handed what TA says, items go from provisional to
accepted, and the trace completes with a valid export.

### The single agent's guard, and the settings

- [X] T019 [US2] Move the model call and the toolbox action out of
  `tracer/src/tracer/agent/graph.py` into `tracer/src/tracer/agent/step.py` (R6), as a
  change of its own: `tracer/tests/agent/` passes before and after with no test or
  recording edited
- [X] T019b [US2] Widen the shared step of T019 so that the team can use it, as a change of
  its own: an optional actor on kept model and toolbox calls; the cap, the model and the
  adapter taken from the parts; the identifier-in-use check through an interface that
  `CommittedItems` and `MapItems` both satisfy; the feed line through a sink on the parts
  that can add a prefix or send nothing; the check of an answer in
  `tracer/src/tracer/agent/answer.py` and the corrections in `step.py`. Tests in
  `tracer/tests/unit/test_step.py`; `tracer/tests/agent/` passes with no test or recording
  edited
- [X] T020 [US2] The settings of DM §1 (`[tracer].agent`, `[tracer].max_feed_lines`,
  `[tracer.team]`, `[tracer.team.unsegmented]`, `[tracer.team.segmented]`,
  `[tracer.team.phases]`, `[tracer.team.roles.<agent>]`), among them by name DM §1
  `[tracer.team.unsegmented].budget_cap` and `.max_trace_seconds`,
  `[tracer.team.segmented].budget_cap` and `.max_trace_seconds`,
  `[tracer.team.roles.<agent>].name`, `.prompt` and `.tools`, and the orchestrator's
  `prompt_brief`, `prompt_final_check`, `tools_brief`, `tools_final_check` and
  `prompt_again`; each check of DM §1 "Checks at start" and each value of DM §1 "Fixed on purpose", in `tracer/src/tracer/config.py`,
  `tracer/src/tracer/fixed.py` and `config/lightmaps.toml`; test-first in
  `tracer/tests/unit/test_config.py` and `test_fixed_values.py`, one failing start per
  check, each naming the setting. Ship `agent = "single"` until T033

### Pure parts, each test-first

- [X] T021 [P] [US2] `MapItems` in `tracer/src/tracer/trace/items.py`: the fields of DM §3
  (`Item.id`, `Item.kind`, `Item.a`, `Item.b`, `Item.position`, `Item.state`, `Item.tile`,
  `Item.placed_by`, `Item.history`), its
  states and its five operations, each whole or not at all, one event and one history entry
  each, the most items counted on the map; tests in `tracer/tests/unit/test_items.py`
- [X] T022 [P] [US2] The table of spec FR-026 and TA "Who may touch what" as a pure function
  in `tracer/src/tracer/team/permissions.py`, one test per cell and per refusal in
  `tracer/tests/unit/test_permissions.py`, the first-turn and send-back cases of
  clarification 5 among them
- [X] T023 [P] [US2] The checks of TA "Checks" (identifiers, the reserved `c` + digits,
  points outside the image or the tile, equal ends) in `tracer/src/tracer/team/checks.py`,
  tests in `tracer/tests/unit/test_team_checks.py`
- [X] T024 [P] [US2] Opening a wall (R10) in `tracer/src/tracer/team/opening.py`, using
  DM §1 `[tracer.team].opening_tolerance_cells` and the piece names of DM §1 "Fixed on
  purpose"; hand-calculated cases in `tracer/tests/unit/test_opening.py`: an opening in the
  middle, at one end, over the whole wall, on a diagonal, each refusal; pieces and portal
  meet exactly (spec SC-005)
- [X] T025 [P] [US2] The actor of DM §7 (`Actor.agent`, `Actor.part`, `Actor.tile`,
  `Actor.round`), its `by` text and the phase texts of DM §1 `[tracer.team.phases]` in
  `tracer/src/tracer/team/actor.py`, tests in `tracer/tests/unit/test_actor.py`
- [X] T026 [P] [US2] The feed budget of DM §6 (`FeedBudget.parts`, `.current`, `.left`, `.left_out`,
  `.left_out_total`) by the rules of R12, with DM §1 `[tracer].max_feed_lines`,
  `[tracer.team].feed_share_brief` and `feed_share_final_check`, in
  `tracer/src/tracer/team/feed.py`; tests in `tracer/tests/unit/test_feed_budget.py`: lines
  for changes, removals and failures are never left out, and one line says how many others
  were (spec FR-047)
- [X] T027 [P] [US2] `numbered_picture` (R8) in `tracer/src/tracer/maps/images.py`, tests in
  `tracer/tests/unit/test_numbered_picture.py`; `numbered_view` unchanged
- [X] T028 [P] [US2] The four new events and `state` on placed events in
  `tracer/src/tracer/trace/events.py`, tests in `tracer/tests/unit/test_events.py`; each
  validates against the 1.1.0 schema
- [X] T029 [US2] The team's action shapes per agent (TA "The backend's own actions" and
  "Toolbox actions", with `include_placed`) in `tracer/src/tracer/team/actions.py`, tests
  in `tracer/tests/unit/test_team_actions.py`: an action or tool outside an agent's subset
  is refused, a missing `reason` is refused, `reason` cut to DM §1
  `[tracer.team].max_reason_chars`, the brief held to DM §1 `[tracer.team].max_brief_chars`

### The two graphs, from scripted turns

- [X] T030 [US2] Scripts keyed by conversation in `tracer/tests/replay/scripted.py` and
  `kit.py` (R15); then the conversation state of DM §5 (`Conversation.step_count`,
  `.corrections_used`, `.conversation`, `.pending`, `.ended`, `.told_unconnected` and its
  outcomes) in
  `tracer/src/tracer/team/state.py` and the conversation graph in
  `tracer/src/tracer/team/conversation.py`, on the shared step of T019. Every model call
  and toolbox call a conversation makes is kept in `tracer/src/tracer/trace/calls.py` with
  its actor (the role, and the tile when the map has more than one), which is what T050
  writes to the record. Tests in `tracer/tests/team/test_conversation.py`: the actor on
  every kept call, every ending, steps running out at DM §1
  `[tracer.team].steps_per_conversation`, unusable output, an action handler calling
  `MapItems` only after checks and permission
- [X] T031 [US2] The hand-overs of TA "What each conversation is handed at its start" in
  `tracer/src/tracer/team/handover.py`: toolbox calls made by the backend, kept with
  `handed_over: true` in `tracer/src/tracer/trace/calls.py`, no feed line, no item created;
  candidates labelled `c1`.. (R9) up to DM §1 `[tracer.team].max_candidates_handed_over`;
  tests in `tracer/tests/team/test_handover.py`, one per row of the table
- [X] T032 [US2] The team graph's state of DM §4 (`TeamState.tile_index`, `.round`,
  `.to_work`, `.fixes`, `.brief`, `.final_check_done`) in
  `tracer/src/tracer/team/state.py` and the graph in `tracer/src/tracer/team/graph.py`;
  tests in `tracer/tests/team/test_team_unsegmented.py`: the order of conversations, a
  send-back and DM §1 `[tracer.team].review_rounds` (the last round cannot send back), the
  final check held to DM §1 `[tracer.team].final_check_steps` and ending the trace as
  failed when they run out,
  `accept_tile` and `end_check` accepting, phases sent again when the role changes (R3),
  every line through the feed budget with the actor's prefix
- [X] T033 [US2] `tracer/src/tracer/trace/run.py` builds the team or the single agent from
  DM §1 `[tracer].agent`, with the limits of DM §1 `[tracer.team.unsegmented]`;
  `tracer/src/tracer/api/routes.py` and `problems.py` report `offers_segmentation` and
  refuse with `screen_too_old` before the trace exists (spec FR-057), and refuse a start as
  "provider key missing" when the provider of any model that any role will use has no key,
  the message naming the role and the provider and never a key (spec FR-043); this covers a
  role given its own model in the configuration, which the screen cannot show. Tests in
  `tracer/tests/api/test_team_start.py`, among them a reviewer on a provider without a key
  while the user's model has one. Set `agent = "team"` in `config/lightmaps.toml`
- [X] T034 [P] [US2] A test in `tracer/tests/unit/test_one_door.py` that only the handlers
  of `tracer/src/tracer/team/actions.py` and `conversation.py` call the five operations of
  `MapItems`, and that no code passes placed items to a toolbox tool and writes the result
  back (spec FR-041)
- [X] T035 [US2] The seven prompts in `tracer/prompts/team/` (`brief.md`, `walls.md`,
  `portals.md`, `lights.md`, `reviewer.md`, `final_check.md`, `again.md`), each naming its
  tools and when to use each (spec FR-039) and `walls.md` carrying the rules of spec
  FR-040; a test in `tracer/tests/team/test_prompts.py` that each prompt names exactly the
  tools of its role's configured subset
- [X] T036 [US2] Run the shared contract suite against the team from scripted turns in
  `tracer/tests/contract/test_workspace_contract.py` (WC CR-011 to CR-014), and the whole
  tracer suite; fix what fails
- [X] T037 [US2] **Real provider, costs money, needs a key.** Trace the tavern and the
  castle unsegmented with one model through the screen (quickstart.md section 4), tune the
  prompts and `steps_per_conversation`, and note each change with the trace that caused it
  in `docs/results/orchestrated-trace/README.md`
- [X] T037a [US2] What an ending skipped, measured (spec FR-019a), in
  `tracer/src/tracer/team/looked.py`, pure and test-first in
  `tracer/tests/unit/test_looked.py`: the pixels per cell of a picture as a model receives
  it; the cells a wall, a portal or a light source holds or touches; the cells not shown
  closely, as a short list of areas; the ends of walls that nearly meet another wall. With
  the settings `close_look_px_per_cell` and `near_miss_cells` of `[tracer.team]`, required,
  in `tracer/src/tracer/config.py` and `config/lightmaps.toml`
- [X] T037b [US2] The first ending answered with what was skipped (spec FR-019a; the
  team's actions contract, "An ending that skipped something") in
  `tracer/src/tracer/team/conversation.py`, with what each conversation was shown kept
  from `handover.py` and from its own toolbox pictures; one feed line that may be left
  out; `pushed_back` on the record's `conversation` line; one sentence in each prompt
  that can get the answer. From scripted turns in `tracer/tests/team/test_push_back.py`:
  skipped and answered once, nothing skipped, the second ending accepted, a tile shown
  closely never answered for looking, the step limit still ending the conversation. Built
  so that T042 only adds the unconnected ends of earlier tiles to the walls role's answer

**Checkpoint, with the project owner**: the prompts and the step limit are set from the
real traces of T037 before segmentation starts.

---

## Phase 5: User Story 3 - Have the map cut into tiles (Priority: P2)

**Goal**: With the switch on, code cuts the map into overlapping tiles and the team works on
each in turn, connecting walls across seams.

**Independent Test**: The cutting rule alone against hand-calculated cases; then a segmented
trace from hand-written turns whose phases, hand-overs and seam follow the spec.

- [X] T038 [P] [US3] The cutting rule of R11 in `tracer/src/tracer/team/tiles.py`, giving
  the fields of DM §2 (`Tile.number`, `Tile.x`, `Tile.y`, `Tile.width`, `Tile.height`,
  `Tile.scale`) from DM §1 `[tracer.team.segmented].tile_size_cells` and
  `tile_overlap_cells`; hand-calculated cases in `tracer/tests/unit/test_tiles.py`: 25, 40
  and 60 columns, a map no larger than one tile, a map one cell larger, the order row by
  row (spec SC-006)
- [X] T039 [P] [US3] The `segmentMap` preference of DM §8 in
  `frontend/src/preferences/preferences.ts`, test-first in `preferences.test.ts`: absent
  reads as off, an unreadable value reads as off
- [X] T040 [US3] The switch "Segment the map" at the top of
  `frontend/src/screen/steps/ModelStep.tsx` with its one line of help: the design system's
  `Switch`, shown only when `offers_segmentation` is true, disabled while a trace runs; the
  controller sends `segment` (`frontend/src/contract/client.ts`,
  `frontend/src/workspace/controller.ts`, `state.ts`, `messages.ts`); test-first in
  `ModelStep.test.tsx` and `controller.preferences.test.ts`
- [X] T042 [US3] A tile's hand-overs in `tracer/src/tracer/team/handover.py`: one
  `crop_region` at the tile's scale then `numbered_picture`, the placed walls of earlier
  tiles drawn in and listed with exact ends, positions always in cells of the whole map;
  and the walls role's first `done` answered with the unconnected ends (TA "`done`, for
  the walls role") in `tracer/src/tracer/team/conversation.py`; tests in
  `tracer/tests/team/test_seam.py`
- [X] T043 [US3] Many tiles in `tracer/src/tracer/team/graph.py` and
  `tracer/src/tracer/trace/run.py`: tiles in order, a phase per tile and role with its
  position, the tile in `by` and in the feed prefix, placing outside the tile refused, a
  per-tile feed allowance, the limits of DM §1 `[tracer.team.segmented]` when there is more
  than one tile and the unsegmented ones for a one-tile trace with the switch on; tests in
  `tracer/tests/team/test_team_segmented.py`. One of these traces, with no trace added, uses
  up a tile's allowance and asserts together the feed lines sent, the count of lines left
  out as the feed states it, and that the record holds every line (spec SC-010)
- [X] T044 [US3] **Real provider, costs money, needs a key.** Trace the tavern and the
  castle segmented (quickstart.md section 5), look at the seams, and set tile size, overlap
  and the segmented limits in `config/lightmaps.toml`, noting each change in
  `docs/results/orchestrated-trace/README.md`

**Checkpoint, with the project owner**: tile size, overlap and the segmented limits are set
from the real traces of T044.

---

## Phase 6: User Story 4 - Stop or fail without losing what is on the map (Priority: P2)

**Goal**: A tile fails alone; every ending keeps what is on the map; the export says
honestly whether it is complete.

**Independent Test**: From hand-written turns, traces cancelled during each role, stopped by
each limit and with a failing role keep every item and end as the spec says.

- [X] T045 [US4] A failed conversation in `tracer/src/tracer/team/graph.py`: DM §2
  `Tile.outcome`, `Tile.failed_by` and `Tile.rounds` set, the remaining roles and the
  reviewer still work (spec FR-052), the failed tile named in a `reasoning` line written
  from fixed sentences in `tracer/src/tracer/trace/reasons.py`, a failed brief or final
  check ending the trace as failed (spec FR-053); tests in
  `tracer/tests/team/test_failures.py`: a role out of steps, unusable output, a failed
  reviewer leaving items provisional, every tile failed, and the trace of spec SC-008: four
  tiles, the second fails, the third and fourth are worked on, every earlier item is still
  on the map and the feed names the second tile
- [X] T046 [US4] `tracer/tests/api/test_team_stopping.py`: cancel during each of the five
  agents within 2 seconds (spec SC-009), the cap, the time limit, a dropped stream and an
  unreachable toolbox in the middle of a tile, a provider failure; nothing on the map is
  lost and the reason kinds stay the four of 1.0.0; fix what fails in
  `tracer/src/tracer/trace/run.py`. One run for each of the five agents stands for the "20
  runs out of 20" of spec SC-009: the turns are scripted, the clock is the test's own and
  the cancel arrives at a fixed point inside the model call, so nothing varies between runs
- [X] T047 [US4] Export completeness of DM §11 in `tracer/src/tracer/export.py` and
  `tracer/src/tracer/api/routes.py`: both states exported, `partial` after a completed
  trace with a failed tile (WC CR-016), `nothing_to_export` with an empty map; test-first
  in `tracer/tests/api/test_export.py`, which holds spec SC-003 for each ending: the
  exported items equal the items on the map in number, identifiers and coordinates

**Checkpoint**: quickstart.md section 6 holds from scripted turns

---

## Phase 7: User Story 5 - Compare ways of tracing and see what each role did (Priority: P2)

**Goal**: The same map can be traced by the single agent, by the team with or without
candidate lines, and with a model per role; the record says what each role did.

**Independent Test**: Start the backend with each setting in turn and check, from scripted
turns, who traced and what the record holds.

- [X] T048 [P] [US5] `tracer/tests/api/test_single_selected.py`: with `agent = "single"`
  the trace is Feature 3's, `offers_segmentation` is false, a start without
  `changeable_geometry` is served, and nothing new is on the stream; fix what fails in
  `tracer/src/tracer/trace/run.py` and `tracer/src/tracer/api/routes.py`
- [X] T049 [P] [US5] A model per role (R13, DM §1 `[tracer.team.roles.<agent>].model`) and
  candidates off (DM §1 `[tracer.team].hand_over_candidates`) in
  `tracer/src/tracer/team/conversation.py` and `handover.py`; tests in
  `tracer/tests/team/test_roles_and_candidates.py`: a role on another provider's adapter,
  cost metered at that model's prices, the walls role handed no candidates
- [X] T050 [US5] The record 1.1.0 of DM §10 (lines `trace`, `brief`, `conversation`,
  `item`, `tile`, the actor on `model_call` and `toolbox_call`, `summary`) in
  `tracer/src/tracer/trace/record.py`, with
  `specs/003-single-pass-trace/contracts/trace-record.schema.json` extended in place;
  test-first in `tracer/tests/contract/test_team_record.py`: a completed trace, a trace
  with a failed tile and a cancelled trace validate, the counts per agent, tile and tool
  add up (spec SC-013), every item's history starts with a placement by a model and every
  change and removal has a role and a reason (spec SC-004), and no key, image data or provider's text is in any line
- [X] T051 [P] [US5] `README.md`: the switch, the three settings for comparing
  (quickstart.md section 7), and that a role's model of another provider sends the map to
  that provider

**Checkpoint**: quickstart.md sections 3 and 7 hold

---

## Phase 8: User Story 6 - Results that show what the team and the tiles change (Priority: P3)

**Goal**: The traces made during the feature, with their numbers, and one segmented trace of
the castle by each provider's strongest model, to show that the team works with all three.
Reduced by the owner on 2026-12-14: the comparison of ways of tracing (single agent against
team, unsegmented against segmented, with and without candidate lines, a map wider than 40
columns) is deferred to the evaluation feature, which scores traces against reference maps.

**Independent Test**: The results folder lists each trace made during the feature and the
three provider traces, each with its counts, time, cost and toolbox calls from its record.

- [X] T052 [US6] In `docs/results/orchestrated-trace/README.md`: the list of the traces made
  during the feature (Sonnet on the tavern, the castle and the mine) and of the three
  provider traces of T053, with counts, time, cost and toolbox calls per role read from
  their records, and where each picture and record goes, beside
  `docs/results/single-pass-baseline/`
- [X] T053 [US6] **Real providers, costs money, needs all three keys; started by the owner
  in the screen.** The castle traced segmented by the team, once with each provider's
  strongest model (Opus, Sol, Neon), to show that the team works with all three providers;
  pictures and records in `docs/results/orchestrated-trace/`
- [ ] T054 **Deferred, not dropped** (the project owner, 2026-12-14): not done in this
  feature; moved to the evaluation feature, which scores traces against reference maps. [US6]
  One map wider than 40 columns traced unsegmented and segmented, and the castle traced with
  and without candidate lines, with the rest of the comparison matrix (the castle and the
  tavern traced by the single agent, the team unsegmented and the team segmented, with the
  strongest model of each provider)
- [X] T055 [US6] In `docs/results/orchestrated-trace/README.md`: the state of each open
  question of spec.md (OQ-2 to OQ-5, OQ-7) after the traces of T052 and T053. The verdicts on
  the round tower, the small detached building and the fenced area (spec SC-017) and the
  check of `join_endpoints` per tile and model (spec SC-018) are deferred with T054

---

## Phase 9: Polish & Cross-Cutting Concerns

- [X] T056 [P] `docs/design-system.md`: the provisional marks, the `change` feed line and
  the switch's place in the Model step
- [X] T016 [US1] `frontend/e2e/scenarios/changes.spec.ts`, tagged `@scenario:changes`: the
  walk of quickstart.md section 2, the counts equal to the map at every step, the feed
  lines for the two changes, two removals and the opened wall, no accessibility finding. One run stands for the "20 runs out of 20" of
  spec SC-001: the scenario is a fixed file played in a fixed order and the machine is a
  pure function of the events, so a second run can only repeat the first
- [X] T017 [US1] Raise `frontend/e2e/fixtures/long-feed.mjs` to 2,000 feed lines with
  changes and removals among them, and hold spec SC-019 in
  `frontend/e2e/stories/performance.spec.ts`; this is the one measurement of the feed
  (spec FR-065)

  **Measured (2026-12-14)**, in the first end-to-end run of the feature, 1280 px, dark
  theme, 2,000 items and 2,000 feed lines (25 changes and 25 removals among them), medians
  of five runs: geometry hidden 24.9 ms and shown 65.8 ms, a typed column value followed in
  27.2 ms (limit 200 ms each); longest frame of the feed's scroll 66.7 ms (limit 100 ms).
  SC-019 holds.
- [X] ~~T041 [US3] The switch end to end in
  `frontend/e2e/stories/us6-model-preferences.spec.ts` (off at first, remembered over a
  reload, unavailable while tracing) and by keyboard in `us8-keyboard.spec.ts`~~
  **Dropped by the owner (2026-12-14):** the switch is the standard `Switch` component,
  held by its unit tests and those of the Model step and the preferences, and it was used
  by hand in every segmented trace of the feature.
- [X] T057 `ruff`, `pyright` strict, `tsc`, `oxlint`, the three suites and `npm run e2e` in
  every project, all green; `tracer/tests/agent/` and the six old stand-in scenarios
  unchanged since T001
- [ ] T058 Walk quickstart.md sections 1 to 7 by hand at 1280 px and correct
  `specs/004-orchestrated-trace/quickstart.md` where it no longer matches
- [X] T059 Record in `specs/004-orchestrated-trace/spec.md` what the results decided and
  what is left for a later feature, and mark the tasks done here

---

## Dependencies & Execution Order

### Phases

- **Setup (1)**, then **Foundational (2)**: block everything
- **US1 (3)**: after Phase 2. Offline; the MVP
- **US2 (4)**: after Phase 2. Independent of US1 in code; needs US1 to be watched in the
  screen, and for T037
- **US3 (5)**: T038 to T040 need only Phase 2 and US1 (plan.md does the switch with US1);
  T042 to T044 need US2 and its checkpoint
- **US4 (6)**: after US3, since it stops and fails traces of many tiles
- **US5 (7)**: after US2; T050 after US4 (the record of a failed tile)
- **US6 (8)**: after everything else, and after both checkpoints
- **Polish (9)**: T056 after US3; T016, T017 and T041 (the end-to-end tests, run when the
  screen work is complete and again in T057) after their phases and before T057; the rest last

### Within a phase

- T003 → T004 → T005
- Stand-in: T006 → T007 → T008 → T009 → T010. Screen: T011, T012 → T013, T014 → T015 →
  T018
- T019 and T020 first in US2; T021 to T028 in parallel; T029 after T022, T023; T030 after
  T019, T021, T029; T031 after T027, T030; T032 after T025, T026, T030, T031; T033 after
  T032; T035 before T036; T037 last
- T042 after T038; T043 after T042; T044 after T040, T043
- T045 → T046; T047 after T045

### Not tested, by the project owner's decision

Two edge cases of spec.md have no test of their own and none is to be added:

- the most items on the map reached during a trace of the team (the count itself is tested
  in T021);
- the remembered switch kept while the single agent is selected and the switch is not
  shown.

### Parallel opportunities

- The stand-in tasks (T006 to T010) beside the screen tasks (T011 to T015): two projects
- T021 to T028: eight pure modules, eight files
- T038, T039 beside each other and beside any US2 task
- T048, T049, T051 beside each other

## Parallel Example: User Story 2

```text
After T019 and T020, together:
  T021 MapItems            tracer/src/tracer/trace/items.py
  T022 permissions         tracer/src/tracer/team/permissions.py
  T023 checks              tracer/src/tracer/team/checks.py
  T024 opening a wall      tracer/src/tracer/team/opening.py
  T025 actor and phases    tracer/src/tracer/team/actor.py
  T026 feed budget         tracer/src/tracer/team/feed.py
  T027 numbered_picture    tracer/src/tracer/maps/images.py
  T028 events              tracer/src/tracer/trace/events.py
```

## Implementation Strategy

- **MVP**: Phases 1 to 3. The screen shows geometry that changes, against the stand-in,
  with no key and no cost. It can be shown and judged on its own.
- **Then** US2 to its checkpoint: the first paid traces, two maps, one model. The prompts
  and the step limit are settled before any tile is cut.
- **Then** US3 to its checkpoint, US4, US5.
- **Last** US6, on the owner's request: three segmented traces of the castle, one per
  provider, after both checkpoints. The full matrix is the evaluation feature's.
- Commit after each task or small group of tasks, when the owner asks for commits.
