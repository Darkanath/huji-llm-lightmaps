# Implementation Plan: UI Workspace

**Branch**: `002-ui-workspace` | **Date**: 2026-12-10 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/002-ui-workspace/spec.md`

## Summary

Build the workspace screen, the design system, the backend contract and a stand-in backend,
as two new containers beside the toolbox:

- **frontend**: a React and TypeScript screen, built with Vite and served by nginx, which
  also passes `/api` to the backend so the browser sees one origin.
- **standin**: a FastAPI service that follows the contract and plays one of six scenarios
  from data files. Feature 3 puts the real service at the same address.

The contract is written first and exists once, in `contracts/workspace/v1/`: an OpenAPI
document for the eight requests and JSON Schemas for bodies and trace events. Both sides
generate their types from it. The screen is built from the inside out: design tokens, shared
components, then two pure modules written test-first (the grid calculation and the trace
state machine), then the screen itself.

Research ([research.md](research.md)) checked every version against its registry on
2026-12-10, tried the toolchain, both generators and the event stream in scratch
projects, and read the six screenshots in `docs/design/` against the specification. It found one conflict between the planning prompt and the specification, listed
under [Differences from the planning prompt](#differences-from-the-planning-prompt).

## Technical Context

**Language/Version**: TypeScript 7.0.2 (frontend); Python 3.12 (stand-in)

**Primary Dependencies**: React 19.3.1, Vite 8.4.2, nginx 1.30.9; FastAPI 0.167.0, Pydantic
2.14.4, Uvicorn 0.56.0, Pillow 13.0.0. Full list with roles in research R1.

**Storage**: none. The stand-in holds one map and one trace in memory. The browser keeps
three preferences in its own storage.

**Testing**: Vitest 5.1.2 with React Testing Library 16.3.3; pytest 9.2.0; Playwright 1.65.2
with axe 4.14.1 against the running containers.

**Target Platform**: Linux containers under Docker Compose, CPU only. The screen runs in
current desktop browsers at 1280 pixels wide and more (laptop width only; tablet and other
widths are out of scope from 2026-12-12).

**Project Type**: web application: one frontend container, one backend container.

**Performance Goals**: grid overlay follows a changed value within 200 ms on an 8,192 pixel
map (SC-006); a placed item is drawn within 1 second (SC-007); a cancel is shown within 2
seconds (SC-008); with 2,000 items and 500 feed lines, typing and layer switches update
within 200 ms and no frame of a feed scroll exceeds 100 ms (SC-007).

**Constraints**: runs offline with no API key (SC-002); no limit, default, model name or
phase name in code (SC-015); the screen refers to the contract only (SC-014); text contrast
at least 4.5 to 1 in both themes (SC-012); keyboard operable throughout (SC-011).

**Scale/Scope**: one screen, 13 shared components, 8 requests, 10 event types, 6 scenarios,
one user at a time, a single developer.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Checked against constitution v1.2.0 before research and again after the design below; the re-check of T122 is against v2.0.0 (Principle XIII narrowed to laptop width, 2026-12-12).
Result both times: **pass, with one recorded deviation** (Principle V, grid origin; see
Complexity Tracking).

| Principle | Status | How this plan meets it |
|-----------|--------|------------------------|
| I. Container-First Architecture | Pass | Two new containers, each started by the one `docker compose up`. One frontend container, React and TypeScript. The backend is Python. They communicate only through the versioned contract in `contracts/workspace/v1/`. No code is shared: each side generates its own types from the contract. No volume is shared. |
| II. No Model Training | Pass | No model is called, shipped or downloaded. |
| III. Provider-Agnostic Models | **Satisfied** | The three providers and their models reach the screen as data from the backend; the screen holds no provider name and no model name. The user picks the model in the UI. This feature has one agent role, so one model per trace is "a model for each agent role"; it is not a deviation (spec, Clarifications). Adding a model is a line in the shared configuration. The adapter layer belongs to Feature 3. |
| IV. Agents Propose, Code Decides | Pass | No agent in this feature. The grid calculation is deterministic and written test-first. The backend's Python implementation is the one whose answer is final (CR-002); the screen's TypeScript implementation exists for the live overlay, and both are tested against the same file of cases. No LLM writes the output file. |
| V. Human-Overridable Pipeline | **Deviation** | Grid size: the proposal is only a suggestion, the user's value always wins and is never overwritten (FR-030, FR-031). Stage results are visible: the overlay, the feed, the geometry as it is placed. **Grid origin cannot be corrected**: it is fixed at the top-left corner in this feature. Recorded in Complexity Tracking, as agreed in the specification's clarifications. Area segmentation does not exist yet. |
| VI. Segment, Verify, Merge | Not applicable | One trace over the whole map. Areas arrive with a later feature. |
| VII. Output Correctness | **Satisfied** | The only file the stand-in gives is a fixed sample produced by the toolbox, and a test runs the toolbox's own validation on it (FR-092, research R15). The contract forbids any backend from giving an invalid file (CR-009). The export is refused when nothing was placed. The screen never builds a file (FR-057). The screen says the sample does not contain the geometry on the map, and marks it simulated (FR-058). A trace cannot start before the user confirms the grid (FR-032). |
| VIII. Evaluation Is a Feature | Not applicable | No prompt and no agent graph. |
| IX. Observability and Cost Control | Not applicable to LLM tracing | No LLM call. The contract carries what the principle will need shown: cost on every ending event, and a distinct ending for a trace stopped at the cap, with what was placed kept. |
| X. Secrets and Data | Pass | The contract carries only whether a key is present (CR-008). The screen has no field for a key. The stand-in reads no key. Maps stay in the stand-in's memory and the browser; fonts are served locally; the page makes no request to any other origin, enforced by a content security policy and checked by a test. |
| XI. Testing Discipline | Pass | The grid module, the state machine, the preference module and the stand-in's grid and scenario player are written test-first. Contract tests cover the one inter-container interface from both sides. The suite runs offline with no key. |
| XII. Simplicity | Pass | Two containers, both required by the specification. No router, no state library, no component library, no CSS framework, no database. Every dependency beyond the owner's list is justified below. |
| XIII. Interface Quality | Pass | This feature defines the design system, which closes the deviation recorded in Feature 1's plan. Progress, in-place recovery, keyboard operation and laptop width (1280 px and wider; constitution 2.0.0) are requirements here and are tested. No style exists outside the tokens. |

### Re-check against what was built (T122, 2026-12-12)

Run again against the code of the last commit of feature 002, principle by principle, with
the plan's own claims as the questions. Result: **pass, with the one recorded deviation
(Principle V, grid origin; Complexity Tracking)**. Nothing else is a deviation. Four
differences between the plan's text and what was built are recorded here; none changes a
status.

| Principle | Re-check | Result |
|-----------|----------|--------|
| I | `compose.yaml` has the stand-in and the frontend added to the toolbox; one `docker compose up` starts them; they meet only on the network alias `backend` and the `/api/v1` contract; each generates its types from the contract; the stand-in mounts no volume. `config/` is mounted read-only into every service: the shared configuration the specification asks for (FR-085), not shared state | Pass |
| II | No model is called or shipped | Pass |
| III | No provider, model or phase name in `frontend/src` or `standin/src`, by `no-fixed-values.test.ts` and the hand audit of T119; names come from `config/lightmaps.toml` and the scenario files | Satisfied |
| IV | The grid rule is written in both languages and both suites read the one file of cases; no agent exists | Pass |
| V | Grid size is never overwritten by the proposal; the overlay, the feed and the geometry are visible as they are made; the grid origin cannot be corrected | Deviation, as recorded |
| VI, VIII | Not applicable | Not applicable |
| VII | The export is a fixed sample; the toolbox's own validation passes on it (`toolbox/tests/contract/test_standin_sample.py`, in the toolbox suite); the screen builds no file; a trace cannot start before the grid is confirmed | Satisfied |
| IX | The contract carries cost on every ending event and a distinct ending for the cap | Not applicable to LLM tracing |
| X | The contract carries only whether a key is present; no field for a key; no key in either container; the content security policy of `frontend/nginx.conf` and the end-to-end test that blocks every other address (T110) | Pass, see difference 3 |
| XI | Tests were written first for the grid module, the machine, preferences, the stand-in's configuration, grid and player; after the Phase 6 checkpoint also for every error branch. The suite runs offline with no key | Pass |
| XII | Two containers. Dependencies compared with `package.json` and `pyproject.toml` | Pass, see difference 1 |
| XIII | The design system is documented and its documentation is tested against the code (`design-system-doc.test.ts`); no style outside the tokens (`no-fixed-values.test.ts`); every value without a unit is named in `data-model.md` section 5 (`fixed-values-listed.test.ts`); the keyboard-only run and the axe checks are end-to-end tests at 1280 px. The by-hand checks are T121 | Pass; T121 is the owner's |

**Differences between this plan's text and what was built.**

1. *Development tools.* `ruff` 0.17.6 and `pyright` 1.1.414 are dev dependencies of the
   stand-in, as of the toolbox, and are in research R1 ("Implied") but not in the table of
   dependencies above. `typescript`, `vite`, `vitest`, the React types and `@types/node` are
   likewise the owner's stack and not in that table. No dependency exists that research R1
   does not list. Principle XII is met.
2. *A scan that the plan did not describe.* Plan "Testing" says that no style exists outside
   the tokens, which `no-fixed-values.test.ts` checks for sizes with a unit. It did not
   check numbers without one; `fixed-values-listed.test.ts` and
   `standin/tests/unit/test_fixed_values.py` now do (T119), and `data-model.md` section 5
   lists 25 values it had not. SC-015 said "traced to the shared configuration or to the
   contract"; section 5 is neither. The owner amended SC-015 on 2026-12-12 to name the
   "Fixed on purpose" list as a third source.
3. *The content security policy allows inline style attributes.* `frontend/nginx.conf`
   has `style-src-attr 'unsafe-inline'`, which this plan did not mention: the screen sets a
   few styles by attribute (the progress bar's fraction, the map's view) and a style
   attribute cannot be given a hash. Scripts, style elements, images, frames, objects and
   every other origin stay forbidden (`default-src 'self'`; images from `self` and `blob:`).
   No `unsafe-eval` and no `unsafe-inline` for scripts, as the plan required. Not a
   deviation from Principle X.
4. *The test that blocks other addresses is the offline proof.* T110's run was made with the
   stand-in on an isolated network and the browser held to the local address by a guard in
   the tests, not with the machine's link down (tasks.md T110; accepted at the Phase 9
   checkpoint).
5. *The thinking feed is step 5 of the panel.* The plan put it in the status area, beneath
   the map; at the owner's request (2026-12-12) it is the fifth step, "Tracing", below Export,
   open beside the accordion. FR-002 and FR-005 are amended. One consequence is open: at the
   panel's width the 5,000-line stress test did not finish its scroll, so the stress trace is
   500 lines and SC-007 claims that size ("Deferred to project end").
6. *Laptop width only.* constitution 2.0.0 (2026-12-12) narrows Principle XIII to 1280 px and
   wider. The end-to-end suite is two projects (1280 px dark and light). The drawer layout is
   left in the code, working and untested. The Constitution Check above, and its row for
   Principle XIII, are read against 2.0.0.

**Dependencies beyond the project owner's list** (Principle XII requires each to be justified):

| Dependency | Why it is needed | Simpler alternative rejected because |
|------------|------------------|--------------------------------------|
| json-schema-to-typescript (dev) | The owner requires the TypeScript types to be generated from the contract | The generator the owner might expect, openapi-typescript, does not run with TypeScript 7 (research R2) |
| ajv (dev) | Generates the screen's event validator from the schema, and checks the recorded sequences in tests | Hand-written checks would be the contract written twice. Running Ajv in the browser would need `unsafe-eval` |
| oxlint (dev) | Enforces the React hooks rules (rules of hooks, exhaustive effect dependencies) as errors, and catches accessibility mistakes at lint time; both hook rules confirmed working in 1.97.0 (research R3) | ESLint needs four packages and does not support TypeScript 7 (research R3) |
| jsdom, @testing-library/dom, @testing-library/user-event (dev) | Required for React Testing Library to run and to press keys | None: without them the owner's component tests cannot run |
| @fontsource-variable/inter, @fontsource-variable/space-grotesk | Serve the owner's two typefaces from the container | A link to a font service fails offline and sends a request to a third party |
| uvicorn | FastAPI needs a server to run under | None |
| pillow | The stand-in must apply the real limits to real files (FR-079): recognise the format, read the size, crop | Reading image headers by hand for three formats is more code and less correct |
| datamodel-code-generator (dev) | The owner requires the Pydantic models to be generated from the contract | Hand-written models would be the contract written twice |
| jsonschema (dev) | Contract tests validate responses and events against the schemas | None that validates JSON Schema 2020-12 |
| httpx (dev) | FastAPI's test client needs it, and it reads a streamed response | None |
| openapi-spec-validator (dev) | One test: the contract document is valid OpenAPI 3.1 | Without it a malformed document would be found only by Feature 3 |

**Left out to keep the design small**: a router, Redux or Zustand, XState, a data-fetching
library, a component library, Tailwind, a virtual-list package, ESLint, Prettier (oxlint
and the editor are enough for one developer), jest-dom matchers, pydantic-settings,
python-multipart, sse-starlette, PyYAML, a database, a volume.

**Additions beyond the owner's description**, each small and each for a stated reason: a
component gallery page (`gallery.html`, a second Vite entry that shows every shared
component in every state and both themes: it is the living half of the documentation FR-063
asks for, and gives the accessibility check states that are hard to reach through the
screen); and a scenario runner for the end-to-end tests (research R14).

## Project Structure

### Documentation (this feature)

```text
specs/002-ui-workspace/
├── plan.md              # This file
├── research.md          # Phase 0: versions checked, decisions tried
├── data-model.md        # Phase 1: entities, the grid rule, state machine, scenarios, settings
├── quickstart.md        # Phase 1: how to run and validate
├── contracts/
│   └── README.md        # Points to the one contract, in contracts/workspace/v1/
└── tasks.md             # Phase 2 (/speckit-tasks; not created by this command)
```

### Source Code (repository root)

```text
compose.yaml                         # adds the standin and frontend services
compose.e2e.yaml                     # end-to-end only: mounts the test-only long scenario for the performance test
config/
└── lightmaps.toml                   # adds [workspace] and [standin]; states max_input_image_px
contracts/
└── workspace/
    └── v1/                          # the single source of the contract; written with this plan, except grid-cases.json
        ├── README.md                #   requests, refusal kinds, stream, rules, grid rule, versioning
        ├── openapi.json             #   the eight requests
        ├── schemas/
        │   ├── api.schema.json      #   request and response bodies
        │   └── events.schema.json   #   trace events
        └── examples/
            ├── completed.jsonl      #   recorded sequences, one per ending
            ├── failed.jsonl
            ├── capped.jsonl
            ├── cancelled.jsonl
            └── grid-cases.json      #   30 or more hand-calculated grid cases, shared by both sides; the first implementation task
