# Implementation Plan: Orchestrated Trace

**Branch**: `004-orchestrated-trace` | **Date**: 2026-12-13 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/004-orchestrated-trace/spec.md`

## Summary

Every trace started from the screen is traced by a team: an orchestrator that writes a
brief and makes a final check, and per tile a walls role, a portals role, a light-sources
role and a reviewer. A switch in the screen has the map cut into overlapping tiles. Items
are shown the moment they are placed, as provisional, and can be changed, removed and
accepted in front of the user.

Technically this is four pieces of work in the three existing projects, with no new service
and no new dependency:

1. **Workspace contract 1.1.0**: optional fields and four new events for geometry that
   changes, and a statement at the start of a trace that the screen understands them
   ([contracts/workspace-1.1.0.md](contracts/workspace-1.1.0.md)).
2. **The screen**: the trace machine learns to change, remove and accept items; a
   provisional look; a new feed line; the "Segment the map" switch.
3. **The stand-in**: contract 1.1.0 and a seventh scenario, `changes`, so that piece 2 is
   tested offline.
4. **The tracer**: a team graph over a conversation graph (both LangGraph), a store of
   items with states, deterministic code that cuts tiles and opens walls, hand-overs
   prepared through the toolbox, feed allowances, a longer record. The single agent stays,
   behind one setting.

The spec and its clarifications define the behaviour. [research.md](research.md) gives the
reasons for the choices below. Where this plan decides something the spec left open, or
departs from it, see [What this plan decides](#what-this-plan-decides).

## Technical Context

**Language/Version**: Python 3.12 (tracer, stand-in); TypeScript 7.0 with React 19.3 (screen)

**Primary Dependencies**: unchanged from Features 2 and 3. Tracer: FastAPI, Pydantic,
LangGraph 1.3.3, Pillow, the three provider SDKs, mcp. Screen: React, Vite, vitest,
Playwright. No dependency is added (research R1)

**Storage**: no database. In memory: one map, one grid, one trace, now with the items'
states and histories. On disk: the store shared with the toolbox; trace records as JSON
Lines, `record_version` 1.1.0

**Testing**: pytest (tracer, stand-in) with the scripted model and the toolbox stub of
`tracer/tests/replay/`; the stand-in's contract suite run against both backends; vitest and
Playwright (1280 px, dark and light) for the screen; ruff, pyright strict, tsc and oxlint

**Target Platform**: Linux containers under Docker Compose, CPU only; a browser 1280 px
wide or wider

**Project Type**: web application: one screen, two interchangeable backends, one tool service

**Performance Goals**: a trace stops within 2 seconds of a cancel, a limit or a dropped
stream, in every conversation; a placed, changed or removed item is on the stream in the
step that decided it; with 2,000 items and 2,000 feed lines the screen answers typing and
toggling within 200 ms and scrolls the feed with no frame above 100 ms (spec SC-019)

**Constraints**: no change to `toolbox/`; the screen changes in two ways only (spec
FR-056); the single agent's behaviour and its three recorded traces unchanged; the whole
suite offline, with no key and at no cost; keys from environment variables only

**Scale/Scope**: one user, one map, one trace at a time. A map of at most 60 columns: at
most 36 tiles with the shipped tile size, at most 8 conversations a tile, 20 steps a
conversation; in practice 1 to 9 tiles. At most 2,000 items on the map and 2,000 feed lines

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Checked against constitution 2.0.0 before research and again after the design below. The
result was the same both times.

| Principle | Result | How |
|-----------|--------|-----|
| I. Container-First | Pass | No new container. The three that change talk only through workspace contract 1.1.0 and tool contract 0.1.0; no code is shared between them |
| II. No Model Training | Pass | Hosted models only |
| III. Provider-Agnostic Models | Deviation, recorded | A model per role exists and is set in the configuration; the screen offers one model for the whole team, by the owner's decision (Complexity Tracking). Nothing outside the adapters names a provider; a role's model may be of any provider |
| IV. Agents Propose, Code Decides | Pass, with one recorded deviation | Two LangGraph graphs with typed state. Every answer is checked against Pydantic shapes before any part is acted on. Cutting tiles, opening a wall, permissions, checks, feed allowances and pictures are plain Python written test-first. The model never writes the file. Deviation: geometry is not merged across seams by code; the later tile's walls role connects to what is placed (Complexity Tracking) |
| V. Human-Overridable Pipeline | Deviation, recorded | The user chooses whether to segment; the tiles themselves cannot be corrected. Grid origin as in Feature 2 (Complexity Tracking) |
| VI. Segment, Verify, Merge | Pass, with one recorded deviation | The map is split, each tile is verified by a reviewer before its items are accepted, and a failed tile fails alone and keeps the others' results. Deviation: a failed tile is not retried on its own; the final check looks at it (Complexity Tracking) |
| VII. Output Correctness | Deviation carried over | As Feature 3: every file validated by the toolbox; the file embeds the working image (Complexity Tracking) |
| VIII. Evaluation Is a Feature | Not yet applicable, recorded | The evaluation run still does not exist. Prompts and graphs change here on the evidence of the results of User Story 6, judged by the owner (Complexity Tracking) |
| IX. Observability and Cost Control | Pass | Every model call recorded with its model, tokens, latency, cost, role and tile, grouped by trace; one cap per trace, with a value for unsegmented and one for segmented traces; the cap stops the trace cleanly and keeps what is on the map |
| X. Secrets and Data | Pass | Unchanged: keys from the environment, held by the adapters; a role's model of another provider sends the map to that provider only when the owner configured it, which the README states |
| XI. Testing Discipline | Pass | Deterministic code test-first; every agent tested against hand-written or recorded turns; the suite offline at no cost; contract tests for 1.1.0 run against both backends |
| XII. Simplicity | Pass | No new service, dependency or library. Two new abstractions, each justified: the conversation graph (five agents share one loop) and the item store with states (the one door to the map) |
| XIII. Interface Quality | Pass | The switch is the design system's `Switch`; the provisional look and the new feed line are variants of existing components, shown in the gallery; the long trace shows live progress per tile and role; every failure keeps the map and can be retried; keyboard-operable; 1280 px only |

**Gate result**: pass, with the six entries of Complexity Tracking.

## Project Structure

### Documentation (this feature)

```text
specs/004-orchestrated-trace/
├── plan.md              # This file
├── research.md          # Phase 0: what was read in the code, and the choices
├── data-model.md        # Phase 1: settings, tiles, items, states, the record
├── quickstart.md        # Phase 1: how to run and check the feature
├── contracts/
│   ├── README.md               # What changes, what is consumed
│   ├── workspace-1.1.0.md      # The additions to the workspace contract
│   └── team-actions.md         # The actions offered to each agent of the team
├── checklists/requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

