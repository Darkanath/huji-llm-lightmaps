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
| picture settings, SHA-256 | `32e3124d39e91804f36dbd3fa5552f257a2df288bd4103e4622335c02a7014dd` |

### Traces

| Given | Scored | Not scored | Skipped files | Stage not given | With a record and an export | Of those, disagreeing |
|---|---|---|---|---|---|---|
| 13 | 13 | 0 | 58 | 0 | 13 | 0 |

### Not scored

Every trace given was scored.

## The table

| Map | Trace | Name | Who traced | Stage | Segmented | Tiles | Model | Ending | Grid | Walls found | Walls right | Walls combined | Walls off | Portals found | Portals right | Portals combined | Portal length missing | Portal length extra | Portals blocked | Lights found | Lights right | Lights combined | Lights missing | Lights extra | Time | Cost | Scored from |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| castle | `65e21fd3fb06439aabc77969d75edce8` | 08-castle-sonnet-medium | single agent | single-pass baseline | no | not given | Sonnet, medium | completed | confirmed | 100.0% | 99.2% | 99.6% | 0.01 | 74.3% | 100.0% | 85.2% | 4.17 | 0.00 | 5 | 100.0% | 100.0% | 100.0% | 0 | 0 | 200 s | 0.519 USD | record; the export agrees |
| castle | `ab31cbb7e8534465be44a018929c1eac` | 09-castle-opus-medium | single agent | single-pass baseline | no | not given | Opus, medium | completed | confirmed | 99.0% | 89.4% | 94.0% | 0.02 | 80.4% | 100.0% | 89.2% | 3.17 | 0.00 | 4 | 100.0% | 100.0% | 100.0% | 0 | 0 | 149 s | 0.639 USD | record; the export agrees |
| castle | `6f9f55afa4ff48dba2db29477504010c` | 11-castle-sol-medium | single agent | single-pass baseline | no | not given | Sol, medium | completed | confirmed | 100.0% | 94.7% | 97.3% | 0.01 | 100.0% | 100.0% | 100.0% | 0.00 | 0.00 | 0 | 100.0% | 100.0% | 100.0% | 0 | 0 | 264 s | 0.566 USD | record; the export agrees |
| castle | `01a4b47be87e4dc9a24f39076b503e8b` | 13-castle-neon-medium | single agent | single-pass baseline | no | not given | Neon, medium | completed | confirmed | 100.0% | 100.0% | 100.0% | 0.01 | 100.0% | 100.0% | 100.0% | 0.00 | 0.00 | 0 | 100.0% | 100.0% | 100.0% | 0 | 0 | 197 s | 0.642 USD | record; the export agrees |
| tavern | `2e57ad68c01147cfb5c6b79c567c1ae5` | 01-sample-sonnet | single agent | single-pass baseline | no | not given | Sonnet, low | completed | confirmed | 96.3% | 90.6% | 93.4% | 0.00 | 0.0% | nothing placed | 0.0% | 21.41 | 0.00 | 23 | 100.0% | 75.0% | 85.7% | 0 | 2 | 20 s | 0.070 USD | record; the export agrees |
| tavern | `ac70d4fb1a124f349c7574091b786e53` | 02-sample-sonnet-medium | single agent | single-pass baseline | no | not given | Sonnet, medium | completed | confirmed | 99.0% | 90.8% | 94.7% | 0.00 | 0.0% | nothing placed | 0.0% | 21.41 | 0.00 | 23 | 100.0% | 75.0% | 85.7% | 0 | 2 | 24 s | 0.078 USD | record; the export agrees |
| tavern | `e3b3e892b27c4001b15f56196085e544` | 03-sample-sonnet-look-first | single agent | single-pass baseline | no | not given | Sonnet, medium | completed | confirmed | 99.1% | 91.1% | 95.0% | 0.00 | 0.0% | nothing placed | 0.0% | 21.41 | 0.00 | 22 | 100.0% | 75.0% | 85.7% | 0 | 2 | 35 s | 0.113 USD | record; the export agrees |
| tavern | `2a133c44d7bc492c81bc2645d296dfc8` | 04-sample-sonnet-limits | single agent | single-pass baseline | no | not given | Sonnet, medium | completed | confirmed | 99.1% | 90.8% | 94.8% | 0.00 | 0.0% | nothing placed | 0.0% | 21.41 | 0.00 | 23 | 0.0% | nothing placed | 0.0% | 6 | 0 | 27 s | 0.097 USD | record; the export agrees |
| tavern | `34ebcc15e01f4932a39aec3c62329768` | 05-sample-sonnet-no-hurry | single agent | single-pass baseline | no | not given | Sonnet, medium | completed | confirmed | 99.1% | 91.2% | 95.0% | 0.00 | 0.0% | nothing placed | 0.0% | 21.41 | 0.00 | 22 | 100.0% | 75.0% | 85.7% | 0 | 2 | 50 s | 0.136 USD | record; the export agrees |
| tavern | `d83bac5cba62468aa0ae22c23152223d` | 06-sample-opus-medium | single agent | single-pass baseline | no | not given | Opus, medium | completed | confirmed | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 0.00 | 0.00 | 0 | 100.0% | 100.0% | 100.0% | 0 | 0 | 167 s | 0.637 USD | record; the export agrees |
| tavern | `e93220e13b83459da22e52eecd86f201` | 07-sample-sonnet-high | single agent | single-pass baseline | no | not given | Sonnet, high | completed | confirmed | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 0.00 | 0.00 | 0 | 100.0% | 75.0% | 85.7% | 0 | 2 | 143 s | 0.326 USD | record; the export agrees |
| tavern | `62fdc85f0b1e43d2979535322b4c0678` | 10-sample-sol-medium | single agent | single-pass baseline | no | not given | Sol, medium | completed | confirmed | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 0.00 | 0.00 | 0 | 66.7% | 100.0% | 80.0% | 2 | 0 | 186 s | 0.379 USD | record; the export agrees |
| tavern | `2f5266d06ed14a83b7fcdf35ee13f56c` | 12-sample-neon-medium | single agent | single-pass baseline | no | not given | Neon, medium | completed | confirmed | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 0.00 | 0.00 | 0 | 100.0% | 100.0% | 100.0% | 0 | 0 | 198 s | 0.559 USD | record; the export agrees |

