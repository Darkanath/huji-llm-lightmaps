# Feature Specification: Orchestrated Trace

**Feature Branch**: `004-orchestrated-trace`

**Created**: 2026-12-13

**Status**: Draft

**Input**: User description: "Build Feature 4 of VTT Lightmap Tracer: the orchestrated trace, with optional segmentation of the map. From this feature on, every trace is done by a team: an orchestrator that sees the whole map, and subagents for walls, portals and light sources followed by a reviewer. The user can also have the map cut into tiles, so that the team works on one enlarged tile at a time." The full description is reproduced at the end of this file.

## Overview

Feature 3 traces a map with one agent in one pass. Its real traces
(`docs/results/single-pass-baseline/`) showed where that falls short: the walls of a round
tower placed on the inner face, a missed door on a small detached building, a fence walled as
if it blocked sight, a self-check that models skip unless made to, and helper tools most
models never call. This feature replaces the one agent by a team, and lets the user have the
map cut into tiles.

| Deliverable            | What it is                                                                                   |
|------------------------|----------------------------------------------------------------------------------------------|
| The team               | An orchestrator and four roles (walls, portals, light sources, reviewer), used in every trace |
| Segmentation           | A switch in the screen; when on, the team works on one enlarged tile at a time                |
| Changeable geometry    | Items are shown when placed, as provisional; they can be changed, removed and accepted, live  |
| Contract 1.1.0         | The additions to the workspace contract that carry the switch and changeable geometry         |
| Stand-in scenario      | A seventh scenario in which items are placed, changed, removed and accepted                   |
| Single agent, retained | Feature 3's agent, selectable only by a configuration setting, for comparison                 |
| Results                | The traces made during the feature, and the castle traced segmented by each provider's strongest model |

**Terms.** The terms of Features 2 and 3 hold. In addition:

- The *team* is the orchestrator and the four roles together.
- A *role* is one of walls, portals, light sources and reviewer. A role's work on one tile is
  one *conversation*: its own prompt, its own tools, nothing carried over from another
  conversation except what this specification says is handed over.
- A *tile* is a rectangular part of the working image, on whole cells. An unsegmented trace
  has one tile, the whole map.
- The *brief* is the orchestrator's short description of the map, given to every role.
- The *final check* is the orchestrator's one look at the whole result after the last tile.
- To *place* an item is what Feature 3 called to commit it: the model's decision that the
  item goes on the map. It is shown at once.
- A placed item is *provisional* until it is *accepted*. An accepted item changes only in the
  final check.
- To *open a wall* is to cut a wall at two points, remove the piece between them and put a
  portal there, as one action.
- A *send-back* is the reviewer returning a tile to the roles with what to fix.

**How a trace runs, in one paragraph.** The user confirms a grid, sets the switch and starts
a trace. The orchestrator looks at the whole map and writes the brief. Then, for each tile in
order: the walls role places walls, the portals role places portals and may open walls, the
light-sources role places light sources, and the reviewer accepts the tile, removes or
changes items, or sends the tile back once. Every item appears on the screen when it is
placed, looking provisional; when the reviewer accepts the tile its items turn accepted in
front of the user. After the last tile the orchestrator looks at the whole result and may
add, change or remove anything. When it ends, everything on the map is accepted and the trace
is completed. Whenever the trace stops instead, what is on the map is what can be exported.

## Clarifications

### Session 2026-12-13

- Q: How should a screen built for contract 1.0 be kept from running a trace against a
  backend that changes and removes items? → A: The contract stays 1.1.0. The start of a
  trace states that the screen understands changeable geometry, and the real backend
  refuses a start without it, with a plain message (OQ-1, FR-057).
- Q: When a trace finishes its final check but one or more tiles failed, is the downloaded
  file reported as complete or as partial? → A: Partial. The trace still ends as completed;
  the export is reported as partial whenever any tile failed, and the record says which
  (OQ-6, FR-051).
- Q: When one role of a tile fails, do the roles after it still work on that tile? → A:
  Yes. The remaining roles work on the tile with what is on the map and the reviewer
  reviews it; the tile is still recorded as failed and named to the user. Only a failed
  reviewer leaves the tile's items provisional (FR-052).
- Q: When a map is cut into many tiles and the feed lines are not enough for all of them,
  what gives way: the detail of the feed, or the limit? → A: The limit, with conditions.
  The feed scrolls and the configured most is raised to 2,000 lines, a default of the
  shared configuration, not fixed in code. The measuring is one check that the screen stays
  responsive with the feed full at that limit, at laptop width; no other measurement work.
  If a trace would still exceed the limit, the allowances per tile apply: notes and
  tool-call lines are left out, with one line saying how many. Lines for changes, removals
  and failures are never left out (FR-046, FR-047, FR-065, SC-010, SC-019).
- Q: May a role change or remove an item it placed while still in its first turn on a
  tile, or only after a send-back? → A: Both. A role may change or remove its own
  provisional items of the tile in its first turn and again after a send-back (FR-026).

### Session 2026-12-14

- Q: The first real traces showed agents ending their turn on the hand-over picture alone.
  May the backend stop that? → A: Once. The first ending of a conversation that skipped
  something is answered with what it skipped, and the second is accepted. The backend only
  measures and reports; what to do stays the agent's decision (FR-019a).
- Q: The segmented traces of the tavern and the castle placed doors twice across a seam and
  left a wall over two doors. What is added? → A: A measurement of doubles, answered once
  to the reviewer and the final check (FR-019a); earlier tiles' portals and light sources
  in the hand-overs (FR-021a); the scale to ask for and areas that fit one picture in the
  answer about closeness, which the final check of a segmented trace no longer gets
  (FR-019a); and segmented limits that grow with the tiles (FR-054).
- Q: The castle's hall door was placed as two portals end to end across a seam, and the
  wall beyond it went on 0.1 cells off line without the walls role being told. What is
  added? → A: A portal is not split at a tile's edge (FR-020a); portals end to end on one
  line are told with the doubles; and the free end of an earlier tile's portal inside the
  tile counts as an unconnected end (FR-019).
- Q: Which real traces does User Story 6 still need? → A: Reduced by the owner. The castle
  traced segmented by the team once with the strongest model of each provider (Opus, Sol,
  Neon), started by the owner in the screen, to show that the team works with all three
  providers; and the traces made during the feature listed with their numbers. The
  comparison matrix (three ways of tracing, a map wider than 40 columns, with and without
  candidate lines) and SC-016 to SC-018 are deferred to the evaluation feature, which scores
  traces against reference maps: the comparison is better made by scoring than by eye.
- Q: In the provider traces a reviewer opened a door up to the seam, leaving it in two
  pieces, and another removed doors where the brief saw none. What is added? → A: The rule
  of FR-020a holds for the reviewer too, and its hand-over says which edges of the tile are
  edges of the map. When it is unclear whether an opening between two structures has a door,
  a portal is placed or kept; it is removed only when the map plainly shows no opening there,
  because a portal can be opened in play and a wall cannot (FR-040a). The segmented limits
  per tile rise to 1.00 USD and 360 seconds (FR-054). The traces and the changes are in
  `docs/results/orchestrated-trace/README.md`, changes 21 to 23.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - See geometry that can still change (Priority: P1)

The user watches a trace in which items do not only appear. An item appears as provisional,
visibly different from an accepted one. Some items move, some are removed, a wall is opened
and a portal takes the place of the cut piece, and when a tile is accepted its items turn
accepted. The counts follow the map at every moment, and each change and removal is a line in
the thinking feed with who made it and why.

**Why this priority**: The team's whole way of working (place, review, correct) cannot be
shown by a screen that only knows items that appear once and stay. Without this the user
would see a map that differs from the file they download. It is also testable with no model
at all, against the stand-in.

**Independent Test**: With the stand-in in its new scenario, start a trace and check, event
by event, that the map, the counts and the feed show each placement, change, removal, opened
wall and acceptance, and that the downloaded sample file is offered as before.

**Acceptance Scenarios**:

1. **Given** a running trace, **When** an item is placed, **Then** it appears on the map at
   once as provisional, and a provisional item differs from an accepted one by something
   other than colour (for example a broken line against a solid one).
2. **Given** provisional items on the map, **When** their tile is accepted, **Then** they
   take the accepted look, and the user can see that it happened.
3. **Given** an item on the map, **When** it is changed, **Then** it is redrawn at its new
   position at once and a feed line says who changed it and gives a short reason.
4. **Given** an item on the map, **When** it is removed, **Then** it disappears at once and
   a feed line says who removed it and gives a short reason.
5. **Given** a wall on the map, **When** it is opened for a portal, **Then** the map goes in
   one step from the whole wall to its remaining pieces with the portal between them; no
   state in between is ever drawn.
