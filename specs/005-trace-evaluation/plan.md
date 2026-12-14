# Implementation Plan: Trace Evaluation

**Branch**: `005-trace-evaluation` | **Date**: 2026-12-14 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/005-trace-evaluation/spec.md`

## Summary

A trace is scored against the owner's own lightmap of the same map: walls by length,
portals and light sources one to one, blocked portals, all in cells, by plain Python with
no model. One command scores the traces it is given and adds a report, a data file and
pictures to one results folder; it also compares two runs or two traces. The first report
covers the 29 existing traces.

Technically this is one new, small Python project, `evaluation/`, in a container of its
own that has no network and no key. It reads three kinds of files it does not own (trace
records, Universal VTT files, the shared configuration) and writes three of its own (the
report, the data file, pictures). Nothing else in the repository changes except the
configuration file, the Compose file and the README.

The spec and its clarifications define the behaviour. [research.md](research.md) gives the
reasons for the choices below. Where this plan decides something the spec left open, see
[What this plan decides](#what-this-plan-decides). Two readings this plan first made on its
own are now the spec's, by the owner's decision after the analysis: how a blocked portal is
measured (FR-017) and who traced where a record is silent (FR-030a).

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**: pydantic 2.14.4 (settings, stage list, the data file's shape) and
Pillow 13.0.0 (pictures), at the versions the tracer pins. The geometry and the matching
are written in the project (research R2, R3, R6)

**Storage**: files only. Read: records (JSON Lines), references and exports (Universal
VTT), the stage list (TOML), `config/lightmaps.toml`. Written: per run a report (Markdown)
and a data file (JSON), and pictures (WebP, lossy), under `docs/results/evaluation/`

**Testing**: pytest, test-first, with made-up maps worked out by hand; ruff and pyright
strict; jsonschema for the two contract tests

**Target Platform**: a Linux container under Docker Compose (profile `evaluation`, no
network), CPU only; the same command also runs with `uv` on the owner's laptop

**Project Type**: command-line tool

**Performance Goals**: the 29 traces scored, drawn and reported within 5 minutes on the
owner's laptop (SC-008). The largest pair is the mine: 832 reference pieces against 288
traced

**Constraints**: no model, network, key or running service (FR-025); the same inputs and
settings give the same data file, byte for byte (SC-007); no setting with a value in code
(FR-022); nothing in the results folder is ever overwritten (FR-028); no change to the
screen, the workspace contract, the tracer, the record or the toolbox (FR-039)

**Scale/Scope**: 3 references, 29 traces now and tens more later; at most a few hundred
items a trace. About ten modules and one command with two subcommands

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Checked against constitution 2.0.0 before research and again after the design below. The
result was the same both times.

| Principle | Result | How |
|-----------|--------|-----|
| I. Container-First | Pass | The evaluation is its own container, in Python, with its own project and lock file. It shares no code with any other. It meets the tracer and the toolbox only through files with a committed schema (the record 1.x, Universal VTT 0.3), and its one mount is declared in the Compose file. It is in a profile, so the system still starts with one command |
| II. No Model Training | Pass | No model at all |
| III. Provider-Agnostic Models | Pass | The code names no provider and no model. A model is whatever identifier and name a record carries |
| IV. Agents Propose, Code Decides | Pass | There is no agent. All of it is deterministic work in plain Python, written test-first |
| V. Human-Overridable Pipeline | Pass | Nothing is inferred about a map. What the evaluation itself decides for a trace (its stage, and who traced where the record is silent) is in a file the owner corrects, and is shown in every report |
| VI. Segment, Verify, Merge | Not applicable | Nothing is traced |
| VII. Output Correctness | Pass | No Universal VTT file is written. An export made from an unconfirmed grid is marked so in its row |
| VIII. Evaluation Is a Feature | Pass, with one recorded deviation | This feature is that principle: references in the repository, a repeatable scoring run, results on disk that can be compared across runs, quality from the scores, latency and cost from the records. Deviation: the run scores traces that exist; it does not make them (Complexity Tracking) |
| IX. Observability and Cost Control | Pass | No model call is made. Time and cost are read from the records as they are |
| X. Secrets and Data | Pass | The container is given no key and no network, and the folders mounted into it do not hold `.env`. The 29 records are checked for keys before they are committed (research R14). The maps in the pictures are the owner's, already in the repository |
| XI. Testing Discipline | Pass | Test-first for every module, every branch; offline, at no cost; contract tests for both formats it consumes and for the data file it writes |
| XII. Simplicity | Pass | One new project and container, required by Principle I and by FR-039. Two dependencies, both already used in the repository. No geometry library, no service, no database |
| XIII. Interface Quality | Pass | There is no screen work. The pictures take their colours from the design system's tokens, and a test holds them equal |

**Gate result**: pass, with the one entry of Complexity Tracking. The deviation that
Feature 4 recorded against Principle VIII ("the evaluation run still does not exist") ends
with this feature.

## Project Structure

### Documentation (this feature)

```text
specs/005-trace-evaluation/
├── plan.md              # This file
├── research.md          # Phase 0: what was read in the repository, and the choices
├── data-model.md        # Phase 1: settings, reference, trace, score, run, comparison
├── quickstart.md        # Phase 1: how to run and check the feature
├── contracts/
│   ├── README.md        # What is added, what is consumed, versioning
│   ├── command.md       # evaluate score, evaluate compare
│   ├── data-file.md     # The data file of a run, 1.0.0
│   └── stage-list.md    # stages.toml
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

