# Single-pass trace: the baseline

Nine real traces made on 2026-12-12 for tasks T033 and T034 of feature 003 (single-pass
trace), in the existing screen against the Anthropic backend. They are the "before" evidence
for the multi-agent feature. All nine ended as completed. Total cost: 2.61 USD.

Both maps are 1,750 by 1,750 pixels, 25 by 25 cells: `toolbox/samples/maps/tavern_map_grid.png`
and `toolbox/samples/maps/castle_map.png`.

"Steps" is the total, then the reading, walls, portals and light-sources phases. Time is
against the limit of 600 seconds. Cost is the service's estimate.

| # | Map, model, effort | Steps (per phase) | Time | Cost USD | Walls | Portals | Lights | Toolbox calls (failed) | Refused commits |
|---|---|---|---|---|---|---|---|---|---|
| 1 | tavern, Sonnet, low | 6 (1, 2, 1, 2) | 19.6 s | 0.070 | 16 | 0 | 8 | none | 0 |
| 2 | tavern, Sonnet, medium | 6 (1, 2, 1, 2) | 24.2 s | 0.078 | 20 | 0 | 8 | none | 0 |
| 3 | tavern, Sonnet, medium, look-before-commit rule added | 6 (1, 1, 2, 2) | 34.5 s | 0.113 | 19 | 0 | 8 | `overlay_geometry` 1 (0) | 1 |
| 4 | tavern, Sonnet, medium, Limits section of `system.md` edited | 4 (1, 1, 2, 0) | 27.2 s | 0.097 | 18 | 0 | 0 | `overlay_geometry` 1 (0) | 1 |
| 5 | tavern, Sonnet, medium, hurry wording removed from `reading.md` and `walls.md` | 7 (2, 1, 2, 2) | 49.5 s | 0.136 | 18 | 0 | 8 | `crop_region` 2 (0), `overlay_geometry` 2 (0) | 1 |
| 6 | tavern, Opus, medium | 16 (2, 7, 4, 3) | 167.1 s | 0.637 | 43 | 23 | 6 | `crop_region` 7 (0), `overlay_geometry` 4 (0) | 1 |
| 7 | tavern, Sonnet, high | 12 (2, 6, 1, 3) | 143.3 s | 0.326 | 41 | 23 | 8 | `crop_region` 10 (0), `overlay_geometry` 2 (0) | 1 |
| 8 | castle, Sonnet, medium | 13 (2, 6, 2, 3) | 200.5 s | 0.519 | 83 | 11 | 6 | `crop_region` 2 (0), `overlay_geometry` 7 (1) | 5 |
| 9 | castle, Opus, medium | 8 (2, 2, 1, 3) | 149.2 s | 0.639 | 88 | 12 | 6 | `crop_region` 4 (0), `overlay_geometry` 2 (0) | 1 |

Traces 6 to 9 ran with the tracer as it was after trace 5: the rule and both prompt edits in
place.

- Every refused commit was refused by the look-before-commit rule: an item had not been
  drawn with `overlay_geometry` since the last commit. Traces 3, 4, 5 and 8 were refused on
  walls, traces 6, 7 and 9 on portals.
- The one failed toolbox call (trace 8) asked `overlay_geometry` for scale 0.5; the toolbox
  accepts 1 to 8.
- No trace called `detect_segments`, `snap_points`, `merge_segments`, `join_endpoints`,
  `overlay_grid` or `convert_points`.
- Sonnet at medium drafted the whole tavern in one answer from the first picture in four
  traces out of four (2 to 5): no portal, walls drawn through the doors.

## The other two providers (T042)

Four more real traces, made on 2026-12-12 in the same screen with each provider's strongest
model at medium effort, after their adapters were written. All four ended as completed, none
drafted the map from the first picture, and no commit was refused. Total cost: 2.15 USD.

The phases, the prompts and the graph were the same for all thirteen traces: five phases, the
last being "Checking the result". Traces 6 to 9 called `finish` from the light-sources phase
and did no work in "Checking the result", so their "Steps" has four numbers. Traces 10 to 13
ended the light-sources phase, entered "Checking the result" and finished from there, so
theirs has five.

| # | Map, model, effort | Steps (per phase) | Time | Cost USD | Walls | Portals | Lights | Toolbox calls (failed) | Refused commits |
|---|---|---|---|---|---|---|---|---|---|
| 10 | tavern, Sol, medium | 30 (3, 16, 3, 5, 3) | 185.8 s | 0.379 | 52 | 23 | 4 | `crop_region` 13 (0), `detect_segments` 3 (0), `snap_points` 3 (0), `join_endpoints` 3 (0), `merge_segments` 1 (0), `overlay_geometry` 12 (1) | 0 |
| 11 | castle, Sol, medium | 41 (2, 30, 3, 4, 2) | 264.1 s | 0.566 | 120 | 16 | 6 | `crop_region` 11 (0), `detect_segments` 6 (0), `snap_points` 6 (0), `join_endpoints` 6 (0), `merge_segments` 1 (0), `overlay_geometry` 14 (0) | 0 |
| 12 | tavern, Neon, medium | 15 (2, 7, 2, 2, 2) | 198.0 s | 0.559 | 42 | 23 | 6 | `crop_region` 4 (0), `detect_segments` 4 (0), `overlay_geometry` 7 (0) | 0 |
| 13 | castle, Neon, medium | 13 (2, 5, 2, 2, 2) | 197.4 s | 0.642 | 91 | 16 | 6 | `crop_region` 6 (0), `overlay_geometry` 12 (0) | 0 |

- Sol and Neon are the first models to call `detect_segments`; Sol alone went on through
  `snap_points`, `join_endpoints` and `merge_segments`.
- The one failed toolbox call (trace 10) asked `overlay_geometry` for a scale below 1, as
  trace 8 did.
- Traces 10 and 12 are the recordings of `tracer/tests/recordings/openai/` and
  `tracer/tests/recordings/google/`.

## The castle beside the owner's export

| | Wall segments | Doors / portals | Lights |
|---|---|---|---|
| The owner's export | 168 | 17 | 6 |
| Sonnet, medium (trace 8) | 83 | 11 | 6 |
| Opus, medium (trace 9) | 88 | 12 | 6 |
| Sol, medium (trace 11) | 120 | 16 | 6 |
| Neon, medium (trace 13) | 91 | 16 | 6 |

Counts only: positions were not compared with the export.

## Pictures

For each trace, `<folder>-end.png` is the screen when the trace ended and
`<folder>-export.png` the screen after the file was downloaded:

`01-sample-sonnet`, `02-sample-sonnet-medium`, `03-sample-sonnet-look-first`,
`04-sample-sonnet-limits`, `05-sample-sonnet-no-hurry`, `06-sample-opus-medium`,
`07-sample-sonnet-high`, `08-castle-sonnet-medium`, `09-castle-opus-medium`,
`10-sample-sol-medium`, `11-castle-sol-medium`, `12-sample-neon-medium`,
`13-castle-neon-medium`.

The records and the downloaded files are not kept in the repository.