6. **Given** any moment of a trace, **When** the user reads the counts in the status area,
   **Then** they equal the walls, portals and light sources on the map at that moment.
7. **Given** a trace that ends in any way, **When** the ending is shown, **Then** its counts
   equal the items on the map, provisional ones included.
8. **Given** the keyboard alone and a viewport 1280 px wide, **When** the user runs the
   scenario, **Then** everything above can be reached and read.

---

### User Story 2 - A team traces the whole map (Priority: P1)

The user starts a trace with the switch off. They see the brief being written, then walls,
portals and light sources appear as three different roles place them, then a review in which
some items are removed or changed and the rest accepted, then a final check of the whole
result. The file they download contains exactly what the map shows.

**Why this priority**: This is the feature. Every trace from now on runs this way, and the
segmented trace is the same thing repeated per tile.

**Independent Test**: With recorded or hand-written model turns for each role on a sample
map, run the whole flow in the screen with the switch off. Check the order of the phases,
that each role used only its own tools and received what it is to be handed, that the
reviewer's decisions are carried out and nobody else's, and that the export equals the map.

**Acceptance Scenarios**:

1. **Given** a confirmed grid and the switch off, **When** the user starts a trace, **Then**
   the phases are reported in this order: the brief, then the one tile with the role at work
   (walls, portals, light sources, reviewer), then the final check.
2. **Given** the brief has been written, **When** any role starts work, **Then** it has been
   given the brief, and the brief says what the map's walls, portals and light sources look
   like and what must not be traced.
3. **Given** the walls role has finished, **When** the portals role starts, **Then** it is
   shown the tile with the placed walls drawn in.
4. **Given** the portals role finds a door at a place drawn as wall, **When** it opens the
   wall by naming the wall and the two ends of the opening, **Then** the wall's remaining
   pieces and the new portal meet end to end with no gap and no overlap.
5. **Given** the three roles have finished, **When** the reviewer starts, **Then** it is
   shown the tile with every placed item drawn over it, and the brief.
6. **Given** the reviewer judges items wrong, **When** it removes them or sends the tile
   back with what to fix, **Then** the removals are carried out at once, and after a
   send-back the named roles work on the tile again and the reviewer looks once more.
7. **Given** a second round of review, **When** the reviewer finishes, **Then** it has
   accepted what it judges right and removed the rest; it cannot send the tile back again.
8. **Given** all tiles are done, **When** the final check runs, **Then** the orchestrator is
   shown the whole result drawn over the map, may add, change, remove and open walls
   anywhere, and when it ends every item on the map is accepted and the trace is completed.
9. **Given** a completed trace in which no tile failed, **When** the user downloads the
   file, **Then** it is reported as complete and contains exactly the items on the map.
10. **Given** any item in the export, **When** its history in the trace record is read,
    **Then** it was placed by a model's decision, and every change or removal of any item
    was a model's decision; no item was created, classified, moved or removed by code alone.

---

### User Story 3 - Have the map cut into tiles (Priority: P2)

Before starting, the user turns on "Segment the map" at the top of the Model step. The map
is cut into overlapping tiles by a fixed rule, and the team works on one enlarged tile after
another. The user sees which tile and which role is at work. Walls that cross from one tile
into the next connect. The choice is remembered for the next visit.

**Why this priority**: The team already works without it (User Story 2). Segmentation is
what should make large and detailed maps traceable, and the results of User Story 6 are to
show whether it does.

**Independent Test**: Check the cutting rule alone against hand-calculated cases. With
hand-written model turns, run a segmented trace of a sample map and check the order of
tiles, what each role is shown, that positions are in cells of the whole map, and that a
wall continued across a seam ends exactly on the neighbour's wall.

**Acceptance Scenarios**:

1. **Given** a backend that offers segmentation, **When** the Model step opens, **Then** a
   switch "Segment the map" is at its top, off on a first visit, with one line saying what
   it does.
2. **Given** a backend that does not offer segmentation, **When** the Model step opens,
   **Then** the switch is not shown and traces start unsegmented.
3. **Given** the user set the switch, **When** they return in a later visit, **Then** it is
   as they left it.
4. **Given** a running trace, **When** the user looks at the switch, **Then** it cannot be
   changed.
5. **Given** the switch on and a map larger than one tile, **When** the trace runs, **Then**
   the map is cut into tiles of the configured size with the configured overlap, the tiles
   are worked on one after another in the stated order, and each phase names the tile's
   number out of the total and the role at work.
6. **Given** the switch on and a map no larger than one tile, **When** the trace runs,
   **Then** it runs as a trace with one tile.
7. **Given** a tile, **When** a role is shown it, **Then** the picture is enlarged and
   carries the whole map's cell numbers along its edges, and every position the role gives
   is in cells of the whole map.
8. **Given** a tile next to tiles already worked on, **When** the walls role starts,
   **Then** the walls already on the map inside its picture are drawn in, and a wall it
   continues across the seam starts exactly at the end of the wall it continues.
9. **Given** a segmented trace, **When** a feed line is shown, **Then** it is marked with
   the role and the tile it comes from.
10. **Given** the same map and model, **When** it is traced unsegmented and segmented,
    **Then** everything except the cutting is the same: the same roles, hand-overs, checks,
    endings and export.

---

### User Story 4 - Stop or fail without losing what is on the map (Priority: P2)

A trace is cancelled, fails, reaches its cap or its time limit, or the page is closed.
Whatever was on the map at that moment, accepted or provisional, stays and can be exported
as a partial file. When a single tile goes wrong, only that tile fails: the user is told
which, and the trace goes on with the next.

**Why this priority**: A segmented trace costs several times what a single pass costs. The
rules of Feature 3 already protect the user's money and work; they must hold for a trace
that is now many conversations long, and one bad tile must not cost the others.

**Independent Test**: With hand-written model turns, run traces that are cancelled during
each role, that reach the cap and the time limit mid-tile, whose stream is closed, and in
which one tile's role runs out of steps or gives unusable output. Check the ending, that
nothing was removed, that the export is partial, and that later tiles were worked on.

**Acceptance Scenarios**:

1. **Given** a running trace with provisional and accepted items, **When** it is cancelled,
   fails, is capped, reaches its time limit or loses its stream, **Then** every item on the
   map stays, none is removed or changed because of the stop, and the export contains all
   of them and is reported as partial.
2. **Given** a running trace, **When** the user cancels during any role's model call,
   **Then** the trace ends as cancelled within 2 seconds and no further model call or
   toolbox call is made.
3. **Given** a tile whose role runs out of steps, or whose output cannot be used after the
   configured corrections, **When** that happens, **Then** that tile fails alone: the items
   already shown stay, the feed says in plain language which tile failed and why, the
   roles after it still work on the tile and the reviewer reviews it, and the trace goes
   on to the next tile.
4. **Given** a trace in which a tile failed, **When** the final check ends, **Then** the
   trace is completed, the failed tile is still named in the feed and in the record, and
   the export is reported as partial.
5. **Given** a provider failure that persists, the budget cap or the time limit, **When**
   it happens in any conversation, **Then** the whole trace ends as Feature 3 ends it, and
   everything shown is kept.
6. **Given** an unsegmented and a segmented trace, **When** each runs, **Then** each is
   held to its own configured budget cap and total time.

---

### User Story 5 - Compare ways of tracing and see what each role did (Priority: P2)

The project owner traces the same map by the single agent and by the team, with and without
candidate lines handed over, and with a cheaper model for tracing and a stronger one for
review. Each is chosen by a configuration setting, not in the screen. The trace record says
which way was used, which model each role used, and how often each role called each toolbox
tool on each tile.

**Why this priority**: The results of User Story 6 depend on it, and it is how the owner
finds out whether the team and the hand-overs are worth their cost.

**Independent Test**: Start the backend with each setting in turn and check, with
hand-written model turns, which agent runs, what the walls role is handed, which model each
conversation was sent to, and what the record says.

**Acceptance Scenarios**:

1. **Given** the configuration selects the single agent, **When** a trace is started from
   the screen, **Then** Feature 3's agent traces the map, the switch is not shown, and the
   record says the single agent was used.
2. **Given** the default configuration, **When** a trace is started, **Then** the team
   traces the map; the screen has no control that selects the single agent.
3. **Given** candidate lines are handed over, **When** the walls role starts on a tile,
   **Then** it is shown the tile's candidate lines drawn and numbered and given their
   positions, without having asked. **Given** the setting is off, **Then** it is not, and
   it can still ask for candidate lines itself.
4. **Given** the configuration gives the reviewer its own model, **When** a trace runs,
   **Then** the reviewer's calls go to that model and every other role's to the model the
   user picked, and the record names the model of each role.