Everything is added (`+`) except three files that change (`~`).

```text
evaluation/                              # + the new project
├── pyproject.toml, uv.lock, Dockerfile, .dockerignore, README.md
├── references/                          # FR-001: the owner's exports, copied unchanged
│   ├── castle.dd2vtt                    #   from toolbox/samples/maps/castle_map.dd2vtt
│   ├── mine.dd2vtt                      #   from mine_map.dd2vtt
│   └── tavern.dd2vtt                    #   from tavern_map_grid.dd2vtt
├── traces/                              # FR-037a: beside the references
│   ├── <29 records>.jsonl               #   copied unchanged
│   └── stages.toml                      #   FR-030a
├── contracts/
│   └── data-file.schema.json            # written from the code's model
├── src/evaluation/
│   ├── cli.py                           # the two subcommands; exit statuses; printing
│   ├── config.py                        # [evaluation]: read, checked, frozen
│   ├── geometry.py                      # points, pieces, distance, the interval of R3
│   ├── walls.py                         # R4 non-overlapping pieces; found, right, off
│   ├── matching.py                      # R6 the assignment
│   ├── portals.py                       # may-match, the pair's distance, blocked (R7)
│   ├── lights.py                        # may-match within the light distance
│   ├── score.py                         # one trace against its reference; combined figure
│   ├── uvtt.py                          # reads a reference and an export
│   ├── record.py                        # reads a record's trace and summary lines
│   ├── stages.py                        # reads the stage list
│   ├── traces.py                        # finds traces under paths; one trace, one row
│   ├── run.py                           # the order of work of `score`; refusals; naming
│   ├── datafile.py                      # the data file's model; writing; reading
│   ├── report.py                        # the Markdown report; summary groups; rounding
│   ├── picture.py                       # the picture; fingerprint
│   └── compare.py                       # the comparison
└── tests/
    ├── unit/                            # one file per module, test-first
    ├── cases/                           # the hand-worked cases of FR-040, as a table
    ├── references/                      # SC-001, SC-002, SC-006 on the committed files
    ├── cli/                             # made-up folders of traces, end to end in a tmp dir
    ├── contract/                        # record and UVTT schemas; the data file's schema
    └── guard/                           # no key in traces/; picture colours equal tokens

config/lightmaps.toml                    # ~ + [evaluation], its maps and its picture table
compose.yaml                             # ~ + the evaluation service, profile `evaluation`
README.md                                # ~ Feature 005; how to score and compare
docs/results/evaluation/                 # + README.md (by hand), the first report, its
                                         #   data file, the export check, pictures/
```

