# Research: Trace Evaluation

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md) | **Date**: 2026-12-14

What was read in the repository before planning, and the choices that follow from it. No
unknown of the Technical Context is left open.

## What was read, 2026-12-14

Beyond the facts already in the spec ("What the repository shows").

- **All 29 records were found and hold their final items.** 13 in `out/traces/01-…` to
  `13-…` (and again in `out/traces/records/`), 11 in `data/records/`, 5 only in the Docker
  volume `llm-lightmaps_lightmap-records`. Every one ends with a `summary` line that has
  `geometry`. The volume also holds the four Haiku records of 2026-12-13 and one `.jsonl`
  file that is not a record.
- **Item shapes.** In a record: a wall and a portal are `{id, a: {x, y}, b: {x, y}}`, a
  light source is `{id, position: {x, y}}`, all in cells. In an export: a wall is a
  `line_of_sight` polyline of two points, a portal has `bounds` (two points), a light source
  has `position`.
- **Record and export hold the same coordinates.** For all 13 single-agent traces the
  counts are equal and the largest difference between a record's coordinate and its
  export's is exactly 0. The export does not round, reorder or merge. SC-004 should hold
  exactly.
- **An export embeds the reference's own image.** For the castle and the tavern traces the
  export's `image` text is identical to the reference's. An export also carries
  `lightmap_tracer.grid` with `confirmed` (true in all 13).
- **A record names its map and grid, not an origin.** `map.file_name` (`castle_map.png`),
  `grid.columns`, `grid.rows`, `grid.cell_size_px`. The tracer's grid always starts at the
  image's corner. A record does not say whether the grid was confirmed.
- **The team's two 1.0.0 records do not say they are the team's.** tavern-1 (`073606Z`) and
  castle-1 (`074648Z`) have no `agent`, no `segment_requested`, no `roles` and no `tiles`.
  By the spec's assumption ("a record without `agent` is the single agent") they would be
  filed as single-agent traces. See R9.
