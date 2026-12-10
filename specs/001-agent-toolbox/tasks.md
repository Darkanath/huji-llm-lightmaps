---
description: "Task list for the agent toolbox"
---

# Tasks: Agent Toolbox

**Input**: Design documents from `/specs/001-agent-toolbox/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: Required. The constitution (Principle XI) and the plan make core test-first. Every
tool has a test task before its implementation task, and the test must be run and seen to fail
before implementation starts.

**Organization**: By tool group, at the project owner's request, so the four groups (image,
grid, geometry, export) can be built in parallel after a shared foundation. Each task still
carries the label of the user story it serves.

| Phase | Content | User story |
|-------|---------|------------|
| 1 | Setup: layout, container, Compose | none |
| 2 | Foundation: models, errors, store, configuration, samples | none |
| 3 | Image tools | US4 |
| 4 | Grid tools | US1 |
| 5 | Geometry tools | US5, US6 |
| 6 | Export tools | US3 |
| 7 | Registry, command line and server registration | US2 |
| 8 | Tool catalogue | US2 |
| 9 | Generated contracts | US2 |
| 10 | Container integration tests | US2 |
| 11 | Polish | none |

Phases 3 to 6 may run in parallel with each other. Nothing in them starts before Phase 2 is
complete. Phases 7 to 10 run after all four groups, in that order.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: touches only files that no other [P] task in the same phase touches. A [P] task
  may start once the tasks it depends on (see Dependencies) are done.
- **[Story]**: the user story the task serves (US1 to US6).
- One tool per task. The only tasks that name more than one tool are the two cross-tool
  pipeline tests in Phase 5, which by nature exercise several tools together.

## Path Conventions

- All source and tests are under `toolbox/`. Paths are from the repository root.
- Design documents are under `specs/001-agent-toolbox/`, abbreviated below as `specs/`.
- Field rules are cited as `data-model.md` `Entity.field` and are not repeated here.

## Rules for every tool task

These apply to every test and implementation task in Phases 3 to 6 and are not restated.

- **Test task**: write the tests, run them, and confirm they fail because the function is
  missing or wrong, not because of a typing or import mistake in the test itself. Note the
  failure in the commit message of the implementation task.
- **Implementation task**: add the pure function to `toolbox/src/toolbox/core/<group>.py`,
  and the tool module `toolbox/src/toolbox/tools/<tool>.py`. The tool module holds the
  agent-facing description, from which its entry in `docs/tool-catalogue.md` is generated, and a
  `run` function that loads from the store, calls core and saves results. Add one example request to
  `toolbox/samples/requests/<tool>.json`. Finish when the tool's tests pass.
- Every test task covers: the acceptance scenarios and edge cases the spec gives for that
  tool; every error code the catalogue lists for it; identical output on a repeated call;
  the defaults in `data-model.md` "Defaults and limits", read from `toolbox/src/toolbox/config.py`.
- Every test task tests two things: the pure core function, and the tool module's `run`
  function against the temporary store from `toolbox/tests/conftest.py` (it reads its inputs
  by identifier, stores what it produces, and returns the same identifiers for the same
  request). A tool is not done while only its core function is tested.
- A group may add fixtures only in its own `toolbox/tests/unit/<group>/conftest.py`, never in
  the shared `toolbox/tests/conftest.py`.
- Core does no file access and imports nothing from `store`, `tools`, `server` or `cli`.
- Authorship (spec FR-065 to FR-069): every test task for a tool that changes geometry
  (`snap_points`, `merge_segments`, `join_endpoints`, `clip_geometry`, `translate_geometry`,
  `combine_areas`) also checks that every output item carries the identifier of an input item
  of the same kind, and that every change is reported (per point for snapping, provenance for
  the others) (FR-068).

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Repository layout, container and Compose service.

- [X] T001 Confirm that `specs/001-agent-toolbox/spec.md` still matches the plan's "Differences from the spec" (reconciled on 2026-12-09), and record in `specs/001-agent-toolbox/plan.md` any difference found
- [X] T002 Create the directory layout from plan.md "Source Code": `toolbox/src/toolbox/{models,core,store,tools,server}/`, `toolbox/tests/{unit,property,golden,contract,integration,support}/`, `toolbox/samples/{maps,requests,golden}/`, `toolbox/contracts/`, each package with `__init__.py`, plus a smoke test `toolbox/tests/unit/test_package.py` that imports `toolbox` and checks its version is `0.1.0`
- [X] T003 Create `toolbox/pyproject.toml` with the versions pinned in research.md R1, a dev dependency group, the `toolbox = "toolbox.cli:main"` script, ruff settings, pyright strict settings, and pytest settings (`asyncio_mode = "auto"`, an `integration` marker deselected by default); generate `toolbox/uv.lock`
- [X] T004 [P] Create `toolbox/Dockerfile` (base `ubuntu:24.04`, system Python 3.12, uv 0.13.13, `uv sync --frozen --no-dev`, non-root user, `/data` volume) and `toolbox/.dockerignore`
- [X] T005 [P] Create `compose.yaml` at the repository root (service `toolbox`, build `./toolbox`, port 8000, volume `lightmap-data:/data`, `TOOLBOX_ALLOWED_HOSTS`) and `compose.dev.yaml` binding the volume to `./data`; add `data/` to `.gitignore`
- [X] T006 Checkpoint in `toolbox/`: `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright` and `docker compose build toolbox` all pass; commit

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Everything the four tool groups share.

**⚠️ CRITICAL**: No task in Phases 3 to 6 starts until this phase's checkpoint has passed.

### Configuration and models

- [X] T007 [P] Write `toolbox/tests/unit/test_config.py` asserting every value in data-model.md "Defaults and limits"; run it and confirm it fails
- [X] T008 Implement `toolbox/src/toolbox/config.py` as the single home of tolerances, limits, rounding precision and the OpenCV thread count
- [X] T009 [P] Write `toolbox/tests/contract/test_models_match_design.py` asserting that each model's JSON Schema equals the matching file in `specs/001-agent-toolbox/contracts/schemas/`, and `toolbox/tests/unit/test_model_rules.py` for the rules a schema cannot hold, and for geometry offered in any unit other than `grid` being rejected by every geometry input (FR-058); run both and confirm they fail
- [X] T010 Port the models from `specs/001-agent-toolbox/contracts/models.py` into `toolbox/src/toolbox/models/` (`common.py`, `image.py`, `grid.py`, `geometry.py`, `export.py`, `errors.py`) without changing any schema, and add validators for data-model.md `Wall.a`, `Wall.b`, `Door.a`, `Door.b` (ends differ), `GeometrySet.walls`, `GeometrySet.doors`, `GeometrySet.lights` (identifiers unique across the three), `Candidate.chain_id`, `Candidate.chain_index` (both set or both absent) and `Chain.candidate_ids` (at least two) The same task implements the constraints the schemas already carry for data-model.md `Grid.cell_size_px`, `Grid.origin_px`, `Grid.source`, `Grid.confirmed`, `Door.state`, `Light.range`, `Light.color` and `Light.intensity`

### Errors and coordinates

- [X] T011 [P] Write `toolbox/tests/unit/test_core_errors.py`: one typed error per code in `ToolErrorBody.code`, each producing a body with `code`, `field`, `message`, `accepted` and `remedy`; run it and confirm it fails
- [X] T012 Implement `toolbox/src/toolbox/core/errors.py`
- [X] T013 [P] Write `toolbox/tests/unit/test_coords.py` and `toolbox/tests/property/test_coords_roundtrip.py` for the conversion formulas in data-model.md "Coordinate systems", normalisation of data-model.md `Grid.origin_px`, fractional data-model.md `Grid.cell_size_px`, and output rounding (round trip within 0.01 pixel, SC-005); run them and confirm they fail
- [X] T014 Implement `toolbox/src/toolbox/core/coords.py` (pixel and cell conversion, origin normalisation, rounding helpers); this is the only conversion code, used by every group, implementing the conversion and normalisation rules of data-model.md `Grid.cell_size_px` and `Grid.origin_px`

### Store

- [X] T015 [P] Write `toolbox/tests/contract/test_store_layout.py`: a file written by hand following `specs/001-agent-toolbox/contracts/store-layout.md` is readable through the store, and a file written by the store matches the layout; run it and confirm it fails
- [X] T016 [P] Write `toolbox/tests/unit/test_store_ids.py` (identifier from bytes, prefixes, pattern, stability); run it and confirm it fails
- [X] T017 Implement `toolbox/src/toolbox/store/ids.py`
- [X] T018 [P] Write `toolbox/tests/unit/test_store_images.py` (atomic write, idempotent write, read by identifier, `image_not_found`, `image_unreadable`, `image_too_large` per data-model.md "Stored objects" Image, extension matches real type); run it and confirm it fails
- [X] T019 Implement `toolbox/src/toolbox/store/images.py`, enforcing the size and type rules of data-model.md "Stored objects" `Image`
- [X] T020 [P] Write `toolbox/tests/unit/test_store_documents.py` (write, read, `document_not_found`); run it and confirm it fails
- [X] T021 Implement `toolbox/src/toolbox/store/documents.py`

### Samples and shared test support

- [X] T022 [P] Write `toolbox/tests/unit/test_synth.py` for a generator of test images with exactly known content (a grid at a given cell size and offset, including fractional sizes; straight and diagonal lines; arcs and circles; a gridless textured image), asserting identical bytes on repeated generation; run it and confirm it fails
- [X] T023 Implement `toolbox/tests/support/synth.py`
- [X] T024 [P] Add the six sample maps to `toolbox/samples/maps/` (tavern with grid, tavern with grid and no baked lighting, tavern without grid, tavern without grid and no baked lighting, mine, castle keep), each as its original `.dd2vtt` export and its image extracted byte for byte from that export, with `toolbox/samples/maps/README.md` giving each map's source and what it tests, with `toolbox/samples/maps/labels.json` holding each map's human-assigned label (true cell size; whether it has a drawn grid; whether a pattern repeats at the cell size) and the files it applies to, the lit and unlit variants of a map sharing one label, written before any detector is run and never edited to fit a result, and stating that the maps are for testing only and must not be used to train or fine-tune a model
- [X] T025 [P] Copy `specs/001-agent-toolbox/contracts/uvtt.schema.json` to `toolbox/contracts/uvtt.schema.json`
- [X] T026 Create `toolbox/tests/conftest.py` (temporary store, sample maps as arrays, the Universal VTT schema, Hypothesis strategies for points, grids and geometry sets) and `toolbox/tests/support/golden.py` (compare with a golden file; rewrite only when `--update-golden` is passed)
- [X] T027 [P] Write `toolbox/tests/contract/test_layering.py`, which parses every module's imports and fails on any that break the table in plan.md "Layers"; prove it by pointing it at a temporary module with a forbidden import
- [X] T028 Checkpoint in `toolbox/`: `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .` and `uv run pyright` all pass; commit

**Checkpoint**: Foundation ready. The four tool groups can now start, in parallel.

---

## Phase 3: Image Tools (User Story 4, Priority P2)

**Goal**: An agent can look closely at part of a map and see its own geometry drawn on it.

**Independent Test**: Crop a known region and compare it with the original; draw a known grid
and a known geometry set and check each element's position, colour and label.

**Files owned by this phase**: `toolbox/src/toolbox/core/image.py`,
`toolbox/src/toolbox/tools/{crop_region,overlay_grid,overlay_geometry}.py`,
`toolbox/tests/unit/image/`.

- [X] T029 [P] [US4] Write `toolbox/tests/unit/image/test_crop_region.py`: returned pixels equal the region; enlargement by `scale`; result states region and scale (FR-014); `region_out_of_bounds` states the image size; `output_too_large` states the largest scale allowed; the original is unchanged (FR-009); same request gives the same image identifier
- [X] T030 [US4] Implement `crop_region` in `toolbox/src/toolbox/core/image.py` and `toolbox/src/toolbox/tools/crop_region.py`, including the deterministic PNG encoding that the other image tools reuse
- [X] T031 [P] [US4] Write `toolbox/tests/unit/image/test_overlay_grid.py`: lines fall at `origin + n × cell size` for whole and fractional data-model.md `Grid.cell_size_px`; lines are visible on a light and on a dark map (FR-015); optional region and scale (FR-018); `lines_drawn`; a grid of each data-model.md `Grid.source` (given, detected, estimated), confirmed or not, is drawn the same way (FR-051)
- [X] T032 [US4] Implement `overlay_grid` in `toolbox/src/toolbox/core/image.py` and `toolbox/src/toolbox/tools/overlay_grid.py`, drawing from data-model.md `Grid.cell_size_px` and `Grid.origin_px`
- [X] T033 [P] [US4] Write `toolbox/tests/unit/image/test_overlay_geometry.py`: each wall, door and light is drawn at its position; three distinct fixed colours reported in `legend`; every identifier drawn exactly as supplied (FR-017); a region shows only items inside it and lists them in `drawn_ids`; `duplicate_id`
- [X] T034 [US4] Implement `overlay_geometry` in `toolbox/src/toolbox/core/image.py` and `toolbox/src/toolbox/tools/overlay_geometry.py`
- [X] T035 [US4] Checkpoint in `toolbox/`: `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .` and `uv run pyright` all pass; commit

**Checkpoint**: Image tools work through their `run` functions against a temporary store.

---

## Phase 4: Grid Tools (User Story 1, Priority P1) 🎯 MVP

**Goal**: An agent can find a map's grid, convert between pixels and cells, and snap points.

**Independent Test**: On images with a known grid, the first proposal matches it; points
convert and snap to the expected positions.

**Files owned by this phase**: `toolbox/src/toolbox/core/grid.py`,
`toolbox/src/toolbox/tools/{propose_grids,convert_points,snap_points}.py`,
`toolbox/tests/unit/grid/`, `toolbox/tests/property/test_{convert,snap}_points_properties.py`,
`toolbox/tests/golden/test_propose_grids_golden.py`.

- [X] T036 [P] [US1] Write `toolbox/tests/unit/grid/test_propose_grids.py` on generated images: cell sizes from 20 to 200 pixels, whole and fractional, with offsets, within the SC-003 limits; ranked most confident first; a size and its double resolved; equal confidence ordered the same on every run; every proposal has data-model.md `Grid.confirmed` false; data-model.md `Grid.source` is `detected` for drawn grid lines and `estimated` for a repeating pattern with no drawn lines, whatever the confidence (FR-060); no code path branches on a confidence value (FR-061); on generated gridless images, grouped by their label and never by the detector's output, SC-004 clauses (a), (b) and (c) hold, with halves, doubles and other multiples counted as wrong; a gridless image gives `found: false` and no error; image size reported
- [X] T037 [US1] Implement `propose_grids` in `toolbox/src/toolbox/core/grid.py` and `toolbox/src/toolbox/tools/propose_grids.py`, following research.md R5 steps 1 to 7, starting with the signal that tells drawn grid lines from a repeating pattern; cite data-model.md `Grid.source` and `Grid.confirmed` for what a proposal carries
- [X] T038 [US1] Add `toolbox/tests/golden/test_propose_grids_golden.py` with one golden file per sample map in `toolbox/samples/golden/`, checking each sample against its label in `toolbox/samples/maps/labels.json`; then record in `specs/001-agent-toolbox/research.md` R5 the signal chosen to tell drawn lines from a pattern, how well it separated the samples, and how many labelled maps SC-004 clause (b) currently has out of the 20 it needs
- [X] T039 [P] [US1] Write `toolbox/tests/unit/grid/test_convert_points.py` and `toolbox/tests/property/test_convert_points_properties.py`: both directions, fractional positions, output labelled with its unit, order kept, round trip within 0.01 pixel (SC-005)
- [X] T040 [US1] Implement `convert_points` in `toolbox/src/toolbox/core/grid.py` (using `toolbox/src/toolbox/core/coords.py`) and `toolbox/src/toolbox/tools/convert_points.py`
- [X] T041 [P] [US1] Write `toolbox/tests/unit/grid/test_snap_points.py` and `toolbox/tests/property/test_snap_points_properties.py`: each target kind; restricting `targets` (FR-023); default tolerance 0.25; nothing in range returns the point unchanged with `snapped: false` (FR-024); the tie order in data-model.md "Rules by tool"; snapping twice equals snapping once
- [X] T042 [US1] Implement `snap_points` in `toolbox/src/toolbox/core/grid.py` and `toolbox/src/toolbox/tools/snap_points.py`
- [X] T043 [US1] Checkpoint in `toolbox/`: `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .` and `uv run pyright` all pass; commit

**Checkpoint**: Grid tools work through their `run` functions against a temporary store.

---

## Phase 5: Geometry Tools (User Stories 5 and 6, Priority P3)

**Goal**: An agent can pick walls from detected candidates, clean them up, work area by area
and combine the areas.

**Independent Test**: Known lines and curves are found; broken and gapped segments come out
merged and joined; a geometry set split into overlapping areas and combined equals the original.

**Files owned by this phase**: `toolbox/src/toolbox/core/geometry.py`,
`toolbox/src/toolbox/tools/{detect_segments,merge_segments,join_endpoints,clip_geometry,translate_geometry,combine_areas}.py`,
`toolbox/tests/unit/geometry/`, `toolbox/tests/property/test_{merge,join,clip,translate,combine,area_pipeline}*`,
`toolbox/tests/golden/test_detect_segments_golden.py`, `toolbox/scripts/measure_candidates.py`.

**Order**: detection first, because its measurement is a gate. Then merging and joining, which
combining depends on. Then clipping and translating. Combining last.

### Detection (US5)

- [X] T044 [P] [US5] Write `toolbox/tests/unit/geometry/test_detect_segments.py` on generated images: straight and diagonal lines found with ends within 3 pixels (SC-006); strongest first; `min_length`; `max_candidates` with `truncated` and `total_found`; identifiers derived per data-model.md "Identifier rules" and identical on repeat (FR-026); arcs and circles returned as chains within `max_deviation` (SC-014); data-model.md `Candidate.chain_id`, `Candidate.chain_index`, `Chain.candidate_ids` and `Chain.closed` hold; a chain is never cut by the limit (FR-048); a curve leaving the region stops at the boundary; an empty region gives an empty list; `region_out_of_bounds`; a gridless image with a `given` or `estimated` grid is processed normally (FR-051)
- [X] T044a [P] [US5] Write `toolbox/tests/unit/geometry/test_detect_segments_authorship.py` (FR-065 to FR-067): with a sample map and its `.dd2vtt` export put into the temporary store, record the path and bytes of every stored file, call `detect_segments` through its `run` function, and check that the store is byte for byte unchanged, with no file added, changed or removed, so the document is untouched; check that `toolbox/src/toolbox/tools/detect_segments.py` declares that it does not write to the store; and check that no property anywhere in the `detect_segments` output schema classifies a candidate (no `walls`, `doors`, `portals`, `lights`, `kind` or `type`); run it and confirm it fails
- [X] T045 [US5] Implement `detect_segments` in `toolbox/src/toolbox/core/geometry.py` and `toolbox/src/toolbox/tools/detect_segments.py`, following research.md R6 steps 1 to 6, including merging of duplicate candidates before ranking and a strength score that compares the two sides of an edge, producing data-model.md `Candidate.chain_id`, `Candidate.chain_index`, `Chain.candidate_ids` and `Chain.closed` as defined there
- [X] T046 [P] [US5] Write `toolbox/tests/unit/geometry/test_measure_candidates.py` for the coverage calculation the gate uses (share of reference wall length lying within a distance and angle of some candidate), on hand-made walls and candidates with known answers; run it and confirm it fails
- [X] T047 [US5] **Gate.** Implement `toolbox/scripts/measure_candidates.py`, which reads the reference `.dd2vtt` files in `toolbox/samples/maps/` and reports, for 8 by 8 cell regions, the share of true wall length covered by the 60 strongest candidates; run it on the tavern and castle keep and record the figures in `specs/001-agent-toolbox/research.md` R6. Target: at least 80% on both. If the target is missed, stop and ask the project owner whether to accept the figure or change the approach before continuing this phase
- [X] T048 [US5] Add `toolbox/tests/golden/test_detect_segments_golden.py` with one golden file per sample map in `toolbox/samples/golden/`

### Merging and joining (US5)

- [X] T049 [P] [US5] Write `toolbox/tests/unit/geometry/test_merge_segments.py` and `toolbox/tests/property/test_merge_segments_properties.py`: collinear overlapping and nearly touching walls become one; close but not collinear walls are untouched; the three tolerances and their defaults; a door is never merged into a wall (FR-036); the merged wall takes the smallest source identifier; provenance accounts for every input identifier; merging twice equals merging once; the result does not depend on input order; `duplicate_id`
- [X] T050 [US5] Implement `merge_segments` in `toolbox/src/toolbox/core/geometry.py` and `toolbox/src/toolbox/tools/merge_segments.py`
- [X] T051 [P] [US5] Write `toolbox/tests/unit/geometry/test_join_endpoints.py` and `toolbox/tests/property/test_join_endpoints_properties.py`: two ends meet where their lines cross and each wall keeps its direction; parallel walls meet at the midpoint; three or more ends meet at their average (FR-057); an end near the middle of another wall moves onto it (FR-030); chained ends join transitively; wall and door ends both take part; zero-length results are removed and reported; afterwards no two ends are closer than the tolerance without coinciding (SC-007); provenance complete; `duplicate_id`
- [X] T052 [US5] Implement `join_endpoints` in `toolbox/src/toolbox/core/geometry.py` and `toolbox/src/toolbox/tools/join_endpoints.py`

### Areas (US6)

- [X] T053 [P] [US6] Write `toolbox/tests/unit/geometry/test_clip_geometry.py` and `toolbox/tests/property/test_clip_geometry_properties.py`: items inside are kept; walls and doors crossing the boundary are cut at it and keep their identifier; lights outside are removed; provenance lists what was cut and removed (FR-037); every output point lies inside the area; `duplicate_id`
- [X] T054 [US6] Implement `clip_geometry` in `toolbox/src/toolbox/core/geometry.py` and `toolbox/src/toolbox/tools/clip_geometry.py`
- [X] T055 [P] [US6] Write `toolbox/tests/unit/geometry/test_translate_geometry.py` and `toolbox/tests/property/test_translate_geometry_properties.py`: both directions; identifiers and kinds unchanged; `map_to_area` then `area_to_map` returns the input exactly
- [X] T056 [US6] Implement `translate_geometry` in `toolbox/src/toolbox/core/geometry.py` and `toolbox/src/toolbox/tools/translate_geometry.py`
- [X] T057 [P] [US6] Write `toolbox/tests/unit/geometry/test_combine_areas.py` and `toolbox/tests/property/test_combine_areas_properties.py`: a wall continuing across a shared border becomes one wall (FR-034); a wall, door or light present in two overlapping areas is kept once, the smallest identifier surviving (FR-035); kinds never mix; provenance lists merges and removals; the result does not depend on the order of `areas`; identifiers repeated across areas give `duplicate_id`
- [X] T058 [US6] Implement `combine_areas` in `toolbox/src/toolbox/core/geometry.py` and `toolbox/src/toolbox/tools/combine_areas.py`, reusing the merging and joining functions already in that module

### Cross-tool pipeline tests (US6)

- [X] T059 [US6] Write `toolbox/tests/property/test_area_pipeline_roundtrip.py`: a geometry set clipped into overlapping areas, translated to each area and back, then combined, equals the original with nothing duplicated or missing (SC-008); it must pass without changes to the tools
- [X] T060 [US6] Write `toolbox/tests/property/test_area_pipeline_clip_translate.py`: clipping to an area and then translating to that area's coordinates and back returns the clipped set exactly
- [X] T061 [US6] Checkpoint in `toolbox/`: `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .` and `uv run pyright` all pass; commit

**Checkpoint**: Geometry tools work through their `run` functions against a temporary store.

---

## Phase 6: Export Tools (User Story 3, Priority P2)

**Goal**: An agent can turn a grid, geometry and the original image into a valid Universal VTT
file, and check any such file.

**Independent Test**: A document assembled from hand-written geometry validates; documents
damaged in known ways are each reported.

**Files owned by this phase**: `toolbox/src/toolbox/core/export.py`,
`toolbox/src/toolbox/tools/{validate_uvtt,assemble_uvtt}.py`, `toolbox/tests/unit/export/`,
`toolbox/tests/property/test_assemble_uvtt_properties.py`,
`toolbox/tests/golden/test_assemble_uvtt_golden.py`.

**Order**: validation first, because assembly validates its own output.

- [X] T062 [P] [US3] Write `toolbox/tests/unit/export/test_validate_uvtt.py`: a well-formed document is valid; for a set of documents each damaged in one known way the problem is reported with its JSON Pointer `path` and a stable `code` (SC-010); several problems are all reported (FR-044); an image that does not decode, a map size that disagrees with the image and grid, and geometry outside the map are each reported (FR-045); something that is not a Universal VTT document yields a single problem, not an error; `grid_unconfirmed` is true, false or null according to the document's `lightmap_tracer` record (FR-064); `document_not_found`
- [X] T063 [US3] Implement `validate_uvtt` in `toolbox/src/toolbox/core/export.py` (schema passed in as a parsed value) and `toolbox/src/toolbox/tools/validate_uvtt.py`
- [X] T064 [P] [US3] Write `toolbox/tests/unit/export/test_assemble_uvtt.py` and `toolbox/tests/property/test_assemble_uvtt_properties.py`: fields written as research.md R9 "How the toolbox writes a document"; the embedded image equals the original byte for byte (FR-041); `map_origin` from data-model.md `Grid.origin_px`; a cell size more than 0.01 pixel from a whole number gives `grid_not_exportable` (data-model.md `Grid.cell_size_px`) with a remedy that says to round and confirm with the user, and the tool never rounds (FR-059); data-model.md `Grid.confirmed` false gives `grid_unconfirmed` for each data-model.md `Grid.source` (given, detected, estimated), with a remedy that says to ask the user to confirm showing cell size, origin and source and does not mention `allow_unconfirmed_grid` (FR-056); with `allow_unconfirmed_grid` it succeeds (FR-062); every document, confirmed or not, records source, confirmed and confidence in its `lightmap_tracer` field and in the tool result (FR-063); `geometry_out_of_bounds`; `duplicate_id`; data-model.md `Door.state`, `Light.range`, `Light.color` and `Light.intensity` and their defaults are carried into the document; every document assembled from any valid input passes `validate_uvtt` (SC-009); the grid's `source` and `confirmed` values reach the result and the document exactly as supplied (FR-052); the document's `line_of_sight`, `portals` and `lights` hold exactly the walls, doors and lights supplied, one entry each, at the supplied coordinates, with nothing added or dropped (FR-065, FR-067)
- [X] T065 [US3] Implement `assemble_uvtt` in `toolbox/src/toolbox/core/export.py` and `toolbox/src/toolbox/tools/assemble_uvtt.py`, validating before the document is stored, applying the export rules of data-model.md `Grid.cell_size_px` (whole number of pixels), `Grid.confirmed` and `Grid.source` (refusal and record), and carrying data-model.md `Door.state`, `Light.range`, `Light.color` and `Light.intensity` into the document
- [X] T066 [US3] Add `toolbox/tests/golden/test_assemble_uvtt_golden.py` with one golden document per sample map in `toolbox/samples/golden/`, compared with the image field replaced by its identifier
- [X] T067 [US3] Checkpoint in `toolbox/`: `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .` and `uv run pyright` all pass; commit

**Checkpoint**: Export tools work through their `run` functions against a temporary store.

---

## Phase 7: Registry, Command Line and Server Registration (User Story 2, Priority P1)

**Goal**: Every tool is reachable the same way, from the command line and over MCP, with
uniform errors and one log line per call.

**Independent Test**: List the tools through an in-process MCP client and through
`toolbox --help`: the same 14 names appear in both. A bad input to any tool returns the
standard error body.

**Depends on**: Phases 3, 4, 5 and 6 all complete.

- [X] T068 [US2] Write `toolbox/tests/unit/test_registry.py`: exactly the 14 tool names, listed in the test itself, so no tool detects doors or lights (FR-069); each entry has a description, an input model, an output model, a `run` function and a writes-to-store flag; run it and confirm it fails
- [X] T069 [US2] Implement `toolbox/src/toolbox/registry.py` as the single table built from the modules in `toolbox/src/toolbox/tools/`
- [X] T070 [US2] Write `toolbox/tests/unit/test_invoke.py` for the one entry point both adapters use: given a tool name and raw arguments it validates them, runs the tool and returns its output; a typed core error becomes a `ToolErrorBody`; a missing, misspelt, mistyped or out-of-range argument becomes `invalid_input` naming the field and what is accepted (FR-003); `detect_segments` without `grid` becomes `cell_size_missing` with the remedy in the catalogue (FR-054); an unexpected exception becomes `internal_error` with no detail; no message suggests a pixel tolerance (FR-054) and the `grid_unconfirmed` message does not mention `allow_unconfirmed_grid` (FR-056); run it and confirm it fails
- [X] T071 [US2] Implement `toolbox/src/toolbox/invoke.py` (validation, error mapping and the call to the tool's `run`), so that the command line and the server cannot report the same failure differently
- [X] T072 [US2] Write `toolbox/tests/unit/test_cli.py`: one sub-command per registry entry taking `--input`; `import-image`, `export-image`, `export-document`; output is JSON on standard output; an error prints the standard error body and exits non-zero; run it and confirm it fails; the error body for a bad input equals the one `toolbox/src/toolbox/invoke.py` produces
- [X] T073 [US2] Implement `toolbox/src/toolbox/cli.py` with `argparse`, built from the registry and calling `toolbox/src/toolbox/invoke.py` for every tool (research.md R12), without the `serve`, `catalogue` and `export-contracts` commands, which later tasks add
- [X] T074 [US2] Write `toolbox/tests/unit/server/test_register.py` using FastMCP's in-process client: 14 tools listed; each advertises flat arguments (no `request` wrapper), `additionalProperties: false`, an output schema and its description; read-only and idempotent hints set; run it and confirm it fails
- [X] T075 [US2] Implement `toolbox/src/toolbox/server/register.py`, generating each tool's parameters from its input model (research.md R4)
- [X] T076 [US2] Write `toolbox/tests/unit/server/test_error_mapping.py`: for the same bad input, the tool error returned over MCP carries exactly the body the command line prints, for each error code; this includes input that FastMCP rejects before the tool runs; run it and confirm it fails
- [X] T077 [US2] Implement the error-mapping middleware in `toolbox/src/toolbox/server/middleware.py` as a thin wrapper that delegates to `toolbox/src/toolbox/invoke.py` and contains no mapping rules of its own
- [X] T078 [US2] Write `toolbox/tests/unit/server/test_call_logging.py`: exactly one log line per call with tool name, duration, outcome and contract version, and no arguments (research.md R13); run it and confirm it fails
- [X] T079 [US2] Implement the call-logging middleware in `toolbox/src/toolbox/server/middleware.py`
- [X] T080 [US2] Write `toolbox/tests/unit/server/test_app.py` against the ASGI app: `/health` returns status and version; `Host` values `toolbox:8000`, `toolbox` and `localhost:8000` are accepted and any other gets 421 (research.md R3); `TOOLBOX_ALLOWED_HOSTS` is honoured; the server is stateless; run it and confirm it fails
- [X] T081 [US2] Implement `toolbox/src/toolbox/server/app.py` (FastMCP instance, health route, run settings from research.md R2 and R3) and add the `serve` command to `toolbox/src/toolbox/cli.py`
- [X] T082 [US2] Set the container command to `toolbox serve` in `toolbox/Dockerfile` and add the `/health` check to the `toolbox` service in `compose.yaml`
- [X] T083 [US2] Checkpoint in `toolbox/`: `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright` and `docker compose build toolbox` all pass; commit

**Checkpoint**: `docker compose up toolbox` serves 14 tools; every tool also runs from the
command line.

---

## Phase 8: Tool Catalogue (User Story 2, Priority P1)

**Goal**: One generated document lists every tool's name, description, inputs, outputs and
errors.

**Independent Test**: Regenerating the catalogue changes nothing.

- [X] T084 [US2] Write `toolbox/tests/contract/test_catalogue.py`: `docs/tool-catalogue.md` equals what the registry generates; every tool has a non-empty description, inputs, outputs and its error codes; every error code a tool can raise is listed for it; run it and confirm it fails
- [X] T085 [US2] Implement `toolbox/src/toolbox/catalogue.py` and the `catalogue` command in `toolbox/src/toolbox/cli.py`; generate `docs/tool-catalogue.md`
- [X] T086 [US2] Review each description in `docs/tool-catalogue.md` against FR-006 (what it does, when to use it, what it returns), FR-055 (an explicit tolerance is an override, not a substitute for a grid) and FR-062 (`allow_unconfirmed_grid` comes only from the user or the run configuration); correct the text in the tool's module under `toolbox/src/toolbox/tools/` and regenerate
- [X] T087 [US2] Checkpoint in `toolbox/`: `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .` and `uv run pyright` all pass; commit

---

## Phase 9: Generated Contracts (User Story 2, Priority P1)

**Goal**: The committed JSON Schemas are generated from the models and match what the server
advertises.

**Independent Test**: Regenerating the schemas changes nothing; the running server's schemas
equal the committed ones.

- [X] T088 [US2] Write `toolbox/tests/contract/test_contract_schemas.py`: every file in `toolbox/contracts/schemas/` equals what its model generates; for each tool the input and output schema advertised through an in-process MCP client equals the committed schema; there are 29 files; run it and confirm it fails
- [X] T089 [US2] Implement `toolbox/src/toolbox/contracts_export.py` and the `export-contracts` command in `toolbox/src/toolbox/cli.py`; generate `toolbox/contracts/schemas/`
- [X] T090 [US2] Remove the design copies `specs/001-agent-toolbox/contracts/models.py`, `specs/001-agent-toolbox/contracts/schemas/`, `specs/001-agent-toolbox/contracts/tool-catalogue.md` and `specs/001-agent-toolbox/contracts/uvtt.schema.json`; point `specs/001-agent-toolbox/contracts/README.md` at `toolbox/contracts/` and `docs/tool-catalogue.md`, so each contract exists once; delete `toolbox/tests/contract/test_models_match_design.py`, which the previous test replaces
- [X] T091 [US2] Checkpoint in `toolbox/`: `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .` and `uv run pyright` all pass; commit

---

## Phase 10: Container Integration Tests (User Story 2, Priority P1)

**Goal**: The built container is proven through a real MCP client over HTTP.

**Independent Test**: `uv run pytest -m integration` builds and starts the container and
passes.

- [X] T092 [US2] Create `toolbox/tests/integration/conftest.py`: build the image, start the service with Compose on a temporary volume, wait for `/health`, load the sample maps into the volume by following `specs/001-agent-toolbox/contracts/store-layout.md`, provide a FastMCP client over streamable HTTP, and tear down; mark the directory `integration`; the tests make no network call once the image is built, and the fixture fails with a clear message if the image cannot be built offline and is not already present
- [X] T093 [P] [US2] Write `toolbox/tests/integration/test_crop_region.py`: advertised schema and description match the committed contract; one successful call; one error call
- [X] T094 [P] [US2] Write `toolbox/tests/integration/test_overlay_grid.py`: advertised schema and description match the committed contract; one successful call; one error call
- [X] T095 [P] [US2] Write `toolbox/tests/integration/test_overlay_geometry.py`: advertised schema and description match the committed contract; one successful call; one error call
- [X] T096 [P] [US2] Write `toolbox/tests/integration/test_propose_grids.py`: advertised schema and description match the committed contract; one successful call; one error call
- [X] T097 [P] [US2] Write `toolbox/tests/integration/test_convert_points.py`: advertised schema and description match the committed contract; one successful call; one error call
- [X] T098 [P] [US2] Write `toolbox/tests/integration/test_snap_points.py`: advertised schema and description match the committed contract; one successful call; one error call
- [X] T099 [P] [US2] Write `toolbox/tests/integration/test_detect_segments.py`: advertised schema and description match the committed contract; one successful call; one error call (`cell_size_missing`)
- [X] T100 [P] [US2] Write `toolbox/tests/integration/test_merge_segments.py`: advertised schema and description match the committed contract; one successful call; one error call
- [X] T101 [P] [US2] Write `toolbox/tests/integration/test_join_endpoints.py`: advertised schema and description match the committed contract; one successful call; one error call
- [X] T102 [P] [US2] Write `toolbox/tests/integration/test_clip_geometry.py`: advertised schema and description match the committed contract; one successful call; one error call
- [X] T103 [P] [US2] Write `toolbox/tests/integration/test_translate_geometry.py`: advertised schema and description match the committed contract; one successful call; one error call
- [X] T104 [P] [US2] Write `toolbox/tests/integration/test_combine_areas.py`: advertised schema and description match the committed contract; one successful call; one error call
- [X] T105 [P] [US2] Write `toolbox/tests/integration/test_assemble_uvtt.py`: advertised schema and description match the committed contract; one successful call; one error call (`grid_unconfirmed`)
- [X] T106 [P] [US2] Write `toolbox/tests/integration/test_validate_uvtt.py`: advertised schema and description match the committed contract; one successful call; one error call
- [X] T107 [P] [US2] Write `toolbox/tests/integration/test_server.py`: `/health` over HTTP; a request with an unknown `Host` is refused; the version in the MCP `initialize` response equals the contract version; a file written to the volume by the contract is readable through a tool, and an image a tool returns is readable from the volume
- [X] T108 [P] [US2] Write `toolbox/tests/integration/test_determinism.py`: for every registry entry's example request in `toolbox/samples/requests/`, 10 calls return identical output (SC-002)
- [X] T109 [P] [US2] Write `toolbox/tests/integration/test_offline.py`: with the container's network disabled, every registry entry's example request runs from the command line and succeeds (SC-001, FR-007)
- [X] T110 [P] [US2] Create `.mcp.json` at the repository root registering the server as `toolbox` at `http://localhost:8000/mcp`
- [X] T111 [US2] Checkpoint in `toolbox/`: `uv run pytest`, `uv run pytest -m integration`, `uv run ruff check .`, `uv run ruff format --check .` and `uv run pyright` all pass; commit