## The summary

A figure is the mean over the group's traces where it is a number; the number of traces behind it is given in brackets where that is fewer than the group's. A total is the mean over its traces, not over its groups.

| Map | Stage | Way | Model | Traces | Walls found | Walls right | Walls combined | Walls off | Portals found | Portals right | Portals combined | Portals blocked | Lights found | Lights right | Lights combined | Time | Cost |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| castle | single-pass baseline | single agent | Sonnet, medium | 1 | 100.0% | 99.2% | 99.6% | 0.01 | 74.3% | 100.0% | 85.2% | 5.00 | 100.0% | 100.0% | 100.0% | 200 s | 0.519 USD |
| castle | single-pass baseline | single agent | Opus, medium | 1 | 99.0% | 89.4% | 94.0% | 0.02 | 80.4% | 100.0% | 89.2% | 4.00 | 100.0% | 100.0% | 100.0% | 149 s | 0.639 USD |
| castle | single-pass baseline | single agent | Sol, medium | 1 | 100.0% | 94.7% | 97.3% | 0.01 | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 264 s | 0.566 USD |
| castle | single-pass baseline | single agent | Neon, medium | 1 | 100.0% | 100.0% | 100.0% | 0.01 | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 197 s | 0.642 USD |
| castle | **all stages** | single agent | **all models** | 4 | 99.8% | 95.8% | 97.7% | 0.01 | 88.7% | 100.0% | 93.6% | 2.25 | 100.0% | 100.0% | 100.0% | 203 s | 0.591 USD |
| tavern | single-pass baseline | single agent | Sonnet, low | 1 | 96.3% | 90.6% | 93.4% | 0.00 | 0.0% | no figure | 0.0% | 23.00 | 100.0% | 75.0% | 85.7% | 20 s | 0.070 USD |
| tavern | single-pass baseline | single agent | Sonnet, medium | 4 | 99.1% | 91.0% | 94.9% | 0.00 | 0.0% | no figure | 0.0% | 22.50 | 75.0% | 75.0% (3) | 64.3% | 34 s | 0.106 USD |
| tavern | single-pass baseline | single agent | Opus, medium | 1 | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 167 s | 0.637 USD |
| tavern | single-pass baseline | single agent | Sonnet, high | 1 | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 75.0% | 85.7% | 143 s | 0.326 USD |
| tavern | single-pass baseline | single agent | Sol, medium | 1 | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 0.00 | 66.7% | 100.0% | 80.0% | 186 s | 0.379 USD |
| tavern | single-pass baseline | single agent | Neon, medium | 1 | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 0.00 | 100.0% | 100.0% | 100.0% | 198 s | 0.559 USD |
| tavern | **all stages** | single agent | **all models** | 9 | 99.2% | 94.9% | 97.0% | 0.00 | 44.4% | 100.0% (4) | 44.4% | 12.56 | 85.2% | 84.4% (8) | 78.7% | 94 s | 0.266 USD |

