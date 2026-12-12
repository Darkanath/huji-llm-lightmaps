# Data Model: Single-Pass Trace

**Date**: 2026-12-12 | **Plan**: [plan.md](plan.md) | **Spec**: [spec.md](spec.md)

What the service holds, in the order it is needed: its settings, what it keeps in memory,
the agent's state, the model's actions and answers, the events, the endings, and the record.
The bodies and events of the workspace contract are not repeated here; they are generated
from `contracts/workspace/v1/`.

## 1. Settings

A new table `[tracer]` in `config/lightmaps.toml`. Every setting is required. The values
shown are the placeholders the spec's Assumptions give, to be tuned after the first real
traces. `[workspace]` and `[toolbox] max_input_image_px` are read unchanged.
So is `[toolbox] snap_tolerance`, which the toolbox's table may leave out: it is then the
toolbox's default, 0.25 of a cell (see "Grid measurement").

The contract's largest image dimension (`Limit` name `max_image_dimension_px`) is the value of
`[toolbox] max_input_image_px`, applied to the longer side; `[workspace]` has no setting of that
name. The store is mounted at `/data` in this service, as in the toolbox (`STORE_ROOT` in
`fixed.py`).

### Limits and timing

| Setting | Type | Placeholder | Spec |
|---------|------|-------------|------|
| `budget_cap` | decimal as text, above 0 | `"1.00"` | FR-046 |
| `currency` | three capital letters | `"USD"` | FR-066 |
| `step_limit` | whole number, at least 1 | `80` | FR-044 |
| `max_trace_seconds` | number, above 0 | `600` | FR-086 |
| `max_actions_per_step` | whole number, at least 1 | `4` | FR-047 |
| `max_committed_items` | whole number, at least 1 | `2000` | FR-044 |
| `max_feed_lines` | whole number, at least 1 | `500` | FR-047 |
| `max_note_chars` | whole number, at least 1 | `200` | FR-039 |
| `max_reasoning_chars` | whole number, at least 1 | `300` | FR-039 |
| `model_call_timeout_seconds` | number, above 0 | `120` | FR-044 |
| `toolbox_call_timeout_seconds` | number, above 0 | `30` | FR-044 |
| `provider_retries` | whole number, 0 or more | `2` | FR-044 |
| `provider_retry_pause_seconds` | number, above 0 | `5` | FR-044 |
| `output_corrections` | whole number, 0 or more | `2` | FR-025 |
| `quiet_stream_seconds` | number, above 0 | `15` | FR-041 |
| `max_output_tokens` | whole number, at least 1 | `16000` | plan |
| `model_image_max_px` | whole number, at least 1 | `2000` | research R8 |
| `provider_reasoning` | true or false | `false` | FR-085 |
| `toolbox_url` | address | `"http://toolbox:8000/mcp"` | plan |
| `records_dir` | folder | `"/records"` | FR-069 |

### Export defaults

| Setting | Type | Placeholder | Spec |
|---------|------|-------------|------|
| `light.range` | number of cells, above 0 | `6.0` | FR-056 |
| `light.color` | `#rrggbb` | `"#ffffff"` | FR-056 |
| `light.intensity` | number, above 0 | `1.0` | FR-056 |
| `portal.state` | `"closed"` or `"open"` | `"closed"` | FR-056 |

### Phases

`phases` is a list, in order. Each entry has `name`, shown to the user, and `prompt`, a file
in `tracer/prompts/`.

| # | `name` | `prompt` |
|---|--------|----------|
| 1 | Reading the map | `reading.md` |
| 2 | Tracing walls | `walls.md` |
| 3 | Placing portals | `portals.md` |
| 4 | Placing light sources | `lights.md` |
| 5 | Checking the result | `checking.md` |

### Providers and models

One sub-table per provider of `[workspace]`, by its `id`, and one per model, by its `id`.