---

## Phase 11: Polish & Cross-Cutting Concerns

**Purpose**: Performance, the end-to-end walkthrough and documentation.

- [X] T112 [P] Write `toolbox/tests/integration/test_performance.py`: on a generated 4000 by 4000 pixel map every tool returns within 10 seconds, and every tool except `propose_grids` and `detect_segments` within 2 seconds (SC-012)
- [X] T113 Walk through `specs/001-agent-toolbox/quickstart.md` sections 1 to 6 and 8 on the tavern, mine and castle keep; correct the quickstart wherever a command or expected result is wrong; as part of it, time a first run of one unfamiliar tool using only its description and input schema, and record whether it took under 5 minutes (SC-013)
- [X] T114 Do quickstart section 7 by hand: import an exported document into one virtual tabletop, once with the grid at the image corner and once with an offset origin, and record both results in `specs/001-agent-toolbox/research.md` R9
- [X] T115 [P] Update `README.md`: status of feature 001, how to start the toolbox, and a link to `docs/tool-catalogue.md`
- [X] T116 Final checkpoint in `toolbox/`: `uv run pytest`, `uv run pytest -m integration`, `uv run pytest -m performance`, `uv run ruff check .`, `uv run ruff format --check .` and `uv run pyright` all pass; commit

---

## Phase 12: Amendment — Limits From the Shared Configuration (FR-070)

