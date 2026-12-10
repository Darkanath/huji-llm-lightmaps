# Tool Catalogue

**Contract version**: 0.1.0 | **MCP endpoint**: `http://toolbox:8000/mcp` (streamable HTTP)

This is the design version of the catalogue. During implementation it is generated from the
registered tools with `toolbox catalogue` and written to `docs/tool-catalogue.md`.

Each description below is the text an agent sees. It says what the tool does, when to use it
and what it returns. Input and output shapes are the JSON Schemas in [schemas/](schemas/), named
`<tool>.input.json` and `<tool>.output.json`.

Conventions for every tool:

- Images and documents are passed by identifier (`img-...`, `doc-...`), never as bytes.
- Fields ending in `_px` are pixels. Everything else is in grid cells. The origin is the
  top-left of the map, x to the right, y down.
- The same input always gives the same output.
- A failure is a tool error whose text is JSON in the shape of
  [schemas/tool_error.json](schemas/tool_error.json): `code`, `field`, `message`, `accepted`,
  `remedy`.
- Every tool can fail with `invalid_input` and `internal_error`; the tables list the others.
  Each tool's codes are declared in code (its module's `ERRORS` and `invoke.added_codes`) and
  verified by test: every listed code is produced by a request (research.md R4).

## Image tools

### `crop_region`

> Cut a rectangle out of the map image and return it as a new image, optionally enlarged up to 8
> times; the map is never changed. Use it to look closely at one part of the map when detail is
> too small to judge on the whole image. It cuts pixels only: to limit walls, doors and lights
> to a rectangle, use `clip_geometry`. The region is in map pixels. Returns the new image's
> identifier, its size in pixels, the map region it shows and its scale, so a position in the
> crop can be related back to the map.

| | |
|---|---|
| Inputs | `image_id`, `region` (pixels), `scale` (1 to 8, default 1) |
| Outputs | `image_id`, `width_px`, `height_px`, `region`, `scale` |
| Errors | `image_not_found`, `image_unreadable`, `image_too_large`, `region_out_of_bounds`, `output_too_large` |
| Changes the store | Adds one image |

### `overlay_grid`

> Draw a grid over the map and return the result as a new image; the map is never changed. Use
> it to check whether a proposed cell size and offset line up with the squares drawn on the map,
> before relying on that grid. To check walls, doors and lights, use `overlay_geometry` instead.
> The grid's cell size and offset, and the optional region, are in map pixels. Returns the new
> image's identifier, its size in pixels, the map region it shows, its scale and the number of
> grid lines drawn.

| | |
|---|---|
| Inputs | `image_id`, `grid`, `region` (pixels, optional), `scale` (default 1) |
| Outputs | `image_id`, `width_px`, `height_px`, `region`, `scale`, `lines_drawn` |
| Errors | `image_not_found`, `image_unreadable`, `image_too_large`, `region_out_of_bounds`, `output_too_large` |
| Changes the store | Adds one image |

### `overlay_geometry`

> Draw walls, doors and lights over the map, each kind in its own colour and each item labelled
> with its identifier, and return the result as a new image; the map is never changed. Use it
> after proposing or changing geometry, to see whether each item sits where it should and to
> refer to items by identifier when correcting them. To check a grid alone, use `overlay_grid`
> instead. Geometry is in grid cells; the optional region is in map pixels. Returns the new
> image's identifier, its size in pixels, the region and scale, the colour used for each kind
> and the identifiers that were drawn.

| | |
|---|---|
| Inputs | `image_id`, `grid`, `geometry`, `region` (pixels, optional), `scale` (default 1) |
| Outputs | `image_id`, `width_px`, `height_px`, `region`, `scale`, `legend`, `drawn_ids` |
| Errors | `image_not_found`, `image_unreadable`, `image_too_large`, `region_out_of_bounds`, `output_too_large`, `duplicate_id` |
| Changes the store | Adds one image |

