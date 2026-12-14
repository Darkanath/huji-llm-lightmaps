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

### An ending that skipped something

The first ending of a conversation is answered, once, with what the conversation skipped,
when it skipped anything, and the turn goes on. The next ending ends the turn whatever the
agent did in between (spec FR-019, FR-019a). With nothing skipped, the first ending ends
the turn. The answer is a result of the ending action and is not marked as failed. An
ending at the conversation's last step is not answered this way: it ends the turn.

| Ending | Answered with |
|--------|---------------|
| `done`, walls role | The ends of its own walls on this tile that lie within `near_miss_cells` of another wall without touching it: the wall, the end, the wall it nearly meets, the distance; and that `join_endpoints` closes them. An end that touches any wall or portal is connected and is not listed. On a segmented map, also the ends of earlier tiles' walls that lie inside this tile and have nothing connected (no end of a wall or portal at that point, and no wall passing through it), and the free ends of earlier tiles' portals inside this tile (no end of a wall or of another portal at that point, and no wall passing through it), each named as a portal's |
| `done`, portals role | The areas of the tile that hold or touch an item on the map and that the conversation was not shown closely |
| `accept_tile` | The same; and the doubles among the items inside the tile |
| `end_check` | The areas, for the whole map, when the map is one tile only: on a map of several tiles every tile had its reviewer, and the final check is not answered for closeness. The doubles of the whole map. The near misses of the whole map: the ends of any wall, as for the walls role |
| `done`, light-sources role; `write_brief`; `send_back` | Never |

An ending that skipped several things is answered with all of them in the one answer.

"Shown closely": a picture the conversation was given, handed over or asked for, showed
the cell's middle at `close_look_px_per_cell` pixels per cell or more, measured on the
picture as the model receives it. Areas are given as ranges of columns and rows, at most
eight, with the number of areas not listed.

The answer states the scale to ask for: the least enlargement, rounded up to one decimal
place, at which a cell of the map has `close_look_px_per_cell` pixels, at least 1 and at
most the largest enlargement. No area is larger, across or down, than one picture at that
scale can show closely: the cells that fit the largest picture a model is given
(`model_image_max_px`, less its margins) at `close_look_px_per_cell` each, and that fit
the toolbox's largest picture at that scale. A larger group of cells is cut into areas of
that size or less. The areas that hold or touch the most items come first, then from the
top, then from the left.

"Doubles": two walls, or two portals, that overlap along their length, and a portal that
lies along a wall, which is a wall that was not opened there. Measured, as the near misses
are, with `near_miss_cells`: one item runs along the other for more than that length, and
at both ends of that stretch the two lie within that distance of one another. Walls that
cross, meet at a corner or go on end to end are no doubles. Each is given with the kind,
both identifiers, and the stretch: its two ends and its length. At most eight, in the order
walls, portals, portals on walls, portals end to end, with the number not listed. The
backend removes nothing.

Two portals that touch end to end on one line are told with the doubles, as one door in two
pieces: an end of one lies within `near_miss_cells` of an end of the other, the far end of
each lies within `near_miss_cells` of the other's line, and they do not overlap. They are
given with both identifiers and the two ends that touch, with length 0.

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
| Portals | The tile with every wall inside it, and every portal already placed inside it, drawn and labelled | The brief. The tile's range. The walls, with which of them are this tile's own. Which edges of the tile are edges of the map, and that an opening reaching any other edge is left to the neighbouring tile (spec FR-020a). Portals already placed inside the tile, each of an earlier tile marked so, and that these are placed and are not to be placed again |
| Light sources | The tile, enlarged, with the grid. When light sources are already placed inside it: the tile with them drawn and labelled | The brief. The tile's range. Light sources already placed inside the tile, each of an earlier tile marked so, and that these are placed and are not to be placed again |
| Reviewer | The tile with every item inside it drawn and labelled | The brief. The tile's range. Every item inside the tile, with its kind, its state and whether it is this tile's. In a later round: what was sent back |
| A role after a send-back | The tile as it now is, with every item drawn and labelled | What the walls, portals or light-sources role is handed, and what the reviewer asked it to fix |
| Final check | The whole map with every item drawn and labelled | The brief. Every item with its kind and state. The tiles that failed, with their ranges |

## Limits the model is told

In each system prompt, from the configuration: the steps of this conversation, the most
actions in one step, and that the trace as a whole has a time limit and a budget. The
brief's prompt and the description of `write_brief` also state the most characters of a
brief (`max_brief_chars`).
