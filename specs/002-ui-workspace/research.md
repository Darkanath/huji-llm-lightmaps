# Research: UI Workspace

**Date**: 2026-12-10 | **Plan**: [plan.md](plan.md)

Every version below was read from the npm registry, PyPI, Docker Hub or nodejs.org on
2026-12-10, not taken from memory. Where a decision rests on behaviour, it was tried in a
scratch project with those versions, and the result is stated.

## R1. Versions

### Frontend

| Package | Version | Role | Named by the owner |
|---------|---------|------|:---:|
| react, react-dom | 19.3.1 | The screen | Yes |
| typescript | 7.0.2 | Type checking (R2) | Yes |
| vite | 8.4.2 | Build and development server | Yes |
| @vitejs/plugin-react | 6.3.1 | React support in Vite | Implied |
| vitest | 5.1.2 | Unit and component tests | Yes |
| jsdom | 31.1.0 | Browser environment for Vitest | Implied |
| @testing-library/react | 16.3.3 | Component tests | Yes |
| @testing-library/dom | 10.4.2 | Required peer of the above | Implied |
| @testing-library/user-event | 14.6.15 | Keyboard operation in component tests | Implied |
| @playwright/test | 1.65.2 | End-to-end tests | Yes |
| @axe-core/playwright | 4.14.1 | Accessibility checks in the end-to-end run | Yes |
| @fontsource-variable/inter | 5.3.1 | Inter, served from the container (R9) | Yes (the typeface) |
| @fontsource-variable/space-grotesk | 5.3.1 | Space Grotesk, served from the container (R9) | Yes (the typeface) |
| @types/react, @types/react-dom | 19.3.3, 19.3.0 | Types | Implied |
| @types/node | 26.6.12 | Types for configuration files and scripts | Implied |
| json-schema-to-typescript | 16.0.0 | Generates the contract's types (R5) | No |
| ajv | 8.20.0 | Generates the event validator; validates in tests (R5) | No |
| oxlint | 1.97.0 | Lint, including accessibility rules (R3) | No |

Runtime: Node 26.15.0 (current LTS, "Lithium") in the build stage, image
`node:26.15.0-alpine`. Every tool above also accepts Node 22.12 or later, so the Node 22.22
on the development machine runs the tests.

Serving: `nginx:1.30.9-alpine`, the current stable branch.

The only packages that reach the browser are react, react-dom and the two font packages.
Everything else is a development dependency.

### Stand-in

| Package | Version | Role | Named by the owner |
|---------|---------|------|:---:|
| Python | 3.12 | Ubuntu 24.04 system interpreter, as in the toolbox | Yes |
| fastapi | 0.167.0 | Requests and the event stream (R6) | Yes |
| pydantic | 2.14.4 | Models and configuration checks; the toolbox's version | Yes |
| uvicorn | 0.56.0 | Runs the application | Implied |
| pillow | 13.0.0 | Reads and crops images; the toolbox's version | No |
| uv | 0.13.13 | Dependencies and lockfile; the toolbox's version (0.13.14 exists) | Yes |
| pytest | 9.2.0 | Tests; the toolbox's version | Yes |
| httpx | 0.29.0 | Test client, including streamed responses | No |
| jsonschema | 4.26.0 | Contract tests; the toolbox's version | No |
| openapi-spec-validator | 0.9.0 | One contract test: the document is valid OpenAPI | No |
| datamodel-code-generator | 0.111.0 | Generates the contract's models (R5) | No |
| ruff | 0.17.6 | Lint and format; the toolbox's version (0.17.7 exists) | Implied |
| pyright | 1.1.414 | Strict type checking; the toolbox's version | Implied |

FastAPI 0.167.0 installs Starlette 1.10.0 and AnyIO. No other runtime package is added: not
pydantic-settings (the configuration is one TOML file, read with the standard library's
`tomllib`), not python-multipart (R7), not sse-starlette (R6), not PyYAML (the contract is
JSON).

Where the toolbox already pins a version, the stand-in uses the same one, so the repository
has one version of each tool.

## R2. TypeScript 7

