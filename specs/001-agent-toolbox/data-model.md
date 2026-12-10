# Data Model: Agent Toolbox

**Date**: 2026-12-09 | **Plan**: [plan.md](plan.md)

Field-level definitions are the Pydantic models in `toolbox/src/toolbox/models/` and the JSON
Schemas generated from them in `toolbox/contracts/schemas/`. This document gives the entities, the rules the
schemas cannot express, and how values move between tools. Nothing here has a lifecycle beyond
one call: tools hold no state (FR-010).

## Coordinate systems

| System | Unit | Used for | Marked by |
|--------|------|----------|-----------|
| Map pixels | pixels | Regions of an image, the grid's definition | `_px` suffix on every field |
| Map grid | cells | All geometry, tolerances, areas | `unit: "grid"` on every input and output that holds grid coordinates |
| Area grid | cells | Geometry relative to an area's top-left corner | Only between `translate_geometry` calls |

Origin top-left, x to the right, y down, for all three.

Three deliberate exceptions to "every distance is a labelled fraction of a cell":

- `convert_points` exchanges bare `[x, y]` pairs. Their unit is given by the `from_unit` field
  on the input and the `unit` field on the output. Accepted by the project owner for
  compactness; it is the only tool whose whole purpose is to cross between the two units.
- `angle_tolerance_deg` in `merge_segments` is an angle, in degrees.
- Two checks at export compare pixel quantities and so are stated in pixels: a cell size must
  be within 0.01 pixel of a whole number, and the map size must agree with the image to
  within one pixel.

Conversion, for a grid with cell size `s` and origin `(ox, oy)`:

- pixels to cells: `x = (x_px - ox) / s`
- cells to pixels: `x_px = x * s + ox`

The image's top-left corner is therefore at `(-ox / s, -oy / s)` in cells, which is what is
written to the Universal VTT `map_origin`.

## Entities

### Stored objects

| Entity | Identity | Rules |
|--------|----------|-------|
| **Image** | `img-` + 16 hex digits of the SHA-256 of its bytes | PNG, JPEG or WebP. At most 8192 pixels on the longer side. Never modified. |
| **Document** | `doc-` + 16 hex digits of the SHA-256 of its bytes | A Universal VTT file. Never modified. |

Derived images (crops, overlays) are images like any other; they are PNG and at most 4096
pixels on the longer side.

### Grid

| Field | Rule |
|-------|------|
| `cell_size_px` | Greater than 0. May be fractional. |
| `origin_px` | Any pixel position of a grid intersection. Normalised on output to lie in `[0, cell_size_px)` on each axis. |
| `source` | `given`, `detected` or `estimated`. Passed through untouched (FR-052). |
| `confirmed` | Passed through untouched (FR-052). |

- `propose_grids` only ever emits `confirmed: false`. It emits `source: detected` when it
  found drawn grid lines, and `source: estimated` when it inferred the grid from a repeating
  pattern or cannot tell which (FR-060).
- Confidence orders proposals and is never a threshold (FR-061).
- `assemble_uvtt` refuses any grid with `confirmed: false`, whatever its `source`, unless
  `allow_unconfirmed_grid` is true (FR-056, FR-062).
- Every assembled document records the grid it was built from, in a top-level field of the
  document named `lightmap_tracer`: `{"grid": {"source": ..., "confirmed": ..., "confidence":
  ...}}`. The format allows extra top-level fields, and virtual tabletops ignore them. The
  same three values are in the tool result as `grid_source`, `grid_unconfirmed` and
  `grid_confidence` (FR-063).
- `validate_uvtt` reads that record back as `grid_unconfirmed`; null when a document has
  none, as with files made by other software (FR-064).
- `assemble_uvtt` refuses a cell size more than 0.01 pixel from a whole number and never
  rounds it (FR-059, research R9). The caller rounds it and has the user confirm the result.

### Geometry

| Entity | Fields | Rules |
|--------|--------|-------|
| **Wall** | `id`, `a`, `b` | `a` and `b` differ. |
| **Door** | `id`, `a`, `b`, `state` | `a` and `b` differ. `state` defaults to `closed`. |
| **Light** | `id`, `position`, `range`, `color`, `intensity` | `range` greater than 0. Defaults: white, intensity 1. |
| **GeometrySet** | `unit`, `walls`, `doors`, `lights` | Identifiers unique across all three lists. |

Kinds never mix: no tool turns a wall into a door or merges one into the other (FR-036).

### Candidates

| Entity | Fields | Rules |
|--------|--------|-------|
| **Candidate** | `id`, `a`, `b`, `strength`, `chain_id`, `chain_index` | `chain_id` and `chain_index` are both set or both absent. |
| **Chain** | `id`, `strength`, `closed`, `candidate_ids` | At least two members. Each member starts exactly where the previous ends. When `closed`, the last ends where the first starts. |

