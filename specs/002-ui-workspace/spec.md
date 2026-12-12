# Feature Specification: UI Workspace

**Feature Branch**: `002-ui-workspace`

**Created**: 2026-12-10

**Status**: Complete (2026-12-12)

**Input**: User description: "Build Feature 2 of VTT Lightmap Tracer: the UI workspace. This feature delivers the complete workspace screen, every state it can be in, the design system later features reuse, and the contract the screen expects from the backend. It does not deliver the real trace. The screen runs against a stand-in backend that follows the same contract; Feature 3 must be able to replace the stand-in without changes to the screen." The full description and the decisions behind it are in `docs/design/feature-2-ui-workspace.md`.

## Overview

A game master has a battlemap image and wants walls, portals and light sources for dynamic
lighting in Roll20, without tracing them by hand. The workspace is the one screen where that
happens: load the map, confirm its grid, choose a model, watch the trace, download the result.

This feature delivers four things:

| Deliverable       | What it is                                                                                  |
|-------------------|---------------------------------------------------------------------------------------------|
| Workspace screen  | The single screen, in every state it can be in                                              |
| Design system     | Colour, type and spacing tokens, shared components, light and dark themes, reused later     |
| Backend contract  | Everything the screen asks of the backend and everything it receives, documented, versioned |
| Stand-in backend  | A simulated backend that follows the contract, so the whole flow works without any provider |

It does not deliver the real trace. The agent, the calls to model providers, real grid
detection and an export built from the traced geometry are Feature 3. Feature 3 replaces the
stand-in backend and changes nothing in the screen.

**Terms.** A *wall* blocks light and movement. A *portal* is an opening in a wall, such as a
door or window; there is one portal type. A *light source* is a point that emits light. Together
they are the *geometry*. A *trace* is one run that places geometry on a map. The *panel* is the
column of steps on the right. The *status area* is the region beneath the map.

**Screen regions.**

| Region      | Holds                                                                                   |
|-------------|-----------------------------------------------------------------------------------------|
| Top bar     | Application name, one key-status indicator per provider, theme switch, Simulated marker |
| Map header  | File name, image size, grid size, grid and geometry switches, zoom controls             |
| Map area    | The drop zone, or the map with its grid overlay, geometry and legend                    |
| Status area | Phase, position, model, progress, the outcome of the trace, and the thinking feed       |
| Panel       | Four steps as an accordion: 1 Map image, 2 Grid, 3 Model, 4 Export                      |

## Clarifications

### Session 2026-12-10

- Q: Are the seven decisions the specification made by assumption accepted (the grid rule of
  FR-022 to FR-024; the locks during a trace; confirmation on changing a confirmed grid; no
  model preselected on a first visit; the "Cancelled" ending event with counts, time and cost
  on every ending event; the three extra settings; the Success Criteria thresholds)? → A: All
  seven are accepted as written. They are decisions of the project owner, no longer
  assumptions.
- Q: What file does the stand-in backend give for download? → A: A fixed sample file shipped
  with the stand-in. It is a valid Universal VTT file that passes the same validation as a
  real export, so Principle VII of the constitution holds in this feature. It does not
  contain the geometry on the map, and the screen says so and marks it as simulated.
- Q: How is the missing grid offset treated against Principle V of the constitution? → A:
  Grid offsets stay out of scope. The plan's Constitution Check records a justified
  deviation: the origin is fixed at the top-left corner in this feature, and correcting it is
  deferred to a later feature.
- Q: Is one model per trace a deviation from Principle III of the constitution? → A: No. This
  feature has one agent role, so one model per trace satisfies the principle. The plan's
  Constitution Check says so.
- Q: When the screen loses its connection to the backend during a trace, or the user reloads
  or closes the page, should the backend stop the trace? → A: Yes. The backend stops the
  trace as soon as the screen is gone, as if it were cancelled. A trace cannot be rejoined.
- Q: At the tablet width of 768 pixels, where should the panel with the four steps go? → A:
  It becomes a drawer that slides over the map from the right, opened and closed with a
  button in the top bar, and it opens by itself when a step needs the user. *Out of scope
  from 2026-12-12: see the Viewports assumption.*
- Q: When the user tries to reload or close the page while a trace is running or a result
  has not been downloaded, should the browser ask them to confirm leaving? → A: Yes, in
  those two cases, and in no other.
- Q: How should a light source be drawn on the map: as a marker at its position only, or
  with a circle showing how far its light reaches? → A: As a marker at its position only. The
  contract carries a light source's position and no range; range is decided by the backend at
  export and is not shown in the screen.

### Session 2026-12-11

- Q: FR-005 kept counts out of the panel, and FR-054 has the Export step state the counts the
  file will contain. Which holds? → A: Both places show counts. Progress and outcome are shown
  beneath the map; the Export step may also state what the file will contain. FR-005 was
  amended to say so.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Load a map (Priority: P1)

A game master opens the workspace and sees a drop zone that states which image formats are
accepted and how large an image may be. They drop a battlemap on it, or pick one with the file
picker. The map appears in the main area, its name and size appear above it, and the panel
moves to the Grid step.

**Why this priority**: Nothing else on the screen is available without a map. This is the
entry point for every other story.

**Independent Test**: Open the workspace, load an accepted image by each of the two methods
and a rejected image of each rejection kind, and check what is shown each time.

**Acceptance Scenarios**:

1. **Given** no map is loaded, **When** the workspace opens, **Then** the map area is a drop
   zone stating the accepted formats, the maximum image dimension and the maximum file size as
   configured, with a file picker, and steps 2 to 4 are unavailable.
2. **Given** no map is loaded, **When** the user drops an accepted image on the drop zone,
   **Then** the map is shown, the map header shows its file name and size in pixels, step 1
   closes with a one-line summary, and step 2 opens.
3. **Given** no map is loaded, **When** the user picks an accepted image with the file picker,
   **Then** the result is the same as for a dropped image.
4. **Given** no map is loaded, **When** the user loads a file larger than the configured
   maximum file size, **Then** the drop zone shows a message that names the file, states that
   it is too large and gives the configured limit, and no map is loaded.
5. **Given** a map is loaded, **When** the user loads a file that is rejected, **Then** the
   reason is shown and the current map, its grid and any geometry are unchanged.
6. **Given** a map with a traced result that has not been downloaded, **When** the user loads
   another accepted image, **Then** the screen asks for confirmation before replacing anything;
   on confirmation the grid, geometry and feed are cleared and the new map is shown; on refusal
   nothing changes.
7. **Given** a map with no geometry, or with a result already downloaded, **When** the user
   loads another accepted image, **Then** the map is replaced without a confirmation.

---

### User Story 2 - Set and confirm the grid (Priority: P1)

