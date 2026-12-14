# VTT Lightmap Tracer

Turns a battlemap image into a [Universal VTT](https://arkenforge.com/universal-vtt-files/)
file with walls, doors and lights, so the map can be imported into a virtual tabletop with
line-of-sight and dynamic lighting already set up.

Hosted multimodal LLMs (OpenAI, Google Gemini, Anthropic Claude) recognise what is a wall or a
door. Plain, tested Python does everything exact: grid math, coordinates, geometry clean-up and
writing the file. No model is trained and no GPU is needed.

## Status

Feature 001, the agent toolbox, is built: 14 deterministic tools served over MCP, from one
Docker container, with a command line over the same tools. No agent uses them yet; that is a
later feature.

Feature 002, the workspace screen, is built: one page to upload a map, check its grid, start a
trace and watch the walls, doors and lights appear. It talks to a stand-in backend that plays
scripted scenarios, and since Feature 003 to the real backend.

Feature 003, the single-pass trace, is built: the `tracer` service is the real backend of the
workspace screen. One model from Anthropic, OpenAI or Google looks at the map through the
toolbox and places walls, portals and light sources; the screen shows them as they are placed
and downloads the Universal VTT file. Running a trace from a command line was planned and
not built.

Feature 004, the orchestrated trace, is being built: a team traces the map in place of the one
model. An orchestrator reads the map and writes a brief; a walls role, a portals role and a
light sources role place items; a reviewer changes, removes or accepts them; the orchestrator
checks the whole map last. Items appear as provisional, with a broken line, and turn solid
when accepted. The map can be cut into overlapping tiles, traced one at a time. The single
agent of Feature 3 is still there, chosen in the configuration.

Feature 005, the trace evaluation, is built: the `evaluation` command scores a trace against a
lightmap the owner made by hand for the same map, by plain Python with no model, no network and
no key, and compares two runs or two traces. The first report scores 31 traces. The results
README is written in a separate session. See [Scoring traces](#scoring-traces).

| Feature              | Spec                                                         | State     |
|----------------------|--------------------------------------------------------------|-----------|
| 001 Agent toolbox    | [specs/001-agent-toolbox/spec.md](specs/001-agent-toolbox/spec.md) | Implemented; import into a virtual tabletop being checked by hand |
| 002 UI workspace     | [specs/002-ui-workspace/spec.md](specs/002-ui-workspace/spec.md) | Implemented; hand checks pending (T121) |
| 003 Single-pass trace | [specs/003-single-pass-trace/spec.md](specs/003-single-pass-trace/spec.md) | Implemented and closed; the command line dropped, grid proposals on gridless maps deferred |
| 004 Orchestrated trace | [specs/004-orchestrated-trace/spec.md](specs/004-orchestrated-trace/spec.md) | Being built; the results with real providers not yet made |
| 005 Trace evaluation | [specs/005-trace-evaluation/spec.md](specs/005-trace-evaluation/spec.md) | Implemented; the results README is pending |

What each tool does, accepts and returns, and every error it can give:
[docs/tool-catalogue.md](docs/tool-catalogue.md).

## Starting the toolbox

You need Docker with Docker Compose. No API key and no network access are needed once the
image is built.

```bash
docker compose up --build toolbox
curl -s http://localhost:8000/health    # {"status":"ok","version":"0.1.0"}
```

The MCP endpoint is `http://localhost:8000/mcp` from the host and `http://toolbox:8000/mcp`
from other containers. Claude Code started in this repository finds it through `.mcp.json`.

To open the images and files the tools return, start it with the development override,
which keeps the store in `./data`:

```bash
docker compose -f compose.yaml -f compose.dev.yaml up --build toolbox
```

Every size, limit and tolerance (the largest map, the largest returned image, every tolerance
default, and so on) is read at startup from the shared configuration file,
[`config/lightmaps.toml`](config/lightmaps.toml). It lists every setting at its default;
uncomment and change one, then restart the toolbox. Compose mounts the file; on the command
line, name it with `export LIGHTMAPS_CONFIG="$PWD/../config/lightmaps.toml"`. Without it,
every setting has its default.

Any tool also runs from the command line, without the server (uv 0.13 and Python 3.12):

```bash
cd toolbox
export TOOLBOX_DATA_DIR="$PWD/../data"
uv sync --frozen
uv run toolbox import-image samples/maps/tavern_map_grid.png
uv run toolbox propose_grids --input samples/requests/propose_grids.json
```

The tests run in three groups, from `toolbox/`:

```bash
uv run pytest                  # unit, property, golden and contract tests; offline
uv run pytest -m integration   # builds and starts the container; needs Docker
uv run pytest -m performance   # times every tool on a 4000 pixel map; run it alone
```

[specs/001-agent-toolbox/quickstart.md](specs/001-agent-toolbox/quickstart.md) walks a map
from image to Universal VTT file, and shows how to run the tests.

## Starting the workspace

The screen has two backends, and **only one of them may run at a time**: both answer to the
name `backend`, which is where the frontend sends `/api/`. Stop one before starting the
other (`docker compose down` stops everything).

**The real backend**, the `tracer` service, which calls the model providers:

```bash
cp .env.example .env        # once; then put the keys you have into .env
mkdir -p data/records       # once, for the development override below
docker compose up --build
```

Open <http://localhost:8080>. This starts the toolbox, the tracer and the frontend.

- **Keys** are read from `.env` at the repository root when the tracer starts:
  `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GOOGLE_API_KEY`. The file is ignored by git and is
  optional: a provider without a key is shown as having none, and its models cannot be
  chosen. A key is never logged, recorded or sent anywhere but to its provider. After
  changing `.env`, run `docker compose up -d --force-recreate tracer`.
- **Records**: every trace that started leaves one file,
  `<UTC start>-<trace id>.jsonl`, when it ends, however it ends. With the command above they
  are in the Docker volume `lightmap-records`, at `/records` in the tracer's container
  (`docker compose cp tracer:/records ./records` copies them out). Started with the
  development override, `docker compose -f compose.yaml -f compose.dev.yaml up --build`,
  they are in `./data/records`. They are kept until you delete them.
- The models, their effort levels and prices, the cap on a trace's cost and its other limits
  are in [`config/lightmaps.toml`](config/lightmaps.toml), under `[tracer]`.
  [tracer/README.md](tracer/README.md) says more.

### Who traces

`agent` under `[tracer]` in [`config/lightmaps.toml`](config/lightmaps.toml) says who traces:
`"team"` (the default) or `"single"`, the one agent of Feature 3. The team's settings are
under `[tracer.team]`. `budget_cap`, `step_limit`, `max_trace_seconds` and
`[[tracer.phases]]` under `[tracer]` govern the single agent only. After a change to the
file, run `docker compose up -d --force-recreate tracer`.

**The switch "Segment the map"** is at the top of the Model step, off at first. The screen
remembers it after a reload. On, the team cuts the map into tiles of 14 by 14 cells that
overlap by at least 3 (`tile_size_cells` and `tile_overlap_cells` under
`[tracer.team.segmented]`) and traces them one at a time. Off, the whole map is one tile. It
cannot be changed while a trace runs. The switch is shown when the team traces and with the
stand-in. It is not shown when `agent = "single"`: the single agent does not cut the map.

**The limits of a trace of the team** are not those of the single agent:

- The whole map as one tile: `budget_cap` and `max_trace_seconds` under
  `[tracer.team.unsegmented]` (2.00 USD and 900 seconds). A map no larger than one tile is
  held to these with the switch on too.
- A map cut into `n` tiles, `n` above 1: a fixed part plus a part per tile, under
  `[tracer.team.segmented]`. The cap is `budget_cap_fixed + n * budget_cap_per_tile` and the
  time limit is `max_trace_seconds_fixed + n * max_trace_seconds_per_tile`. With the
  committed values that is 1.00 + 4 × 1.00 = 5.00 USD and 300 + 4 × 360 = 1,740 seconds
  for 4 tiles, and 10.00 USD and 3,540 seconds for 9.

**Comparing ways of tracing.** Each is one setting in `config/lightmaps.toml`. Restart the
tracer after the change:

| To compare | Set |
|------------|-----|
| The single agent | `agent = "single"` under `[tracer]` |
| No candidate lines | `hand_over_candidates = false` under `[tracer.team]`. The walls role is no longer handed the lines the toolbox finds in its tile. It can still ask for them with `detect_segments`. |
| A model per role | `model = "<model id>"` under `[tracer.team.roles.<role>]`, for `orchestrator`, `walls`, `portals`, `lights` or `reviewer`; for example `model = "claude-opus"` under `[tracer.team.roles.reviewer]`. `"user"` is the model picked on the screen. The id must be a configured model, or the tracer does not start. |

**A role's model of another provider sends the map to that provider.** The map's image and
the pictures cut from it go to the provider of each role's model. A role whose model is
OpenAI's sends them to OpenAI, even when the model picked on the screen is Claude. A start
needs the key of every provider it would use. It is refused, naming the role and the
provider, when one is missing. The screen shows only the model picked there. The models of
the roles are visible only in the configuration and in the record.

Each trace's record says who traced (`agent`), the tiles, and each role's model and
provider. Its last line counts the toolbox calls per role, per tile and per tool:
`tail -n 1 data/records/<file>.jsonl | python3 -m json.tool`. A record of the single agent
is the same as in Feature 3.

**The stand-in**, which plays scripted scenarios and calls no provider; it needs no key:

```bash
docker compose down
docker compose up --build toolbox standin frontend
```

The screen then shows a "Simulated" marker. The screen's end-to-end tests run against the
stand-in and start it themselves, from a stopped stack.

The stand-in ([`standin/`](standin/)) answers the workspace's contract from a scripted
scenario. The scenario is a setting, not a control on the screen: in
[`config/lightmaps.toml`](config/lightmaps.toml), under `[standin]`, set `scenario` (default
`success`) and `duration_seconds` (default 30, the time the scenario's events are spread
over), then run `docker compose up -d --force-recreate standin`. The seven scenarios are the
files in [`standin/scenarios/`](standin/scenarios/):

| Scenario          | What it plays |
|-------------------|---------------|
| `success`         | A trace that completes: four phases, reasoning, tool calls (one fails), walls, portals and lights. |
| `failure`         | The provider stops answering in the second phase, after five walls. |
| `capped`          | The trace reaches its budget in the third phase. |
| `no-key`          | One provider (`google`) has no key; a trace started with one of its models is refused. |
| `estimated-grid`  | The grid proposal is an estimate to check by eye, not a detected grid. |
| `rejected-upload` | Every upload is refused as not an image. |
| `changes`         | Items placed as provisional in three phases, then two changed, two removed, a wall opened for a portal, and two acceptances, each with who and why in the feed. |

The stand-in holds a single map, so keep one browser tab on the workspace.

### The side panel

The panel's steps, top to bottom: Map image, Grid, Model, Tracing, Export. Tracing, the
thinking feed, comes before Export; it stays open beside the other steps, so the feed can be
watched while the Model step, with Cancel trace, is open.

### The map

- Below the layout switch width (1024 px, `--layout-switch-width` in
  `frontend/src/design/tokens.css`) the panel is a drawer over the map, opened and closed
  with its button. At or above it the panel is fixed beside the map.
- Zoom and pan, each with the same result on the map and its layers:
  - the zoom out, Fit and zoom in buttons above the map;
  - the plus and minus keys while the map has the focus;
  - the arrow keys, while the map is zoomed in, move the view;
  - dragging a zoomed map;
  - the wheel moves a zoomed map; Control with the wheel, which is also what a pinch on a
    trackpad sends, zooms at the pointer.

## Testing the workspace

```bash
cd frontend
npm ci
npm run check      # type check and lint
npm test           # unit and component tests; offline
npm run contract   # the contract tests
npm run e2e        # end to end, against the containers

cd ../standin
uv sync --frozen
uv run pytest      # the stand-in's tests; offline
```

The end-to-end tests drive Chromium against the running containers, in two projects:
`1280-dark` and `1280-light` (width in pixels, theme). Only laptop width is supported and
tested; the drawer layout below 1024 px stays in the code, untested. One run
takes about 19 minutes. Narrow it by passing arguments after
`--`:

```bash
npm run e2e -- --project=1280-light
npm run e2e -- --grep "us2-grid"
npm run e2e -- --grep-invert performance
npm run e2e -- --build          # builds the stand-in and frontend images first
```

Without `--build` nothing is built, so after a change under `frontend/src` or `standin/`
rebuild first. The images are not rebuilt otherwise.

- Stop the real backend first: `docker compose stop tracer`. It holds the network name
  `backend` together with the stand-in and would answer some of the tests' requests. With
  the tracer running, the script says so in one line and exits with 1; it does not stop it.
- Run one suite at a time.
  The stand-in holds a single map, so the workspace must not be open in a browser while the end-to-end suite runs.
  A second page replaces the map of the test that is running.
- `frontend/scripts/e2e.mjs` plays the scenarios one after another. It writes a copy of the
  configuration for each into `config/.e2e/` (ignored by git), recreates the stand-in on it,
  and at the end puts the stand-in back on the committed configuration. If the run is killed,
  `docker compose up -d --force-recreate standin` does it.
- Tags in a test's title choose where it runs. `@scenario:<name>` names the scenario it needs;
  with no tag a test runs under `success`. `@one-project` runs it in `1280-dark` only;
  `@one-theme` runs it in the dark theme.
- `long-feed` is a scenario for the performance test only: 2,000 items and 2,000 feed
  lines. It is made into `config/.e2e/long-feed.json` and mounted by
  [`compose.e2e.yaml`](compose.e2e.yaml), which nothing else uses. It is never in
  `standin/scenarios/`, so the stand-in's image holds exactly the seven scenarios above.

[specs/002-ui-workspace/quickstart.md](specs/002-ui-workspace/quickstart.md) walks through
the workspace and its hand checks.

## Scoring traces

`evaluate` scores traces against the owner's references and compares runs. It reads files,
starts no trace and needs no key, no network and no running service. On a clone, once, from
the repository root: `mkdir -p out data/records` (Docker would otherwise create them owned by
root).

```bash
docker compose run --rm evaluation score evaluation/traces --label my-run
docker compose run --rm evaluation compare 2026-12-14-final my-run
```

- `score PATH... --label LABEL [--date YYYY-MM-DD]` scores every record (`.jsonl`) and
  export (`.dd2vtt`, `.df2vtt`, `.uvtt`) under the paths and writes a report, a data file and
  one picture a trace into `docs/results/evaluation/`. It never writes over a file there.
- `compare FIRST SECOND [--first-trace ID] [--second-trace ID]` prints the difference between
  two runs, or between two traces, from their data files alone. A name is looked up in the
  results folder.

Where things are:

| What | Where |
|---|---|
| Settings | `[evaluation]` in `config/lightmaps.toml` |
| References | `evaluation/references/` |
| Records and the stage list | `evaluation/traces/`, with `stages.toml` |
| The owner's own traces | `out/traces/` and `data/records/`, mounted read only |
| Results | `docs/results/evaluation/` |

The container is given only `config`, `evaluation`, `docs/results`, `out` and `data/records`.
A trace anywhere else is scored without Docker, with the same subcommands:

```bash
LIGHTMAPS_CONFIG="$PWD/config/lightmaps.toml" uv run --project evaluation evaluate score PATH --label LABEL
```

[specs/005-trace-evaluation/quickstart.md](specs/005-trace-evaluation/quickstart.md) walks
through it, and [evaluation/README.md](evaluation/README.md) describes the project.

## How the project is run

The project follows spec-driven development with [Spec Kit](https://github.com/github/spec-kit).

- [.specify/memory/constitution.md](.specify/memory/constitution.md) holds the project's
  principles. It overrides other guidance.
- `specs/NNN-feature-name/` holds each feature's specification, plan and tasks.
- `.claude/skills/` holds the Spec Kit commands (`/speckit-specify`, `/speckit-plan`, ...).

## Planned shape

- Every component in its own Docker container, started together with one Docker Compose
  command on a CPU-only laptop.
- One React + TypeScript frontend container; Python backend services.
- Multi-agent orchestration with LangGraph; the model of each agent role is the one picked on
  the screen unless the configuration gives the role its own.
- A fixed set of reference maps with ground truth, used to compare models on quality, latency
  and cost.

## API keys

API keys are read from environment variables, which Docker Compose takes from `.env` at the
repository root (see [Starting the workspace](#starting-the-workspace)). They are never
logged or written to a record. Do not commit `.env` files.
