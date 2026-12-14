# Data Model: Trace Evaluation

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md) | **Research**: [research.md](research.md)

Everything is in cells of the map unless it says pixels. Nothing here is stored in a
database: the inputs and outputs are files.

## 1. Settings: `[evaluation]` of `config/lightmaps.toml`

No setting has a value in code. A missing or unknown setting, a wrong type or a value out
of range stops the command naming the file and the setting; every fault is reported at
once (as `tracer/src/tracer/config.py` does).

| Setting | Starts at | Range | What it is |
|---|---|---|---|
| `wall_distance_cells` | 0.25 | above 0 | FR-011, FR-012, FR-017 |
| `portal_distance_cells` | 0.25 | above 0 | FR-015, FR-017 |
| `portal_length_tolerance` | 0.25 | 0 or more | FR-015: a share of the reference portal's length |
| `light_distance_cells` | 1.0 | above 0 | FR-018 |
| `blocked_share` | 0.5 | above 0, at most 1 | FR-017 |
| `walls_off_step_cells` | 0.01 | above 0 | research R5 |
| `overlap_tolerance_cells` | 1e-9 | above 0 | research R4: pieces this near one line are on it |
| `same_score_tolerance` | 1e-9 | 0 or more | FR-027: record against export |
| `references_dir` | `evaluation/references` | a folder | FR-001 |
| `stages_file` | `evaluation/traces/stages.toml` | a file | FR-030a |
| `results_dir` | `docs/results/evaluation` | a folder | FR-028 |

Paths are relative to the folder the command is run from, the repository root.

`[evaluation.maps.<map>]`, one table per map (`castle`, `mine`, `tavern`):

| Setting | Example | What it is |
|---|---|---|
| `reference` | `castle.dd2vtt` | The file in `references_dir` |
| `images` | `["castle_map"]` | Image names, without extension, that are this map (research R8) |
| `columns`, `rows` | 25, 25 | The grid the reference must have |

`[evaluation.picture]`:

| Setting | Starts at | What it is |
|---|---|---|
| `format` | `"webp"` | The picture's file format; `"webp"` is the only value accepted |
| `quality` | 80 | The lossy quality, 1 to 100 |
| `cell_px` | 40 | Pixels a cell in a picture, a whole number above 0: 1,000 pixels for a map of 25 cells |
| `map_dim` | 0.55 | How far the map image is darkened, 0 to 1 |
| `casing` | `#0b0d10` | Drawn under every line, so it reads on any map (`--color-map-casing`) |
| `found`, `missed`, `right`, `invented` | below | A table each: `color`, `width_px`, `dash_px` (0 is solid), `gap_px` |
| `blocked` | below | `color`, `size_px` of the cross on a blocked portal |
| `portal_width_factor` | 1.7 | A portal is this many times a wall's width (`--stroke-portal` over `--stroke-wall`) |
| `light_radius_px` | 9 | The disc of a light source |

The four looks to start with. Kind is told by shape (wall: a line; portal: a wider line
with end ticks; light source: a disc), verdict by colour and stroke together:

| Verdict | Whose item | Colour (token) | Stroke |
|---|---|---|---|
| found | reference | `#8fe0b4` (`--color-success-text`) | thin, solid, drawn under the trace |
| missed | reference | `#ffb4ab` (`--color-error-text`) | wide, solid |
| right | trace | `#4fc3f7` (`--color-wall`) | solid |
| invented | trace | `#ffd166` (`--color-warning-text`) | broken |
| blocked | reference portal | `#e6e8ec` (`--color-text`) | a cross at its middle, over the missed look |

A legend strip with the five is drawn into every picture.

**Budget**, not a setting and not checked by the command: about 300 KB a picture and 10 MB
for the whole results folder of the first report. It is measured when the first report is
made and reported in the results folder's README; exceeding it fails nothing.

## 2. Reference

Read from `references_dir/<reference>`: a Universal VTT file, format 0.3.

| Field | From |
|---|---|
| `map` | the table's name |
| `file`, `sha256` | the file's name and the SHA-256 of its bytes |
| `grid` | `resolution`: `columns`, `rows` (`map_size`), `cell_size_px` (`pixels_per_grid`), `origin` (`map_origin`) |
| `walls` | each straight piece of each `line_of_sight` polyline |
| `portals` | each of `portals`: the two `bounds`. `closed` and `freestanding` are not read |
| `lights` | each of `lights`: `position` |
| `image` | the decoded `image`, for pictures and for matching exports |
| `counts` | polylines, pieces (pieces of no length included), total wall length (section 5), portals, light sources |

**Refused** (the command stops, FR-002), each naming the file: not JSON; a required member
missing or of the wrong shape; `map_size` not the map's `columns` by `rows`; the image not
`columns × cell_size_px` by `rows × cell_size_px` pixels; a map of the configuration with
no file.

