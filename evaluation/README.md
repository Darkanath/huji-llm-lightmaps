# evaluation

Scores traces against the owner's own lightmaps of the same maps (feature 005, the trace
evaluation): walls by length, portals and light sources one to one, blocked portals, all in
cells, by plain Python with no model, no network and no key.

The specification, plan and contracts are in
[../specs/005-trace-evaluation/](../specs/005-trace-evaluation/).

## The command

`evaluate score PATH... --label LABEL [--date YYYY-MM-DD]` scores every trace under the paths
and writes one run, `<date>-<label>.md` and `.json`, with a picture a trace, into
`docs/results/evaluation/`. `evaluate compare FIRST SECOND [--first-trace ID]
[--second-trace ID]` prints the difference between two runs, or two traces, from their data
files alone. The settings are the `[evaluation]` tables of `config/lightmaps.toml`, read from
`$LIGHTMAPS_CONFIG`. Exit status 0 when done, 2 when it refuses and nothing was written, 1 for
anything unforeseen.

```bash
docker compose run --rm evaluation score evaluation/traces --label my-run
docker compose run --rm evaluation compare 2026-12-14-final my-run
# without Docker, from the repository root:
LIGHTMAPS_CONFIG="$PWD/config/lightmaps.toml" uv run --project evaluation evaluate score evaluation/traces --label my-run
```

The command's contract is
[../specs/005-trace-evaluation/contracts/command.md](../specs/005-trace-evaluation/contracts/command.md),
the data file's
[contracts/data-file.md](../specs/005-trace-evaluation/contracts/data-file.md). The records and
their stage list are in `traces/`, the owner's references in `references/`.

## The suite

```bash
cd evaluation
uv sync --frozen
uv run ruff check . && uv run ruff format --check . && uv run pyright
uv run pytest
```

All of it runs offline, at no cost. The test of the first report scores the committed
records against the committed data file of the latest run, `final`; it takes a few seconds to a minute and runs only on request:

```bash
uv run pytest -m first_report
```