docs/
└── design-system.md                 # every token and every component with its states (FR-063)

frontend/
├── Dockerfile                       # stage 1: node, npm ci, vite build; stage 2: nginx with the built files
├── nginx.conf                       # static files; /api to backend:8000; no buffering on the stream; security headers
├── package.json, package-lock.json
├── tsconfig.json, vite.config.ts, playwright.config.ts
├── .oxlintrc.json                   # both React hooks rules and the accessibility rules, as errors
├── index.html                       # the workspace
├── gallery.html                     # the component gallery
├── scripts/
│   ├── contract.mjs                 # generates src/contract/generated from ../contracts
│   └── e2e.mjs                      # goes through the scenarios: writes the configuration, recreates the stand-in, runs Playwright
├── src/
│   ├── design/
│   │   ├── tokens.css               #   every token; dark and light sets
│   │   ├── base.css                 #   reset, type, focus ring; uses tokens only
│   │   └── components/              #   one folder per shared component: .tsx, .module.css, .test.tsx
│   ├── contract/
│   │   ├── generated/               #   types, event validator, version constant; committed, never edited
│   │   └── client.ts                #   the eight requests and the stream, typed; the only code that knows an address
│   ├── grid/
│   │   └── grid.ts                  #   pure: calculate, nearest usable, exact fits. No imports from the app
│   ├── trace/
│   │   └── machine.ts               #   pure: the trace state machine
│   ├── preferences/
│   │   └── preferences.ts           #   the three remembered values, tolerant of missing storage
│   ├── workspace/
│   │   ├── state.ts                 #   pure: the workspace reducer and derived values
│   │   ├── controller.ts            #   the only place that calls the client and dispatches to the reducers
│   │   ├── messages.ts              #   every sentence shown for a refusal kind, built from settings and limits
│   │   └── format.ts                #   megabytes, pixels, durations, money
│   ├── screen/
│   │   ├── Workspace.tsx            #   layout: top bar, map header, map area, status area, panel or drawer
│   │   ├── TopBar.tsx, MapHeader.tsx, DropZone.tsx, StatusArea.tsx, Feed.tsx
│   │   ├── map/                     #   MapView (svg, zoom, pan), GridLayer, GeometryLayer
│   │   └── steps/                   #   MapStep, GridStep, ModelStep, ExportStep
│   ├── main.tsx
│   └── gallery.tsx
├── tests/
│   ├── contract/                    # generated code equals a fresh generation; examples validate; the screen names no stand-in
│   ├── tokens.test.ts               # every text and background pair meets 4.5 to 1
│   ├── layering.test.ts             # imports point one way; the screen names no stand-in and no scenario
│   └── no-fixed-values.test.ts      # no colour, size or limit outside the tokens and the settings
└── e2e/
    ├── scenarios/                   # one test per scenario
    ├── stories/                     # one test per user story
    ├── fixtures/                    # small generated images of known sizes
    └── support/                     # page helpers, axe check, offline guard

