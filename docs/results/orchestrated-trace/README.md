# Orchestrated trace: what the real traces changed

Task T037 of `specs/004-orchestrated-trace/tasks.md`: each change to the team's prompts or
settings, with the trace that caused it; and the traces of User Story 6 (tasks T052, T053).
Records are under `data/records/` on the machine that traced, or in the tracer's records
volume; they are not in the repository. The state of the open questions OQ-2 to OQ-5 and
OQ-7 after these traces is in `specs/004-orchestrated-trace/spec.md`, "Open Questions" and
"At the feature's end".

## Traces

Toolbox calls are read from each record's `summary` line. *Asked for* are the calls the
models made, by role: orchestrator (brief and final check) / walls / portals / light
sources / reviewer, and their total. *Handed over* are the backend's own calls that prepared
the hand-overs (T031).

| Name | Date (UTC) | Record | Map | Model | Segmented | Ended | Walls / portals / lights | Time | Cost | Toolbox calls asked for: orch. / walls / portals / lights / reviewer (total) | Handed over |
|---|---|---|---|---|---|---|---|---|---|---|---|
| tavern-1 | 2026-12-14 07:36 | `20261214T073606Z-edcdf647…` | tavern | Sonnet, high effort, every role | no | completed | 40 / 23 / 8 | 135 s | $0.462 | not recorded | not recorded |
| castle-1 | 2026-12-14 07:46 | `20261214T074648Z-19161df5…` | castle | Sonnet, high effort, every role | no | completed | 99 / 3 / 6 | 99 s | $0.381 | not recorded | not recorded |
| castle-2 | 2026-12-14 08:53 | `20261214T085349Z-f9b20ab9…` | castle | Sonnet, high effort, every role | no | completed | 78 / 2 / 6 | 105 s | $0.420 | 4 / 1 / 1 / 0 / 4 (10) | 7 |
| castle-3 | 2026-12-14 09:10 | `20261214T091009Z-8b35946a…` | castle | Sonnet, high effort, every role | no | completed | 79 / 3 / 6 | 115 s | $0.455 | 3 / 2 / 1 / 1 / 3 (10) | 7 |
| tavern-seg-1 | 2026-12-14 11:32 | `20261214T113250Z-debcf300…` | tavern | Sonnet, high effort, every role | yes, 4 tiles | completed | 50 / 25 / 8 | 246 s | $0.996 | 2 / 4 / 2 / 3 / 9 (20) | 25 |
| castle-seg-1 | 2026-12-14 11:38 | `20261214T113859Z-1b4dda28…` | castle | Sonnet, high effort, every role | yes, 4 tiles | completed | 118 / 11 / 6 | 339 s | $1.214 | 4 / 5 / 1 / 5 / 12 (27) | 25 |
| mine-seg-1 | 2026-12-14 13:54 | `20261214T135435Z-3a055bc0…` | mine | Sonnet, high effort, every role | yes, 4 tiles | completed | 288 / 3 / 8 | 327 s | $1.387 | 2 / 5 / 3 / 1 / 4 (15) | 28 |
| castle-seg-opus | 2026-12-14 15:10 | `20261214T151038Z-36535636…` | castle | Opus, medium effort, every role | yes, 4 tiles | completed | 113 / 5 / 6 | 363 s | $2.459 | 4 / 7 / 7 / 3 / 16 (37) | 28 |
| castle-seg-sol | 2026-12-14 15:17 | `20261214T151726Z-8ee54db9…` | castle | Sol, medium effort, every role | yes, 4 tiles | completed | 134 / 12 / 6 | 455 s | $1.018 | 7 / 18 / 20 / 3 / 33 (81) | 28 |
| castle-seg-neon | 2026-12-14 15:27 | `20261214T152754Z-cdde923c…` | castle | Neon, medium effort, every role | yes, 4 tiles | completed | 107 / 16 / 6 | 951 s | $2.817 | 7 / 27 / 16 / 15 / 28 (93) | 26 |

tavern-1 and castle-1 were written as record 1.0.0, before the team's record 1.1.0 (T050):
they hold no actor, no brief, no reason of an unusable answer, no item operations and no
toolbox calls by role.

mine-seg-1 was judged fully correct by the owner. tavern-seg-1, castle-seg-1 and
mine-seg-1 are the segmented traces of T044, from which the owner set the segmented limits
(change 18).