## Grid tools

### `propose_grids`

> Measure the map for a regular square grid and return candidate grids, most confident first.
> Use it once, before any geometry. Returns up to five proposals, each with a cell size and
> offset in pixels and a confidence from 0 to 1, or `found: false` when the map shows no grid: a
> normal answer, not an error, since a cell size can still be given or estimated. Source
> `detected` means drawn grid lines were found; `estimated` means the grid was inferred from a
> repeating pattern such as floor tiles. Every proposal is unconfirmed, whatever its source: the
> user must confirm it before export. Confidence orders the proposals and informs the user. It
> is never a licence to skip confirmation: do not treat any value as a threshold.

| | |
|---|---|
| Inputs | `image_id`, `max_proposals` (default 5) |
| Outputs | `found`, `proposals` (each an unconfirmed `grid` marked `detected` or `estimated`, and a `confidence`), `image_width_px`, `image_height_px` |
| Errors | `image_not_found`, `image_unreadable`, `image_too_large` |
| Changes the store | No |

### `convert_points`

> Convert points between map pixels and grid cells, in either direction, for a given grid. Use
> it whenever a position read from an image has to become grid coordinates, or the reverse.
> Never do this arithmetic yourself. The conversion is exact and moves nothing onto the grid:
> use `snap_points` for that. Returns the converted points in the same order, labelled with
> their unit, `px` or `grid`.

| | |
|---|---|
| Inputs | `grid`, `from_unit` (`px` or `grid`), `points` (list of `[x, y]`) |
| Outputs | `unit`, `points` |
| Errors | none beyond the common ones |
| Changes the store | No |

### `snap_points`

> Move points onto the nearest grid intersection, cell edge or cell centre, when one is within
> the tolerance. Use it to clean up positions you estimated by eye, since most walls follow the
> grid. To make wall ends meet each other, use `join_endpoints` instead. Points are in grid
> cells. The tolerance is a fraction of a grid cell, default 0.25; an explicit value is a
> deliberate override of that default, never a substitute for a grid. Returns, for each point,
> whether it snapped, its final position, what it snapped to and how far it moved. A point with
> nothing in range is returned unchanged with `snapped: false`.

| | |
|---|---|
| Inputs | `unit` (always `grid`), `points` (cells), `targets` (default all three), `tolerance` (default 0.25 cell) |
| Outputs | `unit`, `results` (each `snapped`, `point`, `target`, `distance`) |
| Errors | none beyond the common ones |
| Changes the store | No |

## Geometry tools

### `detect_segments`

> Find straight edges in a region of the map and return them as candidate segments, strongest
> first. Use it to take wall and door endpoints from the image instead of inventing coordinates.
> Candidates are aids, not the answer: they can be incomplete or noisy, especially on painted or
> textured maps. Reject candidates that are not walls, add walls you can see that have no
> candidate, then check the result with `overlay_geometry`. A grid is required: without one the
> call is refused with `cell_size_missing`, and the remedy is to resolve a cell size first.
> Curved edges come back as chains of short candidates, to take or leave whole. The region is in
> map pixels; endpoints are in grid cells. Returns candidates with identifier, endpoints and
> strength, the chains, and whether the list was cut short.

| | |
|---|---|
| Inputs | `image_id`, `grid` (required), `region` (pixels, optional), `min_length` (default 0.5 cell), `max_candidates` (default 60), `max_deviation` (default 0.05 cell) |
| Outputs | `unit`, `candidates`, `chains`, `truncated`, `total_found` |
| Errors | `image_not_found`, `image_unreadable`, `image_too_large`, `region_out_of_bounds`, `cell_size_missing` |
| Changes the store | No |

When `grid` is missing the error is `cell_size_missing`, with the remedy: "Resolve a cell size
first (detect it with propose_grids, estimate it, or ask the user), then call again."

### `merge_segments`

