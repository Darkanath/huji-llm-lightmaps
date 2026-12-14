# The command `evaluate`

Run from the repository root. In its container:

```bash
docker compose run --rm evaluation <subcommand> …
```

or without Docker, the same subcommands: `uv run --project evaluation evaluate <subcommand> …`.

The settings are read from the file named by `$LIGHTMAPS_CONFIG` (Compose sets it to
`config/lightmaps.toml`). The command reads no key, opens no connection and starts no
trace.

## `evaluate score PATH... --label LABEL [--date YYYY-MM-DD]`

Scores every trace under the paths and writes one run.

| Argument | Meaning |
|---|---|
| `PATH...` | One or more files or folders, relative to the repository root. Folders are read with their subfolders |
| `--label` | Required. Lower-case letters, digits and hyphens; at most 40 characters |
| `--date` | The date in the run's file names. Without it, today's, by the machine's clock |

**Order of work**

1. Read the settings. Refuse on any fault.
2. Read every reference. Print one line per reference: its map, file, polylines, pieces,
   total wall length, portals, light sources. Refuse on any fault (FR-002).
3. Refuse if `<date>-<label>.md` or `<date>-<label>.json` exists in the results folder,
   naming it (FR-028).
4. Read the stage list. Find the traces under the paths.
5. Score each trace and print one line for it: its map, its id or file name, and its
   scores; or the reason it was not scored (FR-026).
6. Draw each scored trace's picture unless a picture of its name exists.
7. Write the data file, then the report. Print both paths and the counts: given, scored,
   not scored, skipped.

Nothing is written before step 6. Steps 6 and 7 never overwrite a file.

**Exit status**

| Status | When |
|---|---|
| 0 | The run was written, whether or not every trace was scored |
| 2 | Refused: a setting, a reference, the stage list, the arguments, a path that does not exist, or a file name that exists. The message names what and where; nothing was written |
| 1 | Anything unforeseen |

**A printed line of a scored trace** (one line; shares to 0.1%, distances to 0.01):

```text
castle  8ee54db9…  walls found 91.2% right 88.4% combined 89.8% off 0.07 | portals found 70.6% right 100.0% combined 82.8% (5 missing, 0 extra, 0 blocked) | lights found 100.0% right 100.0% combined 100.0% (0 missing, 0 extra)
```

The numbers of this example are made up.

## `evaluate compare FIRST SECOND [--first-trace ID] [--second-trace ID]`

Prints the difference between two runs, or between two traces. Reads only the two data
files; scores nothing (FR-034).

| Argument | Meaning |
|---|---|
| `FIRST`, `SECOND` | Data files: a path, or a name looked up in the results folder (`2026-12-14-first` or `2026-12-14-first.json`). The two may be the same file |
| `--first-trace`, `--second-trace` | Narrow that side to one row, by its trace id, by the first characters of it when they name one row only, or by an export's file name |

**What is printed**, in this order:

1. The two files and the number of rows on each side.
2. Every setting and reference fingerprint that differs, with both values; or one line
   saying they are the same (FR-034a).
3. Two rows of one map: each score on each side and the difference; then the portals, the
   blocked portals and the light sources that are missing on one side only.
   A group on either side: for each map both sides have, each score's mean on each side
   with the number of rows behind it, and the difference; then each map only one side has
   (FR-035).

The difference is the second minus the first.

**Exit status**: 0 when printed. 2 when refused: a file not found or not a data file; data
files of different major versions; a trace id that names no row or more than one; two
single traces of different maps, naming both (FR-036).