## The provider traces: the owner's verdicts

Pictures, put here by the owner: `castle-seg-opus.png`, `castle-seg-sol.png`,
`castle-seg-neon.png`.

| Trace | Verdict | Picture |
|---|---|---|
| castle-seg-sol | Correct, with all 12 portals | `castle-seg-sol.png` |
| castle-seg-opus | Walled the fence; its reviewers removed the tower doors (change 22) | `castle-seg-opus.png` |
| castle-seg-neon | 16 portals: the 12, and four along the south wall that the owner has not yet confirmed | `castle-seg-neon.png` |

## Changes of 2026-12-14, after tavern-1 and castle-1

Not yet tried on a real trace.

| # | Change | Where | Caused by |
|---|---|---|---|
| 1 | The owner's rule: a wall is one line along the middle of the drawn wall's thickness; a thick wall is one wall, never its two faces. Stated before anything about tools. | `spec.md` FR-040; `walls.md` | castle-1: the thick walls were traced as two lines, one for each face |
| 2 | Candidates mark edges, not walls: a thick wall shows as two parallel candidates and the wall goes midway; where a candidate gives a wall's direction and ends, use them instead of placing by eye. | `walls.md` | castle-1: 0 of 99 walls had the ends of a handed-over candidate |
| 3 | Where the picture is too small to tell where a wall's middle is, ask for a closer view before placing; `crop_region` and `overlay_geometry` name the middle of the wall. | `walls.md` | castle-1: walls placed off the middle from the hand-over picture alone |
| 4 | The work as numbered steps, ending with `join_endpoints` on all the role's walls, placing or changing with its result, then `done`. | `walls.md` | tavern-1 and castle-1: `join_endpoints` was never called (nor `snap_points`, nor `merge_segments`) |
| 5 | Every building and every closed room needs a way in; a closer view of each building before deciding it has no portal; a portal in a thick wall lies on the wall's line. | `portals.md` | castle-1: the portals role looked at nothing beyond its hand-over picture and placed 3 portals on a map with many |
| 6 | A list of what to check, each with what to do: a thick wall traced as two lines; a wall off the middle; a building or room with no portal; ends that nearly meet. Accepting without a closer view of one's own is not a review. | `reviewer.md`, `final_check.md` | castle-1: the reviewer and the final check took one step each, looked at nothing beyond the hand-over and accepted |
| 7 | The most characters of a brief is told to the model, filled in from `max_brief_chars`. | `brief.md`; the description of `write_brief` | tavern-1 and castle-1: the brief's first two answers were unusable in both and the third was used (output tokens 894, 592, 584 and 893, 594, 577). The reason was not recorded; a brief over the limit, which the model was never told, is the likely cause |
| 8 | `max_brief_chars` from 1200 to 2000. | `config/lightmaps.toml` | as 7, and to make room for 9 |
| 9 | The brief says, under walls, how thick walls are drawn and that a thick wall is one wall traced along its middle; under portals, how many separate buildings and enclosed structures the map has. No new field. | `brief.md` | castle-1: two-line walls and buildings left without a portal |

| 10 | An ending that skipped something is answered once with what it skipped; the next ending is accepted. Portals role, reviewer and final check: the areas with items they were not shown at `close_look_px_per_cell` (100) or more. Walls role: its own walls' ends within `near_miss_cells` (0.15) of another wall without touching it. The backend only measures and reports. | spec FR-019a; `team/looked.py`, `team/conversation.py`; one sentence in `walls.md`, `portals.md`, `reviewer.md`, `final_check.md` | castle-1: the portals role, the reviewer and the final check ended on the hand-over picture alone; tavern-1 and castle-1: `join_endpoints` never called |

`steps_per_conversation` stays 20: the most used by one conversation was 12 (the tavern's
portals role).

## To look for in the next traces

- `unusable_because` on the brief's model calls: whether a brief is still refused, and why.
- `pushed_back` on the record's `conversation` lines: who was answered, with how many
  areas or ends, and how many steps it used afterwards.
- Castle: walls per thick wall (one, not two); how many walls have a candidate's ends;
  whether `join_endpoints` is called; portals against the number of buildings the brief
  names; closer views asked for by the portals role, the reviewer and the final check.

