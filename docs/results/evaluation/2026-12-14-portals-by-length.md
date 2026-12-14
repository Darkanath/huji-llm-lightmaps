# Trace evaluation

Each trace is scored against the owner's own lightmap of its map. Shares are percentages to 0.1%; distances and positions are in cells, to 0.01. The data file beside this report holds every number unrounded.

## What this rests on

### References

| Map | File | Grid | Polylines | Pieces | Wall length | Portals | Light sources | SHA-256 |
|---|---|---|---|---|---|---|---|---|
| castle | castle.dd2vtt | 25 by 25 cells of 70 px | 8 | 168 | 193.51 | 17 | 6 | `b816bf171db4babdd2f130323dbb161cd15c8e32aa503284d14dcbd41b6b6270` |
| mine | mine.dd2vtt | 25 by 25 cells of 70 px | 11 | 832 | 188.47 | 4 | 6 | `d01c5febb10eff1902b6f128b12269f4b5b704e46ddb94f78c4fd04468a53dbe` |
| tavern | tavern.dd2vtt | 25 by 25 cells of 70 px | 35 | 50 | 87.83 | 23 | 6 | `1aab41032d18bb4636fce6ec668f5dfede9161051a41fb33bc04b1fdad364721` |

### Settings

| Setting | Value |
|---|---|
| `wall_distance_cells` | 0.25 |
| `portal_distance_cells` | 0.25 |
| `portal_length_tolerance` | 0.25 |
| `light_distance_cells` | 1.0 |
| `blocked_share` | 0.5 |
| `walls_off_step_cells` | 0.01 |
| `overlap_tolerance_cells` | 1e-09 |
| `same_score_tolerance` | 1e-09 |
| picture settings, SHA-256 | `1e00bf22852706ea2740d7b1305579ada57d87396211d3805668064fec485fe1` |

### Traces

| Given | Scored | Not scored | Skipped files | Stage not given | With a record and an export | Of those, disagreeing |
|---|---|---|---|---|---|---|
| 29 | 29 | 0 | 0 | 0 | 0 | 0 |

### Not scored

Every trace given was scored.

## The table