5. **Given** a role's configured model belongs to a provider with no key, **When** the user
   starts a trace, **Then** the start is refused as "provider key missing".
6. **Given** a finished trace, **When** its record is read, **Then** toolbox calls are
   counted per role and per tile, with handed-over calls counted apart from calls a model
   asked for.

---

### User Story 6 - Results that show what the team and the tiles change (Priority: P3)

The project owner runs real traces and keeps their counts, time, cost, toolbox calls and
pictures beside the single-pass baseline. Reduced on 2026-12-14 (see Clarifications): the
traces show that the team works with all three providers; comparing ways of tracing is
deferred to the evaluation feature.

**Why this priority**: It is the evidence for or against this feature, but it needs
everything above to exist first and needs paid keys.

**Independent Test**: The results folder holds the traces listed below, each with its
counts, time, cost and toolbox calls from its record.

**Acceptance Scenarios**:

1. **Given** the castle, **When** the results are complete, **Then** it was traced
   segmented by the team once with the strongest model of each provider (Opus, Sol, Neon),
   each trace started by the owner in the screen, with its counts, time, cost and toolbox
   calls.
2. **Given** the traces made during the feature (Sonnet on the tavern, the castle and the
   mine), **When** the results are read, **Then** each is listed with its counts, time, cost
   and toolbox calls from its record.
3. **Given** each trace, **When** the results are read, **Then** its pictures are saved
   beside those of the single-pass baseline.

The former scenarios (the castle and the tavern traced three ways per provider, a map wider
than 40 columns unsegmented and segmented, the castle with and without candidate lines, and
a verdict per castle trace on the round tower, the small detached building and the fenced
area) are deferred to the evaluation feature by the owner's decision of 2026-12-14.

---

### Edge Cases

- **A tile's role places an item outside its tile**: refused, the model is told why, and it
  appears in the feed as a failed action. The final check may place anywhere.
- **A role tries to change or remove an item it may not touch** (an accepted item, an item
  of another tile, an item that does not exist): refused in the same way.
- **A change would make an item unexportable** (outside the working image, zero length):
  refused whole; the item stays as it was.
- **An opening is named that does not lie on the named wall** (an end farther from the wall
  than the configured tolerance, both ends at one point, or an opening longer than the
  wall): refused; nothing changes.
- **An opening reaches a wall's end**: no piece of zero length is made; the wall leaves one
  piece, or none when the opening is the whole wall.
- **A door spans two walls** (at a corner, or along a curve made of short walls): one
  opening names one wall. The agent opens each wall in turn or removes and replaces them.
- **The reviewer removes everything on a tile**: the tile is accepted with nothing on it.
- **The reviewer asks for a second send-back**: refused; it is told to accept or remove.
- **A send-back names a role with nothing to fix**: only the roles named work again.
- **The reviewer itself runs out of steps or gives unusable output**: the tile fails; its
  items stay provisional until the final check ends.
- **A role fails in the round after a send-back**: as in the first round; the roles after
  it and the reviewer still work.
- **The walls role fails having placed nothing**: the portals and light-sources roles still
  work on the tile, and the reviewer sees what they placed.
- **A failed tile's neighbour**: the failed tile's items are on the map and are drawn into
  the neighbour's picture like any others.
- **Every tile fails**: the final check still runs on what is on the map.
- **The orchestrator's brief or final check cannot be used, or the final check runs out of
  steps**: the trace ends as failed; what is on the map is kept.
- **The cap or the time limit is reached between two tiles or mid-tile**: the trace ends
  there; the tiles not reached are never reported as worked on.
- **Cancel arrives while a wall is being opened**: the opening happens whole or not at all.
- **An item sits in the overlap of two tiles**: it is placed once, by the first tile that
  sees it. The later tile is shown it and is told not to place it again; nothing removes a
  duplicate except a reviewer or the final check.
- **Overlap not smaller than the tile size, or a tile smaller than the overlap allows**:
  an inconsistent setting; the backend refuses to start and names it.
- **The handed-over candidates are cut short by the toolbox's maximum**: the walls role is
  told so and can ask for more itself.
- **The feed allowance of a tile is used up** (see FR-047): further notes and tool calls of
  that tile are not sent to the feed, one line says how many were left out, and all of them
  are in the record. Lines for changes, removals, opened walls and failed tiles are still
  sent. The map keeps following every event.
- **The number of items on the map reaches the configured most**: the trace ends as failed,
  as in Feature 3; everything on the map is kept.
- **The screen receives a change, removal or acceptance for an item it does not have**: the
  screen and the backend no longer agree. The screen treats this as it treats lost events:
  the trace is shown as failed, and nothing is silently skipped.
- **A screen built for contract 1.0 meets this backend**: see "Contract 1.1.0" and OQ-1.
- **The single agent is selected and the switch was remembered as on**: the switch is not
  shown and the trace is unsegmented; the remembered choice is kept for later.

## Requirements *(mandatory)*

Requirements of Feature 3 that this feature does not mention hold unchanged for the team:
map and grid (its FR-009 to FR-017), the confirmed grid supplied to every toolbox call
(FR-024), the fixed shape of every model answer (FR-025), the export (FR-051 to FR-058),
providers and keys (FR-059 to FR-065), cost and records (FR-066 to FR-071), the stream
(FR-040, FR-041) and the secrecy rules. Requirements below that replace one of Feature 3's
say so.

### Functional Requirements

#### Who traces

- **FR-001**: Every trace started from the screen MUST be traced by the team: the
  orchestrator and the four roles, whether the map is segmented or not. An unsegmented trace
  is a trace with one tile, and nothing but the cutting MUST differ between the two.
- **FR-002**: The single agent of Feature 3 MUST remain in the code and MUST be selectable
  only by one setting of the shared configuration. The screen MUST have no control for it.
  When it is selected, the backend reports that it does not offer segmentation, and the
  trace runs as Feature 3 specifies, under contract 1.1.0.
- **FR-003**: The model alone MUST decide every item. No toolbox tool and no backend code
  MUST create, classify, move or remove an item by itself. Removing an item is a decision
  of a reviewer, of the role that placed it, or of the final check. (The exact cutting of a
  wall that a model decided to open is carried out by code, FR-027.)

#### Segmentation and tiles

- **FR-004**: The Model step of the screen MUST have, at its top, a switch labelled
  "Segment the map", off by default, with one line that says what it does. It MUST be
  unavailable while a trace runs, and its state MUST be remembered between visits with the
  other preferences.
- **FR-005**: A backend MUST say in its settings whether it offers segmentation. When it
  does not, the screen MUST NOT show the switch and MUST start traces unsegmented.
- **FR-006**: Starting a trace MUST carry the user's choice. A start that does not carry it
  is unsegmented.
- **FR-007**: When segmentation is on, deterministic code, never a model, MUST cut the
  working image into a grid of rectangular tiles on whole cells: every tile of the
  configured size in cells (smaller only where the map is smaller than a tile in that
  direction), the fewest tiles per direction that cover the map with at least the configured
  overlap between neighbours, spread evenly. The same map and settings MUST always give the
  same tiles.
- **FR-008**: A map no larger than one tile in both directions MUST be traced as a single
  tile even with the switch on.
- **FR-009**: Tiles MUST be worked on one after another, never two at once, in this order:
  row by row from the top, each row from left to right.
- **FR-010**: Every picture of a tile given to a model MUST be enlarged by the configured
  rule and MUST carry the whole map's cell numbers along its edges. Every position a model
  gives or is given MUST be in cells of the whole map. With segmentation off, the one tile
  is the whole map, shown as Feature 3 shows it.
- **FR-011**: A role working on a tile MUST be able to place items only inside that tile.

#### The orchestrator

- **FR-012**: Before any tile, the orchestrator MUST be shown the whole working image once
  and MUST write the brief: the map's style; what its walls look like; what portals and
  light sources look like on this map; and what must not be traced (for example fences,
  furniture, floor patterns). The brief has a configured longest length.
- **FR-013**: Every conversation of every role, and the final check, MUST be given the
  brief, unchanged.
- **FR-014**: After the last tile, the orchestrator MUST be shown, once, the whole result
  drawn over the map, and asked to look for what only shows at that scale: a building with
  no door, a room left open, a wall that stops at a tile's edge, something walled that the
  brief said to leave.
- **FR-015**: In the final check the orchestrator MAY add, change and remove items anywhere
  on the map, accepted or provisional, and MAY open walls. Its actions MUST pass the same
  checks as any role's (FR-030).
- **FR-016**: When the orchestrator ends the final check, every item on the map MUST become
  accepted, the user MUST see that, and the trace MUST end as completed. Nothing else ends
  a trace as completed.

#### The roles