Only what is added (`+`) or changed (`~`) is listed.

```text
contracts/workspace/v1/
├── ~ README.md, openapi.json           # 1.1.0; CR-011 to CR-016; the versioning paragraph
├── ~ schemas/api.schema.json           # offers_segmentation; segment; changeable_geometry
├── ~ schemas/events.schema.json        # state; the four new events
└── + examples/changes.jsonl

standin/
├── ~ src/standin/contract/models.py    # generated
├── ~ src/standin/scenarios.py          # the four scripted events; their checks
├── ~ src/standin/player.py             # the scripted map; counts from it
├── ~ src/standin/app.py                # the two start fields; screen_too_old in `changes`
├── + scenarios/changes.json
└── ~ tests/contract/                   # the shared suite, for 1.1.0

frontend/
├── ~ src/contract/generated/           # generated; version 1.1.0
├── ~ src/contract/client.ts            # the start's two fields
├── ~ src/trace/machine.ts              # states; change, remove, open, accept; ignoredIds
├── ~ src/preferences/preferences.ts    # segmentMap
├── ~ src/workspace/{state,controller,messages}.ts
├── ~ src/design/components/Legend/     # the provisional marks; one legend row
├── ~ src/design/components/FeedLine/   # the `change` variant
├── ~ src/design/gallery/Gallery.tsx    # both, shown
├── ~ src/screen/map/GeometryLayer.tsx  # keyed by identifier; provisional look
├── ~ src/screen/Feed.tsx               # the `change` line
├── ~ src/screen/steps/ModelStep.tsx    # the switch
├── ~ e2e/fixtures/long-feed.mjs        # 2,000 feed lines
└── + e2e/scenarios/changes.spec.ts     # and additions to us6 and performance

tracer/
├── ~ src/tracer/config.py, fixed.py    # [tracer.team]; the checks at start
├── ~ src/tracer/contract/models.py     # generated
├── ~ src/tracer/api/routes.py          # offers_segmentation; start checks; completeness
├── ~ src/tracer/maps/images.py         # numbered_picture
├── ~ src/tracer/trace/run.py           # chooses the agent; limits by tile count
├── ~ src/tracer/trace/events.py        # the new events
├── ~ src/tracer/trace/{calls,record}.py  # the actor; record 1.1.0
├── + src/tracer/trace/items.py         # MapItems: the five operations
├── ~ src/tracer/agent/graph.py         # calls the shared step; behaviour unchanged
├── + src/tracer/agent/step.py          # one model call; one toolbox action (moved here)
├── + src/tracer/team/
│   ├── tiles.py                        # the cutting rule
│   ├── opening.py                      # cutting a wall for a portal
│   ├── permissions.py                  # who may touch what
│   ├── checks.py                       # placement and change checks, tile bounds
│   ├── feed.py                         # the feed budget
│   ├── actor.py                        # who is acting; the `by` text; phase texts
│   ├── actions.py                      # the team's own action shapes, per agent
│   ├── handover.py                     # what each conversation is given
│   ├── conversation.py                 # the conversation graph
│   ├── graph.py                        # the team graph
│   └── state.py                        # both typed states
├── + prompts/team/                     # brief, walls, portals, lights, reviewer,
│                                       # final_check, again
└── ~ tests/                            # unit/ (test-first), team/ (scripted turns),
                                        # api/, contract/, replay/ (scripts by conversation)

config/lightmaps.toml                   # ~ [tracer.team] and its tables; max_feed_lines
docs/results/orchestrated-trace/        # + the results of User Story 6
README.md                               # ~ the switch, the settings for comparing
```

