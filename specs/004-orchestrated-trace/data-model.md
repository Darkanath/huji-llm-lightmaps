# Data Model: Orchestrated Trace

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md) | **Date**: 2026-12-13

What this feature adds to the data of Feature 3
([its data model](../003-single-pass-trace/data-model.md)), which holds unless changed here.

## 1. Settings

Added to `config/lightmaps.toml`. As before, every setting is required, none has a default
in code, and an unknown, malformed or inconsistent one stops the service naming it. Values
are the spec's suggested defaults, placeholders until the first real traces.

### `[tracer]`, changed or added

| Setting | Value | Meaning |
|---------|-------|---------|
| `agent` | `"team"` | Who traces: `"team"` or `"single"` (spec FR-002) |
| `max_feed_lines` | `2000` | Was 500 (spec FR-046) |

`budget_cap`, `step_limit`, `max_trace_seconds` and `[[tracer.phases]]` stay and govern the
single agent only. Every other setting of `[tracer]` governs both.

### `[tracer.team]`

| Setting | Value | Meaning |
|---------|-------|---------|
| `steps_per_conversation` | `20` | The most model calls of one role on one tile in one round |
| `final_check_steps` | `20` | The most model calls of the final check |
| `review_rounds` | `2` | Rounds of review per tile; the last cannot send back |
| `hand_over_candidates` | `true` | Whether the walls role is handed candidate lines (spec FR-037) |
| `max_candidates_handed_over` | `60` | Passed to `detect_segments`; within the toolbox's own bound |
| `opening_tolerance_cells` | `0.25` | How far a named end of an opening may lie from the wall |
| `max_brief_chars` | `3000` | The brief's five texts together; longer is unusable output |
| `close_look_px_per_cell` | `100` | A cell counts as seen closely by a conversation when a picture it was given, hand-over included, showed the cell at this many pixels per cell or more (spec FR-019a) |
| `near_miss_cells` | `0.15` | A wall's end within this distance of another wall, without touching it, is a near miss. Two walls or two portals, or a portal and a wall, that run within this distance of one another for more than this length are a double (spec FR-019a) |
| `max_reason_chars` | `200` | A reason is shortened to this, visibly |
| `feed_share_brief` | `10` | Feed lines set aside for the brief |
| `feed_share_final_check` | `100` | Feed lines set aside for the final check |

### `[tracer.team.unsegmented]` and `[tracer.team.segmented]`

| Setting | Unsegmented | Segmented | Meaning |
|---------|-------------|-----------|---------|
| `budget_cap` | `"2.00"` | | The most the trace may cost, in `[tracer].currency` |
| `max_trace_seconds` | `900` | | The longest the trace may run |
| `budget_cap_fixed` | | `"1.00"` | The part of the cap that does not depend on the tiles |
| `budget_cap_per_tile` | | `"1.00"` | Added to the cap for each tile |
| `max_trace_seconds_fixed` | | `300` | The part of the time limit that does not depend on the tiles |
| `max_trace_seconds_per_tile` | | `360` | Added to the time limit for each tile |
| `tile_size_cells` | | `14` | A tile's side |
| `tile_overlap_cells` | | `3` | The least overlap between neighbours |

A trace of a map cut into `n` tiles, `n` above 1, may cost `budget_cap_fixed + n *
budget_cap_per_tile` and run for `max_trace_seconds_fixed + n * max_trace_seconds_per_tile`:
with these values 5.00 USD and 1,740 seconds for 4 tiles, 10.00 USD and 3,540 seconds for 9.
A map that fits one tile is held to the unsegmented pair, also with the switch on (research
R11). Changed on 2026-12-14 from one fixed pair (6.00 USD, 2,700 seconds) for every
segmented trace, whatever its number of tiles; the part per tile raised the same afternoon
from 0.60 USD and 180 seconds, after the provider traces of User Story 6.

### `[toolbox]`, read by the tracer

`max_input_image_px`, `max_output_image_px`, `largest_max_candidates` and `snap_tolerance`
are the toolbox's own settings. The tracer reads them from the shared file, where each is
stated, and has no default for any of them. `snap_tolerance` was optional in Feature 3
(its data-model.md, section 1), with the toolbox's default assumed when it was left out;
from 2026-12-14 it is required like the others.

### `[tracer.team.phases]`: texts shown as phases