| Setting | Type | Example |
|---------|------|---------|
| `providers.<id>.adapter` | the name of an adapter in the registry | `"anthropic"` |
| `providers.<id>.key_variable` | the name of an environment variable | `"ANTHROPIC_API_KEY"` |
| `models.<id>.provider_model` | the provider's identifier | `"claude-haiku-5-5"` |
| `models.<id>.effort` | a level the adapter of the model's provider accepts | `"low"` |
| `models.<id>.prices.input` | decimal as text, per million tokens | `"0.10"` |
| `models.<id>.prices.cached_input` | same | `"0.01"` |
| `models.<id>.prices.cache_write` | same | `"0.125"` |
| `models.<id>.prices.output` | same | `"0.50"` |

The eight identifiers and their prices are in research R4.

### Checks at startup

The service refuses to start, naming the setting, when:

- a setting is missing, unknown, of the wrong type or outside its range;
- a provider of `[workspace]` has no `providers.<id>`, or the reverse; its `adapter` is not
  in the registry;
- a model of `[workspace]` has no `models.<id>`, or the reverse; it lacks an identifier, an
  effort or any of the four prices; its effort is not a level the adapter of its provider
  accepts (the registry states each adapter's levels; whether one model takes a level is
  found by the live identifier check, not at startup);
- `phases` is empty, a phase has no name, or its prompt file does not exist; `system.md`
  does not exist;
- `step_limit * (2 + max_actions_per_step) > max_feed_lines` (FR-047). With the placeholders
  this is 80 × 6 = 480 against 500;
- `currency` is not three capital letters;
- `records_dir` is not a folder that can be written.

A provider's key being absent is not an error: the provider is reported as having no key.

### Fixed on purpose

Listed in `tracer/src/tracer/fixed.py`, each with its reason, and checked by a test that
scans the source for other bare limits (SC-019).

| Value | Why it is fixed |
|-------|-----------------|
| The contract version, `1.0.0` | It is what the code implements |
| Port 8000 and the address prefix `/api/v1` | The contract and the frontend's proxy name them |
| Six decimal places for a reported cost | The places an estimate is reported with (FR-046) |
| The store's paths and the 16 hexadecimal digits of an identifier | The store layout contract |
| The pattern of an item's identifier | The toolbox's tool contract |
| The stop deadline of 2 seconds in tests | The spec's own number (FR-043) |
| Exit statuses of the command | The command's contract (contracts/cli.md) |
| The numbered view's drawing: number size (12 px, least 9 px), margin, line weights, the steps 1, 2, 5, 10 | A matter of drawing, found legible in research R8; the picture's size is the setting |
| The toolbox's snap tolerance when the shared file leaves it out (0.25 of a cell) | The setting is the toolbox's, with the toolbox's default; a test compares the value with the toolbox's contract |

## 2. What is held in memory

One `Session`, one of each below, replaced as the contract's rule CR-004 says.

**Map**

| Field | Notes |
|-------|-------|
| `map_id` | given at submit |
| `file_name`, `format`, `width_px`, `height_px` | of the original |
| `original_image_id` | the original in the store |
| `measurement` | see below; absent until the proposal is asked for or the trace starts. Made once for a map and kept; one that could not be made (`unavailable`) is asked for again at the next request |

Image checks run in this order: file size, a full decode, the format, then the longer side
against the dimension limit. An image Pillow flags as a decompression bomb is refused as
`dimension_too_large`, since the contract has no kind for it.

**Grid measurement** (FR-011, FR-083)

| Field | Notes |
|-------|-------|
| `status` | `found`, `not_found`, `unavailable` |
| `source` | `detected` or `estimated`, when found |
| `cell_size_px` | as measured, may be fractional |
| `origin_px` | `x`, `y` as measured |
| `offset_px` | the origin modulo the cell size, each in `[0, cell)`, taken to the nearer side |
| `offset_from_corner` | true when either offset, in cells, is above the toolbox's snap tolerance (`[toolbox] snap_tolerance`); an offset of exactly the tolerance is not above it |
| `confidence` | recorded only; no code branches on it |

**Confirmed grid**