standin/
├── Dockerfile                       # ubuntu:24.04, system Python 3.12, uv sync --frozen, non-root; as the toolbox
├── pyproject.toml, uv.lock
├── scenarios/                       # success.json, failure.json, capped.json, no-key.json, estimated-grid.json, rejected-upload.json
├── fixtures/
│   └── sample.dd2vtt                # produced by the toolbox; the fixed download
├── scripts/
│   └── make_sample.sh               # how the fixture was produced, with the toolbox's command line
├── src/standin/
│   ├── config.py                    # reads and checks [workspace], [standin] and the shared image limit
│   ├── contract/
│   │   └── models.py                # generated Pydantic models; committed, never edited
│   ├── grid.py                      # pure: the grid rule
│   ├── images.py                    # recognise, measure, crop (Pillow)
│   ├── scenarios.py                 # loads and checks the scenario files
│   ├── player.py                    # turns a scenario's timed list into paced contract events
│   ├── session.py                   # the one map, grid and trace; the discard rules of CR-004
│   ├── problems.py                  # one function per refusal kind
│   ├── app.py                       # the FastAPI application: eight requests and the stream
│   └── cli.py                       # `standin serve`, `standin contract`
└── tests/
    ├── unit/                        # grid (from grid-cases.json), config, scenarios, player, images, session
    └── contract/                    # through HTTP only: schemas, routes, every rule CR-001 to CR-010
        └── conftest.py              #   runs the application on a loopback port, or addresses another backend

