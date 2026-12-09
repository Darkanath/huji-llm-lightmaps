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
# {"status": "ok", "version": "0.1.0"}
```

The MCP endpoint is `http://localhost:8000/mcp` from the host and `http://toolbox:8000/mcp`
from other containers.

## 2. Run one tool with no server (FR-007)

```bash
cd toolbox
uv sync --frozen
uv run toolbox import-image samples/maps/tavern.png
# img-<16 hex>
uv run toolbox propose_grids --input samples/requests/propose_grids.json
```

Expected: JSON with `found: true` and a first proposal of 70 pixels per cell.

Run it again and compare: the two outputs are identical (FR-001).

Run it with networking disabled to confirm nothing reaches out (SC-001):

```bash
docker compose run --rm --network none toolbox toolbox propose_grids \
  --input samples/requests/propose_grids.json
```

## 3. Run the tests

```bash
cd toolbox
uv run pytest                      # unit, property, golden and contract tests; offline
uv run pytest -m integration       # builds and starts the container, calls every tool over MCP
uv run ruff check . && uv run ruff format --check .
uv run pyright
```

Expected: all pass. The integration run checks, for each of the 14 tools, its advertised
schema, its description, one successful call and one error.

## 4. Walk a map from image to file

Each step is one tool call, through the command line or any MCP client.

| Step | Tool | Check |
|------|------|-------|
| 1 | `propose_grids` on the tavern | First proposal is 70 pixels per cell, offset near 0 |
| 2 | `overlay_grid` with that proposal | Open the returned image: drawn lines sit on the map's grid |
| 3 | `crop_region`, scale 2 | Image is twice the region's size; result states region and scale |
| 4 | `detect_segments` on an 8 by 8 cell region | At most 60 candidates, strongest first |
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
| `propose_grids` on the tavern with no grid | Not an error: see research R5 for what is expected |

## 6. Curved walls

Run `detect_segments` on the castle keep's round tower and on a region of the mine.

Expected: `chains` is not empty; within each chain every candidate starts where the previous
one ends; the tower's chain has `closed: true`.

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

- Steps 1 to 6 pass on the tavern, the mine and the castle keep.
- The same call made twice returns identical output, through the command line and through
  MCP.
- Step 7 opens in a virtual tabletop.