With a map loaded, the game master sees a proposed grid drawn over the map, labelled as
Detected or Estimated, with the number of columns pre-filled. They accept it, or type a
different number of columns and watch the overlay follow. If their number does not fill the
image exactly, they are told exactly how many pixels would be cropped from the right and bottom
edges and decide whether to allow it. They confirm the grid.

**Why this priority**: Every coordinate in the result is measured in grid cells. A trace on a
wrong grid is worthless, so a trace cannot start before the user has confirmed the grid.

**Independent Test**: Load maps of known sizes, enter column counts that fit exactly, that
need a permitted crop and that would need too large a crop, and check the calculated rows,
cell size, crop and suggestions against values worked out by hand.

**Acceptance Scenarios**:

1. **Given** a map has just been loaded, **When** the grid proposal arrives, **Then** the Grid
   step shows the proposal's source as "Detected" or "Estimated" with a short explanation, the
   columns field holds the proposed number, and the overlay shows that grid.
2. **Given** a 2800 by 2100 pixel map, **When** the user types 40 columns, **Then** the step
   shows 30 rows and a cell size of 70 pixels, states that the grid fills the image exactly,
   and the overlay shows 40 by 30 cells.
3. **Given** a 2800 by 2100 pixel map, **When** the Grid step is open, **Then** column and row
   pairs that fill the image exactly, such as 40 by 30 and 28 by 21, are offered, and choosing
   one sets the columns field to it.
4. **Given** a 2000 by 1500 pixel map, **When** the user types 30 columns, **Then** the step
   shows a cell size of 66 pixels and 22 rows, and offers a crop stating "20 pixels from the
   right edge and 48 pixels from the bottom edge".
5. **Given** a crop is offered, **When** the user confirms the grid without consenting to the
   crop, **Then** the grid is not confirmed and the image is not cropped.
6. **Given** a crop is offered, **When** the user consents and confirms, **Then** the map is
   redrawn at the cropped size, the map header shows the cropped size, the grid is confirmed,
   and the file on the user's disk is unchanged.
7. **Given** a 1000 by 800 pixel map, **When** the user types 60 columns, **Then** the value is
   refused with the reason, the nearest usable number of columns is offered as a one-click
   suggestion, and the grid cannot be confirmed with the refused value.
8. **Given** a proposal of 40 columns, **When** the user types 35 and confirms, **Then** the
   confirmed grid has 35 columns and the proposal never replaces it.
9. **Given** the grid is not confirmed, **When** the user looks at the Model step, **Then**
   Start trace is unavailable and the reason is shown.
10. **Given** a confirmed grid and traced geometry, **When** the user changes the grid,
    **Then** the geometry and feed are cleared, after a confirmation if the result has not been
    downloaded.
11. **Given** the user types a value that is not a whole number from 1 to the configured
    maximum number of columns, **Then** the value is refused with a message that states the
    permitted range.

---

### User Story 3 - Trace the map and watch it happen (Priority: P1)

With the grid confirmed, the game master chooses a model and starts the trace. Beneath the map
they see which phase the trace is in, how far along it is and which model is working. The
model's reasoning, and its tool calls if they wish, scroll past in a feed. Walls, portals and
light sources appear on the map as they are placed. When the trace finishes they see how many
of each were placed, how long it took and what it cost, and the panel moves to Export.

**Why this priority**: This is the point of the product. A trace can take minutes; without
live progress the user cannot tell working from stuck, and cannot judge the result.

**Independent Test**: With the stand-in backend in its successful scenario, start a trace and
check that phases, feed lines and geometry appear in the order sent and before the trace ends,
and that the summary matches what the stand-in reported.

**Acceptance Scenarios**:

1. **Given** a confirmed grid and a selected model, **When** the user chooses Start trace,
   **Then** the button becomes Cancel trace in the same place, the model list is locked, and
   the status area shows the first phase by name, its position such as "1 of 4", the model in
   use and a progress indicator.
2. **Given** a running trace, **When** a wall, portal or light source is received, **Then** it
   is drawn on the map within one second, while the trace is still running.
3. **Given** a running trace, **When** reasoning lines and tool calls are received, **Then**
   they are added to the feed in the order received, each tool call with its outcome.
4. **Given** the tool-call checkbox is off, **When** tool calls are received, **Then** the feed
   shows reasoning lines only; **When** the user turns the checkbox on during the trace,
   **Then** the tool calls already received appear in their original positions.
5. **Given** a running trace, **When** the trace completes, **Then** the status area shows the
   counts of wall segments, portals and light sources, the model, the elapsed time and the
   cost; the feed stays open; the button returns to Start trace; the model list is unlocked;
   and the panel opens the Export step.
6. **Given** geometry on the map, **When** the user switches the geometry off and on in the
   map header, **Then** the geometry is hidden and shown again; the grid switch does the same
   for the grid overlay.
7. **Given** geometry on the map, **When** the user looks at the legend, **Then** walls,
   portals and light sources each have an entry, and each can be told from the others by shape
   or line pattern as well as by colour.
8. **Given** a finished trace with a result not yet downloaded, **When** the user chooses Start
   trace again, **Then** the screen asks for confirmation; on confirmation the previous
   geometry and feed are replaced by the new trace.

---

### User Story 4 - Download the result (Priority: P1)

After a trace, the game master opens the Export step and downloads the result file.

**Why this priority**: The file is what the user came for. Without it the trace has no outcome.

**Independent Test**: Complete a trace against the stand-in backend, download the result and
check that a file arrives, that it passes Universal VTT validation, and that the screen records
the result as downloaded.

**Acceptance Scenarios**:

1. **Given** a completed trace, **When** the user opens the Export step, **Then** it states
   what the file will contain (counts of walls, portals and light sources) and offers a
   download action.
2. **Given** a completed trace, **When** the user chooses download, **Then** a file is saved
   whose name is derived from the map's file name, and the result counts as downloaded.
3. **Given** no geometry on the map, **When** the user opens the Export step, **Then** it
   states that there is nothing to export and offers no download.
4. **Given** the stand-in backend is active, **When** the user opens the Export step, **Then**
   it states that the download is a fixed sample file that does not contain the geometry on
   the map.
5. **Given** the download fails, **When** the failure is reported, **Then** the Export step
   shows the reason, the result still counts as not downloaded, and the user can try again.
6. **Given** the stand-in backend is active, **When** the downloaded file is checked with the
   validation a real export must pass, **Then** it is a valid Universal VTT file, whether the
   trace was complete or incomplete.

---

### User Story 5 - Stop, fail and recover (Priority: P2)

A trace does not always finish. The game master may cancel it; the model provider may fail; the
trace may reach the budget cap. In each case the trace stops, the reason is shown in plain
language, everything already placed stays on the map, and the game master can either start
again or download what there is.