## Each trace

### castle: `65e21fd3fb06439aabc77969d75edce8` (08-castle-sonnet-medium)

![castle, `65e21fd3fb06439aabc77969d75edce8`: the reference and the trace over the map](pictures/65e21fd3fb06439aabc77969d75edce8-f48d37325dbb.webp)

- Portal length missing: (17.90, 22.00) to (17.10, 22.00), 0.79 cells; (15.90, 22.00) to (15.10, 22.00), 0.79 cells; (9.90, 22.00) to (9.10, 22.00), 0.79 cells; (7.90, 22.00) to (7.10, 22.00), 0.79 cells; (11.00, 19.00) to (11.00, 20.00), 1.00 cells
- Portal length extra: none
- Portals blocked: (17.90, 22.00) to (17.10, 22.00), 100.0% covered; (15.90, 22.00) to (15.10, 22.00), 100.0% covered; (9.90, 22.00) to (9.10, 22.00), 100.0% covered; (7.90, 22.00) to (7.10, 22.00), 100.0% covered; (11.00, 19.00) to (11.00, 20.00), 100.0% covered
- Light sources missing: none
- Light sources extra: none

### castle: `ab31cbb7e8534465be44a018929c1eac` (09-castle-opus-medium)

![castle, `ab31cbb7e8534465be44a018929c1eac`: the reference and the trace over the map](pictures/ab31cbb7e8534465be44a018929c1eac-f48d37325dbb.webp)

- Portal length missing: (17.90, 22.00) to (17.10, 22.00), 0.79 cells; (15.90, 22.00) to (15.10, 22.00), 0.79 cells; (9.90, 22.00) to (9.10, 22.00), 0.79 cells; (7.90, 22.00) to (7.10, 22.00), 0.79 cells
- Portal length extra: none
- Portals blocked: (17.90, 22.00) to (17.10, 22.00), 100.0% covered; (15.90, 22.00) to (15.10, 22.00), 100.0% covered; (9.90, 22.00) to (9.10, 22.00), 100.0% covered; (7.90, 22.00) to (7.10, 22.00), 100.0% covered
- Light sources missing: none
- Light sources extra: none

### castle: `6f9f55afa4ff48dba2db29477504010c` (11-castle-sol-medium)

![castle, `6f9f55afa4ff48dba2db29477504010c`: the reference and the trace over the map](pictures/6f9f55afa4ff48dba2db29477504010c-f48d37325dbb.webp)

- Portal length missing: none
- Portal length extra: none
- Portals blocked: none
- Light sources missing: none
- Light sources extra: none

### castle: `01a4b47be87e4dc9a24f39076b503e8b` (13-castle-neon-medium)

![castle, `01a4b47be87e4dc9a24f39076b503e8b`: the reference and the trace over the map](pictures/01a4b47be87e4dc9a24f39076b503e8b-f48d37325dbb.webp)

- Portal length missing: none
- Portal length extra: none
- Portals blocked: none
- Light sources missing: none
- Light sources extra: none

### tavern: `2e57ad68c01147cfb5c6b79c567c1ae5` (01-sample-sonnet)

![tavern, `2e57ad68c01147cfb5c6b79c567c1ae5`: the reference and the trace over the map](pictures/2e57ad68c01147cfb5c6b79c567c1ae5-ad1898b4c31b.webp)