- **FR-017**: Each tile MUST be worked on by four roles in this order: walls, portals,
  light sources, reviewer. Each role's work on a tile MUST be a separate conversation with
  its own short prompt and its own stated subset of the toolbox (see Assumptions for the
  subsets). A role MUST NOT be able to call a tool outside its subset.
- **FR-018**: The walls role MUST receive: the tile; the brief; the walls already on the
  map inside the tile's picture, drawn in; and, unless turned off (FR-037), the tile's
  candidate lines from the toolbox, drawn and numbered, with their positions. It chooses
  which candidates are walls and adds walls the candidates missed.
- **FR-019**: Where a wall continues across a seam, the walls role MUST start its wall
  exactly at the end of the wall it continues. Before it ends its work on a tile, it MUST
  be told which ends of earlier tiles' walls inside its tile have nothing connected to
  them, and which free ends of earlier tiles' portals there: an end of a portal with no
  wall and no other portal at it, from which the wall is still to go on. What to do about
  each remains its decision.
- **FR-019a**: When an agent ends its turn having skipped something the backend can
  measure, the backend MUST answer that ending once with what was skipped, and MUST accept
  the agent's next ending whatever it did in between. The backend only measures and
  reports: it MUST NOT create, move or remove anything, and what to do remains the agent's
  decision (as in FR-019).
  - The portals role's `done`, the reviewer's `accept_tile` and the final check's
    `end_check` are answered with the areas of the tile (of the whole map for the final
    check) that hold or touch a placed item and that the conversation was never shown
    closely. A cell is shown closely by a picture the conversation was given, its hand-over
    included, that shows the cell at `close_look_px_per_cell` pixels per cell or more. The
    areas are a short list of ranges of cells. The answer states the scale to ask for, no
    area is larger than one picture at that scale can show closely, and the areas that hold
    the most items come first. In a segmented trace the final check is not answered for
    this: every tile had its reviewer.
  - The reviewer's `accept_tile` and the final check's `end_check` are also answered with
    the doubles: two walls, or two portals, that overlap along their length, and a portal
    that lies along a wall that was not opened; and two portals that touch end to end on
    one line (FR-020a). Each is named with both its items. They are measured with
    `near_miss_cells`, as the near misses are.
  - The final check's `end_check` is also answered with the near misses of the whole map:
    the ends of walls that lie within `near_miss_cells` of another wall without touching
    it.
  - The walls role's `done` is answered with the ends of its own walls that lie within
    `near_miss_cells` of another wall without touching it, naming the walls, and says that
    `join_endpoints` closes them. This is the same answer as FR-019's: on a segmented map
    it also lists the unconnected ends of earlier tiles.
  - An ending with nothing skipped ends the conversation at once. An answer of this kind
    does not add to the conversation's steps: an ending at the conversation's last step is
    accepted, since nothing could follow it. Each such answer is one feed line that may be
    left out (FR-047), and the trace record states it on the conversation's line with what
    was listed.
- **FR-020**: The portals role MUST receive the tile with the walls placed on it drawn in,
  and the brief. It places portals in openings and MAY open walls of its tile (FR-027).
- **FR-020a**: A portal MUST NOT be split at a tile's edge. The portals role does not place
  a door, window or gate that reaches an edge of its tile, unless that edge is an edge of
  the map: the neighbouring tile shows it whole and places it. Its hand-over says which
  edges of the tile are edges of the map. Two portals that touch end to end on one line
  are measured with the doubles (FR-019a) and told to the reviewer and the final check as
  one door in two pieces.
- **FR-021**: The light-sources role MUST receive the tile and the brief, and places light
  sources.
- **FR-021a**: As the walls role is handed the walls of earlier tiles inside its tile
  (FR-019), the portals role MUST be handed the portals, and the light-sources role the
  light sources, that earlier tiles placed inside its tile: drawn in, listed, and marked
  as already placed and not to be placed again.
- **FR-022**: The reviewer MUST receive the tile with every item placed on it drawn over
  it, and the brief. It MAY remove or change provisional items of its tile, MAY open walls
  of its tile, and MUST end by either accepting the tile or sending it back.
- **FR-023**: A send-back MUST say which roles are to work again and what each is to fix.
  Those roles then work on the tile again, in the usual order, each shown the tile as it
  now is and what it is to fix; the reviewer then reviews again.
- **FR-024**: The number of rounds of review MUST be configured. In the last round the
  reviewer MUST NOT be able to send the tile back: it accepts what it judges right and
  removes the rest. With the default of two rounds a tile is sent back at most once.
- **FR-025**: When the reviewer accepts a tile, every provisional item of that tile MUST
  become accepted at once.
- **FR-026**: Who may do what to an item MUST be exactly this, and anything else MUST be
  refused with a reason given to the model:

  | Who                                   | Where          | May                                                                 |
  |---------------------------------------|----------------|---------------------------------------------------------------------|
  | Walls, portals or light-sources role  | Its tile       | Place items of its kind; change or remove provisional items it placed on this tile, in its own turn and again after a send-back |
  | Portals role, in addition             | Its tile       | Open a provisional wall of this tile                                 |
  | Reviewer                              | Its tile       | Change or remove any provisional item of this tile; open a provisional wall of this tile; accept; send back |
  | Orchestrator, in the final check      | The whole map  | Place, change or remove any item, accepted or provisional; open any wall |

- **FR-027**: To open a wall, the agent names the wall and the two ends of the opening.
  Deterministic code MUST then, as one action: put each named end onto the wall's line; cut
  the wall there; remove the piece between; and place a portal whose ends are exactly the
  cut points. The remaining pieces of the wall and the portal MUST meet with no gap and no
  overlap, and no piece of zero length MUST be made. The agent decides that the wall is
  opened and where; code decides nothing else.
- **FR-028**: An opened wall MUST reach the screen as one event, so that the map never
  shows the wall cut without its portal or the portal over the uncut wall.
- **FR-029**: A named opening MUST be refused, and nothing changed, when an end is farther
  from the wall than the configured tolerance, when the two ends coincide, or when the
  agent may not touch that wall (FR-026).
- **FR-030**: Every placement and change MUST pass Feature 3's checks before it is carried
  out: inside the working image; of non-zero length for a wall or portal; an identifier not
  in use. A role's placement MUST also be inside its tile. An action that fails is refused
  whole, the model is told why, and the backend MUST NOT repair it.

#### What the user sees

- **FR-031**: An item MUST be shown on the map the moment it is placed, in segmented and
  unsegmented traces alike. This replaces Feature 3's FR-029: a placed item can now be
  changed, removed and accepted, by the rules of FR-026 only.
- **FR-032**: A provisional item MUST look different from an accepted one in a way that
  does not rely on colour alone. The change from provisional to accepted MUST be visible
  when it happens.
- **FR-033**: Every change, removal, opened wall and acceptance MUST be shown on the map
  as it happens.
- **FR-034**: Every change, removal and opened wall MUST appear in the thinking feed with
  who made it (the role and, when segmented, the tile) and a short reason given by the
  model that decided it. One action is one line, whatever number of items it names.
- **FR-035**: The counts in the status area MUST equal the walls, portals and light sources
  on the map at every moment, provisional and accepted together, and the counts of every
  ending MUST equal the map at that moment.
- **FR-036**: Phases MUST tell the user where the trace is: the brief; then each tile, with
  its number out of the total and the role at work; then the final check. In an
  unsegmented trace the tile's phases name the role only. A role working again after a
  send-back is shown as such. Phase texts come from the configuration and the backend, and
  reach the screen only through the contract; this replaces Feature 3's fixed list of five.

#### Pushing the models onto the toolbox

- **FR-037**: The handing-over of candidate lines to the walls role MUST be one setting of
  the shared configuration, on by default. When it is off, the walls role is given the same
  things less the candidates, and may still ask the toolbox for them.
- **FR-038**: Tool results MUST be handed over as starting material where this
  specification says so: the candidate lines to the walls role, the walls drawn in to the
  portals role, everything drawn over the tile to the reviewer, the whole result drawn over
  the map to the final check. A hand-over is prepared by the backend through the toolbox
  before the conversation starts; it creates no item.
- **FR-039**: Each role's prompt MUST name the tools of its subset and say when to use
  each.
- **FR-040**: The walls role's prompt MUST say that walls may lie anywhere (on grid lines,
  through the middle of cells, diagonally, along curves) and that a wall is placed where it
  is drawn, never moved to fit the grid. It MUST state, as a rule of the project owner and
  before anything about tools, that a solid wall is traced as one line along the middle of
  its own thickness; and that a structure wide enough to walk on, with a parapet or edge
  wall on each side (a curtain wall with a wall-walk, a barbican, a bridge), is not one
  wall: each parapet is a wall, traced along its own middle, the walkway between them is
  left open, and a gate or door through such a structure has a portal on each parapet line
  it passes. It MUST
  direct the role to use `snap_points` only
  on ends that plainly lie on a grid line or a cell's middle, and never on diagonal, curved
  or otherwise off-grid walls; to use `join_endpoints` on all its walls, so that corners
  close wherever they are; and to follow the candidate chains of `detect_segments` along
  curves.
