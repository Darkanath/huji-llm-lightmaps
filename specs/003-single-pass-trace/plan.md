# Implementation Plan: Single-Pass Trace

**Branch**: `003-single-pass-trace` | **Date**: 2026-12-12 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/003-single-pass-trace/spec.md`

## Summary

A new service, `tracer/`, answers workspace contract 1.0.0 in place of the stand-in. It
checks and stores the map, proposes a grid from the toolbox's measurement, and on a
confirmed grid runs one LangGraph agent with the model the user chose. The model looks at the
map and its own drafts through a stated subset of the toolbox's tools and commits walls,
portals and light sources; each commit becomes contract events at once. Cancel, a dropped
stream and every limit stop the trace through one mechanism. The export is built and
validated by the toolbox. Every trace leaves a record on disk, and the same graph runs from
a command line.

**As closed on 2026-12-13**: the command line was not built, and four other tasks were
dropped or deferred by the project owner. What differs from this plan is in
[The Constitution Check again, on what was built](#the-constitution-check-again-on-what-was-built).

The spec and its clarifications define the behaviour. This plan adds the technical choices
of the planning prompt and of [research.md](research.md). Where the three disagree, see
[Differences from the planning prompt and the spec](#differences-from-the-planning-prompt-and-the-spec).

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**: FastAPI 0.167.0, Pydantic 2.14.4, Uvicorn 0.56.0, Pillow 13.0.0,
LangGraph 1.3.3, anthropic 2.20.0, openai 3.68.0, google-genai 3.9.0, mcp 2.3.0
(research R1)

**Storage**: no database. In memory: one map, one grid, one trace. On disk: images and
documents in the store shared with the toolbox (volume `lightmap-data`); trace records as
JSON Lines files (volume `lightmap-records`)

**Testing**: pytest with pytest-asyncio; httpx against the service under Uvicorn in the test
process; the stand-in's contract tests run as a subprocess against it; ruff and pyright
(strict) with the stand-in's settings

**Target Platform**: a Linux container under Docker Compose, CPU only

**Project Type**: web service with a command-line entry

**Performance Goals**: a trace stops within 2 seconds of a cancel, a limit or a dropped
stream; a committed item is on the stream in the same step it was committed

**Constraints**: no change to `frontend/`, to `contracts/workspace/v1/` or to `toolbox/`;
no code imported from `standin/` or `toolbox/`; the whole suite offline, with no key and at
no cost; keys from environment variables only

**Scale/Scope**: one user, one map, one trace at a time; at most 80 steps, 4 actions a
step, 2,000 committed items and 480 feed lines a trace with the placeholder settings

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Checked against constitution 2.0.0 before research and again after the design below. The
result was the same both times.

| Principle | Result | How |
|-----------|--------|-----|
| I. Container-First | Pass | `tracer` is its own container, in Python; it talks to the screen through workspace contract 1.0.0 and to the toolbox through tool contract 0.1.0 and the store layout; two declared volumes; one command starts the stack |
| II. No Model Training | Pass | Hosted models only; no weights, no GPU |
| III. Provider-Agnostic Models | Pass | Three adapters behind one interface; no provider named outside `adapters/`; a model is a configuration entry. One agent role, so one model per trace **satisfies** "a model for each agent role"; it is not a deviation |
| IV. Agents Propose, Code Decides | Pass | LangGraph with typed state; every answer of the model is checked against Pydantic shapes before any part is acted on; the grid rule, conversions, commit checks, cost and events are plain tested Python; the file is built by the toolbox, never by the model |
| V. Human-Overridable Pipeline | Deviation, recorded | The user's columns always win and the proposal never confirms itself. The grid origin cannot be corrected: carried over from Feature 2 (Complexity Tracking) |
| VI. Segment, Verify, Merge | Deviation, recorded | One pass over the whole map, no areas, no verification, by the project owner's decision for this feature (Complexity Tracking) |
| VII. Output Correctness | Deviation, recorded | Every file is validated by the toolbox before it is given; coordinates are in cells of the confirmed grid; an unconfirmed grid is never exported. The file embeds the working image, which is the original less a consented crop (Complexity Tracking) |
| VIII. Evaluation Is a Feature | Not yet applicable, recorded | The evaluation run does not exist. This feature provides what it needs: the command-line run and the trace record (Complexity Tracking) |
| IX. Observability and Cost Control | Pass | Every model call recorded with model, tokens, latency and cost, grouped by trace; a configured cap per trace that stops it cleanly and keeps what was committed |
| X. Secrets and Data | Pass | Keys from environment variables, held in memory by the adapters only; never logged, recorded or sent; the map leaves the machine only in calls to the chosen provider; records hold no image data |
| XI. Testing Discipline | Pass | Deterministic code test-first; agent nodes tested against recorded turns; the suite offline at no cost; contract tests for the workspace contract, and for this service's use of the toolbox's two contracts |
| XII. Simplicity | Pass | One new service, no database, no queue service, no checkpointer, no wrapper library; every dependency is justified in research R1 and R5 |
| XIII. Interface Quality | Pass | The screen is unchanged. Live progress and recoverable failures are the contract's, which this service implements. No check for any width is added |

**Gate result**: pass, with the four entries of Complexity Tracking.

### The Constitution Check again, on what was built

Run on 2026-12-13, when the feature was closed, against constitution 2.0.0 and the code as it
is. Only the principles whose result or grounds differ from the table above are listed; the
others stand as written.

| Principle | Result now | What differs from the check above |
|-----------|------------|-----------------------------------|
| III. Provider-Agnostic Models | Pass, now shown | All three adapters exist and each has traced real maps. A test holds that no file outside the provider adapters imports an SDK or names a provider or a model, and that a model added to the configuration alone is offered and traces (`tests/unit/test_provider_isolation.py`) |
| IV. Agents Propose, Code Decides | Pass | Two rules were added in code after the first real traces, neither planned here: a commit of walls or portals is refused unless its items were drawn and looked at first, and `finish` is accepted only in the last phase |
| VIII. Evaluation Is a Feature | Not yet applicable, as before; **less is handed on** | The check above says this feature provides the command-line run and the trace record. The command-line run was dropped (tasks T047, T048): the evaluation feature gets the record only, and will need its own way to run a trace without the screen. The prompts and the graph were changed during this feature (the look-first rule, five edits of the prompts on 2026-12-12, the `finish` rule) on the evidence of a few real traces read by a person (`docs/results/single-pass-baseline/`), not of an evaluation run: the deviation of Complexity Tracking, used more than once |
| IX. Observability and Cost Control | Pass, **with two gaps in the record** | Every model call is recorded with model, tokens, latency and cost, grouped by trace, and the cap stops a trace cleanly: as planned. Not as planned: no test validates a record against its schema (T045 dropped; the eight kept real records were checked by hand and are valid), and the service's own toolbox calls outside a step (the grid measurement, the export) have no line. The cost is an estimate from list prices, by the owner's decision of 2026-12-12 (T044 dropped) |
| X. Secrets and Data | Pass by construction, **tested more narrowly than planned** | Keys come from the environment and are held by the adapters only; a provider's failure carries none of its words. Tested: nothing a provider says and no key reaches an event, a response, a log or the record, through each of the three real adapters and for an unexpected error (`tests/agent/test_failures.py`); no committed recording holds anything shaped like a key. Not tested: the broad search of every log, record, response and event for a key, and of every record for image data (T046 dropped). The Google provider says that what is sent on its free tier is used to improve its products; no map was sent on that tier (`tracer/MODELS.md`) |
| XI. Testing Discipline | Pass | As planned, and for all three providers: one recorded real trace each, replayed from map to a valid export. The OpenAI and Google recordings were made from traces run in the screen, by a launcher that keeps each adapter turn, not by the recorder's own command; the Anthropic one was recorded again on 2026-12-13 after the `finish` rule. The suite runs with no key; access to the providers was not otherwise blocked when it was last run |
| XII. Simplicity | Pass | Less was built than planned: no command line |

Also not done, outside the principles: the search of the code for bare limits (T052, SC-019),
the walk through the quickstart on the real stack (T055), and the check of proposal quality
on the sample maps (T049 and T050, deferred, SC-021).

**Gate result, as built**: pass, with the four entries of Complexity Tracking, of which the
fourth now covers less (no command-line run for the evaluation feature).

## Project Structure

### Documentation (this feature)

```text
specs/003-single-pass-trace/
├── plan.md              # This file
├── research.md          # Phase 0: what was read and tried
├── data-model.md        # Phase 1: settings, state, actions, events, the record
├── quickstart.md        # Phase 1: how to run and check the feature
├── contracts/
│   ├── README.md                   # What this service consumes and what it exposes
│   ├── cli.md                      # The command-line entry
│   ├── model-actions.md            # The actions offered to the model
│   └── trace-record.schema.json    # The trace record
├── checklists/requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
tracer/                          # new; beside toolbox/ and standin/
├── Dockerfile
├── pyproject.toml               # the stand-in's ruff, pyright and pytest settings
├── uv.lock
├── MODELS.md                    # date and outcome of the last identifier check (FR-062)
├── prompts/
│   ├── system.md                # fixed for the whole trace
│   └── <one file per configured phase>.md
├── src/tracer/
│   ├── cli.py                   # serve, trace, contract
│   ├── config.py                # [tracer], [workspace], the toolbox's one shared limit
│   ├── fixed.py                 # values fixed on purpose, each with its reason
│   ├── clock.py                 # Clock: now, sleep, deadline
│   ├── contract/models.py       # generated from contracts/workspace/v1/
│   ├── api/
│   │   ├── app.py               # create_app(settings, environ, adapters, toolbox, clock)
│   │   ├── routes.py            # the eight requests
│   │   ├── stream.py            # the event stream and its quiet-interval comments
│   │   └── problems.py          # refusals by kind
│   ├── maps/
│   │   ├── images.py            # format, size and dimension checks; crop; reduce
│   │   ├── grid.py              # the grid rule
│   │   └── proposal.py          # columns from the toolbox's measurement
│   ├── store.py                 # the shared store, by its layout document
│   ├── toolbox.py               # the MCP client: one session, typed errors
│   ├── session.py               # the one map, grid and trace in memory
│   ├── trace/
│   │   ├── run.py               # TraceRun: the task, the one stop mechanism, endings
│   │   ├── calls.py             # the calls kept for the record; an ending and its cause
│   │   ├── events.py            # the queue; seq assigned here and nowhere else
│   │   ├── committed.py         # the committed items; the only way in is commit
│   │   ├── cost.py              # usage and prices to Decimal
│   │   ├── reasons.py           # the plain-language reason of each kind of failure
│   │   └── record.py            # the trace record
│   ├── agent/
│   │   ├── state.py             # the graph's typed state
│   │   ├── graph.py             # phases in order; each a loop
│   │   ├── actions.py           # the shapes the model may ask for
│   │   ├── toolbox_actions.py   # action to MCP call and back; cells to pixels
│   │   ├── commit.py            # the checks of FR-027
│   │   ├── terms.py             # door to portal, in one place
│   │   └── summaries.py         # request and outcome summaries for the feed
│   ├── adapters/
│   │   ├── base.py              # ModelAdapter, ModelRequest, ModelTurn, ProviderFailure
│   │   ├── registry.py          # adapter name to class; the one place providers are named
│   │   ├── anthropic.py
│   │   ├── openai.py
│   │   └── google.py
│   └── export.py                # assemble, validate, read the document
└── tests/
    ├── unit/                    # test-first: grid, images, proposal, commit, events,
    │                            # cost, config, summaries, terms, record, store
    ├── agent/                   # the graph against hand-written and recorded turns
    ├── api/                     # the service under Uvicorn: stream, cancel, endings, export
    ├── contract/                # the stand-in's suite run against this service;
    │                            # MCP inputs against the toolbox's committed schemas;
    │                            # the store layout; the record against its schema
    ├── live/                    # marked: real providers, run on request only
    ├── replay/                  # the replay adapter and scripted model; tests only
    └── recordings/              # committed recorded traces, one per provider