- Portal length missing: (12.00, 4.00) to (12.00, 5.00), 1.00 cells; (12.00, 7.00) to (12.00, 8.00), 1.00 cells; (12.00, 10.00) to (12.00, 11.00), 1.00 cells; (11.00, 11.00) to (11.00, 10.00), 1.00 cells; (11.00, 8.00) to (11.00, 7.00), 1.00 cells; (11.00, 5.00) to (11.00, 4.00), 1.00 cells; (18.88, 20.00) to (18.12, 20.00), 0.76 cells; (15.88, 20.00) to (15.12, 20.00), 0.76 cells; (12.99, 20.00) to (10.01, 20.00), 2.98 cells; (7.88, 20.00) to (7.12, 20.00), 0.76 cells; (5.00, 18.88) to (5.00, 18.12), 0.76 cells; (5.00, 16.88) to (5.00, 16.12), 0.76 cells; (6.23, 13.77) to (6.77, 13.23), 0.76 cells; (8.00, 10.88) to (8.00, 10.12), 0.76 cells; (8.00, 7.88) to (8.00, 7.12), 0.76 cells; (8.00, 4.88) to (8.00, 4.12), 0.76 cells; (11.00, 3.00) to (12.00, 3.00), 1.00 cells; (15.00, 4.12) to (15.00, 4.88), 0.76 cells; (15.00, 6.12) to (15.00, 6.88), 0.76 cells; (18.12, 8.00) to (18.88, 8.00), 0.76 cells; (21.00, 9.12) to (21.00, 9.88), 0.76 cells; (21.00, 13.12) to (21.00, 13.88), 0.76 cells; (21.00, 16.12) to (21.00, 16.88), 0.76 cells
- Portal length extra: none
- Portals blocked: (12.00, 4.00) to (12.00, 5.00), 100.0% covered; (12.00, 7.00) to (12.00, 8.00), 100.0% covered; (12.00, 10.00) to (12.00, 11.00), 100.0% covered; (11.00, 11.00) to (11.00, 10.00), 100.0% covered; (11.00, 8.00) to (11.00, 7.00), 100.0% covered; (11.00, 5.00) to (11.00, 4.00), 100.0% covered; (18.88, 20.00) to (18.12, 20.00), 100.0% covered; (15.88, 20.00) to (15.12, 20.00), 100.0% covered; (12.99, 20.00) to (10.01, 20.00), 100.0% covered; (7.88, 20.00) to (7.12, 20.00), 100.0% covered; (5.00, 18.88) to (5.00, 18.12), 100.0% covered; (5.00, 16.88) to (5.00, 16.12), 100.0% covered; (6.23, 13.77) to (6.77, 13.23), 100.0% covered; (8.00, 10.88) to (8.00, 10.12), 100.0% covered; (8.00, 7.88) to (8.00, 7.12), 100.0% covered; (8.00, 4.88) to (8.00, 4.12), 100.0% covered; (11.00, 3.00) to (12.00, 3.00), 100.0% covered; (15.00, 4.12) to (15.00, 4.88), 100.0% covered; (15.00, 6.12) to (15.00, 6.88), 100.0% covered; (18.12, 8.00) to (18.88, 8.00), 100.0% covered; (21.00, 9.12) to (21.00, 9.88), 100.0% covered; (21.00, 13.12) to (21.00, 13.88), 100.0% covered; (21.00, 16.12) to (21.00, 16.88), 100.0% covered
- Light sources missing: none
- Light sources extra: `l3` (16.00, 8.40); `l4` (16.00, 11.80)

### tavern: `ac70d4fb1a124f349c7574091b786e53` (02-sample-sonnet-medium)

![tavern, `ac70d4fb1a124f349c7574091b786e53`: the reference and the trace over the map](pictures/ac70d4fb1a124f349c7574091b786e53-ad1898b4c31b.webp)