toolbox/
└── tests/contract/test_standin_sample.py   # the fixture passes validate_uvtt's check
```

**Structure Decision**: two service directories at the repository root beside `toolbox/`,
and the contract in a third place that belongs to neither. `frontend/` holds its own
end-to-end tests because they share its toolchain. Inside the frontend, dependencies point
one way: `screen` uses `workspace`, `trace`, `grid`, `preferences`, `design` and the
contract's types; `workspace/controller.ts` is the only module that uses
`contract/client.ts`; `grid`, `trace/machine.ts` and `workspace/state.ts` import nothing
that touches the browser. A test enforces this, as the toolbox's layering test does.

## Design

### Containers

```text
services:
  toolbox:   unchanged; not called in this feature
  standin:   build ./standin; network alias "backend"; port 8000 inside, not published;
             LIGHTMAPS_CONFIG=/config/${LIGHTMAPS_CONFIG_FILE:-lightmaps.toml}; ./config mounted read-only;
             health check on GET /api/v1/settings
  frontend:  build ./frontend; host port 8080; depends on standin being healthy
```

The frontend's nginx sends `/api/` to `http://backend:8000`. `backend` is a network alias,
not a service name: Feature 3 gives the alias to its own service and removes the stand-in,
and nothing in `frontend/` changes (FR-073). The frontend image contains no setting: the
screen fetches `Settings` at startup, so a changed value needs a restart of the backend and
a reload of the page, never a build (FR-084).

nginx also sets a content security policy that allows only the page's own origin, plus
`blob:` for the map image the user chose. It passes request bodies of any size, so the
maximum file size is enforced in one place, the backend.

### Contract

Written in this plan and described in its own
[README](../../contracts/workspace/v1/README.md). The decisions behind its form:

| Decision | Reason |
|----------|--------|
| Requests under `/api/v1`, HTTP and JSON | The owner's choice; the major version is in the address |
| One server-sent event stream per trace; cancel is an ordinary request | The owner's choice. `event:` carries the type, `id:` the position, so order and gaps can be checked |
| Refusals are a `Problem` with a `kind` | FR-074. The screen writes its own sentence per kind, from the limit's configured value |
| The file's bytes as the body of "submit a map" | No multipart parser (research R7) |
| Export answers with the file; name and completeness in headers | The browser saves the bytes as they are; no encoding of a multi-megabyte file inside JSON |
| The working image is offered by address | The contract's row 4 requires the backend to give it; the screen itself shows the crop by narrowing its visible area and does not fetch it |
| Unknown properties are allowed | A minor version can add a field (CR-007) |
| `reason_kind` and `kind` are open lists | A new kind must not make an event invalid, or a trace could never be seen to end |

The screen checks at startup that the backend's `contract_version` has the major version it
was built for and a minor version at least its own. Otherwise it says so and accepts no map
(FR-072).

### Configuration

One file, `config/lightmaps.toml`, extended with `[workspace]` and `[standin]`; every
setting, its committed value and its rule are in [data-model.md](data-model.md), section 5.
The stand-in has no defaults in code and refuses to start on a missing, unknown, malformed
or inconsistent setting, naming it. The screen receives every value through `Settings` and
builds its sentences from them; a test searches the frontend source for numbers and format
names that should have come from settings (SC-015).