**Purpose**: No size, limit or tolerance is fixed in the code. Added 2026-12-10 by the project owner.

- [X] T117 Write `toolbox/tests/unit/test_config_file.py`: `config.load` reads the `[toolbox]` table of the file named by `$LIGHTMAPS_CONFIG`, keeps the default of every setting it leaves out, ignores other tables and refuses a bad file; and, each in a new `toolbox` process, a changed `max_input_image_px`, `max_scale` or `max_output_image_px` changes what is refused, and changed settings change the advertised schemas
- [X] T118 Make `toolbox/src/toolbox/config.py` read the shared file at startup, with today's values as defaults; take the models' defaults and bounds, the error meanings, the tool descriptions, the catalogue's identifier rule and the grid search range from it; allow `models` to import `config` in `test_layering.py` and plan.md "Layers"
- [X] T119 Add `config/lightmaps.toml`, listing every setting at its default, and mount it read-only in `compose.yaml` with `LIGHTMAPS_CONFIG`; clear the variable in `toolbox/tests/__init__.py` so the suite runs at the defaults
- [X] T120 Update spec.md (FR-070), data-model.md "Defaults and limits", plan.md and contracts/README.md

## Dependencies & Execution Order

### Phase Dependencies

```text
Phase 1 Setup
   └─► Phase 2 Foundation
          ├─► Phase 3 Image     ─┐
          ├─► Phase 4 Grid      ─┤
          ├─► Phase 5 Geometry  ─┼─► Phase 7 Registry, CLI, server
          └─► Phase 6 Export    ─┘        └─► Phase 8 Catalogue
                                                 └─► Phase 9 Contracts
                                                        └─► Phase 10 Integration
                                                               └─► Phase 11 Polish
```

