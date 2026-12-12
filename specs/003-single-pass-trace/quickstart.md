# Quickstart: Single-Pass Trace

**Plan**: [plan.md](plan.md) | **Data model**: [data-model.md](data-model.md) | **Contracts**: [contracts/](contracts/)

How to run the feature and check that it works. Sections 1 to 3 need no key and no network.
Sections 4 to 6 call a real provider and cost money.

## Prerequisites

- Docker with Docker Compose, and uv 0.13.13 for running tests outside a container.
- For sections 4 to 6: an API key of the provider, in `.env` at the repository root.

      cp .env.example .env      # then put a key after ANTHROPIC_API_KEY=

  `.env` is ignored by git. A provider without a key is shown as such and cannot be used.

## 1. The test suite, offline

    cd tracer
    uv sync
    uv run ruff check . && uv run ruff format --check . && uv run pyright
    uv run pytest

**Expected**: every test passes with no key set and with access to the providers blocked.
The run includes the stand-in's contract tests against this service; its output states how
many of them ran and how many the suite itself skipped (those that choose a scenario or a
duration, research R11).

Tests that call a provider are not in this run:

    uv run pytest -m live          # needs keys; costs money; never run by default

## 2. Start the stack

The real backend:

    docker compose up --build

The stand-in, for the screen's own tests and for looking at the screen without a key:

    docker compose down
    docker compose up --build toolbox standin frontend

Only one of the two may run at a time. The frontend image is the same in both cases.

**Expected**, with the real backend, at http://localhost:8080: no "Simulated" marker; each
provider's indicator shows whether its key was in `.env` when the stack started.

## 3. What can be checked without a key

| Do | Expected | Spec |
|----|----------|------|
| Load `toolbox/samples/maps/tavern_map_grid.png` | The map is shown with its size | FR-009 |
| Open the Grid step | "Detected", 25 columns | US1-2, SC-021 |
| Load `tavern_map_no_grid.png` | "Estimated" with usable columns, or "no proposal available" with a reason | US6 |
| Type 24 columns | A crop is announced; Confirm asks for consent | FR-015 |
| Load a file above the size limit, or one that is not an image | The refusal names the limit | FR-009 |
| Choose a model of a provider without a key | Start trace is refused: the provider has no key | US3-2 |
| Stop the toolbox (`docker compose stop toolbox`) and reload the map | "No proposal available" with a reason; a grid can still be confirmed | US6-3 |
| Put an unknown setting in `[tracer]` and restart `tracer` | The service stops, naming the setting | SC-018 |

## 4. A real trace (step 2 of the order of work)

With a key in `.env` and the real backend running:

1. Load a small map, confirm its grid, choose a model, start the trace.
2. Watch: the phase and its position in the status area; notes and tool calls in the feed;
   walls, portals and light sources appearing as they are committed.
3. When it completes, check the counts, the time, the cost and the model, and download.

**Expected**: a file is given only after the toolbox validated it, so a download is a valid
file. It holds exactly what was on the map; the counts can be read from it and compared with
the status area (the format's own field names):

    jq '{walls: (.line_of_sight | length), portals: (.portals | length), lights: (.lights | length)}' <file>.dd2vtt

**Then stop.** Import the file into Roll20 and check SC-004 before anything else is built:
the map's grid lines up with the page grid over the whole map, and at least 10 items sit
where the screen showed them, within a tenth of a cell.

**To report from this run**, read from the trace record (section 7) or from the command line
(section 6): the duration of each step, the number of steps, the total time against the
10-minute limit, and the cost.

## 5. Stopping a trace

| Do, during a real or recorded trace | Expected | Spec |
|-------------------------------------|----------|------|
| Press Cancel while the model is working | "Cancelled" within 2 seconds; what was placed stays; the export is offered as incomplete | US2-1, SC-005 |
| Reload the page | The trace stops; its record says the reader went away; no further model call is made | US2-10 |
| Set `budget_cap` to a few cents, restart, trace | "Stopped at the budget cap" with counts, time and cost | US2-9, SC-008 |
| Set `max_trace_seconds` to 20, restart, trace | Fails, saying the trace took longer than allowed | FR-086 |
| Put a wrong key in `.env`, restart, trace | Fails, saying the provider did not accept the key; the key appears nowhere | US2-8 |
| Stop the toolbox during a trace | Fails, saying a part of the application could not be reached | US2-6 |

In each case, start a trace again without restarting anything (US2-13).

## 6. From the command line

> **Not built**: the command was dropped by the project owner on 2026-12-13. This section
> describes what was planned.

    docker compose run --rm -v "$PWD/toolbox/samples/maps:/maps:ro" -v "$PWD/out:/out" tracer \
        tracer trace --map /maps/tavern_map_grid.png --columns 25 --model claude-haiku --out /out

**Expected**: one line per phase and per step, then the ending with counts, time, cost and
the paths of the file and the record; exit status 0. The exit statuses and the name of a
partial file are in [contracts/cli.md](contracts/cli.md).

| Do | Expected |
|----|----------|
| `--columns 24` without `--consent-crop` | Status 2 before any model call: the crop needs consent |
| `--model` of a provider without a key | Status 2: the provider has no key |
| Ctrl-C during the trace | Status 3; a partial file if anything was committed |

## 7. The trace record

With the default stack the records are in the volume `lightmap-records`:

    docker compose cp tracer:/records ./records

With the development override they are files of your own under `./data/records`:

    docker compose -f compose.yaml -f compose.dev.yaml up --build

**Expected**: one `.jsonl` file per trace that ended. Its first line is the trace with its
settings and the grid measurement; its last is the summary. To see the steps of the newest:

    tail -n +2 "$(ls -t records/*.jsonl | head -1)" | \
        jq -c 'select(.type == "model_call") | {step, duration_ms, outcome, cost: .cost.amount}'

The shape is [contracts/trace-record.schema.json](contracts/trace-record.schema.json). No
line holds a key or image data (SC-013).

## 8. The screen's own suite

Unchanged, and still against the stand-in. From a stopped stack:

    docker compose down
    cd frontend && npm run e2e

**Expected**: as before this feature (256 tests). Nothing in `frontend/` was changed.

## 9. Checking the model identifiers (FR-062)

    cd tracer
    uv run pytest -m live -k identifiers

**Expected**: for each provider whose key is set, each configured identifier is offered by
the provider and accepts an image and a tool. The date and the outcome are then written in
`tracer/MODELS.md`.