**Why this priority**: Traces cost money and time. Losing completed work on a failure, or
being unable to stop a trace going wrong, would make the tool untrustworthy.

**Independent Test**: Run the stand-in's failure and budget-cap scenarios, and cancel a
successful one partway; check in each case what is kept, what is shown and what can be done
next.

**Acceptance Scenarios**:

1. **Given** a running trace with geometry already placed, **When** the user chooses Cancel
   trace, **Then** the trace stops within two seconds, the geometry and feed are kept, the
   status area states that the trace was cancelled, and the button returns to Start trace.
2. **Given** a running trace, **When** it fails, **Then** the status area shows the reason in
   plain language, the geometry and feed are kept, and Start trace is available as the retry.
3. **Given** a running trace, **When** it is stopped at the budget cap, **Then** the status
   area states that the budget for one trace was reached, and the screen otherwise behaves as
   for a failure.
4. **Given** a cancelled, failed or capped trace with geometry placed, **When** the user opens
   the Export step, **Then** it shows an "incomplete trace" warning that lists what the file
   will contain, and offers the download.
5. **Given** a cancelled, failed or capped trace with nothing placed, **When** the user opens
   the Export step, **Then** it states that there is nothing to export.
6. **Given** a trace has failed, **When** the user looks at the screen, **Then** the map, the
   grid and the selected model are unchanged and no reload is needed to continue.

---

### User Story 6 - Choose a model and keep preferences (Priority: P2)

The game master sees which providers are ready to use and picks one model from a list grouped
by provider. Providers without an API key are listed but cannot be chosen. On the next visit,
the model used last time is already selected, and the theme and the tool-call preference are
as they were left.

**Why this priority**: The flow works with any one selectable model. Grouping, key status and
remembered preferences make repeated use quicker and explain why a model is unavailable.

**Independent Test**: With the stand-in's "provider without a key" scenario, check the top
bar, the model list and what can be selected; run a trace, reload, and check what was kept.

**Acceptance Scenarios**:

1. **Given** the workspace has loaded its settings, **When** the user opens the Model step,
   **Then** the models are listed as single-choice options grouped under Anthropic Claude,
   OpenAI and Google Gemini, exactly as the backend reported them.
2. **Given** a provider has no API key, **When** the user looks at the top bar and the Model
   step, **Then** that provider's indicator shows the key is missing, its models are listed
   but cannot be selected, and the reason is stated next to them.
3. **Given** the user ran a trace with a model on an earlier visit, **When** they open the
   Model step, **Then** that model is selected and marked as last used.
4. **Given** the remembered model is no longer offered or its provider has no key, **When**
   the Model step opens, **Then** no model is selected and Start trace is unavailable until
   one is chosen.
5. **Given** the user switches theme, **When** they reload the page, **Then** the same theme is
   shown; the same holds for the tool-call checkbox.
6. **Given** a map, grid and trace are on the screen, **When** the user reloads the page and
   confirms leaving, **Then** the workspace opens with no map loaded.
7. **Given** the user looks anywhere on the screen, **Then** there is no control and no screen
   for entering an API key or setting the budget cap.
8. **Given** a trace is running or a result has not been downloaded, **When** the user tries
   to reload or close the page, **Then** they are asked to confirm leaving; **Given** neither
   holds, **Then** they are not asked.

---

### User Story 7 - Run the whole screen without a provider (Priority: P2)

The developer starts the system with the stand-in backend and no API keys. By changing one
configuration setting they choose which situation the stand-in plays out, and exercise every
state of the screen. The screen shows a permanent "Simulated" marker throughout. When Feature 3
arrives, the real backend takes the stand-in's place and the screen is not touched.

**Why this priority**: This is what makes the screen testable offline and at no cost, and it
is what guarantees Feature 3 can be built against a fixed target.

**Independent Test**: With network access to model providers blocked and no keys set, run each
named scenario and check that the screen reaches the state the scenario is for.

**Acceptance Scenarios**:

1. **Given** no API keys and no access to model providers, **When** the system is started with
   default configuration, **Then** the workspace opens and the whole flow from loading a map to
   downloading a file can be completed.
2. **Given** the stand-in backend is active, **When** the user looks at the screen in any
   state, **Then** a "Simulated" marker is visible and cannot be dismissed.
3. **Given** each named scenario in turn is set in configuration, **When** the system is
   restarted and the flow is run, **Then** the screen shows the corresponding state: a
   completed trace, a failure partway, a stop at the budget cap, a provider without a key, an
   Estimated grid, a rejected upload.
4. **Given** the configured maximum file size is changed and the system restarted without
   rebuilding, **When** the user reads the drop zone and triggers a size rejection, **Then**
   both the drop zone text and the rejection message show the new value.
5. **Given** a backend that does not report itself as simulated, **When** the workspace opens,
   **Then** no "Simulated" marker is shown.

---

### User Story 8 - Use it on any supported screen, with keyboard alone (Priority: P3)

The game master works on a laptop, in a light or a dark room, with or without a mouse.

**Why this priority**: The flow is complete without it, but the project's interface standard
requires it, and the design system defined here is inherited by every later feature.

**Independent Test**: Complete the whole flow using only the keyboard, at a 1280 pixel
viewport width, in each theme.

**Acceptance Scenarios**:

1. **Given** a keyboard only, **When** the user runs the flow from loading a map (with the file
   picker) to downloading the result, **Then** every step can be completed, the focused control
   is always visibly marked, and confirmations can be answered and dismissed.
2. **Given** a viewport 1280 pixels wide, **When** the workspace is used, **Then** every
   region and control is reachable and no content is cut off or overlapped. *(The 768 pixel
   half of this scenario, "other than by the open panel drawer", is out of scope from
   2026-12-12.)*
3. **Given** either theme, **When** any state of the screen is shown, **Then** all text meets
   the contrast level stated in the Success Criteria and the geometry remains distinguishable
   over the map.
4. **Given** the map is larger than the map area, **When** the user uses the zoom controls,
   **Then** they can zoom in, zoom out, return to a view that fits the whole map, and move
   around the map when it is larger than the area.
5. **Out of scope from 2026-12-12.** *Given* a viewport 768 pixels wide, *When* the workspace
   is shown, *Then* the map takes the full width, the panel is a drawer over the map opened and
   closed with a button in the top bar, and the drawer opens by itself after a map is loaded
   and after a trace ends. (Built, and left in the code; not tested.)

---

### Edge Cases

- **Settings cannot be loaded** when the workspace opens: the screen shows an error with a
  retry action in place of the drop zone, and accepts no map until settings arrive.
- **The backend's contract version is one the screen does not support**: the screen says so
  and accepts no map; it does not attempt to continue.
