# Feature Specification: Trace Evaluation

**Feature Branch**: `005-trace-evaluation`

**Created**: 2026-12-14

**Status**: Implemented (T001 to T039); not yet closed by the project owner

**Input**: User description: "Build Feature 5 of VTT Lightmap Tracer: evaluation. Until now a trace has been judged by the project owner looking at it in Roll20. This feature scores a trace against a reference lightmap the owner made by hand for the same map, so that ways of tracing and models can be compared by numbers, and so that a later change to a prompt or a graph can be judged by a run instead of by eye." The full description is the `/speckit-specify` input of 2026-12-14.

## Overview

Features 3 and 4 produced 29 real traces. The only judgement of them so far is the owner's,
by eye, in Roll20, and the only numbers are counts ("the castle beside the owner's export" in
`docs/results/single-pass-baseline/README.md`: counts only, positions not compared). This
feature scores each trace against the owner's own lightmap of the same map, by geometry, with
deterministic code, and writes a report. It is the evaluation run that constitution
Principle VIII requires before any further change to a prompt or a graph.

| Deliverable | What it is |
|---|---|
| References | The owner's lightmaps of the castle, the mine and the tavern, in one folder, each named for its map |
| Scoring | Walls by length, portals and light sources one to one, blocked portals; all in cells, no model |
| The command | One command, run from the repository, that scores the traces it is given and writes a report; it also compares two traces or two groups |
| The report | Per run, in one results folder: a report (a table, a summary by way of tracing and by model, what it all rests on) and a data file; pictures per trace, shared by all runs |
| The first report | Over the 13 single-agent traces of 2026-12-12 and the 16 team traces of 2026-12-14 |

**Terms.**

- A *reference* is the owner's Universal VTT file for one map. Its walls, portals and light
  sources are the truth for that map.
- A *trace* is one tracing of one map, by the single agent (Feature 3) or by the team
  (Feature 4). It is read from its *record* (the record file the tracer writes) or from its
  *export* (the Universal VTT file downloaded from the screen).
- A *kind* is one of walls, portals and light sources.
- *Found* is the share of the reference that the trace has; *right* is the share of the trace
  that the reference has. The *combined figure* of a kind joins the two into one number
  (FR-020).
- The *distance* of a kind is the configured distance within which a traced item counts as
  lying on a reference item.
- A *blocked portal* is a reference portal across which the trace has a wall and no portal.

## Clarifications

### What the repository shows, 2026-12-14

Facts read from the files while writing this specification. They are recorded here because
two of them differ from the feature description.

- **The references.** The owner's exports are already in the repository, as test samples of
  Feature 1 (`toolbox/samples/maps/`). Each is 25 by 25 cells, 70 pixels a cell, origin (0, 0),
  Universal VTT format 0.3.

  | Map | Wall polylines / straight pieces | Portals (of them marked free-standing) | Light sources |
  |---|---|---|---|
  | castle (`castle_map`) | 8 / 168 | 17 (8) | 6 |
  | mine (`mine_map`) | 11 / 832 | 4 (4) | 6 |
  | tavern (`tavern_map_grid`) | 35 / 50 | 23 (0) | 6 |

  The description's castle counts (168 walls, 17 portals, 6 light sources) count walls as
  straight pieces. No reference has `objects_line_of_sight`. In every reference a wall stops
  at each end of a portal and the portal fills the gap, free-standing or not. The tavern has
  four variants (with and without the grid and the baked lighting) with the same geometry;
  every tavern trace was made on `tavern_map_grid`.
- **Every existing record holds its items.** The final walls, portals and light sources of a
  trace are in the `geometry` of its record's closing `summary` line. This holds for the
  single agent's records and for **both** team records written as record 1.0.0 (tavern-1,
  `20261214T073606Z`, 40 / 23 / 8; castle-1, `20261214T074648Z`, 99 / 3 / 6), not only for
  record 1.1.0. Replaying the item operations of every 1.1.0 record gives the same counts as
  its summary. See Q2 below.
- **The traces and where they are.**
  - The 13 single-agent traces of 2026-12-12: `out/traces/01-…` to `13-…`, each folder holding
    the record and the export of one trace.
  - 16 team traces of 2026-12-14, all completed, all of them 1.1.0 except tavern-1 and
    castle-1: 11 records in `data/records/`, and 5 only in the tracer's records volume
    (`20261214T111813Z` tavern and `20261214T112930Z` castle, unsegmented, Sonnet; tavern-seg-1,
    castle-seg-1 and mine-seg-1, segmented, Sonnet). Four of the 16
    (`090010Z`, `092129Z`, `092750Z`, `093629Z`) are not in the table of
    `docs/results/orchestrated-trace/README.md`.
  - `out/` and `data/` are ignored by git: none of these records or exports is in the
    repository yet. See Q1 below.