- Portal length missing: (12.00, 4.00) to (12.00, 5.00), 1.00 cells; (12.00, 7.00) to (12.00, 8.00), 1.00 cells; (12.00, 10.00) to (12.00, 11.00), 1.00 cells; (11.00, 11.00) to (11.00, 10.00), 1.00 cells; (11.00, 8.00) to (11.00, 7.00), 1.00 cells; (11.00, 5.00) to (11.00, 4.00), 1.00 cells; (18.88, 20.00) to (18.12, 20.00), 0.76 cells; (15.88, 20.00) to (15.12, 20.00), 0.76 cells; (12.99, 20.00) to (10.01, 20.00), 2.98 cells; (7.88, 20.00) to (7.12, 20.00), 0.76 cells; (5.00, 18.88) to (5.00, 18.12), 0.76 cells; (5.00, 16.88) to (5.00, 16.12), 0.76 cells; (6.23, 13.77) to (6.77, 13.23), 0.76 cells; (8.00, 10.88) to (8.00, 10.12), 0.76 cells; (8.00, 7.88) to (8.00, 7.12), 0.76 cells; (8.00, 4.88) to (8.00, 4.12), 0.76 cells; (11.00, 3.00) to (12.00, 3.00), 1.00 cells; (15.00, 4.12) to (15.00, 4.88), 0.76 cells; (15.00, 6.12) to (15.00, 6.88), 0.76 cells; (18.12, 8.00) to (18.88, 8.00), 0.76 cells; (21.00, 9.12) to (21.00, 9.88), 0.76 cells; (21.00, 13.12) to (21.00, 13.88), 0.76 cells; (21.00, 16.12) to (21.00, 16.88), 0.76 cells
- Portal length extra: none
- Portals blocked: (12.00, 4.00) to (12.00, 5.00), 100.0% covered; (12.00, 7.00) to (12.00, 8.00), 100.0% covered; (12.00, 10.00) to (12.00, 11.00), 100.0% covered; (11.00, 11.00) to (11.00, 10.00), 100.0% covered; (11.00, 8.00) to (11.00, 7.00), 100.0% covered; (11.00, 5.00) to (11.00, 4.00), 100.0% covered; (18.88, 20.00) to (18.12, 20.00), 100.0% covered; (15.88, 20.00) to (15.12, 20.00), 100.0% covered; (12.99, 20.00) to (10.01, 20.00), 100.0% covered; (7.88, 20.00) to (7.12, 20.00), 100.0% covered; (5.00, 18.88) to (5.00, 18.12), 100.0% covered; (5.00, 16.88) to (5.00, 16.12), 100.0% covered; (6.23, 13.77) to (6.77, 13.23), 100.0% covered; (8.00, 10.88) to (8.00, 10.12), 100.0% covered; (8.00, 7.88) to (8.00, 7.12), 100.0% covered; (8.00, 4.88) to (8.00, 4.12), 100.0% covered; (11.00, 3.00) to (12.00, 3.00), 100.0% covered; (15.00, 4.12) to (15.00, 4.88), 100.0% covered; (15.00, 6.12) to (15.00, 6.88), 100.0% covered; (18.12, 8.00) to (18.88, 8.00), 100.0% covered; (21.00, 9.12) to (21.00, 9.88), 100.0% covered; (21.00, 13.12) to (21.00, 13.88), 100.0% covered; (21.00, 16.12) to (21.00, 16.88), 100.0% covered
- Light sources missing: none
- Light sources extra: `l1` (16.00, 8.40); `l3` (16.00, 11.70)

### tavern: `e3b3e892b27c4001b15f56196085e544` (03-sample-sonnet-look-first)

![tavern, `e3b3e892b27c4001b15f56196085e544`: the reference and the trace over the map](pictures/e3b3e892b27c4001b15f56196085e544-ad1898b4c31b.webp)

