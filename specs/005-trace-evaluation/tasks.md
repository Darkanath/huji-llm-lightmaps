---

description: "Task list for feature 005, the trace evaluation"
---

# Tasks: Trace Evaluation

**Input**: Design documents from `/specs/005-trace-evaluation/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: Requested (spec FR-040, FR-041). All code here is deterministic and is written
test-first: the test exists and fails before the code, error branches included. A task that
names a test file and a source file means the test first. Tests are proportionate: one
test per behaviour at the cheapest level that shows it (plan.md, "Testing"). There is no
end-to-end test.

**Organization**: By user story, in the order of work of plan.md. The task list is coarse
on purpose: a task names its files and the documents that define it, not every case.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: The user story of spec.md the task serves
- Paths are from the repository root
- "DM" is `specs/005-trace-evaluation/data-model.md`. "DM 1, `blocked_share`" cites the
  row or field of that name in that section, by the name the section itself uses; its
  definition there (range, null rule, allowed values) is the rule to implement. Where a
  section has several tables, the table is named
- "CMD" is `specs/005-trace-evaluation/contracts/command.md`; "DF" is
  `contracts/data-file.md`; "SL" is `contracts/stage-list.md`; "R3" is section R3 of
  `specs/005-trace-evaluation/research.md`

## Rules for every task

- Nothing in `toolbox/`, `tracer/`, `standin/`, `frontend/` or `contracts/` is changed
  (spec FR-039). Their files are read by tests only where a task says so.
- No code of another project is imported. The evaluation reads files.
- No model, network, key or running service; no trace is started (spec FR-025, FR-038).
- No setting has a value in code (spec FR-022, FR-023). A number that tunes a result is a
  setting of DM 1.
- Nothing under `docs/results/evaluation/` is ever overwritten by the command (spec
  FR-028). Try-out runs made while working are deleted by hand, never committed.
- The records under `evaluation/traces/` and the references under `evaluation/references/`
  are copies, never edited.
- Rounding happens in the report and the printed lines only (DM 10).
- `npm run e2e` is not run in this feature.
- After the branch's first commit (T001), commits are made at three points only, each a
  task of its own: after setup (T006), before the records are staged (T026), and after the
  first report (T030). The closing's commit is the owner's to ask for.

---

## Phase 1: Setup

**Purpose**: The project, its container and its settings

- [X] T001 Create the branch `005-trace-evaluation` from `main` and commit the spec
  folder `specs/005-trace-evaluation/` on it (spec, plan, research, data model, contracts,
  quickstart, tasks); all later work of the feature is on this branch
- [X] T002 Create the project `evaluation/`: `pyproject.toml` (Python 3.12; pydantic
  2.14.4, pillow 13.0.0; dev: pytest, ruff, pyright, jsonschema at the versions of
  `tracer/pyproject.toml`; script `evaluate = "evaluation.cli:main"`; ruff, pyright strict
  and pytest configured as the tracer's, with the marker `first_report` left out of the
  default run), `uv.lock`, `src/evaluation/__init__.py`, the `tests/` folders of plan.md
  "Project Structure", and `README.md` with the commands of quickstart.md section 1
- [X] T003 [P] Write `evaluation/Dockerfile` after `toolbox/Dockerfile` (no `/data`, no
  port, entrypoint `evaluate`) and `evaluation/.dockerignore` (keeps `references/`,
  `traces/`, `tests/` out of the image); add the service of plan.md "The container" to
  `compose.yaml` exactly as given there: the five mounts (`docs/results` read and written; `config`,
  `evaluation`, `out` and `data/records` read only), never the
  repository's root, and the comment that says why the user is set with the toolbox's
  `TOOLBOX_UID` and `TOOLBOX_GID`. Guard test `evaluation/tests/guard/test_compose_mounts.py`:
  the service of the committed `compose.yaml` has exactly those mounts, read only where
  the plan says so, no `env_file` and `network_mode: none`. Check `docker compose build evaluation`, that `docker compose up`
  still starts the same services as before, and that `.env` is not at `/repo/.env` in the
  container
- [X] T004 [P] Add `[evaluation]`, `[evaluation.maps.castle|mine|tavern]` and
  `[evaluation.picture]` with its five look tables to `config/lightmaps.toml`, at the
  starting values of DM 1 (among them, in the picture table, `format` "webp", `quality`
  80 and `cell_px` 40), each setting with a comment in the file's own style
- [X] T005 [P] Copy the three references unchanged into `evaluation/references/` as
  `castle.dd2vtt`, `mine.dd2vtt`, `tavern.dd2vtt` (from `castle_map`, `mine_map`,
  `tavern_map_grid` of `toolbox/samples/maps/`), with a guard test in
  `evaluation/tests/guard/test_references_unchanged.py` that each equals its source byte
  for byte

- [X] T006 Commit the setup on `005-trace-evaluation`: the project, the container, the
  settings and the references (`evaluation/`, `compose.yaml`, `config/lightmaps.toml`)

---

## Phase 2: Foundational

**Purpose**: Settings and the readers every story needs

**⚠️ CRITICAL**: No user story work begins before this phase is complete

- [X] T007 Settings in `evaluation/tests/unit/test_config.py` then
  `evaluation/src/evaluation/config.py`: read the file named by `$LIGHTMAPS_CONFIG`, only
  `[evaluation]`; frozen typed result; refuse, naming file and setting, with every fault
  in one message. Ranges and types as DM 1, first table: `wall_distance_cells`, `portal_distance_cells`,
  `portal_length_tolerance`, `light_distance_cells`, `blocked_share`,
  `walls_off_step_cells`, `overlap_tolerance_cells`, `same_score_tolerance`,
  `references_dir`, `stages_file`, `results_dir`. DM 1, table of
  `[evaluation.maps.<map>]`: `reference`, `images`, `columns`, `rows`. DM 1, table of
  `[evaluation.picture]`: `format`, `quality`, `cell_px`, `map_dim`, `casing`, `found`,
  `missed`, `right`, `invented` (each with `color`, `width_px`, `dash_px`, `gap_px`),
  `blocked` (`color`, `size_px`), `portal_width_factor`, `light_radius_px`. One test per kind of fault
  (missing, unknown, wrong type, out of range, variable not set). A test that the
  committed `config/lightmaps.toml` loads
- [X] T008 [P] Points and pieces in `evaluation/tests/unit/test_geometry.py` then
  `evaluation/src/evaluation/geometry.py`: length, distance from a point to a piece,
  distance between two pieces, projection onto a line, and the interval of piece R within
  d of piece T (R3), in each arrangement of plan.md "Testing" (parallel, crossing, end on,
  apart, a piece of no length, exactly at d)
- [X] T009 [P] The Universal VTT reader in `evaluation/tests/unit/test_uvtt.py` then
  `evaluation/src/evaluation/uvtt.py`: a reference as DM 2 (`map`, `file`, `sha256`, `grid`, `walls`, `portals`, `lights`,
  `image`, `counts`) with each refusal of DM 2 "Refused" and R10; an export as the
  export's column of DM 3 (`export_file`, `map`, `grid` with its origin, `walls`,
  `portals`, `lights`, and `grid_unconfirmed` from `lightmap_tracer.grid.confirmed`). Then
  `evaluation/tests/references/test_counts.py`: the three committed references give the
  counts of spec SC-006 and the lengths and no-length pieces of research.md "What was read"
- [X] T010 [P] The record reader in `evaluation/tests/unit/test_record.py` then
  `evaluation/src/evaluation/record.py`: the `trace` and `summary` lines only, giving the
  record's column of DM 3 (`trace_id`, `record_file`, `map`, `grid`, `walls`, `portals`,
  `lights`, `traced_by`, `segmented`, `tiles`, `models`, `ending` with its failed tiles,
  `started_at`, `elapsed_seconds`, `cost`; `grid_unconfirmed` not known from a record;
  `traced_by` and `segmented` left unsaid when the record has no `agent`, for DM 4 to
  fill); the not-scored
  reasons of DM 3 that a record alone can show (not scorable from the record, record
  version not known, cannot be read). Made-up records for a single-agent 1.0.0, a team
  1.0.0 without `agent`, a team 1.1.0 segmented with roles of two models, a cancelled
  record without summary, a summary without geometry
- [X] T011 Contract tests in `evaluation/tests/contract/test_consumed.py`: the made-up
  records of T010 validate line by line against
  `specs/003-single-pass-trace/contracts/trace-record.schema.json`, and the made-up
  exports of T009 against `toolbox/contracts/uvtt.schema.json`, both read from where they
  are committed (contracts/README.md "Consumed")

**Checkpoint**: `uv run pytest` green in `evaluation/`; the references' counts are shown

---

## Phase 3: User Story 1 - Score one trace against its reference (Priority: P1) 🎯 MVP

**Goal**: One trace, from its record or its export, scored against its map's reference and
printed

**Independent Test**: Each reference against itself and against an empty trace; the
hand-worked made-up maps (spec FR-040)

### Scoring (each task: tests first)

- [X] T012 [P] [US1] Walls in `evaluation/tests/unit/test_walls.py` then
  `evaluation/src/evaluation/walls.py`: non-overlapping pieces (R4, with
  `overlap_tolerance_cells`), found and right lengths by united intervals (R3), walls off
  by the midpoint rule (R5), and the found, missed, right and invented intervals kept for
  the picture. Result as DM 5, table "Walls": `reference_length`, `traced_length`, `found_length`,
  `right_length`, `found`, `right`, `off`, `pieces` (`combined` is T016's). A case for the
  known effect of the spec's edge case: traced wall within the distance of a jamb is right
- [X] T013 [P] [US1] The assignment in `evaluation/tests/unit/test_matching.py` then
  `evaluation/src/evaluation/matching.py` (R6): a table of costs with pairs that may not
  match; most matches before least total cost; costs compared as (distance, traced
  position); cases: nearest-first would lose a match, the tie, no pair allowed, more traced
  than reference and the reverse, empty sides
- [X] T014 [US1] Portals in `evaluation/tests/unit/test_portals.py` then
  `evaluation/src/evaluation/portals.py`: may-match and the pair's distance (R6), each
  condition on each side of its limit; the result as DM 5, table "Portals and light sources": `reference`,
  `traced`, `matched`, `found`, `right`, `missing[]`, `extra[]` (with the item's `id` where
  a record gives it); blocked over the missing portals (spec FR-017, R7) as DM 5,
  `blocked[]`, with the cases: a wall across (blocked), walls that stop at both
  jambs (not blocked), a wall meeting a jamb at a right angle (not blocked), a traced
  portal nearby (not blocked), covering just under and at `blocked_share`
- [X] T015 [P] [US1] Light sources in `evaluation/tests/unit/test_lights.py` then
  `evaluation/src/evaluation/lights.py`: may-match within `light_distance_cells` and the pair's
  distance (R6); the result as DM 5, table "Portals and light sources": `reference`,
  `traced`, `matched`, `found`, `right`, `missing[]`, `extra[]`, each with its position
- [X] T016 [US1] One score in `evaluation/tests/unit/test_score.py` then
  `evaluation/src/evaluation/score.py`: a reference, a trace's items and the settings in,
  a score out; no file read, nothing printed. DM 5, `combined`, for each of the three kinds, as
  "The combined figure" there defines it; every not-a-number case of DM 5 (`found`:
  nothing to find; `right`: nothing placed; `combined`: blank; table "Walls", `off`:
  blank); spec FR-021: no figure across kinds
- [X] T017 [US1] The hand-worked cases in `evaluation/tests/cases/test_cases.py`, as one
  table, each row a made-up map, a trace and the score worked out by hand with the working
  in a comment, compared to 1e-9 (spec SC-003): the list of plan.md "Testing", row
  "Hand-worked cases", which covers spec FR-040 and acceptance scenarios 1.2 to 1.5
- [X] T018 [US1] The references in `evaluation/tests/references/test_self_and_empty.py`:
  each committed reference against itself (spec SC-001) and against an empty trace (spec
  SC-002)

### The command for one trace

- [X] T019 [US1] Finding and joining in `evaluation/tests/unit/test_traces.py` then
  `evaluation/src/evaluation/traces.py`: what a file is (DM 3 "What a file is"); folders
  walked, names sorted; the map of a record and of an export (R8) and `no reference`; the
  grid check (R10) and `grid differs from the reference's`; "One trace, one row" of DM 3
  (duplicates by trace id, the export of a folder with one trace, an export alone);
  skipped files
