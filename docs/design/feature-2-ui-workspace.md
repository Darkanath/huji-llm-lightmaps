# Feature 2: UI workspace — decisions and /speckit.specify prompt

Agreed on 2026-12-10. Visual reference: the "VTT Lightmap Tracer workspace" design canvas (https://claude.ai/artifact/Pii1ZuXJjbkW5qnCaCxpJN).

## Feature numbering

| # | Feature | Status |
|---|---|---|
| 1 | Agent toolbox (MCP server) | Built; amendment for shared configuration in progress |
| 2 | UI workspace: the screen, all its states, the design system, and the contract it expects from the backend, running against a simulated backend | This document |
| 3 | Single-pass trace: the real agent, provider calls, grid proposal and export, implementing Feature 2's contract | Next |

Feature 2 is UI only (separation of concerns). The cost is that it cannot be demonstrated end to end until Feature 3, so its spec defines the backend contract to keep rework small.

## UI decisions

**Layout**
- One workspace screen: map as the main area, panel on the right with four accordion steps (Map image, Grid, Model, Export).
- The panel holds only settings and actions. Progress, results and model thinking sit beneath the map.
- Top bar: app name, provider key status chips, light/dark toggle. No API keys button or screen.
- Terms: walls, portals (not doors), light sources.

**Grid**
- The app proposes a grid (Detected or Estimated) and pre-fills columns.
- The user types columns; rows and cell size follow from the image (square cells). User value wins.
- Exact-fit column/row pairs offered as one-click suggestions.
- If the value doesn't fit: crop from right and bottom with consent, less than one cell per axis, no preview. Otherwise refuse and suggest the nearest usable value.
- Original file never modified. No grid offsets.

**Model**
- Radio buttons grouped by provider, last used preselected.
- Claude: Haiku, Sonnet, Opus. OpenAI: Luna, Terra, Sol. Gemini: Hydrogen, Neon. Latest version of each.
- Providers without a key stay listed but disabled.
- Checkbox "Show tool calls in the thinking feed", on by default.
- Start trace becomes Cancel trace while running; model list locked during a trace.
- Budget cap is not shown in the UI; it is a configuration option.

**Trace and feed**
- Status strip beneath the map: named phase, position, model, progress.
- Thinking feed: provider-available reasoning plus tool calls; stays open after the trace.
- Geometry appears on the map as it is placed.
- Cancel stops the trace only; placed geometry and the feed are kept.
- Failure or reaching the cap behaves like cancel, with the reason shown.
- Partial results can be exported with an "incomplete trace" warning.

**Configuration**
- No hard-coded sizes or limits. One external configuration read before the applications start (for example a .env file), with defaults, changeable without rebuilding. Each setting defined once and applied everywhere, including the toolbox.
- Suggested defaults: formats PNG/JPG/WebP, max dimension 8,192 px, max file size 25 MB, max columns 60, budget cap $2.00, tool calls shown, dark theme.

**Defaults chosen by Claude, not yet explicitly confirmed by Tal**
- Confirmation on replace or re-trace only when a result is unexported.
- No clipboard paste.
- Only the last model, tool-call checkbox and theme survive a reload.
- Light sources are in scope.
- A visible "Simulated" marker while the stand-in backend is active.

## /speckit.specify prompt

Paste only this block.

```text
/speckit.specify Build Feature 2 of VTT Lightmap Tracer: the UI workspace.

This feature delivers the complete workspace screen, every state it can be in,
the design system later features reuse, and the contract the screen expects
from the backend. It does not deliver the real trace: the agent, the calls to
model providers, real grid detection and the real export file are Feature 3.
In this feature the screen runs against a stand-in backend that follows the
same contract, so the whole flow can be used and tested without any model
provider. Feature 3 must be able to replace the stand-in without changes to
the screen.

A game master has a battlemap image and wants walls, portals and light sources
for dynamic lighting in Roll20 without tracing them by hand.

## Workspace screen
- One screen. The map is the main area. A panel on the right holds four steps
  as an accordion: 1 Map image, 2 Grid, 3 Model, 4 Export. A closed step shows
  a one-line summary of its current value. Steps 2 to 4 are unavailable until
  a map is loaded.
- The panel holds only settings and actions. Progress, results and the
  model's thinking are shown beneath the map, never in the panel.
- A top bar shows the application name, one status indicator per provider
  (API key present or missing) and a light/dark theme switch. There is no
  screen or control for entering API keys.
- Above the map: the file name, image size and grid size, switches to show or
  hide the grid and the traced geometry, and zoom controls.
- A legend distinguishes walls, portals and light sources. They must be
  distinguishable without relying on colour alone.
- This feature defines the design system (colour, type and spacing tokens,
  shared components, light and dark themes) that later features reuse.
- While the stand-in backend is active, the screen shows a clear, permanent
  "Simulated" marker so sample results are never mistaken for real ones.

## Step 1: Map image
- With no map loaded, the main area is a drop zone that states the accepted
  formats and limits and offers a file picker. Drag and drop and the file
  picker are the two ways to load a map.
- A rejected file shows the specific reason in the drop zone, using the
  configured limit in the message, and leaves any current map untouched.
- Loading a map opens the Grid step. Replacing the map clears the grid, the
  trace and the feed, and asks for confirmation only if there is a result
  that has not been exported.

## Step 2: Grid
- The screen shows the proposed grid it receives, labelled Detected (from
  visible grid lines) or Estimated (no visible grid), and pre-fills the
  number of columns.
- The user sets the grid by typing the number of columns. Rows and cell size
  are calculated from the image so that cells are square. The user's value
  always wins over the proposal.
- Column and row counts that fill the image exactly are offered as one-click
  suggestions.
- If the chosen columns do not fill the image exactly, the screen offers to
  crop the image from the right and bottom edges, stating the exact pixels
  removed on each. The crop happens only with the user's explicit consent,
  must be smaller than one cell on each axis, and has no preview; the map is
  redrawn cropped. If a larger crop would be needed, the value is refused and
  the nearest usable number of columns is suggested.
- The original file is never modified.
- The grid overlay on the map updates as the value changes.
- A trace cannot start until the user has confirmed the grid. Changing a
  confirmed grid clears the trace.
- Grid offsets are not supported: the grid starts at the image's top-left
  corner.

## Step 3: Model
- A single-choice list of radio buttons grouped by provider: Anthropic Claude
  (Haiku, Sonnet, Opus), OpenAI (Luna, Terra, Sol) and Google Gemini
  (Hydrogen, Neon), each at its latest available version. The list and each
  provider's key status come from the backend, not from the screen itself.
- The model used last time is preselected and marked. Providers without an
  API key remain listed but cannot be selected, with the reason shown.
- A checkbox, on by default and remembered, controls whether tool calls are
  shown in the thinking feed. It can be changed during a trace.
- A Start trace button. While a trace is running it becomes Cancel trace in
  the same place, and the model list is locked.

## Trace, progress and thinking feed
- Beneath the map, a status area shows the current named phase, the position
  in the sequence of phases, the model in use and a progress indicator.
- A thinking feed in the same area shows reasoning lines and, if enabled,
  tool calls with their outcomes, in the order received. It stays open after
  the trace ends.
- Walls, portals (one type) and light sources appear on the map as they are
  received, not only at the end.
- On completion the status area shows counts of wall segments, portals and
  light sources, the model, the elapsed time and the cost, and the panel
  moves to Export.
- Cancelling stops the trace only. Geometry already placed stays on the map
  and the feed is kept.
- A failure, or a trace stopped at the budget cap, behaves like a cancel: the
  reason is shown in plain language in the status area, what was placed is
  kept, and Start trace retries.
- Starting a new trace replaces the previous geometry and feed, with
  confirmation if there is a result that has not been exported.

## Step 4: Export
- A download action for the result. After a cancelled, failed or capped
  trace, whatever was placed can still be downloaded; the step shows an
  "incomplete trace" warning listing what the file will contain.
- With nothing placed, there is nothing to export and the step says so.
- In this feature the downloaded file comes from the stand-in backend and is
  sample data. Producing a valid Universal VTT file is Feature 3.

## Backend contract (defined here, implemented for real in Feature 3)
The spec must define, as a documented and versioned contract, everything the
screen asks of the backend and everything it receives:
- Settings the screen needs: limits, accepted formats, the models offered per
  provider and each provider's key status.
- Submitting a map and receiving either its details or a specific rejection.
- Receiving a grid proposal with its source (Detected or Estimated).
- Confirming a grid, including a consented crop.
- Starting a trace with the chosen model, and cancelling it.
- The stream of trace events: phase started, reasoning line, tool call with
  outcome, wall placed, portal placed, light source placed, completed (with
  counts, elapsed time and cost), failed (with reason), stopped at the cap.
- Requesting the export, complete or partial.
The contract is the only thing the screen depends on. Nothing in the screen
may assume how the backend works.

## Stand-in backend
- Follows the contract exactly and needs no API keys and no network access
  to model providers.
- Offers named scenarios chosen through configuration, not through the
  screen: successful trace, failure partway, stopped at the cap, a provider
  without a key, an Estimated grid, a rejected upload.
- Paces its events so progress, the feed and cancelling can be observed and
  tested.

## Configuration
- No size or limit is fixed in code. Accepted formats, maximum image
  dimension, maximum file size, maximum columns, the models offered per
  provider, the defaults for theme and tool-call display, and the stand-in
  scenario all come from one external configuration that is read before the
  applications start, ships with default values, and can be changed without
  rebuilding.
- Each setting is defined once and applies everywhere it is used; the screen
  shows configured values in its text and messages.
- The budget cap has no control in the screen.

## Remembered between visits
- The last model, the tool-call checkbox and the theme. Maps, grids and
  traces are not kept after a reload.

## Out of scope
The real agent and its graph, calls to model providers, real grid detection,
the real Universal VTT export and its validation, cost calculation, splitting
the map into areas, several agents, a verification agent, per-role models,
editing geometry by hand, saved jobs, user accounts, scoring against ground
truth, grid offsets, non-square cells, clipboard paste.
```

## Notes for later sessions

**Feature 2 plan**
- Stack: React frontend in its own container; the stand-in backend as a small service or mock layer behind the same contract; shared .env configuration.
- The design canvas is the visual reference. Phase names in it are placeholders.

**Feature 3 (single-pass trace)**
- Implements the Feature 2 contract with the real LangGraph agent and the toolbox.
- Carries over from the earlier combined prompt: one agent traces the whole map in a single pass; a partial file must pass the same validation as a complete one, with incomplete items dropped; the file records that it is partial and the grid's source; the cropped image is what is traced and exported; the budget cap stops a trace cleanly.
- Verify the latest model ID for each of the eight models; Sol's version (GPT-6.1 vs a possible 6.2) was unconfirmed on 2026-12-10.
- Verify what reasoning each provider returns for the thinking feed; expect summaries, not raw reasoning.