- **The grid proposal fails or is late**: the Grid step says no proposal is available, leaves
  the columns field empty, and the user sets the grid by hand. A proposal that arrives after
  the user has typed a value does not replace it.
- **Several files dropped at once, or something that is not a file**: nothing is loaded and
  the drop zone says exactly one image is needed.
- **A file whose name claims an accepted format but whose content is not an image**: rejected
  with a reason, like any other rejection.
- **An image whose longer side equals the configured maximum, or whose size equals the
  maximum file size**: accepted. Limits are inclusive.
- **A very small image or a prime-number width**: there may be no exact-fit suggestions other
  than trivial ones; the step shows none and the user still sets columns by hand.
- **The columns field is emptied**: the overlay is removed, the grid cannot be confirmed, and
  no error is shown until a value is entered.
- **The user tries to load a map or change the grid while a trace is running**: both are
  locked during a trace, with the reason shown; the user cancels first (FR-019, FR-034).
- **The connection to the backend is lost during a trace**: the trace is treated as failed
  with the reason "connection lost"; placed geometry and the feed are kept. The backend stops
  the trace (CR-010), so Start trace begins a new one; the lost trace cannot be rejoined.
- **The page is reloaded or closed during a trace**: the user is asked to confirm leaving
  (FR-097). If they leave, the backend stops the trace (CR-010) and the workspace reopens with
  no map loaded. If they stay, the trace continues undisturbed.
- **The page is reloaded or closed with a result that has not been downloaded**: the user is
  asked to confirm leaving (FR-097).
- **Cancel is chosen at the moment the trace completes**: whichever outcome the backend
  reports is shown; the screen never shows two outcomes for one trace.
- **A completed trace that placed nothing**: the status area shows zero counts, the Export
  step says there is nothing to export.
- **A placed item lies outside the confirmed grid, or an event cannot be understood**: the
  item is not drawn, the feed records that an item was ignored, and the trace continues.
- **A very long feed** (thousands of lines): the feed stays responsive and keeps every line;
  it follows new lines only while the user is at its end, so reading earlier lines is not
  interrupted.
- **Remembered preferences are unavailable or unreadable**: configured defaults are used and
  no error is shown.
- **The download is repeated**: allowed any number of times while the geometry is on the map.

## Requirements *(mandatory)*

### Functional Requirements

#### Workspace layout

- **FR-001**: The application MUST consist of one screen with a top bar, a map header, a map
  area, a status area beneath the map and a panel on the right.
- **FR-002**: The panel MUST hold five steps, in this order and with these names: 1 Map image,
  2 Grid, 3 Model, 4 Export, 5 Tracing. Steps 1 to 4 are an accordion: one is open at a time.
  Step 5 holds the thinking feed (FR-043) and is open or closed beside the accordion, not in
  it, so that the feed can be watched while the Model step shows Cancel trace. It is open by
  default and unavailable until a map is loaded (FR-004). *Amended 2026-12-12 at the project
  owner's request: the feed was in the status area, and growing there it shrank the map.*
- **FR-003**: A closed step MUST show a one-line summary of its current value: the file name;
  the grid and whether it is confirmed; the selected model; the export state. A file name too
  long for the line is shortened in the middle, so that its ending and extension stay
  visible; the image's size is shown in the map header and inside the step, not in the
  summary.
- **FR-004**: Steps 2 to 4 MUST be unavailable until a map is loaded. Once a map is loaded the
  user MUST be able to open any step at will.
- **FR-005**: The panel MUST hold only settings and actions. The progress and the outcome of a
  trace MUST be shown beneath the map, in the status area: the phase, progress, how the trace
  ended, its counts, elapsed time and cost. Of these, only the counts MAY also appear in the
  panel, and only in the Export step, which states what the file will contain (FR-054). The
  thinking feed is the one part of a trace that is shown in the panel, as step 5 (FR-002).
- **FR-006**: The top bar MUST show the application name, one indicator per provider stating
  whether its API key is present or missing, and a switch between light and dark theme.
- **FR-007**: The screen MUST NOT offer any control or screen for entering API keys or for
  setting the budget cap.
- **FR-008**: The map header MUST show the file name, the image size in pixels (the cropped
  size after a crop), the grid as columns by rows with the cell size, a switch to show or hide
  the grid, a switch to show or hide the geometry, and zoom controls.
- **FR-009**: The zoom controls MUST allow zooming in, zooming out and returning to a view
  that fits the whole map, up to the configured maximum zoom. When the map is larger than the
  map area the user MUST be able to move around it. The wheel with Control held, and a pinch
  on a trackpad, MUST zoom at the pointer's position, within the same range, from the fitted
  view to the configured maximum; the wheel alone MUST move the map and MUST NOT zoom it.
- **FR-010**: A legend MUST identify walls, portals and light sources. The three MUST differ
  in shape or line pattern, on the map and in the legend, so that they can be told apart
  without colour.
- **FR-011**: While the backend reports itself as simulated, the screen MUST show a
  "Simulated" marker that is visible in every state and cannot be dismissed. With a backend
  that does not report itself as simulated, the marker MUST NOT appear.

#### Step 1: Map image

- **FR-012**: With no map loaded, the map area MUST be a drop zone that states the accepted
  formats, the maximum image dimension and the maximum file size, and offers a file picker.
- **FR-013**: Drag and drop and the file picker MUST be the only two ways to load a map. With
  a map loaded, the Map image step MUST offer the file picker for replacing it, and dropping a
  file on the map area MUST also replace it.
- **FR-014**: A rejected file MUST produce a message that names the file and states the
  specific reason. Where the reason is a limit, the message MUST state the configured value of
  that limit. The reasons distinguished MUST be at least: format not accepted, file too large,
  image dimension too large, file not readable as an image, and more than one file.
- **FR-015**: A rejection MUST leave any current map, grid, geometry and feed unchanged.
- **FR-016**: Loading a map MUST show it in the map area fitted to the area, close step 1 and
  open step 2.
- **FR-017**: Replacing the map MUST clear the grid, the geometry and the feed.
- **FR-018**: Replacing the map MUST ask for confirmation if, and only if, there is a result
  that has not been downloaded (FR-052).
- **FR-019**: Loading or replacing a map MUST be unavailable while a trace is running.

#### Step 2: Grid

- **FR-020**: After a map is loaded the screen MUST show the grid proposal it receives: the
  source, labelled "Detected" (from visible grid lines) or "Estimated" (no visible grid), and
  the proposed number of columns pre-filled in the columns field.
- **FR-021**: The user MUST set the grid by entering a number of columns. The screen MUST NOT
  offer controls for rows, cell size or grid offset. The grid always starts at the top-left
  corner of the image and its cells are always square.