**Decision**: TypeScript 7.0.2.

**Rationale**: it is the current stable release (published 2026-07-08). Tried with the
versions of R1: `tsc --noEmit` with `strict`, `noUncheckedIndexedAccess`,
`exactOptionalPropertyTypes`, `verbatimModuleSyntax`, `jsx: react-jsx` and bundler module
resolution type-checks a React 19 component with a CSS module and a discriminated union;
Vitest runs a component test with keyboard input in jsdom; `vite build` succeeds.

**What it costs**: tools that call the compiler from JavaScript do not support it yet.
`typescript-eslint` 8.75.0 declares `typescript <6.1.0`, and `openapi-typescript` 7.13.0
declares `^5.x`. R3 and R5 choose tools that do not depend on the compiler.

**Alternatives considered**: TypeScript 6.0.3, the last release those two tools accept. It
would be chosen only to keep ESLint; the project has no ESLint configuration to keep.

## R3. Lint

**Decision**: oxlint 1.97.0 with its React and JSX accessibility rule sets enabled.

**Rationale**: one package with no dependency on the TypeScript compiler. Its accessibility
rules catch, before any test runs, the mistakes Principle XIII is about: a click handler on a
non-interactive element, a control with no name. Tried: it runs on the scratch project.

**React hooks rules** (checked 2026-12-10, at the owner's request): oxlint 1.97.0 has both
`react/rules-of-hooks` and `react/exhaustive-deps`. Tried on a component with a hook called
inside a condition and an effect missing a dependency: both were reported, each as an error,
and the run exited with status 1; the corrected file exited with 0. The project's
`.oxlintrc.json` names both rules with the level `error`, so they do not depend on a default
that a later release could change, and `npm run check` fails on either.

**Alternatives considered**: ESLint 10 with typescript-eslint, eslint-plugin-react-hooks and
eslint-plugin-jsx-a11y: four packages, and not usable with TypeScript 7 (R2). No lint at all:
type checking and axe would still run, but axe sees only the states the end-to-end tests
reach.

## R4. The shared configuration is `config/lightmaps.toml`

**Decision**: the settings of FR-083 go into the shared configuration file Feature 1
introduced, `config/lightmaps.toml`, named by `$LIGHTMAPS_CONFIG` and mounted read-only by
Compose. No `.env` file is added in this feature.

**Rationale**: the planning prompt asked for one `.env` file "the same file the toolbox
reads". The toolbox as built reads `config/lightmaps.toml` (Feature 1 FR-070), and this
feature's specification names that file as the one to extend (Assumptions, "Shared
configuration"). A second file would break FR-085, "each setting defined once". The
specification wins; the difference is listed in the plan. TOML also holds the one structured
setting, the models offered per provider, which a `.env` file could hold only as an encoded
string.

**Details**:

- New tables `[workspace]` (what any backend of the screen needs) and `[standin]` (scenario
  and pacing). Feature 3's backend will read `[workspace]` unchanged.
- The maximum image dimension is not repeated: the stand-in reads the toolbox's
  `max_input_image_px` from `[toolbox]` (FR-085). The committed file states that value
  explicitly instead of leaving it commented out, with the same value, 8192, so the toolbox
  behaves as before.
- The stand-in has no defaults in code (FR-083). The committed file holds every value of
  `[workspace]` and `[standin]`; a missing, unknown, malformed or inconsistent setting stops
  the stand-in at startup with a message that names the file and the setting (FR-087). The
  committed file is therefore what the prompt called `.env.example`: the defaults, in the
  repository.
- API keys stay out of this file. They arrive with Feature 3, from environment variables
  (Principle X), and a `.env` file is the natural place for them then.

**Alternatives considered**: a `.env` file for everything: contradicts the specification and
would need the toolbox reworked. A `[shared]` table for limits used by more than one service:
cleaner in the long run, but it changes Feature 1's code for one setting; left for Feature 3
to propose if more shared limits appear.

## R5. One contract, two generators

**Decision**: the contract is three JSON files in `contracts/workspace/v1/`. Both sides
generate code from the two schema files:

| Side | Tool | Produces |
|------|------|----------|
| Screen | json-schema-to-typescript 16.0.0 | Types for bodies and events |
| Screen | ajv 8.20.0, standalone code generation | A validator for trace events, as plain code |
| Backend | datamodel-code-generator 0.111.0 | Pydantic v2 models for bodies and events |

**Rationale**: all tried against the committed contract files. datamodel-code-generator
produces 18 and 15 classes, with the event union discriminated on `type`; the generated
models parse the example sequences. json-schema-to-typescript produces the same shapes as
types, and needs no TypeScript compiler. Ajv's standalone output validates events with no
Ajv code in the bundle and no `new Function`, so the page can run under a strict content
security policy.

**Findings that shaped the contract files**:

- datamodel-code-generator does not follow a reference from the OpenAPI document into
  another file, so body shapes live in `schemas/api.schema.json` and both generators read the
  schema files directly. `openapi.json` holds only the requests and refers to the schemas.
- Ajv's standalone output needs a run-time helper for string-length keywords, emitted as a
  `require` call that a browser module cannot run. The event schema therefore uses no
  `minLength`, `maxLength` or `format`. A test checks that the generated validator imports
  nothing.
- Ajv in strict mode requires `type: object` beside `discriminator`, so the event schema
  states it.
- The contract is JSON, not YAML, so neither side needs a YAML parser.
- Schemas do not forbid unknown properties, so a minor version can add a field (CR-007).

**Alternatives considered**: openapi-typescript: needs TypeScript 5 (R2). Ajv compiling the
schema in the browser: needs `unsafe-eval` in the content security policy and ships the whole
library. Hand-written type guards: the contract written a second time by hand, which the
owner ruled out. Generating the schemas from Pydantic models, as the toolbox does: makes the
stand-in the owner of a contract Feature 3 must replace it under.

## R6. The event stream

**Decision**: FastAPI's own `fastapi.sse.EventSourceResponse` and `ServerSentEvent` on the
backend; on the screen, the stream is read through `fetch` by one small function of the
contract client (changed on 2026-12-11; the first decision was the browser's `EventSource`).

**Rationale**: tried with FastAPI 0.167.0 under Uvicorn 0.56.0. A path operation that yields
`ServerSentEvent(data=..., event=..., id=...)` sends `event:`, `data:` and `id:` lines, with
`Cache-Control: no-cache` and `X-Accel-Buffering: no` already set, which stops nginx
buffering the stream. When the client closed the connection, the generator was cancelled
within one millisecond, so CR-010 needs no timer: the cancellation is the signal to stop the
trace.

**Why not `EventSource`**, found when the client was built: it delivers an event that names
its type only to a listener registered for that name, so an event type added by a later
minor version of the contract would never reach the screen, and the next event would look
like a gap in `seq`. The contract says an unknown event is ignored and the trace continues.
It also hides the body of a refused request, so the screen could not say why a stream was
refused. `fetch` with a reader has neither limit and needs no package.

**Details**:

- `openEventStream` in `frontend/src/contract/client.ts` sends one `GET` with
  `Accept: text/event-stream`, reads the body in pieces, and reports the `data:` of each
  event in order, whatever its type. Its parser is about thirty lines: the three line
  endings, several `data:` lines joined, comments skipped, an unfinished event never
  reported. The `event:` and `id:` lines repeat the data's `type` and `seq` and are not read.
- It never connects again: a trace cannot be rejoined (CR-010), and the backend refuses a
  second opening with `stream_already_opened` in any case.
- Three outcomes besides data. Refused: the backend answered with a `Problem`, which the
  screen shows. Lost: the request could not be made, the answer was not a `Problem`, reading
  failed, or the body ended before the caller closed the stream; the screen shows
  "connection lost". Closed: the controller closes the stream when it reads an ending
  event, and the request is abandoned.
- The controller checks each event with the generated validator. An event that fails,
  which includes one of an unknown type, is recorded in the feed as ignored and the trace
  continues. A gap in `seq` is still "connection lost".
- Controller tests replace `openEventStream` with the recorded sequences; the function's own
  tests feed it a body the test writes piece by piece.
- nginx: `proxy_buffering off` and a long read timeout on the stream's address.
- Stream tests run the application under Uvicorn on a loopback port inside the test process
  and read it with httpx, because pacing, cancel and a dropped connection are only real on a
  socket.

**Alternatives considered**: sse-starlette 3.7.1: the same result with one more dependency.
WebSocket: two-way, which the contract does not need, since cancel is an ordinary request.
The browser's `EventSource`: less code, but it drops events of unknown types and hides a
refusal's reason, as above.

## R7. Submitting a map

**Decision**: the file's bytes are the request body, and the file name is a query parameter.

**Rationale**: the browser sends a `File` as a body directly. A multipart form would add
python-multipart to the stand-in for one field. The backend decides everything about the
file from its content: nginx is set to pass bodies of any size, so the configured maximum
file size is enforced in one place, and the stand-in stops reading as soon as the limit is
passed.

**Alternatives considered**: multipart form data: the conventional shape, one more
dependency, no gain here. Checking the size in the screen first: quicker for the user, but a
second place that applies the limit; the screen shows the backend's rejection instead.

## R8. Drawing the map

**Decision**: one SVG element whose user units are pixels of the original image. Inside it,
in order: the image, the grid, walls, portals, light sources.

| Concern | How |
|---------|-----|
| One coordinate system | Geometry layers are scaled by the cell size, so their coordinates are the contract's grid cells |
| Crop | The visible area becomes the working size; the image element is unchanged |
| Zoom and pan | A change of the SVG's `viewBox`; every layer follows |
| Grid overlay | One SVG pattern on one rectangle, so its cost does not grow with the number of cells (SC-006) |
| Constant line width | `vector-effect: non-scaling-stroke`, so lines keep their width at any zoom |
| Visibility over any map | Each line is drawn twice: a dark casing beneath, the colour above |

The image is shown from the file the user chose, through an object URL; it is not fetched
back from the backend.

**Alternatives considered**: a canvas element: faster beyond tens of thousands of items, but
it gives up the document structure the keyboard and assistive technology use, and 2,000
items (SC-007) is well within SVG. A map library: none is needed for one image.

## R9. Fonts

**Decision**: `@fontsource-variable/inter` and `@fontsource-variable/space-grotesk`, bundled
by Vite and served by nginx.

**Rationale**: the design canvas loads both from Google Fonts. The product must run offline
(SC-002) and make no request to a third party (Principle X), so the font files ship in the
frontend image. Both are under the SIL Open Font License.

**Alternatives considered**: a link to Google Fonts: fails offline. Copying font files into
the repository by hand: the same result with no record of version or licence.

## R10. Colour and contrast

The owner's starting values were checked with the WCAG contrast formula.

**Pass as given** (text on its background, both themes): text 14.9 to 16.5; muted text 6.9 to
8.0; text on the accent 9.8. Walls, portals and light sources on the dark map surface: 8.3,
7.1 and 12.8.

**Adjusted or added**:

| Finding | Ratio | Decision |
|---------|-------|----------|
| The accent as text or focus ring on light backgrounds | 1.9 | A second accent token for text and focus: `#F0B429` in dark, `#7A5000` in light (6.4). The accent stays the fill of primary buttons in both themes, with `#1A1405` text on it |
| `line` as the edge of an input or outline button | 1.4 | `line` is for dividers only. A new `border-control` token for control edges: `#7A8496` in dark (4.4), `#737C8B` in light (3.8), above the 3 to 1 that control boundaries need |
| Walls, portals and light sources on a white panel | 2.0, 2.4, 1.3 | They are never drawn on a theme surface. The legend draws each sample on a chip of the map surface colour, `#1B1E24`, in both themes |
| Walls against portals in greyscale | 1.2 | Colour cannot tell them apart, as the specification expected. Walls: a solid line. Portals: a thicker dashed line with a bar across each end. Light sources: a filled diamond with a dark edge |
| Status colours, not in the owner's list | | Taken from the design canvas, all checked: success `#8FE0B4` on `#1F3A2E` (7.9) and `#1B6442` on `#DDF3E7` (6.1); information `#9CD4F5` on `#243447` (7.9) and `#1D5A85` on `#DCEBF7` (6.1); warning `#FFD166` on `#3D3212` (8.8) and `#6B4E00` on `#FBEFC9` (6.7); error `#FFB4AB` on `#4A1F1F` (8.2) and `#8C1D18` on `#FBE3E1` (7.5) |

A unit test reads the token file and checks every pair in a table of text and background
tokens against 4.5 to 1, so a changed token cannot silently fail SC-012. The end-to-end run
checks the rendered screen with axe.

## R11. A long feed

**Decision**: the feed is plain elements with CSS `content-visibility: auto`, and incoming
events are applied once per animation frame.

**Rationale**: SC-007 asked for 5,000 lines with every line kept (amended 2026-12-12 to 500: see plan.md, "Deferred to project end"). `content-visibility` lets
the browser skip layout and painting of lines that are off screen, with no package and no
change to what assistive technology or a text search sees. Batching by frame keeps a burst
of events to one render.

**Gate**: an end-to-end test loads 500 lines (5,000 until 2026-12-12) and 2,000 items and measures that typing in
the columns field and scrolling the feed still respond within the specification's limits. If
it fails, the fallback is a hand-written window over the list, still with no dependency.

**Alternatives considered**: a virtual list package: one more dependency for something the
browser now does.

## R12. Components without a component library

**Decision**: the shared components are written in this feature on native elements: `button`,
`input` of type `radio`, `checkbox` and `number`, `fieldset`, `progress`, and `dialog` for
the confirmation.

**Rationale**: the native elements bring keyboard operation, focus handling and roles with
them (`dialog.showModal()` traps focus and closes on Escape). The screen needs about a dozen
components. A library would be a large dependency and its own visual language to override.

**Alternatives considered**: Radix or React Aria: correct, but more than this screen needs.
A CSS framework: the tokens are custom properties already.

## R13. State without a state library

**Decision**: two reducers in plain TypeScript: the trace state machine, and the workspace
(map, grid, selection, open step). React's own `useReducer` and context deliver them.

**Rationale**: both are pure functions of state and input, which is what makes them testable
without a browser. There is one screen and one user; nothing needs a cache, a store library
or a router.

**Alternatives considered**: XState for the state machine: six states and about a dozen
inputs do not justify it. A data-fetching library: eight requests, each made from one place.

## R14. End-to-end tests and scenarios

**Decision**: Playwright runs on the host against the running containers, Chromium only. The
scenario is a setting of the shared configuration, so a small runner goes through the six
scenarios in turn: it writes a copy of the configuration with that scenario and a short
pacing into a git-ignored folder under `config/`, recreates the stand-in container with
`$LIGHTMAPS_CONFIG` naming the copy, and runs the tests tagged for that scenario.

**Rationale**: FR-078 forbids changing the scenario from the screen, and a test-only request
for it would be a second contract. Restarting with a changed file is exactly what US7
describes. Each test runs in four Playwright projects: 1280 and 768 pixels wide, dark and
light.

**Offline**: Chromium is installed once with `npx playwright install chromium`, like the
one-time image build. After that the run makes no network request and needs no key. A test
blocks every request that does not go to the local address and fails if one is attempted.

**Alternatives considered**: one Compose project per scenario on different ports: six
stand-ins running at once for no gain. Playwright in a container: a large image and no
benefit on one developer's machine.

## R15. The stand-in's sample file

**Decision**: a small Universal VTT file made once with the toolbox's command line from a
plain generated image, committed as `standin/fixtures/sample.dd2vtt`, with the script that
made it.

**Rationale**: FR-092 asks for a real file that passes Feature 1's validation. The existing
exports in `data/` embed the owner's sample maps and are 2 to 3 megabytes each; those maps
are marked "for testing only". A generated image keeps the fixture small and free of that
restriction.

**Small** means under 100 kB, which is 100,000 bytes. The file as made is under 2 kB; the
bound is far above that, so that the script can change, and far below the megabytes of an
export that embeds a drawn map, so that such a file is never committed as the sample by
mistake. The toolbox's test of the sample checks this bound.

**The validation test** lives in the toolbox's test suite: it reads the fixture and runs
`validate_uvtt`'s check on it. The stand-in does not import the toolbox (Principle I), and
the toolbox's validation stays the only implementation of "valid". The end-to-end test then
checks that the downloaded bytes are the fixture's bytes, which carries the result to every
download (SC-017).

**Alternatives considered**: validating inside the stand-in with a copy of the schema: a
second, weaker definition of valid. Calling the toolbox container at run time: the owner
ruled out calling it in this feature.

## R16. The screenshots against the specification

All six images in `docs/design/` were read on 2026-12-10. They are the visual reference for
layout, spacing and component shapes. Where one disagrees with the specification, the
specification wins (Assumptions, "Visual reference"), and the screenshot is out of date in
that respect.

**What the six show**

| Screenshot | Shows |
|------------|-------|
| `210752` | Whole screen, dark, no trace yet, Model step open |
| `210803` | Panel, Map image step open |
| `210813` | Panel, Grid step open, a grid that fits exactly |
| `210830` | Whole screen, dark, trace running, Cancel trace |
| `210840` | Whole screen, dark, trace complete, Export step open |
| `210848` | Status area with the summary and the thinking feed |

**Where they are out of date**

| Screenshot | It shows | Specification | Plan |
|------------|----------|---------------|------|
| `210752`, `210830`, `210840` | No "Simulated" marker | FR-011: visible in every state with the stand-in | A badge in the top bar, before the provider indicators |
| `210752`, `210830` | A note beside each model: Fastest, Balanced, Most thorough | FR-035, as amended on 2026-12-10: a model may carry an optional `description` | Built, and no longer out of date: the note is the model's `description`, supplied by the configuration and shown at the right of the row, before "Last used" when both are present |
| `210752`, `210830`, `210840` | Grid and Traced geometry as checkboxes | FR-008, FR-062: switches | Switches, in the same place |
| `210752`, `210830`, `210840` | Map header: "12 × 8 cells", no cell size | FR-008: columns by rows with the cell size | "12 × 8 cells · 140 px" |
| `210752`, `210830`, `210840` | "Fit" as a label between the zoom buttons | FR-009: a way to return to the fitted view | The same place holds a button: it shows the zoom percentage, or "Fit", and returns to fit |
| `210752`, `210830`, `210840` | Walls and portals both as solid lines, differing in colour and thickness | FR-010: told apart by shape or line pattern | Portals dashed with a bar across each end (R10), on the map and in the legend |
| `210813` | A Rows field | FR-021: no control for rows | Rows as a read-only line, styled like the Cell size line beneath it |
| `210813` | A "Detect again" button | The contract has no such request | Not built |
| `210840` | A dashed circle around each light source | FR-098: a marker only | Marker only |
| `210840` | Export step with the download and no text | FR-054, FR-058: states the counts, and that the file is a fixed sample | Both sentences above the button |
| `210848` | Tool calls all look alike | FR-043: failed tool calls distinguished from successful ones | A failed call carries an error mark and the word "failed", not colour alone |

`210840` also shows a "Trace again with another model" button in the Export step. The
specification neither asks for it nor forbids it; it only opens the Model step. It is kept.

**Decided departures from the screenshots** (accepted by the owner on 2026-12-11, after the
components were built and seen in a browser). Each exists so that a state is never shown by
colour alone (FR-067, SC-012), except the last, which follows FR-062:

| Screenshots show | Built | Why |
|------------------|-------|-----|
| The current step's number as a filled circle like any other | The filled circle with a ring around it | "Current" is told from "done" by shape |
| Radio buttons filled when selected | An outlined circle with a dot when selected | The native radio shape; selected is told by the dot |
| Provider indicators as a name and words in a coloured pill | The same pill with a check mark (key set) or a dash (no key) before the text | The state has a mark as well as a colour and words |
| An unavailable primary button as a dimmed fill | No fill, a dashed edge, and the reason beneath | "Unavailable" looks the same on every control and is not a paler "available" |
| A "Light mode" button in the top bar | A switch labelled "Dark theme" | The theme is an on/off setting, and switches are the shared component for those |

Accepted on 2026-12-11 after User Story 1 was seen in a browser:

| Screenshots show | Built | Why |
|------------------|-------|-----|
| The map's frame hugging the image | The frame fills the map area and the image is fitted inside it, letterboxed on the map surface | The frame keeps its place and size when a map is replaced or cropped, and the drop zone, the map and the notices beneath share one area |
| Step 1's summary as the file name | The file name, shortened in the middle when it does not fit, so that its ending and extension stay visible; the size is in the map header and inside the step (FR-003) | Names that differ only at the end stay told apart |
| Nothing about changing theme | The change is instant: no transition runs while the theme changes, so no frame mixes the two themes. Other changes of state keep their transitions | Colours with a transition lagged behind text, which has none |

Accepted on 2026-12-11 after User Story 6 was seen in a browser:

| Screenshots show | Built | Why |
|------------------|-------|-----|
| "Last used" between the model's name and its description, wrapped on two lines (`210830`) | The badge at the far right of the row, after the description, on one line | The names start and the descriptions end on the same lines in every row, and the badge does not push a name onto a second line |
| Nothing of a reload | The Model step's header shows the restored model even while the step is unavailable for want of a map | The model is one of the three things remembered (FR-089); the header says what will be used before the step can be opened |
| Models of a provider without a key with no description (`210830`) | Their descriptions are shown, dimmed with the rest of the row | The row shows what the backend sent (FR-035); the reason they cannot be chosen is in the group's legend (FR-036) |

`docs/design-system.md` describes the components as built, not the screenshots.

**What no screenshot shows**, and is therefore designed from the tokens, the component
shapes above and the specification: the light theme; the drop zone; the 768 pixel layout
with the drawer; a crop offer and a refused value in the Grid step; the confirmation dialog;
a failed, capped or cancelled trace; the incomplete-trace Export step; rejection and error
messages. The light token values come from the design canvas the screenshots were taken
from, checked in R10.

The phase names, the feed text, the file name and the model names in the screenshots are
sample content.

**Measured from the screenshots** (they were taken at about 1900 pixels wide; the values
are those of the canvas source, which the images confirm):

| Part | Shape |
|------|-------|
| Top bar | Name at left in the heading face, 18 px; indicators and theme button at right; 12 px by 24 px padding; a line beneath |
| Provider indicator | Pill, 1 px border, 12 px text; green border and text when the key is set, neutral when missing |
| Panel | A third of the window wide, and not less than 380 px (tokens `--layout-panel-share`, `--layout-panel-min-width`; amended 2026-12-12), at the right, panel colour, a line at its left; steps separated by lines |
| Step header | 56 px high; a 26 px numbered circle (green when done, accent when current, neutral when not reached); title in the heading face, 15 px; summary at the right, 13 px, faint |
| Step body | Indented 58 px to align with the title; 12 to 14 px between blocks |
| Model row | 44 px high, raised colour, 8 px radius, 2 px apart; group label above in 12 px capitals |
| Primary button | Accent fill, 48 px high, 8 px radius, full width of the step body; Cancel trace is the same size with a 2 px outline and no fill |
| Secondary button | 44 px high, 1 px border, 8 px radius |
| Suggestion | Pill, 44 px high, raised colour, 1 px border |
| Value line (Cell size) | Raised colour, 8 px radius, label left, value right in bold |
| Map header | File name bold, details faint, at left; switches and 44 px square zoom buttons at right |
| Map | Centred, at most 1020 px wide, 10 px radius, 1 px line, on the map surface colour |
| Legend | One row beneath the map, 13 px, muted |
| Status area | Same width as the map, panel colour, 10 px radius, 14 px by 16 px padding |
| Summary | Badge, then counts with the number in the heading face at 18 px and its label muted; model, time and cost at the right |
| Feed | Heading in 12 px capitals; each line a 64 px faint label then monospace text at 13 px; scrolls within a fixed height |