## 3. Trace

One tracing of one map, from a record, an export or both.

| Field | From a record | From an export |
|---|---|---|
| `trace_id` | `trace.trace_id` | none |
| `record_file`, `export_file` | file names | file names |
| `map` | `trace.map.file_name` without its extension, looked up in `images` | the embedded image equal to a reference's, else the export's file name (research R8) |
| `grid` | `trace.grid`; origin taken as the reference's | `resolution` |
| `grid_unconfirmed` | not known | `lightmap_tracer.grid.confirmed` is false; not known when absent |
| `walls`, `portals`, `lights` | `summary.geometry` | `line_of_sight` pieces, `portals[].bounds`, `lights[].position` |
| `traced_by`, `segmented`, `tiles` | `agent`, `segment_requested`, the number of `tiles`; else the stage's; else single agent, not segmented (research R9) | not known |
| `models` | the single agent: `model` and `settings.effort`. The team: each of `roles` with its model and effort | not known |
| `ending` | `summary.ending`; with `failed_tiles` when there are any | not known |
| `started_at`, `elapsed_seconds`, `cost` | `trace.started_at`, `summary.elapsed_seconds`, `summary.cost` | not known |
| `stage` | the stage list, by `trace_id` (section 4) | "stage not given" |

**What a file is.** A file ending `.jsonl` whose first line is a `trace` line is a record.
A file ending `.dd2vtt`, `.df2vtt` or `.uvtt` is an export. Any other file under a given
folder is skipped and named; the stage list itself and `README.md` files are passed over
without being named.

**Not scored**, each listed with its reason (FR-007, FR-009):

| Reason | When |
|---|---|
| not scorable from the record | no `summary` line, or a summary without `geometry` holding the three lists |
| record version not known | `record_version` with a major version other than 1 |
| no reference | the map matches none of the configuration |
| grid differs from the reference's | columns, rows, cell size or (an export) origin differ; both grids are given |
| cannot be read | not JSON, or an item without its coordinates; with the file's name |

**One trace, one row.**

- Records with the same `trace_id` are one trace; the first found, in the order the paths
  were given and then by name, is read.
- An export in a folder that holds records of exactly one trace is that trace's export
  (FR-027). The trace is scored from each, the row holds the record's scores, and
  `export_agrees` says whether every number of the two is within `same_score_tolerance`.