**Structure Decision**: the three existing projects, each changed in place. The team is a
new package inside `tracer/`, beside `agent/`, which keeps the single agent. `toolbox/` is
not touched.

## Design

### The contract and the two backends

The additions are in [contracts/workspace-1.1.0.md](contracts/workspace-1.1.0.md). The
points that shape the code:

- Every addition is optional, so the single agent is a correct backend of 1.1.0 without
  sending anything new, and serves a 1.0 screen as before.
- The team requires `changeable_geometry` at the start and refuses with `screen_too_old`
  otherwise, before the trace exists (spec FR-057).
- One action of a model is one event: a change of five walls is one `items_changed`, an
  opened wall is one `wall_opened`. The screen applies an event whole, within one frame, so
  no half state is ever drawn (spec FR-028).
- Who acted reaches the screen as text (`by`), composed by the backend. The screen holds no
  role names.

### The screen

- **The machine** (`trace/machine.ts`) stays pure. Items gain `state`. `items_changed`
  replaces the named objects, `items_removed` filters them out, `wall_opened` does both and
  appends, `items_accepted` replaces objects with accepted ones. An event that names an
  unknown identifier ends the trace as a lost stream does, unless the identifier is in
  `ignoredIds` (data-model.md section 8). The rule that a batch copies each list at most
  once is kept.
- **Drawing**: `GeometryLayer` keys items by identifier and passes `state` to the legend's
  marks. Provisional is a broken line, or a hollow marker for a light source; accepted is
  today's look. The legend gains one row. Both are variants inside the design system and
  are added to the gallery (Principle XIII).
- **The feed** gains the `change` entry and its `FeedLine` variant. It is always shown,
  whatever the tool-call checkbox. Its text is composed in `messages.ts` from `by`, what
  happened, how many items and the reason.