- **An export names no trace.** An export carries the geometry and the grid (and whether the
  grid was confirmed), but no trace id, model, effort, time or cost. Those come only from a
  record.

### Session 2026-12-14

- Q1: The traces scored by the first report are not in the repository, so no one else can
  repeat it. Are they committed? → A: Yes. The 29 records are copied into the repository,
  beside the references, so that the first report can be repeated from a clone (FR-037a).
  The exports are not copied.
- Q2: The team's two 1.0.0 records (tavern-1, castle-1) hold their final items in their
  summary, against what the description says. Are they scored from their records? → A: Yes,
  like every other trace. "Not scorable from the record" is kept for a record that truly has
  no final items (FR-007). The owner's downloaded files are not needed.
- Q: When the command is run again, does the new report replace the earlier one or go into a
  folder of its own? → A: Neither. One results folder for all runs, nothing overwritten. Each
  run adds a report and a data file named by date and the owner's label, and refuses if either
  name exists. Pictures are kept once in a shared pictures folder, named by trace and a
  fingerprint of reference and settings, reused when they exist. A comparison takes two data
  files from that folder (FR-028, FR-028a, FR-032, FR-034).
- Q: To what precision are the numbers given? → A: In the report, shares to 0.1% and
  distances to 0.01 cell; in the data file, full precision. Tests and the record-against-export
  check compare the data file, to within 1e-9 (FR-032a, SC-003, SC-004).
- Q: The records do not say which prompts a trace ran with; how are traces made under
  different prompts kept apart in the summary? → A: By a stage list, not written by the
  owner. Claude Code writes it once during implementation for the 29 committed records, by
  setting each trace's start time against the dated changes in the results READMEs, and
  commits it beside the records. Stages are few and plainly named, each naming the changes it
  covers. The report shows each trace's stage, so a wrong one is seen and corrected in the
  file. A record not on the list is "stage not given". The owner never has to edit the list
  for the command to run. The record, the tracer and the screen do not change (FR-029,
  FR-030, FR-030a, FR-030b).

### Session 2026-12-14, after the analysis of plan and tasks

Decisions of the owner on the findings of `/speckit-analyze`.

- **Blocked portals** are measured along the portal's own line: a reference portal is
  blocked when traced wall covers its line between its two ends. A wall that stops at a
  jamb covers nothing of it (FR-017). This is settled and is not a question for the first
  report.
- **Who traced, where the record is silent.** tavern-1 and castle-1 are the team's and
  their records have no `agent`. A stage of the stage list may carry `traced_by` and
  `segmented`; they apply to every trace of that stage whose record does not say. Nothing
  is written per record (FR-030a).
- **Wall near a jamb.** Distance is measured in every direction, so traced wall within the
  wall distance of a jamb counts as right, also where it runs into a doorway. This is a
  known effect and is kept; a wall across a doorway is caught by the blocked portals, not
  by walls right (edge cases).
- **Pictures** are WebP, lossy, quality 80, 40 pixels a cell (1,000 pixels for a map of 25
  cells), all three being settings. Budget: about 300 KB a picture and 10 MB for the whole
  results folder of the first report. The budget is measured and reported, and fails
  nothing (FR-028a, Assumptions).
- **The summary** is one table keyed by map, stage, way of tracing and model, and for each
  map a total for each way of tracing (FR-030).
- **The record-against-export check** is stated with the first report, in the results
  folder's README (FR-037b).
- **Pieces of no length**: the castle's reference has one and the tavern's has four.

### Session 2026-12-14, the first report (T031)

Decisions of the owner on the first report (`docs/results/evaluation/2026-12-14-first.md`).

- **Portals are scored by length, as walls are** (FR-016). Found is the share of the
  reference portals' length that has a traced portal within the portal distance; right is
  the share of the traced portals' length that has a reference portal within it. Both sides
  are first made non-overlapping, and the wall's interval code is used. The one-to-one
  matching of FR-015 stays: it gives the lists of missing and extra portals and the
  pictures. Blocked portals are unchanged (FR-017). Why: castle-seg-sol, judged correct
  with all its doors, was found 58.8% by count, because a 2-cell traced door over two
  1-cell reference doors, and a traced door 0.26 shorter than the reference's, matched
  nothing. The data file is `data_version` 1.1.0, with the portals' four lengths; a file of
  1.0.0, such as the first report's, is still read, its portals by count. The first report
  is kept, and the run `portals-by-length` is written beside it.
