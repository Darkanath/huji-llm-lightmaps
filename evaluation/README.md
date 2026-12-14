# evaluation

Scores traces against the owner's own lightmaps of the same maps (feature 005, the trace
evaluation): walls by length, portals and light sources one to one, blocked portals, all in
cells, by plain Python with no model, no network and no key.

The specification, plan and contracts are in
[../specs/005-trace-evaluation/](../specs/005-trace-evaluation/).

This README is written while the feature is built; the command is described here when it
exists.

## The suite

```bash
cd evaluation
uv sync --frozen
uv run ruff check . && uv run ruff format --check . && uv run pyright
uv run pytest
```

All of it runs offline, at no cost. The test of the first report scores the committed
records against the committed data file of the latest run, `portals-drawn-by-length`; it takes about a minute and runs only on request:

```bash
uv run pytest -m first_report
```