- Phases 3 to 6 do not depend on each other. Each owns its own core module, tool modules and
  test directory, listed at the top of the phase, and none edits a shared file. The only
  shared code they all call is `toolbox/src/toolbox/core/coords.py`, `config.py`, the models
  and the store, all finished in Phase 2.
- Phases 7 to 10 are strictly in order.

### Within Phase 2

- `config.py` and the models come first; errors, coordinates and the store need them.
- `store/images.py` and `store/documents.py` need `store/ids.py` and `core/errors.py`.
- `tests/conftest.py` needs the models, the store, the sample maps and the schema copy.

### Within Each Tool Group

- For every tool: test task, see it fail, then the implementation task.
- Implementation tasks in one group all edit that group's core module, so they run one after
  another. Test tasks are in separate files and may be written ahead, in parallel.
- **Geometry**: `detect_segments`, then the gate. Then `merge_segments` and `join_endpoints`.
  Then `clip_geometry` and `translate_geometry`. Then `combine_areas`, which reuses merging
  and joining. The two pipeline tests come last.
- **Export**: `validate_uvtt` before `assemble_uvtt`.

### User Story Dependencies

| Story | Delivered by | Needs |
|-------|--------------|-------|
| US1 Grid (P1) | Phase 4 | Phase 2 |
| US2 Same behaviour everywhere (P1) | Phases 7 to 10, plus the shared rules every tool task follows | Phases 3 to 6 |
| US3 Export (P2) | Phase 6 | Phase 2 |
| US4 Inspect (P2) | Phase 3 | Phase 2 |
| US5 Candidates and clean-up (P3) | Phase 5, first two sections | Phase 2 |
| US6 Areas (P3) | Phase 5, last two sections | Merging and joining from US5 |

