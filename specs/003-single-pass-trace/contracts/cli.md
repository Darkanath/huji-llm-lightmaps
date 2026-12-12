# The command line

> **Not built.** `tracer trace` was dropped by the project owner on 2026-12-13 (tasks T047
> and T048; User Story 5). Of the commands below, `tracer serve` and `tracer contract`
> exist; `tracer trace`, its options, what it writes and its exit statuses do not. This
> file is kept as the description of what was planned.

**Version**: 1.0.0

The entry point is `tracer`, installed with the service. In the stack it is run inside the
service's container, where the toolbox and the store are reachable:

    docker compose run --rm -v "$PWD/maps:/maps" tracer tracer trace \
        --map /maps/tavern.png --columns 25 --model claude-haiku --out /maps/out

## Commands

| Command | Does |
|---------|------|
| `tracer serve` | Runs the service on port 8000 until stopped. What the container runs |
| `tracer trace` | Runs one trace without the HTTP layer and writes the export and the record |
| `tracer contract` | Generates `src/tracer/contract/models.py` from `contracts/workspace/v1/` |

Every command reads the configuration `$LIGHTMAPS_CONFIG` names and stops, naming the
setting, when it cannot be used.

## `tracer trace`

| Option | Required | Meaning |
|--------|----------|---------|
| `--map FILE` | yes | The map image, in an accepted format |
| `--columns N` | yes | The number of grid columns. This is the confirmed grid |
| `--model ID` | yes | A model's `id` from the configuration |
| `--consent-crop` | no | Consent to the crop the columns need. Without it a grid that needs a crop is refused |
| `--out DIR` | no, default the current folder | Where the export is written |

There is no option, variable or setting that makes the command play back recorded
responses (FR-084).

**What it writes**

- `<DIR>/<map name>.dd2vtt`: the Universal VTT file, when at least one item was committed.
  After a trace that did not complete, the name is `<map name>.partial.dd2vtt`.
- The trace record, in the configured records folder, as for a trace run from the screen.

**What it prints**, on standard output, one line each:

- each phase as it starts, with its position and total;
- each step as it ends: its number, its duration in seconds, the actions it made and the
  trace's cost so far;
- at the end: the ending, the reason when there is one, the counts of walls, portals and
  light sources, the elapsed time, the cost, the number of steps, and the paths of the file
  and the record.

Interrupting the command (Ctrl-C) cancels the trace as a cancel request does.

**Exit status**

| Status | Meaning |
|--------|---------|
| 0 | The trace completed |
| 1 | The configuration could not be used, or the command was given wrongly |
| 2 | Refused before any model call: the map, the columns, the crop, the model or its key. The refusal's kind and reason are printed |
| 3 | The trace was cancelled |
| 4 | The trace failed |
| 5 | The trace was stopped at the budget cap |

With statuses 3, 4 and 5 a partial file is written when anything was committed. A completed
trace with nothing committed is status 0 and writes no file.
