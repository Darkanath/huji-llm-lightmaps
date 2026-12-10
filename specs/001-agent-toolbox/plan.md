# Implementation Plan: Agent Toolbox

**Branch**: `001-agent-toolbox` | **Date**: 2026-12-09 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/001-agent-toolbox/spec.md`

## Summary

Build the agent toolbox as one Docker container: a FastMCP server that exposes 14 deterministic
tools over streamable HTTP to the agent service and to any other MCP client. The tools cover
image inspection, grid detection and conversion, geometry clean-up, and Universal VTT export.
No tool calls an AI model.

The code is layered inward: Pydantic models, then pure core functions, then a file store, then
two adapters (the MCP server and a command line). Images and documents never travel through a
tool call; tools exchange identifiers for files on a shared volume. Geometry is always in grid
cells, and pixels appear only where an image is involved.

Research ([research.md](research.md)) verified the library behaviour this depends on and
compared detection approaches on six real maps. It found one significant risk, described under
[Risks](#risks): raw candidate detection returns thousands of segments per map.

## Technical Context

**Language/Version**: Python 3.12 (Ubuntu 24.04 system interpreter)

**Primary Dependencies**: FastMCP 4.2.8, Pydantic 2.14.4, NumPy 2.5.5, OpenCV headless
5.1.0.95, Pillow 13.0.0, Shapely 2.2.0, jsonschema 4.26.0. All pinned in `uv.lock`
(uv 0.13.13).

**Storage**: files on one Docker volume (`lightmap-data`, mounted at `/data`), addressed by
content hash. No database.

**Testing**: pytest 9.2.0 with Hypothesis 6.170.35 and pytest-asyncio 1.5.0; ruff 0.17.6;
pyright 1.1.414 in strict mode.

**Target Platform**: Linux container (`ubuntu:24.04` base), CPU only, run with Docker Compose.

**Project Type**: one backend service (MCP server) with a command-line adapter.

**Performance Goals**: on a 4000 by 4000 pixel map, every tool returns within 10 seconds, and
every tool except `propose_grids` and `detect_segments` within 2 seconds (SC-012). Measured in
research: grid proposal under 10 ms and line detection under 250 ms on 1750 to 2400 pixel maps.

**Constraints**: deterministic output (FR-001); runs with no network (FR-007); no AI model
(FR-008); no GPU; images up to 8192 pixels in, 4096 pixels out.

**Scale/Scope**: 14 tools, 29 JSON Schemas, one container, a single developer. One local user
at a time; no authentication.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Checked against constitution v1.1.0 before research and after design, and again against
v1.2.0 on 2026-12-09 after Principle VII was amended. Result each
time: **pass, with one recorded deviation** (Principle XIII, see Complexity Tracking).

| Principle | Status | How this plan meets it |
|-----------|--------|------------------------|
| I. Container-First Architecture | Pass | The toolbox is its own container, in Python, started by `docker compose up`. Its two interfaces to other containers are documented and versioned: the MCP tools and the store layout. The only shared state is the declared volume `lightmap-data`. No code is shared: the agent service implements the store layout itself. |
| II. No Model Training | Pass | Classical image processing only. No weights are downloaded or shipped. Learned edge detectors were rejected for this reason. |
| III. Provider-Agnostic Models | Not applicable | No model is called. |
| IV. Agents Propose, Code Decides | Pass | This feature is the deterministic code the principle names: grid math, coordinate transforms, merging and deduplicating across seams, UVTT serialization. Every input and output is schema-validated. LangGraph belongs to the agent feature. What the map contains is decided by the agent alone (spec FR-065 to FR-069, see [Authorship](#authorship)): the code measures and cleans up, and never creates, classifies or removes geometry on its own. |
| V. Human-Overridable Pipeline | Pass | Every tool takes the grid as input, so a user-supplied grid is used exactly as given. A grid's `source` and `confirmed` values pass through untouched, so later stages can tell user input from inference. |
| VI. Segment, Verify, Merge | Pass | `clip_geometry`, `translate_geometry` and `combine_areas` work per area. Tools are stateless, so one area's failure cannot affect another. |
| VII. Output Correctness | Pass | `assemble_uvtt` validates before it stores, and returns a document or an error, never an invalid document. Coordinates are in grid units from the supplied grid. The image is embedded byte for byte. Any unconfirmed grid is refused. The one exception the principle allows, an explicitly requested unconfirmed export, is flagged in the tool result and inside the document, with the grid's source and confidence. |
| VIII. Evaluation Is a Feature | Not applicable | Scoring against ground truth is out of scope for this feature. Golden files here detect change in tool output; they are not the evaluation set. |
| IX. Observability and Cost Control | Not applicable to LLM tracing | No LLM call, no cost, no job. Each tool call is logged with tool name, duration and outcome. |
| X. Secrets and Data | Pass | No API key is read. Maps stay on the local volume. The server makes no outbound request. Tool arguments are not logged. |
| XI. Testing Discipline | Pass | Core is written test-first. The suite runs offline. Contract tests cover both inter-container interfaces. |
| XII. Simplicity | Pass | One service. Each dependency beyond the owner's list is justified below. |
| XIII. Interface Quality | Deviation | The principle says the design system is defined in the first feature. This first feature has no user interface. Recorded in Complexity Tracking. |

**Dependencies beyond the project owner's list** (Principle XII requires each to be justified):

| Dependency | Why it is needed | Simpler alternative rejected because |
|------------|------------------|--------------------------------------|
| jsonschema | The owner requires the Universal VTT format to be a JSON Schema file used by builder and validator; something must evaluate it | Hand-written checks would duplicate the schema and drift from it |
| pytest-asyncio | FastMCP's client is asynchronous, and its testing guide requires this plugin | Wrapping every test in `asyncio.run` hides failures and repeats boilerplate |

**Additions beyond the first draft of this plan**, each small and each for a stated reason:
`compose.dev.yaml` (lets a person open the images tools return), `tools/` (lets the four tool
groups be built in parallel), `invoke.py` (one error mapping for both adapters),
`catalogue.py` and `contracts_export.py` (the two generators the owner asked for), and
`scripts/measure_candidates.py` (the detection gate).

Rejected to keep the design small: a web framework around the MCP app, a command-line library
(the standard library's `argparse` is enough), an import-checking library (one test replaces
it), a database.

## Project Structure

### Documentation (this feature)

```text
specs/001-agent-toolbox/
├── plan.md              # This file
├── research.md          # Phase 0: verified library behaviour, measured detection approaches
├── data-model.md        # Phase 1: entities, rules, identifiers, defaults
├── quickstart.md        # Phase 1: how to run and validate
├── contracts/
│   ├── README.md            # What the contracts are, how they are generated and versioned
│   ├── tool-catalogue.md    # Name, agent-facing description, inputs, outputs, errors per tool
│   ├── store-layout.md      # The shared volume contract
│   ├── uvtt.schema.json     # The Universal VTT format
│   ├── models.py            # Draft Pydantic models the schemas are generated from
│   └── schemas/             # 29 generated JSON Schemas: <tool>.input.json, <tool>.output.json
└── tasks.md             # Phase 2 (/speckit-tasks; not created by this command)
```

### Source Code (repository root)

```text
compose.yaml                     # toolbox service, lightmap-data volume, health check
compose.dev.yaml                 # development override: binds the volume to ./data so returned images can be opened
.mcp.json                        # project-level MCP configuration for Claude Code
docs/
└── tool-catalogue.md            # generated by `toolbox catalogue`

