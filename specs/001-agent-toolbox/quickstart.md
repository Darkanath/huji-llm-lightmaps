# Quickstart: Agent Toolbox

How to run the toolbox and prove it works end to end. Shapes are in
[contracts/](contracts/README.md) and rules in [data-model.md](data-model.md); this guide does
not repeat them.

## Prerequisites

- Docker with Docker Compose.
- For running tests and the command line outside the container: uv 0.13 or later and
  Python 3.12.
- No API key and no network access are needed after the image is built.

## 1. Start the server

```bash
docker compose up --build toolbox
```

Expected: the container reports healthy.

```bash
curl -s http://localhost:8000/health
# {"status":"ok","version":"0.1.0"}
```

The MCP endpoint is `http://localhost:8000/mcp` from the host and `http://toolbox:8000/mcp`
from other containers.

## 2. Run one tool with no server (FR-007)

The command line keeps its store in `$TOOLBOX_DATA_DIR`, else `/data`, which exists only in
the container. On the host, point it at the repository's `data/` folder, which git ignores and
`compose.dev.yaml` binds into the container. Every command below runs from `toolbox/` in a
shell where this is set.

```bash
cd toolbox
export TOOLBOX_DATA_DIR="$PWD/../data"
uv sync --frozen
uv run toolbox import-image samples/maps/tavern_map_grid.png
# img-ab7fb74f8040aac1
uv run toolbox propose_grids --input samples/requests/propose_grids.json
```

Expected: JSON with `found: true` and one proposal: 69.988 pixels per cell, origin
(69.599, 69.653), source `detected`, confidence 0.325408 (research R5, "As implemented").

Run it again and compare: the two outputs are identical (FR-001).

Run it with networking disabled to confirm nothing reaches out (SC-001). `docker compose run`
has no `--network` option, so this runs the image Compose built (named after the folder the
repository is in, `llm-lightmaps-toolbox` here) on the same store. The samples are not in the
image, so the request goes in on standard input:

```bash
docker run --rm --interactive --network none --volume "$PWD/../data:/data" \
  llm-lightmaps-toolbox toolbox propose_grids --input - < samples/requests/propose_grids.json
```

Expected: the same output as on the host, byte for byte.

## 3. Run the tests

```bash
cd toolbox
uv run pytest                      # unit, property, golden and contract tests; offline
uv run pytest -m integration       # builds and starts the container, calls every tool over MCP
uv run pytest -m performance       # times every tool on a 4000 by 4000 pixel map; run it alone
uv run ruff check . && uv run ruff format --check .
uv run pyright
```

Expected: all pass. The integration run checks, for each of the 14 tools, its advertised
schema, its description, one successful call and one error. The performance run times one
call of each on a 4000 by 4000 pixel map against the SC-012 limits and prints the times in a
table; it starts its own container, so run it on its own, not alongside another test run.

## 4. Walk a map from image to file

Each step is one tool call, through the command line or any MCP client. The sample requests
name the tavern's image; for the mine and the castle keep, replace `image_id` with the
identifier `import-image` returned.

| Step | Tool | Check |
|------|------|-------|
| 1 | `propose_grids` on the tavern | First proposal is 69.988 pixels per cell, origin (69.599, 69.653): one cell in from the corner, so the same grid as origin 0. The mine gives 69.994 and the castle keep 70.005 |
| 2 | `overlay_grid` with that proposal | Open the returned image: drawn lines sit on the map's grid |
| 3 | `crop_region`, scale 2 | Image is twice the region's size; result states region and scale |
| 4 | `detect_segments` on an 8 by 8 cell region (`samples/requests/detect_segments.json`) | At most 60 candidates, `truncated: true`; strongest first, with each chain's members listed together at the chain's place |
| 5 | `merge_segments` with `samples/requests/merge_segments.json`, then `join_endpoints` with `samples/requests/join_endpoints.json` | Fewer walls; no two ends closer than 0.10 cell without touching |
| 6 | `overlay_geometry` | Walls, doors and lights in three colours, each labelled |
| 7 | `assemble_uvtt` with a confirmed grid | Returns a `doc-` identifier |
| 8 | `validate_uvtt` | `valid: true`, no problems |

To look at a returned image or document:

```bash
uv run toolbox export-image img-<id> out.png
uv run toolbox export-document doc-<id> tavern.dd2vtt
```

## 5. Check the refusals

| Call | Expected error code |
|------|---------------------|
| `detect_segments` with no `grid` | `cell_size_missing`, remedy says to resolve a cell size |
| `assemble_uvtt` with `confirmed: false`, for each of the three sources | `grid_unconfirmed`, remedy says to ask the user to confirm |
| The same with `allow_unconfirmed_grid: true` | Succeeds, with `grid_unconfirmed: true` and the grid's source and confidence, in the result and in the document |
| `crop_region` with a region past the image edge | `region_out_of_bounds`, stating the image size |
| Any tool with a misspelt field | `invalid_input`, naming the field |
| `propose_grids` on `tavern_map_no_grid.png` | Not an error: `found: false` and no proposals (research R5, "As implemented") |

## 6. Curved walls

Run `detect_segments`, with a confirmed grid of 70 pixels at origin 0, on the castle keep's
south-west round tower (region `x_px` 0, `y_px` 1190, 560 by 560) and on the mine's round
cavern (region `x_px` 560, `y_px` 420, 560 by 560).

Expected: `chains` is not empty (15 on the tower, 14 on the cavern); within each chain every
candidate starts where the previous one ends.

The tower does **not** come back as one closed chain. Its wall is drawn as a ring of separate
outlined stones, and the chains follow single stones, 2 to 6 pieces each, all open. This is
the known limit the project owner accepted at the candidate gate (research R6, "Gate
measurement"). A round tower drawn as one continuous edge does come back as a closed chain:
see `test_a_round_tower_is_a_closed_chain_on_its_edge` in
`toolbox/tests/unit/geometry/test_detect_segments.py`.

## 7. Import the file into a virtual tabletop (SC-009)

Export the document from step 4 and import it into one virtual tabletop that reads Universal
VTT files.

Expected: the map appears, walls block sight where drawn, doors open, lights show.

Repeat once with a grid whose origin is not at the image corner, and record in
[research.md](research.md) section R9 whether the walls stay aligned.

## 8. Connect Claude Code during development

With the container running, the project's `.mcp.json` registers the server as `toolbox`.
Start Claude Code in the repository and run `/mcp`.

Expected: `toolbox` is connected and lists 14 tools.

## What success looks like

- Sections 1 to 6 pass on the tavern, the mine and the castle keep, within the limits section
  6 states.
- The same call made twice returns identical output, through the command line and through
  MCP.
- Step 7 opens in a virtual tabletop.