- **FR-040a**: When it is unclear whether an opening between two structures has a door,
  the portals role places a portal there and the reviewer and the final check keep or open
  one. A portal is removed only when the map plainly shows no opening there: a portal can
  be opened in play, a wall cannot. *The owner's rule of 2026-12-14.*
- **FR-041**: No backend code MUST apply `snap_points`, `merge_segments` or
  `join_endpoints` to placed items by itself. They act on what a model passes them, and
  their result goes on the map only by that model's placement or change.

#### Models

- **FR-042**: Every conversation MUST use the model the user picked, unless the shared
  configuration gives its role (orchestrator, walls, portals, light sources, reviewer) a
  model of its own. Choosing a model per role in the screen is out of scope.
- **FR-043**: A trace MUST be refused as "provider key missing" when the provider of any
  model it would use has no key, and the backend MUST refuse to start when a role's
  configured model is not one of the configured models.
- **FR-044**: The cost of a trace MUST be the sum over all its model calls, each priced by
  the model that was called. The completed ending names the model the user picked.

#### Feed, record and limits

- **FR-045**: The thinking feed MUST show each agent's notes and toolbox calls, each marked
  with its role and, when segmented, its tile, within the texts the contract already
  carries.
- **FR-046**: The configured most feed lines of a trace MUST default to 2,000, in the
  shared configuration and not in code. The feed scrolls. A trace MUST NOT send more notes
  and tool-call lines than the allowances of FR-047 permit.
- **FR-047**: When a trace starts and its number of tiles is known, the configured most is
  divided: a configured share for the brief, a configured share for the final check, and
  the rest in equal allowances per tile. What a tile does not use passes to the tiles
  after it, and what they do not use to the final check. The backend counts every line it
  sends against the allowance of its part. When an allowance is down to its last line, the
  remaining notes and tool-call lines of that part are not sent; the last line says how
  many were left out. Lines for a change, a removal, an opened wall and a failed tile MUST
  never be left out: they are sent even when the allowance is used up. A trace therefore
  stays within the configured most except by such lines, whose number is bounded by the
  step limits. Nothing is left out of the trace record, and the map is never affected.
- **FR-048**: The trace record MUST hold, besides what Feature 3 requires: whether the team
  or the single agent traced; whether the map was segmented, and the tiles with their
  position and order; the brief; the model each role used; for every model call and toolbox
  call, its role and tile; toolbox calls counted per role and per tile, with handed-over
  calls counted apart; whether candidate lines were handed over; for each tile, its rounds
  of review and how it ended (accepted or failed, with the reason); for every item, who
  placed it and every change, removal and acceptance with who decided it and the reason;
  and the lines left out of the feed.
- **FR-049**: These limits MUST come from the shared configuration, none fixed in code: the
  budget cap and the longest total time of an unsegmented trace, and of a segmented trace;
  the steps per conversation of a role and of the final check; tile size and overlap; the
  rule of enlargement; rounds of review; the longest brief; the tolerance for an opening's
  ends; the feed shares of FR-047; the most candidates handed over; which agent traces;
  whether candidates are handed over; the model of each role, if any; the prompt of each
  role. Feature 3's rule on settings holds: a missing, unknown, malformed or inconsistent
  setting stops the backend at start and is named.

#### Endings and failures

- **FR-050**: The four endings, the partial export, cancel within 2 seconds, the dropped
  stream and the secrecy rules of Feature 3 MUST hold unchanged for the team, in every
  conversation.
- **FR-051**: Whenever a trace stops, however it stops, the items on the map at that moment
  MUST be exactly what the export contains, provisional items included. Nothing MUST be
  removed, changed or accepted because the trace stopped. The export is reported as
  complete only when the trace completed and no tile failed; in every other case it is
  reported as partial, and the record says why, naming any failed tile. This replaces Feature 3's FR-030 wording "committed items"
  by "items on the map".
- **FR-052**: A tile MUST fail alone when one of its conversations reaches its step limit,
  or gives output that cannot be used after the configured corrections. That conversation
  ends there and what it placed stays on the map. The feed names the tile and the cause in
  plain language. The roles after it MUST still work on the tile, with what is on the map,
  and the reviewer MUST review it; what the reviewer accepts becomes accepted as on any
  tile. The tile is recorded as failed whatever the reviewer does. When the conversation
  that fails is the reviewer's, the tile's items stay provisional. The trace then goes on
  to the next tile, or to the final check after the last.
- **FR-053**: A provider failure that persists, a refusal by the provider, the toolbox
  being unreachable, the budget cap, the limit on total time and the most items on the map
  MUST end the whole trace as in Feature 3, keeping everything shown. So MUST a brief or a
  final check that reaches its step limit or cannot be used.
- **FR-054**: The budget cap and the limit on total time MUST apply to the trace as a
  whole, all conversations together, with one pair of values for an unsegmented trace. For
  a segmented trace each of the two is a fixed part plus a part for each tile, so that the
  limits grow with the map (changed on 2026-12-14 from one fixed pair).

#### Contract 1.1.0 and the stand-in

- **FR-055**: The workspace contract MUST become version 1.1.0 by additions only. It gains:
  whether a backend offers segmentation, in its settings; the segmentation choice, in the
  start of a trace; whether a placed item is provisional; and events for an item changed,
  an item removed, a wall opened, and items accepted. Nothing of 1.0.0 is removed or
  changes meaning. The contract's files, version, generated code and contract tests change
  together.
- **FR-056**: The screen MUST change in four ways only: the switch (FR-004, FR-005);
  showing geometry that can still change (FR-031 to FR-035); and, by the owner's decision
  of 2026-12-14, the order of the last two steps of the side panel: the Tracing step comes
  before the Export step, so that Tracing is step 4 and Export step 5. Nothing else about
  either step changes: Tracing stays open or closed beside the other steps, and Export
  still opens when a trace completes. And, by the owner's decision of the same day, in a
  model's row of the Model step the "last used" mark comes before the model's speed, in
  the row and in what a screen reader reads; nothing else about the row changes. Phases, marks of role and tile and the notice of a
  failed tile MUST be carried by what the screen already shows.
- **FR-057**: The contract MUST state, and the real backend MUST enforce, the check of
  OQ-1: the start of a trace says that the screen understands changeable geometry, and a
  backend that may change or remove items MUST refuse a start that does not say so, with a
  plain-language message, before any model call.
- **FR-058**: A 1.1 screen MUST refuse a backend that reports 1.0, by the contract's
  existing rule, and say so.
- **FR-059**: The stand-in MUST report contract 1.1.0 and that it offers segmentation, MUST
  accept the segmentation choice, and MUST play its six scenarios exactly as before
  whatever the choice.
- **FR-060**: The stand-in MUST gain a seventh scenario in which items are placed as
  provisional, changed, removed, a wall is opened and items are accepted, ending as
  completed, so that the screen is tested offline. A recorded sequence of it MUST be among
  the contract's examples.

#### Testing and results

- **FR-061**: Every role and the orchestrator MUST be tested against recorded or
  hand-written model turns. The whole suite MUST run offline, with no key, at no cost.
  Tests are proportionate: one path per rule of this specification, not every combination.
- **FR-062**: The cutting of tiles (FR-007) and the opening of a wall (FR-027) MUST each be
  tested against hand-calculated cases.
- **FR-063**: The results of User Story 6 MUST be produced with real keys, on request of
  the project owner, and saved beside the single-pass baseline with their numbers and
  pictures. The owner checks the files in Roll20.
- **FR-065**: The screen MUST be checked once, at laptop width, with the feed full at the
  configured most (2,000 lines) and 2,000 items on the map, against the measures Feature 2
  used for 500 lines (its SC-007). No other measuring of the screen is part of this
  feature.
- **FR-064**: No check, test or validation for a screen width other than laptop width MUST
  be added anywhere.

### Contract 1.1.0: what an older screen would show wrongly

A screen built for 1.0 treats an event type it does not know as "an item was ignored" and
goes on. Against a backend that changes and removes items it would therefore:

- keep drawing an item that was removed, and draw a changed item at its old position;
- draw an opened wall whole, with no portal in it;
- show counts that differ from the counts of the ending, and from the file;
- show every item as final from the moment it was placed, so the user could not tell a
  reviewed item from an unreviewed one;
- let the user download a file whose geometry differs from the map on the screen, which
  breaks the rule that the screen shows what the export contains;