- Portal length missing: (12.00, 4.00) to (12.00, 5.00), 1.00 cells; (12.00, 7.00) to (12.00, 8.00), 1.00 cells; (12.00, 10.00) to (12.00, 11.00), 1.00 cells; (11.00, 11.00) to (11.00, 10.00), 1.00 cells; (11.00, 8.00) to (11.00, 7.00), 1.00 cells; (11.00, 5.00) to (11.00, 4.00), 1.00 cells; (18.88, 20.00) to (18.12, 20.00), 0.76 cells; (15.88, 20.00) to (15.12, 20.00), 0.76 cells; (12.99, 20.00) to (10.01, 20.00), 2.98 cells; (7.88, 20.00) to (7.12, 20.00), 0.76 cells; (5.00, 18.88) to (5.00, 18.12), 0.76 cells; (5.00, 16.88) to (5.00, 16.12), 0.76 cells; (6.23, 13.77) to (6.77, 13.23), 0.76 cells; (8.00, 10.88) to (8.00, 10.12), 0.76 cells; (8.00, 7.88) to (8.00, 7.12), 0.76 cells; (8.00, 4.88) to (8.00, 4.12), 0.76 cells; (11.00, 3.00) to (12.00, 3.00), 1.00 cells; (15.00, 4.12) to (15.00, 4.88), 0.76 cells; (15.00, 6.12) to (15.00, 6.88), 0.76 cells; (18.12, 8.00) to (18.88, 8.00), 0.76 cells; (21.00, 9.12) to (21.00, 9.88), 0.76 cells; (21.00, 13.12) to (21.00, 13.88), 0.76 cells; (21.00, 16.12) to (21.00, 16.88), 0.76 cells
- Portal length extra: none
- Portals blocked: (12.00, 4.00) to (12.00, 5.00), 100.0% covered; (12.00, 7.00) to (12.00, 8.00), 100.0% covered; (12.00, 10.00) to (12.00, 11.00), 100.0% covered; (11.00, 11.00) to (11.00, 10.00), 100.0% covered; (11.00, 8.00) to (11.00, 7.00), 100.0% covered; (11.00, 5.00) to (11.00, 4.00), 100.0% covered; (18.88, 20.00) to (18.12, 20.00), 100.0% covered; (15.88, 20.00) to (15.12, 20.00), 100.0% covered; (12.99, 20.00) to (10.01, 20.00), 100.0% covered; (7.88, 20.00) to (7.12, 20.00), 100.0% covered; (5.00, 18.88) to (5.00, 18.12), 100.0% covered; (5.00, 16.88) to (5.00, 16.12), 100.0% covered; (6.23, 13.77) to (6.77, 13.23), 100.0% covered; (8.00, 10.88) to (8.00, 10.12), 100.0% covered; (8.00, 7.88) to (8.00, 7.12), 100.0% covered; (8.00, 4.88) to (8.00, 4.12), 100.0% covered; (15.00, 4.12) to (15.00, 4.88), 100.0% covered; (15.00, 6.12) to (15.00, 6.88), 100.0% covered; (18.12, 8.00) to (18.88, 8.00), 100.0% covered; (21.00, 9.12) to (21.00, 9.88), 100.0% covered; (21.00, 13.12) to (21.00, 13.88), 100.0% covered; (21.00, 16.12) to (21.00, 16.88), 100.0% covered
- Light sources missing: none
- Light sources extra: `l2` (16.00, 8.40); `l3` (16.00, 11.70)

### tavern: `2a133c44d7bc492c81bc2645d296dfc8` (04-sample-sonnet-limits)

![tavern, `2a133c44d7bc492c81bc2645d296dfc8`: the reference and the trace over the map](pictures/2a133c44d7bc492c81bc2645d296dfc8-ad1898b4c31b.webp)

- Portal length missing: (12.00, 4.00) to (12.00, 5.00), 1.00 cells; (12.00, 7.00) to (12.00, 8.00), 1.00 cells; (12.00, 10.00) to (12.00, 11.00), 1.00 cells; (11.00, 11.00) to (11.00, 10.00), 1.00 cells; (11.00, 8.00) to (11.00, 7.00), 1.00 cells; (11.00, 5.00) to (11.00, 4.00), 1.00 cells; (18.88, 20.00) to (18.12, 20.00), 0.76 cells; (15.88, 20.00) to (15.12, 20.00), 0.76 cells; (12.99, 20.00) to (10.01, 20.00), 2.98 cells; (7.88, 20.00) to (7.12, 20.00), 0.76 cells; (5.00, 18.88) to (5.00, 18.12), 0.76 cells; (5.00, 16.88) to (5.00, 16.12), 0.76 cells; (6.23, 13.77) to (6.77, 13.23), 0.76 cells; (8.00, 10.88) to (8.00, 10.12), 0.76 cells; (8.00, 7.88) to (8.00, 7.12), 0.76 cells; (8.00, 4.88) to (8.00, 4.12), 0.76 cells; (11.00, 3.00) to (12.00, 3.00), 1.00 cells; (15.00, 4.12) to (15.00, 4.88), 0.76 cells; (15.00, 6.12) to (15.00, 6.88), 0.76 cells; (18.12, 8.00) to (18.88, 8.00), 0.76 cells; (21.00, 9.12) to (21.00, 9.88), 0.76 cells; (21.00, 13.12) to (21.00, 13.88), 0.76 cells; (21.00, 16.12) to (21.00, 16.88), 0.76 cells
- Portal length extra: none
- Portals blocked: (12.00, 4.00) to (12.00, 5.00), 100.0% covered; (12.00, 7.00) to (12.00, 8.00), 100.0% covered; (12.00, 10.00) to (12.00, 11.00), 100.0% covered; (11.00, 11.00) to (11.00, 10.00), 100.0% covered; (11.00, 8.00) to (11.00, 7.00), 100.0% covered; (11.00, 5.00) to (11.00, 4.00), 100.0% covered; (18.88, 20.00) to (18.12, 20.00), 100.0% covered; (15.88, 20.00) to (15.12, 20.00), 100.0% covered; (12.99, 20.00) to (10.01, 20.00), 100.0% covered; (7.88, 20.00) to (7.12, 20.00), 100.0% covered; (5.00, 18.88) to (5.00, 18.12), 100.0% covered; (5.00, 16.88) to (5.00, 16.12), 100.0% covered; (6.23, 13.77) to (6.77, 13.23), 100.0% covered; (8.00, 10.88) to (8.00, 10.12), 100.0% covered; (8.00, 7.88) to (8.00, 7.12), 100.0% covered; (8.00, 4.88) to (8.00, 4.12), 100.0% covered; (11.00, 3.00) to (12.00, 3.00), 100.0% covered; (15.00, 4.12) to (15.00, 4.88), 100.0% covered; (15.00, 6.12) to (15.00, 6.88), 100.0% covered; (18.12, 8.00) to (18.88, 8.00), 100.0% covered; (21.00, 9.12) to (21.00, 9.88), 100.0% covered; (21.00, 13.12) to (21.00, 13.88), 100.0% covered; (21.00, 16.12) to (21.00, 16.88), 100.0% covered
- Light sources missing: (17.48, 12.37); (11.60, 8.99); (9.47, 19.60); (17.51, 19.60); (19.95, 9.04); (13.95, 12.97)
- Light sources extra: none