toolbox/
├── Dockerfile                   # ubuntu:24.04, system Python 3.12, uv sync --frozen, non-root
├── pyproject.toml               # dependencies, ruff, pyright strict, pytest configuration
├── uv.lock
├── contracts/                   # generated by `toolbox export-contracts`
│   ├── schemas/
│   └── uvtt.schema.json
├── src/toolbox/
│   ├── config.py                # reads every size, limit and tolerance from the shared file (FR-070)
│   ├── models/                  # layer 1: Pydantic models, data only
│   │   ├── common.py            #   points, rectangles, Grid, GeometrySet, Provenance, ImageResult
│   │   ├── image.py
│   │   ├── grid.py
│   │   ├── geometry.py
│   │   ├── export.py
│   │   └── errors.py            #   ToolErrorBody
│   ├── core/                    # layer 2: pure functions, no I/O, no FastMCP
│   │   ├── errors.py            #   typed errors, one class per error code
│   │   ├── image.py             #   crop, grid overlay, geometry overlay
│   │   ├── grid.py              #   propose, convert, snap
│   │   ├── geometry.py          #   detect, merge, join, clip, translate, combine
│   │   └── export.py            #   assemble, validate
│   ├── store/                   # layer 3: files by identifier on the volume
│   │   ├── ids.py
│   │   ├── images.py
│   │   └── documents.py
│   ├── tools/                   # layer 4: one module per tool: its agent-facing description
│   │   └── <tool>.py            #   and a run function (load from store, call core, save)
│   ├── registry.py              # the single table of tools, built from tools/
│   ├── invoke.py                # the one entry point both adapters call: validate, run, map errors
│   ├── catalogue.py             # generates docs/tool-catalogue.md from the registry
│   ├── contracts_export.py      # generates contracts/schemas/ from the models
│   ├── server/                  # layer 5a: MCP adapter
│   │   ├── app.py               #   FastMCP instance, health route, run settings
│   │   ├── register.py          #   turns registry entries into MCP tools with flat arguments
│   │   └── middleware.py        #   error mapping, one log line per call
│   └── cli.py                   # layer 5b: command-line adapter over the same registry
├── scripts/
│   └── measure_candidates.py    # the detection gate's measurement (research R6); tested, not shipped in the image
├── samples/
│   ├── maps/                    # six sample maps with reference files and labels.json; for testing only
│   ├── requests/                # example input for each tool
│   └── golden/                  # expected output for grid proposal, detection and export
└── tests/
    ├── unit/                    # core, test-first; one file per core module
    ├── property/                # Hypothesis properties
    ├── golden/                  # compares output with samples/golden
    ├── contract/                # schema drift, catalogue drift, layering, store layout
    └── integration/             # starts the container, calls every tool through an MCP client