A candidate is not geometry, and neither is a chain (spec FR-065 to FR-067). Neither has a
field that classifies it as a wall, door or light, and neither is ever written to a document.
An agent that judges a candidate to be a wall or a door places that item itself, copying the
candidate's endpoints and, if it wishes, its identifier.

### Provenance

Returned by `merge_segments`, `join_endpoints`, `clip_geometry` and `combine_areas`.

- **Derivation**: one per output item. `sources` lists the input items it came from; `change`
  is `unchanged`, `moved`, `merged` or `cut`.
- **Removal**: one per input item that is not in the output, with the reason (`outside_area`,
  `zero_length`, `duplicate`, `merged_into`) and, where one exists, the surviving item.

Every input identifier appears exactly once: either as a source of some output item, or in
`removed`. A property test checks this.

### Results and errors

- **ImageResult**: a stored image's identifier, its size, the map region it shows and its
  scale. For any pixel `(u, v)` in the returned image, the map pixel is
  `(region.x_px + u / scale, region.y_px + v / scale)`.
- **Problem**: one validation finding: a JSON Pointer `path`, a stable `code`, a `message`.
- **Tool error**: `code`, `field`, `message`, `accepted`, `remedy`. See the catalogue for the
  list of codes.

## Identifier rules

| Item | Identifier |
|------|------------|
| Input wall, door, light | Chosen by the caller; kept by every tool that does not merge it away. |
| Merged wall | The smallest of its sources' identifiers, compared as text. |
| Wall or door cut by clipping | Keeps its identifier (a rectangle cuts a segment into at most one piece). |
| Duplicate removed when combining | The item with the smallest identifier survives. |
| Candidate | `c-` + 8 hex digits derived from its endpoints rounded to 6 decimal places. |
| Chain | `ch-` + 8 hex digits derived from its members' identifiers. |

"Smallest identifier wins" makes merging and combining give the same result whatever order
the input arrives in.

## Defaults and limits

Read at startup from the `[toolbox]` table of the shared configuration file,
`config/lightmaps.toml`, which Compose mounts at `/config` and names in `$LIGHTMAPS_CONFIG`
(FR-070). The values below are the defaults, used for any setting the file leaves out and for
every setting when the variable is unset. `toolbox/config.py` reads the file and is the only
module that holds the defaults. Tolerances are fractions of a cell (FR-049, FR-050).

| Name | Setting | Default | Used by |
|------|---------|---------|---------|
| Snap tolerance | `snap_tolerance` | 0.25 cell | `snap_points` |
| Join tolerance | `join_tolerance` | 0.10 cell | `join_endpoints` |
| Merge gap tolerance | `merge_gap_tolerance` | 0.10 cell | `merge_segments` |
| Duplicate tolerance | `duplicate_tolerance` | 0.10 cell | `combine_areas` |
| Merge offset tolerance | `merge_offset_tolerance` | 0.05 cell | `merge_segments` |
| Merge angle tolerance | `merge_angle_tolerance_deg` | 2 degrees | `merge_segments` |
| Curve deviation | `curve_deviation` | 0.05 cell | `detect_segments` |
| Minimum candidate length | `min_candidate_length` | 0.5 cell | `detect_segments` |
| Largest tolerance accepted | `max_tolerance` | 2 cells | every tolerance input |
| Largest angle tolerance accepted | `max_merge_angle_tolerance_deg` | 15 degrees | `merge_segments` |
| Maximum candidates | `max_candidates` | 60 | `detect_segments` |
| Largest `max_candidates` accepted | `largest_max_candidates` | 500 | `detect_segments` |
| Maximum proposals | `max_proposals` | 5 | `propose_grids` |
| Largest `max_proposals` accepted | `largest_max_proposals` | 10 | `propose_grids` |
| Most areas in one call | `max_areas` | 256 | `combine_areas` |
| Most points in one call | `max_points` | 10000 | `convert_points`, `snap_points` |
| Longest item identifier | `max_item_id_length` | 64 characters | every geometry input |
| Largest input image | `max_input_image_px` | 8192 pixels on the longer side | every image tool |
| Largest output image | `max_output_image_px` | 4096 pixels on the longer side | image tools |
| Largest enlargement | `max_scale` | 8 | image tools |
| Cell size off a whole number | `export_cell_size_tolerance_px` | 0.01 pixel | `assemble_uvtt` |
| Map size off the image size | `export_map_size_tolerance_px` | 1 pixel | `validate_uvtt` |
| Cell sizes looked for | `min_cell_px`, `max_cell_px` | 12 to 300 pixels | `propose_grids` |
| Fewest cells across the shorter side | `min_cells_across` | 3 | `propose_grids` |
| Multiples used to measure a size | `max_cell_multiples` | 12 | `propose_grids` |
| Shortest autocorrelation lag | `min_lag_px` | 8 pixels | `propose_grids` |
| Output rounding | fixed (research.md R10) | 6 decimals (cells), 3 (pixels) | every tool |
| OpenCV threads | fixed (research.md R10) | 1 | image analysis |