### Frontend

**Design system first.** The order of work is tokens, then shared components with their
tests and gallery entries, then the screen. Nothing in `screen/` may declare a colour, a
size or a space; a test fails on any such value in a style file outside `design/tokens.css`.

*Colour tokens* (dark / light). The owner's starting values were checked; two were added and
none of the owner's changed (research R10).

| Token | Dark | Light | Use |
|-------|------|-------|-----|
| `bg` | `#12151A` | `#F3F4F6` | Page |
| `bar` | `#171A20` | `#FFFFFF` | Top bar |
| `panel` | `#1A1E25` | `#FFFFFF` | Panel, status area |
| `raised` | `#20252E` | `#EEF0F3` | Rows, chips |
| `line` | `#2A303A` | `#D9DDE3` | Dividers only |
| `border-control` | `#7A8496` | `#737C8B` | Edges of inputs and outline buttons (added: 3 to 1) |
| `text` | `#E6E8EC` | `#1B1F26` | Text |
| `text-muted` | `#B4BBC8` | `#4A5261` | Secondary text |
| `text-faint` | `#9AA3B2` | `#59616F` | Hints |
| `accent` / `on-accent` | `#F0B429` / `#1A1405` | the same | Primary button fill and its text |
| `accent-text` | `#F0B429` | `#7A5000` | Links, focus ring, selected marks (added: the accent fails as text on light) |
| `step-done` / `on-step-done` | `#2F5F4A` / `#D8F5E6` | the same | The numbered circle of a finished step; the border of a "key set" indicator |
| `success`, `info`, `warning`, `error` | text and background pairs | text and background pairs | Badges and messages; values in research R10 |
| `map-surface`, `map-casing` | `#1B1E24`, `#0B0D10` | the same | Behind the map and the legend samples; beneath every drawn line |
| `wall`, `portal`, `light` | `#4FC3F7`, `#FF8A3D`, `#FFE066` | the same | Geometry, always on the map surface or a casing |

*Other tokens*: type families (Inter for text, Space Grotesk for headings, a monospace
stack for the feed), a type scale, a 4-pixel spacing scale, radii, control heights of 44
and 48 pixels, the focus ring, motion durations (zero when the user prefers reduced
motion), and `layout-switch-width`, the width below which the panel becomes a drawer
(1024 pixels, between the two supported widths). CSS cannot use a custom property in a
media query, so the screen reads this token once and watches it with `matchMedia`.

*Geometry is told apart by shape, not colour* (FR-010): a wall is a solid line; a portal is
a thicker dashed line with a bar across each end; a light source is a filled diamond with a
dark edge. The legend draws the same three marks.

*Shared components* (FR-062): button, switch, checkbox, radio group, number field, accordion
step, status indicator, badge, message (information, warning, error), confirmation dialog,
progress indicator, feed line, legend. Each is built on a native element (research R12),
has its states listed in `docs/design-system.md`, shown in the gallery, and covered by a
component test that operates it with the keyboard.

**Visual reference.** The screenshots in `docs/design/` fix the layout and the component
shapes: a top bar; the map column with its header, the map, the legend and the status area
at the map's width; a panel at the right a third of the window wide and not less than 380 pixels with five numbered steps. Research R16
lists the measurements taken from them (heights, radii, paddings, type sizes), and each
becomes a token or a component rule, not a value in the screen. The same section lists
where each screenshot is out of date against the specification and what is built instead.
The screenshots show only the dark theme at laptop width; the light theme uses the same
shapes with the light token set, and the drawer layout follows FR-095 and FR-096.

**The map** is one SVG whose units are pixels of the original image, holding the image, the
grid pattern, and the three geometry layers scaled by the cell size. Zoom and pan change the
visible area, so every layer moves together; the crop narrows it (research R8). Zoom is
operated by buttons, by keys when the map has focus, and at the pointer by the wheel with
Control held, which is also how a pinch on a trackpad reaches the page; pan by dragging, by
scrolling (the wheel alone) and by arrow keys.

**The grid module** is pure and written test-first from `grid-cases.json`. The Grid step
calls it on every keystroke; the confirmed grid always comes from the backend.

**The trace state machine** is one reducer with the six states the owner named, defined in
[data-model.md](data-model.md), section 3. Its inputs are the contract's events and the
answer to "start a trace", plus two local signals the specification requires: cancel
requested, and stream lost. The controller validates each event with the generated
validator before dispatching it, and applies events once per animation frame.

**Preferences** are one module over browser storage; every failure of storage is "no value".

**Failures** (FR-066) are shown where they happen:

| Failure | Shown | Recovery |
|---------|-------|----------|
| Settings do not load | In place of the drop zone | Retry |
| Contract version not supported | In place of the drop zone | None in the screen; the message names both versions |
| Upload rejected | In the drop zone, or in the Map image step when a map is loaded | Choose another file; the current map is untouched |
| No proposal | In the Grid step | Type a value |
| Grid refused | Under the columns field | The suggested value, one click |
| Start refused | Beside the Start trace button | Depends on the kind: confirm the grid, choose a model |
| Trace failed, capped, connection lost | Status area | Start trace, or download what there is |
| Cancel not accepted (no answer, or a refusal) | Beside the Cancel trace button; the trace runs on | Cancel again |
| Download failed | Export step | Download again |
| The backend no longer has the map (`map_not_found`) | Where the request was made: in the Grid step in place of the proposal (instead of the generic "could not be fetched"), under the columns field, beside the Start trace button, in the Export step | "Load the map again", one button: it sends the file the screen still holds. It does not ask first, even with a result that was not downloaded: the backend can no longer give that result |
| The backend no longer has the trace (`trace_not_found`) | Where the request was made. A cancel refused this way also ends the trace on the screen as "connection lost" | Start trace. The map reload is offered only if that then reports `map_not_found` |

