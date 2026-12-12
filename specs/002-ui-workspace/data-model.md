# Data Model: UI Workspace

**Date**: 2026-12-10 | **Plan**: [plan.md](plan.md)

Four groups of data: what crosses the contract, what the screen holds, what the stand-in
holds, and the configuration. Field-level shapes of the first group are in the contract's
schema files and are not repeated here; this document gives the meaning, the rules and the
state transitions.

## 1. Contract entities

Shapes: [api.schema.json](../../contracts/workspace/v1/schemas/api.schema.json) and
[events.schema.json](../../contracts/workspace/v1/schemas/events.schema.json).

| Entity | Schema name | Notes |
|--------|-------------|-------|
| Settings | `Settings` | Fetched once at startup. Carries the contract version, the simulated flag, every limit and default the screen shows, and the providers |
| Provider | `Provider` | `id`, `name`, `key_present`, `models` in order |
| Model | `Model` | `id` sent when a trace starts; `name` shown; `description` optional, a few words shown at the right of the model's row when present (FR-035) |
| Accepted format | `ImageFormat` | `label` shown; `media_type` and `extensions` build the file picker's filter. `label` and `extensions` are configured; the backend verifies a file by its content, never by its extension |
| Map | `MapDetails` | `map_id`, file name, original width and height |
| Grid proposal | `GridProposal` | Available with `source` (`detected`, `estimated`) and `columns`, or not available with a reason |
| Grid | `ConfirmedGrid` | Columns, rows, cell size, crop right and bottom, working size, and where the working image is |
| Trace | `TraceStarted`, `TraceEvent` | A reference, then its stream |
| Feed entry | `Reasoning`, `ToolCall` | In `seq` order |
| Wall, portal | `WallPlaced`, `PortalPlaced` | `id`, `a`, `b` in grid cells |
| Light source | `LightPlaced` | `id`, `position` in grid cells; no range |
| Ending | `Completed`, `Failed`, `Capped`, `Cancelled` | Counts, and elapsed time and cost where known |
| Refusal | `Problem` | `kind`, `message`, optional `limit` and `nearest_columns` |
| Export | Response headers of request 8 | File name; `complete` or `partial` |

## 2. The grid calculation

One rule, stated in the contract ("The grid rule"), implemented twice: in the screen for the
overlay and the crop text while the user types, and in the backend, whose answer is final.
Both implementations are pure functions and are tested against one shared file of cases,
`contracts/workspace/v1/examples/grid-cases.json`, written by hand from the specification's
worked examples before either implementation exists (SC-005: at least 30 cases).

**Input**: image width `W`, height `H`, columns `c`, and the setting `max_columns`.

**Result**, one of:

| Result | Fields |
|--------|--------|
| Usable | `columns`, `rows`, `cell_size_px`, `crop_right_px`, `crop_bottom_px`, `exact` (both crops are zero) |
| Refused | `kind`: `columns_out_of_range`, `cell_too_small`, `no_complete_row` or `crop_too_large`; with `crop_too_large`, `nearest_columns` |

**Derived functions**, in the screen's module only:

| Function | Returns |
|----------|---------|
| Nearest usable columns | The usable `c` nearest to a refused one; of two equally near, the smaller. None if no `c` from 1 to `max_columns` is usable |
| Exact-fit suggestions | Pairs (columns, rows) with both crops zero and `c <= max_columns`, nearest the current value first (of two equally near, the smaller first), at most `suggestion_count`. Trivial pairs are removed before the count is applied. The value already in the field is never offered, even when it is itself an exact fit |

**Decision the specification leaves open**: the edge case "no exact-fit suggestions other
than trivial ones" does not define trivial. This plan defines it: a suggestion is trivial,
and is not offered, when it has one column, one row, or a cell of one pixel.

**Worked values** (the first cases of the shared file):

| W × H | c | Result |
|-------|---|--------|
| 2800 × 2100 | 40 | cell 70, 30 rows, exact |
| 2800 × 2100 | (suggestions, `max_columns` 60) | 4×3, 8×6, 16×12, 20×15, 28×21, 40×30, 56×42 are the exact fits; with 40 in the field the other six are offered, nearest first |
| 2000 × 1500 | 30 | cell 66, 22 rows, crop 20 right and 48 bottom |
| 1000 × 800 | 60 | cell 16, right crop 40: refused, `crop_too_large`, nearest 58 (cell 17, 47 rows, crop 14 and 1) |
| any | 0, 61, 2.5, empty | `columns_out_of_range` for the first three with `max_columns` 60; an empty field is no value and no error |