- **Counts** while running stay the lengths of the lists, so they follow the map by
  construction (spec FR-035).
- **The switch** is the design system's `Switch` at the top of `ModelStep`, with one line
  of help. It is rendered only when `offers_segmentation` is true, disabled while a trace
  runs, and its value is the `segmentMap` preference. The controller sends `segment` and
  always `changeable_geometry: true`.
- **Version**: the generated constant becomes 1.1.0, so the existing check refuses a 1.0
  backend (spec FR-058). No code changes for that.

### The stand-in

Regenerated models; `offers_segmentation: true`; the start's two fields accepted. The
scripted events and their checks are in data-model.md section 9. The player keeps the
scripted map so that the ending's counts follow it. `changes.json` is the seventh scenario
and `examples/changes.jsonl` is recorded from it. The six existing scenario files are not
edited, and a test holds that each plays the same events as before.

### The tracer: who runs a trace

`TraceRun` reads `agent` from the settings. `single` builds Feature 3's `Agent` and graph,
as today. `team` builds the team. Everything around it is shared: the one stop mechanism,
the event queue, the cost meter, the kept calls, the record, the export.

Moving the model call and the toolbox action out of `agent/graph.py` into `agent/step.py`
is the one change to the single agent's code. It is done first, alone, with the single
agent's tests and recorded traces run before and after without an edit (research R6).

### Tiles and pictures

- `team/tiles.py` is the rule of research R11: pure, written test-first against
  hand-calculated cases (spec FR-062).
- A tile's picture is one `crop_region` call at the tile's scale, then `numbered_picture`
  (research R8). An unsegmented trace's one tile is the whole map, shown by the single
  agent's first view.
- The budget cap and time limit are the segmented pair when there is more than one tile.

### The team graph and the conversation graph

States and edges are in data-model.md sections 4 and 5. In short:

```text
brief → for each tile: [walls → portals → lights → reviewer], again once if sent back
      → final check → completed
```

- A **conversation** is one run of the conversation graph: a system prompt (the role's
  prompt file with the limits filled in), the hand-over as its first message, then
  `call_model` and `act` until the role ends it, its steps run out or its output stays
  unusable. Its model and adapter are its role's (research R13).
- The **team graph** decides only what runs next. It never looks at geometry.
- **A failed conversation** of a role or a reviewer marks the tile failed, sends the
  failed-tile line, and the graph goes on: the next role, the reviewer, the next tile
  (spec FR-052). A failed brief or final check ends the trace as failed.
- **Ending**: `end_check` accepts every item on the map and the trace is completed. Every
  other ending leaves the items as they are.
- **Phases**: `phase_started` at each change of who is working, with the tile's position
  (research R3).

### Items, permissions and the opened wall

- `trace/items.py` is the one door to the map for the team: five operations, each whole or
  not at all, each one event and one history entry (data-model.md section 3). A test holds
  that only the team's action handlers call them.
- `team/permissions.py` is the table of spec FR-026 as a pure function from actor and item
  to allowed or the reason it is not. `team/checks.py` is Feature 3's commit checks, the
  tile's bounds and the reserved identifiers.
- `team/opening.py` is research R10: pure, test-first, exact by construction.
- No code applies a toolbox tool to placed items by itself (spec FR-041). `join_endpoints`
  returns adjusted items to the model; they reach the map only by its `change_items`.

### Hand-overs

`team/handover.py` prepares the first message of each conversation
([contracts/team-actions.md](contracts/team-actions.md), last table). It calls the toolbox
as the backend, records each call with `handed_over: true`, and sends no feed line for it.
It creates no item. With `hand_over_candidates` off, the walls role gets its tile and the
placed walls only.

The walls role's `done` is answered once with the unconnected ends of earlier tiles' walls
(spec FR-019). Finding them is a measurement on the items: exact comparison of points, and
a point-on-segment test for a wall that ends against another.

### The feed