- When that trace's record is "not scorable from the record", "cannot be read" or "record
  version not known", the trace is scored from the export, and its row says it was scored
  from the export, with the record's reason. The row keeps the trace id (the record's file
  name, if the record gives none) and has nothing else of the record; `export_agrees` is
  not known. If the export cannot be scored either (it cannot be read, has no reference,
  or its grid differs), the trace is listed once as not scored, with the record's reason.
  A record not scored for another reason (no reference, or a grid that differs from the
  reference's) is not scored from its export.
- Any other export is a trace of its own, without a record (OQ-2).

## 4. Stage list: `evaluation/traces/stages.toml`

Format in [contracts/stage-list.md](contracts/stage-list.md).

| Field | Meaning |
|---|---|
| `name` | Short and plain: "team, tiles" |
| `covers` | The changes of the results READMEs it covers, in words |
| `traced_by`, `segmented` | Optional, on the stage, never on a trace. They apply to every trace of the stage whose record does not say; a record that says always wins (research R9) |
| `traces[]` | `id` (the trace id), `name` (the name the results README gives it, if any), `uncertain` (optional, with the reason) |

A trace id may be listed once. A record on no list is "stage not given"; the report counts
them. A fault in the file (not TOML, an id twice, an unknown key) stops the command naming
it; a missing stage never does (FR-030b).

## 5. Score

One trace against its reference.

**Walls.** Both sides' pieces are first made non-overlapping (research R4).

| Field | Meaning |
|---|---|
| `reference_length`, `traced_length` | Totals after R4 |
| `found_length`, `right_length` | Research R3 |
| `found` | `found_length / reference_length`; "nothing to find" when the reference has no length |
| `right` | `right_length / traced_length`; "nothing placed" when the trace has no length |
| `combined` | Below |
| `off` | Research R5; blank when `found_length` is 0 |
| `pieces` | The traced pieces read |

**Portals.** By length, as walls (research R3, R4, with the portal distance): found and
right, and the stretches missing and extra; matched one to one as research R6 for the count
`matched` alone (the owner's decisions of T031 and after it).

| Field | Meaning |
|---|---|
| `reference`, `traced`, `matched` | Counts; `matched` by research R6 |
| `reference_length`, `traced_length` | Totals after R4 |
| `found_length`, `right_length` | Research R3, with the portal distance |
| `found` | `found_length / reference_length`; "nothing to find" when the reference has no length |
| `right` | `right_length / traced_length`; "nothing placed" when the trace has no length |
| `combined` | Below |
| `missing[]` | The stretches of reference portals with no traced portal within the portal distance, by their two ends, in the reference's order; a stretch no longer than `overlap_tolerance_cells` is left out |
| `extra[]` | The stretches of traced portals with no reference portal within the portal distance, by their two ends, with their portal's `id` where a record gives it, in the trace's order |
| `blocked[]` | The reference portals that are blocked (research R7), with their ends and the share covered; each is wholly in `missing[]` |

Older data files: in `data_version` 1.1.0 portals' `missing[]` and `extra[]` are the whole
portals left over by the matching; 1.0.0 has no portal lengths either, and its portals'
found and right are `matched / reference` and `matched / traced`.

**Light sources.** Matched as research R6.

| Field | Meaning |
|---|---|
| `reference`, `traced`, `matched` | Counts |
| `found` | `matched / reference`; "nothing to find" when 0 |
| `right` | `matched / traced`; "nothing placed" when 0 |
| `combined` | Below |
| `missing[]` | Reference light sources not matched, by their position |
| `extra[]` | Traced light sources not matched, the same, with the item's `id` where a record gives it |

**The combined figure** (FR-020): the harmonic mean of found and right. 0 when either is 0,
and when right is "nothing placed" (found is then 0). Blank when found is "nothing to
find".

A value that is not a number ("nothing placed", "nothing to find", blank, not known) is
`null` in the data file, beside the counts that explain it, and is written in words in the
report.

## 6. Run

One use of `evaluate score`.

| Field | Meaning |
|---|---|
| `date`, `label` | In the names of its two files only: `<date>-<label>.md`, `<date>-<label>.json` |
| `settings` | Section 1's scoring settings (the first eight rows of its first table) |
| `picture_settings_sha256` | SHA-256 over the picture settings of section 1 and the version of the drawing code; the part of a picture's fingerprint that is not the reference or the scoring settings |
| `references[]` | Section 2 without the items and the image |
| `rows[]` | One per scored trace: section 3's fields, section 5's score, `export_agrees`, `picture` |
| `not_scored[]` | The trace (id or file name) and the reason |
| `skipped[]` | File names |
| `counts` | `given`, `scored`, `not_scored`, `skipped`, `stage_not_given`, `record_and_export_disagree`. `given` is the number of traces after joining (section 3, "One trace, one row"): a record and its export count once, a record found twice counts once, and skipped files are not counted. `given` equals `scored` plus `not_scored` |

Rows are ordered by map, then `started_at` (an export without a record last), then trace
id or file name. The data file's shape is in
[contracts/data-file.md](contracts/data-file.md).

**Refusals before anything is written**: either file name exists (FR-028); a label that is
not lower-case letters, digits and hyphens; a setting or reference at fault; no path given
or a path that does not exist.

## 7. Picture

`<results_dir>/pictures/<trace>-<fingerprint>.webp`, written in the `format` and at the
`quality` and `cell_px` of section 1. `<trace>` is the trace id, or the
export's file name without its extension for an export alone. The fingerprint is research
R12's. A file of that name is never rewritten. Each row of the data file names its
picture relative to the results folder.

## 8. Summary groups

For FR-030: one table, the rows of a run grouped by map, stage, way of tracing and model.

| Key | Values |
|---|---|
| map | castle, mine, tavern |
| stage | a stage's name, or "stage not given" |
| way | single agent; team, unsegmented; team, segmented; not known (an export alone) |
| model | The model's name and effort when every role has the same ("Sonnet, high"); otherwise each role with its own |

Each group gives its number of traces and, for every score and for time and cost, the mean
over the rows where it is a number, with that number of rows when it is fewer than the
group's.

**Totals per map.** After the groups of a map, one line for each way of tracing that map
has rows of (single agent; team, unsegmented; team, segmented; not known), over all its
stages and models, with the same figures. A total is the mean over its rows, not the mean
of its groups' means.

## 9. Comparison

Two data files, each whole or narrowed to one row.

| Case | What is printed |
|---|---|
| One row against one row, same map | Every score of each and the difference (second minus first); the portals and light sources missing in one and not in the other, by position within the portal or light distance of the first file |
| One row against one row, different maps | Refused, naming both maps (FR-036) |
| A group on either side | Per map both sides have: each score's mean on each side, the number of rows behind each mean, the difference. Then each map only one side has |

Before any difference: every setting and every reference fingerprint that differs between
the two files, by name with both values (FR-034a). A difference is blank where either side
is not a number.

## 10. Precision (FR-032a)

| Where | Shares | Distances and positions | Time | Cost |
|---|---|---|---|---|
| Report and printed lines | percent, one decimal | cells, two decimals | whole seconds | the record's amount, three decimals |
| Data file | full | full | full | the record's text, unchanged |
