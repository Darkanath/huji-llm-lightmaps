# The actions offered to the model

What the model may ask for in a step. The list and every shape are fixed for a whole trace
and are the same in every phase. Each action is a tool definition given to the provider
through the adapter; the shapes are Pydantic models in `tracer/src/tracer/agent/actions.py`,
and an answer is acted on only if every request fits its shape (FR-025).

## Rules for every action

- **Units**: every position, length and region is in grid cells of the confirmed grid, from
  the top-left corner of the working image, x to the right and y down. A position may be
  fractional. The model gives no pixels: `convert_points` is the one action that takes a
  unit (`from_unit`, `px` or `grid`), so that it can turn a position read in pixels into cells.
- **`note`**: required on every action, so that every action has the same shape. One short
  sentence saying what the model is doing. The step's note line in the feed is the first note
  among its toolbox actions and commits. The note of `end_phase` or `finish` is never shown:
  a step with only those shows no note line.
- **Identifiers**: a wall, portal or light source has an identifier the model chooses: 1 to
  64 letters, digits, `_`, `.`, `:` or `-`.
- **What the model cannot say**: the grid, the image, a stored file's identifier, a light
  source's range, a portal's state, and whether to export from an unconfirmed grid. The
  backend supplies each (FR-024, FR-056).
- **Words**: "portal" everywhere. The toolbox's "door" is translated in `agent/terms.py`.
- **Results**: text, and for the three image actions the image itself. A failed action's
  result says what was wrong and what is accepted.

## Reading coordinates off a picture

Every picture the model is shown lets it read cell coordinates without counting.

**The first view**, given once at the start of the trace, is the whole working image
reduced to the configured size and drawn by the backend with:

- the confirmed grid, one line on every boundary between cells;
- column numbers along the top and bottom edges and row numbers along the left and right
  edges, in a margin outside the map, so nothing of the map is covered;
- numbering from 0 at the top-left corner: the line numbered 3 is x = 3. A number is a
  coordinate, as used in every action, not the name of a cell;
- when a cell is drawn narrower than a number, a number on every 2nd, 5th or 10th line
  only, those lines darker than the rest.

Its text states the map's size: "The map is C columns by R rows. Lines are numbered from 0
at the top-left corner." For a map whose cells are drawn too small to tell apart, it adds
that this view is for orientation and positions should be read from closer views.

**A picture returned by `crop_region`, `overlay_grid` or `overlay_geometry`** comes with
the range of cells it covers, taken from the region the tool reports:

    This picture shows columns 12.00 to 20.00 and rows 4.00 to 10.00 (8.00 by 6.00 cells).
    Its left edge is x = 12.00, its right edge x = 20.00, its top edge y = 4.00, its bottom
    edge y = 10.00.

The range is the reported region divided by the cell size, to two decimal places. It is
the region the tool actually drew, which may differ from the one asked for when the tool
limited it to the map. The toolbox's pictures carry no numbers of their own.

## Toolbox actions

Each is one call to the toolbox's tool of the same name, which is the name the feed shows.

| Action | The model gives | It gets back |
|--------|-----------------|--------------|
| `crop_region` | `region` (x, y, width, height), `scale` (optional) | The enlarged part of the map, as an image, and the range of cells it shows |
| `overlay_grid` | `region` (optional), `scale` (optional) | The map with the confirmed grid drawn over it, as an image, and the range of cells it shows |
| `overlay_geometry` | `walls`, `portals`, `lights` (each optional), `include_committed` (true or false), `region` and `scale` (optional) | The map with those items drawn and labelled, as an image, and the range of cells it shows; with `include_committed`, the committed items are drawn too |
| `convert_points` | `points`, `from_unit` | The points in the other unit. Offered for reading a position off a closer view |
| `snap_points` | `points`, `targets` and `tolerance` (optional) | Each point's snapped position, what it snapped to and how far it moved |
| `detect_segments` | `region` (optional), `min_length`, `max_candidates` (optional) | Candidate line segments and chains, strongest first. Hints only: never walls or portals until the model commits them |
| `merge_segments` | `walls`, `portals`, tolerances (optional) | The merged items and which inputs each came from |
| `join_endpoints` | `walls`, `portals`, `tolerance` (optional) | The adjusted items, which moved and which were removed |

Not offered: `propose_grids`, `clip_geometry`, `translate_geometry`, `combine_areas`,
`assemble_uvtt`, `validate_uvtt` (FR-023).

What the backend adds to every call: the working image's identifier where the tool takes an
image; the confirmed grid, `{cell_size_px, origin_px: (0, 0), source: "given", confirmed:
true}`, where it takes a grid; the region converted from cells to pixels; a range for each
light source in a preview. Bounds on values (the largest scale, the largest tolerance, the
most candidates) are the toolbox's own, from the shared configuration, and a value outside
them comes back as the toolbox's error.

## The backend's own actions

| Action | The model gives | Result |
|--------|-----------------|--------|
| `commit_walls` | `walls`: a list of `{id, a, b}` | Accepted: how many were committed and the totals so far. Refused: which item and why; nothing was committed |
| `commit_portals` | `portals`: a list of `{id, a, b}` | The same |
| `commit_lights` | `lights`: a list of `{id, position}` | The same |
| `end_phase` | nothing but the note | The next phase's prompt. In the last phase: refused, with the hint to use `finish` |
| `finish` | nothing but the note | In the last phase: the trace ends as completed, and actions after it in the same step are not carried out. In an earlier phase, also beside the `end_phase` that leads to the last: refused, with the hint to end the current phase with `end_phase` first; the other actions of the step are carried out |

A commit is accepted or refused whole. It is refused when an identifier is malformed,
repeated or already used in this trace; when a point lies outside the map; or when a wall's
or portal's two ends are the same point. A commit of walls or portals is refused as well
unless each of its items was drawn over the map as a draft with `overlay_geometry`, since
the last commit and in an earlier answer, so that the model has seen it drawn (data-model.md
section 5). An accepted item is sent to the screen at once and
can never be changed or withdrawn, so all snapping, merging and joining come before it.

## Limits the model is told

Stated in the system prompt from the configuration, so the model can pace itself: the step
limit, the most actions in one step, the total time allowed, and that a commit is final.
