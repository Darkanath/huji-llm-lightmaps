# The stage list

`evaluation/traces/stages.toml`, committed beside the 29 records. It gives a record a
stage: a short plain name for the state of the prompts and settings it ran with (FR-030a).
It is written once during implementation and corrected by the owner in the file. The
command runs without it being edited: a record on no list is "stage not given" (FR-030b).

## Shape

```toml
# One [[stage]] per stage, in the order the stages happened.
[[stage]]
name = "team, before the prompt fixes"
covers = "None of changes 1 to 23 of docs/results/orchestrated-trace/README.md."
# Optional: who traced, for records of this stage that do not say it themselves.
traced_by = "team"          # "single agent" or "team"
segmented = false

[[stage.trace]]
id = "edcdf6477717439e845c804ef8d84a5b"
name = "tavern-1"           # optional: the name the results README gives the trace

[[stage.trace]]
id = "19161df5924a4abaa2924a7a2bd62494"
name = "castle-1"

[[stage]]
name = "team, tiles"
covers = "Changes 1 to 16, segmented."

[[stage.trace]]
id = "3a055bc0…"
name = "mine-seg-1"
uncertain = "The README names it among the traces change 18 was set from; it may have run with changes 17 to 20."
```

## Rules

| Rule | On a fault |
|---|---|
| The file is TOML and holds only the keys above | The command stops, naming the file and the key |
| `name` and `covers` are present and not empty; a stage's name is used once | Stops, naming the stage |
| A trace id is listed once in the whole file | Stops, naming the id and both stages |
| `traced_by` and `segmented` are used only for a record that says nothing itself; a record's own `agent` and `segment_requested` always win | |
| A stage with no trace is allowed | |
| A listed id that no given record has is not a fault | |

The stage list is not a file of the input folder: `evaluate score` does not list it as
skipped.

## How it is written for the 29 records

Each record's `started_at` is set against the order of the changes in
`docs/results/single-pass-baseline/README.md` and `docs/results/orchestrated-trace/README.md`,
starting from the table of the spec's Assumptions. Where the READMEs cannot settle a
record's stage, it gets the nearer stage and `uncertain` with the reason; the report shows
it beside the stage.