**Layout.** At or above the switch width the panel is fixed on the right. *Tablet width is out of
scope from 2026-12-12: the drawer described next is built and left in the code, working and
untested; `Workspace.tsx` says so where the layout switches.* Below the switch width the panel
is a drawer over the map, opened from a button in the top bar; it opens by itself when a
step changes on the user's behalf, closes on Start trace and on Escape, and returns focus to
its button (FR-095, FR-096). The status area is a live region for phase, outcome and reason;
feed lines are not announced (FR-069).

### Stand-in

Layered like the toolbox, imports pointing inward: `config` and `contract.models`; then the
pure modules `grid`, `scenarios`, `player`; then `images` and `session`; then `app`.

- **Scenarios are data.** One JSON file each, checked at startup; adding one needs no code
  (data-model, section 4). Phase names, tool names and reasoning text exist only in these
  files.
- **The player** spreads a scenario's events over the configured duration, fills in the
  trace reference, positions, counts, elapsed time and model, and scales positions to the
  confirmed grid. Its clock is passed in, so tests run it in milliseconds.
- **Stopping.** Cancel sets a flag the player checks between events; the stream then sends
  `cancelled` and ends. When the reader goes away, the server cancels the stream's
  generator, which stops the trace with no timer (research R6, CR-010, FR-094).
- **Real limits, always.** Size, format, dimension and the grid rule are applied to every
  upload and every grid before the scenario is consulted (FR-079).
- **The download** is `fixtures/sample.dd2vtt` in every scenario, refused when the trace
  placed nothing, marked `partial` unless the trace completed (FR-092, FR-093).
- **One process, one worker**, because the session is in memory. The service logs one line
  per request and per trace ending, never file contents.

## Testing

Written test-first: the grid module (both sides), the trace state machine, the workspace
reducer, the preference module, the stand-in's configuration checks and scenario player.

| Kind | Tool | What it covers |
|------|------|----------------|
| Unit, screen | Vitest | Grid module against `grid-cases.json` (SC-005). Every transition of the state machine, including the edge cases: an item outside the grid, an invalid event, a gap in `seq`, an event after the end, cancel at the moment of completion. The workspace reducer: the three confirmations and the leave rule from the one "result not downloaded" function. Preferences with storage missing, full and corrupt. Message text for every refusal kind with a changed limit (SC-004). Token contrast (SC-012) |
| Component | React Testing Library | Every shared component in every state, operated by keyboard. The four steps and the status area against the recorded sequences in `contracts/workspace/v1/examples/` |
| Contract, screen | Vitest | Generated code equals a fresh generation. Every recorded sequence validates. The generated validator imports nothing. No file under `frontend/src` mentions the stand-in or a scenario (SC-014) |
| Unit, stand-in | pytest | Grid rule against `grid-cases.json`. Every startup refusal names its setting (FR-087). Every scenario file loads. The player's order, pacing and prompt stop. Image limits at, below and above each boundary (inclusive) |
| Contract, stand-in | pytest, through HTTP on a loopback port | Every response and event validates against the schemas. The routes equal those of `openapi.json`. Each rule CR-001 to CR-010, including: a dropped stream stops the trace; a second opening is refused. Each scenario ends as intended, 20 runs each (SC-003) |
| Toolbox | pytest | The stand-in's fixture passes the toolbox's validation (SC-017) |
| End to end | Playwright with axe | One test per scenario and one per user story, each at 1280 pixels and in both themes. An axe check on every state reached and on the gallery. A keyboard-only run of the whole flow. Download bytes equal the fixture. A changed limit appears in the drop zone and the rejection without a rebuild. No request leaves the local address. Timing gates for SC-006, SC-007 and SC-008 |
| By hand | [quickstart.md](quickstart.md), section 6 | The keyboard-only pass the constitution requires, greyscale, the two checks of the Simulated marker (the owner alone, then one observer), first use |

Everything except the end-to-end tests runs with no Docker and no network. The end-to-end
tests need the built images and an installed Chromium, and then run offline with no key.

## Requirements this plan decides

Where the specification left the form open:

| Point | Decision |
|-------|----------|
| "Trivial" exact-fit suggestions (edge cases) | Not offered: one column, one row, or a one-pixel cell |
| Megabyte | 1,048,576 bytes; the contract carries bytes |
| Zoom percentage | 100 is one image pixel on one screen pixel; the range runs from "fit" to the configured maximum |
| Who writes rejection sentences | The screen, from `kind` and `limit`; the backend's `message` is the fallback for an unknown kind |
| More than one file, or not a file | Decided by the screen; nothing is sent |
| A trace started whose stream is never opened | It does no work and is replaced by the next start |
| Export file name | `<map name without extension>.dd2vtt`, derived by the backend |
| Width at which the panel becomes a drawer | 1024 pixels, a design token |

## Notes for Feature 3

Two things are left out of this feature on purpose. Neither is an oversight, and neither
should be added to the screen or the contract without a decision.

| Left out | State in this feature | What adding it would take |
|----------|-----------------------|---------------------------|
| Reconnecting to a trace's stream | A trace cannot be rejoined (CR-010). A lost stream is a failed trace with the reason "connection lost"; the backend stops the trace; the screen reads the stream through `fetch` (research R6), which never connects again by itself; a second opening is refused with `stream_already_opened`, and the screen shows that reason. Start trace begins a new trace | A change to CR-010 and to the contract: the backend would have to keep events and resume from the last position the screen received, and the screen's state machine would need a "reconnecting" state. That is a specification change, not an implementation detail of the real backend |
| The range of a light source | The contract carries a light source's position only (`light_placed`). The screen draws a marker and never shows or states a range (FR-098). The backend decides range and the other light properties when it builds the export | Showing range would be an optional field on `light_placed`, which is a minor version of the contract, plus a change to FR-098 |