compose.yaml                     # adds tracer and the records volume; standin gets a profile
compose.dev.yaml                 # tracer as the developer's user; records under ./data
config/lightmaps.toml            # adds [tracer]
.env.example                     # the three key variables, empty
README.md                        # how to start either backend
```

**Structure Decision**: one new project, `tracer/`, shaped like `standin/` (a `src` layout,
uv, the same lint and type settings). `frontend/`, `contracts/workspace/v1/`, `toolbox/` and
`standin/` are not changed, except that `standin` gains a profile in `compose.yaml`.

## Design

### Containers

| Service | Image | Network | Volumes | Starts with |
|---------|-------|---------|---------|-------------|
| `toolbox` | unchanged | `toolbox:8000` | `lightmap-data:/data`, `./config:/config:ro` | always |
| `tracer` | `./tracer` | alias `backend`, port 8000 | `lightmap-data:/data`, `lightmap-records:/records`, `./config:/config:ro` | `docker compose up` |
| `standin` | unchanged | alias `backend`, port 8000 | `./config:/config:ro` | profile `standin`, or named on the command line |
| `frontend` | unchanged | published 8080 | none | always |

- `tracer` waits for the toolbox to be healthy and is itself healthy when
  `GET /api/v1/settings` answers, as the stand-in is.
- Keys reach `tracer` from a git-ignored `.env` at the repository root through
  `env_file` (optional, so the stack starts without it). `.env.example` is committed.
- `tracer` runs as uid 10001, the toolbox's user, so both can write the store (research R7).
- The stand-in and the real backend never run together (research R10).

### Configuration

A new table, `[tracer]`, in `config/lightmaps.toml`. `[workspace]` and the toolbox's
`max_input_image_px` are read unchanged. Every setting is required, none has a default in
code, and an unknown, malformed or inconsistent one stops the service naming it. The full
list, with placeholder values and the consistency checks, is in
[data-model.md](data-model.md), section 1. The API keys are the only thing not in the file:
the file holds the *name* of each provider's variable.

### Map and grid

- The image checks, the grid rule and the refusals are this service's own code, written
  test-first against `contracts/workspace/v1/examples/grid-cases.json` and proven equal to
  the stand-in's by the stand-in's contract tests.
- On submit, the original is written to the store. The grid proposal calls `propose_grids`
  on it and takes the first proposal: `source` gives Detected or Estimated; the columns are
  the usable number whose cell size is nearest the measured one (FR-012); `found: false`, an
  error or an unreachable toolbox gives "not available" with a reason. No model is called.
- The measurement is kept with the map for the trace record (FR-083): cell size, origin,
  and the origin reduced modulo the cell size, since a grid measured one whole cell in from
  the corner is aligned with the corner.
- On confirm, the working image is made from the original and written to the store. Its
  identifier, and the grid `{cell_size_px, origin (0, 0), source "given", confirmed true}`,
  are what every toolbox call of the trace is given.

### The agent

**State** (typed, explicit; data-model.md section 3): the phase index, the step count, the
conversation as an append-only list, the last answer awaiting action, and whether the model
has declared the pass finished. What is not state for routing lives in the trace's
`TraceRun`: the event queue, the committed items, the cost, the record.

**Graph**:

```text
START → enter_phase → call_model → act ─┬─→ call_model          (more to do in this phase)
                          ▲             ├─→ enter_phase         (the model ended the phase)
                          └─ correction └─→ END                 (the model said it is finished)