| Setting | Value |
|---------|-------|
| `brief` | `"Reading the map"` |
| `tile` | `"Tile {tile} of {tiles}: {role}"` |
| `tile_alone` | `"{role}"` |
| `again` | `"{phase}, again"` |
| `final_check` | `"Checking the whole map"` |

### `[tracer.team.roles.<agent>]`, for `orchestrator`, `walls`, `portals`, `lights`, `reviewer`

| Setting | Example (`walls`) | Meaning |
|---------|-------------------|---------|
| `name` | `"Walls"` | Shown in phases and in `by` |
| `model` | `"user"` | `"user"` for the model the user picked, or the id of a configured model |
| `prompt` | `"team/walls.md"` | A file under `tracer/prompts/` |
| `tools` | `["crop_region", "detect_segments", "snap_points", "merge_segments", "join_endpoints", "overlay_geometry"]` | The toolbox actions offered |

The orchestrator has two prompts, `prompt_brief` and `prompt_final_check`, and two tool
lists, `tools_brief` (empty) and `tools_final_check`. One more prompt, `prompt_again`, is
shared by the three placing roles: what is appended after a send-back.

### Checks at start, added

- `agent` is one of the two values.
- `tile_size_cells` at least 1; `tile_overlap_cells` at least 0 and below `tile_size_cells`.
- `review_rounds >= 1`; every step limit at least 1.
- `feed_share_brief + feed_share_final_check < max_feed_lines`.
- every role's `model` is `"user"` or a configured model; every `prompt` file exists; every
  entry of `tools` is one of the six tools of [contracts/team-actions.md](contracts/team-actions.md).
- every text of `[tracer.team.phases]` holds exactly the placeholders listed above.
- `max_candidates_handed_over` is within the toolbox's `max_candidates` bound.

### Fixed on purpose, added to `fixed.py`

| Value | Why fixed |
|-------|-----------|
| The order of the roles: walls, portals, light sources, reviewer | It is the design of the team, not a tuning |
| The order of the tiles | Spec FR-009 states it |
| `c` + digits as the reserved identifier of a candidate | Part of the actions' contract |
| The names of a wall's pieces, `<wall>.1` and `<wall>.2` | The same |
| The largest enlargement, 8 | The toolbox's own bound on `scale` |

## 2. Tiles

A tile is derived from the confirmed grid and the settings, never stored by the user.

| Field | Type | Notes |
|-------|------|-------|
| `number` | int, from 1 | Its place in the order: row by row from the top, left to right |
| `x`, `y`, `width`, `height` | whole cells | The rectangle in cells of the whole map |
| `scale` | number, 1 to 8 | Research R8 |
| `outcome` | `pending`, `accepted`, `failed` | Set once, when its review ends or a conversation fails |
| `failed_by` | list of `{role, round, cause}` | Empty unless failed |
| `rounds` | int | Rounds of review that started |

The rule that cuts them is research R11. An unsegmented trace has one tile, the whole map.

**States**:

```text
pending ──(reviewer accepts, no conversation failed)──→ accepted
pending ──(any conversation failed)───────────────────→ failed
```

A failed tile whose reviewer still accepted has accepted items; a failed tile whose
reviewer failed has provisional items, until the final check ends.

## 3. Items on the map

Held by `MapItems` for a trace of the team (research R7).

| Field | Type | Notes |
|-------|------|-------|
| `id` | text | Unique in the trace; never reused, also after a removal |
| `kind` | wall, portal, light source | Never changes |
| `a`, `b` or `position` | points in cells of the whole map | Exactly as the model gave them, or as the cut computed them |
| `state` | `provisional`, `accepted` | |
| `tile` | tile number, or none | The tile whose role placed it; none when placed by the final check. The pieces of an opened wall keep the wall's |
| `placed_by` | agent name | |
| `history` | list | One entry per event below, with step, agent, tile, round and reason |

**States of an item**:

```text
            place
              │
              ▼
        ┌─ provisional ─┬─ change ─→ provisional
        │               ├─ remove ─→ (gone)
        │               ├─ open (a wall) ─→ (gone; pieces provisional, portal provisional)
        │               └─ accept_tile / end_check ─→ accepted
        │
        └─ accepted ────┬─ change, remove, open: final check only
                        └─ (nothing else)
```