## Changes of 2026-12-14, after castle-2

castle-2 ran with changes 1 to 10 and is the first trace with record 1.1.0. Not yet tried
on a real trace.

| # | Change | Where | Caused by |
|---|---|---|---|
| 11 | The owner's rule, corrected. A solid wall is one line along the middle of its own thickness. A structure wide enough to walk on, with a parapet or edge wall on each side (a curtain wall with a wall-walk, a barbican, a bridge), is not one wall: each parapet is a wall along its own middle, the walkway is left open, and a gate or door through it has a portal on each parapet line. Replaces change 1. | `spec.md` FR-040; `walls.md` | castle-2: under "a thick wall is one wall, traced along its middle" the walls role traced the curtain wall as one line through the wall-walk with one gate, where the map has a parapet on each side and a gate in each |
| 12 | Two parallel candidates are the two faces of one solid wall (place one wall midway) or the two parapets of a walkable structure (place both); the brief says which. Replaces the wording of change 2. | `walls.md` | as 11 |
| 13 | The brief says, for every thick structure, whether it is a solid wall or a walkable structure with parapets, and about how wide in cells. Replaces the walls part of change 9. | `brief.md` | as 11 |
| 14 | A gate or door through a walkable structure gets a portal on each parapet line. | `portals.md` | castle-2: one gate where the map has one in each parapet |
| 15 | The fault "a thick wall traced as two lines" becomes two: a solid wall traced as two lines; a walkable structure traced as one line through its walkway or with a gate on one side only. | `reviewer.md`, `final_check.md` | as 11 |

Also seen in castle-2's record:

- The brief was refused once, with the reason now recorded: "the five texts together are
  2044 characters; at most 2000 are accepted". This confirms the cause inferred for change
  7. The limit was in the prompt and the brief still ran over it by 44 characters; change
  13 asks the brief for more, so watch `unusable_because` on the brief in the next trace.
- The portals role, the reviewer and the final check were each answered once with areas
  not shown closely (change 10) and used 3, 4 and 4 steps.

## Change of 2026-12-14, after castle-3

castle-3 ran with changes 1 to 15. Not yet tried on a real trace.

| # | Change | Where | Caused by |
|---|---|---|---|
| 16 | How to tell the two apart: a thick structure is walkable when each of its two edges is drawn as a line or rim of its own (crenellations, a parapet, a raised edge) with a floor between them, and solid only when it is one filled band with no such edges. Crenellations are parapets, never the faces of a solid wall. | `brief.md` | castle-3: the brief wrote "Each curtain wall is about 1 to 1.5 cells thick and is a SOLID wall (crenellated edges are just its faces, not separate walls)". The walls role followed it: one line along the middle of each curtain wall (`wn`, `ww`, `we`, `ws2`) and one gate. The walls prompt was obeyed; the brief's reading was wrong |

## Change of 2026-12-14, after castle-seg-1

castle-seg-1 is the first segmented trace of the castle. Not yet tried on a real trace.

| # | Change | Where | Caused by |
|---|---|---|---|
| 17 | Doors where structures meet. The brief names, under portals, every place where one structure runs into another (a walkway into a tower, a corridor into a room, a bridge into a gatehouse) and says whether a door or opening is drawn there. The portals role takes a closer view of every such junction, opens the wall with `open_wall` where a door or opening is drawn and a wall was traced across it, and checks every junction the brief names before it ends. The reviewer and the final check have one more fault to look for: a structure that a walkway or corridor runs into with no way through at the junction. | `brief.md`, `portals.md`, `reviewer.md`, `final_check.md` | castle-seg-1: each of the four towers has a door to each of its two wall-walks. The brief noticed that the towers open onto the walkways; the walls role traced each tower as a closed ring; no door was placed and no wall was opened at any of the eight junctions |
| 18 | The limits of a segmented trace grow with its tiles: `budget_cap` and `max_trace_seconds` of `[tracer.team.segmented]` (6.00 USD, 2,700 s, whatever the number of tiles) are replaced by `budget_cap_fixed` 1.00 and `budget_cap_per_tile` 0.60, `max_trace_seconds_fixed` 300 and `max_trace_seconds_per_tile` 180. Four tiles: 3.40 USD and 1,020 s. | `config/lightmaps.toml` | tavern-seg-1 and castle-seg-1, 4 tiles each: 0.996 and 1.214 USD, 246 and 339 s. Starting values, to be tuned |
| 19 | A portal is not split at a tile's edge: a door, window or gate that reaches the edge of the tile's picture is not placed, unless that edge is the edge of the map; the neighbouring tile places it whole. The reviewer and the final check have one more fault: two portals that touch end to end on one line are one door in two pieces, to be made one portal unless the map draws two leaves. | `portals.md`, `reviewer.md`, `final_check.md` | castle-seg-1: the hall door placed as `hall-door-s` by tile 1 and `hall-door-s2` by tile 2, meeting at the seam. tavern-seg-1: `door-s1` and `door-s2`, end to end |
| 20 | `max_brief_chars` from 2000 to 3000. | `config/lightmaps.toml` | change 17 asks the brief for every junction; a brief of 2,044 characters was refused in castle-2 |