- fill the feed with "an item was ignored" lines.

Ignoring is safe for two of the additions only: the switch (a 1.0 screen starts unsegmented
traces) and the provisional mark (a 1.0 screen draws the item as placed).

**How the version check prevents it.** The contract's rule today is that a screen built for
`1.m` accepts a backend reporting `1.n` when `n >= m`. That stops a 1.1 screen from using a
1.0 backend. It does **not** stop a 1.0 screen from using a 1.1 backend: 1.1 is not below
1.0, so the screen would accept it. The existing check alone therefore does not prevent the
faults above. This specification closes the gap from the backend's side (FR-057); see OQ-1.

### Open Questions

Each question has the choice this specification makes so that planning can proceed. The
project owner may decide otherwise through `/speckit-clarify`.

- **OQ-1 The version check does not protect a 1.0 screen.** As shown above, a screen of 1.0
  accepts a backend of 1.1 and would show removed and changed items wrongly. *Choice made*:
  the version stays 1.1.0 as the feature description asks, and the check gains a second
  half: the start of a trace carries a statement that the screen understands changeable
  geometry, and a backend that may change or remove items refuses a start without it
  (FR-057). A 1.0 screen never sends it, so it can load a map and confirm a grid against
  this backend but cannot start a trace, and is told why. The stand-in's six old scenarios
  need no such statement. *Decided by the project owner on 2026-12-13.* *Alternative, not
  taken*: call the contract 2.0.0, because a 1.0 screen
  cannot work with a backend that removes items; the screen's existing check would then
  refuse outright. That contradicts the version the description names, so it is not chosen.
- **OQ-2 No toolbox tool opens a wall.** `clip_geometry` cuts by a rectangle, not at two
  points on a wall. *Choice made*: the cutting is deterministic, test-first code of the
  backend (FR-027, FR-062); the toolbox is not changed. *Alternative*: a new toolbox tool,
  which is a change to the toolbox's contract and is not made in this feature. *State at
  the feature's end: closed as chosen.* `open_wall` is the backend's, and was used by the
  portals role and by reviewers in the real traces.
- **OQ-3 Toolbox pictures carry no cell numbers.** `crop_region` and `overlay_geometry`
  return pictures without numbers along their edges. *Choice made*: the backend adds the
  numbered edges to every picture before a model sees it, with the drawing code Feature 3
  already has for its first view; the toolbox is not changed. *State at the feature's end:
  closed as chosen.*
- **OQ-4 `overlay_geometry` draws every wall in one colour.** Candidate lines and walls
  already on the map, drawn into one picture, differ only by their labels. *Choice made*:
  candidates are labelled with numbers and placed walls with their identifiers, and the
  prompt says which is which. If real traces show the walls role confusing them, a change
  to the tool is proposed to the project owner; it is not made here. *State at the
  feature's end: open.* No change to the tool was proposed: the faults the traces showed
  (`docs/results/orchestrated-trace/README.md`) were of reading the map, not of telling a
  candidate from a wall. Whether it happens is for the evaluation feature, which scores
  the walls.
- **OQ-5 `snap_points` describes itself as "most walls follow the grid".** That is the
  opposite of FR-040. *Choice made*: the walls role's prompt carries the rule of FR-040 and
  the role is given the tool under the backend's own description of it, as Feature 3 does
  for its actions; the toolbox's text is not changed. *State at the feature's end: closed
  as chosen.* None of the three provider traces called `snap_points`.
- **OQ-6 A trace with a failed tile ends as completed.** A failed tile does not stop the
  trace, so a completed trace can have a tile that was never finished. *Decided by the
  project owner on 2026-12-13*: the trace still ends as completed, but its export is
  reported as partial whenever any tile failed (FR-051); the failed tile is named in the
  feed and in the record. *Alternatives, not taken*: report the export as complete; end
  the trace itself as failed.
- **OQ-7 No sample map is wider than 40 columns.** All six sample maps are 25 by 25 cells.
  *Choice made*: the project owner supplies one map wider than 40 columns for the results;
  it is added to the sample maps under the same terms. *State at the feature's end: open,
  moved to the evaluation feature* with the comparison matrix (Clarifications, Session
  2026-12-14). No such map was added; every trace of the feature was of a 25 by 25 map.

### Key Entities

- **Team**: the orchestrator and the four roles of one trace.
- **Role**: walls, portals, light sources or reviewer; has a prompt, a subset of the
  toolbox, a step limit and a model.
- **Conversation**: one role's work on one tile in one round, or the brief, or the final
  check. Has its model calls, its toolbox calls and an outcome.
- **Brief**: the orchestrator's description of the map; one per trace; never changed.
- **Tile**: a rectangle of the working image in whole cells, with a number, a position in
  the order, its rounds of review and an outcome: accepted or failed. A failed tile may still have
  accepted items, when its reviewer finished.
- **Hand-over**: what the backend prepares for a conversation before it starts: a picture,
  candidate lines, what to fix.
- **Candidate line**: a line the toolbox found in a tile, with a number. Not an item.
- **Item**: a wall, portal or light source on the map. Has an identifier, coordinates in
  cells of the whole map, the tile and role that placed it, a state (provisional or
  accepted) and a history.
- **Change, removal, opening, acceptance**: what can happen to an item after it is placed,
  each with who decided it and, except acceptance, a reason.
- **Send-back**: the roles to work again and what each is to fix.
- **Final check**: the orchestrator's conversation over the whole result.
- **Segmentation choice**: on or off; a preference of the user, carried by the start of a
  trace.
- **Feed allowance**: the feed lines a part of the trace may send (FR-047).
- **Trace record**: Feature 3's record, extended as FR-048 says.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In the stand-in's seventh scenario, after every event the items drawn on the
  map and the counts in the status area equal the items the events so far leave. 20 runs
  out of 20.
- **SC-002**: A provisional and an accepted item of each kind can be told apart in a
  picture of the screen with all colour removed.
- **SC-003**: For every tested trace of the team, however it ends, the items in the
  exported file equal the items on the map at the ending: the same number of each kind,
  the same identifiers, coordinates equal to within one millionth of a cell.
- **SC-004**: In every tested trace, every item's history in the record starts with a
  placement by a model, and every change and removal has a role and a reason. No item
  appears, moves or disappears without one.
- **SC-005**: After every opened wall in the tests, each remaining piece of the wall shares
  an end with the portal to within one millionth of a cell, the pieces and the portal lie
  on the original wall's line, and their lengths add up to the original wall's length.
- **SC-006**: For every hand-calculated case of the cutting rule, the tiles are those
  calculated: every cell of the map is in at least one tile, neighbours share at least the
  configured overlap, and the order is the stated one.
- **SC-007**: With hand-written turns in which a wall continues across a seam, the wall of
  the later tile starts at the earlier wall's end to within one millionth of a cell.
- **SC-008**: In a tested trace of four tiles in which the second tile fails, the third and
  fourth are worked on, every item shown before the failure is still on the map, and the
  feed names the second tile.
- **SC-009**: After a cancel request the cancelled ending is sent within 2 seconds in 20
  runs out of 20, with the request arriving during a model call of each of the five agents
  in turn.
- **SC-010**: In a tested trace whose conversations all use every step and every action
  they are allowed, the notes and tool-call lines sent stay within the allowances, every
  line for a change, a removal, an opened wall and a failed tile is in the feed, the
  left-out lines are counted in the feed, and the record holds them all.
- **SC-011**: With the default configuration no trace can be started from the screen that
  the single agent traces; with the setting changed, every trace is. The screen is the
  same build in both cases.
- **SC-012**: With a model of its own configured for one role, 100% of that role's model
  calls in the record name that model and 100% of the others name the user's.
- **SC-013**: For every tested trace, the record's toolbox-call counts per role and per
  tile add up to the number of toolbox calls in the record.
- **SC-014**: A screen that does not state that it understands changeable geometry cannot
  start a trace against the real backend: 100% of such starts are refused before any model
  call. A 1.1 screen refuses a backend that reports 1.0.
- **SC-015**: With all network access to providers blocked and no key set, the whole test
  suite passes at a cost of zero, and the screen's suite passes against the stand-in in all
  seven scenarios.
- **SC-016**: The results folder holds, with counts, time, cost, toolbox calls and
  pictures: the castle and the tavern traced three ways with the strongest model of each of
  the three providers; one map wider than 40 columns traced unsegmented and segmented; and
  the castle traced with and without candidate lines.
  *Deferred to the evaluation feature by the owner's decision of 2026-12-14: the comparison
  is better made by scoring than by eye.*
- **SC-017**: For every castle trace in the results, the round tower, the small detached
  building and the fenced area each have a verdict (right or wrong, and what was wrong),
  given by the project owner from the file in Roll20.
  *Deferred to the evaluation feature by the owner's decision of 2026-12-14: the comparison
  is better made by scoring than by eye.*