### tavern: `34ebcc15e01f4932a39aec3c62329768` (05-sample-sonnet-no-hurry)

![tavern, `34ebcc15e01f4932a39aec3c62329768`: the reference and the trace over the map](pictures/34ebcc15e01f4932a39aec3c62329768-ad1898b4c31b.webp)

- Portal length missing: (12.00, 4.00) to (12.00, 5.00), 1.00 cells; (12.00, 7.00) to (12.00, 8.00), 1.00 cells; (12.00, 10.00) to (12.00, 11.00), 1.00 cells; (11.00, 11.00) to (11.00, 10.00), 1.00 cells; (11.00, 8.00) to (11.00, 7.00), 1.00 cells; (11.00, 5.00) to (11.00, 4.00), 1.00 cells; (18.88, 20.00) to (18.12, 20.00), 0.76 cells; (15.88, 20.00) to (15.12, 20.00), 0.76 cells; (12.99, 20.00) to (10.01, 20.00), 2.98 cells; (7.88, 20.00) to (7.12, 20.00), 0.76 cells; (5.00, 18.88) to (5.00, 18.12), 0.76 cells; (5.00, 16.88) to (5.00, 16.12), 0.76 cells; (6.23, 13.77) to (6.77, 13.23), 0.76 cells; (8.00, 10.88) to (8.00, 10.12), 0.76 cells; (8.00, 7.88) to (8.00, 7.12), 0.76 cells; (8.00, 4.88) to (8.00, 4.12), 0.76 cells; (11.00, 3.00) to (12.00, 3.00), 1.00 cells; (15.00, 4.12) to (15.00, 4.88), 0.76 cells; (15.00, 6.12) to (15.00, 6.88), 0.76 cells; (18.12, 8.00) to (18.88, 8.00), 0.76 cells; (21.00, 9.12) to (21.00, 9.88), 0.76 cells; (21.00, 13.12) to (21.00, 13.88), 0.76 cells; (21.00, 16.12) to (21.00, 16.88), 0.76 cells
- Portal length extra: none
- Portals blocked: (12.00, 4.00) to (12.00, 5.00), 100.0% covered; (12.00, 7.00) to (12.00, 8.00), 100.0% covered; (12.00, 10.00) to (12.00, 11.00), 100.0% covered; (11.00, 11.00) to (11.00, 10.00), 100.0% covered; (11.00, 8.00) to (11.00, 7.00), 100.0% covered; (11.00, 5.00) to (11.00, 4.00), 100.0% covered; (18.88, 20.00) to (18.12, 20.00), 100.0% covered; (15.88, 20.00) to (15.12, 20.00), 100.0% covered; (12.99, 20.00) to (10.01, 20.00), 100.0% covered; (7.88, 20.00) to (7.12, 20.00), 100.0% covered; (5.00, 18.88) to (5.00, 18.12), 100.0% covered; (5.00, 16.88) to (5.00, 16.12), 100.0% covered; (6.23, 13.77) to (6.77, 13.23), 100.0% covered; (8.00, 10.88) to (8.00, 10.12), 100.0% covered; (8.00, 7.88) to (8.00, 7.12), 100.0% covered; (8.00, 4.88) to (8.00, 4.12), 100.0% covered; (15.00, 4.12) to (15.00, 4.88), 100.0% covered; (15.00, 6.12) to (15.00, 6.88), 100.0% covered; (18.12, 8.00) to (18.88, 8.00), 100.0% covered; (21.00, 9.12) to (21.00, 9.88), 100.0% covered; (21.00, 13.12) to (21.00, 13.88), 100.0% covered; (21.00, 16.12) to (21.00, 16.88), 100.0% covered
- Light sources missing: none
- Light sources extra: `l2` (16.00, 8.40); `l3` (16.00, 11.80)