| Field | Notes |
|-------|-------|
| `columns`, `rows`, `cell_size_px` | by the grid rule; the cell is a whole number of pixels |
| `crop_right_px`, `crop_bottom_px` | by the grid rule |
| `working_image_id` | the working image in the store |
| `working_width_px`, `working_height_px` | `columns * cell`, `rows * cell` |

**Trace** (`TraceRun`)

| Field | Notes |
|-------|-------|
| `trace_id`, `model` | the model as configured: id, name, provider, adapter, identifier, prices |
| `state` | see section 6 |
| `events` | the queue; `seq` of the last event |
| `committed` | walls, portals, light sources, in commit order |
| `cost` | `Decimal`, the sum over model calls |
| `started_at`, `ended_at` | from the clock |
| `ending` | absent until the trace ends |
| `stream_opened` | false until the first opening |
| `calls` | the model calls and toolbox calls, for the record |

## 3. The agent's state

The graph's state, a `TypedDict`. Everything the graph routes on is here.

| Field | Type | Changes |
|-------|------|---------|
| `phase_index` | whole number, from 0; -1 before the first phase is entered | `enter_phase` |
| `step_count` | whole number; every call to the model is a step, a correction included (a retry of a failed call is not) | `call_model` |
| `corrections_used` | whole number | `act`; back to 0 after a usable answer |
| `conversation` | list of entries, append-only | every node |
| `pending` | the last `ModelTurn`, or none | `call_model` sets, `act` clears |
| `phase_ended` | true or false | `act` sets, `enter_phase` clears |
| `finished` | true or false | `act`, in the last phase only: `finish` is refused in an earlier one |

A phase is reported by `enter_phase` and by nothing else, so the phases reported are the
phases entered: `phase_index + 1` of them.

**Conversation entries**

| Entry | Holds |
|-------|-------|
| `UserEntry` | text and images: the first view of the map with its grid and numbered edges, a phase's prompt, a correction |
| `AssistantEntry` | the adapter's opaque continuation for that turn, and the tool requests it made |
| `ToolResultEntry` | the request's id, text (for a picture, the range of cells it covers), images, and whether it failed |

The entries are defined with the adapter interface, in `adapters/base.py`. An image is a
`Picture`: a media type (PNG, JPEG or WebP) and the bytes. A conversation is well formed, and
only then can a `ModelRequest` be made from it (`check_conversation`), when: it begins with a
`UserEntry`; every tool request of an `AssistantEntry` is answered by a `ToolResultEntry`
directly after it, each exactly once, carried out or not; a `ToolResultEntry` stands nowhere
else; two `AssistantEntry` never follow each other; and it ends with a `UserEntry` or a
`ToolResultEntry`. These are the rules all three providers share.

## 4. The adapter interface

One protocol, `ModelAdapter`, three implementations. Nothing outside `adapters/` imports a
provider's SDK. It has two methods: `call(request)`, which returns a `ModelTurn` or raises
`ProviderFailure` and never retries, and `aclose()`. A call is abandoned by cancelling the
task that awaits it.

**`ModelRequest`**

| Field | Notes |
|-------|-------|
| `provider_model` | the identifier |
| `system` | the fixed system prompt |
| `tools` | the action definitions: name, description, JSON Schema |
| `conversation` | the entries above |
| `effort` | the model's configured level |
| `reasoning` | whether a summary is asked for |
| `max_output_tokens`, `timeout_seconds` | from the settings |

**`ModelTurn`**

| Field | Notes |
|-------|-------|
| `tool_requests` | each: `id`, `name`, `arguments` as a parsed object |
| `text` | any visible text; not shown in the feed |
| `reasoning` | the summary, or none |
| `stop` | `actions`, `end`, `truncated`, `refused` |
| `usage` | `input_tokens`, `cached_input_tokens`, `cache_write_tokens`, `output_tokens`: four **disjoint** counts, so `input_tokens` excludes cached and cache-write tokens; an adapter whose provider counts cached tokens inside its input total subtracts them (`Usage` in `trace/cost.py`) |
| `continuation` | opaque; stored and handed back unchanged. It is plain JSON, so that a recorded trace can be written to a file and no SDK object outlives its call |