- **SC-018**: In the team's real traces of the results, the walls role calls
  `join_endpoints` in every tile it places walls on, for every model. (In the baseline,
  one model of four called it at all.)
  *Deferred to the evaluation feature by the owner's decision of 2026-12-14: the comparison
  is better made by scoring than by eye.*

- **SC-019**: With 2,000 items on the map and 2,000 lines in the feed, at a viewport 1280
  px wide: typing in the columns field and toggling a layer each update the screen within
  200 milliseconds, and during a scroll of the feed from top to bottom no single frame
  takes longer than 100 milliseconds. Checked once.

Whether the team or the tiles trace a map better than the single agent is what the results
are to show; it is not a criterion this feature must meet. Scoring against reference maps
is a later feature.

## Assumptions

- **Suggested defaults**, all settings of the shared configuration and all placeholders to
  be tuned after the first real traces:

  | Setting                                          | Suggested default                         |
  |--------------------------------------------------|-------------------------------------------|
  | Who traces                                       | the team                                  |
  | Budget cap, unsegmented                          | 2.00 USD                                  |
  | Budget cap, segmented                            | 1.00 USD plus 1.00 USD per tile           |
  | Longest total time, unsegmented                  | 15 minutes                                |
  | Longest total time, segmented                    | 5 minutes plus 6 minutes per tile         |
  | Steps per conversation of a role                 | 20                                        |
  | Steps of the final check                         | 20                                        |
  | Tile size / overlap                              | 14 / 3 cells                              |
  | Enlargement of a tile's picture                  | to the largest image a model is given, at most 8 times |
  | Rounds of review                                 | 2 (one send-back)                         |
  | Candidate lines handed over                      | on, at most 60 per tile                   |
  | Tolerance for the ends of an opening             | 0.25 of a cell                            |
  | Longest brief                                    | 3,000 characters                          |
  | Most feed lines; share of brief / final check    | 2,000; 10 / 100                           |
  | Most items on the map                            | 2,000 (unchanged)                         |
  | A model of its own for a role                    | none                                      |

  With these, the 25 by 25 sample maps are cut into 2 by 2 tiles of 14 cells, and each tile
  is shown at twice its size.
- **Tool subsets**, to be fixed in the plan and held in the configuration:

  | Agent              | Toolbox tools                                                                 |
  |--------------------|-------------------------------------------------------------------------------|
  | Orchestrator, brief | none: one look at the whole map, one answer                                  |
  | Walls              | `crop_region`, `detect_segments`, `snap_points`, `merge_segments`, `join_endpoints`, `overlay_geometry` |
  | Portals            | `crop_region`, `overlay_geometry`                                             |
  | Light sources      | `crop_region`, `overlay_geometry`                                             |
  | Reviewer           | `crop_region`, `overlay_geometry`                                             |
  | Final check        | `crop_region`, `detect_segments`, `join_endpoints`, `overlay_geometry`        |

  Placing, changing, removing, opening a wall, accepting and sending back are actions of
  the backend, not toolbox tools. The toolbox's tools for working by area
  (`clip_geometry`, `translate_geometry`, `combine_areas`) are not used: positions are
  always in cells of the whole map and tiles are not merged after the fact.
- **Drafts remain**: as in Feature 3, a role works on drafts with its tools and then
  places. What changes is that a placed item is no longer final.
- **Feed allowance in practice**: the baseline's largest trace (41 steps, 44 toolbox calls)
  produced about 130 feed lines. With 2,000 lines, an unsegmented trace has 1,890 for its
  one tile, a trace of four tiles about 470 per tile, and a map of 60 by 60 cells (36
  tiles) about 50 per tile, each carried over when unused. Lines are left out only when a
  tile's conversations run long or the map has very many tiles.
- **Phases without a screen change**: the brief, each tile and the final check are the
  positions (tiles plus two in all); the role at work is part of the phase's text and is
  reported again when it changes. The plan must confirm that the screen as built shows a
  phase reported again at the same position correctly; if it does not, every role's turn
  becomes a position of its own.
- **The failed-tile notice and the marks of role and tile** use feed lines the screen
  already shows; the plan chooses which.
- **An unknown refusal kind on a 1.0 screen** (OQ-1) is shown with its message, as the
  contract's "not closed" lists imply. The plan confirms this on the screen as built.
- **The baseline may stand in for the single agent** in the results where the single
  agent's prompts and code are unchanged since those traces (Opus, Sol and Neon on both
  maps); otherwise the single agent is run again through its setting.
- **Cost of the results**: about 20 real traces. At the baseline's 0.4 to 0.65 USD per
  single pass and the suggested caps, the worst case is near 70 USD and the expected cost a
  fraction of it. The project owner decides when to run them.
- **Deviations for the plan's Constitution Check**, recorded here so they are not missed:
  - *Principle III, a model per role in the screen*: a role's model is set in the
    configuration only, by decision of the project owner.
  - *Principle IV, merging geometry across seams in code*: tiles are not merged after the
    fact. Each later tile's walls role connects to the walls already placed; code cuts
    tiles and opens walls, both deterministic and test-first.
  - *Principle V, segmentation correctable by the user*: the user chooses whether to
    segment; tile size and overlap are configuration, and the tiles cannot be edited.
  - *Principle VI, a failed area retryable on its own*: a failed tile fails alone and is
    not retried; the final check covers it. Tiles are worked on in sequence, each role in
    its own conversation.
  - *Principle VII, the original image*, and *Principle V, grid origin*: as recorded in
    Features 2 and 3.
  - *Principle VIII, the evaluation gate*: the evaluation run still does not exist. The
    traces of User Story 6 show that the team works with each provider; judging them against
    reference maps is the evaluation feature's (deferred on 2026-12-14).
- **Constraints carried over**: one user, one map, one trace at a time, held in memory;
  laptop width only, with no check for any other width; the toolbox used as it is (tool
  contract 0.1.0); the agents built with the orchestration library the constitution fixes;
  the backend in its own container.
- **Dependencies**: the toolbox of Feature 1; the screen, contract and stand-in of Feature
  2; the backend, adapters, record and recordings of Feature 3; the single-pass baseline;
  API keys of all three providers for the results; one map wider than 40 columns (OQ-7, moved
  to the evaluation feature); a Roll20 account that imports Universal VTT files.
- **Out of scope**: a model dividing the map; tiles worked on in parallel (the feature the
  owner has asked for next); merging tiles
  after the fact; choosing a model per role in the screen; scoring against reference maps;
  grid offsets; editing geometry by hand; retrying a failed tile; any change to the
  toolbox; any change to the screen beyond the four of FR-056.

## At the feature's end (2026-12-14)

**Decided during the feature**, each recorded where it applies:

- The contract stays 1.1.0 and a 1.0 screen cannot start a trace against this backend
  (OQ-1, FR-057); a trace with a failed tile ends completed with a partial export (OQ-6,
  FR-051); the roles after a failed role still work the tile (FR-052); the feed's most is
  2,000 lines (FR-065); a role may change its own provisional items in its first turn
  (FR-026). Session 2026-12-13.
- An ending that skipped something is answered once with what it skipped (FR-019a); doubles,
  and portals end to end, are measured and told to the reviewer and the final check
  (FR-019a, FR-020a); earlier tiles' items are in the hand-overs (FR-019, FR-021a); a portal
  is not split at a tile's edge, by the portals role or the reviewer (FR-020a); a portal in
  doubt is kept (FR-040a); the owner's rule of walls, solid and walkable (FR-040). Session
  2026-12-14.
- The segmented limits grow with the tiles: 1.00 USD and 300 seconds, and 1.00 USD and 360
  seconds for each tile (FR-054; `config/lightmaps.toml`).
- The screen: the Tracing step before the Export step, and the "last used" mark before a
  model's speed (FR-056).
- User Story 6 reduced to the castle traced segmented once with Opus, Sol and Neon; all
  three completed with every tile accepted. The traces, their figures and the 23 changes
  they caused are in `docs/results/orchestrated-trace/README.md`.
- Task T041, the switch end to end, dropped by the owner: the switch is the standard
  component, held by unit tests, and was used by hand in every segmented trace.

**Left for later**:

- *To the evaluation feature*: the comparison matrix of User Story 6 (three ways of
  tracing per provider, with and without candidate lines) and SC-016 to SC-018, which are
  better decided by scoring against reference maps than by eye; and the large map, wider
  than 40 columns, unsegmented and segmented (OQ-7).
- *To the next feature, which the owner has asked for*: tiles worked on in parallel.
- *Open questions*: OQ-2, OQ-3 and OQ-5 closed as chosen; OQ-4 and OQ-7 open, both for the
  evaluation feature. OQ-1 and OQ-6 were decided by the owner on 2026-12-13.