**Structure Decision**: one new project beside the three existing Python projects, built
the same way (uv, ruff, pyright strict, pytest, a Dockerfile on `ubuntu:24.04`). The
references, the committed records and the stage list live inside it, so that the folder
is the whole benchmark; `.dockerignore` keeps them out of the image, and they reach the
container through the mount. `toolbox/`, `tracer/`, `standin/`, `frontend/` and
`contracts/` are not touched.

## Design

### The container

```yaml
evaluation:
  profiles: [evaluation]
  build: ./evaluation
  network_mode: none
  # The same variables as the toolbox and the tracer use in compose.dev.yaml, so that one
  # setting makes every file written into the repository the owner's.
  user: "${TOOLBOX_UID:-1000}:${TOOLBOX_GID:-1000}"
  working_dir: /repo
  environment:
    LIGHTMAPS_CONFIG: /repo/config/lightmaps.toml
  volumes:
    # Read only: the settings and the benchmark (references, records, stage list).
    - ./config:/repo/config:ro
    - ./evaluation:/repo/evaluation:ro
    # The one folder the command writes into.
    - ./docs/results:/repo/docs/results
    # Read only: where the owner's records and exports are.
    - ./out:/repo/out:ro
    - ./data/records:/repo/data/records:ro
  entrypoint: ["evaluate"]
```

Only these five folders are mounted, each at its own place under `/repo`, so a path is
typed as it is in the repository and the files written belong to the owner. The
repository's root is not mounted, so `.env` is not in the container; with no `env_file`
and no network, the container never sees a key. The command writes only under
`docs/results/evaluation/`, and that is the only folder it can write to.

Two things follow. A trace in any other folder is scored with the `uv` form of the
command, which reads any path. And Docker creates a mounted folder that does not exist, as
root: on a clone, `mkdir -p out data/records` once before the first run, as the README
already asks for `data/records`.

### Reading

- **A reference** (`uvtt.py`): parsed, then checked against its map's table (research
  R10). Every reference is read before any trace, and a fault in one stops the run
  (FR-002).
- **A record** (`record.py`): the first line and the last. Every other line is not parsed.
  What "holds final items" means is in data-model.md section 3; the record's version does
  not decide it (FR-007).
- **An export** (`uvtt.py`): the same reader as a reference, plus the tracer's
  `lightmap_tracer.grid.confirmed`.
- **Finding traces** (`traces.py`): folders are walked; files are sorted by name, so the
  order of work never depends on the file system. One trace gives one row
  (data-model.md section 3).

### Scoring

`score.py` takes a reference, a trace's items and the settings, and returns a score. It
reads no file and prints nothing, so every case of FR-040 is a plain function call.

- **Walls** (`walls.py`, `geometry.py`): research R3, R4, R5. The one hard function is
  "the interval of piece R within d of piece T"; found, right and the covering of a blocked
  portal are all built on it.
- **Portals and light sources** (`portals.py`, `lights.py`, `matching.py`): research R6.
  `matching.py` knows nothing of portals or light sources: it is given a table of costs.
- **Blocked** (`portals.py`): research R7, over the reference portals with no traced portal
  within the portal distance.
- **The combined figure** and every "not a number" case: data-model.md section 5.

### One run

`run.py` is the order of work of [contracts/command.md](contracts/command.md). Everything
that can refuse does so before the first file is written. Files are created with exclusive
creation, so a name that appeared meanwhile is a refusal, not an overwrite.

### The report

Markdown that reads on GitHub, in this order:

1. **What this rests on** (FR-033): the references with their counts; every setting;
   given, scored, not scored, skipped, stage not given; each unscored trace with its
   reason; how many traces had a record and an export, and how many of those disagree.
2. **The table** (FR-029): one row per scored trace, in the data file's order.
3. **The summary** (FR-030): data-model.md section 8, the one table and the totals per
   map for each way of tracing.
4. **Per trace**: its picture, and its missing, extra and blocked items with positions.
5. **Skipped files**, folded.