- **The castle's south wall** (OQ-1): the four gaps of the reference's south wall, at
  y = 22, about 0.8 cells each, are windows, real openings in the wall. The reference
  stands, and a trace that walls them over is right to be scored as missing and blocked
  them.
- **The pictures'** colours and strokes are accepted as they are, the blocked cross in
  `--color-text`.
- **The stage list** is accepted, with its two uncertain entries as marked: tavern 09:00
  and mine-seg-1.
- **Missing and extra portals, and their drawing, follow the length too** (decided after
  the run `portals-by-length`). Missing is the reference portals' length with no traced
  portal within the portal distance, extra the traced portals' length with no reference
  portal within it, each listed as its stretches with their ends (an extra one with its
  portal's id). The pictures draw portals by found, missed, right and invented stretches,
  as walls, with a portal's tick only at its own ends. Blocked portals are unchanged. The
  matching of FR-015 now gives only the count `matched`. So a 2-cell traced door over two
  1-cell reference doors, or a traced door a little shorter than the reference's whose
  ends both lie within the portal distance of the reference's ends, is neither missing nor
  extra. The data file is `data_version` 1.2.0, the same shape as 1.1.0 with the lists so
  measured; the run `portals-drawn-by-length` is written beside the other two.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Score one trace against its reference (Priority: P1)

The owner gives the command one trace of the castle, from its record or from its export. The
command finds the castle's reference, reports the counts it read from it, and prints for the
trace: walls found, right, combined and how far off; portals found, right, combined, with the
missing and the extra portals and their positions; the number of blocked portals; light
sources found, right, combined, missing and extra.

**Why this priority**: Every other part of the feature is this score repeated, grouped or
compared. On its own it already replaces "looked at it in Roll20" with numbers.

**Independent Test**: Score each reference against itself and an empty trace against each
reference; score small made-up maps whose scores were worked out by hand.

**Acceptance Scenarios**:

1. **Given** the castle's reference, **When** it is scored against itself, **Then** walls,
   portals and light sources are each found 100% and right 100%, walls are 0 cells off on
   average, and no portal is blocked.
2. **Given** a trace with no items on the castle, **When** it is scored, **Then** every kind
   is found 0%, right is reported as "nothing placed" (not 0% and not 100%), and the combined
   figure is 0.
3. **Given** a reference wall from (0, 0) to (4, 0) and a trace that draws it as two pieces,
   (0, 0) to (1.5, 0) and (1.5, 0) to (4, 0), **When** walls are scored, **Then** walls are
   found 100% and right 100%: length counts, not pieces.
4. **Given** a wall distance of 0.25 cells and a reference wall from (0, 0) to (4, 0),
   **When** the trace draws it at y = 0.24, **Then** it is found; **When** at y = 0.26,
   **Then** it is not found and not right.
5. **Given** a reference portal in a gap of a reference wall, **When** the trace draws a wall
   across the gap and no portal there, **Then** that portal is missing and counted as blocked.
6. **Given** the castle's record and its export of the same trace (a single-agent trace of
   2026-12-12), **When** each is scored, **Then** every score is the same.

---

### User Story 2 - The report over every trace (Priority: P1)

The owner runs the command over the folders that hold the traces. It scores each one and
writes a report into the repository beside the earlier results: one row per trace, a summary
by way of tracing and by model, a picture per trace, a data file, and a statement of what the
report rests on and of every trace it could not score.

**Why this priority**: This is the first result the feature exists to produce: the 29
existing traces on one scale, from which the owner decides which traces are worth paying for
next.

**Independent Test**: Run the command over a folder holding three made-up traces (one of a
map with no reference, one record with no final items) and check the report's rows, summary,
statement and data file against the expected ones.

**Acceptance Scenarios**:

1. **Given** the 13 single-agent and 16 team traces, **When** the command is run, **Then**
   the report has one row for each trace that can be scored, with its map, who traced it,
   segmented or not, model and effort, every score of User Story 1, and its time and cost.
2. **Given** a trace of a map with no reference, **When** the command is run, **Then** the
   trace is listed under "not scored" with the reason, and has no row in the table.
3. **Given** a record that ends without final items (cancelled before its summary, or
   written without them), **When** the command is run, **Then** it is listed as "not scorable
   from the record", never scored as an empty trace.