- [X] T020 [US1] `evaluate score` printing in `evaluation/tests/cli/test_score_prints.py`
  then `evaluation/src/evaluation/cli.py` and `evaluation/src/evaluation/run.py`: steps 1,
  2, 4 and 5 of CMD "Order of work" (settings, references with their printed lines,
  traces, one printed line per trace with scores or reason), the exit statuses of CMD, and
  for a trace with record and export `export_agrees` within `same_score_tolerance`
  (acceptance scenario 1.6 on a made-up pair). Nothing is written yet: `--label` is
  required and checked as CMD says, and is not used for anything until Phase 4 (T025)

**Checkpoint**: `docker compose run --rm evaluation score evaluation/references/castle.dd2vtt --label x`
prints the castle as 100% on every kind. User Story 1 is shown

---

## Phase 4: User Story 2 - The report over every trace (Priority: P1)

**Goal**: A run over folders of traces adds a report, a data file and pictures to the
results folder; the first report over the 29 traces is committed

**Independent Test**: A folder of three made-up traces, one of a map with no reference and
one record with no final items; the report's rows, summary, statement and data file are
checked against the expected ones

### One run (each task: tests first)

- [X] T021 [P] [US2] The stage list in `evaluation/tests/unit/test_stages.py` then
  `evaluation/src/evaluation/stages.py`: the shape and each rule of SL; DM 4: `name`,
  `covers`, `traced_by`, `segmented` (on a stage, applying to each of its traces whose
  record does not say), `traces[]` (`id`, `name`, `uncertain`); DM 3, `stage`; a
  record on no list is "stage not given"; who traced where the record is silent (R9), the
  record's own fields winning; a missing file is an empty list, a faulty file a refusal
