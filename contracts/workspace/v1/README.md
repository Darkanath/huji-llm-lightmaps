# Workspace contract

**Contract version**: 1.1.0

Everything the workspace screen asks of the backend and everything it receives
(spec `specs/002-ui-workspace/spec.md`, "Backend Contract"). The screen depends on this folder
and on nothing else about the backend. Any backend that follows it can serve the screen: the
stand-in of Feature 2, the real service of Feature 3.

This folder is the single source. Nothing in it is repeated by hand anywhere else: the
TypeScript types and the event validator of the screen, and the Pydantic models of the
backend, are generated from it (see [Generated code](#generated-code)).

| File | Holds |
|------|-------|
| [openapi.json](openapi.json) | The eight requests: addresses, parameters, status codes. OpenAPI 3.1 |
| [schemas/api.schema.json](schemas/api.schema.json) | Every request and response body. JSON Schema 2020-12 |
| [schemas/events.schema.json](schemas/events.schema.json) | Every event of a trace's stream, one definition per event type. JSON Schema 2020-12 |
| [examples/](examples/) | Recorded event sequences, one event per line, each valid against the event schema. The screen's tests replay them |
| `examples/grid-cases.json` | Hand-calculated cases of the grid rule, shared by the tests of both sides. Added with the first implementation task |

## Requests

All addresses start with `/api/v1`. Bodies are JSON unless stated.

| # | Request | Sends | Receives |
|---|---------|-------|----------|
| 1 | `GET /settings` | Nothing | `Settings`. Each model has an `id`, a `name` and, optionally, a `description` of a few words |
| 2 | `POST /maps?filename=<name>` | The image file's bytes as the body | `201` `MapDetails`, or a `Problem` |
| 3 | `GET /maps/{map_id}/grid-proposal` | Nothing | `GridProposal`: a source and columns, or "not available" with a reason |
| 4 | `PUT /maps/{map_id}/grid` | `GridConfirmation`: columns and consent to crop | `ConfirmedGrid`, or a `Problem` |
| 4 | `GET /maps/{map_id}/working-image` | Nothing | The cropped image a confirmed grid produced |
| 5 | `POST /traces` | `TraceStart`: map and model | `201` `TraceStarted`, or a `Problem` |
| 6 | `POST /traces/{trace_id}/cancel` | Nothing | `202` `CancelAccepted` |
| 7 | `GET /traces/{trace_id}/events` | Nothing | A server-sent event stream of `TraceEvent` |
| 8 | `GET /maps/{map_id}/export` | Nothing | The Universal VTT file, its name and its completeness in headers; or a `Problem` |

### Refusals

Every refusal and rejection has a `Problem` body: `kind`, `message`, and where they apply
`limit` (the name and configured value of the limit) and `nearest_columns`. The screen tells
refusals apart by `kind`, never by status code or by the text of `message`.

| Request | Kinds |
|---------|-------|
| Submit a map | `format_not_accepted`, `file_too_large`, `dimension_too_large` (each with `limit`), `not_an_image`, `trace_running` |
| Confirm a grid | `columns_out_of_range` (with `limit`), `cell_too_small`, `no_complete_row`, `crop_too_large` (with `nearest_columns`), `crop_consent_required`, `trace_running` |
| Start a trace | `grid_not_confirmed`, `model_unknown`, `provider_key_missing`, `trace_running`, `screen_too_old` |
| Stream | `stream_already_opened` |
| Export | `nothing_to_export`, `trace_running`, `export_unavailable` |
| Any | `map_not_found`, `trace_not_found`, `invalid_request`, `internal_error` |

The status code of each kind is in `openapi.json`. The two kinds of any request have these:

| Kind | Status | When |
|------|--------|------|
| `invalid_request` | `422` | The request cannot be read as `openapi.json` describes it: a missing parameter, a body of the wrong shape |
| `internal_error` | `500` | The backend failed while handling the request |

A backend may also answer `invalid_request` with `404` or `405` for an address or a method
this contract does not have.

"More than one file" and "not a file" are decided by the screen before anything is sent, so
they are not kinds of this contract.

## The event stream

- One stream per trace, opened once, as `text/event-stream`.
- Each event is one server-sent event. `event:` holds the event's `type`, `id:` holds its
  `seq`, and `data:` holds the whole event as one line of JSON.
- `seq` starts at 1 and rises by 1. A screen that sees any other number has lost events and
  treats the trace as failed with the reason "connection lost".
- A screen reads every event whatever its `event:` name. One whose type it does not know is
  recorded as ignored, and the trace continues.
- Comment lines (starting with `:`) may be sent at any time to keep the connection open. They
  carry nothing.
- The stream ends after exactly one ending event: `completed`, `failed`, `capped` or
  `cancelled`. Nothing follows it.
- The backend delivers every event from `seq` 1 on the stream. A trace whose stream has not
  been opened yet does no work that could be lost; starting another trace replaces it.

| `type` | Carries | Ends the trace |
|--------|---------|----------------|
| `phase_started` | `name`, `position`, `total` | No |
| `reasoning` | `text` | No |
| `tool_call` | `tool`, `request_summary`, `outcome` (`succeeded` or `failed`), `outcome_summary` | No |
| `wall_placed` | `id`, `a`, `b` | No |
| `portal_placed` | `id`, `a`, `b` | No |
| `light_placed` | `id`, `position` | No |
| `items_changed` | `items` (`{id, a, b}` or `{id, position}`), `by`, `reason` | No |
| `items_removed` | `ids`, `by`, `reason` | No |
| `wall_opened` | `wall_id`, `pieces` (none, one or two), `portal`, `by`, `reason` | No |
| `items_accepted` | `ids` | No |
| `completed` | `counts`, `elapsed_seconds`, `cost`, `model` | Yes |
| `failed` | `reason_kind`, `reason`, `counts`; `elapsed_seconds` and `cost` or null | Yes |
| `capped` | `reason`, `counts`, `elapsed_seconds`, `cost` | Yes |
| `cancelled` | `counts`; `elapsed_seconds` and `cost` or null | Yes |

Every event also carries `type`, `trace_id` and `seq`. `wall_placed`, `portal_placed` and
`light_placed` also carry an optional `state`, `provisional` or `accepted`; absent, it is
`accepted`. The four events from `items_changed` on arrive with 1.1.0; each is specified with
its effect on the map and its feed line in CR-011 to CR-016 below and in the contract
additions of Feature 004 (`specs/004-orchestrated-trace/contracts/workspace-1.1.0.md`).

## Rules

The numbers are those of the specification.

- **CR-001**: Geometry coordinates are in grid cells of the confirmed grid, measured from the
  top-left corner of the working image, and may be fractional. Pixels appear only in the map's
  details and the grid.
- **CR-002**: The grid rule below is part of the contract. The screen uses it for its overlay
  and crop text while the user types. The backend applies it when a grid is confirmed, and
  its answer is final.
- **CR-003**: A trace ends with exactly one ending event.
- **CR-004**: Submitting a map discards the previous map with its grid, trace and export.
  Confirming a grid discards the trace and export of that map. Starting a trace discards the
  previous trace and its export.
- **CR-005**: An export after a cancelled, failed or capped trace contains what was placed
  before the trace ended and is marked `partial`.
- **CR-006**: Cost is an amount with a currency. The contract does not say how it is
  calculated.
- **CR-007**: Versioning, below.
- **CR-008**: The contract never carries an API key, in either direction.
- **CR-009**: Every exported file is a valid Universal VTT file. A backend that cannot produce
  one refuses with `export_unavailable`. Only a backend that reports `simulated: true` may give
  a file that does not contain the geometry on the map.
- **CR-010**: When the screen stops reading a trace's stream, because the connection is lost
  or the page is reloaded or closed, the backend stops that trace as it would on a cancel. A
  trace cannot be rejoined: a second request for its stream is refused with
  `stream_already_opened`.
- **CR-011**: An item is `provisional` or `accepted`. It changes or leaves the map only by
  `items_changed`, `items_removed`, `wall_opened` and `items_accepted`. An item named by one of
  them is one the stream placed earlier and has not removed; a backend never names another.
- **CR-012**: `counts` of an ending event are the items on the map when it is sent, both
  states together. A screen's own counts while the trace runs are the items it holds.
- **CR-013**: The export contains exactly the items on the map when the trace ended, both
  states together (this extends CR-005).
- **CR-014**: A backend that may send `items_changed`, `items_removed` or `wall_opened` in a
  trace refuses to start that trace without `changeable_geometry: true`, with
  `screen_too_old` (409), before doing any work.
- **CR-015**: A screen that receives one of the four events naming an item it does not hold
  treats the stream as it treats a gap in `seq`: the trace failed, reason "connection lost".
  An item the screen itself declined to draw (outside the grid) is not such a case.
- **CR-016**: An export may be marked `partial` after a `completed` trace, when the backend
  knows part of the map was not finished. The screen shows the mark as it does after any
  other ending. (1.0.0 said only when it must be partial, not that it is complete otherwise.)

### The grid rule

Given the original image's width `W` and height `H` in pixels and a number of columns `c`,
the steps are applied in this order, and the first refusal that applies is the one given:

1. `c` must be a whole number from 1 to `max_columns`. Otherwise: `columns_out_of_range`.
2. `cell = floor(W / c)`. If `cell < 1`: `cell_too_small`.
3. `rows = floor(H / cell)`. If `rows < 1`: `no_complete_row`.
4. `crop_right = W - c * cell` and `crop_bottom = H - rows * cell`.
5. If `crop_right >= cell` or `crop_bottom >= cell`: `crop_too_large`, with
   `nearest_columns`, the usable number of columns from 1 to `max_columns` nearest to `c`;
   of two equally near, the smaller; left out when none is usable. (By step 3 the bottom
   crop is always below one cell, so in practice only the right crop refuses.)
6. If either crop is above zero, the grid can be confirmed only with `crop_consent: true`.
   Otherwise: `crop_consent_required`.
7. The working image is the original with `crop_right` pixels removed from the right and
   `crop_bottom` from the bottom. It is always calculated from the original, never from an
   earlier working image.

Worked examples: 2800 by 2100 with 40 columns gives a cell of 70, 30 rows and no crop.
2000 by 1500 with 30 columns gives a cell of 66, 22 rows, and a crop of 20 on the right and
48 at the bottom. 1000 by 800 with 60 columns gives a cell of 16 and a right crop of 40, which
is refused; the nearest usable number of columns is 58.

## Versioning

- The version is `info.version` of `openapi.json`, and the backend reports it as
  `contract_version` in `Settings`.
- A change an existing screen cannot work with raises the major version, and the folder name
  (`v1`) with it. An addition a screen can ignore raises the minor version: a new optional
  field, a new `kind`, a new request. A correction to wording raises the patch version.
- A screen built against `1.m` works with a backend reporting `1.n` where `n >= m`, and
  refuses any other version, saying so.
- A screen of `1.0` accepts a backend of `1.1`, by the rule above, but cannot show a trace in
  which items change or leave the map: it would keep drawing them. From `1.1.0` the check has
  a second half. The start of a trace states `changeable_geometry`, and a backend that needs
  it refuses a start without it (CR-014). A backend that only places items, as every backend
  of `1.0` did, needs no such statement and serves a `1.0` screen as before.
- A new event `type` is treated by an existing screen as an event it cannot understand: it
  is not drawn, the feed records that an item was ignored, and the trace continues.
- The contract files, the version, the generated code and the contract tests change together
  in one change (constitution, Development Workflow).

## Generated code

| Side | Generated | By | Drift is caught by |
|------|-----------|----|--------------------|
| Screen | TypeScript types for bodies and events; a validator for events; the version constant | `npm run contract` in `frontend/` | A test that generates again and compares |
| Backend | Pydantic models for bodies and events | `uv run standin contract` in `standin/` | A test that generates again and compares |

Generated files are committed and never edited by hand.

## Contract tests

- **Backend**: every response of every request, and every event of every stream, validates
  against the schemas; the requests the service answers are exactly those of `openapi.json`;
  the rules above are tested one by one. The tests address the backend only through HTTP, so
  the same tests run against any backend that follows the contract.
- **Screen**: tested against the sequences in `examples/`, which a test checks against the
  event schema, so the screen is never tested against something a backend could not send.