- **FR-022**: Rows, cell size and crop MUST be calculated from the original image and the
  number of columns by this rule: the cell size is the largest whole number of pixels for
  which that many columns fit within the image width; the rows are the largest whole number of
  such cells that fit within the image height; the crop on the right is the width left over,
  and the crop at the bottom is the height left over.
- **FR-023**: A number of columns MUST be refused, with the reason, when it is not a whole
  number from 1 to the configured maximum number of columns, when it gives a cell size below
  one pixel or no complete row, or when the crop on either edge would be one cell or more.
- **FR-024**: When a value is refused because of the crop, the screen MUST offer the nearest
  usable number of columns as a one-click suggestion. When two are equally near, the smaller
  is offered.
- **FR-025**: The screen MUST offer, as one-click suggestions, column and row pairs that fill
  the image exactly (no crop on either edge), within the configured maximum number of columns,
  up to the configured number of suggestions, nearest the current value first.
- **FR-026**: When the entered columns are usable but do not fill the image exactly, the
  screen MUST state the exact number of pixels that would be removed from the right edge and
  from the bottom edge, and MUST require the user's explicit consent to that crop before the
  grid can be confirmed. There is no preview of the crop.
- **FR-027**: On confirming a grid with a consented crop, the map MUST be redrawn at the
  cropped size, and that cropped image is the one traced and exported. The crop is always
  calculated from the original image, so changing the grid later never crops twice.
- **FR-028**: The user's original file MUST never be modified.
- **FR-029**: The grid overlay MUST follow the value in the columns field as it changes, for
  every usable value, before the grid is confirmed.
- **FR-030**: The grid MUST be confirmed by an explicit action by the user. A proposal is
  never a confirmed grid until the user confirms it.
- **FR-031**: A value entered by the user MUST always take precedence over a proposal. A
  proposal MUST NOT replace a value the user has entered or a grid the user has confirmed.
- **FR-032**: A trace MUST NOT be startable until the grid is confirmed.
- **FR-033**: Changing a confirmed grid MUST return it to unconfirmed and clear the geometry
  and the feed, with confirmation if there is a result that has not been downloaded.
- **FR-034**: Changing the grid MUST be unavailable while a trace is running.

#### Step 3: Model

- **FR-035**: The Model step MUST show the models as one single-choice list of radio buttons
  grouped by provider, with the providers, the models, their names and their order exactly as
  received from the backend. Where the backend supplies a description for a model, the
  description MUST be shown at the right of that model's row; a model without one shows
  none. The screen MUST NOT contain a list of models or of descriptions of its own.
- **FR-036**: Models of a provider without an API key MUST remain listed, MUST NOT be
  selectable, and MUST show the reason.
- **FR-037**: "Last used" means the model of the most recent trace, whether that trace was
  started in this visit or an earlier one. When the workspace opens, that model MUST be
  preselected and marked as last used, if it is still offered and selectable; otherwise no
  model is preselected and none is marked. When a trace starts with another model, the mark
  MUST move to that model. Selecting a model without starting a trace MUST NOT move the mark
  and MUST NOT be remembered.
- **FR-038**: A checkbox MUST control whether tool calls are shown in the thinking feed. It is
  on by default (as configured), can be changed at any time including during a trace, and
  applies to the whole feed, including lines already received.
- **FR-039**: The step MUST hold a Start trace button. It MUST be unavailable, with the reason
  shown, while the grid is unconfirmed or no model is selected.
- **FR-040**: While a trace is running, the Start trace button MUST become Cancel trace in the
  same place, and the model list MUST be locked.

#### Trace, progress and thinking feed

- **FR-041**: While a trace is running, the status area MUST show the name of the current
  phase, its position in the sequence of phases, the model in use, and a progress indicator
  that shows both how far the trace has come and that it is still active.
- **FR-042**: Phase names and the number of phases MUST come from the backend. The screen MUST
  NOT contain phase names of its own.
- **FR-043**: The thinking feed MUST show reasoning lines and, when enabled, tool calls with
  their outcomes, in the order received, and MUST distinguish reasoning from tool calls and
  successful tool calls from failed ones.
- **FR-044**: The feed MUST remain visible, complete and scrollable after the trace ends, until
  a new trace starts, the grid changes or the map is replaced.
- **FR-045**: Walls, portals and light sources MUST be drawn on the map as each is received,
  at their positions on the confirmed grid, not only when the trace ends.
- **FR-098**: A light source MUST be drawn as a marker at its position only. The screen MUST
  NOT draw or state a light's range.
- **FR-046**: On completion the status area MUST show the counts of wall segments, portals and
  light sources, the model, the elapsed time and the cost, as reported by the backend, and the
  panel MUST open the Export step.
- **FR-047**: Cancelling MUST stop the trace and nothing else: geometry already placed and the
  feed are kept, and the map, the grid and the selected model are unchanged.
- **FR-048**: A failed trace and a trace stopped at the budget cap MUST behave like a cancelled
  one, and additionally MUST show the reason in plain language in the status area.
- **FR-049**: After a cancelled, failed or capped trace the status area MUST show the counts of
  what was placed, and the elapsed time and cost where the backend reports them.
- **FR-050**: After any trace ends, Start trace MUST be available again without reloading, and
  starting it is the retry.
- **FR-051**: Starting a new trace MUST replace the previous geometry and feed, with
  confirmation if there is a result that has not been downloaded.
- **FR-052**: "A result that has not been downloaded" means: at least one item of geometry is
  on the map and no download has succeeded since the trace that placed it ended. This one
  definition applies wherever a confirmation depends on it (FR-018, FR-033, FR-051).
- **FR-053**: Only one trace MUST run at a time, on one map.

#### Step 4: Export

- **FR-054**: The Export step MUST offer a download action whenever at least one item of
  geometry is on the map and no trace is running, and MUST state the counts of walls, portals
  and light sources the file will contain.
- **FR-055**: After a cancelled, failed or capped trace with geometry placed, the step MUST
  show an "incomplete trace" warning that names the cause in one short phrase (cancelled,
  failed, or stopped at the budget cap) and lists what the file will contain, and MUST still
  offer the download. The full reason stays in the status area.
- **FR-056**: With no geometry on the map, the step MUST state that there is nothing to export
  and MUST NOT offer a download.
- **FR-057**: The downloaded file MUST come from the backend through the contract; the screen
  MUST NOT build the file itself. Its name is derived from the map's file name.
- **FR-058**: While the backend is simulated, the Export step MUST state that the download
  is a fixed sample file that does not contain the geometry on the map.
- **FR-059**: A failed download MUST show the reason and leave the user able to try again.

#### Design system

- **FR-060**: This feature MUST define one design system: named tokens for colour, type and
  spacing; a set of shared components; and a light and a dark theme built from the same tokens.
- **FR-061**: Every part of the workspace MUST be built from those tokens and components. No
  colour, type size or spacing value is used that is not a token.