## 3. What the screen holds

Nothing here survives a reload except Preferences (FR-090).

### Workspace state

| Field | Type | Notes |
|-------|------|-------|
| `settings` | not loaded, loading, loaded, failed, unsupported version | Nothing else is available until loaded |
| `map` | none, or file, object URL, `MapDetails` | The object URL is revoked when the map is replaced. After a confirmed crop the map shown is still this file, with the visible area narrowed to the working size |
| `upload` | idle, sending, rejected (file name, kind, limit) | A rejection changes nothing else (FR-015) |
| `proposal` | waiting, available, not available, failed (and whether the map must be loaded again), none | Never overwrites `columnsInput` once the user has typed (FR-031). Failed when the request got no usable answer; the field stays usable (FR-066). The second is set when the refusal is `map_not_found`: the step then offers "Load the map again" in place of the generic failure. Each action names its map, so a late answer for a replaced map is dropped |
| `columnsInput` | text | What the field shows; the grid module parses it |
| `cropConsent` | boolean | Cleared whenever `columnsInput` changes |
| `grid` | none, or `ConfirmedGrid` | Set only from the backend's answer |
| `gridConfirmation` | idle, confirming, refused (the `Problem`) | Confirming while the answer is awaited (FR-065). Back to idle on a change of `columnsInput` or `cropConsent`, a new map, or a confirmed grid; the controller abandons the confirmation then, and ignores its late answer |
| `traceStart` | idle, starting, refused (the `Problem`) | Starting while the answer to "start a trace" is awaited (FR-065). A refusal of the start or of the stream is held for the Model step (FR-066). Back to idle when the trace starts, on a new map, on a change of the grid, and (a refusal only) when another model is chosen; the controller ignores a late answer then |
| `traceCancel` | idle, refused (the `Problem`) | A cancel that got no answer or was refused, held for the Model step (FR-066). That a cancel is awaited is the trace's `cancelRequested`. Back to idle when the cancel is asked for again, when the trace ends or another starts, on a new map and on a change of the grid |
| `selectedModelId` | none or id | From Preferences if still offered and its provider has a key (FR-037) |
| `lastUsedModelId` | none or id | The model the list marks "Last used" (FR-037). From Preferences on the same condition as `selectedModelId`, so the two are set together or not at all; then the model of each trace started. Not changed by selecting another model |
| `showToolCalls` | boolean | From Preferences, else the settings default |
| `theme` | `dark`, `light` | From Preferences, else the settings default |
| `openStep` | 1 to 4 | One step open at a time |
| `tracingOpen` | boolean | Step 5, Tracing, is open or closed beside the accordion; open from the start |
| `drawerOpen` | boolean | Used only in the drawer layout |
| `layers` | grid shown, geometry shown | The two switches of the map header |
| `view` | zoom and centre | Reset to fit when the map or the working size changes |
| `downloaded` | boolean | True after a download succeeded since the last trace ended |
| `download` | idle, in progress, failed (reason, and whether the map must be loaded again) | The second is set when the refusal is `map_not_found`: the same download cannot succeed |
| `pendingConfirmation` | none, or the action awaiting an answer | Replace map, change grid, start trace |

**Derived, never stored**:

- *Result not downloaded* (FR-052): the trace holds at least one item, no trace is running,
  and `downloaded` is false. The three confirmations and the leave confirmation all use this
  one function.
- *Leave confirmation* (FR-097): a trace is running, or a result is not downloaded.
- *Start trace available* (FR-039): the grid is confirmed, a model is selected, and no start
  request is in flight; otherwise the reason.
- *Export state* (FR-054 to FR-056): nothing to export, running, complete, incomplete.
- *Stopped by* (FR-055, FR-056): cancelled, failed or capped when the trace ended that way
  (a lost connection is a failure); otherwise none. The Export step's warning names it in one
  phrase. With nothing placed it is why the step offers "Trace again with another model",
  which opens the Model step as it does beside a result; before any trace the step offers
  nothing.

### Trace state machine

One reducer. Its inputs are the contract's answer to "start a trace", the contract's events,
and the local signals the specification requires. Components render from its state and hold
no trace logic.

| State | Meaning |
|-------|---------|
| `idle` | No trace on this map and grid |
| `running` | Started; events arriving |
| `completed` | Ended with `completed` |
| `cancelled` | Ended with `cancelled` |
| `failed` | Ended with `failed`, or the stream was lost |
| `capped` | Ended with `capped` |

