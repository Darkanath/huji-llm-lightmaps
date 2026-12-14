# Quickstart: Trace Evaluation

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md)

How to run and check the feature once it is built. Shapes are in
[data-model.md](data-model.md) and [contracts/](contracts/). Everything here runs with no
key, no network and no running service, and costs nothing.

## Prerequisites

- Docker with Compose, for the command in its container.
- `uv` 0.13 and Python 3.12, for the suite.
- For section 5 only: the owner's machine, where `out/traces/` exists.
- On a clone, once, from the repository root: `mkdir -p out data/records`. The container
  mounts both folders read only, and Docker would otherwise create them owned by root.

The container is given five folders and nothing else: `config` and `evaluation` read only,
`docs/results` to write into, `out` and `data/records` read only. A trace anywhere else is
scored with the same command without Docker,
`uv run --project evaluation evaluate score …`, with
`LIGHTMAPS_CONFIG="$PWD/config/lightmaps.toml"` set.

## 1. The suite

```bash
cd evaluation
uv sync --frozen
uv run ruff check . && uv run ruff format --check . && uv run pyright
uv run pytest
```

Expected: all pass, offline. Among them the hand-worked cases of FR-040, each reference
against itself (SC-001), an empty trace against each reference (SC-002), the counts of
SC-006, and the check that no file under `evaluation/traces/` holds a key.

```bash
uv run pytest -m first_report
```

Expected: scoring the 31 committed records gives the bytes of the committed
`docs/results/evaluation/2026-12-14-final.json` (SC-005, SC-007). This one takes a few
seconds on a warm machine and is left out of the default run.

The suites of the other projects are not touched by this feature and need not be run for
it; no end-to-end test exists or is run (FR-041).

## 2. Score one trace (User Story 1)

From the repository root:

```bash
docker compose build evaluation
docker compose run --rm evaluation score \
  evaluation/traces/20261214T151726Z-8ee54db9df0d48cd8d6b38393cf5d4ce.jsonl --label try-one
```

Expected: three lines for the references (castle 8 polylines, 168 pieces, 17 portals, 6
light sources; mine 11, 832, 4, 6; tavern 35, 50, 23, 6), one line of scores for
castle-seg-sol, and the paths of `…-try-one.md` and `…-try-one.json` under
`docs/results/evaluation/`. Open the report: one row, its picture linked (a WebP file of
1,000 pixels wide and 1,040 high, the legend strip included, of about 150 KB), and "what
this rests on" with every setting. A picture of that name that exists is reused, so none is
drawn here ("already there 1").

Run the same line again. Expected: refused, naming the two files that exist; exit status 2;
nothing written. Delete the two `try-one` files afterwards (the picture stays: the latest
run uses the same one).

A reference against itself:

```bash
docker compose run --rm evaluation score evaluation/references/castle.dd2vtt --label try-self
```

Expected: found and right 100.0% on every kind, walls off 0.00, no portal blocked. The
picture drawn is new (`castle-<fingerprint>.webp`): delete it with the `try-self` files.

## 3. The first report, repeated from a clone (User Story 2)

```bash
mkdir -p out data/records
docker compose run --rm evaluation score evaluation/traces --label repeat
cmp docs/results/evaluation/2026-12-14-final.json docs/results/evaluation/*-repeat.json
```

Expected: 31 traces given, 31 scored, none skipped; no new picture drawn; `cmp` prints
nothing. The run finishes within 5 minutes (SC-008); it takes a few seconds. Delete the
two `repeat` files. (The first report of 29 traces is `2026-12-14-first.md`; `final` adds
the two mine traces of 2026-12-14 and the single-agent one.)

Read `docs/results/evaluation/2026-12-14-final.md` on GitHub or in an editor: the table
with one row per trace and its stage, the summary by map, stage, way of tracing and
model, the references and settings, and a picture per trace.

Open the picture of castle-seg-sol (`8ee54db9…`). Expected: the missed and the invented
items can be pointed out without the table (SC-009).

## 4. Compare (User Story 3)

Two traces of the castle:

```bash
docker compose run --rm evaluation compare 2026-12-14-final 2026-12-14-final \
  --first-trace 65e21fd3 --second-trace 8ee54db9
```

Expected: every score of each side and the difference (second minus first, in points for
shares); then the portals, blocked portals and light sources missing on one side only.

Two traces of different maps (`2e57ad68` is a tavern trace): expected a refusal naming
castle and tavern, exit status 2.

Two groups: with two runs in the results folder, `compare <first> <second>` prints, per map
both have, each score's mean on each side with the number of traces behind it. To see
SC-010, score the castle's single-agent records and the castle's team records as two runs
(give `score` the files of each group) and compare them.

## 5. Record against export, on the owner's machine (FR-037b)

```bash
docker compose run --rm evaluation score out/traces --label export-check
```

Expected: 13 traces scored, each from its record and its export, 0 disagreeing (SC-004).
The files of `out/traces/` that are neither are listed as skipped (58 of them). The run
draws no picture: the 13 are already in the folder. The result is stated in
`docs/results/evaluation/README.md`.

## 6. Before the records are committed (FR-037a)

On the machine that holds `.env`, from the repository root:

```bash
grep -v '^#' .env | cut -d= -f2- | grep -v '^$' | grep -r -l -F -f - evaluation/traces \
  && echo "A KEY IS IN A RECORD" || echo "no key found"
```

Expected: `no key found`. The suite's own check (section 1) looks for the shapes of keys
and needs no `.env`.

## 7. Changing a setting

Change `wall_distance_cells` under `[evaluation]` in `config/lightmaps.toml` and score
again under a new label. Expected: a new report and data file; new pictures beside the old
ones (the same happens for `quality` or `cell_px` under `[evaluation.picture]`), with another
fingerprint in their names; `compare` of the two runs names the setting that differs before
the differences (`wall_distance_cells: 0.25 | 0.5`). Remove a setting: the command refuses,
naming it and the file (`[evaluation].wall_distance_cells is missing`). Put the file back,
delete the runs and the pictures the try made.