`team/feed.py` is research R12. Every line of the team goes through it. Notes and tool
calls carry the actor's text as a prefix; changes, removals and opened walls are the new
events, whose feed line the screen composes; a failed tile is a `reasoning` event whose
text the backend writes from fixed sentences in `trace/reasons.py`, one per cause.

### Endings, limits and the export

- The stop mechanism of Feature 3 is unchanged and serves every conversation, since all of
  them run inside the one task that `TraceRun.stop` cancels.
- A conversation's step limit ends the conversation, not the trace. The cap, the time
  limit, a provider failure, an unreachable toolbox and the most items end the trace.
- The reason kinds stay the four of contract 1.0.0, as Feature 3's OQ-1 decided.
- The export reads the items on the map, both states. It is marked complete only for a
  completed trace with no failed tile (data-model.md section 11).

### The record

Version 1.1.0, additions only (data-model.md section 10). The schema file of Feature 3 is
extended, and this feature adds the test that validates a team record against it for a
completed trace, a trace with a failed tile and a cancelled trace.

### Prompts

Seven files under `tracer/prompts/team/`, each short, each naming its tools and when to use
each (spec FR-039). The walls prompt carries the rules of spec FR-040 word for word in
meaning: a wall goes where it is drawn; `snap_points` only on ends plainly on a grid line
or a cell's middle; `join_endpoints` on all walls; candidate chains followed along curves.
Prompts are tuned on real traces in steps 3 and 4 of the order of work, and each change is
recorded with the trace that caused it, as Feature 3 did.

## What this plan decides

| Spec left open, or says otherwise | Decided here | Why |
|-----------------------------------|--------------|-----|
| How phases are reported without a screen change (Assumptions) | Positions are brief, tiles, final check; the role is in the name and the phase is sent again when the role changes | The screen as built shows it correctly (research R3) |
| How a 1.0 screen is refused (OQ-1) | `changeable_geometry` in the start; kind `screen_too_old`, status 409 | Research R2 |
| Which limits a one-tile trace with the switch on is held to | The unsegmented ones | It is the same work (research R11) |
| How the failed-tile notice reaches the feed (FR-056) | A `reasoning` event with the backend's sentence | A tool-call line could be hidden by the checkbox |
| How role and tile are marked in the feed (FR-045) | A text prefix on notes and tool-call summaries; `by` on the new events | No new field for the screen to learn |
| Whether hand-over calls are feed lines | No; they are in the record, counted apart | They are the backend's, and would use the allowance |
| The names of an opened wall's pieces | `<wall>.1`, `<wall>.2` | Stable, readable in an overlay |
| Feature 3's look-before-commit rule | Not applied to the team | The reviewer replaces it (research R14) |
| The form of "told which ends are unconnected" (FR-019) | The answer to the walls role's first `done` | It needs no extra step when nothing is unconnected |
| The brief's steps | One call and its corrections; no toolbox | Spec Assumptions |
| A change naming an item the screen ignored as outside the grid | Passed over quietly | Otherwise the screen's own earlier decision would fail the trace |
| Where the record's schema lives | Feature 3's file, extended in place | One schema for one record |

## Testing

Tests come first for every piece of deterministic code, and every branch, error branches
included, has a test before the code that satisfies it.

