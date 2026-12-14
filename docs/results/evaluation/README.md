# Trace evaluation: what the scores say

Feature 005 scores each trace against the owner's own lightmap of the same map (the
*reference*), so ways of tracing and models are compared by numbers instead of by eye.
Every figure here comes from the run **`final`**:
[`2026-12-14-final.md`](2026-12-14-final.md) (the report) and
[`2026-12-14-final.json`](2026-12-14-final.json) (every number unrounded). It covers 31
traces of three maps; all 31 were scored.

## The conclusion

**A single agent at the right reasoning effort matches or beats the agent team on all three
maps, and costs between a quarter and three fifths of what the team trace closest to it in
quality costs.** Reasoning effort decided quality; orchestration did not.

- **Portals (doors and windows).** On every map the best single agent is level with or ahead
  of the team of the same model. This is where traces differ most.
- **Walls.** Both ways trace walls well. Where the team is ahead, it is ahead by at most
  2.4 points (castle, Sol).
- **Light sources.** Equal on the castle and the mine. On the tavern, one of the team's
  traces placed exactly the reference's six lights, which lifts the team's mean.
- **Cost.** The single agent costs 23% to 57% of the team trace that comes closest to it.
  The team traces that cost about as much as a single agent (unsegmented, one tile) score
  much lower on portals.
- **Effort.** The same model alone, Sonnet on the tavern, placed no portal at low or medium
  effort and all 23 at high effort. The step from medium to high did more for the result
  than any team.

## How to read a score

Each kind of item (walls, portals, light sources) gets three figures:

- **Found**: the share of the reference that the trace has. For walls and portals this is
  measured by length, within a quarter of a cell.
- **Right**: the share of the trace that is in the reference, measured the same way.
- **Combined**: one figure from the two (their harmonic mean). A trace that places nothing
  scores 0.

Light sources are counted one by one, each within one cell of a reference light.

A **blocked** portal is a reference door or window that the trace walled over. Blocked
portals mean the room behind them cannot be entered in play, so they are the worst kind of
miss.

## Single agent against team, model for model

The same model and effort on both sides. Figures are the combined ones. Cost is the
service's estimate, in USD. The last column is the single agent's cost as a share of the
team's.

| Map | Model, effort | Way | Trace | Walls | Portals | Lights | Time | Cost | Single's share of cost |
|---|---|---|---|---|---|---|---|---|---|
| castle | Opus, medium | single agent | 09-castle-opus-medium | 94.0% | **89.2%** | 100% | 149 s | **0.639** | |
| castle | Opus, medium | team, 4 tiles | castle-seg-opus | 95.1% | 45.1% | 100% | 363 s | 2.459 | 26% |
| castle | Opus, medium | team, 1 tile | `099531af` | 94.3% | 47.4% | 100% | 203 s | 1.255 | 51% |
| castle | Sol, medium | single agent | 11-castle-sol-medium | 97.3% | **100%** | 100% | 264 s | **0.566** | |
| castle | Sol, medium | team, 4 tiles | castle-seg-sol | 99.7% | 89.2% | 100% | 455 s | 1.018 | 56% |
| castle | Neon, medium | single agent | 13-castle-neon-medium | 100% | 100% | 100% | 197 s | **0.642** | |
| castle | Neon, medium | team, 4 tiles | castle-seg-neon | 100% | 100% | 100% | 951 s | 2.817 | 23% |
| tavern | Sonnet, high | single agent | 07-sample-sonnet-high | **100%** | **100%** | 85.7% | 143 s | **0.326** | |
| tavern | Sonnet, high | team, 4 tiles | tavern-seg-1 | 100% | 97.9% | 85.7% | 246 s | 0.996 | 33% |
| tavern | Sonnet, high | team, 1 tile (mean of 3) | after the wall and brief fixes | 99.5% | 92.0% | 90.5% | 156 s | 0.504 | 65% |
| tavern | Sonnet, high | team, 1 tile | tavern-1 (before the fixes) | 96.7% | 93.9% | 85.7% | 135 s | 0.462 | 71% |
| mine | Sonnet, high | single agent | mine-single-1 | 95.2% | **88.9%** | 85.7% | 334 s | **0.785** | |
| mine | Sonnet, high | team, 4 tiles | mine-seg-1 | 96.9% | 88.3% | 85.7% | 327 s | 1.387 | 57% |
| mine | Sonnet, high | team, 1 tile | mine-seg-2 | 93.1% | 57.2% | 85.7% | 284 s | 0.803 | 98% |