- **FR-062**: The shared components MUST cover at least what this screen uses: button,
  switch, checkbox, radio group, number field, accordion step, status indicator, badge,
  message (information, warning, error), confirmation dialog, progress indicator, feed line
  and legend.
- **FR-063**: The design system MUST be documented so that a later feature can use it without
  reading this feature's screen: each token and each component with its states.
- **FR-064**: The theme used on a first visit MUST be the configured default.

#### Interface quality

- **FR-065**: Every action that can take longer than one second (loading a map, receiving the
  proposal, confirming a grid, tracing, downloading) MUST show that it is in progress.
- **FR-066**: Every failure MUST be shown where it happened, in plain language, with a way to
  recover in place (retry, correct the input or go back), without reloading and without losing
  the map, the grid, placed geometry or the feed.
- **FR-067**: Every control and every state MUST be operable with the keyboard alone, with a
  visible focus marker. The file picker is the keyboard route for loading a map.
- **FR-068**: The workspace MUST be fully usable at a viewport width of 1280 pixels and wider.
  *768 pixels is out of scope from 2026-12-12.*
- **FR-095**: *(The drawer, at 768 pixels, is out of scope from 2026-12-12: built and left in
  the code, not tested.)* At a viewport width of 1280 pixels the panel MUST be fixed on the right beside
  the map. At 768 pixels the panel MUST be a drawer that slides over the map from the right,
  opened and closed with a button in the top bar; the map area and the status area then take
  the full width. The width at which the layout switches is a token of the design system.
- **FR-096**: *(Out of scope from 2026-12-12, with FR-095.)* The drawer MUST open by itself whenever the panel changes step on the user's
  behalf (after a map is loaded, after a trace ends), MUST be closable with the keyboard, and
  MUST return focus to its button when closed. Start trace MUST close it, so the map and the
  status area are visible while the trace runs; Cancel trace MUST remain reachable by
  reopening it.
- **FR-069**: Changes in the status area (phase, outcome, failure reason) MUST be announced to
  assistive technology; individual feed lines need not be.

#### Backend contract

- **FR-070**: Everything the screen asks of the backend and everything it receives MUST be
  defined in one documented, versioned contract, as set out in "Backend Contract" below. The
  contract is delivered as part of this feature.
- **FR-071**: The screen MUST depend on the contract and nothing else. It MUST NOT assume
  anything about how the backend works, and MUST NOT behave differently for the stand-in and a
  real backend, except for showing what the contract's simulated flag requires (FR-011, FR-058).
- **FR-072**: The backend MUST state the contract version it implements. The screen MUST
  refuse to work with a version it does not support and say so.
- **FR-073**: Replacing the stand-in backend with another backend that follows the contract
  MUST require no change to the screen.
- **FR-074**: Every refusal in the contract MUST carry a reason kind the screen can tell apart
  and, where a limit is involved, the value of that limit.

#### Stand-in backend

- **FR-075**: The stand-in backend MUST implement every operation and every event of the
  contract, and MUST pass the same contract tests a real backend will have to pass.
- **FR-076**: The stand-in MUST need no API keys and MUST make no network connection to any
  model provider.
- **FR-077**: The stand-in MUST offer these named scenarios: successful trace; failure
  partway; stopped at the budget cap; a provider without a key; an Estimated grid; a rejected
  upload. Exactly one is active, chosen in configuration; the default is the successful trace.
- **FR-078**: The scenario MUST NOT be selectable or changeable from the screen.
- **FR-079**: The stand-in MUST still apply the real configured limits to every upload and
  every grid, in every scenario, so that rejections and refusals can be tested with real files.
- **FR-080**: The stand-in MUST pace its trace events over a configured duration, so that
  progress, the feed and cancelling can be observed, and MUST stop sending events promptly
  when a trace is cancelled.
- **FR-094**: The stand-in MUST stop a trace when the screen stops receiving its events
  (CR-010), so that this rule can be tested without a provider.
- **FR-081**: The stand-in's sample trace MUST include at least three phases, reasoning lines,
  successful and failed tool calls, walls, portals and light sources, placed within the
  confirmed grid of whatever map was loaded.
- **FR-082**: The stand-in MUST report itself as simulated.
- **FR-092**: The file the stand-in gives for download MUST be a fixed sample shipped with
  the stand-in: the same file in every scenario and for every map. It MUST be a valid
  Universal VTT file that passes the same validation a real export must pass (the validation
  of Feature 1), with its own embedded sample image. It is not built from the loaded map or
  the geometry on it.
- **FR-093**: The stand-in MUST still refuse an export when nothing has been placed, and MUST
  report the export as complete or partial according to how the trace ended.

#### Configuration

- **FR-083**: No size, limit or default MUST be fixed in code, in the screen or in the
  stand-in. The following MUST come from the project's one shared configuration, read before
  the applications start: accepted formats; maximum image dimension; maximum file size;
  maximum number of columns; number of exact-fit suggestions; maximum zoom; the models offered
  per provider; the default theme; the default for showing tool calls; the stand-in scenario;
  and the stand-in's pacing.
- **FR-084**: The configuration MUST ship with default values and MUST be changeable without
  rebuilding anything; a restart is enough.
- **FR-085**: Each setting MUST be defined once and apply everywhere it is used. A limit that
  the toolbox of Feature 1 also uses, such as the maximum image dimension, MUST be the same
  setting, not a second one.
- **FR-086**: The screen MUST receive configured values through the contract and MUST show
  them in its text and messages; no limit appears in the screen as fixed text.
- **FR-087**: A configuration the applications cannot use MUST stop them at startup with a
  message naming the setting at fault.
- **FR-088**: The budget cap is a configuration setting of the backend. The screen neither
  shows nor changes it; it only reports that a trace was stopped at it.

#### Remembered between visits

- **FR-089**: The screen MUST remember, on the same device and browser, exactly three things:
  the model of the most recent trace, the tool-call checkbox and the theme.
- **FR-090**: Maps, grids, geometry, feeds and results MUST NOT be kept after a reload.
- **FR-097**: When the user tries to reload or close the page while a trace is running or
  there is a result that has not been downloaded (FR-052), the screen MUST ask the user to
  confirm leaving, using the browser's own leave confirmation. In every other state it MUST
  NOT ask.
- **FR-091**: API keys MUST never be held, shown or stored by the screen. The contract carries
  only whether a provider's key is present.

### Backend Contract

This section states what the contract contains. Its exact form (addresses, message shapes,
field names) is fixed in the plan and delivered as the contract document with contract tests.
The contract starts at version 1.

**Requests**