**The five operations**, the only code that changes the store. Each is called after the
checks and the permission of [contracts/team-actions.md](contracts/team-actions.md), changes
the store whole or not at all, appends one history entry per item and emits one event:

| Operation | Event |
|-----------|-------|
| `place(batch)` | One `wall_placed`, `portal_placed` or `light_placed` per item, `state: provisional` |
| `change(batch, reason)` | One `items_changed` |
| `remove(ids, reason)` | One `items_removed` |
| `open_wall(wall, cut, portal_id, reason)` | One `wall_opened` |
| `accept(ids)` | One `items_accepted`; none when `ids` is empty |

The most items on the map (`max_committed_items`, 2,000) is checked by `place` and
`open_wall` against the items on the map, not against all ever placed.

## 4. The team graph's state

Typed and explicit (Principle IV). Everything that is not routing lives in the trace's run,
as in Feature 3.

| Field | Type | Meaning |
|-------|------|---------|
| `tile_index` | int | The current tile, from 0; -1 during the brief |
| `round` | int, from 1 | The round of review of the current tile |
| `to_work` | list of roles | The roles still to work in this round, in order |
| `fixes` | map role → text | What the reviewer sent back; empty in round 1 |
| `brief` | the five texts, or none | Set by the `brief` node, read by every later node |
| `final_check_done` | bool | The orchestrator ended its check |

```text
START → brief → next_tile ─┬→ role ⟲ ──→ review ─┬→ next_tile        (accepted, or failed)
                           │                     └→ role             (sent back: round + 1)
                           └→ final_check → END                       (no tile left)
```

- `role` runs the conversation of the first role of `to_work` and removes it; it routes to
  itself while roles remain, then to `review`.
- A conversation that fails marks the tile failed and the graph goes on to the next node
  all the same (spec FR-052).
- A node that finds the trace must end calls the run's `halt`, as in Feature 3.

## 5. A conversation's state

The single agent's state without its phases:

| Field | Type | Meaning |
|-------|------|---------|
| `step_count` | int | Model calls so far, corrections included |
| `corrections_used` | int | In a row |
| `conversation` | append-only list | Starts with the hand-over |
| `pending` | the last answer, or none | |
| `ended` | none, or how | `done`, `brief_written`, `accepted`, `sent_back`, `check_ended` |
| `told_skipped` | bool | The first ending was answered with what the conversation skipped (spec FR-019, FR-019a); the next ending is accepted |

Beside the routing state, and kept by the team for the length of the conversation:

- **what it was shown closely**: the range of cells of each picture it was given, hand-over
  included, that showed its cells at `close_look_px_per_cell` or more. A cell is seen
  closely when such a picture shows its middle.
- **what its first ending was answered with**, when it was: the areas not seen closely, as
  rectangles of whole cells (at most `SKIPPED_LISTED` of them, those with the most items
  first, and how many more there were), the doubles, each with its kind, its two items and
  the stretch they share (the same limit), or the near misses, each with the wall, its end, the wall it
  nearly meets and the distance, and, on a map of several tiles, the unconnected ends of
  earlier tiles' walls and portals inside the tile, each with the wall or portal and its end (the same answer,
  the same limit on each list). The trace record takes it from here.

An area is the rectangle around cells that touch one another, sides or corners. Both
`SKIPPED_LISTED` (8) and `TOUCHING_CELLS` (a millionth of a cell: nearer than this is
touching) are fixed in `fixed.py`.

**Outcome**, returned to the team graph: one of the endings above, or `out_of_steps`, or
`unusable_output`. For a role or a reviewer the last two fail the tile; for the brief or the
final check they end the trace as failed (spec FR-053).

## 6. The feed budget

| Field | Meaning |
|-------|---------|
| `parts` | The brief, each tile, the final check, in order, each with an allowance |
| `current` | The part now running |
| `left` | Lines left to the current part; may go below zero through kept lines |
| `left_out` | Droppable lines not sent in the current part |
| `left_out_total` | The same, for the whole trace; in the record's summary |

Rules: research R12.

## 7. Who is acting

Every event, feed line, kept call and history entry of the team carries an *actor*:

| Field | Values |
|-------|--------|
| `agent` | `orchestrator`, `walls`, `portals`, `lights`, `reviewer` |
| `part` | `brief`, `tile`, `final_check` |
| `tile` | tile number, or none |
| `round` | int, or none |