> Combine pieces of the same wall into one: walls on the same line that overlap or nearly touch
> end to end become single walls. Use it after choosing candidates, because one real wall is
> often detected as several pieces. To make different walls meet at a corner, use
> `join_endpoints` instead. Doors and lights pass through unchanged. Tolerances and their
> defaults: `gap_tolerance`, the largest gap bridged, 0.10 of a grid cell; `offset_tolerance`,
> the largest sideways distance, 0.05 of a cell; `angle_tolerance_deg`, the largest difference
> in direction, 2 degrees. An explicit value is a deliberate override, never a substitute for a
> grid. Geometry is in grid cells. Returns the merged geometry and, for every item, which input
> items it came from.

| | |
|---|---|
| Inputs | `geometry`, `gap_tolerance` (default 0.10 cell), `offset_tolerance` (default 0.05 cell), `angle_tolerance_deg` (default 2 degrees) |
| Outputs | `geometry`, `provenance` |
| Errors | `duplicate_id` |
| Changes the store | No |

### `join_endpoints`

> Make separate walls and doors meet: close small gaps between their ends so that walls meet
> exactly at corners and where one wall ends against another. Use it before export, after
> `merge_segments`: any gap, however small, lets light through. It moves ends; to turn pieces of
> one wall into a single wall, use `merge_segments`. Two ends meet where their lines cross, so
> each wall keeps its direction. The tolerance, the largest gap closed, is a fraction of a grid
> cell, default 0.10; an explicit value is a deliberate override, never a substitute for a grid.
> Geometry is in grid cells. Returns the adjusted geometry, which items moved and any removed
> because no length was left.

| | |
|---|---|
| Inputs | `geometry`, `tolerance` (default 0.10 cell) |
| Outputs | `geometry`, `provenance` |
| Errors | `duplicate_id` |
| Changes the store | No |

### `clip_geometry`

> Keep only the geometry inside a rectangle, cutting walls and doors that cross its edge and
> dropping lights outside it. Use it to limit geometry to the area you are responsible for, or
> to the map before export. It works on walls, doors and lights, not on the image: to cut out
> part of the image, use `crop_region`. Nothing is shifted: to change coordinates, use
> `translate_geometry`. The rectangle is in grid cells, not pixels, in the same coordinates as
> the geometry. Returns the clipped geometry and which items were cut or removed.

| | |
|---|---|
| Inputs | `unit` (always `grid`), `geometry`, `area` (cells) |
| Outputs | `geometry`, `provenance` |
| Errors | `duplicate_id` |
| Changes the store | No |

### `translate_geometry`

> Shift geometry between an area's own coordinates, measured from the area's top-left corner,
> and whole-map coordinates. Use it when you worked on a crop and need map coordinates, or the
> reverse. It only shifts: nothing is cut or scaled, and pixels are not converted (use
> `convert_points` for that). The area's origin is its top-left corner in whole-map coordinates,
> in grid cells, not pixels; the geometry is in grid cells too. Returns the shifted geometry
> with the same identifiers.

| | |
|---|---|
| Inputs | `unit` (always `grid`), `geometry`, `area_origin` (cells, map coordinates), `direction` (`area_to_map` or `map_to_area`) |
| Outputs | `geometry` |
| Errors | `duplicate_id` |
| Changes the store | No |

### `combine_areas`

> Bring the geometry of several areas together into one set for the whole map. Use it once,
> after every area has been traced and translated to map coordinates; inside one area, use
> `merge_segments` and `join_endpoints`. Walls that continue across a shared border become
> single walls, and items found twice where areas overlap are kept once. Endpoints are then
> joined as `join_endpoints` joins them, so the result can report moved ends and items removed
> because no length was left. Known limit: two items of the same kind within the tolerance of
> each other in different areas become one item, even when the map has two. The tolerance is a
> fraction of a grid cell, default 0.10; an explicit value is a deliberate override, never a
> substitute for a grid. Identifiers must be unique across all areas, for example by prefixing
> them with the area's name. Everything is in grid cells. Returns the combined geometry and
> which items were merged, moved or removed.