To look for in the next castle trace, for change 17: whether the brief lists the eight
junctions and stays within `max_brief_chars` (it was refused once for length in castle-2, and change 17 asks it
for more); `wall_opened` or a placed portal at each junction; and whether the reviewer or
the final check names the fault.

The same traces led to changes of the backend's rules, which are no prompts or settings and
are recorded in `specs/004-orchestrated-trace/spec.md`, "Session 2026-12-14": the doubles
told to the reviewer and the final check, earlier tiles' portals and light sources in the
hand-overs, and the answer about closeness.

## Changes of 2026-12-14, after the provider traces

castle-seg-opus, castle-seg-sol and castle-seg-neon are the three traces of User Story 6:
the castle, segmented into 4 tiles, the strongest model of each provider in every role,
started by the owner in the screen, with changes 1 to 20. All three completed with every
tile accepted. Steps 61, 81 and 77; toolbox calls asked for 37, 81 and 93. Not yet tried on
a real trace.

| # | Change | Where | Caused by |
|---|---|---|---|
| 21 | Change 19 holds for the reviewer too: a door, window or gate that reaches the edge of the tile's picture is neither placed nor opened by this tile's reviewer, nor sent back to be placed, unless that edge is the map's edge. The reviewer's hand-over now says which edges of the tile are edges of the map, as the portals role's does. | spec FR-020a; `team/handover.py`; `reviewer.md` | castle-seg-sol: tile 1's reviewer sent the hall's south door back to the portals role, then lengthened `nw-hall-south` to the seam and opened it, leaving `nw-hall-south-threshold` (13.04 to 14.00) beside tile 2's `ne-hall-south-threshold` (14.00 to 14.96). castle-seg-neon: tile 1's reviewer did the same, `hall-s-door` (13 to 14) beside tile 2's `hall-s-door-2` (14 to 15). Both were told as doubles and mended by the final check |
| 22 | The owner's rule: when it is unclear whether an opening between two structures has a door, a portal is placed or kept; a portal is removed only when the map plainly shows no opening there. A portal can be opened in play, a wall cannot. | `portals.md`, `reviewer.md`, `final_check.md` | castle-seg-opus: the reviewers of tiles 1 and 2 removed the four portals placed where the wall-walks meet the towers (`tw-cw-e-door`, `tw-cw-s-door`, `tower-ne-door-w`, `tower-ne-door-s`), "The brief says the wall-walks open straight into the tower with no door"; 5 portals against Sol's 12 and Neon's 16 |
| 23 | `[tracer.team.segmented]`: `max_trace_seconds_per_tile` from 180 to 360 and `budget_cap_per_tile` from 0.60 to 1.00. Four tiles: 5.00 USD and 1,740 s (were 3.40 USD and 1,020 s). | `config/lightmaps.toml` | castle-seg-neon: 951 s of the 1,020 s allowed, and 2.817 of 3.40 USD; castle-seg-opus: 2.459 USD. Little room was left for a second round of review on any tile |

Also seen in these records:

- Change 17: Sol's and Neon's portals roles placed a portal at each of the eight junctions
  of wall-walk and tower. Opus's placed four, at the two northern towers, and none at the
  two southern ones; its reviewers then took those four off (change 22).
- Change 19 held for the portals role: no portals role placed a door that reaches the seam.
  The two doors in two pieces both came from a reviewer (change 21).