| # | The screen asks                 | It sends                                         | It receives                                                                                                         |
|---|---------------------------------|--------------------------------------------------|---------------------------------------------------------------------------------------------------------------------|
| 1 | Settings                        | Nothing                                          | Contract version; simulated or not; accepted formats; maximum image dimension, file size and columns; suggestion count; maximum zoom; default theme and tool-call display; providers in order, each with name, key present or missing, and its models in order with identifier and display name |
| 2 | Submit a map                    | The image file and its name                      | Either the map's details (reference, file name, width, height) or a rejection with reason kind, message and limit   |
| 3 | Grid proposal                   | The map reference                                | Source (Detected or Estimated) and proposed columns; or "no proposal available" with a reason                       |
| 4 | Confirm a grid                  | The map reference, columns, and consent to crop  | Either the confirmed grid (columns, rows, cell size, crop right and bottom, working image size) and the working image if cropped, or a refusal with reason kind and nearest usable columns |
| 5 | Start a trace                   | The map reference and the model identifier       | Either a trace reference, or a refusal (grid not confirmed, model unknown, provider has no key, a trace is running) |
| 6 | Cancel a trace                  | The trace reference                              | Acknowledgement; the stream then ends with the cancelled event                                                      |
| 7 | The stream of trace events      | The trace reference                              | The events below, in order                                                                                          |
| 8 | Export                          | The map reference                                | Either the file, a file name, and whether it is complete or partial; or a refusal (nothing to export)               |

**Trace events.** Every event carries the trace reference and a position in the sequence, so
order can be checked and a gap detected.

| Event               | Carries                                                                                  | Ends the trace |
|---------------------|------------------------------------------------------------------------------------------|----------------|
| Phase started       | Phase name, position, total number of phases                                             | No             |
| Reasoning line      | Text                                                                                     | No             |
| Tool call           | Tool name, a short summary of the request, outcome (succeeded or failed), outcome summary | No             |
| Wall placed         | Identifier, start and end points                                                         | No             |
| Portal placed       | Identifier, start and end points                                                         | No             |
| Light source placed | Identifier, position                                                                     | No             |
| Completed           | Counts of walls, portals and light sources; elapsed time; cost; model                    | Yes            |
| Failed              | Reason kind, plain-language reason; counts; elapsed time and cost if known               | Yes            |
| Stopped at the cap  | Plain-language reason; counts; elapsed time and cost                                     | Yes            |
| Cancelled           | Counts; elapsed time and cost if known                                                   | Yes            |

**Rules of the contract**

- **CR-001**: All geometry coordinates are in grid cells of the confirmed grid, measured from
  the top-left corner of the working image, and may be fractional. Pixels appear only in the
  map's details and the grid.
- **CR-002**: The grid calculation of FR-022 to FR-024 is part of the contract. The screen
  uses it to show the overlay and the crop while the user types; the backend applies the same
  rule when a grid is confirmed and its answer is final.
- **CR-003**: A trace ends with exactly one of the four ending events, and no event follows
  it. The "Cancelled" event is added to the events listed in the feature description so that
  a cancelled trace has a definite end.
- **CR-004**: Submitting a new map discards the previous map with its grid, trace and export.
  Confirming a new grid discards the trace and export of that map. Starting a new trace
  discards the previous trace and its export.
- **CR-005**: An export requested after a cancelled, failed or capped trace contains what was
  placed before the trace ended, and is marked partial.
- **CR-009**: Every file the backend gives for export is a valid Universal VTT file. A backend
  that cannot produce a valid file refuses the export with a reason; it never gives an invalid
  one. The stand-in's fixed sample (FR-092) is the one case where the file does not contain
  the geometry on the map, and it is allowed only for a backend that reports itself as
  simulated.
- **CR-010**: When the screen stops receiving a trace's events, because the connection is
  lost or the page is reloaded or closed, the backend stops that trace as it would on a
  cancel: no further work is done for it. A trace cannot be rejoined afterwards.
- **CR-006**: Cost is an amount with a currency. The contract does not say how it is
  calculated.
- **CR-007**: A change that an existing screen cannot work with raises the contract's major
  version; an addition a screen can ignore raises its minor version. The contract document,
  its version and its contract tests change together.
- **CR-008**: The contract never carries an API key, in either direction.

### Key Entities

- **Settings**: What the screen needs before it can show anything: the contract version,
  whether the backend is simulated, the limits and accepted formats, the defaults, and the
  providers with their models.
- **Provider**: A model supplier (Anthropic Claude, OpenAI, Google Gemini) with a name, whether
  its API key is present, and an ordered list of models.
- **Model**: One selectable model: an identifier sent when a trace starts, and a display name.
- **Map**: The image being worked on: a reference, file name, original width and height, and,
  after a consented crop, a working image with its own width and height.
- **Grid proposal**: A suggested number of columns for a map, with its source: Detected or
  Estimated.
- **Grid**: Columns, rows, cell size in whole pixels, crop on the right and at the bottom, and
  whether the user has confirmed it. Always square, always from the top-left corner.
- **Trace**: One run on one map with one model. It has a state (running, completed,
  cancelled, failed, stopped at the cap), a sequence of phases, a feed, placed geometry and,
  when it ends, counts, elapsed time and cost.
- **Phase**: A named stage of a trace, with its position and the total number of phases.
- **Feed entry**: A reasoning line or a tool call with its outcome, in the order received.
- **Wall**: A straight segment between two points, in grid cells.
- **Portal**: A straight segment between two points, in grid cells; one type only.
- **Light source**: A point in grid cells. Its range and other light properties are not part
  of this feature's contract; the backend decides them at export.
- **Export**: The downloadable Universal VTT file for the geometry on the map, complete or
  partial, and whether it has been downloaded. From the stand-in it is a fixed sample file.
- **Preferences**: The last model, the tool-call display setting and the theme, kept on the
  user's device.
- **Scenario**: A named situation the stand-in backend plays out, chosen in configuration.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A first-time user, given a battlemap and no instructions, completes the flow
  from opening the workspace to a downloaded file in under 3 minutes with the stand-in's
  default pacing, not counting the time the trace itself runs.
- **SC-002**: With no API keys set and all access to model providers blocked, 100% of the
  screen's states listed in this specification can be reached and tested.
- **SC-003**: Each of the six named scenarios produces its intended state on every run, 20
  runs out of 20.
- **SC-004**: For every rejection and refusal kind, the message shown names the specific
  reason and, where a limit applies, the configured value; changing that value in
  configuration changes the message with no rebuild. Checked for 100% of kinds.
- **SC-005**: For a test set of at least 30 combinations of image size and columns, the rows,
  cell size, crop, refusals and suggestions shown match hand-calculated values in 100% of
  cases.
- **SC-006**: The grid overlay reflects a changed number of columns within 200 milliseconds
  on a map of the maximum configured dimension.
