# Workspace contract 1.1.0: the additions

What changes in `contracts/workspace/v1/` with this feature. That folder stays the single
source: this document says what is to be written there, and is not a second copy to keep.
The JSON Schemas, `openapi.json`, the README, the generated code of all three sides and the
contract tests change together in one change (constitution, Development Workflow).

Nothing of 1.0.0 is removed or changes meaning. Every addition is an optional field, a new
refusal kind or a new event type.

## Settings

| Field | Type | Meaning | When absent |
|-------|------|---------|-------------|
| `offers_segmentation` | boolean | The backend can cut a map into tiles. The screen shows the "Segment the map" switch only when true | false |

## Start a trace

`TraceStart` gains two optional fields:

| Field | Type | Meaning | When absent |
|-------|------|---------|-------------|
| `segment` | boolean | The user's choice of the switch. A backend that does not offer segmentation ignores it | false |
| `changeable_geometry` | boolean | The screen states that it applies `items_changed`, `items_removed`, `wall_opened` and `items_accepted` | false |

New refusal kind of a start, status `409`:

| Kind | When | Message |
|------|------|---------|
| `screen_too_old` | The backend may change or remove items in this trace and the start does not carry `changeable_geometry: true` | Plain language: this screen is older than the service and cannot show its traces; reload the page |

A screen of 1.1 always sends `changeable_geometry: true`. A screen of 1.0 never does, knows
no such kind, and shows the message, as `Problem.message` is the fallback for an unknown
kind.

## Placed events

`wall_placed`, `portal_placed` and `light_placed` gain one optional field:

| Field | Values | When absent |
|-------|--------|-------------|
| `state` | `provisional`, `accepted` | `accepted` |

## New events

Each carries `type`, `trace_id` and `seq` like every event. None ends a trace.

| `type` | Carries | Effect on the map | Feed line |
|--------|---------|-------------------|-----------|
| `items_changed` | `items`: one or more of `{id, a, b}` (a wall or portal) or `{id, position}` (a light source); `by`; `reason` | Each named item is redrawn at the given position. Kind, identifier and state are unchanged | One, with `by` and `reason` |
| `items_removed` | `ids`: one or more; `by`; `reason` | Each named item leaves the map | One |
| `wall_opened` | `wall_id`; `pieces`: none, one or two of `{id, a, b, state}`; `portal`: `{id, a, b, state}`; `by`; `reason` | The wall leaves the map; the pieces arrive as walls and the portal as a portal, all in the same step | One |
| `items_accepted` | `ids`: one or more | Each named item becomes `accepted` | None |

- `by` is text written by the backend and shown as received, for example "Reviewer, tile
  2". The screen holds no role names, as it holds no phase names.
- `reason` is the deciding model's own short sentence, shortened by the backend to the
  configured length.
- Coordinates follow CR-001.

## New rules

- **CR-011**: An item is `provisional` or `accepted`. It changes or leaves the map only by
  the four events above. An item named by one of them is one the stream placed earlier and
  has not removed; a backend never names another.
- **CR-012**: `counts` of an ending event are the items on the map when it is sent, both
  states together. A screen's own counts while the trace runs are the items it holds.
- **CR-013**: The export contains exactly the items on the map when the trace ended, both
  states together (this extends CR-005).
- **CR-014**: A backend that may send `items_changed`, `items_removed` or `wall_opened` in a
  trace refuses to start that trace without `changeable_geometry: true`, with
  `screen_too_old`, before doing any work.
- **CR-015**: A screen that receives one of the four events naming an item it does not hold
  treats the stream as it treats a gap in `seq`: the trace failed, reason "connection lost".
  An item the screen itself declined to draw (outside the grid) is not such a case.
- **CR-016**: An export may be marked `partial` after a `completed` trace, when the backend
  knows part of the map was not finished. The screen shows the mark as it does after any
  other ending. (1.0.0 said only when it must be partial, not that it is complete otherwise.)

## Versioning text, added to the README

The rule itself does not change. The README gains this paragraph:

> A screen of `1.0` accepts a backend of `1.1`, by the rule above, but cannot show a trace in
> which items change or leave the map: it would keep drawing them. From `1.1.0` the check has
> a second half. The start of a trace states `changeable_geometry`, and a backend that needs
> it refuses a start without it (CR-014). A backend that only places items, as every backend
> of `1.0` did, needs no such statement and serves a `1.0` screen as before.

## Examples

`examples/changes.jsonl`: one recorded sequence in which items are placed as provisional,
changed, removed, a wall is opened and items are accepted, ending as `completed`. The
screen's tests replay it; a test checks every line against the event schema.

## Who implements what

| | Stand-in | Tracer, team | Tracer, single agent |
|---|---|---|---|
| Reports `contract_version` | 1.1.0 | 1.1.0 | 1.1.0 |
| `offers_segmentation` | true | true | false |
| `segment` | accepted, changes nothing | cuts the map | ignored |
| Requires `changeable_geometry` | only in the `changes` scenario | always | never |
| Sends `state` on placed events | only in `changes` | always | never |
| Sends the four new events | only in `changes` | yes | never |

## Contract tests

The shared suite (`standin/tests/contract/`, run against both backends) sends
`changeable_geometry: true` in every start. It gains:

- every event of every stream validates against the 1.1.0 schema;
- replaying a stream's events gives, at its ending, the ending's `counts` (CR-012) and the
  items the backend exports, where the backend is not simulated (CR-013);
- every identifier named by one of the four events was placed and not removed (CR-011);
- a backend that sent any of `items_changed`, `items_removed`, `wall_opened` in a trace
  refuses the same start without `changeable_geometry` (CR-014).