**Data carried in every state but `idle`**: `traceId`, `model`, `phase` (name, position,
total) or none, `feed` (entries in order, each a reasoning line, a tool call or an "item
ignored" note), `walls`, `portals`, `lights`, `lastSeq`, `cancelRequested`, and after an
ending: `counts`, `elapsedSeconds`, `cost`, `reason`.

Three details fixed when the machine was built: it also holds the confirmed `grid` (columns
and rows), given with "trace started", because an item outside the grid cannot be judged
without it; `reason` is either the backend's text or the mark "connection lost", for which
the screen chooses the sentence; and the "invalid event" input carries the event's `seq`
when it could be read, so that the next valid event is not mistaken for a gap.

| From | Input | To | Effect |
|------|-------|----|--------|
| `idle`, any ended state | Trace started (answer to request 5) | `running` | Previous feed and geometry replaced by empty ones |
| `running` | `phase_started` | `running` | Phase replaced |
| `running` | `reasoning`, `tool_call` | `running` | Appended to the feed |
| `running` | `wall_placed`, `portal_placed`, `light_placed` inside the confirmed grid | `running` | Item added |
| `running` | A placed item outside the confirmed grid | `running` | Not added; an "item ignored" note appended |
| `running` | An event that does not validate | `running` | An "item ignored" note appended |
| `running` | Cancel requested (local) | `running` | `cancelRequested` set; nothing else changes until an ending event arrives |
| `running` | Cancel failed (local: no answer, or a refusal) | `running` | `cancelRequested` cleared, so the cancel can be asked for again; nothing else changes |
| `running` | `completed` | `completed` | Summary stored |
| `running` | `cancelled` | `cancelled` | Summary stored |
| `running` | `failed` | `failed` | Reason and summary stored |
| `running` | `capped` | `capped` | Reason and summary stored |
| `running` | Stream lost, or `seq` not `lastSeq + 1` (local) | `failed` | Reason "connection lost"; counts taken from what was received |
| Any ended state | Any event | Unchanged | Ignored: one outcome per trace (CR-003) |
| Any | Reset (map replaced, grid changed) | `idle` | Everything cleared |
| `running` | An event with another `traceId` | `running` | Ignored |

Rules:

- Tool calls are always stored in the feed. The checkbox filters what is shown, so turning
  it on shows earlier tool calls in their original positions (FR-038).
- "Inside the confirmed grid" means every coordinate `x` is from 0 to `columns` and every
  `y` from 0 to `rows`, inclusive.
- The counts shown after an ending are the backend's. A test checks they equal the number of
  items drawn (SC-010) for every recorded sequence.

### Preferences

| Field | Type | Kept in |
|-------|------|---------|
| `lastModelId` | id or none | Browser storage, one key, one JSON value |
| `showToolCalls` | boolean or none | The same value |
| `theme` | `dark`, `light` or none | The same value |

One module reads and writes them. Storage that is missing, full, blocked or holds something
unreadable gives "none" for every field and never an error (the edge case "Remembered
preferences are unavailable"). `lastModelId` is written when a trace starts.

## 4. What the stand-in holds

In memory, for one user. Nothing is written to disk and nothing leaves the container.

| Entity | Fields | Lifetime |
|--------|--------|----------|
| Session | Current map, or none | The process |
| Map | `map_id`, file name, bytes, format, width, height | Until another map is submitted (CR-004) |
| Grid | The confirmed grid; cropped bytes if cropped | Until another grid is confirmed or the map is replaced |
| Trace | `trace_id`, model, state (`waiting`, `running`, ended), counts placed, whether its stream was opened, how it ended | Until another trace starts, a grid is confirmed or the map is replaced |

Rules beyond the contract's:

- A trace starts `waiting` and plays its events when its stream is opened. A `waiting` trace
  does not block the start of another; it is replaced.
- Cancel, and the stream's reader going away (CR-010), both stop the playback at once. After
  a cancel the stream sends `cancelled` and ends; after a dropped reader nothing is sent.
- The export is refused with `nothing_to_export` when the trace placed nothing, and is
  `partial` unless the trace ended with `completed` (FR-093).

### Scenario

One JSON file per scenario in `standin/scenarios/`, checked against a model at startup. All
six are loaded and checked whichever is active, so a broken file stops the service.

| Field | Meaning |
|-------|---------|
| `name` | The file's name without its extension. The folder shipped in the image holds exactly six: `success`, `failure`, `capped`, `no-key`, `estimated-grid`, `rejected-upload`. The end-to-end performance test mounts one more beside them, which is never shipped |
| `description` | What the scenario is for |
| `providers_without_key` | Provider ids reported with `key_present: false`. Every other provider is reported as present |
| `upload.reject` | None, or the `kind` every upload that passes the real limits is rejected with |
| `proposal` | `source`, and `cell_px`, the cell size the proposed columns aim at; or not available with a reason |
| `trace.events` | The timed list (below), or `same_as` naming another scenario |
| `trace.cost` | The amount and currency the ending event reports |

Each entry of `trace.events` has `at`, a fraction from 0 to 1 of the configured duration, and
`event`, a contract event without `trace_id`, `seq`, `counts`, `elapsed_seconds`, `cost` and
`model`, which the player fills in. Positions are given as fractions `u` and `v` of the
grid's width and height with a `snap` in divisions of a cell; the player multiplies by the
confirmed columns and rows and rounds, so every item lies inside the grid of whatever map
was loaded (FR-081).

The limits of the shared configuration are applied before the scenario is consulted, in
every scenario (FR-079).

| Scenario | Differs from `success` by |
|----------|---------------------------|
| `success` | Nothing: at least three phases, reasoning, succeeded and failed tool calls, walls, portals, light sources, then `completed` |
| `failure` | Ends partway with `failed` |
| `capped` | Ends partway with `capped` |
| `no-key` | One provider in `providers_without_key` |
| `estimated-grid` | `proposal.source` is `estimated` |
| `rejected-upload` | `upload.reject` is set |

## 5. Configuration

One file, `config/lightmaps.toml` (research R4). No value below exists in code.

### `[workspace]`: read by the backend of the screen

| Setting | Committed value | Rule | Reaches the screen as |
|---------|-----------------|------|-----------------------|
| `accepted_formats` | PNG (`.png`), JPG (`.jpg`, `.jpeg`), WebP (`.webp`) | A non-empty list of tables, each with `id` (the format as the backend's image library names it, in small letters, one it can read; unique), `label` (text shown to the user, not empty) and `extensions` (a non-empty list, each a dot then small letters or digits, each one of that format's, none twice). The media type is the image library's | `accepted_formats` |
| `max_file_size_mb` | `25` | Whole number above 0; megabytes of 1,048,576 bytes | `max_file_size_bytes` |
| `max_columns` | `60` | Whole number above 0 | `max_columns` |
| `exact_fit_suggestions` | `6` | Whole number, 0 or more | `suggestion_count` |
| `max_zoom_percent` | `800` | Whole number, 100 or more; 100 shows one image pixel on one screen pixel (not a share of the fitted size) | `max_zoom_percent` |
| `default_theme` | `"dark"` | `dark` or `light` | `default_theme` |
| `show_tool_calls` | `true` | Boolean | `default_show_tool_calls` |
| `providers` | Three tables | Each with `id`, `name` and a list of models, each with `id`, `name` and an optional `description` (text, not empty when given); ids unique | `providers` |

Committed providers and models, as display data (the identifiers are verified in Feature 3):
Anthropic Claude: Haiku, Sonnet, Opus. OpenAI: Luna, Terra, Sol. Google Gemini: Hydrogen,
Neon. Each committed model has a description of a few words; a model without one is valid.

### `[toolbox]`: one setting shared

| Setting | Committed value | Reaches the screen as |
|---------|-----------------|-----------------------|
| `max_input_image_px` | `8192`, now stated instead of commented out | `max_image_dimension_px` |

### `[standin]`

| Setting | Committed value | Rule |
|---------|-----------------|------|
| `scenario` | `"success"` | The name of a scenario file present in the scenario folder |
| `duration_seconds` | `30` | Number above 0: how long the active scenario's events are spread over |

### Startup checks

The stand-in refuses to start, naming the file and the setting, when: the file named by
`$LIGHTMAPS_CONFIG` is missing or not valid TOML; a setting above is missing; a setting has
the wrong type or breaks its rule; an accepted format's `id` is unknown to the image library, in which case the message lists the formats it can read; `[workspace]` or `[standin]` holds a setting not listed
here; `scenario` names no scenario file; a scenario file fails its check; a scenario's
`providers_without_key` names a provider that is not configured.

### Fixed on purpose

Not limits of the product, and not settings: the contract version and the `/api/v1`
addresses (the contract); the ports inside the containers and the host port in
`compose.yaml`; nginx's read timeout on the event stream; the design tokens, including the
width at which the panel becomes a drawer (FR-095 makes it a token).

None of the values below is a limit of the backend or of the product, and none is a
setting: each is how the screen or the stand-in is made. `frontend/tests/fixed-values-listed.test.ts`
and `standin/tests/unit/test_fixed_values.py` fail when a named numeric constant, an odd
percentage or opacity in a style file, a timeout of `nginx.conf`, or the theme the page
starts in is not accounted for here (SC-015, T119). Each name below is written in code
format because the tests look for it.

**The screen's code**

| Name | Value | Why it is fixed |
|------|-------|-----------------|
| `ZOOM_STEP` | 1.5 | One zoom step multiplies or divides the zoom by 1.5. The range of the zoom is the setting (`max_zoom_percent`); the step is how fast the buttons and keys move through it |
| `WHEEL_NOTCH` | 100 | The pixels of one notch of a mouse wheel as Chromium reports them; a wheel or pinch delta of this size is one zoom step |
| `PERCENT` | 100 | 100 is one image pixel on one screen pixel (`max_zoom_percent`); the conversion between a ratio and a percentage |
| `KEY_STEP_OF_AREA` | 0.1 | An arrow key moves the view by a tenth of the visible area |
| `PORTAL_BAR_OF_CELL` | 0.5 | The bar across the end of a portal is half a cell long; the map draws in image pixels, so the size follows the grid |
| `LIGHT_OF_CELL` | 0.5 | A light source's marker is half a cell across; the contract carries no range (plan.md, "Notes for Feature 3") |
| `END_TOLERANCE` | 2 | The feed counts as at its end within 2 scroll units of the bottom, so that rounding of a fractional scroll position does not stop it following |
| `BYTES_PER_KILOBYTE` | 1024 | A kilobyte; the megabyte is 1,048,576 bytes by the plan's decision |
| `SECONDS_PER_MINUTE`, `MINUTES_PER_HOUR` | 60 | Units of time in the elapsed-time text |
| `SMALL_AMOUNT_DECIMALS` | 4 | Decimal places of a cost below 1; the contract carries the amount and the currency, not how to show them |
| `NAME_ENDING_CHARACTERS` | 4 | When a file name is shortened, this many characters before the end stay visible, so that the extension does |
| `LONGEST_EXTENSION` | 10 | The last part of a name after a dot is taken as an extension if it is no longer than this, the dot included |

Also fixed in the screen, with no constant of its own: the language of number formatting
(English, the same output on every machine); one decimal place for megabytes and seconds;
the key under which preferences are stored in the browser (`lightmaps.preferences`); the
four steps of the panel; the drawing of icons in their own box (viewBox coordinates and
stroke widths) and of the legend's samples in theirs; the HTML input types that carry a
caret (`TEXT_TYPES` of the confirmation dialog: the five types for which the HTML standard
allows a selection).

**Style files other than the tokens.** Shares of a box, not lengths on the screen: the
indeterminate progress bar's moving segment.

| Name | Why it is fixed |
|------|-----------------|
| `Progress.module.css: 0.4` | Opacity of the moving segment |
| `Progress.module.css: 120%` | Width of the track of segments, wider than the bar so that the pattern slides without a gap |
| `Progress.module.css: 10%` | Share of the track one segment fills, with the gap that follows (`16.6667%`, a sixth) |
| `Progress.module.css: 16.6667%` | One sixth of the track: the distance after which the pattern repeats |

**The page.** `index.html` starts in `data-theme="dark"` so that it is readable before the
settings arrive; a test requires it to equal `default_theme` of the configuration.

**`nginx.conf`.**

| Name | Value | Why it is fixed |
|------|-------|-----------------|
| `proxy_read_timeout` | 1 hour | The event stream's read timeout, as listed above |
| `proxy_connect_timeout` | 3 seconds | Reaching the backend; a backend that does not answer is reported as unreachable, not waited for |
| `resolver_timeout` | 3 seconds | A stopped backend has no address; the screen is told so within seconds, not after a minute |
| `resolver valid` | 5 seconds | How long the looked-up address is kept, so that a restarted or replaced backend is found without restarting the proxy |
| `client_max_body_size` | 0 (no limit) | The size limit of an upload is the backend's (`max_file_size_mb`); the proxy must not state a second one |

**The stand-in.**

| Name | Value | Why it is fixed |
|------|-------|-----------------|
| `SERVE_PORT` | 8000 | The port inside the container, as listed above |
| `BYTES_PER_MEGABYTE` | 1,048,576 | The plan's megabyte; the contract carries bytes |
| `CANCEL_CHECK_SECONDS` | 0.05 | How often the player looks for a cancel while it waits between events; far under SC-008's 2 seconds. Stand-in only: the real backend decides its own |