- [X] T022 [P] [US2] The data file in `evaluation/tests/unit/test_datafile.py` then
  `evaluation/src/evaluation/datafile.py`: the model of DF and DM 6 (`settings`,
  `picture_settings_sha256`, `references[]`, `rows[]`, `not_scored[]`, `skipped[]`,
  `counts` with `given` as DM 6 defines it), the order
  of rows, the null rules and the reasons of DF "Rules a reader may rely on"; writing as
  DF says (fixed key order, unrounded numbers, no date, label or folder) and reading back;
  `evaluation/contracts/data-file.schema.json` written from the model, with
  `evaluation/tests/contract/test_data_file.py` holding the two equal and validating a
  written file
- [X] T023 [P] [US2] Pictures in `evaluation/tests/unit/test_picture.py` then
  `evaluation/src/evaluation/picture.py`: the fingerprint and the name (R12, DM 7); the
  drawing order of plan.md "Pictures" with wall verdicts by length; the legend strip;
  every value from DM 1, table of `[evaluation.picture]`; written as DM 7 says, in the
  `format` and at the `quality` and `cell_px` of that table (WebP, lossy; a `.webp`
  name). Tests check the name, the pixel size, that the file is WebP, that an existing
  picture is not rewritten, that a changed setting gives another name, and the colour of
  a few known pixels for each look on a made-up map, taken from the drawn image before it
  is encoded, since the encoding is lossy. Guard test
  `evaluation/tests/guard/test_picture_tokens.py`: each colour of
  `[evaluation.picture]` equals its token in `frontend/src/design/tokens.css`