- **The references.** Total wall length, with length drawn twice counted once (R4): castle
  193.511 cells, mine 188.474, tavern 87.832. This is what walls found is a share of. The
  plain sum of the pieces is the same for the castle and the tavern and 188.625 for the
  mine, four of whose pieces are drawn twice (0.151 cell in all; measured in T012).
  Pieces of no length: castle 1, mine 0, tavern 4 (the spec names only the castle's).
  Portal lengths: castle 0.79 to 1.02 cells, mine 1.00 to 1.99, tavern 0.76 to 2.98. The
  shortest wall piece of the mine is 0.011 cell.
- **The record's schema** is `specs/003-single-pass-trace/contracts/trace-record.schema.json`
  (versions 1.0.0 and 1.1.0); the Universal VTT schema is `toolbox/contracts/uvtt.schema.json`.
- **How the other projects are built.** Each is a Python 3.12 project of its own with
  `pyproject.toml`, `uv.lock`, a Dockerfile on `ubuntu:24.04`, a console command, pydantic
  for its settings, pytest, ruff and pyright strict. Settings are read from
  `config/lightmaps.toml`, one table per project, and a missing or unknown setting stops the
  project naming it (`tracer/src/tracer/config.py`).
- **The design system's geometry colours** are in `frontend/src/design/tokens.css`, whose
  colours are defined twice, under `[data-theme="dark"]` and `[data-theme="light"]`. The
  pictures use the dark-theme values: `--color-wall` `#4fc3f7`, `--color-portal` `#ff8a3d`,
  `--color-light` `#ffe066`, the status tones `--color-success-text` `#8fe0b4`,
  `--color-warning-text` `#ffd166`, `--color-error-text` `#ffb4ab`, the text colour
  `--color-text` `#e6e8ec` (the blocked cross), and the map's casing `#0b0d10`. They are not all the same in both themes: the light theme's three status tones
  differ (`#1b6442`, `#6b4e00`, `#8c1d18`).

## R1. Where the command runs

**Decision**: a fourth Python project, `evaluation/`, with its own Dockerfile, added to
`compose.yaml` under the profile `evaluation` with no network and no key. It is run with
`docker compose run --rm evaluation …` from the repository root. Five folders of the
repository are mounted, each at its own place under the working folder, so paths are typed
as they are in the repository: `config` and `evaluation` read only, `docs/results` read and
written, and `out` and `data/records`, where the owner's records and exports are, read
only. The repository's root is not mounted, so `.env` is never in the container. The same command
also runs without Docker, `uv run --project evaluation evaluate …`, as the toolbox's does.

**Rationale**: Principle I asks for a container per component. FR-039 forbids changing the
toolbox, the only other deterministic project. A profile keeps `docker compose up`
unchanged. `network_mode: none`, the absence of `env_file` and mounts that leave out the
root make FR-025 a property of the container, not a promise of the code. A trace in any
other folder is scored with the `uv` form, which reads any path.

**Alternatives considered**: a command of the toolbox (forbidden by FR-039, and scoring is
not a tool an agent calls); a script outside any project (no lock file, no place for its
tests, against Principle I); a service with an HTTP interface (nothing calls it; against
Principle XII).

## R2. Dependencies

**Decision**: pydantic 2.14.4 and Pillow 13.0.0, at the versions the tracer pins. For
development: pytest, ruff, pyright and jsonschema, at the tracer's versions. Nothing else.

**Rationale**: pydantic reads the settings and the stage list with the same strictness as
the other projects and writes the data file's schema. Pillow decodes the map image and
draws the pictures. The geometry is small enough to write by hand (R3, R5) and is then
exact, which a library's buffered shapes are not.

**Alternatives considered**: shapely (already in the toolbox): its buffer of a line is a
polygon approximating the round ends, so "within the distance" would be approximate and the
hand-worked cases could not be met to 1e-9. numpy: the largest run is a few million
distance evaluations, within SC-008 in plain Python. matplotlib for pictures: a heavy
dependency for lines and circles on an image.

## R3. Walls found and right: exact, by intervals

**Decision**: for a piece R of one side and a piece T of the other, the part of R within
distance d of T is computed exactly. The distance from a point of R to T is a convex
function along R, so that part is one interval of R (or nothing): its ends are roots of at
most three quadratics (the two round ends of T and the band along it). For each piece of
R, the intervals from every T are united; the united length is the found (or right)
length of the piece. Found is the sum over the reference's pieces divided by the
reference's length; right is the same with the sides exchanged.

**Rationale**: exact up to floating point, so the hand-worked cases hold to 1e-9 (SC-003)
and a wall at 0.24 or 0.26 of a 0.25 distance falls on the right side with no sampling
step to argue about. How a wall is cut into pieces cannot matter (acceptance 1.3).

**Known effect**: "within the distance" is measured in every direction, so a traced wall
also covers up to d of reference length beyond each of its ends. This follows FR-011 as
written.

**Alternatives considered**: sampling points along the walls (approximate at every
boundary; a hand-worked value would depend on the step); rasterising to pixels (coarser
still); shapely buffers (R2).

## R4. Length on top of length (FR-014)

**Decision**: before anything is measured, each side's wall pieces are made into a set of
pieces that do not overlap: pieces on one line (within `overlap_tolerance_cells`) are
united along that line. A side's total length is the length of this set. Pieces of no
length are dropped here and counted in the pieces read.

**Rationale**: with this, a doubled wall is not more length and not more right, and found
needs no special case, because uniting intervals already counts covered length once.

**Alternatives considered**: counting raw length (a wall drawn twice would be twice as
right, against FR-014).

## R5. Walls off (FR-013): the midpoint rule over the found length

**Decision**: the found intervals of the reference are cut into steps of at most
`walls_off_step_cells` (a setting; 0.01 to start). At the middle of each step the distance
to the nearest traced piece is measured; walls off is the mean of these, weighted by step
length. It is blank when nothing is found.

**Rationale**: the exact integral of the nearest distance over many pieces has no simple
closed form (the nearest piece changes along the wall, and near an end the distance is a
square root). The midpoint rule is exact wherever the distance is linear along a step,
which is everywhere in the hand-worked cases (parallel and slanted walls), and its error
elsewhere is far below the 0.01 cell the report shows. It is deterministic.

**Alternatives considered**: the mean over whole pieces (depends on how walls are cut);
exact integration (several times the code for a difference no report shows).

## R6. One-to-one matching (FR-015, FR-018)

Since the owner's decisions of T031 and after it, portals are measured by length, as walls
(R3, R4, with the portal distance): found and right, and the stretches missing and extra.
The matching below gives portals only the count `matched`, and light sources their found,
right, missing and extra.

**Decision**: a table of costs between reference items and traced items of a kind, with a
pair that may not match marked as such. The assignment with the most matches and, among
those, the least total cost is found by the Hungarian method, written in the project
(about 60 lines), run with both sides in file order. The cost of a pair is two numbers
compared in order: its distance, then the traced item's position in its file. So of two
traced items equally near one reference item, the earlier in the file is matched; any tie
left after that is settled by the method's fixed order of work, which depends only on the
inputs.

- **Portals may match** when each of the four ends lies within the portal distance of the
  other portal's line (the straight piece between its two ends) and the lengths differ by
  no more than the tolerance times the reference portal's length. **The distance of a
  pair** is the mean of those four end distances.
- **Light sources may match** within the light distance; the distance of a pair is the
  distance between the two positions.

**Rationale**: the counts are small (at most 25 by 25), so the method's cubic cost is
nothing. It is exact, unlike taking the nearest pair first, which can leave a reference
item unmatched that another pairing would match.

**Alternatives considered**: nearest pair first (not the most matches); trying every
pairing (exact, but a trace with 40 light sources in one room makes it billions of cases);
`scipy.optimize.linear_sum_assignment` (a large dependency for 60 lines, and its tie order
is not ours to state).

## R7. Blocked portals (FR-017): covering is measured along the portal

**Decision**: a reference portal is blocked when (a) no traced portal comes within the
portal distance of it at any point, and (b) the traced walls cover at least the blocked
share of its length, where covering is measured along the portal: the parts of traced
walls that lie within the wall distance of the portal are projected onto the portal's
line, and the covered length is what those projections cover between the portal's two
ends.

**Rationale**: read with round ends, as walls found is (R3), FR-017 would count an open
doorway as blocked. A correctly traced wall stops at each jamb, and its end alone is
"within 0.25 cell" of the first 0.25 cell of the doorway from each side: 0.5 cell of a
doorway of 0.79 to 1.0 cell, which is at or above the starting blocked share of 0.5. Every
portal a trace merely left out would be reported as walled over. Projecting onto the
portal's line gives a wall that stops at the jamb no covering, a wall that meets the jamb
at a right angle no covering, and a wall drawn across the doorway full covering, which is
what "the trace has a wall across it" means in the spec's terms.

The owner confirmed this after the analysis of plan and tasks, and FR-017 now says it in
these terms (spec, "Session 2026-12-14, after the analysis of plan and tasks").

**Alternatives considered**: FR-017 with round ends and a higher blocked share (the share
would have to depend on each portal's length); shrinking the portal by the wall distance
at each end before measuring (a 0.5-cell window would vanish).

## R8. Matching a trace to its reference (FR-008)

**Decision**: the maps are a table of the configuration: for each map its reference file,
the names of the images that are that map (`castle_map`; `mine_map`; the four tavern
names) and the grid it must have. A record is matched by the name of the image it names,
without its extension. An export is matched by the image it embeds, when that is the very
image a reference embeds; otherwise by its own file name, which the screen makes from the
map's name. A trace matching no map has no reference.

**Rationale**: a record holds only the image's name. An export of a tavern variant embeds
an image that is not the reference's, and would otherwise match nothing.

**Alternatives considered**: a list of image fingerprints per map (exact, but a list of
hashes to maintain by hand, and an export of a map whose working image was re-encoded
would still not match).

## R9. Who traced, when the record does not say

**Decision**: the way of tracing is read from the record where the record says it
(`agent`, `segment_requested`, `tiles`). Where it does not, the stage the record is listed
under may say it (`traced_by`, `segmented`); the stage "team, before the prompt fixes" does.
Only where neither says is the trace the single agent's.

**Rationale**: tavern-1 and castle-1 are the team's and say nothing of it. The stage list
is already the committed, owner-correctable place that says what a record ran with, and the
report shows each trace's stage, so a wrong entry is seen.

**Alternatives considered**: guessing from content (no `commit` line, `phases_reached` 6 of
5): true of these two records and of nothing that is promised; editing the two records:
FR-037a copies them unchanged.

## R10. The grid of a trace against its reference

**Decision**: columns, rows and cell size must be equal; for an export the origin too. A
record has no origin and is taken at the reference's, since the tracer's grid starts at
the image's corner. A reference is refused when its map size is not the map's of the
configuration, or when its embedded image is not columns by rows cells of its
`pixels_per_grid`.

## R11. The data file and repeating a run

**Decision**: the data file is JSON with a fixed order of keys and rows, numbers written
by Python's shortest round-trip form, and nothing in it that depends on the day, the label
or where the files were (file names, never folders). The date and the label are only in
the two files' names. Rows are ordered by map, then start time, then trace id.

**Rationale**: SC-007 then means "the same bytes", which one line of a test can check, and
the first report can be repeated from a clone and compared with `cmp`.

## R12. Pictures

**Decision**: WebP, lossy, drawn with Pillow over the reference's embedded image, dimmed
and scaled to `cell_px` pixels a cell, with a legend strip drawn into the picture. Format,
quality and pixels a cell are settings: `"webp"`, 80 and 40 to start with, which is 1,000
pixels for a map of 25 cells. The budget is about 300 KB a picture and 10 MB for the first
report's whole folder; it is measured when the first report is made and reported, and
fails nothing. The look of
each of the eight cases (four verdicts, for lines and for light sources) and of the
blocked mark is in the configuration, set from the design system's dark-theme tokens; a
test (T023) holds that each colour equals its token in the `[data-theme="dark"]` block of
`tokens.css`. Wall verdicts are drawn by length, not
by piece: the found and the missed parts of one reference piece each get their look.

The fingerprint in a picture's name is the first 12 hexadecimal digits of SHA-256 over the
reference file's bytes, the scoring settings, the picture settings and the version of the
drawing code. A change to any of them gives a new picture beside the old one.

**Rationale**: FR-028a, FR-031, SC-009. A lossless picture of a textured map at this size
is one to three megabytes, as the map images in the repository are; 29 of them would add
tens of megabytes. Lossy WebP keeps lines sharp enough at a tenth of that, and Pillow
writes it with no further dependency. Tests read colours from the drawn image before it is
encoded, since the encoding changes them slightly. Kind is told by shape (line, broken line, disc),
verdict by colour and stroke together, so the four are told apart without colour alone.

## R13. The first report and the record-against-export check

**Decision**: two runs. `first`, over the 29 committed records in `evaluation/traces/`,
repeatable from a clone to the same bytes. `export-check`, over `out/traces/` on the
owner's machine, where each of the 13 folders holds a record and its export; its report
states for each row whether the two agree. `docs/results/evaluation/README.md`, written by
hand as the README of each earlier results folder was, links both, states the check's
result (FR-037b), and holds the owner's reading of the numbers.

**Rationale**: a generated report cannot quote another run's result, and a run over both
folders at once could not be repeated from a clone, where `out/` does not exist.

## R14. Checking the records for keys before they are committed (FR-037a)

**Decision**: a test of the suite reads every file under `evaluation/traces/` and fails on
the known shapes of a provider key (`sk-…`, `sk-ant-…`, `AIza…`) and on the words
`api_key`, `authorization` and `bearer` as a JSON key. Before the commit, on the owner's
machine, the values of `.env` are searched for in the same files once, by a command of the
quickstart; nothing of `.env` is read by the suite.

**Rationale**: the tracer never writes a key to a record (Principle X, and the schema says
so); this is the check that it did not.
