# The actions offered to each agent of the team

What a model of the team may ask for in a step. Internal to the tracer: it is written down
because the prompts, the hand-written turns of the tests and the tool contract all depend on
it. The single agent's actions are unchanged, in
[../../003-single-pass-trace/contracts/model-actions.md](../../003-single-pass-trace/contracts/model-actions.md);
its "Rules for every action" and "Reading coordinates off a picture" hold here too, with the
differences stated below.

Within one conversation the list of actions and the system prompt never change.

## What differs from the single agent

- **Pictures**: every picture a model is given, handed over or asked for, has the whole
  map's cell numbers in a margin along its edges (research R8). The sentence stating the
  range of cells stays.
- **Positions** are always in cells of the whole map, also on a tile.
- **Placed, not committed**: `place_*` in place of `commit_*`. A placed item is shown at
  once as provisional and can still be changed or removed by the rules below.
- **`reason`**: required on every action that changes, removes or opens. One short sentence;
  it is what the user reads in the feed.
- **No look-before-commit rule**, no `end_phase`, no `finish` (research R14).
- **Identifiers** are unique in the whole trace, across tiles. `c` followed by digits is
  reserved for candidate lines. The prompts suggest starting an identifier with the tile's
  number.

## Toolbox actions

The shapes are the single agent's. `overlay_geometry`'s `include_committed` is named
`include_placed` here and draws every item on the map inside the region.

| Action | Brief | Walls | Portals | Light sources | Reviewer | Final check |
|--------|:-----:|:-----:|:-------:|:-------------:|:--------:|:-----------:|
| `crop_region` | | yes | yes | yes | yes | yes |
| `overlay_geometry` | | yes | yes | yes | yes | yes |
| `detect_segments` | | yes | | | | yes |
| `snap_points` | | yes | | | | |
| `merge_segments` | | yes | | | | |
| `join_endpoints` | | yes | | | | yes |

A region asked for by a role on a tile may reach outside the tile, to look at what lies
beyond a seam; placing there is refused. The subsets are settings (data-model.md section 1);
this table is their shipped value.

Each tool is offered under the tracer's own description of it, as the single agent's are.
For `snap_points` the description says: only for an end that plainly lies on a grid line or
in the middle of a cell; never for a diagonal, curved or otherwise off-grid wall (OQ-5).

## The backend's own actions

| Action | The model gives | Offered to | Result |
|--------|-----------------|------------|--------|
| `write_brief` | `style`, `walls`, `portals`, `lights`, `leave_out`: five short texts | Brief | The brief is kept and the conversation ends |
| `place_walls` | `walls`: a list of `{id, a, b}` | Walls, final check | Placed whole, or refused whole with the item and the cause |
| `place_portals` | `portals`: a list of `{id, a, b}` | Portals, final check | The same |
| `place_lights` | `lights`: a list of `{id, position}` | Light sources, final check | The same |
| `change_items` | `items`: a list of `{id, a, b}` or `{id, position}`; `reason` | Walls, portals, light sources (own items), reviewer, final check | Changed whole, or refused whole |
| `remove_items` | `ids`; `reason` | The same | Removed whole, or refused whole |
| `open_wall` | `wall_id`, `a`, `b` (the two ends of the opening), `portal_id`, `reason` | Portals, reviewer, final check | The wall is cut and the portal placed; the result names the pieces and gives every new end. Or refused, nothing changed |
| `done` | nothing but the note | Walls, portals, light sources | The role's turn on the tile ends |
| `accept_tile` | nothing but the note | Reviewer | Every provisional item of the tile becomes accepted; the review ends |
| `send_back` | `fixes`: a list of `{role, what}`, at least one | Reviewer | The named roles work again, then the reviewer. Refused in the last round |
| `end_check` | nothing but the note | Final check | Every item on the map becomes accepted; the trace ends as completed |

### Who may touch what

`change_items`, `remove_items` and `open_wall` are refused, with the item and the cause,
unless the table of spec FR-026 allows them:

| Agent | Allowed on |
|-------|------------|
| Walls, portals, light sources | Provisional items it placed itself on this tile, in this or an earlier round |
| Portals, `open_wall` only | Any provisional wall of this tile |
| Reviewer | Any provisional item of this tile |
| Final check | Any item on the map |

"Of this tile" means placed by a role working on this tile. An item of an earlier tile that
lies in the overlap is not of this tile.

### Checks

A placement or change is refused whole when an identifier is malformed, repeated, reserved
or in use by another item; when a point lies outside the working image; when a wall's or
portal's two ends are the same point; or, for a role on a tile, when a point lies outside
the tile. An opening is refused as research R10 says. The backend repairs nothing.

### `done`, for the walls role

The first `done` of the walls role on a tile is answered with the ends of earlier tiles'
walls that lie inside this tile and have nothing connected (no end of a wall or portal at
that point, and no wall passing through it), when there are any, and the turn goes on. The
second `done` ends the turn whatever the role did about them (spec FR-019). With no such
end, the first `done` ends the turn.

### The reviewer's rounds

In a round that is not the last, the reviewer ends with `accept_tile` or `send_back`. In the
last round `send_back` is refused with the hint to remove what is wrong and accept the
tile. A reviewer that reaches its step limit has ended neither way: the tile fails and its
items stay provisional.

## What each conversation is handed at its start

Prepared by the backend through the toolbox before the first model call (spec FR-038). Each
picture is numbered. Each list gives identifiers and positions in cells.

| Agent | Pictures | Text |
|-------|----------|------|
| Brief | The whole map, as the single agent's first view | The map's size |
| Walls | The tile, enlarged, with the grid. With candidates on: the tile with the candidate lines and the walls already on the map inside it, drawn and labelled | The brief. The tile's range of cells. The candidates with their ends and chains, and whether the list was cut short. The walls already placed inside the tile |
| Portals | The tile with every wall inside it drawn and labelled | The brief. The tile's range. The walls, with which of them are this tile's own. Portals already placed inside the tile |
| Light sources | The tile, enlarged, with the grid | The brief. The tile's range. Light sources already placed inside the tile |
| Reviewer | The tile with every item inside it drawn and labelled | The brief. The tile's range. Every item inside the tile, with its kind, its state and whether it is this tile's. In a later round: what was sent back |
| A role after a send-back | The tile as it now is, with every item drawn and labelled | What the walls, portals or light-sources role is handed, and what the reviewer asked it to fix |
| Final check | The whole map with every item drawn and labelled | The brief. Every item with its kind and state. The tiles that failed, with their ranges |

## Limits the model is told

In each system prompt, from the configuration: the steps of this conversation, the most
actions in one step, and that the trace as a whole has a time limit and a budget.