```

**Structure Decision**: one service directory, `toolbox/`, at the repository root, beside the
directories later features will add for the agent service and the frontend. `compose.yaml` and
`.mcp.json` are at the root because they describe the whole system. Inside the package,
imports point inward only (models ← core ← store ← tools ← server and cli), enforced by a test.

## Design

### Layers

| Layer | May import | Must not |
|-------|------------|----------|
| `models` | `config`, Pydantic, the standard library | Anything else in the package |
| `core` | `models`, `config`, NumPy, OpenCV, Pillow, Shapely, jsonschema | Read or write files, read the environment, import FastMCP, `store`, `server` or `cli` |
| `store` | `models`, `config`, `core.errors`, Pillow, the standard library | Import any other `core` module, `tools`, `server` or `cli` |
| `tools`, `registry`, `invoke`, `catalogue`, `contracts_export` | `models`, `config`, `core`, `store` | Import `server` or `cli` |
| `server`, `cli` | Everything above | Contain tool logic |

Core functions take decoded images as arrays and return arrays; the adapters load and save.
`core.export` receives the Universal VTT schema as a parsed value, loaded by the adapter.

The `store` row was amended on 2026-12-09 by the project owner's decision (task T019): the
store raises the typed errors of `core.errors` for `image_not_found`, `image_unreadable` and
`image_too_large`, and needs Pillow to check an image's real type and size. It imports no other
core module.

The `models` row was amended on 2026-12-10 by the project owner's decision (FR-070): the
models take their defaults and bounds from `config`, so the schemas the server advertises
follow the shared configuration. `config` itself imports nothing from the package, so the
layers stay acyclic.

The owner's structure describes core as working on "plain data" with "no framework imports".
This plan lets core import the Pydantic models and treats them as that plain data. The
alternative, separate dataclasses in core with a mapping layer, is described in research R11.
**Confirmed by the project owner on 2026-12-09.**

### Authorship

Added to the spec on 2026-12-09 (FR-065 to FR-069): every wall, door and light in a document
comes from an agent decision. The design meets it structurally:

- `Candidate` and `Chain` have no field that classifies them, and `detect_segments` is
  registered as not writing to the store. Its result is a list of hints, never a geometry
  set.
- `assemble_uvtt` is the only tool that writes a document, and it builds one only from the
  `GeometrySet` in its input, which the agent writes with explicit coordinates. No tool takes
  candidates as input or converts them.
- The tools that change geometry return only items derived from their input: every output
  item carries the identifier of an input item of the same kind (a merged wall takes the
  smallest of its sources' identifiers), and provenance lists every change and removal.
  `snap_points` reports, per point, whether it moved, where to and how far.
- The registry holds exactly the 14 tools in the spec, none of which detects doors or lights.

A test calls `detect_segments` on a store holding a map and a Universal VTT document and
checks that every stored file is byte for byte unchanged and nothing was added.

### One registry, two adapters

Each tool has one small module in `tools/` holding its agent-facing description and a `run`
function that loads from the store, calls core and saves. `registry.py` collects them into one
table: name, description, input and output models, `run`, and whether the tool writes to the
store. Keeping one module per tool lets the four tool groups be built in parallel without
editing a shared file. The MCP server and the
command line both build themselves from this table, so a tool cannot exist in one and not the
other, and descriptions, schemas and the catalogue come from a single source.

### Server

- `FastMCP("lightmap-toolbox", version=<contract version>)`, run with `transport="http"`,
  `host="0.0.0.0"`, `port=8000`, `stateless_http=True`.
- `host_origin_protection=True`, with `allowed_hosts` from `TOOLBOX_ALLOWED_HOSTS` (default
  `["toolbox"]`). Verified: the service name is accepted on any port, loopback names are
  accepted, anything else gets 421 (research R3).
- `/health` returns status and contract version, and backs the Compose health check.
- Tools are registered with flat arguments generated from each input model (research R4).
- One middleware converts typed core errors and input validation failures into tool errors
  with the JSON body in `tool_error.json`, and writes one log line per call.

### Errors

Both adapters call one function, `invoke`, which validates the arguments, runs the tool and
turns any failure into the standard error body. The command line and the server therefore
cannot report the same failure differently. The server's middleware only hands FastMCP's own
argument rejections to the same mapping.

Core raises one typed error per error code. Each carries the field at fault, what is
acceptable and the remedy. An unexpected exception becomes `internal_error` with no detail in
the message and the traceback in the log. The full list of codes is in the tool catalogue.

### Determinism

No randomised algorithm; a defined order for every list; floats rounded once at the output
boundary; identifiers derived from content; OpenCV thread count fixed (research R10).

### Compose

```text
services:
  toolbox:   build ./toolbox, port 8000, volume lightmap-data:/data, health check on /health