`tool_requests` lists every request the continuation holds; a request cut short by the output
limit is left out of both. `stop` is `refused` when the provider reports a refusal as an
answer (with usage); a refusal reported as an error is a `ProviderFailure`.

**`ProviderFailure`**: its `kind` is `unavailable`, `rejected` or `refused`, with nothing of
the provider's message. Two facts go with the kind, because section 6 has a reason of its own
for each: `timed_out` (with `unavailable`) and `key_not_accepted` (with `rejected`). Only
`unavailable` is tried again.

**The registry** (`adapters/registry.py`) maps the adapter name of `providers.<id>.adapter`
to an entry: `efforts`, the levels its provider's parameter takes, and `build`, which makes
the adapter from an API key. The provider's SDK is imported when the adapter is built. The
configuration loader is given the registry's names and levels; `create_app` is given the
entries, and tests give it entries of their own under the configured names.

## 5. Actions and commits

The shapes offered to the model are in [contracts/model-actions.md](contracts/model-actions.md).

**An answer is usable** when `stop` is `actions`, it has at least one tool request, every
request names an offered action and its arguments fit the action's shape. Otherwise no part
of it is acted on (FR-025). Positions in an action are `{x, y}` objects. The action schemas
(`agent/actions.py`) are not OpenAI-strict as they stand (optional fields are not all required,
some use `anyOf` with null), so the OpenAI adapter adapts them. More requests than `max_actions_per_step` is not unusable: the
first ones are carried out and the rest are answered as not carried out.

**Committed item**

| Kind | Fields | Contract event |
|------|--------|----------------|
| wall | `id`, `a`, `b` | `wall_placed` |
| portal | `id`, `a`, `b` | `portal_placed` |
| light source | `id`, `position` | `light_placed` |

**A commit is accepted whole or refused whole** (FR-027). It is refused, with a reason the
model can act on, when any item:

- has an identifier that does not fit the toolbox's pattern, is repeated in the batch, or
  was used before in this trace by an item of any kind;
- has a point outside `0 <= x <= columns`, `0 <= y <= rows`;
- is a wall or portal whose two ends are the same point.

**Looking before committing** (owner's decision, 2026-12-12, after the first real traces of
T033 committed walls straight from the first picture). A commit of walls or portals is also
refused, before its items are checked, unless every item of it was drawn over the map as a
draft with `overlay_geometry` since the last accepted commit of any kind, in an earlier
answer than the commit, and the drawing succeeded: only then was the model shown the
picture. A draft is known by its kind and its two ends, in either order, exactly as given;
its identifier may differ. The refusal names the first item not drawn and tells the model to
draw its drafts and look. Light sources are not held to this. The model still decides
everything; it only has to look first (`DrawnDrafts` in `agent/commit.py`).

Coordinates are kept exactly as the model gave them. An empty batch is refused. The items are
checked first, and an invalid item outranks the item limit: a batch with a bad item is refused
as bad even when it would also pass `max_committed_items`. A commit that would take the trace
past `max_committed_items` is refused and the trace then ends as failed; reaching it exactly is
accepted.

## 6. The trace's states and endings

```text
started ──(stream opened)──▶ running ──▶ completed
   │                            ├──────▶ cancelled
   │                            ├──────▶ failed
   └──(cancel)──▶ cancelled     └──────▶ capped
```

- `started`: created by "start a trace"; no work is done and nothing is spent. A cancel
  here ends it as cancelled, reported when the stream is opened. Such a trace never began:
  its `cancelled` event carries the counts only (no elapsed time, no cost) and it leaves no
  trace record.
- `running`: the graph's task exists. "A trace is running" in the contract's refusals means
  this state.
- The four endings are final. Exactly one ending event is emitted, by the runner.

**Reason kinds and reasons** (OQ-1). The sentences are in `trace/reasons.py`; `{n}` is the
configured limit.