The file is checked at startup: an unknown setting, a value of the wrong type, a value that
is not positive, a default above its own bound or a largest enlargement below 1 stops the
toolbox with an error naming the setting.

The merge offset and angle tolerances are additions of this plan: the spec asks for
"collinear within a tolerance" without naming the two quantities that takes.

## Rules by tool

Rules beyond what the schemas enforce.

| Tool | Rules |
|------|-------|
| `crop_region`, overlays, `detect_segments` | The region lies wholly inside the image, else `region_out_of_bounds`, stating the image size. |
| `crop_region`, overlays | `region size × scale` at most `max_output_image_px` (4096), else `output_too_large`, stating the largest scale allowed. |
| `overlay_geometry` | Colours are fixed: walls, doors and lights each have one, chosen to stay distinct for colour-blind viewers. Every item inside the region is drawn and labelled. |
| `detect_segments` | Writes nothing to the store and leaves every stored document unchanged. Returns candidates and chains only, never walls, doors or lights (FR-066). |
| `snap_points` | Targets, in cells, for whole `n` and `m`: an intersection is `(n, m)`; an edge is the midpoint of a cell side, `(n + 0.5, m)` or `(n, m + 0.5)`; a centre is `(n + 0.5, m + 0.5)` (decided by the project owner on 2026-12-09). Ties go to the first target in the order intersection, edge, centre; then to the smaller x, then the smaller y. |
| `merge_segments`, `join_endpoints`, `clip_geometry`, `translate_geometry`, `combine_areas` | Every output item carries the identifier of an input item of the same kind: no tool adds an item of its own (FR-068). |
| `merge_segments` | Only walls merge with walls. Idempotent: merging a merged set changes nothing. |
| `join_endpoints` | Wall and door ends both take part. Two ends meet where their lines cross if that point is within tolerance of both, else at their midpoint; three or more meet at their average (FR-057). An end within tolerance of another segment's length moves onto it (FR-030). Ends are grouped transitively. Zero-length results are removed and reported. |
| `clip_geometry` | Walls and doors are cut at the boundary; lights outside are removed. The area's edges are taken at output precision, 6 decimals, and every coordinate the tool computes is at that precision (decided by the project owner on 2026-12-10), so a clipped set at 6 decimals survives `translate_geometry` there and back exactly. |
| `translate_geometry` | `map_to_area` followed by `area_to_map` with the same origin returns the input exactly. |
| `combine_areas` | Input is in map coordinates. Identifiers are unique across all areas. The result does not depend on the order of `areas`. Three steps: items of one kind from different areas that lie along each other within the tolerance are kept once; walls are merged as `merge_segments` merges them, with the tolerance as the gap and the default offset and angle; ends are joined as `join_endpoints` joins them, so provenance can report `moved` items and `zero_length` removals. The `area` rectangles are not consulted: an item belongs to the area whose list it is in. Doors are never bridged across a gap or a touch, so a double door stays two doors; a door cut by two overlapping areas becomes one door when its pieces share at least the tolerance of their length. **Known limit**: two items of the same kind within the tolerance of each other that reach the tool in different areas are taken for one item, even when the map has two, because nothing tells them from one item seen twice. SC-008 therefore holds for sets in which no two items of a kind are within the tolerance of each other (research.md R10, "Area tools"). |
| `assemble_uvtt` | All geometry lies inside the map, else `geometry_out_of_bounds`. The image is embedded byte for byte. The document is validated before it is stored. |
| `validate_uvtt` | Reports every problem: schema violations; an image that does not decode; `map_size × pixels_per_grid` disagreeing with the image size by more than one pixel; geometry outside the map. |

## Flow

```text
upload ──► image_id
             │
             ├─► propose_grids ──► Grid (unconfirmed)           ──► [user/agent confirms] ──► Grid
             │                                                                                 │
             ├─► overlay_grid ◄────────────────────────────────────────────────────────────────┤
             ├─► crop_region                                                                   │
             └─► detect_segments ◄─────────────────────────────────────────────────────────────┤
                        │ candidates, chains (cells)                                           │
                        ▼                                                                      │
              agent picks by id ──► GeometrySet ──► merge_segments ──► join_endpoints          │
                                         ▲                 │                                   │
                 clip / translate ───────┘                 ▼                                   │
                 (per area)                         combine_areas ──► overlay_geometry ◄───────┤
                                                           │                                   │
                                                           ▼                                   │
                                                    assemble_uvtt ◄────────────────────────────┘
                                                           │ document_id
                                                           ▼
                                                    validate_uvtt
```