- The changes 21 to 23 have not yet been tried on a real trace.

## Feature description as given

The description passed to `/speckit-specify` on 2026-12-13, kept whole because this
specification is derived from it.

> Build Feature 4 of VTT Lightmap Tracer: the orchestrated trace, with optional segmentation
> of the map.
>
> Feature 3 traces a map with one agent in one pass. It works on small, clean maps, and its
> real traces showed where it falls short: walls of a round tower placed on the inner face,
> a missed door on a small detached building, a fence walled as if it blocked sight, a
> self-check that models skip unless made to, and helper tools most models never use. From
> this feature on, every trace is done by a team: an orchestrator that sees the whole map,
> and subagents for walls, portals and light sources followed by a reviewer. The user can
> also have the map cut into tiles, so that the team works on one enlarged tile at a time.
>
> **Every trace is orchestrated**
> - The orchestrator and the four subagent roles below are used in every trace started from
>   the screen, whether the map is segmented or not.
> - The single agent of Feature 3 no longer runs for the user. It stays in the code,
>   selectable only by a configuration setting, so that the same map can be traced by one
>   agent and by the team for comparison. The screen has no control for it.
>
> **Segmentation, chosen in the screen**
> - At the top of the Model step the screen has a switch, "Segment the map", off by default,
>   with one line saying what it does. It is unavailable while a trace runs and is
>   remembered between visits with the other preferences.
> - Off: the team works on the whole map as one piece. On: the map is cut into tiles and the
>   team works on each tile in turn. Everything else about the trace is the same in both
>   cases; an unsegmented trace is a trace with one tile.
> - Starting a trace carries the choice. A backend says in its settings whether it offers
>   segmentation; when it does not, the switch is not shown. The stand-in accepts the choice
>   and plays its scenarios as before.
> - The screen changes in two ways only: this switch, and showing geometry that can still
>   change (see "What the user sees"). Both are additions to the workspace contract that an
>   older screen or backend can ignore where that is safe, so the contract becomes version
>   1.1.0; say in the spec what a screen of version 1.0 would show wrongly against a backend
>   that changes or removes items, and how the version check prevents it. The stand-in gains
>   a scenario in which items are placed, changed, removed and accepted, so the screen is
>   tested offline.
>
> **Tiles**
> - When segmentation is on, code, not a model, cuts the working image into a grid of
>   rectangular tiles of a configured size in cells, with a configured overlap between
>   neighbours. A map no larger than one tile is traced as a single tile even with the
>   switch on.
> - Tiles are worked on one after another, in a fixed, stated order.
> - Every picture of a tile is enlarged and carries the map's own cell numbers along its
>   edges, so positions are always in cells of the whole map. With segmentation off, the one
>   tile is the whole map, shown as Feature 3 shows it.
>
> **The orchestrator**
> - Before any tile, the orchestrator model looks at the whole map once and writes a short
>   brief: the map's style, what its walls look like, what portals and light sources look
>   like on this map, and what must not be traced (for example fences, furniture, floor
>   patterns). Every subagent receives the brief.
> - After the last tile, the orchestrator looks once at the whole result drawn over the map,
>   for what only shows at that scale: a building with no door, a room left open, a wall
>   that stops at a tile's edge, something walled that the brief said to leave. It may add,
>   change or remove items anywhere on the map, through the same checks as anyone else. When
>   it ends its check, everything on the map is final.
>
> **Subagents, per tile**
>
> Four roles, each a separate conversation with its own short prompt and its own subset of
> the toolbox:
> 1. Walls. Receives the tile, the brief, the already-placed walls of finished neighbouring
>    tiles drawn in, and candidate lines for the tile from the toolbox, drawn and numbered.
>    It chooses which candidates are walls, adds walls the candidates missed, and must
>    connect to the neighbours' walls exactly where a wall continues across a seam.
> 2. Portals. Receives the tile with the walls agent's walls drawn in, and places portals in
>    the openings. Where it identifies a portal at a place the walls agent drew as wall, it
>    may open that wall: it names the wall and the two ends of the opening, the wall is cut
>    there, the piece between is removed and the portal takes its place, as one action whose
>    result is shown on the map at once. The decision is the agent's; the cutting is exact
>    and done for it, so that the wall's remaining pieces and the portal meet with no gap
>    and no overlap. The reviewer and the orchestrator's final check may open a wall for a
>    portal in the same way.
> 3. Light sources. Receives the tile and places light sources.
> 4. Reviewer. Receives the tile with everything the three placed drawn over it, and the
>    brief. It accepts the tile, removes items it judges wrong, or sends the tile back once
>    with what to fix; after a second round it accepts what it judges right and removes the
>    rest.
> - The model decides every item. No tool and no backend code creates, classifies, moves or
>   removes geometry by itself; removing an item is a reviewer's decision.
>
> **What the user sees**
> - Geometry appears on the map as decisions are made: an item is shown the moment an agent
>   places it, in segmented and unsegmented traces alike.
> - An item that has not been reviewed yet is provisional and looks different from an
>   accepted one, in a way that does not rely on colour alone. When the reviewer accepts a
>   tile, its items become accepted, and the user sees that happen.
> - A provisional item may be changed or removed by the role that placed it (after a
>   send-back), by the tile's reviewer, and an accepted item by the orchestrator's final
>   check only. Every change and removal is shown as it happens, and each appears in the
>   thinking feed with who made it and a short reason.
> - The counts in the status area follow the map at every moment.
> - Whenever the trace stops, however it stops, what is on the map then is what the export
>   contains, provisional items included, and the export is marked partial unless the trace
>   completed. Nothing is removed because the trace stopped.
> - Phases tell the user where the trace is: the brief, then each tile with its number out
>   of the total and the role at work, then the final check.
> - The thinking feed shows each agent's notes and toolbox calls, marked with its role and,
>   when segmented, its tile. The total stays within what the screen was measured for; state
>   how.
>
> **Pushing the models onto the toolbox**
> - Each role's prompt names the tools for its job and says when to use each. Walls may lie
>   anywhere: on grid lines, through the middle of cells, diagonally or along curves, and a
>   wall is placed where it is drawn, never moved to fit the grid. The walls role uses
>   snap_points only on ends that plainly lie on a grid line or a cell's middle, and never
>   on diagonal, curved or otherwise off-grid walls. It uses join_endpoints on all walls, so
>   that corners close wherever they are, and follows candidate chains from detect_segments
>   along curves.
> - Tool results are handed over as starting material where that helps: the candidate lines
>   for the walls agent, the overlay for the reviewer.
> - A configuration setting turns the handing-over of candidate lines off, so the same map
>   can be traced with and without it.
> - The trace record counts toolbox calls per role and per tile.
>
> **Models**
> - Every agent uses the model the user picked, unless the configuration gives a role its
>   own model, so that, for example, a cheaper model traces and a stronger one reviews. The
>   record says which model each role used.
>
> **Endings, limits and failures**
> - The four endings, the partial export, cancel within 2 seconds, a dropped stream and the
>   secrecy rules of Feature 3 all hold unchanged.
> - A tile that fails (its agents run out of steps, or its output cannot be used) fails
>   alone: the trace goes on to the next tile, the failed tile is named to the user in plain
>   language, and nothing already shown is lost. A provider failure, the budget cap or the
>   time limit still ends the whole trace, keeping what was shown.
> - Limits are configured, none fixed in code: budget cap and total time for an unsegmented
>   and for a segmented trace, steps per subagent, tile size and overlap, rounds of review.
>
> **Results to produce**
> - The castle and the tavern traced three ways with the same model: by the single agent of
>   Feature 3, by the team unsegmented, and by the team segmented; for at least the
>   strongest model of each provider; with counts, time, cost and toolbox calls side by
>   side, and the pictures saved beside the single-pass baseline.
> - One map larger than 40 columns, traced unsegmented and segmented.
> - The round tower, the small detached building and the fenced area of the castle looked at
>   specifically: which runs got them right.
> - The castle traced with and without candidate lines handed over.
>
> The project owner checks the files in Roll20; scoring against reference maps is a later
> feature.
>
> **Constraints**
> - One user, one map, one trace at a time. Laptop width only; no checks for other widths.
> - The toolbox is used as it is; if a tool is missing or must change, say so as an open
>   question instead of changing it.
> - Tests are proportionate. Agents are tested against recorded or hand-written model turns;
>   the suite runs offline with no key.
>
> **Out of scope**
>
> A model dividing the map, tiles worked in parallel, merging tiles after the fact, choosing
> a model per role in the screen, scoring against reference maps, grid offsets, editing
> geometry by hand.