volumes:
  lightmap-data
```

A development override binds the volume to a host directory, so a person or Claude Code can
open the images tools return.

## Testing

Core is written test-first: each test exists and fails before the function it covers.

| Kind | What it covers |
|------|----------------|
| Unit | Every core function; every error code; every edge case in the spec; `detect_segments` leaves the store and every stored document unchanged |
| Property (Hypothesis) | Pixel/grid conversion round-trips to within 0.01 pixel. Snapping is idempotent. Merging is idempotent and order-independent. Combining areas is order-independent. Clip then translate round-trips. Every input identifier is accounted for in provenance. Every output item of a geometry tool carries an input identifier of the same kind. After joining, no two ends are closer than the tolerance without coinciding. |
| Golden | `propose_grids`, `detect_segments` and `assemble_uvtt` on each sample map, compared with committed expected output |
| Contract | Committed schemas equal what the models generate. Advertised tool schemas equal the committed schemas. The catalogue equals what the registry generates. Imports point inward. The store follows `store-layout.md`. |
| Integration | Builds and starts the container, then through an MCP client: for each of the 14 tools, its schema, its description, one success and one error. Also the health route and the host check. |

Everything except the integration tests runs with no Docker and no network. The integration
tests need Docker and are selected with a marker. They run against a built image and make no
network call themselves; building the image needs the network once. This is how Principle XI's
"runs offline" rule is met.

Generated test images (a grid at a known size and offset; known straight, diagonal and curved
lines) carry the success criteria that need an exactly known answer: SC-003, SC-005, SC-006
and SC-014.

## Deliverables beyond the standard plan artifacts

| Deliverable | Now | After implementation |
|-------------|-----|----------------------|
| One JSON Schema per tool input and output, generated from the Pydantic models | 29 files in `toolbox/contracts/schemas/`, generated from `toolbox/src/toolbox/models/` (the design copies were removed in T090) | Regenerated by `toolbox export-contracts`; drift fails a test |
| Tool catalogue | `docs/tool-catalogue.md` (the design copy was removed in T090) | Generated by `toolbox catalogue` into `docs/tool-catalogue.md` |
| Project-level MCP configuration for Claude Code | Planned, not created: the server does not exist yet | `.mcp.json` pointing at `http://localhost:8000/mcp` |

