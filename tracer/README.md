# tracer

The real backend of the workspace screen (feature 003, the single-pass trace). It answers the
workspace contract, version 1.0.0, in place of the stand-in: it checks and stores the map,
proposes a grid from the toolbox's measurement, and on a confirmed grid runs one model over
the map. The model looks at the map through the toolbox's tools and commits walls, portals
and light sources, which reach the screen as they are committed. The Universal VTT file is
built and validated by the toolbox.

The specification, plan and contracts are in
[../specs/003-single-pass-trace/](../specs/003-single-pass-trace/).

## Starting it

From the repository root, with Docker Compose:

```bash
cp .env.example .env        # once; then put the keys you have into .env
docker compose up --build   # the toolbox, the tracer and the frontend
```

Open <http://localhost:8080>.

**The tracer and the stand-in never run together.** Both hold the network name `backend`,
which the frontend sends `/api/` to. To change from one to the other, stop the stack first:

```bash
docker compose down
docker compose up --build toolbox standin frontend    # the stand-in; no key needed
```

## Keys

The keys are environment variables of the tracer's container, which Compose reads from `.env`
at the repository root: `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GOOGLE_API_KEY` (the names
are `key_variable` of each provider in the configuration).

- `.env` is ignored by git and optional. A provider without a key is shown on the screen as
  having none, and a trace with one of its models is refused.
- The keys are read once, at startup: after changing `.env`, run
  `docker compose up -d --force-recreate tracer`.
- A key is held in memory by its provider's adapter and nowhere else. It is not logged, not
  written to a record, and sent only to its own provider.
- A key's account must be able to spend. On 2026-12-12 an OpenAI key without credit answered
  every call with an error, and a Google key of the free tier was not offered the strongest
  model at all (see [MODELS.md](MODELS.md)).

## Records

Every trace that started leaves one record when it ends, however it ends: a JSON Lines file
`<UTC start>-<trace id>.jsonl` in the folder the setting `records_dir` names, `/records` in
the container.

| Started with | Where the records are |
|--------------|-----------------------|
| `docker compose up` | the Docker volume `lightmap-records`; `docker compose cp tracer:/records ./records` copies them out |
| `docker compose -f compose.yaml -f compose.dev.yaml up` | `./data/records` (create the folder first: `mkdir -p data/records`) |

A record holds a `trace` line (the model, the map, the confirmed grid, the grid measurement,
the settings), a `model_call` line for every call with its tokens, duration and estimated
cost, a `toolbox_call` line for every toolbox action of the model, a `commit` line for every
commit, accepted or refused, and a `summary` line with the ending, the counts, the time, the
cost and the committed geometry. It holds no key, no image data, none of a provider's words
and nothing of the conversation. Its shape is described in
[../specs/003-single-pass-trace/contracts/trace-record.schema.json](../specs/003-single-pass-trace/contracts/trace-record.schema.json);
the service's own toolbox calls outside a step (the grid measurement, the export) have no
line. Records are kept until you delete them.

The cost in a record, and on the screen, is an estimate: the tokens the provider reported
multiplied by the list prices in the configuration. It is not the provider's invoice.

## Configuration

Everything is read once, at startup, from the shared file
[`../config/lightmaps.toml`](../config/lightmaps.toml), table `[tracer]`: the cap on a
trace's cost (`budget_cap`), the most steps and seconds of a trace, the timeouts and retries,
the phases and their prompts, the providers, and for each model its provider's identifier,
its effort level and its prices. A setting that is missing, unknown or cannot be used stops
the service at startup with a message that names it. Adding a model is an entry in this file
and nothing else.

The prompts are the files in [prompts/](prompts/). [MODELS.md](MODELS.md) holds the last live
check of each model's identifier and the prices as read from the providers' pages.

## There is no command line for a trace

`tracer serve` runs the service and `tracer contract` generates the contract's models. A
command that runs one trace without the screen was planned and not built.

## Tests

From this folder, with uv 0.13 and Python 3.12:

```bash
uv sync --frozen
uv run ruff check . && uv run ruff format --check . && uv run pyright
uv run pytest                 # offline; needs no key and calls no provider
uv run pytest -m live -s      # calls real providers with the keys in the environment; costs money
```

The default run includes the stand-in's contract tests, run against this service, and the
replay of one recorded real trace for each provider (`tests/recordings/`). Some tests start
the toolbox from `../toolbox` as a process; none needs Docker.