4. **Given** any run, **Then** the report states the references used with the counts read
   from each, the value of every distance and tolerance, how many traces were given, scored
   and not scored, and why each unscored trace was not.
5. **Given** a scored trace, **When** the owner opens its picture, **Then** the map shows the
   reference and the trace drawn over it, and what the trace missed, what it invented and what
   it got right are each in a look of their own, told apart without a legend lookup after the
   first.
6. **Given** a run, **Then** the same numbers as the table are written to a data file with
   one row per trace, for charts.

---

### User Story 3 - Compare two traces or two groups (Priority: P2)

Before and after a change to a prompt or a graph, the owner traces the same maps and scores
each set in a run of its own. The command is given the two runs' data files from the results
folder, each whole or narrowed to one trace, and prints the difference in each score.

**Why this priority**: This is how a later change is judged by a run instead of by eye
(Principle VIII). It needs User Stories 1 and 2 first.

**Independent Test**: Compare two made-up data files whose per-map means were worked out by
hand.

**Acceptance Scenarios**:

1. **Given** two traces of the castle, **When** compared, **Then** every score of the second
   is printed beside the first's with the difference, and the portals missing in one and
   found in the other are listed.
2. **Given** two groups, **When** compared, **Then** for each map both groups have, every
   score's mean in each group and the difference are printed, with the number of traces behind
   each mean; a map that only one group has is named and not compared.
3. **Given** two traces of different maps, **When** compared, **Then** the command refuses,
   naming both maps.
4. **Given** two data files made with different tolerances, **When** compared, **Then** the
   command says which settings differ before printing the differences.

---

### Edge Cases

- **A reference that cannot be read** (not valid JSON, not Universal VTT, no grid): the
  command stops before scoring anything, naming the file and the fault.
- **A reference whose grid does not match its map** (map size not 25 by 25 cells for these
  maps, or cell size not that of the map image): refused, naming the file, the grid read and
  the grid expected.
- **A trace whose grid differs from its reference's** (another cell size, columns, rows or
  origin): not scored, listed with both grids. Its coordinates are in other cells and no score
  would mean anything.
- **An export made from an unconfirmed grid**: scored, and its row is marked unconfirmed.
- **A trace that did not complete** (stopped, failed, out of budget) but whose record holds
  final items: scored, and its row shows how it ended. Its items are what it left on the map.
- **A record and an export of one trace both given** (each folder of `out/traces/` holds
  both): one row. The scores from each are compared; if they differ, the row says so and the
  record's scores are reported.
- **Two traced walls on top of each other**: the length is counted once for right; a
  doubled wall is not more right. Likewise two reference walls on top of each other count once
  for found.
- **Traced wall length lying on a reference portal**: not right for walls where it is
  farther than the wall distance from every reference wall. The part within the wall
  distance of a jamb counts as right, because distance is measured in every direction; with
  a wall distance of 0.25 cell that is up to 0.25 cell from each jamb. This is a known
  effect and is kept. What catches a wall across a doorway is the blocked portal (FR-017),
  which is reported separately; neither is folded into the other.
- **A traced portal that is near a reference portal but much longer or shorter**: not a
  match; it is extra, and the reference portal is missing unless another traced portal
  matches it.
- **Two traced portals in one door** (a door in two pieces, as in castle-seg-1): at most one
  matches; the other is extra.
- **A tie in matching**: two traced items equally near one reference item. The pairing is
  decided by a fixed rule, so the same inputs always give the same pairs.