## Risks

| Risk | Evidence | Handling |
|------|----------|----------|
| **Candidate detection returns too many segments to choose from** | Measured: 1,100 to 23,000 raw candidates per map; the 100 strongest cover 6% to 61% of true wall length (research R6) | Merge before ranking; a strength score that compares the two sides of an edge; detection by region. **The first geometry task re-measures this** against a stated target before the remaining geometry tools are built, and the owner decides if it is missed. |
| `propose_grids` must tell drawn grid lines from a repeating floor pattern, to mark a proposal detected or estimated (FR-060) | Not yet demonstrated: research measured peak height only, which does not separate the two (research R5) | Conservative rule: when unsure, mark estimated. The signal is chosen and measured in the first grid task. SC-004 is provisional. |
| A grid origin away from the image corner may import misaligned | Not verified in any virtual tabletop (research R9) | Checked by hand in quickstart step 7 and recorded |
| Image bytes change when a library is upgraded | Identifiers are hashes of bytes | The lockfile fixes versions; golden files are regenerated and reviewed on upgrade |

## Differences from the spec

The spec was updated on 2026-12-09 to match this plan, by the project owner's decision. These
points, which began as differences, are now in the spec:

| Point | Now in the spec as |
|-------|--------------------|
| Geometry in grid units only; pixels only where an image is involved | FR-058, "Where pixels appear" |
| The missing-cell-size refusal applies to `detect_segments` alone | FR-053 |
| Tolerances are fractions of a cell, supplied or defaulted | FR-049 |
| `snap_points` takes a list | FR-022, FR-024 |
| Export refuses a fractional cell size and never rounds it | FR-059 |
| JPEG accepted as an embedded image | Assumption "Embedded image type" |
| Three merging tolerances | Assumption "Merging tolerances" |
| Tool identifiers | Overview table |

The authorship rule (FR-065 to FR-069) was added to the spec on 2026-12-09 by the project
owner. The design already met it; the catalogue's description of `detect_segments`, which
called candidates "candidate wall segments", was reworded to describe them as unclassified
hints, and the data model and tasks were updated to test the rule.

SC-004 was restated and approved on 2026-12-09. It is provisional until the test set holds 20
labelled maps with no drawn grid and no repeating pattern. No difference remains open.

Re-checked by task T001 on 2026-12-09: every point above is present in `spec.md` as stated
(FR-022, FR-024, FR-049, FR-053, FR-058, FR-059, the two assumptions, the identifier table,
and SC-004), and the unconfirmed-export rules (FR-056, FR-062 to FR-064) agree with the
plan's Principle VII row. No difference found.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| Principle XIII says the design system is defined in the first feature; this first feature defines none | The toolbox has no user interface, so there is nothing for a design system to style | Defining tokens and components now, with no screen to use them, would be speculative work that the first real interface would redo. The design system is defined by the first feature that has an interface. A wording amendment to the constitution ("the first feature with a user interface") would remove the deviation. |