| Map | Trace | Name | Who traced | Stage | Segmented | Tiles | Model | Ending | Grid | Walls found | Walls right | Walls combined | Walls off | Portals found | Portals right | Portals combined | Portals missing | Portals extra | Portals blocked | Lights found | Lights right | Lights combined | Lights missing | Lights extra | Time | Cost | Scored from |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| castle | `65e21fd3fb06439aabc77969d75edce8` | 08-castle-sonnet-medium | single agent | single-pass baseline | no | not given | Sonnet, medium | completed | not known | 100.0% | 99.2% | 99.6% | 0.01 | 74.3% | 100.0% | 85.2% | 7 | 1 | 5 | 100.0% | 100.0% | 100.0% | 0 | 0 | 200 s | 0.519 USD | record |
| castle | `ab31cbb7e8534465be44a018929c1eac` | 09-castle-opus-medium | single agent | single-pass baseline | no | not given | Opus, medium | completed | not known | 99.0% | 89.4% | 94.0% | 0.02 | 80.4% | 100.0% | 89.2% | 6 | 1 | 4 | 100.0% | 100.0% | 100.0% | 0 | 0 | 149 s | 0.639 USD | record |
| castle | `6f9f55afa4ff48dba2db29477504010c` | 11-castle-sol-medium | single agent | single-pass baseline | no | not given | Sol, medium | completed | not known | 100.0% | 94.7% | 97.3% | 0.01 | 100.0% | 100.0% | 100.0% | 3 | 2 | 0 | 100.0% | 100.0% | 100.0% | 0 | 0 | 264 s | 0.566 USD | record |
| castle | `01a4b47be87e4dc9a24f39076b503e8b` | 13-castle-neon-medium | single agent | single-pass baseline | no | not given | Neon, medium | completed | not known | 100.0% | 100.0% | 100.0% | 0.01 | 100.0% | 100.0% | 100.0% | 2 | 1 | 0 | 100.0% | 100.0% | 100.0% | 0 | 0 | 197 s | 0.642 USD | record |
| castle | `19161df5924a4abaa2924a7a2bd62494` | castle-1 | team | team, before the prompt fixes | no | not given | Sonnet, high | completed | not known | 99.9% | 96.9% | 98.4% | 0.09 | 24.9% | 100.0% | 39.9% | 15 | 1 | 13 | 100.0% | 100.0% | 100.0% | 0 | 0 | 99 s | 0.381 USD | record |
| castle | `f9b20ab940b347e1ad604d45be0e4c15` | castle-2 | team | team, after the wall and brief fixes | no | 1 | Sonnet, high | completed | not known | 48.4% | 61.5% | 54.2% | 0.09 | 12.3% | 66.7% | 20.8% | 17 | 2 | 9 | 100.0% | 100.0% | 100.0% | 0 | 0 | 105 s | 0.420 USD | record |
| castle | `8b35946a789046e1bc2a597289b610e4` | castle-3 | team | team, after the wall and brief fixes | no | 1 | Sonnet, high | completed | not known | 49.9% | 63.8% | 56.0% | 0.07 | 18.5% | 73.7% | 29.6% | 16 | 2 | 8 | 100.0% | 100.0% | 100.0% | 0 | 0 | 115 s | 0.455 USD | record |
| castle | `a0a45971ae8c418fa8f78fba99e76a10` | not named | team | team, after the wall and brief fixes | no | 1 | Sonnet, high | completed | not known | 99.7% | 99.1% | 99.4% | 0.04 | 80.4% | 100.0% | 89.2% | 6 | 1 | 4 | 100.0% | 100.0% | 100.0% | 0 | 0 | 156 s | 0.543 USD | record |
| castle | `099531afeaa04b359202134350c719da` | not named | team | team, after the wall and brief fixes | no | 1 | Opus, medium | completed | not known | 99.4% | 89.7% | 94.3% | 0.04 | 31.1% | 100.0% | 47.4% | 14 | 1 | 4 | 100.0% | 100.0% | 100.0% | 0 | 0 | 203 s | 1.255 USD | record |
| castle | `20bd6e77eed84b1e9bdd35720b37287b` | not named | team | team, after the wall and brief fixes | no | 1 | Sonnet, high | completed | not known | 100.0% | 97.4% | 98.7% | 0.01 | 31.1% | 100.0% | 47.4% | 15 | 2 | 12 | 100.0% | 100.0% | 100.0% | 0 | 0 | 112 s | 0.433 USD | record |
| castle | `1b4dda2836b44013a83cad64595899c4` | castle-seg-1 | team | team, tiles | yes | 4 | Sonnet, high | completed | not known | 99.2% | 96.8% | 98.0% | 0.07 | 61.9% | 89.7% | 73.3% | 8 | 2 | 4 | 100.0% | 100.0% | 100.0% | 0 | 0 | 339 s | 1.214 USD | record |
| castle | `365356368001458cabc9f6bf29403dd2` | castle-seg-opus | team | team, final prompts | yes | 4 | Opus, medium | completed | not known | 100.0% | 90.7% | 95.1% | 0.02 | 31.1% | 82.5% | 45.1% | 14 | 2 | 4 | 100.0% | 100.0% | 100.0% | 0 | 0 | 363 s | 2.459 USD | record |
| castle | `8ee54db9df0d48cd8d6b38393cf5d4ce` | castle-seg-sol | team | team, final prompts | yes | 4 | Sol, medium | completed | not known | 100.0% | 99.4% | 99.7% | 0.00 | 80.4% | 100.0% | 89.2% | 7 | 2 | 4 | 100.0% | 100.0% | 100.0% | 0 | 0 | 455 s | 1.018 USD | record |
| castle | `cdde923c3b964daf92ba15bfa134fb58` | castle-seg-neon | team | team, final prompts | yes | 4 | Neon, medium | completed | not known | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 2 | 1 | 0 | 100.0% | 100.0% | 100.0% | 0 | 0 | 951 s | 2.817 USD | record |
| mine | `3a055bc096fc4ebb99c0d63b27fd9ca5` | mine-seg-1 | team | team, final prompts (uncertain: The README names it among the traces change 18 was set from, but its record ran with changes 18 and 20 (limits 3.40 USD and 1,020 s, max_brief_chars 3000, a brief of 2,749 characters). Changes 17 and 19 are prompts, which a record does not hold; its brief does name where passages join, as change 17 asks.) | yes | 4 | Sonnet, high | completed | not known | 94.8% | 99.0% | 96.9% | 0.08 | 80.0% | 98.5% | 88.3% | 3 | 2 | 0 | 100.0% | 75.0% | 85.7% | 0 | 2 | 327 s | 1.387 USD | record |
| tavern | `2e57ad68c01147cfb5c6b79c567c1ae5` | 01-sample-sonnet | single agent | single-pass baseline | no | not given | Sonnet, low | completed | not known | 96.3% | 90.6% | 93.4% | 0.00 | 0.0% | nothing placed | 0.0% | 23 | 0 | 23 | 100.0% | 75.0% | 85.7% | 0 | 2 | 20 s | 0.070 USD | record |
| tavern | `ac70d4fb1a124f349c7574091b786e53` | 02-sample-sonnet-medium | single agent | single-pass baseline | no | not given | Sonnet, medium | completed | not known | 99.0% | 90.8% | 94.7% | 0.00 | 0.0% | nothing placed | 0.0% | 23 | 0 | 23 | 100.0% | 75.0% | 85.7% | 0 | 2 | 24 s | 0.078 USD | record |
| tavern | `e3b3e892b27c4001b15f56196085e544` | 03-sample-sonnet-look-first | single agent | single-pass baseline | no | not given | Sonnet, medium | completed | not known | 99.1% | 91.1% | 95.0% | 0.00 | 0.0% | nothing placed | 0.0% | 23 | 0 | 22 | 100.0% | 75.0% | 85.7% | 0 | 2 | 35 s | 0.113 USD | record |
| tavern | `2a133c44d7bc492c81bc2645d296dfc8` | 04-sample-sonnet-limits | single agent | single-pass baseline | no | not given | Sonnet, medium | completed | not known | 99.1% | 90.8% | 94.8% | 0.00 | 0.0% | nothing placed | 0.0% | 23 | 0 | 23 | 0.0% | nothing placed | 0.0% | 6 | 0 | 27 s | 0.097 USD | record |
| tavern | `34ebcc15e01f4932a39aec3c62329768` | 05-sample-sonnet-no-hurry | single agent | single-pass baseline | no | not given | Sonnet, medium | completed | not known | 99.1% | 91.2% | 95.0% | 0.00 | 0.0% | nothing placed | 0.0% | 23 | 0 | 22 | 100.0% | 75.0% | 85.7% | 0 | 2 | 50 s | 0.136 USD | record |
| tavern | `d83bac5cba62468aa0ae22c23152223d` | 06-sample-opus-medium | single agent | single-pass baseline | no | not given | Opus, medium | completed | not known | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 0 | 0 | 0 | 100.0% | 100.0% | 100.0% | 0 | 0 | 167 s | 0.637 USD | record |
| tavern | `e93220e13b83459da22e52eecd86f201` | 07-sample-sonnet-high | single agent | single-pass baseline | no | not given | Sonnet, high | completed | not known | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 0 | 0 | 0 | 100.0% | 75.0% | 85.7% | 0 | 2 | 143 s | 0.326 USD | record |
| tavern | `62fdc85f0b1e43d2979535322b4c0678` | 10-sample-sol-medium | single agent | single-pass baseline | no | not given | Sol, medium | completed | not known | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 0 | 0 | 0 | 66.7% | 100.0% | 80.0% | 2 | 0 | 186 s | 0.379 USD | record |
| tavern | `2f5266d06ed14a83b7fcdf35ee13f56c` | 12-sample-neon-medium | single agent | single-pass baseline | no | not given | Neon, medium | completed | not known | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 15 | 15 | 0 | 100.0% | 100.0% | 100.0% | 0 | 0 | 198 s | 0.559 USD | record |
| tavern | `edcdf6477717439e845c804ef8d84a5b` | tavern-1 | team | team, before the prompt fixes | no | not given | Sonnet, high | completed | not known | 97.2% | 96.3% | 96.7% | 0.01 | 91.8% | 96.1% | 93.9% | 3 | 3 | 2 | 100.0% | 75.0% | 85.7% | 0 | 2 | 135 s | 0.462 USD | record |
| tavern | `13b9d9cf1a4c401c8ec7dd1b93c2b92d` | not named | team | team, after the wall and brief fixes (uncertain: Tavern at 09:00, between castle-2 (changes 1 to 10) and castle-3 (1 to 15). Its brief gives no solid-or-walkable reading of the walls, which change 13 asks for, and says 'Trace each as one wall along its middle' as castle-2's did: it may have run with changes 1 to 10 only.) | no | 1 | Sonnet, high | completed | not known | 100.0% | 98.6% | 99.3% | 0.01 | 82.2% | 100.0% | 90.2% | 6 | 1 | 5 | 100.0% | 75.0% | 85.7% | 0 | 2 | 178 s | 0.512 USD | record |
| tavern | `46d5471f31624c90a6fcf451fb5b52cd` | not named | team | team, after the wall and brief fixes | no | 1 | Sonnet, high | completed | not known | 100.0% | 99.8% | 99.9% | 0.04 | 100.0% | 91.3% | 95.5% | 0 | 2 | 0 | 100.0% | 100.0% | 100.0% | 0 | 0 | 150 s | 0.534 USD | record |
| tavern | `ff4cb88a3b92456b932889a38f9ac3cd` | not named | team | team, after the wall and brief fixes | no | 1 | Sonnet, high | completed | not known | 100.0% | 98.3% | 99.2% | 0.02 | 84.5% | 97.2% | 90.4% | 6 | 3 | 4 | 100.0% | 75.0% | 85.7% | 0 | 2 | 139 s | 0.467 USD | record |
| tavern | `debcf30090ab4037a015fb3a6b7ce05a` | tavern-seg-1 | team | team, tiles | yes | 4 | Sonnet, high | completed | not known | 100.0% | 100.0% | 100.0% | 0.02 | 100.0% | 95.8% | 97.9% | 4 | 6 | 0 | 100.0% | 75.0% | 85.7% | 0 | 2 | 246 s | 0.996 USD | record |

## The summary

A figure is the mean over the group's traces where it is a number; the number of traces behind it is given in brackets where that is fewer than the group's. A total is the mean over its traces, not over its groups.

| Map | Stage | Way | Model | Traces | Walls found | Walls right | Walls combined | Walls off | Portals found | Portals right | Portals combined | Portals blocked | Lights found | Lights right | Lights combined | Time | Cost |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| castle | single-pass baseline | single agent | Sonnet, medium | 1 | 100.0% | 99.2% | 99.6% | 0.01 | 74.3% | 100.0% | 85.2% | 5.00 | 100.0% | 100.0% | 100.0% | 200 s | 0.519 USD |
| castle | single-pass baseline | single agent | Opus, medium | 1 | 99.0% | 89.4% | 94.0% | 0.02 | 80.4% | 100.0% | 89.2% | 4.00 | 100.0% | 100.0% | 100.0% | 149 s | 0.639 USD |
| castle | single-pass baseline | single agent | Sol, medium | 1 | 100.0% | 94.7% | 97.3% | 0.01 | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 264 s | 0.566 USD |
| castle | single-pass baseline | single agent | Neon, medium | 1 | 100.0% | 100.0% | 100.0% | 0.01 | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 197 s | 0.642 USD |
| castle | team, before the prompt fixes | team, unsegmented | Sonnet, high | 1 | 99.9% | 96.9% | 98.4% | 0.09 | 24.9% | 100.0% | 39.9% | 13.00 | 100.0% | 100.0% | 100.0% | 99 s | 0.381 USD |
| castle | team, after the wall and brief fixes | team, unsegmented | Sonnet, high | 4 | 74.5% | 80.4% | 77.1% | 0.05 | 35.6% | 85.1% | 46.7% | 8.25 | 100.0% | 100.0% | 100.0% | 122 s | 0.463 USD |
| castle | team, after the wall and brief fixes | team, unsegmented | Opus, medium | 1 | 99.4% | 89.7% | 94.3% | 0.04 | 31.1% | 100.0% | 47.4% | 4.00 | 100.0% | 100.0% | 100.0% | 203 s | 1.255 USD |
| castle | team, tiles | team, segmented | Sonnet, high | 1 | 99.2% | 96.8% | 98.0% | 0.07 | 61.9% | 89.7% | 73.3% | 4.00 | 100.0% | 100.0% | 100.0% | 339 s | 1.214 USD |
| castle | team, final prompts | team, segmented | Opus, medium | 1 | 100.0% | 90.7% | 95.1% | 0.02 | 31.1% | 82.5% | 45.1% | 4.00 | 100.0% | 100.0% | 100.0% | 363 s | 2.459 USD |
| castle | team, final prompts | team, segmented | Sol, medium | 1 | 100.0% | 99.4% | 99.7% | 0.00 | 80.4% | 100.0% | 89.2% | 4.00 | 100.0% | 100.0% | 100.0% | 455 s | 1.018 USD |
| castle | team, final prompts | team, segmented | Neon, medium | 1 | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 951 s | 2.817 USD |
| castle | **all stages** | single agent | **all models** | 4 | 99.8% | 95.8% | 97.7% | 0.01 | 88.7% | 100.0% | 93.6% | 2.25 | 100.0% | 100.0% | 100.0% | 203 s | 0.591 USD |
| castle | **all stages** | team, unsegmented | **all models** | 6 | 82.9% | 84.7% | 83.5% | 0.05 | 33.1% | 90.1% | 45.7% | 8.33 | 100.0% | 100.0% | 100.0% | 132 s | 0.581 USD |
| castle | **all stages** | team, segmented | **all models** | 4 | 99.8% | 96.7% | 98.2% | 0.02 | 68.4% | 93.0% | 76.9% | 3.00 | 100.0% | 100.0% | 100.0% | 527 s | 1.877 USD |
| mine | team, final prompts | team, segmented | Sonnet, high | 1 | 94.8% | 99.0% | 96.9% | 0.08 | 80.0% | 98.5% | 88.3% | 0.00 | 100.0% | 75.0% | 85.7% | 327 s | 1.387 USD |
| mine | **all stages** | team, segmented | **all models** | 1 | 94.8% | 99.0% | 96.9% | 0.08 | 80.0% | 98.5% | 88.3% | 0.00 | 100.0% | 75.0% | 85.7% | 327 s | 1.387 USD |
| tavern | single-pass baseline | single agent | Sonnet, low | 1 | 96.3% | 90.6% | 93.4% | 0.00 | 0.0% | no figure | 0.0% | 23.00 | 100.0% | 75.0% | 85.7% | 20 s | 0.070 USD |
| tavern | single-pass baseline | single agent | Sonnet, medium | 4 | 99.1% | 91.0% | 94.9% | 0.00 | 0.0% | no figure | 0.0% | 22.50 | 75.0% | 75.0% (3) | 64.3% | 34 s | 0.106 USD |
| tavern | single-pass baseline | single agent | Opus, medium | 1 | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 167 s | 0.637 USD |
| tavern | single-pass baseline | single agent | Sonnet, high | 1 | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 75.0% | 85.7% | 143 s | 0.326 USD |
| tavern | single-pass baseline | single agent | Sol, medium | 1 | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 0.00 | 66.7% | 100.0% | 80.0% | 186 s | 0.379 USD |
| tavern | single-pass baseline | single agent | Neon, medium | 1 | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 198 s | 0.559 USD |
| tavern | team, before the prompt fixes | team, unsegmented | Sonnet, high | 1 | 97.2% | 96.3% | 96.7% | 0.01 | 91.8% | 96.1% | 93.9% | 2.00 | 100.0% | 75.0% | 85.7% | 135 s | 0.462 USD |
| tavern | team, after the wall and brief fixes | team, unsegmented | Sonnet, high | 3 | 100.0% | 98.9% | 99.5% | 0.02 | 88.9% | 96.2% | 92.0% | 3.00 | 100.0% | 83.3% | 90.5% | 156 s | 0.504 USD |
| tavern | team, tiles | team, segmented | Sonnet, high | 1 | 100.0% | 100.0% | 100.0% | 0.02 | 100.0% | 95.8% | 97.9% | 0.00 | 100.0% | 75.0% | 85.7% | 246 s | 0.996 USD |
| tavern | **all stages** | single agent | **all models** | 9 | 99.2% | 94.9% | 97.0% | 0.00 | 44.4% | 100.0% (4) | 44.4% | 12.56 | 85.2% | 84.4% (8) | 78.7% | 94 s | 0.266 USD |
| tavern | **all stages** | team, unsegmented | **all models** | 4 | 99.3% | 98.3% | 98.8% | 0.02 | 89.6% | 96.1% | 92.5% | 2.75 | 100.0% | 81.2% | 89.3% | 151 s | 0.494 USD |
| tavern | **all stages** | team, segmented | **all models** | 1 | 100.0% | 100.0% | 100.0% | 0.02 | 100.0% | 95.8% | 97.9% | 0.00 | 100.0% | 75.0% | 85.7% | 246 s | 0.996 USD |

## Each trace

### castle: `65e21fd3fb06439aabc77969d75edce8` (08-castle-sonnet-medium)

![castle, `65e21fd3fb06439aabc77969d75edce8`: the reference and the trace over the map](pictures/65e21fd3fb06439aabc77969d75edce8-9c32fd61523d.webp)

- Portals missing: (17.90, 22.00) to (17.10, 22.00); (15.90, 22.00) to (15.10, 22.00); (9.90, 22.00) to (9.10, 22.00); (7.90, 22.00) to (7.10, 22.00); (11.00, 19.00) to (11.00, 20.00); (15.00, 10.00) to (14.00, 10.00); (14.00, 10.00) to (13.00, 10.00)
- Portals extra: `p-hall` (13.00, 10.00) to (15.00, 10.00)
- Portals blocked: (17.90, 22.00) to (17.10, 22.00), 100.0% covered; (15.90, 22.00) to (15.10, 22.00), 100.0% covered; (9.90, 22.00) to (9.10, 22.00), 100.0% covered; (7.90, 22.00) to (7.10, 22.00), 100.0% covered; (11.00, 19.00) to (11.00, 20.00), 100.0% covered
- Light sources missing: none
- Light sources extra: none

### castle: `ab31cbb7e8534465be44a018929c1eac` (09-castle-opus-medium)

![castle, `ab31cbb7e8534465be44a018929c1eac`: the reference and the trace over the map](pictures/ab31cbb7e8534465be44a018929c1eac-9c32fd61523d.webp)

- Portals missing: (17.90, 22.00) to (17.10, 22.00); (15.90, 22.00) to (15.10, 22.00); (9.90, 22.00) to (9.10, 22.00); (7.90, 22.00) to (7.10, 22.00); (15.00, 10.00) to (14.00, 10.00); (14.00, 10.00) to (13.00, 10.00)
- Portals extra: `door-hall` (13.00, 10.00) to (15.00, 10.00)
- Portals blocked: (17.90, 22.00) to (17.10, 22.00), 100.0% covered; (15.90, 22.00) to (15.10, 22.00), 100.0% covered; (9.90, 22.00) to (9.10, 22.00), 100.0% covered; (7.90, 22.00) to (7.10, 22.00), 100.0% covered
- Light sources missing: none
- Light sources extra: none

### castle: `6f9f55afa4ff48dba2db29477504010c` (11-castle-sol-medium)

![castle, `6f9f55afa4ff48dba2db29477504010c`: the reference and the trace over the map](pictures/6f9f55afa4ff48dba2db29477504010c-9c32fd61523d.webp)

- Portals missing: (11.00, 19.00) to (11.00, 20.00); (15.00, 10.00) to (14.00, 10.00); (14.00, 10.00) to (13.00, 10.00)
- Portals extra: `door-hall` (13.00, 10.00) to (15.00, 10.00); `door-outbuilding` (11.00, 19.10) to (11.00, 19.84)
- Portals blocked: none
- Light sources missing: none
- Light sources extra: none

### castle: `01a4b47be87e4dc9a24f39076b503e8b` (13-castle-neon-medium)

![castle, `01a4b47be87e4dc9a24f39076b503e8b`: the reference and the trace over the map](pictures/01a4b47be87e4dc9a24f39076b503e8b-9c32fd61523d.webp)

- Portals missing: (15.00, 10.00) to (14.00, 10.00); (14.00, 10.00) to (13.00, 10.00)
- Portals extra: `door-hall-south` (13.00, 10.00) to (15.00, 10.00)
- Portals blocked: none
- Light sources missing: none
- Light sources extra: none

### castle: `19161df5924a4abaa2924a7a2bd62494` (castle-1)

![castle, `19161df5924a4abaa2924a7a2bd62494`: the reference and the trace over the map](pictures/19161df5924a4abaa2924a7a2bd62494-9c32fd61523d.webp)

- Portals missing: (17.90, 22.00) to (17.10, 22.00); (15.90, 22.00) to (15.10, 22.00); (9.90, 22.00) to (9.10, 22.00); (7.90, 22.00) to (7.10, 22.00); (11.00, 19.00) to (11.00, 20.00); (15.00, 10.00) to (14.00, 10.00); (14.00, 10.00) to (13.00, 10.00); (3.00, 19.00) to (4.00, 19.00); (21.00, 19.00) to (22.00, 19.00); (21.00, 6.00) to (22.00, 6.00); (3.00, 6.00) to (4.00, 6.00); (6.00, 3.00) to (6.00, 4.00); (19.00, 3.00) to (19.00, 4.00); (19.00, 21.00) to (19.00, 22.00); (6.00, 21.00) to (6.00, 22.00)
- Portals extra: `p-hall-door` (13.00, 10.10) to (15.00, 10.10)
- Portals blocked: (17.90, 22.00) to (17.10, 22.00), 100.0% covered; (15.90, 22.00) to (15.10, 22.00), 100.0% covered; (9.90, 22.00) to (9.10, 22.00), 100.0% covered; (7.90, 22.00) to (7.10, 22.00), 100.0% covered; (11.00, 19.00) to (11.00, 20.00), 100.0% covered; (3.00, 19.00) to (4.00, 19.00), 100.0% covered; (21.00, 19.00) to (22.00, 19.00), 100.0% covered; (21.00, 6.00) to (22.00, 6.00), 100.0% covered; (3.00, 6.00) to (4.00, 6.00), 100.0% covered; (6.00, 3.00) to (6.00, 4.00), 100.0% covered; (19.00, 3.00) to (19.00, 4.00), 100.0% covered; (19.00, 21.00) to (19.00, 22.00), 100.0% covered; (6.00, 21.00) to (6.00, 22.00), 100.0% covered
- Light sources missing: none
- Light sources extra: none

### castle: `f9b20ab940b347e1ad604d45be0e4c15` (castle-2)

![castle, `f9b20ab940b347e1ad604d45be0e4c15`: the reference and the trace over the map](pictures/f9b20ab940b347e1ad604d45be0e4c15-9c32fd61523d.webp)

- Portals missing: (17.90, 22.00) to (17.10, 22.00); (15.90, 22.00) to (15.10, 22.00); (13.01, 22.00) to (11.99, 22.00); (9.90, 22.00) to (9.10, 22.00); (7.90, 22.00) to (7.10, 22.00); (13.01, 21.00) to (11.99, 21.00); (11.00, 19.00) to (11.00, 20.00); (15.00, 10.00) to (14.00, 10.00); (14.00, 10.00) to (13.00, 10.00); (3.00, 19.00) to (4.00, 19.00); (21.00, 19.00) to (22.00, 19.00); (21.00, 6.00) to (22.00, 6.00); (3.00, 6.00) to (4.00, 6.00); (6.00, 3.00) to (6.00, 4.00); (19.00, 3.00) to (19.00, 4.00); (19.00, 21.00) to (19.00, 22.00); (6.00, 21.00) to (6.00, 22.00)
- Portals extra: `hall-door` (13.00, 10.05) to (15.00, 10.05); `south-gate` (12.00, 21.50) to (13.00, 21.50)
- Portals blocked: (11.00, 19.00) to (11.00, 20.00), 100.0% covered; (3.00, 19.00) to (4.00, 19.00), 100.0% covered; (21.00, 19.00) to (22.00, 19.00), 100.0% covered; (21.00, 6.00) to (22.00, 6.00), 100.0% covered; (3.00, 6.00) to (4.00, 6.00), 100.0% covered; (6.00, 3.00) to (6.00, 4.00), 100.0% covered; (19.00, 3.00) to (19.00, 4.00), 100.0% covered; (19.00, 21.00) to (19.00, 22.00), 100.0% covered; (6.00, 21.00) to (6.00, 22.00), 100.0% covered
- Light sources missing: none
- Light sources extra: none

### castle: `8b35946a789046e1bc2a597289b610e4` (castle-3)

![castle, `8b35946a789046e1bc2a597289b610e4`: the reference and the trace over the map](pictures/8b35946a789046e1bc2a597289b610e4-9c32fd61523d.webp)

- Portals missing: (17.90, 22.00) to (17.10, 22.00); (15.90, 22.00) to (15.10, 22.00); (13.01, 22.00) to (11.99, 22.00); (9.90, 22.00) to (9.10, 22.00); (7.90, 22.00) to (7.10, 22.00); (13.01, 21.00) to (11.99, 21.00); (15.00, 10.00) to (14.00, 10.00); (14.00, 10.00) to (13.00, 10.00); (3.00, 19.00) to (4.00, 19.00); (21.00, 19.00) to (22.00, 19.00); (21.00, 6.00) to (22.00, 6.00); (3.00, 6.00) to (4.00, 6.00); (6.00, 3.00) to (6.00, 4.00); (19.00, 3.00) to (19.00, 4.00); (19.00, 21.00) to (19.00, 22.00); (6.00, 21.00) to (6.00, 22.00)
- Portals extra: `hall-door` (13.00, 10.05) to (15.00, 10.05); `south-gate` (12.00, 21.55) to (13.00, 21.55)
- Portals blocked: (3.00, 19.00) to (4.00, 19.00), 100.0% covered; (21.00, 19.00) to (22.00, 19.00), 100.0% covered; (21.00, 6.00) to (22.00, 6.00), 100.0% covered; (3.00, 6.00) to (4.00, 6.00), 100.0% covered; (6.00, 3.00) to (6.00, 4.00), 100.0% covered; (19.00, 3.00) to (19.00, 4.00), 100.0% covered; (19.00, 21.00) to (19.00, 22.00), 100.0% covered; (6.00, 21.00) to (6.00, 22.00), 100.0% covered
- Light sources missing: none
- Light sources extra: none

### castle: `a0a45971ae8c418fa8f78fba99e76a10`

![castle, `a0a45971ae8c418fa8f78fba99e76a10`: the reference and the trace over the map](pictures/a0a45971ae8c418fa8f78fba99e76a10-9c32fd61523d.webp)

- Portals missing: (17.90, 22.00) to (17.10, 22.00); (15.90, 22.00) to (15.10, 22.00); (9.90, 22.00) to (9.10, 22.00); (7.90, 22.00) to (7.10, 22.00); (15.00, 10.00) to (14.00, 10.00); (14.00, 10.00) to (13.00, 10.00)
- Portals extra: `p-hall` (13.10, 10.10) to (15.00, 10.10)
- Portals blocked: (17.90, 22.00) to (17.10, 22.00), 100.0% covered; (15.90, 22.00) to (15.10, 22.00), 100.0% covered; (9.90, 22.00) to (9.10, 22.00), 100.0% covered; (7.90, 22.00) to (7.10, 22.00), 100.0% covered
- Light sources missing: none
- Light sources extra: none

### castle: `099531afeaa04b359202134350c719da`

![castle, `099531afeaa04b359202134350c719da`: the reference and the trace over the map](pictures/099531afeaa04b359202134350c719da-9c32fd61523d.webp)

- Portals missing: (17.90, 22.00) to (17.10, 22.00); (15.90, 22.00) to (15.10, 22.00); (9.90, 22.00) to (9.10, 22.00); (7.90, 22.00) to (7.10, 22.00); (15.00, 10.00) to (14.00, 10.00); (14.00, 10.00) to (13.00, 10.00); (3.00, 19.00) to (4.00, 19.00); (21.00, 19.00) to (22.00, 19.00); (21.00, 6.00) to (22.00, 6.00); (3.00, 6.00) to (4.00, 6.00); (6.00, 3.00) to (6.00, 4.00); (19.00, 3.00) to (19.00, 4.00); (19.00, 21.00) to (19.00, 22.00); (6.00, 21.00) to (6.00, 22.00)
- Portals extra: `hall-door` (13.00, 10.10) to (15.00, 10.10)
- Portals blocked: (17.90, 22.00) to (17.10, 22.00), 100.0% covered; (15.90, 22.00) to (15.10, 22.00), 100.0% covered; (9.90, 22.00) to (9.10, 22.00), 100.0% covered; (7.90, 22.00) to (7.10, 22.00), 100.0% covered
- Light sources missing: none
- Light sources extra: none

### castle: `20bd6e77eed84b1e9bdd35720b37287b`

![castle, `20bd6e77eed84b1e9bdd35720b37287b`: the reference and the trace over the map](pictures/20bd6e77eed84b1e9bdd35720b37287b-9c32fd61523d.webp)

- Portals missing: (17.90, 22.00) to (17.10, 22.00); (15.90, 22.00) to (15.10, 22.00); (9.90, 22.00) to (9.10, 22.00); (7.90, 22.00) to (7.10, 22.00); (11.00, 19.00) to (11.00, 20.00); (15.00, 10.00) to (14.00, 10.00); (14.00, 10.00) to (13.00, 10.00); (3.00, 19.00) to (4.00, 19.00); (21.00, 19.00) to (22.00, 19.00); (21.00, 6.00) to (22.00, 6.00); (3.00, 6.00) to (4.00, 6.00); (6.00, 3.00) to (6.00, 4.00); (19.00, 3.00) to (19.00, 4.00); (19.00, 21.00) to (19.00, 22.00); (6.00, 21.00) to (6.00, 22.00)
- Portals extra: `bld-door` (11.10, 19.20) to (11.10, 19.90); `hall-door` (13.00, 10.00) to (15.00, 10.00)
- Portals blocked: (17.90, 22.00) to (17.10, 22.00), 100.0% covered; (15.90, 22.00) to (15.10, 22.00), 100.0% covered; (9.90, 22.00) to (9.10, 22.00), 100.0% covered; (7.90, 22.00) to (7.10, 22.00), 100.0% covered; (3.00, 19.00) to (4.00, 19.00), 100.0% covered; (21.00, 19.00) to (22.00, 19.00), 100.0% covered; (21.00, 6.00) to (22.00, 6.00), 100.0% covered; (3.00, 6.00) to (4.00, 6.00), 100.0% covered; (6.00, 3.00) to (6.00, 4.00), 100.0% covered; (19.00, 3.00) to (19.00, 4.00), 100.0% covered; (19.00, 21.00) to (19.00, 22.00), 100.0% covered; (6.00, 21.00) to (6.00, 22.00), 100.0% covered
- Light sources missing: none
- Light sources extra: none

### castle: `1b4dda2836b44013a83cad64595899c4` (castle-seg-1)

![castle, `1b4dda2836b44013a83cad64595899c4`: the reference and the trace over the map](pictures/1b4dda2836b44013a83cad64595899c4-9c32fd61523d.webp)

- Portals missing: (17.90, 22.00) to (17.10, 22.00); (15.90, 22.00) to (15.10, 22.00); (9.90, 22.00) to (9.10, 22.00); (7.90, 22.00) to (7.10, 22.00); (3.00, 6.00) to (4.00, 6.00); (6.00, 3.00) to (6.00, 4.00); (19.00, 3.00) to (19.00, 4.00); (6.00, 21.00) to (6.00, 22.00)
- Portals extra: `twr-west-walk` (19.25, 2.98) to (19.27, 4.10); `p-sw-tower` (5.87, 20.97) to (5.87, 22.23)
- Portals blocked: (17.90, 22.00) to (17.10, 22.00), 100.0% covered; (15.90, 22.00) to (15.10, 22.00), 100.0% covered; (9.90, 22.00) to (9.10, 22.00), 100.0% covered; (7.90, 22.00) to (7.10, 22.00), 100.0% covered
- Light sources missing: none
- Light sources extra: none

### castle: `365356368001458cabc9f6bf29403dd2` (castle-seg-opus)

![castle, `365356368001458cabc9f6bf29403dd2`: the reference and the trace over the map](pictures/365356368001458cabc9f6bf29403dd2-9c32fd61523d.webp)

- Portals missing: (17.90, 22.00) to (17.10, 22.00); (15.90, 22.00) to (15.10, 22.00); (9.90, 22.00) to (9.10, 22.00); (7.90, 22.00) to (7.10, 22.00); (15.00, 10.00) to (14.00, 10.00); (14.00, 10.00) to (13.00, 10.00); (3.00, 19.00) to (4.00, 19.00); (21.00, 19.00) to (22.00, 19.00); (21.00, 6.00) to (22.00, 6.00); (3.00, 6.00) to (4.00, 6.00); (6.00, 3.00) to (6.00, 4.00); (19.00, 3.00) to (19.00, 4.00); (19.00, 21.00) to (19.00, 22.00); (6.00, 21.00) to (6.00, 22.00)
- Portals extra: `hall-door-s` (13.00, 10.05) to (14.95, 10.05); `t25-tent-flap` (17.50, 18.00) to (18.50, 18.00)
- Portals blocked: (17.90, 22.00) to (17.10, 22.00), 100.0% covered; (15.90, 22.00) to (15.10, 22.00), 100.0% covered; (9.90, 22.00) to (9.10, 22.00), 100.0% covered; (7.90, 22.00) to (7.10, 22.00), 100.0% covered
- Light sources missing: none
- Light sources extra: none

### castle: `8ee54db9df0d48cd8d6b38393cf5d4ce` (castle-seg-sol)

![castle, `8ee54db9df0d48cd8d6b38393cf5d4ce`: the reference and the trace over the map](pictures/8ee54db9df0d48cd8d6b38393cf5d4ce-9c32fd61523d.webp)

- Portals missing: (17.90, 22.00) to (17.10, 22.00); (15.90, 22.00) to (15.10, 22.00); (9.90, 22.00) to (9.10, 22.00); (7.90, 22.00) to (7.10, 22.00); (11.00, 19.00) to (11.00, 20.00); (15.00, 10.00) to (14.00, 10.00); (14.00, 10.00) to (13.00, 10.00)
- Portals extra: `outbuilding-east-door` (11.00, 19.09) to (11.00, 19.83); `hall-south-full-threshold` (13.04, 10.00) to (14.96, 10.00)
- Portals blocked: (17.90, 22.00) to (17.10, 22.00), 100.0% covered; (15.90, 22.00) to (15.10, 22.00), 100.0% covered; (9.90, 22.00) to (9.10, 22.00), 100.0% covered; (7.90, 22.00) to (7.10, 22.00), 100.0% covered
- Light sources missing: none
- Light sources extra: none

### castle: `cdde923c3b964daf92ba15bfa134fb58` (castle-seg-neon)

![castle, `cdde923c3b964daf92ba15bfa134fb58`: the reference and the trace over the map](pictures/cdde923c3b964daf92ba15bfa134fb58-9c32fd61523d.webp)

- Portals missing: (15.00, 10.00) to (14.00, 10.00); (14.00, 10.00) to (13.00, 10.00)
- Portals extra: `hall-s-door` (13.00, 10.00) to (15.00, 10.00)
- Portals blocked: none
- Light sources missing: none
- Light sources extra: none

### mine: `3a055bc096fc4ebb99c0d63b27fd9ca5` (mine-seg-1)

![mine, `3a055bc096fc4ebb99c0d63b27fd9ca5`: the reference and the trace over the map](pictures/3a055bc096fc4ebb99c0d63b27fd9ca5-1950f86dc698.webp)

- Portals missing: (10.00, 5.00) to (12.00, 5.00); (7.32, 14.55) to (8.08, 15.20); (0.10, 3.05) to (0.10, 4.05)
- Portals extra: `gate-top` (9.70, 4.95) to (12.05, 5.00); `door-sw` (7.45, 14.63) to (8.00, 15.10)
- Portals blocked: none
- Light sources missing: none
- Light sources extra: `brazier-a` (14.46, 8.60); `brazier-se` (13.90, 23.10)

### tavern: `2e57ad68c01147cfb5c6b79c567c1ae5` (01-sample-sonnet)

![tavern, `2e57ad68c01147cfb5c6b79c567c1ae5`: the reference and the trace over the map](pictures/2e57ad68c01147cfb5c6b79c567c1ae5-0d9cb01c217e.webp)

- Portals missing: (12.00, 4.00) to (12.00, 5.00); (12.00, 7.00) to (12.00, 8.00); (12.00, 10.00) to (12.00, 11.00); (11.00, 11.00) to (11.00, 10.00); (11.00, 8.00) to (11.00, 7.00); (11.00, 5.00) to (11.00, 4.00); (18.88, 20.00) to (18.12, 20.00); (15.88, 20.00) to (15.12, 20.00); (12.99, 20.00) to (10.01, 20.00); (7.88, 20.00) to (7.12, 20.00); (5.00, 18.88) to (5.00, 18.12); (5.00, 16.88) to (5.00, 16.12); (6.23, 13.77) to (6.77, 13.23); (8.00, 10.88) to (8.00, 10.12); (8.00, 7.88) to (8.00, 7.12); (8.00, 4.88) to (8.00, 4.12); (11.00, 3.00) to (12.00, 3.00); (15.00, 4.12) to (15.00, 4.88); (15.00, 6.12) to (15.00, 6.88); (18.12, 8.00) to (18.88, 8.00); (21.00, 9.12) to (21.00, 9.88); (21.00, 13.12) to (21.00, 13.88); (21.00, 16.12) to (21.00, 16.88)
- Portals extra: none
- Portals blocked: (12.00, 4.00) to (12.00, 5.00), 100.0% covered; (12.00, 7.00) to (12.00, 8.00), 100.0% covered; (12.00, 10.00) to (12.00, 11.00), 100.0% covered; (11.00, 11.00) to (11.00, 10.00), 100.0% covered; (11.00, 8.00) to (11.00, 7.00), 100.0% covered; (11.00, 5.00) to (11.00, 4.00), 100.0% covered; (18.88, 20.00) to (18.12, 20.00), 100.0% covered; (15.88, 20.00) to (15.12, 20.00), 100.0% covered; (12.99, 20.00) to (10.01, 20.00), 100.0% covered; (7.88, 20.00) to (7.12, 20.00), 100.0% covered; (5.00, 18.88) to (5.00, 18.12), 100.0% covered; (5.00, 16.88) to (5.00, 16.12), 100.0% covered; (6.23, 13.77) to (6.77, 13.23), 100.0% covered; (8.00, 10.88) to (8.00, 10.12), 100.0% covered; (8.00, 7.88) to (8.00, 7.12), 100.0% covered; (8.00, 4.88) to (8.00, 4.12), 100.0% covered; (11.00, 3.00) to (12.00, 3.00), 100.0% covered; (15.00, 4.12) to (15.00, 4.88), 100.0% covered; (15.00, 6.12) to (15.00, 6.88), 100.0% covered; (18.12, 8.00) to (18.88, 8.00), 100.0% covered; (21.00, 9.12) to (21.00, 9.88), 100.0% covered; (21.00, 13.12) to (21.00, 13.88), 100.0% covered; (21.00, 16.12) to (21.00, 16.88), 100.0% covered
- Light sources missing: none
- Light sources extra: `l3` (16.00, 8.40); `l4` (16.00, 11.80)

### tavern: `ac70d4fb1a124f349c7574091b786e53` (02-sample-sonnet-medium)

![tavern, `ac70d4fb1a124f349c7574091b786e53`: the reference and the trace over the map](pictures/ac70d4fb1a124f349c7574091b786e53-0d9cb01c217e.webp)

- Portals missing: (12.00, 4.00) to (12.00, 5.00); (12.00, 7.00) to (12.00, 8.00); (12.00, 10.00) to (12.00, 11.00); (11.00, 11.00) to (11.00, 10.00); (11.00, 8.00) to (11.00, 7.00); (11.00, 5.00) to (11.00, 4.00); (18.88, 20.00) to (18.12, 20.00); (15.88, 20.00) to (15.12, 20.00); (12.99, 20.00) to (10.01, 20.00); (7.88, 20.00) to (7.12, 20.00); (5.00, 18.88) to (5.00, 18.12); (5.00, 16.88) to (5.00, 16.12); (6.23, 13.77) to (6.77, 13.23); (8.00, 10.88) to (8.00, 10.12); (8.00, 7.88) to (8.00, 7.12); (8.00, 4.88) to (8.00, 4.12); (11.00, 3.00) to (12.00, 3.00); (15.00, 4.12) to (15.00, 4.88); (15.00, 6.12) to (15.00, 6.88); (18.12, 8.00) to (18.88, 8.00); (21.00, 9.12) to (21.00, 9.88); (21.00, 13.12) to (21.00, 13.88); (21.00, 16.12) to (21.00, 16.88)
- Portals extra: none
- Portals blocked: (12.00, 4.00) to (12.00, 5.00), 100.0% covered; (12.00, 7.00) to (12.00, 8.00), 100.0% covered; (12.00, 10.00) to (12.00, 11.00), 100.0% covered; (11.00, 11.00) to (11.00, 10.00), 100.0% covered; (11.00, 8.00) to (11.00, 7.00), 100.0% covered; (11.00, 5.00) to (11.00, 4.00), 100.0% covered; (18.88, 20.00) to (18.12, 20.00), 100.0% covered; (15.88, 20.00) to (15.12, 20.00), 100.0% covered; (12.99, 20.00) to (10.01, 20.00), 100.0% covered; (7.88, 20.00) to (7.12, 20.00), 100.0% covered; (5.00, 18.88) to (5.00, 18.12), 100.0% covered; (5.00, 16.88) to (5.00, 16.12), 100.0% covered; (6.23, 13.77) to (6.77, 13.23), 100.0% covered; (8.00, 10.88) to (8.00, 10.12), 100.0% covered; (8.00, 7.88) to (8.00, 7.12), 100.0% covered; (8.00, 4.88) to (8.00, 4.12), 100.0% covered; (11.00, 3.00) to (12.00, 3.00), 100.0% covered; (15.00, 4.12) to (15.00, 4.88), 100.0% covered; (15.00, 6.12) to (15.00, 6.88), 100.0% covered; (18.12, 8.00) to (18.88, 8.00), 100.0% covered; (21.00, 9.12) to (21.00, 9.88), 100.0% covered; (21.00, 13.12) to (21.00, 13.88), 100.0% covered; (21.00, 16.12) to (21.00, 16.88), 100.0% covered
- Light sources missing: none
- Light sources extra: `l1` (16.00, 8.40); `l3` (16.00, 11.70)

### tavern: `e3b3e892b27c4001b15f56196085e544` (03-sample-sonnet-look-first)

![tavern, `e3b3e892b27c4001b15f56196085e544`: the reference and the trace over the map](pictures/e3b3e892b27c4001b15f56196085e544-0d9cb01c217e.webp)

- Portals missing: (12.00, 4.00) to (12.00, 5.00); (12.00, 7.00) to (12.00, 8.00); (12.00, 10.00) to (12.00, 11.00); (11.00, 11.00) to (11.00, 10.00); (11.00, 8.00) to (11.00, 7.00); (11.00, 5.00) to (11.00, 4.00); (18.88, 20.00) to (18.12, 20.00); (15.88, 20.00) to (15.12, 20.00); (12.99, 20.00) to (10.01, 20.00); (7.88, 20.00) to (7.12, 20.00); (5.00, 18.88) to (5.00, 18.12); (5.00, 16.88) to (5.00, 16.12); (6.23, 13.77) to (6.77, 13.23); (8.00, 10.88) to (8.00, 10.12); (8.00, 7.88) to (8.00, 7.12); (8.00, 4.88) to (8.00, 4.12); (11.00, 3.00) to (12.00, 3.00); (15.00, 4.12) to (15.00, 4.88); (15.00, 6.12) to (15.00, 6.88); (18.12, 8.00) to (18.88, 8.00); (21.00, 9.12) to (21.00, 9.88); (21.00, 13.12) to (21.00, 13.88); (21.00, 16.12) to (21.00, 16.88)
- Portals extra: none
- Portals blocked: (12.00, 4.00) to (12.00, 5.00), 100.0% covered; (12.00, 7.00) to (12.00, 8.00), 100.0% covered; (12.00, 10.00) to (12.00, 11.00), 100.0% covered; (11.00, 11.00) to (11.00, 10.00), 100.0% covered; (11.00, 8.00) to (11.00, 7.00), 100.0% covered; (11.00, 5.00) to (11.00, 4.00), 100.0% covered; (18.88, 20.00) to (18.12, 20.00), 100.0% covered; (15.88, 20.00) to (15.12, 20.00), 100.0% covered; (12.99, 20.00) to (10.01, 20.00), 100.0% covered; (7.88, 20.00) to (7.12, 20.00), 100.0% covered; (5.00, 18.88) to (5.00, 18.12), 100.0% covered; (5.00, 16.88) to (5.00, 16.12), 100.0% covered; (6.23, 13.77) to (6.77, 13.23), 100.0% covered; (8.00, 10.88) to (8.00, 10.12), 100.0% covered; (8.00, 7.88) to (8.00, 7.12), 100.0% covered; (8.00, 4.88) to (8.00, 4.12), 100.0% covered; (15.00, 4.12) to (15.00, 4.88), 100.0% covered; (15.00, 6.12) to (15.00, 6.88), 100.0% covered; (18.12, 8.00) to (18.88, 8.00), 100.0% covered; (21.00, 9.12) to (21.00, 9.88), 100.0% covered; (21.00, 13.12) to (21.00, 13.88), 100.0% covered; (21.00, 16.12) to (21.00, 16.88), 100.0% covered
- Light sources missing: none
- Light sources extra: `l2` (16.00, 8.40); `l3` (16.00, 11.70)

### tavern: `2a133c44d7bc492c81bc2645d296dfc8` (04-sample-sonnet-limits)

![tavern, `2a133c44d7bc492c81bc2645d296dfc8`: the reference and the trace over the map](pictures/2a133c44d7bc492c81bc2645d296dfc8-0d9cb01c217e.webp)

- Portals missing: (12.00, 4.00) to (12.00, 5.00); (12.00, 7.00) to (12.00, 8.00); (12.00, 10.00) to (12.00, 11.00); (11.00, 11.00) to (11.00, 10.00); (11.00, 8.00) to (11.00, 7.00); (11.00, 5.00) to (11.00, 4.00); (18.88, 20.00) to (18.12, 20.00); (15.88, 20.00) to (15.12, 20.00); (12.99, 20.00) to (10.01, 20.00); (7.88, 20.00) to (7.12, 20.00); (5.00, 18.88) to (5.00, 18.12); (5.00, 16.88) to (5.00, 16.12); (6.23, 13.77) to (6.77, 13.23); (8.00, 10.88) to (8.00, 10.12); (8.00, 7.88) to (8.00, 7.12); (8.00, 4.88) to (8.00, 4.12); (11.00, 3.00) to (12.00, 3.00); (15.00, 4.12) to (15.00, 4.88); (15.00, 6.12) to (15.00, 6.88); (18.12, 8.00) to (18.88, 8.00); (21.00, 9.12) to (21.00, 9.88); (21.00, 13.12) to (21.00, 13.88); (21.00, 16.12) to (21.00, 16.88)
- Portals extra: none
- Portals blocked: (12.00, 4.00) to (12.00, 5.00), 100.0% covered; (12.00, 7.00) to (12.00, 8.00), 100.0% covered; (12.00, 10.00) to (12.00, 11.00), 100.0% covered; (11.00, 11.00) to (11.00, 10.00), 100.0% covered; (11.00, 8.00) to (11.00, 7.00), 100.0% covered; (11.00, 5.00) to (11.00, 4.00), 100.0% covered; (18.88, 20.00) to (18.12, 20.00), 100.0% covered; (15.88, 20.00) to (15.12, 20.00), 100.0% covered; (12.99, 20.00) to (10.01, 20.00), 100.0% covered; (7.88, 20.00) to (7.12, 20.00), 100.0% covered; (5.00, 18.88) to (5.00, 18.12), 100.0% covered; (5.00, 16.88) to (5.00, 16.12), 100.0% covered; (6.23, 13.77) to (6.77, 13.23), 100.0% covered; (8.00, 10.88) to (8.00, 10.12), 100.0% covered; (8.00, 7.88) to (8.00, 7.12), 100.0% covered; (8.00, 4.88) to (8.00, 4.12), 100.0% covered; (11.00, 3.00) to (12.00, 3.00), 100.0% covered; (15.00, 4.12) to (15.00, 4.88), 100.0% covered; (15.00, 6.12) to (15.00, 6.88), 100.0% covered; (18.12, 8.00) to (18.88, 8.00), 100.0% covered; (21.00, 9.12) to (21.00, 9.88), 100.0% covered; (21.00, 13.12) to (21.00, 13.88), 100.0% covered; (21.00, 16.12) to (21.00, 16.88), 100.0% covered
- Light sources missing: (17.48, 12.37); (11.60, 8.99); (9.47, 19.60); (17.51, 19.60); (19.95, 9.04); (13.95, 12.97)
- Light sources extra: none

### tavern: `34ebcc15e01f4932a39aec3c62329768` (05-sample-sonnet-no-hurry)

![tavern, `34ebcc15e01f4932a39aec3c62329768`: the reference and the trace over the map](pictures/34ebcc15e01f4932a39aec3c62329768-0d9cb01c217e.webp)

- Portals missing: (12.00, 4.00) to (12.00, 5.00); (12.00, 7.00) to (12.00, 8.00); (12.00, 10.00) to (12.00, 11.00); (11.00, 11.00) to (11.00, 10.00); (11.00, 8.00) to (11.00, 7.00); (11.00, 5.00) to (11.00, 4.00); (18.88, 20.00) to (18.12, 20.00); (15.88, 20.00) to (15.12, 20.00); (12.99, 20.00) to (10.01, 20.00); (7.88, 20.00) to (7.12, 20.00); (5.00, 18.88) to (5.00, 18.12); (5.00, 16.88) to (5.00, 16.12); (6.23, 13.77) to (6.77, 13.23); (8.00, 10.88) to (8.00, 10.12); (8.00, 7.88) to (8.00, 7.12); (8.00, 4.88) to (8.00, 4.12); (11.00, 3.00) to (12.00, 3.00); (15.00, 4.12) to (15.00, 4.88); (15.00, 6.12) to (15.00, 6.88); (18.12, 8.00) to (18.88, 8.00); (21.00, 9.12) to (21.00, 9.88); (21.00, 13.12) to (21.00, 13.88); (21.00, 16.12) to (21.00, 16.88)
- Portals extra: none
- Portals blocked: (12.00, 4.00) to (12.00, 5.00), 100.0% covered; (12.00, 7.00) to (12.00, 8.00), 100.0% covered; (12.00, 10.00) to (12.00, 11.00), 100.0% covered; (11.00, 11.00) to (11.00, 10.00), 100.0% covered; (11.00, 8.00) to (11.00, 7.00), 100.0% covered; (11.00, 5.00) to (11.00, 4.00), 100.0% covered; (18.88, 20.00) to (18.12, 20.00), 100.0% covered; (15.88, 20.00) to (15.12, 20.00), 100.0% covered; (12.99, 20.00) to (10.01, 20.00), 100.0% covered; (7.88, 20.00) to (7.12, 20.00), 100.0% covered; (5.00, 18.88) to (5.00, 18.12), 100.0% covered; (5.00, 16.88) to (5.00, 16.12), 100.0% covered; (6.23, 13.77) to (6.77, 13.23), 100.0% covered; (8.00, 10.88) to (8.00, 10.12), 100.0% covered; (8.00, 7.88) to (8.00, 7.12), 100.0% covered; (8.00, 4.88) to (8.00, 4.12), 100.0% covered; (15.00, 4.12) to (15.00, 4.88), 100.0% covered; (15.00, 6.12) to (15.00, 6.88), 100.0% covered; (18.12, 8.00) to (18.88, 8.00), 100.0% covered; (21.00, 9.12) to (21.00, 9.88), 100.0% covered; (21.00, 13.12) to (21.00, 13.88), 100.0% covered; (21.00, 16.12) to (21.00, 16.88), 100.0% covered
- Light sources missing: none
- Light sources extra: `l2` (16.00, 8.40); `l3` (16.00, 11.80)

### tavern: `d83bac5cba62468aa0ae22c23152223d` (06-sample-opus-medium)

![tavern, `d83bac5cba62468aa0ae22c23152223d`: the reference and the trace over the map](pictures/d83bac5cba62468aa0ae22c23152223d-0d9cb01c217e.webp)

- Portals missing: none
- Portals extra: none
- Portals blocked: none
- Light sources missing: none
- Light sources extra: none

### tavern: `e93220e13b83459da22e52eecd86f201` (07-sample-sonnet-high)

![tavern, `e93220e13b83459da22e52eecd86f201`: the reference and the trace over the map](pictures/e93220e13b83459da22e52eecd86f201-0d9cb01c217e.webp)

- Portals missing: none
- Portals extra: none
- Portals blocked: none
- Light sources missing: none
- Light sources extra: `l2` (16.05, 8.40); `l3` (16.05, 11.75)

### tavern: `62fdc85f0b1e43d2979535322b4c0678` (10-sample-sol-medium)

![tavern, `62fdc85f0b1e43d2979535322b4c0678`: the reference and the trace over the map](pictures/62fdc85f0b1e43d2979535322b4c0678-0d9cb01c217e.webp)

- Portals missing: none
- Portals extra: none
- Portals blocked: none
- Light sources missing: (19.95, 9.04); (13.95, 12.97)
- Light sources extra: none

### tavern: `2f5266d06ed14a83b7fcdf35ee13f56c` (12-sample-neon-medium)

![tavern, `2f5266d06ed14a83b7fcdf35ee13f56c`: the reference and the trace over the map](pictures/2f5266d06ed14a83b7fcdf35ee13f56c-0d9cb01c217e.webp)

- Portals missing: (18.88, 20.00) to (18.12, 20.00); (15.88, 20.00) to (15.12, 20.00); (7.88, 20.00) to (7.12, 20.00); (5.00, 18.88) to (5.00, 18.12); (5.00, 16.88) to (5.00, 16.12); (6.23, 13.77) to (6.77, 13.23); (8.00, 10.88) to (8.00, 10.12); (8.00, 7.88) to (8.00, 7.12); (8.00, 4.88) to (8.00, 4.12); (15.00, 4.12) to (15.00, 4.88); (15.00, 6.12) to (15.00, 6.88); (18.12, 8.00) to (18.88, 8.00); (21.00, 9.12) to (21.00, 9.88); (21.00, 13.12) to (21.00, 13.88); (21.00, 16.12) to (21.00, 16.88)
- Portals extra: `win-nw1` (8.00, 4.00) to (8.00, 5.00); `win-nw2` (8.00, 7.00) to (8.00, 8.00); `win-nw3` (8.00, 10.00) to (8.00, 11.00); `win-ne1` (15.00, 4.00) to (15.00, 5.00); `win-ne2` (15.00, 6.00) to (15.00, 7.00); `win-kn` (18.00, 8.00) to (19.00, 8.00); `win-ke` (21.00, 9.00) to (21.00, 10.00); `win-e1` (21.00, 13.00) to (21.00, 14.00); `win-e2` (21.00, 16.00) to (21.00, 17.00); `win-s1` (7.00, 20.00) to (8.00, 20.00); `win-s2` (15.00, 20.00) to (16.00, 20.00); `win-s3` (18.00, 20.00) to (19.00, 20.00); `win-w1` (5.00, 16.00) to (5.00, 17.00); `win-w2` (5.00, 18.00) to (5.00, 19.00); `win-diag` (6.85, 13.15) to (6.15, 13.85)
- Portals blocked: none
- Light sources missing: none
- Light sources extra: none

### tavern: `edcdf6477717439e845c804ef8d84a5b` (tavern-1)

![tavern, `edcdf6477717439e845c804ef8d84a5b`: the reference and the trace over the map](pictures/edcdf6477717439e845c804ef8d84a5b-0d9cb01c217e.webp)

- Portals missing: (12.99, 20.00) to (10.01, 20.00); (11.00, 3.00) to (12.00, 3.00); (21.00, 16.12) to (21.00, 16.88)
- Portals extra: `p-w5-d2` (11.50, 20.00) to (10.10, 20.00); `p-w5-d1` (12.90, 20.00) to (11.50, 20.00); `p-w12-gap` (19.30, 12.00) to (20.00, 12.00)
- Portals blocked: (11.00, 3.00) to (12.00, 3.00), 100.0% covered; (21.00, 16.12) to (21.00, 16.88), 100.0% covered
- Light sources missing: none
- Light sources extra: `lamp-e1` (16.00, 8.35); `lamp-e2` (16.00, 11.75)

### tavern: `13b9d9cf1a4c401c8ec7dd1b93c2b92d`

![tavern, `13b9d9cf1a4c401c8ec7dd1b93c2b92d`: the reference and the trace over the map](pictures/13b9d9cf1a4c401c8ec7dd1b93c2b92d-0d9cb01c217e.webp)

- Portals missing: (6.23, 13.77) to (6.77, 13.23); (8.00, 10.88) to (8.00, 10.12); (8.00, 7.88) to (8.00, 7.12); (8.00, 4.88) to (8.00, 4.12); (15.00, 4.12) to (15.00, 4.88); (15.00, 6.12) to (15.00, 6.88)
- Portals extra: `p-diag` (6.70, 13.30) to (6.30, 13.70)
- Portals blocked: (8.00, 10.88) to (8.00, 10.12), 100.0% covered; (8.00, 7.88) to (8.00, 7.12), 100.0% covered; (8.00, 4.88) to (8.00, 4.12), 100.0% covered; (15.00, 4.12) to (15.00, 4.88), 100.0% covered; (15.00, 6.12) to (15.00, 6.88), 100.0% covered
- Light sources missing: none
- Light sources extra: `lamp-alcove-n` (16.40, 8.60); `lamp-alcove-s` (16.40, 11.80)

### tavern: `46d5471f31624c90a6fcf451fb5b52cd`

![tavern, `46d5471f31624c90a6fcf451fb5b52cd`: the reference and the trace over the map](pictures/46d5471f31624c90a6fcf451fb5b52cd-0d9cb01c217e.webp)

- Portals missing: none
- Portals extra: `p-e-door` (19.40, 12.05) to (20.10, 12.05); `p-alcove` (17.05, 9.10) to (17.05, 10.20)
- Portals blocked: none
- Light sources missing: none
- Light sources extra: none

### tavern: `ff4cb88a3b92456b932889a38f9ac3cd`

![tavern, `ff4cb88a3b92456b932889a38f9ac3cd`: the reference and the trace over the map](pictures/ff4cb88a3b92456b932889a38f9ac3cd-0d9cb01c217e.webp)

- Portals missing: (6.23, 13.77) to (6.77, 13.23); (8.00, 10.88) to (8.00, 10.12); (8.00, 7.88) to (8.00, 7.12); (8.00, 4.88) to (8.00, 4.12); (11.00, 3.00) to (12.00, 3.00); (18.12, 8.00) to (18.88, 8.00)
- Portals extra: `p-D3` (6.20, 13.80) to (6.60, 13.40); `p-h` (19.50, 12.00) to (20.00, 12.00); `p-t` (18.40, 8.00) to (19.00, 8.00)
- Portals blocked: (8.00, 10.88) to (8.00, 10.12), 100.0% covered; (8.00, 7.88) to (8.00, 7.12), 100.0% covered; (8.00, 4.88) to (8.00, 4.12), 100.0% covered; (11.00, 3.00) to (12.00, 3.00), 100.0% covered
- Light sources missing: none
- Light sources extra: `l2` (16.00, 8.60); `l3` (16.00, 11.90)

### tavern: `debcf30090ab4037a015fb3a6b7ce05a` (tavern-seg-1)

![tavern, `debcf30090ab4037a015fb3a6b7ce05a`: the reference and the trace over the map](pictures/debcf30090ab4037a015fb3a6b7ce05a-0d9cb01c217e.webp)

- Portals missing: (12.00, 10.00) to (12.00, 11.00); (11.00, 11.00) to (11.00, 10.00); (12.99, 20.00) to (10.01, 20.00); (21.00, 16.12) to (21.00, 16.88)
- Portals extra: `door-e-c` (11.00, 10.20) to (11.00, 10.90); `door-f-c` (12.00, 10.20) to (12.00, 10.90); `door-s` (19.10, 12.07) to (20.00, 12.05); `door-s1` (10.10, 20.00) to (11.55, 20.00); `door-s2` (11.55, 20.00) to (12.95, 20.00); `win-e` (21.07, 16.00) to (21.07, 17.00)
- Portals blocked: none
- Light sources missing: none
- Light sources extra: `lamp-2` (16.00, 8.30); `lamp-3` (16.00, 11.70)

## Skipped files

None.