```

As built (T022): a node that finds the trace must end (a limit, the cap, a failure) calls
`Agent.halt(ending)`, which decides the trace's ending and leaves the graph by an exception;
there is no `stop` node. A stop from outside cancels the task that runs the graph. Both go
through the one decision of `TraceRun`, where the first wins. A correction is the edge from
`act` back to `call_model` and counts as a step, so the step limit bounds every model call.

- `enter_phase` emits `phase_started` and appends the phase's prompt file as a message.
- `call_model` counts a step, checks the limits, calls the adapter through
  `call_with_retries` (`adapters/retry.py`), records
  the call and its cost, and checks the cap. When the cap is reached the answer of that call is
  not acted on.
- `act` checks the answer's shape; if it fails, appends what was wrong and returns to
  `call_model` as a correction, up to the configured number. Otherwise it carries out the
  actions in order, appends each result, and emits the feed lines and placed items.
- The phases are those of the configuration, in order. "End the phase" moves to the next;
  in the last phase it is refused with a hint to finish. "Finished" is accepted in the
  last phase only (FR-031); in an earlier phase it is refused with a hint to end the phase
  first, and the rest of the answer is carried out. A phase is reported only when it is
  entered, so a completed trace has entered every phase (FR-035).
- Phases describe and do not restrict: every action is offered in every phase.

**Prompts** are files: `prompts/system.md`, fixed for the trace, and one file per phase,
named in the configuration beside the phase's display name. The system prompt and the tool
list never change within a trace (research R4), so a phase's prompt is a message, not a new
system prompt.

### Actions

The shapes are in [contracts/model-actions.md](contracts/model-actions.md). Two kinds:

1. **Toolbox actions**, eight of the fourteen tools: `crop_region`, `overlay_grid`,
   `overlay_geometry`, `convert_points`, `snap_points`, `detect_segments`, `merge_segments`,
   `join_endpoints`. Not offered: `propose_grids` (the grid is confirmed), `clip_geometry`,
   `translate_geometry`, `combine_areas` (areas are out of scope), `assemble_uvtt`,
   `validate_uvtt` (the export is the backend's).
2. **The backend's own**: `commit_walls`, `commit_portals`, `commit_lights`, each taking a
   batch; `end_phase`; `finish`.

What the model-facing shape of a toolbox action changes, all in `toolbox_actions.py`:

- No `grid` and no `image_id`: the backend supplies the confirmed grid and the working
  image on every call (FR-024). The model cannot name a stored file.
- Regions are in grid cells and are converted to pixels by the backend.
- "portals" where the toolbox says "doors", translated both ways by `terms.py`.
- A light source has no range: the backend fills it from the configuration when drawing a
  preview and when exporting.
- A draft named like a committed item, in a preview that draws the committed items too, is
  refused by the backend before the toolbox is called, with an error of the same five fields:
  the toolbox would only say that an identifier is used twice.
- Every action has a required `note`: one short sentence on what the model is doing. The
  first note among a step's toolbox actions and commits is that step's note line in the feed
  (research R4); the note of `end_phase` or `finish` is never shown.

**Every picture lets the model read cell coordinates without counting** (research R8):

- The first view of the whole working image is made by this service (`maps/images.py`):
  reduced to the configured size, drawn with the confirmed grid, and with column and row
  numbers along its four edges in a margin outside the map. Lines are numbered from 0 at
  the top-left corner, so a number is the coordinate the model commits. When cells are too
  narrow for a number each, every 2nd, 5th or 10th line is numbered and drawn darker.
- For a closer view or an overlay returned by the toolbox, the result given to the model
  states the range of cells the picture covers: "This picture shows columns a to b and rows
  c to d", taken from the `region` the tool reports, divided by the cell size. The same
  sentence gives the picture's size in cells, so a position can be read as a fraction.
- The numbered view is only ever shown to the model. It is not stored as the working image,
  not sent to the screen and not exported.

A test builds every MCP input this module can produce and validates it against the
toolbox's committed schemas in `toolbox/contracts/schemas/`, so a change of the tool
contract is caught here without importing toolbox code.

### Drafts never reach the screen or the export

A draft has no place in the backend. It exists only as an argument the model sends to a
toolbox action (`merge_segments`, `join_endpoints`, `snap_points`, `overlay_geometry`) and as
the result it gets back, both inside the conversation. The backend keeps no list of drafts.

- `trace/committed.py` holds the committed items. Its one method that adds items is called
  only by `agent/commit.py`, after the checks of FR-027, and it is that method which puts
  the `wall_placed`, `portal_placed` and `light_placed` events on the queue.
- `export.py` reads `committed.py` and nothing else.
- So the screen and the export see an item only if `commit` accepted it. Two tests hold
  this: one runs a trace whose model drafts, previews and never commits, and expects no
  placed event and "nothing to export"; one asserts that the adding method has exactly one
  caller in the source tree.

### Events, endings and limits

- **One queue per trace**, in `trace/events.py`. `emit()` assigns `seq`, validates the event
  against the generated contract model and appends it. Nothing else creates an event.
- **The stream route** refuses a second opening, starts the trace's task on the first, and
  then reads the queue: an event when there is one, a comment line when the configured
  interval has passed without one. The route returns the
  response itself, so the framework's own keep-alive is not in use (research R9, settled).
- **The agent starts when the stream is opened** (FR-020), not when the trace is started.
- **One stop mechanism**, `TraceRun.stop(ending)`: the first call records the ending and
  cancels the task that runs the graph, which abandons a model call or a toolbox call in
  flight (research R3, R6). The runner catches the cancellation, emits the one ending
  event, and writes the record. Later calls change nothing.

| What happens | Who calls `stop` | Ending |
|--------------|------------------|--------|
| Cancel request | the cancel route | cancelled |
| The reader goes away | the stream route, on its own cancellation | cancelled (no event can be sent; the record is written) |
| Cost has reached the cap | `call_model`, after a call | capped |
| Step limit, most committed items | `call_model`, `commit` | failed, `invalid_model_output` |
| Limit on total time | a deadline set on the clock when the agent starts | failed, `invalid_model_output` |
| Provider error or timeout after retries, key not accepted, refusal | `call_model` | failed, `provider_error` or `provider_unavailable` |
| Output unusable after corrections | `act` | failed, `invalid_model_output` |
| Toolbox unreachable or timed out; any unexpected error | `act`, the runner | failed, `internal_error` |
| The model declares the pass finished | the graph ends | completed |

- **Reasons** are fixed sentences in `trace/reasons.py`, one per cause, with the configured
  limit put in where there is one. An exception's text is logged without the request or its
  headers and is never put in an event, a response or the record.
- **Retries**: a provider failure is classed by the adapter as *unavailable* (timeout,
  connection, rate limit, server error; retried up to the setting), *rejected* (the key or
  the request was not accepted; not retried) or *refused* (not retried). Before each retry
  the configured pause (`provider_retry_pause_seconds`, 5 by default) is waited on the
  injected clock; a stop abandons the pause as it abandons a call. The provider's own
  Retry-After is not carried. This is `call_with_retries` in `adapters/retry.py`, which tells
  its caller of every failed call so that each is recorded (FR-067).

### Reasoning and effort

- `provider_reasoning` (FR-085): one setting for all models, off by default. On, the
  adapters ask for a summary and the first of a step becomes a reasoning line. Off, no
  summary is asked for.
- `effort`, per model: the level each adapter passes in its provider's own parameter. This
  is the setting that moves cost (research R4). Placeholder `low` for every model, to be set
  from the numbers of step 2. Thinking is not disabled outright on the models that allow
  it: on current Claude models that route is documented to produce tool calls written as
  text.

**The numbers of step 2 (T034, 2026-12-12).** Nine real traces, 2.61 USD in all; the table is
in `docs/results/single-pass-baseline/`.

- Effort, set from them: `claude-sonnet` is `high` and `claude-opus` is `medium`.
  `claude-haiku` has not been traced and its effort is not changed.
- Sonnet at medium shortcut the tavern sample map in four traces out of four: the whole map
  drafted in one answer from the first picture, no portal placed, walls drawn through the
  doors. It traced the castle map properly once. Sonnet at high and Opus at medium traced
  the tavern part by part and placed its portals.
- No trace used `detect_segments`, `snap_points`, `merge_segments`, `join_endpoints`,
  `overlay_grid` or `convert_points`: only `crop_region` and `overlay_geometry` were called.
- The limits stay as they are (80 steps, 600 seconds, 1.00 USD): the longest trace took 200
  seconds, the most steps were 16 and the dearest trace cost 0.64 USD.

### Cost

After each model call the adapter's usage, as four counts (input, cached input, cache write,
output), is priced with the model's configured prices, in `Decimal`, per million tokens
(research R13). The sum is compared with the cap after every call; at or above it, no
further call is made.

The cost is an estimate (FR-066): reported tokens times configured list prices. A provider's
higher price for a very long prompt is not modelled, and no setting for it exists. The price
check is reduced to confirming each model's input and output price against its pricing page,
at T032 for Anthropic and T042 for OpenAI and Google; the cached and cache-write prices stay
as configured.

### Export

`export.py` builds the toolbox's geometry from the committed items (portals as doors with
the configured state; light sources with the configured range, colour and intensity), calls
`assemble_uvtt` with the working image's identifier and the confirmed grid, calls
`validate_uvtt` on the result, and only on `valid: true` reads the document from the store
and returns it with the completeness header. Anything else is `export_unavailable`. The
backend never builds or edits the file. It is built on request, so a restart of the toolbox
between trace and download costs nothing.

### Records and the command line

- The record's shape is [contracts/trace-record.schema.json](contracts/trace-record.schema.json):
  JSON Lines, written once when the trace ends, however it ends, to
  `<records>/<UTC time>-<trace id>.jsonl` by a temporary file and a rename. A failure to
  write is logged and changes nothing else.
- **Not built** (dropped by the project owner on 2026-12-13): `tracer trace`
  ([contracts/cli.md](contracts/cli.md)) runs the same `TraceRun` with no
  HTTP layer: the same checks, grid rule, graph, limits, export and record. It prints each
  step's duration as it goes, which is how the numbers asked for in step 2 are read.

### Requirements this plan decides

| Spec left open | Decided here |
|----------------|--------------|
| How the move from one phase to the next is decided (Assumptions) | By the model's `end_phase` action, one phase at a time; `finish` is accepted only in the last phase |
| Where a note comes from | The required `note` of each action; the first among a step's toolbox actions and commits is shown, never that of `end_phase` or `finish` |
| The stated subset of the toolbox (FR-023) | The eight tools above |
| How a discounted kind of token is priced (Assumptions) | Four prices per model; a second set above a prompt-length threshold is not modelled (the cost is an estimate) |
| The record's form (FR-070) | JSON Lines with OpenTelemetry's attribute names where they exist |
| What the model is shown for a large map | The whole working image reduced to the configured size, with the grid and numbered edges, then closer views with their range of cells stated |
| The exit status of the command (FR-075) | 0 completed, 2 refused before any model call, 3 cancelled, 4 failed, 5 stopped at the cap |
| The reported measured offset (FR-083) | The raw origin, and the origin modulo the cell size |

## Testing

Proportionate: each behaviour of the spec has one test at the cheapest level that can show
it, not one at every level.

| Level | What | How |
|-------|------|-----|
| Unit, test-first | The grid rule (the shared grid cases), image checks, the numbered view's layout and the stated range of cells, the proposal's columns, commit checks, event numbering, cost arithmetic, every configuration check, the translation to contract events, door and portal, summaries, the store layout, the record | Plain pytest; the test exists and fails first |
| Agent | The graph: phases in order, corrections, each limit, the cap, each cause of failure | The replay adapter with hand-written turns; from step 3 also the recorded traces; a fake toolbox behind the client's interface |
| Service | The stream, the agent starting on open, cancel during a model call, a dropped stream, quiet-interval comments, the total time limit, export | The app under Uvicorn in the test process, read with httpx; an injected clock for everything that waits |
| Contract | The stand-in's contract tests, unchanged, against this service; MCP inputs against the toolbox's committed schemas; a round trip through the real toolbox started from its own project | research R11 |
| Recorded | One real trace per provider from map to valid export (FR-079) | Recorded once with a key, committed after a scan for keys, replayed offline |
| Live, marked | The check of the eight identifiers (FR-062); one short real call per provider | `pytest -m live`, never by default |

- **Replay is test code** (FR-084). The replay adapter and the scripted model live under
  `tests/replay/`, outside the installed package. `create_app` takes its adapters as an
  argument, and the only caller in the package, `cli.py`, passes the registry's three. A
  test asserts that the package's source has no reference to replay, and that no setting,
  environment variable, compose file or command-line option names it.
- **Recordings** hold the provider-neutral turns the adapter returned, not raw HTTP, so
  they hold no header and no key. A test scans every committed recording for anything
  shaped like a key and for the test key value (SC-013).
- **Keys in tests**: every provider's variable is set to a recognisable fake value; the
  suite ends with a search of logs, records, responses and events for it.
- No test for any screen width; no change to `frontend/`; the screen's end-to-end suite
  keeps running against the stand-in only.

## Order of work

Coarse on purpose; the task list should stay well under 80 tasks.

1. **Walking skeleton, proven by tests only.** The service answers the whole contract in
   process with hand-written model turns: settings, map, grid, proposal, trace with events,
   cancel, export through the real toolbox. The stand-in's contract tests pass against it.
   *Reported*: tests run and skipped, and any that depends on the stand-in (OQ-4).
2. **Anthropic for real**, end to end, in the existing screen on a real map.
   **Stop here** for the project owner to import the file into Roll20 before anything else
   is built. *Reported*: the duration of each step, the number of steps, the total time
   against the 10-minute limit, and the cost, so the placeholder limits can be set from real
   numbers; the identifier check for the three Claude models.
3. **Record that trace** for the tests. Then cancel, each failure, the cap, the time limit
   and a dropped stream.
4. **OpenAI and Google**, each with its recorded trace and identifier check.
5. **Records and the command line**, complete: the record's schema test, the exit
   statuses. Cost stays the estimate of step 1.
6. **Grid proposal quality** on the maps without a visible grid.

## Risks

| Risk | What limits it |
|------|----------------|
| A real trace does not fit in 10 minutes, 80 steps or the cap | Step 2 measures before anything else is built; all three are settings |
| A model places geometry poorly | Out of this feature's criteria (the evaluation feature measures it); step 2's Roll20 check shows whether the result is usable at all |
| A provider changes a model or an SDK | Versions pinned; identifiers and prices are configuration; the live check names what broke |
| The history grows until a request is refused or costly | The step limit, the image size setting, prompt caching. The cost shown is an estimate and does not model a provider's higher price for a very long prompt |
| The stand-in and the real backend are started together | They share one alias; the README and quickstart say to stop one first |
| Most cancel tests of the stand-in's suite are skipped against another backend | This service has its own cancel, drop and pacing tests |
| The Google adapter is built on the newer Interactions API | Run once at T041 with `gemini-4-hydrogen`; what no live call has shown yet is listed in research R15 |

## Differences from the planning prompt and the spec

The spec wins where they conflict. These are the points to know about.

| # | Point | What the plan does |
|---|-------|--------------------|
| 1 | **FR-085 and money.** The spec's switch for provider reasoning was chosen "so that tokens and money are not spent on it". Research found that a reasoning summary costs nothing extra on any of the three providers, and that reasoning itself cannot be turned off on most of the eight models | The switch is built as the spec says (summaries off by default). A second setting, `effort` per model, is added, because that is what changes cost. Nothing in the spec is contradicted, but its stated reason does not hold as written |
| 2 | **"Prompts ... one per phase."** The current Claude models may reject a request whose system prompt changed after a thinking block was produced | One fixed system prompt, and one prompt file per phase appended as a message |
| 3 | **"Receive text, reasoning, tool requests and usage."** Text between tool calls is not reliably returned by current Claude models | The note is an argument of every action. The adapters still return text; it is not what the feed shows |
| 4 | **"Called through MCP, with the confirmed grid supplied."** | Done, and in addition the model names regions in cells, not pixels; the backend converts. The model never handles a pixel of a reduced picture |
| 5 | **FR-066, "tokens in and out".** | Four prices per model (input, cached input, cache write, output), as the spec's Assumptions allow. Without the cached price the cost shown would be several times too high for a long trace. It remains an estimate: prices above a prompt-length threshold are not modelled |
| 6 | **"Compose profiles choose the real backend or the stand-in."** | Only the stand-in has a profile; the real backend starts by default. The end-to-end scripts run unchanged, but from a stopped stack |
| 7 | **"The stand-in's contract tests run against this service ... through CONTRACT_BASE_URL."** | Done. By the suite's own code, every test that chooses a scenario or a duration is then skipped, which is most of the cancel tests. This service tests those behaviours itself |
| 8 | **"Each at its latest available version."** | OpenAI's latest differs by tier: `gpt-6-luna`, `gpt-6.1-terra`, `gpt-6.2-sol`. All eight identifiers are verified against documentation only until a key is used |
| 9 | **"Under a mounted data folder."** | A named volume by default, because the service must run as the toolbox's user to write the store; under `compose.dev.yaml` the records are in `./data/records` as the developer's own files |
| 10 | **The toolbox** | Needs no change. In tests it is started from its own environment by a launcher, because `toolbox serve` listens on a fixed port |
| 11 | **Timeouts against the 10-minute limit.** A model call may take 120 seconds and be retried twice, with a pause of 5 seconds before each retry: 370 seconds at worst for one step | The total limit, 600 seconds by default, ends the trace first and leaves room for a step that uses every retry. No startup rule compares them; the values are still set from the numbers of step 2 |

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| Principle VI: one pass over the whole map, no areas, no verification, no retry of a part | The project owner's decision for this feature: a single agent is the baseline the later multi-agent feature is compared with, and the smallest thing that produces a real export | Splitting, verifying and merging is the next feature; building it first would leave nothing to compare it with and no end-to-end path to test it on |
| Principle VII: the file embeds the working image, not the original, when the user consented to a crop | The contract's grid rule (Feature 2) removes the partial cells at the right and bottom so that the map is a whole number of square cells; the format states the map's size in cells | Embedding the original would make the image and the stated map size disagree, which the toolbox's validation refuses and a virtual tabletop misaligns. Without a crop the original is embedded unchanged |
| Principle V: the grid origin cannot be corrected by the user | Carried over from Feature 2: the contract has no origin, and the screen has no control for one | Adding it is a minor version of the contract and a change to the screen, both excluded from this feature. The measured offset is written to the trace record (FR-083) so a misaligned grid can be seen afterwards |
| Principle VIII and the quality gate "a change to a prompt or an agent graph MUST include the evaluation results from before and after" | The evaluation run does not exist yet; this feature writes the first prompts and the first graph, so there is no "before" | Building evaluation first is not possible without a trace to evaluate. This feature delivers what evaluation needs (the command-line run, the record); the gate applies from the evaluation feature on |