### Parallel Opportunities

- Phase 1: the Dockerfile and the Compose files.
- Phase 2: all test-writing tasks; the sample maps; the schema copy.
- Phases 3 to 6: the four groups with each other; within a group, the test files.
- Phase 10: all 14 per-tool test files and the four cross-cutting ones.

---

## Parallel Example: after the Phase 2 checkpoint

```text
Worker A: Phase 3 Image     crop_region → overlay_grid → overlay_geometry
Worker B: Phase 4 Grid      propose_grids → convert_points → snap_points
Worker C: Phase 5 Geometry  detect_segments → gate → merge → join → clip → translate → combine
Worker D: Phase 6 Export    validate_uvtt → assemble_uvtt
```

Within Worker B, the three test files can be written together before any implementation:

```text
toolbox/tests/unit/grid/test_propose_grids.py
toolbox/tests/unit/grid/test_convert_points.py
toolbox/tests/unit/grid/test_snap_points.py
```

---

## Implementation Strategy

### MVP First

1. Phase 1 and Phase 2.
2. Phase 4 (grid tools, US1).
3. Stop and validate: the grid tests and golden files pass.

At this point the grid tools are proven by tests but have no command line or server; those
arrive in Phase 7, by the ordering the project owner asked for.

### Incremental Delivery