Numbers are rounded here and only here (data-model.md section 10).

### Pictures

Research R12 and data-model.md sections 1 and 7, as WebP at the quality and pixels a cell
of the settings (lossy, 80 and 40 to start with: about 300 KB a picture, 10 MB for the
first report's folder; measured in step 4 and reported, failing nothing). Drawing order, bottom to top: the dimmed
map; reference found; traced right; reference missed; traced invented; blocked marks; the
legend strip. So what is wrong is never hidden under what is right. Walls and portals are
drawn by length, in their found, missed, right and invented stretches; a portal's tick only
at its own ends.

### Comparison

`compare.py` reads two data files and nothing else (data-model.md section 9). It shares
the report's rounding and the summary's mean, so a mean in a comparison is the mean the
report shows.

### The first report

1. Copy the three references and the 29 records into `evaluation/` (13 from
   `out/traces/NN-…/`, 11 from `data/records/`, 5 from the records volume with
   `docker compose cp tracer:/records …`), unchanged. Check them for keys
   (quickstart section 6).
2. Write `stages.toml` from the spec's table and the two results READMEs, settling the two
   open points the spec names or marking them uncertain.
3. Run `first` over `evaluation/traces`, and `export-check` over `out/traces`.
4. Write `docs/results/evaluation/README.md` by hand: what the folder holds, the check's
   result (FR-037b), the pictures' size against the budget, and what the numbers say,
   including the 17 portals of OQ-1 for the owner to confirm.

## What this plan decides

| Spec left open, or says otherwise | Decided here | Why |
|-----------------------------------|--------------|-----|
| Where the command runs (Assumptions) | A container of its own, profile `evaluation`, no network; also runnable with `uv` | Research R1 |
| How "within the wall distance" is measured (FR-011, FR-012) | In every direction, exactly, by intervals. Traced wall within the distance of a jamb counts as right; the spec's edge case now says so | Research R3 |
| How walls off is computed (FR-013) | The midpoint rule over the found length, with a step from the configuration | Research R5 |
| The distance of a pair of portals, and the fixed rule for ties (FR-015) | The mean of the four end distances; then the traced item earlier in its file | Research R6 |
| "No traced portal lies within the portal distance" (FR-017) | No traced portal comes within the portal distance of the reference portal at any point | The plainest reading; a door in the wrong place nearby is extra, not a wall across |
| How an export is matched to a map when its image is not a reference's (FR-008) | By its file name | Research R8 |
| Settings beyond the five of FR-022 | The step of walls off, the tolerance for "on one line", the tolerance for record against export, the three paths, the maps, the picture's look | FR-023 |
| What the summary's means cover (FR-030) | The scores, and time and cost | Principle VIII asks for latency and cost beside quality |
| "Model" in the summary | The model with its effort | The baseline has Sonnet at three efforts |
| What is inside the data file | No date, label or folder | So that SC-007 is "the same bytes" (research R11) |
| What a folder's other files are | Skipped and named, except the stage list and README files | FR edge case; `out/traces/` holds pictures and scripts |
| What `compare` writes | Nothing; it prints | FR-034 says print; the owner redirects it if wanted |
| Which folders the container is given | `docs/results` to read and write; `config`, `evaluation`, `out` and `data/records` to read only | So that `.env` is never in the container, and the command can write nowhere but the results |

## Testing

Tests come first for every piece of code, and every branch, error branches included, has a
failing test before the code that satisfies it.

| Kind | Where | What |
|------|-------|------|
| Unit, test-first | `evaluation/tests/unit/` | The interval of one piece within d of another, in each arrangement (parallel, crossing, end on, apart, a piece of no length); non-overlapping pieces; found, right, off; the assignment (most matches before least distance; the tie); may-match for portals and light sources, each condition on each side of its limit; blocked, each condition; the combined figure and every "not a number"; each reader and each of its refusals; the stage list and each fault; finding traces, pairing and duplicates; names, fingerprints and each refusal to write; the report's rounding and groups; the comparison, each case and each refusal; every setting missing, unknown or out of range |
| Hand-worked cases | `evaluation/tests/cases/` | FR-040's list, one row each with the score worked out by hand, to 1e-9: each score on small made-up maps; a wall cut differently; a wall at 0.24 and at 0.26; a portal walled over; a doorway left open between two jambs (not blocked); an empty trace; a door in two pieces; a tie; a doubled wall; wall length on a portal |
| The references | `evaluation/tests/references/` | Each committed reference against itself (SC-001) and against an empty trace (SC-002); the counts of SC-006 |
| The command | `evaluation/tests/cli/` | A folder of three made-up traces, one of a map with no reference and one record with no final items (User Story 2's test); a folder with a record and its export; the same run twice gives the same bytes; a name that exists is refused and nothing is written; two made-up data files compared (User Story 3's test) |
| Contract | `evaluation/tests/contract/` | The made-up records validate against the tracer's committed schema and the made-up exports against the toolbox's; every data file written validates against `data-file.schema.json`, which equals the model's |
| Guard | `evaluation/tests/guard/` | No shape of a key in `evaluation/traces/`; the Compose service mounts the five folders of "The container" and not the repository's root; the picture colours of the configuration equal their tokens in `tokens.css`; the three references equal the toolbox's samples they were copied from |
| The first report, on request | marker `first_report` | Scoring the 29 committed records gives the committed data file's bytes (SC-005, SC-007) |

No end-to-end test is added or run: the feature has no screen work (FR-041).

## Order of work

Each step ends with the suite green and something that can be shown.

1. **The project and its settings**: the skeleton, the container, `[evaluation]`, the
   readers of references, records and exports. Shown: the references' counts (SC-006).
2. **Scoring** (User Story 1), test-first from the hand-worked cases: geometry, walls,
   matching, portals, light sources, blocked. Shown: each reference against itself and
   against nothing.
3. **One run** (User Story 2): finding traces, the stage list, the data file, the report,
   pictures. Shown: a report over the made-up folder.
4. **The records and the first report**: copy, check for keys, write the stage list, run.
   **Checkpoint with the project owner**: the 17 portals of OQ-1, the stage list, the
   picture's look, and the starting values of the settings are looked at on real numbers
   here.
5. **Comparison** (User Story 3).
6. **Closing**: the export check on the owner's machine, the results README, the
   repository's README.

## Risks

| Risk | What is done about it |
|------|-----------------------|
| The owner's reference and a correct trace disagree by more than the distance (the reference's walls follow one face, the team's rule is the wall's middle) | The first report shows walls off beside found; the distance is a setting, and a changed setting gives a new run beside the old one, compared with `compare` |
| The mine's reference is 832 short pieces of a curve and a trace draws it with 288 | Length, not pieces, is what counts (R3); the mine against itself and mine-seg-1, judged fully correct by the owner, are the two checks |
| Plain Python is too slow on the mine | A bounding-box test before the interval; SC-008 is measured in step 4. numpy stays out unless that fails |
| A stage is wrong for a trace | The report shows each trace's stage and marks the uncertain ones; the list is one file the owner edits |
| Pictures add many megabytes to the repository | Lossy WebP at 1,000 pixels; one picture per trace and fingerprint. The first report's 29 are measured against the budget in step 4 and the result is reported; quality and pixels a cell are settings if the owner wants them smaller |
| A lossy picture blurs the thin lines that tell the verdicts apart | The lines are drawn with a dark casing and at widths set for 40 pixels a cell; the owner looks at castle-seg-sol at the checkpoint (SC-009), and quality is a setting |
| A committed record holds something private | Research R14: the shape check in the suite and the `.env` search before the commit |

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| VIII: the evaluation run scores existing traces and does not make them; a model configuration is traced by hand in the screen first | The spec puts starting traces out of scope, and FR-038 forbids calling a provider in this feature | A run that traces needs a way to start a trace without the screen, which Feature 3 dropped, and would spend money on every evaluation. Scoring what the owner chose to trace keeps the cost decision with the owner |
