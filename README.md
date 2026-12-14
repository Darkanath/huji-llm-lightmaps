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

| Feature              | Spec                                                         | State     |
|----------------------|--------------------------------------------------------------|-----------|
| 001 Agent toolbox    | [specs/001-agent-toolbox/spec.md](specs/001-agent-toolbox/spec.md) | Implemented; import into a virtual tabletop being checked by hand |
| 002 UI workspace     | [specs/002-ui-workspace/spec.md](specs/002-ui-workspace/spec.md) | Implemented; hand checks pending (T121) |
| 003 Single-pass trace | [specs/003-single-pass-trace/spec.md](specs/003-single-pass-trace/spec.md) | Implemented and closed; the command line dropped, grid proposals on gridless maps deferred |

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
over), then run `docker compose up -d --force-recreate standin`. The six scenarios are the
files in [`standin/scenarios/`](standin/scenarios/):

| Scenario          | What it plays |
|-------------------|---------------|
| `success`         | A trace that completes: four phases, reasoning, tool calls (one fails), walls, portals and lights. |
| `failure`         | The provider stops answering in the second phase, after five walls. |
| `capped`          | The trace reaches its budget in the third phase. |
| `no-key`          | One provider (`google`) has no key; a trace started with one of its models is refused. |
| `estimated-grid`  | The grid proposal is an estimate to check by eye, not a detected grid. |
| `rejected-upload` | Every upload is refused as not an image. |

The stand-in holds a single map, so keep one browser tab on the workspace.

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
  `standin/scenarios/`, so the stand-in's image holds exactly the six scenarios above.

[specs/002-ui-workspace/quickstart.md](specs/002-ui-workspace/quickstart.md) walks through
the workspace and its hand checks.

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
- Multi-agent orchestration with LangGraph; the model for each agent role is chosen in the UI.
- A fixed set of reference maps with ground truth, used to compare models on quality, latency
  and cost.

## API keys

API keys are read from environment variables, which Docker Compose takes from `.env` at the
repository root (see [Starting the workspace](#starting-the-workspace)). They are never
logged or written to a record. Do not commit `.env` files.