- **A wall piece of no length** (the castle's reference has one, a repeated point at
  (11, 20), and the tavern's has four): counted among the pieces read (FR-003), adds no
  length, and is never found, missed or invented.
- **A record not on the stage list** (a trace made after the list was written): scored, and
  grouped as "stage not given" (FR-030b).
- **A kind the reference has none of**: found is reported as "nothing to find", and the
  combined figure is left blank. (No current reference lacks a kind.)
- **A file in the input folder that is neither a record nor an export**: listed as skipped,
  with its name.
- **A trace record from another map than the three** (the Haiku test traces of 2026-12-13, on
  `map-1000x800.png`): listed as not scored, no reference.

## Requirements *(mandatory)*

### Functional Requirements

#### References

- **FR-001**: The references MUST live in one folder of the repository, one file per map,
  each named for its map: castle, mine and tavern.
- **FR-002**: The command MUST read every reference before scoring any trace, and MUST stop
  with a message naming the file and the fault when a reference cannot be read or its grid
  does not match its map.
- **FR-003**: For every reference, the command MUST report what it read: wall polylines,
  wall pieces, total wall length in cells, portals and light sources.
- **FR-004**: Doors and windows MUST be scored as one kind, portals. A reference portal's
  extent is the line between its two bounds. Its `closed` and `freestanding` flags MUST NOT
  change how it is scored (see OQ-1).
- **FR-005**: A reference's walls MUST be read from its `line_of_sight` polylines, each
  straight piece a wall. Light sources MUST be scored by position only; range, colour,
  intensity and shadows are not scored.

#### What is scored

- **FR-006**: A trace MUST be scorable from a record that holds its final items, and from an
  export. The same trace MUST get the same scores from either.
- **FR-007**: A record that holds no final items MUST be listed as "not scorable from the
  record" with its trace id, never scored as empty. Whether a record holds final items is
  decided by its content, not by its record version: the team's 1.0.0 records hold them and
  are scored from their records (Q2).
- **FR-008**: A trace MUST be matched to its reference by its map: a record by the map image
  it names, an export by the map image it embeds. The four tavern variants all match the
  tavern's reference.
- **FR-009**: A trace of a map with no reference, and a trace whose grid differs from its
  reference's, MUST be listed as not scored, with the reason.
- **FR-010**: All scoring MUST be in cells of the map and done by deterministic code with no
  model, no network and no key. The same inputs and settings MUST give the same report.

#### The scores

- **FR-011**: **Walls found** MUST be the share of the reference walls' total length that has
  a traced wall within the wall distance.
- **FR-012**: **Walls right** MUST be the share of the traced walls' total length that has a
  reference wall within the wall distance.
- **FR-013**: **Walls off** MUST be the mean distance, weighted by length, from the found
  reference length to the nearest traced wall, in cells.
- **FR-014**: Length on top of length (overlapping walls, in the reference or in the trace)
  MUST be counted once.
- **FR-015**: Portals MUST be matched one to one. A traced portal MAY match a reference portal
  when each end of either lies within the portal distance of the other portal's line and their
  lengths differ by no more than the portal length tolerance (a share of the reference
  portal's length). Among the possible pairings, the one with the most matches MUST be taken,
  and among those the one with the least total distance; remaining ties are decided by a fixed
  rule.
- **FR-016**: For portals, the command MUST report found (the share of the reference
  portals' total length that has a traced portal within the portal distance), right (the
  share of the traced portals' total length that has a reference portal within the portal
  distance), each measured as for walls with length on top of length counted once; the
  stretches of reference portal length that are missing (no traced portal within the
  portal distance) and of traced portal length that are extra (no reference portal within
  it), each with the positions of its two ends in cells and its length; and the number of
  portals matched one to one as FR-015 says.
- **FR-017**: **Blocked portals** MUST be the number of reference portals for which no traced
  portal comes within the portal distance and traced wall covers at least the blocked share
  of the portal's own line. Covering is measured along that line, between the portal's two
  ends: the parts of traced walls that lie within the wall distance of the portal are
  projected onto its line, and what they cover of it is the covered length. A wall that
  stops at a jamb, or meets a jamb at a right angle, covers nothing. Each blocked portal
  MUST also be listed with its position.
- **FR-018**: Light sources MUST be matched one to one within the light distance, by the same
  rule as portals (most matches, then least total distance). The command MUST report found,
  right, and the missing and extra light sources with their positions.
- **FR-019**: When a trace has nothing of a kind, right for that kind MUST be reported as
  "nothing placed", not as a number, and found as 0%.
- **FR-020**: For each kind, the command MUST give a combined figure of found and right: their
  harmonic mean, 0 when either is 0.
- **FR-021**: The command MUST NOT give a single score for a whole trace or weight the kinds
  against each other. Such a score is made only if the owner asks for it, in a later change.

#### Settings

- **FR-022**: The wall distance, the portal distance, the portal length tolerance, the light
  distance and the blocked share MUST be settings of the shared configuration file, in a
  section of their own. None MUST have a default in code: the command MUST refuse to run,
  naming the setting, when one is missing.
- **FR-023**: Any other value the report needs (such as the look of the pictures, if not
  fixed by the design system) MUST also come from the shared configuration, not from code.

#### The command

- **FR-024**: One command, run from the repository, MUST take one or more folders or files of
  traces and the run's label, score every trace found, and write the
  report.
- **FR-025**: The command MUST NOT need a key, the network, a model or a running service, and
  MUST NOT start a trace.
- **FR-026**: The command MUST print, as it goes, each reference read with its counts, and
  each trace with its scores or the reason it was not scored.
- **FR-027**: A record and an export found in the same trace folder MUST be taken as one
  trace (one row), and the command MUST check that their scores agree (edge cases).

#### The report

- **FR-028**: Every run MUST write into one results folder of the repository, beside the
  earlier results, shared by all runs: no folder per run, and nothing in it ever overwritten.
  A run adds two files, named by its date and a short label the owner gives on the command:
  the report and its data file (for example `2026-12-14-first.md` and
  `2026-12-14-first.json`). If either name already exists, the command MUST refuse, naming
  it, and write nothing.
- **FR-028a**: Pictures MUST be WebP files of the format, quality and size the
  configuration gives. Pictures MUST be kept once, in one pictures folder inside the results folder,
  shared by all runs. A picture MUST be named by its trace and by a short fingerprint of the
  reference and the settings it was drawn with. A picture that already exists MUST be reused,
  never rewritten; a changed reference or setting gives a new picture beside the old one. Each
  report MUST link to the pictures it rests on.
- **FR-029**: The report MUST have a table with one row per scored trace: the map; who traced
  (single agent or team); its stage (FR-030a); segmented or not, and how many tiles; the model and effort (for the
  team, of each role where they differ); how the trace ended; whether the grid was
  unconfirmed; every score of FR-011 to FR-020; the time and the cost where its record gives
  them; and the record's trace id or the export's file name.
- **FR-030**: The report MUST have a summary: one table whose groups are keyed by map,
  stage, way of tracing (single agent, team unsegmented, team segmented) and model, giving
  each group's number of traces and the mean of each score; and, for each map, a total for
  each way of tracing, with the same figures over all its stages and models.
- **FR-030a**: A stage list MUST be committed beside the records, giving each record (by
  trace id) a stage: a short plain name for the state of the prompts and settings it ran
  with. Stages MUST be few, not one per change, and the list MUST name the changes of the
  results READMEs each stage covers. A stage MAY also say who traced (single agent or team)
  and whether the map was segmented; these apply to every trace of the stage whose record
  does not say, and a record that says always wins. Nothing but its trace id and an
  optional name is written per record. For the 29 committed records it is written once during
  implementation, by setting each trace's start time against the order of the changes in
  `docs/results/single-pass-baseline/README.md` and
  `docs/results/orchestrated-trace/README.md`; the owner corrects it in the file if a stage
  is wrong.
- **FR-030b**: A record not on the stage list MUST be grouped as "stage not given", and the
  report MUST say how many such records there are. The command MUST run without the owner
  editing the list, and MUST NOT refuse a run because of a missing stage.
- **FR-031**: The report MUST have, for each scored trace, a picture of the map with the
  reference and the trace drawn over it, in which the reference items found, the reference
  items missed, the traced items that are right and the traced items invented each have a
  look of their own, and blocked portals are marked.
- **FR-032**: The run MUST write the same numbers as the table to its data file, one row per
  trace, for charts and for comparison (FR-034). Each row MUST also hold its missing and extra
  portals and light sources and its blocked portals, with their positions, and the data file
  MUST hold the settings and the reference fingerprints of the run.
- **FR-032a**: The report MUST give shares (found, right, combined) as percentages to 0.1%
  and distances (walls off, positions) in cells to 0.01. The data file MUST keep every number
  at full precision, unrounded.
- **FR-033**: The report MUST state what it rests on: the references with the counts read,
  the value of every setting used, the number of traces given, scored and not scored, and each
  trace not scored with its reason.

#### Comparison

- **FR-034**: A comparison MUST take two data files from the results folder, and MUST print
  for each score the value on each side and the difference. Either side MAY be narrowed to one
  trace, named by its trace id (or export file name), to compare two traces; otherwise each
  side is the group of all its rows. A comparison reads no record, export or reference and
  scores nothing again.
- **FR-034a**: When the two data files were made with different settings or references, the
  comparison MUST say so, naming what differs, before the differences.
- **FR-035**: For groups, the comparison MUST be made map by map, over the maps both sides
  have, from each side's mean, and MUST name the number of traces behind each mean and any map
  only one side has.
- **FR-036**: Two single traces of different maps MUST NOT be compared; the command refuses,
  naming both maps.

#### The first report

- **FR-037**: The first report MUST be made over the 13 single-agent traces of 2026-12-12 and
  the 16 team traces of 2026-12-14 (tavern, castle and mine with Sonnet; the castle with Opus,
  Sol and Neon; segmented and unsegmented), every one scored from its record, and committed
  with this feature.
- **FR-037a**: The 29 records the first report is made from MUST be copied unchanged into
  the repository, in a folder beside the references, so that the first report can be
  repeated from a clone by running the command over that folder. Before they are committed,
  they MUST be checked to hold no API key (Principle X). The exports are not copied.
- **FR-037b**: The check that a record and its export give the same scores (SC-004) MUST be
  made once over the 13 single-agent traces in `out/traces/` on the owner's machine, and its
  result stated with the first report, in the results folder's README.
- **FR-038**: No trace MUST be made and no provider called in this feature.

#### Boundaries and testing

- **FR-039**: This feature MUST NOT change the screen, the workspace contract, the tracer's
  behaviour, the record or the toolbox.
- **FR-040**: The scoring code MUST be written test-first against cases worked out by hand:
  each score on small made-up maps; a wall cut differently in reference and trace; a wall just
  inside and just outside the distance; a portal walled over; an empty trace; a reference
  against itself; a door in two pieces; a tie in matching.
- **FR-041**: The tests MUST run offline with the rest of the suite, at no cost, and MUST be
  proportionate. There MUST be no end-to-end test: this feature has no screen work.

### Open Questions

Not blocking the plan; each has the answer this specification assumes.

- **OQ-1: Free-standing portals.** 8 of the castle's 17 portals and all 4 of the mine's are
  marked `freestanding` in the reference, a form the description does not cover. In the files
  they sit in a gap of a wall like every other portal. *Assumed*: they are portals like the
  rest and are scored (FR-004). The owner's verdict on castle-seg-sol, "correct, with all 12
  portals", against 17 in the reference suggests the owner may count the castle's portals
  differently; the owner should confirm the 17 when the first report shows them.
- **OQ-2: Pairing an export with its record when they are not in one folder.** An export
  names no trace, so a downloaded file on its own gives a row with geometry only (no model,
  time or cost). *Assumed*: pairing is by being in one trace folder (FR-027); an export
  elsewhere is scored on its own and its row says the record is unknown.
- **OQ-3: The tavern variants.** *Assumed*: the tavern's one reference is
  `tavern_map_grid`, and its geometry is used for all four variants (they are identical). A
  trace of another variant is matched by its image to the tavern.
- **OQ-4: The four team traces not in the Feature 4 results table** (`090010Z`, `092129Z`,
  `092750Z`, `093629Z`). *Assumed*: they are part of "the team's traces of 2026-12-14" and are
  scored. The Haiku traces of 2026-12-13 on `map-1000x800.png` are not.

### Key Entities

- **Reference**: one map's truth. The map it is for, its grid (columns, rows, cell size,
  origin), its walls (straight pieces from polylines), portals (two ends each) and light
  sources (a position each).
- **Trace**: one tracing of one map. Its source (record, export or both), its map, its grid
  and whether that grid was confirmed, its final walls, portals and light sources, and from a
  record: trace id, who traced, segmented or not and tiles, model and effort per role, how it
  ended, time and cost.
- **Score**: one trace against its reference: per kind found, right and combined figure;
  walls off; portals and light sources missing and extra, with positions; blocked portals with
  positions.
- **Stage**: a short plain name for the state of the prompts and settings a trace ran with,
  given to a record by the stage list (FR-030a), the changes it covers, and optionally who
  traced and whether segmented, for its traces whose records do not say.
- **Settings**: the wall distance, portal distance, portal length tolerance, light distance
  and blocked share, as read from the shared configuration for one run.
- **Run**: one use of the command, named by its date and label. It adds a report (table,
  summary, statement of what it rests on, links to its pictures) and a data file to the
  results folder, and never changes what an earlier run wrote.
- **Picture**: one trace drawn over its reference, named by the trace and the fingerprint of
  the reference and settings; shared by every run that scores that trace the same way.
- **Comparison**: two data files of the results folder, each whole or narrowed to one trace,
  and, per map and score, the
  value on each side and the difference.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Each of the three references scored against itself is found 100% and right
  100% on walls, portals and light sources, 0 cells off, with no blocked portal.
- **SC-002**: A trace with nothing on it is found 0% on every kind against each reference.
- **SC-003**: Every hand-worked case of FR-040 gives the score worked out by hand, to the
  data file's precision (within 1e-9).
- **SC-004**: For each of the 13 single-agent traces, the record and the export give the same
  scores in the data file, within 1e-9.
- **SC-005**: The first report accounts for all 29 traces: every one is either a row of the
  table or listed as not scored with its reason.
- **SC-006**: The command reports the castle as 168 walls, 17 portals and 6 light sources;
  the mine as 832, 4 and 6; the tavern as 50, 23 and 6.
- **SC-007**: Run twice over the same traces and settings, the command writes the same data
  file.
- **SC-008**: The command runs over the 29 traces with the network turned off, with no key
  set and no service running, and finishes within 5 minutes on the owner's laptop.
- **SC-009**: Looking at the picture of castle-seg-sol, the owner can point out its missed
  and its invented items without reading the table.
- **SC-010**: Given the single-agent and the team traces of the castle as two groups, the
  command prints a difference for every score.

## Assumptions

- **Starting values of the settings**, to be tuned by the owner after the first report: wall
  distance 0.25 cell, portal distance 0.25 cell, portal length tolerance 0.25 (a quarter of
  the reference portal's length), light distance 1.0 cell, blocked share 0.5. They are values
  in the configuration file, not defaults in code.
- **The references are the owner's existing exports**, copied unchanged into the references
  folder under the names castle, mine and tavern. The originals stay where they are as test
  samples of Feature 1.
- **The record's final items** are those of its closing summary (`geometry`). A record without
  a summary, or whose summary has no geometry, holds no final items.
- **The way of tracing** is read from the record: a record with `agent` "team" is the team,
  and `segment_requested` says whether it was segmented. Where a record has no `agent`, the
  stage it is listed under says who traced and whether it was segmented, if the stage
  carries them (FR-030a); the stage of tavern-1 and castle-1 does. A record without `agent`
  in a stage that says nothing, or on no list, is the single agent, unsegmented.
- **Time and cost** are the record's `elapsed_seconds` and `cost`; an export alone has
  neither.
- **The results folder** is a new folder under `docs/results/`, beside
  `single-pass-baseline/` and `orchestrated-trace/`, and its reports are written so that they
  read on GitHub like the earlier results.
- **The pictures** use the map image embedded in the reference and the project's
  design-system colours where they apply. They are WebP, lossy, at quality 80 and 40 pixels
  a cell to start with (1,000 pixels for a map of 25 cells); format, quality and pixels a
  cell are settings. The budget is about 300 KB a picture and 10 MB for the whole results
  folder of the first report; it is measured when the first report is made and reported
  with it, and exceeding it fails nothing.
- **Where the command runs** (in a container of its own or with the repository's Python
  tools) is left to the plan and its Constitution Check against Principle I; the command needs
  no running service either way.
- **Latency and cost** in Principle VIII are taken from the records as they are; this feature
  adds no measurement of its own.
- **The proposed stages**, from the results READMEs, to be confirmed against each trace's
  start time when the list is written. The changes are numbered as in
  `docs/results/orchestrated-trace/README.md`.

  | Stage | Changes it covers | Traces (start, UTC) |
  |---|---|---|
  | single-pass baseline | Feature 3's prompts; traces 1 to 5 are its own prompt edits | 13 single-agent traces of 2026-12-12 |
  | team, before the prompt fixes (carries: team, not segmented) | none of 1 to 23 | tavern-1 07:36, castle-1 07:46 |
  | team, after the wall and brief fixes | 1 to 16 (walls on the middle, parapets, briefs, pushing back on skipped work) | castle-2 08:53 (1 to 10), tavern 09:00, castle-3 09:10 (1 to 15), castle 09:21, tavern 09:27, castle with Opus 09:36, tavern 11:18, castle 11:29 |
  | team, tiles | 1 to 16, segmented | tavern-seg-1 11:32, castle-seg-1 11:38, mine-seg-1 13:54 |
  | team, final prompts | 1 to 20 (adds doors at junctions, no door split at a tile's edge, limits by tile, longer brief) | castle-seg-opus 15:10, castle-seg-sol 15:17, castle-seg-neon 15:27 |

  Changes 21 to 23 came after the last trace and are in no stage. Two points are to be
  settled when the list is written: whether mine-seg-1 ran before or after changes 17 to 20
  (the README names it among the traces change 18 was set from), and whether the traces of
  09:00 to 11:29 ran with all of 1 to 16. Where the READMEs cannot settle it, the stage is
  the nearer one and the list says it is uncertain.
- **Grouping by model** groups by the model of every role; a team trace whose roles use
  different models is its own group, named by its roles' models.

## Out of Scope

- A line-of-sight or light test (what a token could see).
- Scoring in the screen.
- Starting traces from the evaluation.
- References made by anyone but the owner.
- Scoring maps without a reference.
- A single weighted score for a whole trace (FR-021).
- Thresholds that fail a build.