| Cause | `reason_kind` | Reason |
|-------|---------------|--------|
| Provider error after retries | `provider_error` | The model provider returned an error. |
| Key not accepted | `provider_error` | The model provider did not accept the API key. |
| Refusal | `provider_error` | The model provider declined to process this map. |
| Timeout after retries | `provider_unavailable` | The model provider did not answer in time. |
| Output unusable after corrections | `invalid_model_output` | The model's output could not be used. |
| Step limit | `invalid_model_output` | The trace took more than the {n} steps allowed. |
| Most committed items | `invalid_model_output` | The trace placed the most items allowed, {n}. |
| Limit on total time | `invalid_model_output` | The trace took longer than the {n} allowed. |
| Toolbox unreachable or timed out | `internal_error` | A part of the application could not be reached. |
| Anything unexpected | `internal_error` | The trace stopped because of an internal error. |
| The cap (the `capped` event) | none | The trace reached its budget of {n}. |

`{n}` carries its unit: for the total time, seconds ("longer than the 600 seconds allowed"); for the
cap, the amount with its currency ("budget of 1.00 USD"); for the step and item limits, the number.

## 7. Feed lines

| Line | Event | Made from | At most per step |
|------|-------|-----------|------------------|
| Provider reasoning | `reasoning` | `ModelTurn.reasoning`, shortened to `max_reasoning_chars` | 1, and only with `provider_reasoning` on |
| Note | `reasoning` | the `note` of the step's first toolbox action or commit, shortened to `max_note_chars`; never that of `end_phase` or `finish` | 1 |
| Tool call | `tool_call` | a toolbox action and its result; a refused commit; an action not carried out | `max_actions_per_step` |

Accepted commits, `end_phase` and `finish` make no feed line. Shortening ends the text with
an ellipsis. Summaries are written by `agent/summaries.py`; they say "portal", and hold no
image identifier and no image data.

## 8. The trace record

One file per trace; the schema is
[contracts/trace-record.schema.json](contracts/trace-record.schema.json).

| Line | Count | Holds |
|------|-------|-------|
| `trace` | 1, first | trace id, start time, model (id, name, provider, identifier), map (file name, original and working sizes), confirmed grid, grid measurement with its offset, the governing settings |
| `model_call` | one per call, retries and abandoned calls included | step, phase, start time, duration, outcome, the four token counts, cost |
| `toolbox_call` | one per call | step, tool, request summary, outcome, outcome summary, start time, duration |
| `commit` | one per commit action | step, accepted or refused, the items when accepted, the reason when refused |
| `summary` | 1, last | ending, reason kind and reason, phases reached, counts, elapsed time, cost, whether the result is partial and why, the committed geometry, whether the reader went away |

Never in a record: an API key, a variable's value, image data, a provider's error text, the
conversation.

As built (T029, the minimal record of the skeleton):

- The file is `<records_dir>/<start, UTC, as 20260304T050607Z>-<trace id>.jsonl`. It is
  written once, when the trace has ended and after its ending event: whole into a temporary
  file in the same folder, then renamed. A record that cannot be written is logged by the
  kind of the error and changes nothing else; the temporary file is removed.
- A trace cancelled before its stream was opened never started and has no record.
- Lines are in the order things happened: a step's `model_call` lines (its retries in
  order), then the `toolbox_call` and `commit` lines of its answer as the actions were
  carried out. The run keeps that order as calls are added (`Calls.add`, `Calls.in_order`).
- A `toolbox_call` line is written for every toolbox action of the model, with the tool,
  the two summaries the feed was sent, the outcome (`succeeded`, `failed`, `unreachable`,
  `abandoned`), the tool's error code when it failed with one, the start and the duration.
  The service's own calls outside a step (the grid measurement, the export; `step` 0 in the
  schema) are not kept by the run and have no line yet.
- Times are the date of the start plus seconds of the injected clock, to the millisecond.
- `settings` holds, beside what the schema requires, the currency, the other limits and
  timeouts of `[tracer]` that governed the trace, and the names of the phases; `budget_cap`
  and the four prices are text, as configured.
- In `summary`, `cause` is written for a capped trace too (`cap`), with its `reason`;
  `reason_kind` only for a failed one. `partial_because` is the ending when not completed.