| Kind | Where | What |
|------|-------|------|
| Unit, test-first | `tracer/tests/unit/` | Tiles; opening a wall; permissions, one case per cell of FR-026 and each refusal; checks; `MapItems`, each operation whole or not at all; the feed budget; `numbered_picture`; phase and `by` texts; the new settings and each check at start |
| Team, scripted turns | `tracer/tests/team/` | The order of conversations, unsegmented and segmented; what each is handed; tools outside a subset refused; send-back and the last round; a failed role, a failed reviewer, every tile failed; a seam; the final check; a model per role; candidates off |
| Service | `tracer/tests/api/` | Cancel during each of the five agents (spec SC-009); cap, time limit and dropped stream mid-tile; `screen_too_old`; the export's mark with and without a failed tile; the single agent selected |
| Guard | existing `tracer/tests/agent/` | Unchanged and passing: the single agent and its three recorded traces |
| Contract | `standin/tests/contract/`, run against both backends | 1.1.0: schemas, CR-011 to CR-016 |
| Record | `tracer/tests/contract/` | A team record validates against the schema; its counts add up (spec SC-013) |
| Stand-in | `standin/tests/unit/` | The new scripted events and their faults; the six old scenarios play as before |
| Screen, unit | `frontend/src/**/*.test.ts(x)` | The machine for each new event and each unknown identifier; preferences; messages; the marks; the switch |
| Screen, end to end | `frontend/e2e/` | `changes.spec.ts`; the switch in `us6`; the keyboard; performance at 2,000 feed lines. Run in every project at two points: when the screen work of the feature is complete, and at its end (T057); never at a task checkpoint |
| Live, on request | `tracer/tests/live/` | Unchanged |

No test is added for any width other than 1280 px.

## Order of work

Each step ends with the suites green and something that can be shown.

1. **Contract 1.1.0, stand-in, screen** (User Story 1 and the switch of User Story 3).
   Offline throughout. Ends with the `changes` scenario playing in the screen and the
   performance check at 2,000 lines.
2. **The tracer's pure parts**, test-first: tiles, opening, permissions, checks, items,
   feed budget, pictures, settings. And the move of the shared step out of the single
   agent's graph, guarded by its tests.
3. **The team, unsegmented** (User Story 2), from scripted turns; then the first real
   traces of the tavern and the castle with one model. **Checkpoint with the project
   owner**: the prompts and the step limit are set from these before going on.
4. **Segmentation** (User Story 3): tiles, seams, phases per tile; then the first real
   segmented traces. **Checkpoint**: tile size, overlap and the segmented limits.
5. **Stopping and failing** (User Story 4).
6. **Comparing** (User Story 5): the single agent by setting, candidates off, a model per
   role, the record.
7. **Results** (User Story 6), on the owner's request, with all three keys.

## Risks

| Risk | What is done about it |
|------|-----------------------|
| The team costs several times a single pass and may not trace better | That is the question of User Story 6. The checkpoints of steps 3 and 4 show cost and quality on two maps before the full matrix is paid for |
| Moving the shared step changes what the single agent sends, and its recordings stop replaying | The move is its own change, with the recordings as the guard; if a recording breaks, the move is wrong, not the recording |
| Walls do not meet across seams | The later tile sees the earlier walls drawn in and listed with exact ends, is told which ends are unconnected, and the final check looks for walls that stop at a seam. Merging in code stays out of scope |
| Models misread candidate labels on a dense tile | Research R9; the comparison with candidates off shows it; OQ-4 names the next step |
| The reviewer removes good items, or accepts everything | The record holds every removal with its reason and every acceptance; the results read them per trace |
| A map of many tiles runs into the cap before the last tile | The cap ends the trace keeping everything; the segmented cap is a setting, set at the checkpoint of step 4 |
| The screen slows with items that are replaced instead of only appended | Items stay memoised per object and keyed by identifier; the performance check runs with 2,000 items |

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| III: the user cannot pick a model per role in the screen | The owner put it out of scope; a role's model is a setting | A picker per role is five controls for a comparison only the owner makes |
| IV: geometry is not merged or deduplicated across seams by code | The spec forbids merging tiles after the fact and code that moves or removes items by itself | `combine_areas` would decide geometry without a model, and its known limit is to merge two real items into one |
| V: the tiles cannot be corrected by the user; grid origin as before | The spec gives the user the choice to segment and nothing more | Editing tiles is a screen of its own, outside the two changes the screen is allowed |
| VI: a failed tile is not retried on its own | The spec lets its remaining roles and the final check cover it | A retry doubles a tile's cost at the moment the trace is already in trouble; left for after the results |
| VII: the file embeds the working image | Carried over from Features 2 and 3 | As recorded there |
| VIII: prompts and graphs are judged by read results, not an evaluation run | The evaluation feature does not exist yet | Building it first would delay the feature whose results it is meant to score |