- The castle has no single Sonnet trace at high effort, so Sonnet is left out of the castle
  rows. The single Sonnet at medium (08-castle-sonnet-medium) scored walls 99.6% and
  portals 85.2%, at 0.519 USD. Of the six team Sonnet traces at high effort, one is ahead of
  it on portals (`a0a45971`: 89.2%, at 0.543 USD). The other five score between 20.8% and
  73.3%.
- Neon is the one model that scored 100% on every kind both alone and as a team. As a team
  it took nearly five times as long and cost more than four times as much.
- The team traces span several stages of the team's prompts (see the stage column of the
  report). The castle and mine team traces on four tiles ran with the final prompts. The
  tavern's ran with an earlier set.

## Why: effort, closer looks, doors seen, portals placed

### The tavern by effort

All single agents, on the same map with the same prompts (the single-pass baseline). Sonnet
at medium is the mean of four traces (02 to 05).

| Model, effort | Traces | Walls | Portals | Lights | Time | Cost |
|---|---|---|---|---|---|---|
| Sonnet, low | 1 | 93.4% | 0.0% | 85.7% | 20 s | 0.070 |
| Sonnet, medium | 4 | 94.9% | 0.0% | 64.3% | 34 s | 0.106 |
| **Sonnet, high** | 1 | **100%** | **100%** | 85.7% | 143 s | 0.326 |
| Opus, medium | 1 | 100% | 100% | 100% | 167 s | 0.637 |
| Sol, medium | 1 | 100% | 100% | 80.0% | 186 s | 0.379 |
| Neon, medium | 1 | 100% | 100% | 100% | 198 s | 0.559 |

The lights of Sonnet at medium are low because trace 04 placed none; the other three scored
85.7%.

### The tool calls: the chain

