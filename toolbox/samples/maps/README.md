# Sample maps

Battlemaps for running and testing the agent toolbox by hand and in the test suite
(spec FR-007, FR-011; research.md R14).

> **For testing only.** These maps are the project owner's own work, committed to this
> repository with their permission for testing the toolbox. They must not be used to train or
> fine-tune any model, in this project or elsewhere (constitution Principle II).

## Source

All six maps are the project owner's own, made in Dungeondraft and exported as Universal VTT
(`.dd2vtt`, format 0.3). They were the reference maps of the owner's earlier `battlemap-walls`
project. Each map is here twice:

- `<name>.dd2vtt`: the original export, unmodified.
- `<name>.png`: the map image, extracted from the export's `image` field. Its bytes are
  identical to the embedded image, so either may be loaded into the store.

All six share the same dimensions:

| Property | Value |
|----------|-------|
| Image | PNG, 1750 × 1750 pixels |
| Map size | 25 × 25 cells |
| Pixels per cell (`pixels_per_grid`) | 70 |
| Map origin | (0, 0) |

## The maps

| Name | Map | Label in `labels.json` | Lighting baked into the image | Walls (polylines / segments) | Doors | Lights |
|------|-----|------------------------|:---:|---:|---:|---:|
| `tavern_map_grid` | Tavern | `tavern` | yes | 35 / 50 | 23 | 6 |
| `tavern_map_grid_no_light` | Tavern | `tavern` | no | 35 / 50 | 23 | 6 |
| `tavern_map_no_grid` | Tavern | `tavern-no-grid` | yes | 35 / 50 | 23 | 6 |
| `tavern_map_no_grid_no_light` | Tavern | `tavern-no-grid` | no | 35 / 50 | 23 | 6 |
| `mine_map` | Mine | `mine` | yes | 11 / 832 | 4 | 6 |
| `castle_map` | Castle keep | `castle-keep` | yes | 8 / 168 | 17 | 6 |

Doors are the export's `portals`. Walls are its `line_of_sight` polylines. The segment count
is the number of straight pieces they contain. No file has `objects_line_of_sight` entries.

## What each map tests

**Tavern (four variants).** An ordinary building: straight walls, every one horizontal,
vertical or at 45 degrees, with many doors and a parquet floor. The four files are the same
map with the same walls, doors and lights. They differ only in whether the grid and the baked
lighting are drawn into the image:

- *With and without the grid*: `propose_grids` on the same map with and without drawn grid
  lines (SC-003, SC-004, FR-060).
- *With and without lighting*: whether light and shadow in the image change grid proposals or
  detected segments. Because the walls are identical, any difference between a lit and an
  unlit variant is caused by the lighting alone.

**Mine.** A cave with irregular rock walls and curving tunnels. Its walls are long, finely
divided polylines (832 segments). Tests curve detection as chains (FR-046 to FR-048,
SC-014) and detection on edges that are neither straight nor axis-aligned. Rail tracks
cross the floor and are a source of strong lines that are not walls.

**Castle keep.** A curtain wall with four round corner towers, a hall and a small building in
the courtyard, and many doors. Tests curved walls (the towers) next to long straight ones, and
a map whose walls are thick, textured stone, not thin lines.

## Labels

[`labels.json`](labels.json) holds each map's label, assigned by a person: its true cell size
in pixels (`cell_size_px`), whether it has a drawn grid (`drawn_grid`), and whether a pattern
repeats at the cell size (`pattern_at_cell_size`). Each label lists in `files` the sample names
it applies to. The lit and unlit variants of a map share one label, because lighting changes
none of the three values.

The labels are written before any detector is run and are never edited to fit a result. They,
not this README and not any detector output, decide which SC-004 clause a map is tested under.

## Use in the toolbox

- The walls in each export are the reference for the detection gate measurement
  (`scripts/measure_candidates.py`, research.md R6), so anyone can repeat that measurement
  from this repository. Nothing in the toolbox itself reads them. Scoring against ground truth
  is out of scope for this feature.
- Expected tool output for these maps is in `../golden/`.