Shown to the user as text composed by the backend: the role's configured `name`, then
", tile N" when the map has more than one tile. This text is the `by` of the contract's
events and the prefix of a note and of a tool call's request summary.

## 8. The screen's trace state, changed

| Field | Was | Becomes |
|-------|-----|---------|
| An item | `{id, a, b}` or `{id, position}` | The same with `state` |
| `walls`, `portals`, `lights` | Append-only lists, drawn by position in the list | Lists whose items can be replaced or taken out, drawn by identifier |
| `feed` entry kinds | `reasoning`, `tool_call`, `item_ignored` | The same and `change`: `{seq, what, by, reason, count}`, with `what` one of `changed`, `removed`, `opened` |
| (new) `ignoredIds` | | Identifiers the screen declined to draw, so that a later event naming one is passed over |

Counts while a trace runs are the lengths of the three lists, as today.

**Preferences** gain `segmentMap`: true, false, or none (then off). It is written when the
switch is used and read with the others.

## 9. The stand-in's scenarios, changed

A scenario file's `trace.events` may also hold:

| Scripted event | Fields |
|----------------|--------|
| a placed item | as today, with an optional `state` |
| `items_changed` | `items` (each `id` with `a` and `b`, or `position`, as `Position`s), `by`, `reason` |
| `items_removed` | `ids`, `by`, `reason` |
| `wall_opened` | `wall_id`, `pieces`, `portal`, `by`, `reason` |
| `items_accepted` | `ids` |

A file is refused at start, as today for its other faults, when one of these names an item
that is not on the scripted map at that point, or reuses an identifier. The player's counts
for the ending are the items on the scripted map then. A scenario that holds any of the
first three requires `changeable_geometry` at the start of a trace.

The seventh scenario, `changes`, is one file: about 20 items placed as provisional in three
phases, two changes, two removals, one opened wall, two acceptances, `completed`.

## 10. The trace record, version 1.1.0

Additions only; a reader of 1.0.0 still reads every line it knows.

| Line | Added |
|------|-------|
| `trace` | `agent` (`team` or `single`); `segment_requested`; `tiles` (each with number and rectangle); `roles` (each agent's model and provider); `candidates_handed_over`; the settings of `[tracer.team]` |
| `brief` (new) | The five texts |
| `conversation` (new) | Its actor, its steps, its outcome, its start and end. `pushed_back`, when its first ending was answered with what it skipped: `not_seen_closely` (the areas listed and how many more) or `near_misses` (each with wall, end, the wall nearby and the distance) and `unconnected` (the ends of earlier tiles' walls, and the free ends of earlier tiles' portals, inside the tile with nothing connected: each with `wall` or `portal` and its end, and how many more), and `doubles` (each with `kind`: `walls`, `portals`, `portal_on_wall` or `portals_end_to_end` (the two ends that touch, length 0); `first` and `second`, the two items, for `portal_on_wall` the portal and the wall; `a` and `b`, the ends of the stretch they share; `length`; and how many more) |
| `model_call`, `toolbox_call` | The actor. On `toolbox_call`: `handed_over` (true for the backend's own hand-over calls) |
| `item` (new) | One per history entry: `what` (`placed`, `changed`, `removed`, `opened`, `accepted`), the item or items, the actor, the reason |
| `tile` (new) | Number, outcome, rounds, `failed_by` |
| `summary` | `toolbox_calls`: a count per agent, per tile and per tool, handed-over calls apart; `failed_tiles`; `feed_lines_left_out`; `export_partial_because` |

`partial` is true whenever an export of the trace is partial (section 11). After a trace
that did not complete, `export_partial_because` is its ending, as `partial_because` is. After
a completed trace in which a tile failed it is `failed_tile`, `failed_tiles` names the tiles,
and `partial_because`, which is the ending's, is left out (decided in T045).

`commit` lines are written for the single agent only. The record still holds no key, no
image data, no provider's text and no conversation.

## 11. Export completeness

| Trace | The export is marked |
|-------|----------------------|
| Completed, no tile failed | `complete` |
| Completed, a tile failed | `partial` |
| Any other ending, with items on the map | `partial` |
| Nothing on the map | refused, `nothing_to_export` |