Feature 3 implements the contract as it stands: it must stop a trace when its stream's
reader goes away, and it chooses each light's range at export without sending it to the
screen.

**Also left for Feature 3, found while implementing.** Each is a thing the real backend or a
later decision must take up. Read with the two above; none is to be added to this feature.

| Matter | State in this feature | What Feature 3 needs to know or do |
|--------|-----------------------|------------------------------------|
| One map and one trace, held by the stand-in | The stand-in keeps a single map and a single trace in memory; a map loaded from a second browser replaces the first, and a restart loses both (the screen then offers to load the map again). The end-to-end suite depends on it and must run one run at a time with no browser open on the workspace (tasks.md T109, T110) | The specification's "one user, one map, one trace" still holds for Feature 3 (FR-053). The contract already names a map and a trace by id, so a backend that holds several needs nothing from the screen. A backend that keeps maps across a restart would change what "map_not_found" means to the user, and the recovery of the Backend restarted check (quickstart section 6) |
| What replaces the stand-in | The frontend's nginx sends `/api/` to `backend:8000` and compose waits for the container to be healthy at `/api/v1/settings` | The real backend takes the network alias `backend`, listens on 8000 and answers `GET /api/v1/settings` for its health check, or `compose.yaml` and `frontend/nginx.conf` change in step (quickstart section 7; SC-014) |
| nginx's limits on the event stream | `proxy_read_timeout` is 1 hour; `proxy_connect_timeout` 3 seconds; no limit on a request body (`data-model.md` section 5) | A real trace that is silent for an hour, or longer than the proxy allows, is cut by the proxy and shown as "connection lost". Send events (or a comment line) often enough, or raise the timeout in `nginx.conf` |
| Real model identifiers and descriptions | `config/lightmaps.toml` holds display data: Haiku, Sonnet, Opus; Luna, Terra, Sol; Hydrogen, Neon, each with a short description | Verify each identifier against the provider; the screen shows `name` and `description` only. Keys come from environment variables (a `.env` file is the natural place; research R4) and reach the screen only as "present or not" |
| Settings shared by more than one service | The stand-in reads `max_input_image_px` from `[toolbox]`; everything else of `[workspace]` is its own | If more limits become shared, propose a `[shared]` table (research R4). Feature 3's backend reads `[workspace]` unchanged |
| Phase names, their number and the reasoning text | Placeholders in the scenario files; the screen shows "Step n of N" from the `phase_started` event and whatever reasoning text arrives | Real phase names and the text of each provider's reasoning (probably summaries) come from the backend; the screen holds none (FR-063, SC-015) |
| Export | A fixed sample; the screen says so and the "Simulated" marker is shown (FR-057, FR-058) | When the file is built from the traced geometry, the contract's `simulated` setting turns the marker off and the screen's statement that the file does not contain the geometry must go with it: both are tested, so those tests change with the decision |
| Several agents, per-role models, areas | One model per trace | The model step then needs one choice per role (Principle III); the contract's `TraceStart` carries one `model_id` |
| Grid offsets | Fixed at the top-left corner (Complexity Tracking) | The contract's version rules let an origin be added as a minor version; the grid rule, the crop rule and every coordinate rule change with it |
| A pinch on Safari | Chromium turns a pinch into a wheel event with Control, which the map handles; Safari sends its own gesture events, which are not handled. The suite is Chromium only | Handle `gesturechange` if Safari matters; test in Firefox and Safari by hand (tasks.md T121) |
| What the tests do not see | `fixed-values-listed.test.ts` finds named constants, odd percentages and opacities, nginx values and the starting theme; not a bare number inside an expression, nor `vh` in a style file. The layout tests have not been seen to fail (see "Deferred to project end") | Extend the scan if the screen grows; run the mutation check of the layout tests at the end of the project |
| The tablet width | Out of scope from 2026-12-12, for this feature and all later ones (spec "Viewports"; constitution 2.0.0). The drawer code stays, untested | Nothing: no check, test or validation for another width is to be added |

**What the screen was measured to take (tasks.md T116; 2026-12-11, headless Chromium).**
The real backend need not pace or batch its events for the screen's sake within these
numbers; beyond them nothing is known.

- *Rate.* (Measured with the feed in the status area; the trace is 500 lines since
  2026-12-12, and the rates were not measured again.) On a trace of 2,000 placed items and 5,000 feed lines (7,005 events), a placed
  item was on the map at most 0.1 seconds after it was sent at 584, 1,168, 3,503 and
  7,005 events a second; at most 0.22 seconds at 14,010; 0.45 seconds at 28,020; 0.6
  seconds at 70,050, which is the whole trace in a tenth of a second. No rate was found at
  which SC-007's one second fails for a trace of this size. The limit is the size: drawing
  all of this trace at once takes about 0.7 seconds, so a trace several times larger,
  sent in one burst, would pass one second. SC-007 claims the second up to this size only.
- *With that trace on the screen* (medians of five runs, at 1280 px / 768 px, two sets; 768 px is out of scope and no longer measured):
  a typed number of columns is followed in 35 to 43 ms / 32 to 41 ms and a layer switched
  in 34 to 62 ms / 39 to 61 ms, against 200 ms; the longest frame of a scroll through the
  whole feed is 67 to 83 ms / 67 to 83 ms, against 100 ms, with single runs of 100 ms and
  of 233 ms seen. The feed's scroll is the measure with the least room.
- An earlier note that the screen fell seconds behind the stream at 3,500 events a second
  was a misreading of the test tool's own wait, and is withdrawn (tasks.md T116).