- [X] T024 [US2] The report in `evaluation/tests/unit/test_report.py` then
  `evaluation/src/evaluation/report.py`: the five parts of plan.md "The report" in order;
  the table's columns (spec FR-029); the summary of DM 8: the one table keyed by `map`,
  `stage`, `way` and `model`, and "Totals per map", one line for each way of tracing a
  map has; values that are not numbers left out of a mean with the count shown; rounding of DM 10; words for every null; links to pictures
  relative to the report
- [X] T025 [US2] The whole run in `evaluation/tests/cli/test_score_writes.py` then
  `evaluation/src/evaluation/run.py` and `cli.py`: steps 3, 6 and 7 of CMD; DM 6, `date`
  and `label` (in the two files' names only); DM 6, `counts`, each of its six numbers on
  the cases below; DM 7, the picture's name in each row; DM 6
  "Refusals before anything is written" (a name that exists, a bad label, no path, a path
  that does not exist) with nothing written; exclusive creation; `--date`. Cases: the
  three made-up traces of the Independent Test; a folder with a record and its export
  (one row); an unfinished trace with final items; an unconfirmed export; a file that is
  neither; the same run under two labels gives the same bytes (spec SC-007); the pictures
  folder reused by the second run

### The first report

- [X] T026 [US2] Commit the code and tests so far (`evaluation/src/`,
  `evaluation/tests/`, `evaluation/contracts/`), so that the records, when they are staged,
  are a commit of their own with nothing else in it
- [X] T027 [US2] Copy the 29 records unchanged into `evaluation/traces/`: 13 from
  `out/traces/01-…` to `13-…`, 11 from `data/records/`, and from the records volume
  `20261214T111813Z`, `20261214T112930Z`, `20261214T113250Z`, `20261214T113859Z`,
  `20261214T135435Z`, with a throwaway container that has the volume
  `llm-lightmaps_lightmap-records` mounted read-only and `evaluation/traces` mounted to
  copy into (this needs no running service; `docker compose cp tracer:/records/<file>
  evaluation/traces/` does the same when the tracer's container exists). Nothing is staged
  in this task: staging the records is T030's, after the two checks here.
  Write `evaluation/tests/guard/test_no_key.py` (R14) and run the `.env` search of
  quickstart.md section 6; both must find nothing before anything is staged
- [X] T028 [US2] Write `evaluation/traces/stages.toml` (SL "How it is written"): the five
  stages of the spec's Assumptions table, every one of the 29 trace ids listed once with
  its README name where it has one, `traced_by = "team"` and `segmented = false` on the
  stage of tavern-1 and castle-1, and the two open points of the spec (mine-seg-1; the
  traces of 09:00 to 11:29) settled from the READMEs or marked `uncertain` with the
  reason. Test `evaluation/tests/guard/test_stage_list.py`: the committed list loads and
  names exactly the trace ids of the committed records
- [X] T029 [US2] Run `docker compose run --rm evaluation score evaluation/traces --label first`
  with the network off; check 29 given, 29 scored, and the time against spec SC-008. Measure the
  pictures against the budget of DM 1 "Budget" (about 300 KB a picture, 10 MB for the
  whole of `docs/results/evaluation/`): note the largest picture, the mean and the
  folder's total, for T036 to report. Over budget fails nothing and changes nothing here;
  it is put to the owner at T031. Add
  `evaluation/tests/cli/test_first_report.py`, marked `first_report`: scoring
  `evaluation/traces` gives the bytes of the committed data file (spec SC-005, SC-007)
- [X] T030 [US2] Commit the first report, in two commits: first the 29 records and
  `evaluation/traces/stages.toml` with their guard tests (only after T027's two checks
  found no key); then `docs/results/evaluation/` (the report, its data file and the
  pictures) with `evaluation/tests/cli/test_first_report.py`
- [X] T031 [US2] **Checkpoint with the project owner**, on the first report: the castle's
  17 portals (spec OQ-1); the stage list; the picture of castle-seg-sol (spec SC-009) and
  the pictures' size against the budget; the starting values of the settings. How a
  blocked portal is measured is settled (spec FR-017) and is not asked here. Record
  what the owner decides in `specs/005-trace-evaluation/spec.md` under a new session of
  "Clarifications"; a changed setting or reading gives a new run beside `first`, and if
  `first` itself is to be replaced the owner deletes its files, not the command

**Checkpoint**: `docs/results/evaluation/` holds the first report, its data file and 29
pictures. User Stories 1 and 2 are shown

---

## Phase 5: User Story 3 - Compare two traces or two groups (Priority: P2)

**Goal**: The difference between two runs, or two traces, printed from their data files

**Independent Test**: Two made-up data files whose per-map means were worked out by hand

- [ ] T032 [US3] The comparison in `evaluation/tests/unit/test_compare.py` then
  `evaluation/src/evaluation/compare.py`: each case of the table of DM 9 (one row against one
  row of the same map, of different maps, a group on either side) and a map only one side
  has; differing settings and
  reference fingerprints named first (spec FR-034a); a blank difference where a side is
  not a number; the mean and the rounding shared with `report.py`; items missing on one
  side only, by position
- [ ] T033 [US3] `evaluate compare` in `evaluation/tests/cli/test_compare.py` then
  `evaluation/src/evaluation/cli.py`: the arguments, the printed order and the refusals of
  CMD (a file not found or not a data file, differing major versions, a trace id naming no
  row or several, two traces of different maps naming both); a name looked up in the
  results folder; no record, export or reference is opened (a test runs it with the
  references folder absent)
- [ ] T034 [US3] Show spec SC-010 on the real data: score the castle's single-agent
  records and the castle's team records as two try-out runs, compare them, check a
  difference is printed for every score, then delete the two try-out runs' files

**Checkpoint**: all three user stories work

---

## Phase 6: Polish and closing

- [ ] T035 On the owner's machine: `docker compose run --rm evaluation score out/traces --label export-check`;
  13 scored from record and export, 0 disagreeing (spec SC-004, FR-037b)
- [ ] T036 Write `docs/results/evaluation/README.md` by hand, in the manner of the two
  earlier results READMEs (R13): what the folder holds and how a run is named; the first
  report and what its numbers say by map, stage, way and model; the result of T035 (spec FR-037b); the
  pictures' size against the budget, as measured in T029; what the owner decided at T031; the open questions that remain
  Say there that the picture links of the runs `first` and `portals-by-length` were removed on
  purpose, with their 29 pictures (those two runs drew the same 29; `portals-drawn-by-length`
  shares none of them): the pictures folder is kept inside the budget (7.8 MB before, 3.9 MB
  after) and the latest run's pictures are the ones kept. The two runs' reports and data
  files stay, and their data files still name the pictures' paths, which no longer exist
- [ ] T037 [P] Update the repository's `README.md`: Feature 005 in the status text and
  table; a section "Scoring traces" with the two commands and where the settings, the
  references, the records and the results are; that on a clone `mkdir -p out data/records`
  comes first; and that a trace outside the mounted folders is scored with the `uv` form
- [ ] T038 [P] Update `evaluation/README.md` to the finished command, and set the Status
  of `specs/005-trace-evaluation/spec.md`. The documents of earlier features are not
  edited
- [ ] T039 Walk quickstart.md sections 1 to 7 as written and correct the quickstart where
  the built command differs; run ruff, pyright and the suite in `evaluation/`, then the
  `first_report` marker; confirm with `git status` that nothing under `toolbox/`,
  `tracer/`, `standin/`, `frontend/` or `contracts/` changed (spec FR-039)

---

## Dependencies & Execution Order

### Phases

- **Setup (1)** → **Foundational (2)** → **US1 (3)** → **US2 (4)** → **US3 (5)** →
  **Closing (6)**
- US2 needs US1: a run is US1's score repeated. US3 needs US2's data file (T022) and, for
  T034, the committed records (T027).

### Within the phases

- T001 first. T003, T004, T005 after T002, in parallel; T006 after all of them. T007 needs
  T004.
- T008, T009, T010 in parallel after T002; T009 needs T005 for its last test. T011 after
  T009 and T010, and is not parallel with them.
- T012 and T014 need T008. T014 needs T013 and T012 (covering uses the interval). T015
  needs T013. T016 needs T012, T014, T015. T017 and T018 need T016. T019 needs T009,
  T010. T020 needs T016, T019, T007.
- T021, T022, T023 in parallel after T020 (T023 needs T012's intervals). T024 after T022,
  whose model it reads. T025 needs all four.
- T026 → T027 → T028 → T029 → T030 → T031, after T025.
- T032 needs T022 and T024's shared mean; T033 after T032; T034 after T033 and T027.
- T035 after T025; T036 after T031 and T035; T037, T038 in parallel; T039 last.

### Parallel examples

```text
After T002:   T003 (container)   T004 (settings file)   T005 (references)
After T007:   T008 (geometry)    T009 (UVTT reader)     T010 (record reader)
In US1:       T012 (walls)       T013 (assignment)      then T015 (lights) beside T014 (portals)
In US2:       T021 (stages)      T022 (data file)       T023 (pictures)      then T024 (report)
```

## Implementation Strategy

- **MVP**: Phases 1 to 3. A trace is scored and printed; every score is held by a
  hand-worked case. This already replaces "looked at it in Roll20" for one trace.
- **Then** Phase 4 to T025 (a run is written), then T026 to T031: the first report and the
  one checkpoint with the owner. Nothing is built on the stages or the settings before the
  owner has seen them on the 29 traces.
- **Then** Phase 5, and the closing.
- The suite is green at the end of every task. No task ends with a failing test left for a
  later task.