### tavern: `d83bac5cba62468aa0ae22c23152223d` (06-sample-opus-medium)

![tavern, `d83bac5cba62468aa0ae22c23152223d`: the reference and the trace over the map](pictures/d83bac5cba62468aa0ae22c23152223d-ad1898b4c31b.webp)

- Portal length missing: none
- Portal length extra: none
- Portals blocked: none
- Light sources missing: none
- Light sources extra: none

### tavern: `e93220e13b83459da22e52eecd86f201` (07-sample-sonnet-high)

![tavern, `e93220e13b83459da22e52eecd86f201`: the reference and the trace over the map](pictures/e93220e13b83459da22e52eecd86f201-ad1898b4c31b.webp)

- Portal length missing: none
- Portal length extra: none
- Portals blocked: none
- Light sources missing: none
- Light sources extra: `l2` (16.05, 8.40); `l3` (16.05, 11.75)

### tavern: `62fdc85f0b1e43d2979535322b4c0678` (10-sample-sol-medium)

![tavern, `62fdc85f0b1e43d2979535322b4c0678`: the reference and the trace over the map](pictures/62fdc85f0b1e43d2979535322b4c0678-ad1898b4c31b.webp)

- Portal length missing: none
- Portal length extra: none
- Portals blocked: none
- Light sources missing: (19.95, 9.04); (13.95, 12.97)
- Light sources extra: none

### tavern: `2f5266d06ed14a83b7fcdf35ee13f56c` (12-sample-neon-medium)

![tavern, `2f5266d06ed14a83b7fcdf35ee13f56c`: the reference and the trace over the map](pictures/2f5266d06ed14a83b7fcdf35ee13f56c-ad1898b4c31b.webp)

- Portal length missing: none
- Portal length extra: none
- Portals blocked: none
- Light sources missing: none
- Light sources extra: none

## Skipped files

<details><summary>Skipped: 58</summary>

- `end.png`
- `export.png`
- `feed.txt`
- `status.txt`
- `end.png`
- `export.png`
- `feed.txt`
- `status.txt`
- `end.png`
- `export.png`
- `feed.txt`
- `status.txt`
- `end.png`
- `export.png`
- `feed.txt`
- `status.txt`
- `end.png`
- `export.png`
- `feed.txt`
- `status.txt`
- `end.png`
- `export.png`
- `feed.txt`
- `status.txt`
- `end.png`
- `export.png`
- `feed.txt`
- `status.txt`
- `end.png`
- `export.png`
- `feed.txt`
- `status.txt`
- `end.png`
- `export.png`
- `feed.txt`
- `status.txt`
- `end.png`
- `export.png`
- `feed.txt`
- `status.txt`
- `end.png`
- `export.png`
- `feed.txt`
- `status.txt`
- `end.png`
- `export.png`
- `feed.txt`
- `status.txt`
- `end.png`
- `export.png`
- `feed.txt`
- `status.txt`
- `fetch-record.sh`
- `serve_keeping_turns.py`
- `read-record.py`
- `trace-in-screen.cjs`
- `turns-to-recording.py`
- `turns.jsonl`

</details>