A *closer look* is a call to `crop_region`, which hands the model a zoomed-in part of the
map. The records hold no text of what a model saw. So *doors seen* is read from what it
placed: the share of the reference's doorway length it found, and how many of the tavern's
23 doors it walled over. Tool calls are from
[the baseline's README](../single-pass-baseline/README.md).

| Trace | Model, effort | Steps | Closer looks | Drawn to check | Doors found | Doors walled over (of 23) | Portals placed |
|---|---|---|---|---|---|---|---|
| 01 | Sonnet, low | 6 | 0 | 0 | 0% | 23 | 0 |
| 02 | Sonnet, medium | 6 | 0 | 0 | 0% | 23 | 0 |
| 03 | Sonnet, medium | 6 | 0 | 1 | 0% | 22 | 0 |
| 04 | Sonnet, medium | 4 | 0 | 1 | 0% | 23 | 0 |
| 05 | Sonnet, medium | 7 | 2 | 2 | 0% | 22 | 0 |
| **07** | **Sonnet, high** | 12 | **10** | 2 | **100%** | **0** | **23** |
| 06 | Opus, medium | 16 | 7 | 4 | 100% | 0 | 23 |
| 10 | Sol, medium | 30 | 13 | 12 | 100% | 0 | 23 |
| 12 | Neon, medium | 15 | 4 | 7 | 100% | 0 | 23 |

The chain runs like this:

1. At low and medium effort, Sonnet drafted the whole tavern from the first full-map
   picture, in one answer.
2. At that scale a doorway is a few pixels, so it drew the walls straight through every door.
3. At high effort the same model asked for ten closer looks, saw the doors, and placed all
   23.

None of the prompt edits of traces 03 to 05 changed this; the effort setting did.

The castle shows the same direction, more loosely. Sonnet at medium took 2 closer looks and
found 74.3% of the portals; Opus took 4 and found 80.4%. Both walled over the south wall's
four windows. Neon took 6 and Sol 11, and both found 100%.

## When orchestration hurt: the Opus team's brief

In a team, an orchestrator first writes a *brief* about the map, which every other role
reads. The Opus team's brief said that the castle's wall-walks "open straight into the tower
with no door". The brief was wrong. The single Opus agent, with no brief, found all eight
tower doors.

1. The portals role placed four of the eight tower doors anyway, at the two northern towers.
2. The reviewers of tiles 1 and 2 then removed those four correct doors, quoting the brief.
3. castle-seg-opus ended with 5 portals against Sol's 12 and Neon's 16. It is missing all
   eight tower doors as well as the four windows.

| | Portals found | Portals combined | Cost |
|---|---|---|---|
| Opus alone (09) | 80.4% | 89.2% | 0.639 |
| Opus team, 4 tiles (castle-seg-opus) | 31.1% | 45.1% | 2.459 |

A team adds a step where one wrong reading is handed to every role. In this trace the
reviewer enforced the error instead of catching it. The owner's rule of change 22 came from
this trace: keep a portal when in doubt, because a portal can be opened in play and a wall
cannot. That change is recorded in [the orchestrated trace's
README](../orchestrated-trace/README.md).

## The reference corrected the owner's eye

Before this feature, the owner judged the provider traces by eye:

- castle-seg-sol: "correct, with all 12 portals".
- castle-seg-neon: 16 portals, four of them "along the south wall that the owner has not yet
  confirmed".

The owner's own reference has 17 portals. Four of them are gaps of about 0.8 cells in the
south wall, at y = 22. At the checkpoint of the first report (T031), the owner confirmed that
these gaps are windows, real openings in the wall. So by the reference:

- **Neon was right**: 100% found and 100% right, no portal blocked.
- **Sol walled over the four windows**: 80.4% found, exactly those four portals blocked, and
  nothing else missing.

The scoring caught what the eye passed over. Nine of the fourteen castle traces wall over
the same four windows. Of the other five, castle-2 and castle-3 wall over none of them but
miss them anyway, and the single Sol, the single Neon and the Neon team found all four.

## The check of record against export (T035)

Thirteen traces have both a record and the lightmap file downloaded from the screen (the
*export*), in `out/traces/` on the owner's machine. The run
[`export-check`](2026-12-14-export-check.md) scored each of them from its record and from
its export:

- 13 traces were scored from both, and in 0 of them did the two disagree (the tolerance is
  1e-9).
- The run skipped 58 files that are neither a record nor an export: screenshots, the feed and
  the status text.

So scoring the record, which every trace has, gives the same numbers as scoring the file a
user downloads (spec SC-004, FR-037b). This run cannot be repeated from a clone, because
`out/` is not in the repository.

## What this folder holds

A run adds a report (`.md`) and a data file (`.json`), named `<date>-<label>`. A run never
overwrites a file: it refuses if either name exists. Pictures, one per trace, are shared by
all runs in `pictures/`. A picture's name is the trace's ID and a fingerprint of the
reference and the picture settings, so a picture that already exists is reused.

| Run | Traces | Data version | What it is |
|---|---|---|---|
| [`first`](2026-12-14-first.md) | 29 | 1.0.0 | The first report. Portals were counted one by one. Superseded |
| [`portals-by-length`](2026-12-14-portals-by-length.md) | 29 | 1.1.0 | Portals' found and right measured by length. Superseded |
| [`portals-drawn-by-length`](2026-12-14-portals-drawn-by-length.md) | 29 | 1.2.0 | The missing and extra portals, and their drawing, also by length |
| [`export-check`](2026-12-14-export-check.md) | 13 | 1.2.0 | Record against export, on the owner's machine (above) |
| [**`final`**](2026-12-14-final.md) | 31 | 1.2.0 | The 29 and two mine traces: mine-single-1 and mine-seg-2 |

`final` is the run to quote. It can be repeated from a clone to the same bytes:
`docker compose run --rm evaluation score evaluation/traces --label <label>`. The records it
reads are in `evaluation/traces/`, with the stage list `stages.toml`.

### What the owner decided at the first report (T031)

- **Portals are scored by length, as walls are.** Under the first report's one-by-one count,
  castle-seg-sol was found only 58.8%, although the owner had judged its doors correct. Two
  things caused this:
  - one traced 2-cell door lying over two 1-cell reference doors matched neither of them;
  - a traced door 0.26 cells shorter than the reference's matched nothing.

  By length, castle-seg-sol's portals combined went from 69.0% to 89.2%, castle-seg-neon's
  from 90.9% to 100%, and mine-seg-1's from 28.6% to 88.3% (run `portals-by-length`).
- **Missing and extra portals follow the length too**, and so does the way pictures draw
  them (run `portals-drawn-by-length`). A door that is drawn as two pieces, or is a little
  short, is no longer listed as missing.
- **Blocked portals are unchanged.** A portal is blocked when traced wall covers its line
  between its ends.
- **The castle's four south-wall gaps are windows.** The reference stands, and a trace that
  walls them over is scored as missing and blocking them.
- **The pictures' colours and strokes are accepted**, and so is the stage list, with its two
  uncertain entries as marked: the tavern trace of 09:00 and mine-seg-1.

### The superseded runs and their removed pictures

The runs `first` and `portals-by-length` drew the same 29 pictures. `portals-drawn-by-length`
draws portals differently, so it shares none of them. Those 29 older pictures were deleted on
purpose, to keep the folder inside its budget:

- the pictures folder went from 7.8 MB to 3.9 MB;
- the pictures kept are those of the latest drawing, which `final` uses.

The reports and data files of `first` and `portals-by-length` stay, as a record of how the
scoring changed. Their picture links were removed, and their data files still name the
pictures' paths, which no longer exist.

### The pictures against the budget

The budget is about 300 KB a picture and 10 MB for the whole folder. It is measured, not
enforced.

| | Pictures | Largest | Mean | Pictures folder | Whole folder |
|---|---|---|---|---|---|
| First report (T029) | 29 | 168,016 B (mine-seg-1) | 137,563 B | 4,168,305 B | |
| Now (`final`) | 31 | 167,936 B (mine-seg-1) | 139,117 B | 4,312,630 B | 5,102,564 B |

Every picture is about half the 300 KB limit, and the folder is at about half of 10 MB. A
picture is a lossy WebP image 1,000 pixels wide (40 pixels a cell) with a legend strip.

## Limits and open questions

- **One person's references.** Each map has one reference, drawn by hand by the owner.
  Where the owner's reading of a map is debatable, the scores inherit it. The windows above
  were settled only by asking the owner.
- **Three maps.** The castle, the tavern and the mine are all 25 by 25 cells. Nothing here
  shows how either way does on a larger map, or on another style of map.
- **Few runs per setup.** Most rows of the model-for-model table rest on one trace. Only
  Sonnet at medium on the tavern (four traces) and the tavern team after the fixes (three)
  have more than one.
- **Run-to-run variance is large.** The mine's two team traces used the same model, effort
  and prompts:

  | Trace | Tiles | Portals combined | Cost |
  |---|---|---|---|
  | mine-seg-1 | 4 | 88.3% | 1.387 |
  | mine-seg-2 | 1 | 57.2% | 0.803 |

  So some of the gap between any two single traces here may be chance rather than a cause.
  The castle team's four Sonnet traces after the wall and brief fixes span 20.8% to 89.2%
  on portals.
- **The stage list is partly inferred.** Records do not say which prompts they ran with. Two
  stages are marked uncertain in the report (the tavern trace of 09:00 and mine-seg-1), and
  mine-single-1's stage is the owner's grouping.
- **Exports with the same name.** An export names no trace. Every export of a map carries
  the map's file name: the 13 in `out/traces/` are 9 copies of `tavern_map_grid.dd2vtt` and
  4 of `castle_map.dd2vtt`. An export is paired with its record only by sitting in the same
  folder. An export moved out of its folder is scored alone, with no model, time or cost, and
  nothing tells two such files apart (spec OQ-2). This is still open.