## Notes from the closing of the feature

- *Two end-to-end tests failed once and were not investigated.* On 2026-12-12, in the first
  full run after the images were rebuilt (project `1280-dark`, tests 18 and 19), in
  `e2e/stories/states.spec.ts`: "a backend of a contract version the screen does not support
  is refused in place of the drop zone, naming both versions, and no map can be given" (line
  161) and "a backend of a later minor version of the same contract is worked with as usual"
  (line 185). Both passed when run alone in all four projects then, and have passed since.
  Decided by the project owner: no investigation.

## Deferred to project end

Decided by the project owner at the Phase 10 checkpoint (2026-12-12). **Tablet width is out of
scope** (2026-12-12, constitution 2.0.0): the matters that concerned it, the open drawer
covering the map header's controls and the feed's one-line estimate at 768 px, are dropped,
and the drawer is built, left in the code, and not tested. Two matters remain, and neither is a
defect to fix in Phase 11.

| Deferred | State now | To look at then |
|----------|-----------|-----------------|
| The 5,000-line stress trace did not finish in the panel | Found 2026-12-12 after the feed moved into the panel: the scroll test did not finish in 10 minutes, at 380 px and again with the panel a third of the window (427 px at 1280 px); no figures were produced. Decided by the project owner: the feed is not reworked; the stress trace is 500 feed lines with the same 2,000 map items, the thresholds are unchanged, and SC-007 and T116 say so. Real traces produce far fewer lines than 500 | Nothing, unless a real backend sends more lines than 500 to a screen in the panel: then measure again (and see research R11 for the hand-written window) |
| The layout tests have not been seen to fail | `frontend/e2e/stories/us8-layout.spec.ts` (T114) passed when first run against the built screen, so its measurement (boxes inside the window and every clipping ancestor, no text cut, no sibling boxes crossing, each control hit at its centre) is unproven as a detector. Accepted as it is; no mutation check was made | Break the layout on purpose (a control pushed off the edge, two regions overlapped) and see the tests fail |

## Risks

| Risk | Evidence | Handling |
|------|----------|----------|
| Tools lag behind TypeScript 7 | typescript-eslint and openapi-typescript do not accept it (research R2) | The chosen tools do not depend on the compiler. If another needed tool turns out to, TypeScript 6.0.3 is the fallback, with no change to source |
| 500 feed lines (5,000 before 2026-12-12) with no virtual list | Measured by T116 at 500 lines; 5,000 did not finish in the panel | An end-to-end timing gate; the fallback is a hand-written window (research R11) |
| nginx buffers or times out the stream | FastAPI already sends `X-Accel-Buffering: no`; not yet tried through nginx | First end-to-end task: a paced trace through nginx arrives event by event, and a closed page stops the trace |
| The two grid implementations drift | Two languages, one rule | One shared file of cases; the backend's answer is always the one shown after confirming |
| The fixture ages when the toolbox's validation changes | The fixture is committed | The toolbox test fails; `make_sample.sh` regenerates it |
| FastAPI 0.167.0 was released on the day of this plan | PyPI upload date 2026-12-10 | Pinned in the lockfile; if a defect appears, the previous release is used and recorded in research |

## Differences from the planning prompt

The specification wins where they differ.

| Prompt | Specification or finding | Plan |
|--------|--------------------------|------|
| One `.env` file at the root, "the same file the toolbox reads", with `.env.example` | The toolbox reads `config/lightmaps.toml`, and the specification names that file as the one to extend (Assumptions; FR-085) | `config/lightmaps.toml`, extended. No `.env` in this feature (research R4) |
| Shared components: nine named | FR-062 lists thirteen, adding switch, status indicator, confirmation dialog and legend | All thirteen |
| The state machine is "driven only by contract events" | The specification makes a lost connection a failure | Two local inputs besides the events: cancel requested, stream lost |
| "The crop is a change of the visible area" | The contract's row 4 has the backend give the working image | Both: the backend offers it by address; the screen narrows its visible area and does not fetch it |

**Screenshots out of date.** All six images in `docs/design/` were read. They show the dark
theme only; there is no screenshot of the light theme, the drop zone, the tablet layout or
any failure state, so those follow the tokens and the specification. Where they disagree
with the specification (full table in research R16):

| Screenshot | Out of date in |
|------------|----------------|
| `210752` (idle, Model step) | No Simulated marker; notes beside the models; checkboxes where the specification has switches; no cell size in the map header; "Fit" is a label, not a control; walls and portals differ by colour and thickness only |
| `210803` (Map image step) | Nothing |
| `210813` (Grid step) | A Rows field; a "Detect again" button |
| `210830` (trace running) | As `210752` |
| `210840` (trace complete, Export step) | A range circle around each light source; no Simulated marker; the Export step states neither the counts nor that the file is a fixed sample; checkboxes, cell size, "Fit" and line styles as `210752` |
| `210848` (summary and feed) | Failed tool calls are not distinguished from successful ones |

Two acceptance scenarios in the specification are numbered out of order (User Story 4,
scenarios 6 and 5; User Story 6, scenarios 8 and 7). Their content is unaffected.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| Principle V requires grid origin to be suppliable or correctable by the user; in this feature the origin is fixed at the image's top-left corner and no offset can be given | Decided by the project owner in the specification's clarifications (2026-12-10): grid offsets are out of scope for this feature (FR-021; Assumptions, "Grid offsets"). The one adjustment offered is the consented crop from the right and bottom edges. Correcting the origin is deferred to a later feature | Adding an offset control now would change the grid rule, the crop rule, the contract and every coordinate rule at once, for maps whose grid does not start at the corner, which the first traces do not need. The contract's version rules let an origin be added later as a minor version |