| | |
|---|---|
| Inputs | `unit` (always `grid`), `areas` (each an `area` rectangle and its `geometry`, in map coordinates), `tolerance` (default 0.10 cell) |
| Outputs | `geometry`, `provenance` |
| Errors | `duplicate_id` |
| Changes the store | No |

## Export tools

### `assemble_uvtt`

> Build the Universal VTT file from the grid, the final geometry and the original map image. Use
> it once, at the end, after geometry has been merged and joined; to check an existing file, use
> `validate_uvtt`. A returned document is always valid. Geometry is in grid cells; the grid's
> cell size and origin are in pixels. Returns the document's identifier, a summary, and the
> grid's source, confidence and whether it was confirmed. A grid the user has not confirmed is
> refused, whatever its source: ask the user to confirm it, showing its cell size, origin and
> source. `allow_unconfirmed_grid` comes only from the user's explicit request or the run
> configuration, never from your own judgment: never set it yourself in response to the refusal.

| | |
|---|---|
| Inputs | `image_id`, `grid`, `geometry`, `grid_confidence` (optional), `allow_unconfirmed_grid` (default false) |
| Outputs | `document_id`, `map_size_cells`, `pixels_per_grid`, `walls`, `doors`, `lights`, `grid_unconfirmed`, `grid_source`, `grid_confidence` |
| Errors | `image_not_found`, `image_unreadable`, `image_too_large`, `duplicate_id`, `grid_unconfirmed`, `grid_not_exportable`, `geometry_out_of_bounds` |
| Changes the store | Adds one document |

### `validate_uvtt`

> Check a Universal VTT file and list everything wrong with it. Use it on any document before
> offering it for download, including one that was edited after assembly. It only reports: it
> repairs nothing and builds nothing, which is what `assemble_uvtt` is for. Returns `valid:
> true`, or every problem found with its place in the document and a description, and whether
> the document was built from an unconfirmed grid. An invalid document is a normal answer, not
> an error.

| | |
|---|---|
| Inputs | `document_id` |
| Outputs | `valid`, `problems` (each `path`, `code`, `message`), `grid_unconfirmed` |
| Errors | `document_not_found` |
| Changes the store | No |

## Error codes

| Code | Meaning | What the caller should do |
|------|---------|---------------------------|
| `invalid_input` | A value is missing, misspelt, of the wrong type or out of range | Correct the named field |
| `image_not_found` | No image has that identifier | Use an identifier returned by a tool or by the upload |
| `document_not_found` | No document has that identifier | Use an identifier returned by `assemble_uvtt` |
| `image_unreadable` | The file is not a readable PNG, JPEG or WebP | Supply another image |
| `image_too_large` | The image exceeds 8192 pixels on its longer side | Supply a smaller image |
| `region_out_of_bounds` | The region is not inside the image | Use a region within the stated image size |
| `output_too_large` | The enlarged image would exceed 4096 pixels | Use the stated largest scale, or a smaller region |
| `duplicate_id` | Two items share an identifier | Make identifiers unique |
| `cell_size_missing` | No grid was supplied where one is required | Resolve a cell size: detect, estimate or ask the user |
| `grid_unconfirmed` | The grid is not confirmed, whatever its source | Ask the user to confirm the grid, showing its cell size, origin and source |
| `grid_not_exportable` | The cell size is not a whole number of pixels | Round the cell size to a whole number and ask the user to confirm the rounded grid, then export. Never round without confirmation |
| `geometry_out_of_bounds` | An item lies outside the map | Clip the geometry to the map |
| `internal_error` | An unexpected failure; details are in the server log | Report it; retrying will not help |

No error message suggests supplying a pixel tolerance as a way round a missing grid (FR-054),
and the `grid_unconfirmed` message does not mention `allow_unconfirmed_grid` (FR-056).
