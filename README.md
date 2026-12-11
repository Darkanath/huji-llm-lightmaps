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

| Feature              | Spec                                                         | State     |
|----------------------|--------------------------------------------------------------|-----------|
| 001 Agent toolbox    | [specs/001-agent-toolbox/spec.md](specs/001-agent-toolbox/spec.md) | Implemented; import into a virtual tabletop being checked by hand |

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

The end-to-end tests of the workspace run from `frontend/` with `npm run e2e`, against the
containers. The stand-in holds a single map, so the workspace must not be open in a browser
while the end-to-end suite runs.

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

API keys are read from environment variables or entered in the UI for the session. They are
never written to disk or logged. Do not commit `.env` files.