- **SC-007**: A placed item appears on the map within 1 second of being received. This holds
  for a trace of up to 2,000 placed items and 500 feed lines. (The rates below were measured on
  a trace of 2,000 items and 5,000 lines, with the feed in the status area beneath the map, and
  were not repeated: at every event rate up to 70,000 events a second, the highest measured, an
  item then appeared within 0.6 seconds, and up to 7,000 events a second within 0.1 seconds.
  No rate was found at which it failed for a trace of that size.) Beyond 2,000 items and 500
  lines it is not claimed; real traces produce far fewer feed lines than 500. With 2,000
  items on the map and 500 lines in the feed, typing in the columns field and toggling a
  layer each update the screen within 200 milliseconds, and during a scroll of the feed from
  top to bottom no single frame takes longer than 100 milliseconds.
- **SC-008**: After Cancel trace, the trace is shown as stopped within 2 seconds, and 100% of
  the geometry and feed lines received before the stop are still shown.
- **SC-009**: After a failed or capped trace, the retry and the download of the partial result
  are each one action, plus the confirmation when a result that was not downloaded would be
  replaced (FR-051), with no reload, in 100% of cases.
- **SC-010**: The counts shown in the status area and in the Export step always equal the
  number of items drawn on the map and the counts the backend reported.
- **SC-011**: The whole flow can be completed with the keyboard alone, at a viewport width of
  1280 pixels, in both themes, with no content cut off or unreachable.
- **SC-012**: In both themes, text has a contrast ratio of at least 4.5 to 1 against its
  background, and walls, portals and light sources are correctly identified from the map by a
  viewer who cannot distinguish the colours used (checked in greyscale).
- **SC-013**: After a reload, the last model, the tool-call setting and the theme are restored
  in 100% of cases, and no map, grid or trace is.
- **SC-014**: A second backend built only from the contract document passes the contract
  tests and drives the screen through the whole flow with zero changes to the screen. Within
  this feature, this is shown by the stand-in passing the contract tests and by the screen
  containing no reference to the stand-in.
- **SC-015**: A search of the screen and the stand-in finds no fixed size, limit, model name
  or phase name; every one is traced to the shared configuration, to the contract, or to the
  "Fixed on purpose" list of `data-model.md` section 5, which names each value that is neither
  and says why. *(The third source was added 2026-12-12: 25 values trace there, T119.)*
- **SC-017**: The file downloaded from the stand-in passes Universal VTT validation in 100%
  of downloads, in every scenario, after complete and incomplete traces alike.
- **SC-016**: In every state of the screen with the stand-in active, the "Simulated" marker is
  visible without scrolling, which the project owner confirms alone by passing through every
  state in each stand-in scenario at both supported widths; and one other person, who has not
  used the workspace, shown a finished simulated trace and asked whether the result is real,
  answers that it is simulated without being prompted towards the marker.

## Assumptions

- **One user, one map, one trace**: the workspace serves a single user on their own machine,
  with one map loaded and at most one trace running. Accounts, saved jobs and history are out
  of scope.
- **Shared configuration**: "one external configuration" is the shared configuration file
  introduced in Feature 1 (its FR-070), extended with the settings of FR-083. The suggested
  defaults are: formats PNG, JPEG and WebP; maximum dimension 8,192 pixels; maximum file size
  25 MB; maximum columns 60; 6 exact-fit suggestions; maximum zoom 800%; tool calls shown;
  dark theme; the successful-trace scenario paced over about 30 seconds.
- **Models offered**: the default configuration offers Anthropic Claude (Haiku, Sonnet, Opus),
  OpenAI (Luna, Terra, Sol) and Google Gemini (Hydrogen, Neon), each at its latest available
  version. The exact model identifiers are verified in Feature 3; in this feature they are
  display data only.
- **One model per trace**: the user picks one model. This feature has one agent role, so one
  model per trace satisfies the constitution's "a model for each agent role" (Principle III).
  It is not a deviation, and the plan's Constitution Check says so. Per-role choice arrives
  with the multi-agent feature.
- **Grid offsets**: the grid starts at the top-left corner and cannot be offset. The
  constitution asks that grid origin be correctable by the user (Principle V). The plan's
  Constitution Check records this as a justified deviation: the origin is fixed at the
  top-left corner in this feature, and correcting it is deferred to a later feature. The crop
  from the right and bottom edges is the only adjustment offered.
- **Design system timing**: the constitution places the design system in "the first feature";
  Feature 1 had no interface, so this is the first feature that can define it.
- **Decisions confirmed on 2026-12-10**: the following were first made by assumption and are
  now confirmed by the project owner (see Clarifications).
  - *Grid rule*: the feature description says rows and cell size "are calculated from the
    image so that cells are square". FR-022 makes that exact with whole-pixel cells,
    consistent with Feature 1, where the confirmed cell size is a whole number of pixels.
  - *Locks during a trace*: loading a map and changing the grid are unavailable while a trace
    runs, like the model list, so a running trace never has its map or grid changed under it.
  - *Confirmation on grid change*: changing a confirmed grid asks for confirmation when the
    result has not been downloaded, by the same rule as replacing the map and starting a new
    trace.
  - *No model preselected on a first visit*: the user chooses one before the first trace, so
    a paid model is never used by default.
  - *Cancelled event and ending details*: the contract adds a "Cancelled" ending event, and
    lets the failed, capped and cancelled events carry counts, elapsed time and cost, so the
    status area can report them.
  - *Extra settings*: the number of exact-fit suggestions, the maximum zoom and the stand-in's
    pacing are settings of the shared configuration (FR-083).
  - *Thresholds*: the numbers in the Success Criteria.
- **Phase names**: the phase names in the design canvas are placeholders. Real names come from
  Feature 3 through the contract.
- **Reasoning text**: the feed shows whatever reasoning the backend sends. What each provider
  actually returns (likely summaries) is settled in Feature 3.
- **Visual reference**: the "VTT Lightmap Tracer workspace" design canvas linked from
  `docs/design/feature-2-ui-workspace.md` is the visual reference for layout and style. Where
  it and this specification disagree, this specification wins.
- **Viewports**: laptop width only, 1280 pixels and wider. Tablet width (768 pixels), phones
  and every other width are out of scope from 2026-12-12 (a single-user course project run on
  one laptop; constitution 2.0.0), for this feature and all later ones: no check, test or
  validation for another width is to be added. The drawer layout (FR-095, FR-096) was built
  and is left in the code, working and untested.
- **Language**: the interface is in English, left to right.
- **Out of scope**: the real agent and its graph; calls to model providers; real grid
  detection; building and validating a Universal VTT export from traced geometry; cost
  calculation; splitting the map into areas; several agents; a verification agent; per-role
  models; editing geometry by hand; saved jobs; user accounts; scoring against ground truth;
  grid offsets; non-square cells; clipboard paste.