1. Foundation, then grid (US1).
2. Export (US3): with grid and export, hand-written geometry becomes a valid file.
3. Image (US4): agents can inspect and check.
4. Geometry (US5, US6): the detection gate decides how much agents can rely on candidates.
5. Phases 7 to 10: one registry, command line, server, catalogue, contracts, container proof.

### Working Alone

Take the groups in the order grid, export, image, geometry. Geometry is last because it is the
largest and carries the one known technical risk; if its gate is missed, everything else is
already done and usable.

---

## Notes

- Decided on 2026-12-09: core imports the Pydantic models; the four sample maps are committed,
  for testing only; the spec was updated to match the plan; SC-004 was restated and is
  provisional until 20 labelled maps exist for its clause (b).
- `toolbox/src/toolbox/tools/` is a refinement of the plan's layout: one small module per
  tool, holding its description and its `run` function, so that the registry is assembled
  after the groups and no group edits a shared file.
- Golden files are created after the implementation they record, so they are the one kind of
  test not written first. They are updated only with `--update-golden` and reviewed as a diff.
- The default test run (`uv run pytest`) is offline and needs no Docker. The integration run
  needs a built image; building it needs the network once, and the tests themselves make no
  network call. This is how the constitution's "runs offline" rule is met.
- Commit at each checkpoint. Smaller commits inside a phase are welcome.
