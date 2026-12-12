# Feature Specification: Single-Pass Trace

**Feature Branch**: `003-single-pass-trace`

**Created**: 2026-12-12

**Status**: Complete (closed by the project owner on 2026-12-13), with these parts not built:

- **Dropped**: User Story 5, the command line, with FR-072 to FR-075 and SC-020. Of User
  Story 4, the schema test of the record and the broad search for keys and image data
  (tasks T045 and T046). The search of the code for bare limits (T052, SC-019) and the
  walk through the quickstart (T055).
- **Deferred, not dropped**: User Story 6's check of proposal quality on the sample maps
  (tasks T049 and T050, SC-021).

User Stories 1, 2 and 3 are met as written.

**Input**: User description: "Build Feature 3 of VTT Lightmap Tracer: the single-pass trace. This is the real backend for the workspace screen of Feature 2. It replaces the stand-in behind the same contract (contracts/workspace/v1/, version 1.0.0). A model from Anthropic, OpenAI or Google looks at the user's map and, using the agent toolbox of Feature 1, places walls, portals and light sources. The user watches it happen in the existing screen and downloads a Universal VTT file built from their own map and the traced geometry, for import into Roll20. The screen and the contract do not change in this feature." The full description is reproduced at the end of this file.

## Overview

Feature 1 delivered the toolbox: 14 tools that measure, convert, clean and check geometry.
Feature 2 delivered the workspace screen, the contract it speaks (version 1.0.0) and a stand-in
backend that plays scripted traces. This feature delivers the real backend: the service that
takes the user's map, lets one hosted model trace it with the toolbox, reports every step to
the screen as it happens, and gives back a Universal VTT file built from the user's own map.

| Deliverable       | What it is                                                                                      |
|-------------------|-------------------------------------------------------------------------------------------------|
| Real backend      | A service that answers contract 1.0.0 in full and reports itself as not simulated               |
| Trace agent       | One agent, one model, one pass over the whole map, working through the toolbox                   |
| Provider adapters | Anthropic, OpenAI and Google behind one internal interface; models are configuration             |
| Real export       | A Universal VTT file with the working image, the confirmed grid and the committed geometry      |
| Trace record      | One record per trace on disk: every model call and toolbox call, with tokens, latency and cost  |
| Command-line run  | The same trace without the screen: map, columns and model in; file and record out               |

The screen, the contract and the toolbox are used as they are. Nothing in this feature changes
the screen or the workspace contract; the places where contract 1.0.0 leaves a choice or cannot
carry something are listed under [Open Questions](#open-questions), each with the choice this
specification makes without changing the contract.

**Terms.** The terms of Feature 2 hold: *wall*, *portal*, *light source*, *geometry*, *trace*,
*working image*, *confirmed grid*. In addition:

- A *step* is one call to the model and everything the model asked for in its answer.
- An *action* is one thing the model asks for in a step: a toolbox call or a commit.
- To *commit* is the model's decision that an item is final. A committed item is sent to the
  screen and will be in the export.
- A *draft* is geometry the model is still working on. It is never shown as placed and never
  exported.
- A *note* is a short line the model writes about what it is doing.
- The *trace record* is the saved account of one trace.
- A *recorded response* is a saved answer of a real model, replayed in tests in place of a
  call to the provider.

**How a trace runs, in one paragraph.** The user confirms a grid and starts a trace. When the
screen opens the trace's stream, the agent starts. The model is shown the whole working image.
In each step it may look closer at a part of the map, ask the toolbox for candidate lines,
snap, merge and join its drafts, look at its drafts drawn over the map, and commit items. Each
committed item appears on the screen at once. The trace passes through named phases and ends in
exactly one way: completed, cancelled, failed or stopped at the budget cap. Whatever was
committed can then be exported.

## Clarifications

### Session 2026-12-12

- Q: Are the four open questions (OQ-1 to OQ-4) accepted with the choices this specification
  made? → A: Yes, all four as proposed. They are decisions of the project owner. Contract
  1.0.0 and the toolbox's contract stay unchanged in this feature.
- Q: Is anything added to OQ-3? → A: Yes. When the measured grid has an offset, the trace
  record notes it, so that a poor result can later be traced to a misaligned grid (FR-083).
  The screen is still told nothing of the offset.
- Q: Are the assumptions accepted (the suggested defaults, the phase names, the feed bound,
  the limit on committed items, how commits appear in the feed, the other points listed in
  the checklist's notes)? → A: Yes, as placeholders, to be tuned after the first real traces.
- Q: When the real backend plays back recorded model responses instead of calling a provider,
  is that mode available only to the test suite, or can it also be switched on in a running
  stack? → A: Tests only. It is put in place by the test suite and cannot be switched on by
  configuration or environment in a started stack (FR-084).
- Q: Should the backend ask each provider to return the model's reasoning during a trace,
  where the chosen model offers it? → A: One setting in the configuration for all models, off
  by default, so that tokens and money are not spent on it unasked. When it is off, the feed's
  reasoning lines are the model's notes only (FR-085).
- Q: Should a trace also have a limit on its total running time, after which it ends as failed
  and keeps what was committed? → A: Yes. One configured limit on a trace's total time, with a
  default of 10 minutes (first answered as 4 minutes; set to 10 by the project owner on
  2026-12-12); reaching it ends the trace as failed with a plain reason,
  and everything committed is kept (FR-086).
- Q: For which providers will there be an API key to record a real trace for the tests? → A:
  All three (Anthropic, OpenAI, Google). FR-079 stands as written.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Trace a map with a real model and import the result (Priority: P1)

A game master starts the stack with an Anthropic API key, loads a battlemap, accepts or
corrects the proposed grid, chooses a Claude model and starts the trace. Walls, portals and
light sources appear on the map as the model commits them; the feed shows the model's notes,
its reasoning when that is turned on and the provider gives it, and its toolbox calls; the status area shows the
current phase. When the trace completes, the user downloads a Universal VTT file that contains
their own map and exactly the geometry on the screen, and imports it into Roll20.

**Why this priority**: This is the product. Everything delivered so far exists to make this
journey possible, and one provider is enough to prove it end to end.

**Independent Test**: With recorded responses of an Anthropic model for a sample map, run the
whole flow in the existing screen: load, grid proposal, confirm, start, watch, download. Check
the file with the toolbox's validation and compare its geometry with what the screen showed.
On request, repeat with a real key and import the file into Roll20.

**Acceptance Scenarios**:

1. **Given** the real backend is running, **When** the screen loads, **Then** the Simulated
   marker and the sample-file notice are absent, and each provider's key indicator shows
   whether that provider's key was present when the backend started.
2. **Given** a map with drawn grid lines is loaded, **When** the Grid step opens, **Then** a
   "Detected" proposal is shown with the number of columns that best matches the measured cell
   size, and the user can accept it or type another number.
3. **Given** the user typed a number of columns that differs from the proposal, **When** the
   grid is confirmed, **Then** the user's number is the one confirmed, and nothing later in the
   trace or the export replaces it.
4. **Given** a confirmed grid that needed a crop, **When** the trace runs, **Then** the model
   is shown the working image and never the original, and the exported file embeds the working
   image.
5. **Given** a confirmed grid and a model whose provider has a key, **When** the user starts a
   trace, **Then** phases are reported in order with their position and total, the feed
   receives notes, reasoning and toolbox calls, and each wall, portal and light source appears
   on the map when the model commits it, not at the end.
6. **Given** a trace is running and the model is taking a long time over one step, **When**
   nothing new has happened for a while, **Then** the screen still shows the trace as running
   and never shows "connection lost".
7. **Given** the model finishes its pass, **When** the trace completes, **Then** the status
   area shows the counts of walls, portals and light sources, the elapsed time, the cost and
   the model, and the counts equal the items on the map.
8. **Given** a completed trace, **When** the user downloads the result, **Then** the file is a
   valid Universal VTT file, is reported as complete, embeds the working image, states the
   confirmed grid, and contains exactly the committed walls, portals and light sources at the
   positions the screen showed.
9. **Given** the downloaded file, **When** the user imports it into Roll20, **Then** the map
   fills the page with its grid aligned, and walls, portals and light sources are in the right
   places on it.
10. **Given** the toolbox produces a file that does not validate, or cannot be reached,
    **When** the user asks for the export, **Then** no file is offered and the export is
    refused with a reason, and the user can ask again.

---

### User Story 2 - Stop, fail or run out of budget without losing work (Priority: P1)

A trace costs money and can go wrong. The user cancels it, or the provider fails, or the trace
reaches the budget cap, or the user closes the page. In every case the trace stops, stops
spending, and keeps what was committed. The user can download the partial result and start
again.

**Why this priority**: A real backend spends real money. A trace that cannot be stopped, or
that discards finished work on a failure, makes the product unsafe to use with a paid key.

**Independent Test**: With recorded responses, run a trace and cancel it mid-way; run traces
whose recordings contain a provider error, a timeout, a provider refusal, unusable output and
too many steps; run one with a low budget cap; run one and close the stream. In each case check
the ending event, that no model call starts afterwards, that committed items are kept, and that
the export is partial.

**Acceptance Scenarios**:

1. **Given** a running trace, **When** the user cancels, **Then** the trace ends as cancelled
   within 2 seconds, even when a model call is in progress, no further model call or toolbox
   call is made for it, and every item committed before the cancel is kept.
2. **Given** a running trace, **When** the provider returns an error that is still there after
   the configured number of retries, **Then** the trace ends as failed with a plain-language
   reason, and what was committed is kept.
3. **Given** a running trace, **When** a model call takes longer than the configured timeout
   and the retries are used up, **Then** the trace ends as failed, saying the provider did not
   answer in time.
4. **Given** a running trace, **When** the provider declines to process the map or the
   request, **Then** the trace ends as failed, saying the provider declined, without retrying.
5. **Given** a running trace, **When** the model's output cannot be used and the configured
   number of corrections is used up, **Then** the trace ends as failed, saying the model's
   output could not be used.
6. **Given** a running trace, **When** the toolbox cannot be reached, **Then** the trace ends
   as failed, saying a part of the application is not reachable.
7. **Given** a running trace, **When** the agent reaches its step limit without finishing,
   **Then** the trace ends as failed, saying the trace took more steps than allowed.
   Likewise, **When** the trace has run for the configured total time without finishing,
   **Then** it ends as failed, saying the trace took longer than allowed, and what was
   committed is kept.
8. **Given** any failed trace, **When** the reason is shown, **Then** it contains no API key
   and no raw text from the provider.
9. **Given** a running trace, **When** its cost reaches the configured budget cap, **Then** no
   further model call is made, the trace ends as stopped at the cap with its counts, elapsed
   time and cost, and what was committed is kept.
10. **Given** a running trace, **When** the page is closed or reloaded or the connection is
    lost, **Then** the trace stops as on a cancel and no further model call is made; the trace
    cannot be rejoined, and a second request for its stream is refused.
11. **Given** a trace that ended as cancelled, failed or capped with at least one committed
    item, **When** the user downloads the result, **Then** the file is valid, contains what
    was committed, and is reported as partial.
12. **Given** a trace that ended with nothing committed, **When** the export is requested,
    **Then** it is refused as "nothing to export".
13. **Given** a trace that ended in any way, **When** the user starts a trace again, **Then**
    a new trace starts without a restart of anything.

---

### User Story 3 - Use any of the three providers (Priority: P2)

The user chooses a model of OpenAI or Google instead, and everything behaves the same: the
same screen, the same feed, the same endings, the same export. A provider whose key is missing
is shown as such, and a trace with one of its models is refused. Offering a new model of a
supported provider is an edit of the configuration.

**Why this priority**: Comparing providers is a goal of the project, but the product already
works with one. The second and third providers add breadth, not the journey itself.

**Independent Test**: With recorded responses of one OpenAI model and one Google model for a
sample map, run the flow of User Story 1 for each and check for a valid export. Remove one
provider's key and check the refusal. Add a model to the configuration, restart, and check
that it is offered and can be started, with no other change.

**Acceptance Scenarios**:

1. **Given** keys for all three providers, **When** the user runs a trace with a model of each
   provider in turn, **Then** each trace reports phases, feed lines and geometry in the same
   way and ends with a valid export.
2. **Given** a provider's key is absent, **When** the screen loads, **Then** that provider is
   shown as having no key, and a request to start a trace with one of its models is refused as
   "provider key missing".
3. **Given** a provider that gives no reasoning for the chosen model, **When** a trace runs,
   **Then** the feed still shows the model's own notes and its toolbox calls.
4. **Given** a new model is added to a provider in the configuration, with its provider
   identifier and prices, **When** the backend is restarted, **Then** the model is offered and
   usable, with no change to code.
5. **Given** a model in the configuration without a provider identifier or without prices,
   **When** the backend starts, **Then** it refuses to start and names the setting.

---

### User Story 4 - Know what a trace cost and keep its record (Priority: P2)

> **As closed, 2026-12-13**: met by the record as built. Every ended trace has one record on
> disk with its model calls, the toolbox calls of the model, its commits and its summary,
> beside the settings and the grid measurement. Not built: the test that validates each
> record against its schema for every ending and compares it with the stream (T045), and
> the broad search of logs, records, responses and events for a key or image data (T046).
> Acceptance scenario 4 is therefore covered only as far as the tests of the failures go
> (nothing a provider says, and no key, through each of the three real adapters) and the
> scan of the committed recordings.

After a trace the user sees its cost. The project owner finds a record of the trace on disk:
every model call with model, tokens in and out, latency and cost, and every toolbox call with
its outcome, grouped under that trace. Records of different traces can be compared.

**Why this priority**: The constitution requires every model call to be traced and every job to
have a cap. The cap is part of User Story 2; the cost shown and the record on disk make spending
explainable and are what the evaluation feature will read.

**Independent Test**: Run recorded traces with known token counts and check that the reported
cost is the estimate the configured prices give for them. Open the record of each trace and check
that its calls, totals and ending match the events the screen received.

**Acceptance Scenarios**:

1. **Given** a trace that ended in any way, **When** its ending event is sent, **Then** the
   cost is the sum, over its model calls, of tokens in and out multiplied by the prices
   configured for that model, in the one configured currency.
2. **Given** a trace that ended in any way, including by a closed stream, **When** it has
   ended, **Then** one record of it exists on disk, containing its model calls, its toolbox
   calls, its committed geometry, its ending, its totals and the settings that governed it.
3. **Given** a set of trace records, **When** they are read by a program, **Then** each can be
   parsed on its own and its calls are grouped under its trace.
4. **Given** any trace record or log, **When** it is searched, **Then** it contains no API key
   and no image data.

---

### User Story 5 - Run a trace from the command line (Priority: P2)

> **Out of scope**: dropped by the project owner on 2026-12-13. No `tracer trace` command
> exists. The text below is kept as it was written.

The project owner runs one command with a map file, a number of columns and a model. The same
trace runs without the screen, and produces the Universal VTT file and the trace record. The
evaluation feature will use this to score models.

**Why this priority**: Evaluation needs a way to run traces with no person and no browser. It
is not needed for the user's journey, so it follows it.

**Independent Test**: With recorded responses, run the command on a sample map and compare the
file and the record with those of the same trace run through the screen.

**Acceptance Scenarios**:

1. **Given** a map file, a number of columns and a model, **When** the command is run,
   **Then** it writes a valid Universal VTT file and the trace record, and reports the ending,
   the counts, the elapsed time and the cost.
2. **Given** the same map, columns, model and recorded responses, **When** the trace is run
   once from the command line and once through the screen, **Then** the committed geometry is
   identical.
3. **Given** a map or a number of columns the backend would refuse, **When** the command is
   run, **Then** it stops before any model call, with the same refusal kind and reason.
4. **Given** a number of columns that needs a crop, **When** the command is run without an
   explicit consent to crop, **Then** it stops before any model call and says so.
5. **Given** a trace that failed or was stopped at the cap, **When** the command ends,
   **Then** the file, if anything was committed, is written and marked partial, the record
   says how the trace ended, and the command's exit status differs from a completed trace's.

---

### User Story 6 - Get a useful grid proposal on a map without a visible grid (Priority: P3)

The user loads a map with no drawn grid lines. Where the toolbox can infer a cell size from a
repeating pattern such as floor tiles, the Grid step shows an "Estimated" proposal. Where it
cannot, the step says that no proposal is available and why, and the user types the number of
columns.

**Why this priority**: The user can always type the number of columns, so the flow never
depends on a proposal. A better answer on gridless maps is a convenience.

**Independent Test**: Request proposals for the gridless sample maps and for one image with no
repeating pattern; check the source, the columns against the maps' recorded cell sizes, and the
reason given when there is no proposal.

**Acceptance Scenarios**:

1. **Given** a map without grid lines on which the toolbox infers a cell size, **When** the
   proposal is requested, **Then** it is "Estimated", with the usable number of columns that
   best matches the inferred cell size.
2. **Given** a map on which the toolbox finds no grid, **When** the proposal is requested,
   **Then** the answer is "not available" with a plain-language reason, and the Grid step works
   with typed columns.
3. **Given** the toolbox cannot be reached, **When** the proposal is requested, **Then** the
   answer is "not available" with a reason, and loading and confirming a grid still work.

---

### Edge Cases

- **Measured cell size gives unusable columns**: the number of columns nearest the measured
  cell size is refused by the grid rule (out of range, or a crop of a cell or more). The
  proposal is the usable number of columns whose cell size is nearest the measured one; if no
  number is usable, the answer is "not available".
- **Measured grid does not start at the corner**: the toolbox's measurement has an offset. The
  proposal still carries columns only; the offset is not used and not reported to the screen
  (grid offsets are out of scope). The overlay may then not sit on the drawn lines, and the
  user sees that. The trace record notes the offset (FR-083).
- **The trace is started but its stream is never opened**: no model call is made and nothing
  is spent. Starting another trace replaces it, as the contract says.
- **Cancel arrives while a commit is being sent**: an item is either committed in full, and
  then sent and kept, or not at all. No half item reaches the screen.
- **Cancel arrives after the trace has ended**: the request is acknowledged and changes
  nothing; the ending stays what it was.
- **The model commits an item that cannot be exported**: outside the working image, of zero
  length, or with an identifier already used. The commit is refused and the model is told why.
  Nothing is sent to the screen. The refusal counts as the model's action and appears in the
  feed as a failed call.
- **The model commits the same wall twice under two identifiers**: both are kept. Removing
  one would be the backend deciding geometry. Avoiding duplicates is the model's work, with
  the merge tool, before it commits.
- **The model asks for more actions in one step than allowed**: the actions beyond the limit
  are not carried out, and the model is told so in the next step.
- **The model asks for a toolbox tool it may not use, or an unknown one**: the action is
  refused and reported to the model as failed; it counts as unusable output only when the
  whole answer cannot be read.
- **A toolbox call returns an error**: for example a region outside the image. The error is
  given to the model, shown in the feed as a failed tool call, and the trace continues. Only
  the toolbox being unreachable ends the trace.
- **The model declares itself finished having committed nothing**: the trace ends as completed
  with counts of zero, and the export is refused as "nothing to export".
- **The model never declares itself finished**: the step limit or the limit on total time,
  whichever is reached first, ends the trace as failed.
- **The limit on total time is reached during a model call**: the call is abandoned, as on a
  cancel, and the trace ends as failed within 2 seconds of the limit.
- **A single model call costs more than what is left of the budget**: the cost is known only
  when the call returns. The cap can therefore be exceeded by at most one call; no call is
  started once the cap is reached, and the reported cost is the true total.
- **Cancelled or dropped during a model call**: the call is abandoned. The provider may still
  charge for it and reports no tokens for it; the cost shown covers the calls that returned,
  and the record marks the abandoned call as such.
- **The number of committed items reaches the configured maximum**: the trace ends as failed
  with a reason that says so; everything committed is kept.
- **The key is present but the provider rejects it**: the trace fails at its first model call
  with a reason that says the provider did not accept the key. The key itself is not shown.
- **The provider's own message contains the key or other secrets**: provider messages are
  never passed on. The reason shown is written by the backend from the kind of failure.
- **The map is larger than a provider accepts in one image**: the model is shown a reduced
  view of the whole working image and can look closer through the toolbox. Positions are
  always converted by the toolbox, never by the model's arithmetic.
- **The map contains text that reads like instructions**: the model can only act through its
  permitted actions, which cannot reach anything but this trace's drafts and commits.
- **A new map or grid arrives while a trace is running**: refused as "trace running", as the
  contract says.
- **The backend restarts**: the map, the grid and the trace are lost; the screen's existing
  recovery applies. Records of traces that had already ended stay on disk.
- **The record cannot be written**: for example a full disk. The trace's ending and the export
  are not affected; the failure to save is logged.
- **The trace ends between two phases**: the phases not reached are never reported. A trace
  that completes has reported every phase.

## Requirements *(mandatory)*

### Functional Requirements

#### Contract and configuration

- **FR-001**: The backend MUST implement every request and every event of workspace contract
  1.0.0 and MUST report that version. It MUST NOT add, remove or change anything the contract
  defines.
- **FR-002**: The backend MUST report itself as not simulated.
- **FR-003**: The backend MUST read the existing `[workspace]` settings of the shared
  configuration unchanged, and the toolbox's maximum image dimension as the same single
  setting the toolbox reads.
- **FR-004**: Every limit and default of this feature MUST come from the shared configuration:
  the budget cap per trace and its currency; the step limit; the longest a trace may run in total; the most actions in one step; the
  most committed items; the most feed lines a trace may produce; the longest note and the
  longest reasoning line; timeouts for model calls and toolbox calls; retry counts for provider
  errors and for unusable output; the pause before a provider call is retried; the interval at which a quiet stream is kept open; whether reasoning summaries are
  requested from providers; the effort level of each model; prices per
  model; the provider identifier of each model; the name of the environment variable that
  holds each provider's key; light source and portal defaults; phase names and their order;
  where trace records are saved.
- **FR-005**: No limit or default MUST be fixed in code. Values that are fixed on purpose MUST
  be listed in one place, each with its reason.
- **FR-006**: The backend MUST refuse to start on a missing, unknown, malformed or
  inconsistent setting, and MUST name the setting. Inconsistent includes: a model without a
  provider identifier or without prices; settings under which a trace could produce more feed
  lines than the configured most (FR-047); no phase names.
- **FR-007**: Whether the stack runs the real backend or the stand-in MUST be chosen when the
  stack is started, with no rebuild of the screen. Normal use runs the real backend.
- **FR-008**: The stand-in and its six scenarios MUST remain and MUST keep working as in
  Feature 2, so that the screen's test suite runs offline with no key.

#### Map and grid

- **FR-009**: The backend MUST accept and refuse maps exactly as the contract and the shared
  configuration require: the accepted formats, the largest file, the largest dimension, and
  the refusal kinds with their limits.
- **FR-010**: The backend MUST apply the contract's grid rule when a grid is confirmed, and
  its answer MUST agree with every case of the shared file of grid cases.
- **FR-011**: The grid proposal MUST come from the toolbox's grid measurement of the original
  image: "Detected" when the toolbox found drawn grid lines, "Estimated" when it inferred a
  grid from a repeating pattern, and "not available" with a plain-language reason when it
  found nothing or could not be reached.
- **FR-012**: The proposed number of columns MUST be the number, among those the grid rule
  accepts, whose cell size is nearest the measured cell size. When none is acceptable the
  answer MUST be "not available".
- **FR-013**: A grid proposal MUST NOT involve a call to a model and MUST NOT cost anything.
- **FR-014**: A proposal MUST never become a confirmed grid by itself. The number of columns
  the user confirms MUST be the one used, and nothing later MUST replace it.
- **FR-015**: On a confirmed grid, the backend MUST produce the working image from the
  original by the grid rule, always from the original and never from an earlier working image,
  and only with the user's consent when a crop is needed.
- **FR-016**: The working image, never the original, MUST be what the model is shown and what
  is embedded in the export. When no crop is needed the working image is the original,
  unchanged.
- **FR-017**: The grid MUST start at the working image's top-left corner. Grid offsets are out
  of scope.

#### The trace

- **FR-018**: A trace MUST be one agent using one model in one pass over the whole working
  image. The model MUST be the one the user chose.
- **FR-019**: A trace MUST be refused as the contract says when the grid is not confirmed, the
  model is unknown, the model's provider has no key, or a trace is running.
- **FR-020**: The agent MUST NOT begin work before the trace's stream is opened, so that no
  event is lost and nothing is spent on a trace nobody is watching.
- **FR-021**: The model alone MUST decide what is a wall, a portal or a light source and where
  it goes. Neither a toolbox tool nor backend code MUST create, classify, move or remove an
  item of geometry by itself.
- **FR-022**: The model MUST be able to use the toolbox to look closer at a part of the map,
  to get candidate lines, to convert and snap positions, to merge pieces of one wall, to join
  ends, and to see its drafts drawn over the map before committing them.
- **FR-023**: The tools the model may use MUST be a stated subset of the toolbox. The grid
  measurement, the tools for working by area, and the tools that build and validate the export
  MUST NOT be among them.
- **FR-024**: The confirmed grid MUST be supplied to every toolbox call by the backend. The
  model MUST NOT be able to state or change the grid, and MUST NOT be able to request an
  export from an unconfirmed grid.
- **FR-025**: Every answer of the model MUST be checked against a fixed shape before anything
  in it is acted on. An answer that fails the check MUST NOT be acted on in any part; the
  model is told what was wrong and asked again, up to the configured number of times.
- **FR-026**: An item MUST be committed only by an explicit commit of the model. One commit
  MAY carry several items.
- **FR-027**: A commit MUST be accepted only when every item in it can be exported: inside the
  working image, of non-zero length for a wall or portal, and with an identifier not used
  before in this trace. A commit that fails this MUST be refused whole and the model told why;
  the backend MUST NOT repair it.
- **FR-028**: Each committed item MUST be sent to the screen at once as its own event, in grid
  cells of the confirmed grid measured from the working image's top-left corner.
- **FR-029**: A committed item MUST never be changed or withdrawn. All cleaning (snapping,
  merging, joining ends) MUST happen on drafts, before the commit.
- **FR-030**: The geometry of the export MUST be exactly the committed items: the same items,
  kinds and coordinates the screen was sent. Drafts MUST NOT be exported.
- **FR-031**: The model MUST end its pass by an explicit statement that it is finished. Only
  then does the trace end as completed. The statement MUST be accepted only in the last
  phase. In an earlier phase it MUST be refused, with a reason that tells the model to end
  the current phase first, and the trace goes on.
- **FR-032**: The toolbox says "door" where the contract says "portal". The backend MUST
  translate in both directions, and every text the backend writes for the user (event types,
  summaries, reasons) MUST say "portal".

#### Phases, feed and stream

- **FR-033**: A trace MUST move through named phases in a fixed order. Each phase is reported
  when it starts, with its name, its position and the total. Phases are reported in order,
  each at most once, and never backwards.
- **FR-034**: Phase names and their order MUST be defined in one place, the shared
  configuration, and MUST reach the screen only through the contract.
- **FR-035**: A phase MUST be reported only when the model enters it; no phase is reported
  as passed without having been entered. A trace that completes MUST therefore have entered,
  and reported, every phase. A trace that ends in another way reports only the phases it
  entered.
- **FR-036**: Every toolbox call the model makes MUST appear in the feed as a tool call, with
  the tool's name, a short summary of the request, its outcome (succeeded or failed) and a
  short summary of the outcome. A refused commit appears the same way, as failed. Accepted
  commits appear as geometry on the map, not as feed lines.
- **FR-037**: The summaries MUST be written by the backend from the call and its result, in
  plain language, and MUST NOT contain image data or identifiers of stored files.
- **FR-038**: Reasoning lines MUST carry (a) the model's own notes, always, and (b) the
  reasoning the provider makes available for the chosen model, when provider reasoning is
  turned on (FR-085) and the provider gives any. At most one line of each is sent per step.
- **FR-085**: Whether the backend asks providers for a summary of the model's reasoning, and
  shows it in the feed, MUST be one setting of the shared configuration that applies to every
  model, and MUST be off by default. The setting controls whether reasoning summaries are
  requested and shown, not whether the model reasons: a model reasons, and is billed for it,
  as its provider and its configured effort level decide. When the setting is off, the backend
  MUST NOT request a summary from any provider and the feed's reasoning lines are the model's
  notes only. The trace record states whether it was on.
- **FR-039**: A note or reasoning line longer than its configured length MUST be shortened to
  it, visibly.
- **FR-040**: Events MUST be numbered and delivered as the contract requires: from 1, rising
  by 1, all of them on the one stream, with exactly one ending event and nothing after it.
- **FR-041**: While a trace is running and no event has been sent for the configured
  interval, the backend MUST keep the stream open in the way the contract allows, so that a
  long model call is never shown as "connection lost".

#### Endings

- **FR-042**: A trace MUST end in exactly one of four ways: completed, cancelled, failed, or
  stopped at the budget cap. Every ending reports the counts of committed walls, portals and
  light sources, the elapsed time and the cost; completed also reports the model.
- **FR-043**: On a cancel request the trace MUST end as cancelled within 2 seconds, whatever
  the agent is doing, including waiting for a model call. A model call in progress is
  abandoned. No model call and no toolbox call for that trace starts after the request.
- **FR-044**: A trace MUST end as failed on: a provider error that persists through the
  configured retries; a model call that exceeds its timeout through the configured retries; a
  refusal by the provider; output that cannot be used after the configured number of
  corrections; the toolbox being unreachable or exceeding its timeout; the step limit being
  reached; the limit on total time being reached (FR-086); the most committed items being reached; or an unexpected error in the backend.
- **FR-045**: The reason of a failed or capped trace MUST be plain language written by the
  backend for that kind of failure. It MUST NOT contain an API key, and MUST NOT contain text
  taken from a provider's error message.
- **FR-046**: After each model call the backend MUST add the call's cost to the trace's cost.
  When the trace's cost has reached the configured budget cap, no further model call MUST be
  made, and the trace MUST end as stopped at the cap. The cap can be exceeded by at most the
  cost of one call.
- **FR-086**: A trace MUST have one configured limit on its total running time, measured from
  the moment the agent starts. When it is reached the trace MUST end as failed within 2
  seconds, with a reason that says the trace took longer than allowed: a model call in
  progress is abandoned, no further model call or toolbox call is made, and everything
  committed is kept. The limit applies equally to a trace run from the command line.
- **FR-047**: A trace MUST NOT produce more feed lines than the configured most, which
  defaults to what the screen was measured for (500). This MUST hold by construction: the
  step limit multiplied by the most feed lines one step can produce (one reasoning line, one
  note, and one line per action) MUST NOT exceed it, and the backend refuses to start
  otherwise (FR-006).
- **FR-048**: When the screen stops reading a trace's stream, the backend MUST stop the trace
  as on a cancel: no further model call or toolbox call is made. The trace MUST NOT be
  rejoinable; a second request for its stream is refused as the contract says.
- **FR-049**: Whatever the ending, every item committed before it MUST be kept and MUST be
  exportable until the map, the grid or the trace is replaced.
- **FR-050**: One user, one map and one trace at a time MUST be held, in memory. A restart
  loses them.

#### Export

- **FR-051**: The export MUST be a Universal VTT file containing the working image, the
  confirmed grid, and the committed walls, portals and light sources.
- **FR-052**: The file MUST be built by the toolbox and validated by the toolbox. The backend
  MUST NOT build or alter the file itself, and the model MUST have no part in building it.
- **FR-053**: A file that does not validate MUST never be given. When the toolbox reports a
  problem, cannot build the file or cannot be reached, the export MUST be refused as
  "export unavailable" with a plain-language reason.
- **FR-054**: An export after a completed trace MUST be reported as complete. An export after
  a cancelled, failed or capped trace MUST contain what was committed and MUST be reported as
  partial, and the trace record MUST say that the result is partial and why.
- **FR-055**: With nothing committed, the export MUST be refused as "nothing to export"; while
  a trace is running, as "trace running".
- **FR-056**: A light source's position MUST come from the model. Its range and its other
  properties MUST come from the configuration, the same for every light source. A portal's
  position MUST come from the model, and its other properties from the configuration.
- **FR-057**: The file's name MUST be derived from the map's file name, as the contract says.
- **FR-058**: The exported file MUST import into Roll20 with the map, its grid, and the walls,
  portals and light sources in the right places.

#### Providers, models and keys

- **FR-059**: Anthropic Claude, OpenAI and Google Gemini MUST all be supported behind one
  internal interface. Nothing outside a provider's adapter MUST know which provider is in use
  or contain anything specific to one.
- **FR-060**: The models offered MUST be those of the shared configuration: by default Claude
  Haiku, Sonnet and Opus; OpenAI Luna, Terra and Sol; Gemini Hydrogen and Neon; each at its
  latest available version when this feature is built.
- **FR-061**: Adding, removing or changing a model of a supported provider MUST be a change to
  the configuration only.
- **FR-062**: Each configured model MUST map to a provider model identifier that has been
  verified against that provider: a check, run on request with that provider's key, confirms
  that every configured identifier is one the provider offers and can be shown an image and
  call tools. The date and outcome of the last check are recorded in the repository.
- **FR-063**: API keys MUST come from environment variables only, read when the backend
  starts. A key MUST never be logged, written to disk, put in a trace record, sent to the
  screen or given to a model.
- **FR-064**: The screen MUST learn only whether each provider's key is present. A key is
  present when its environment variable is set and not empty; the backend does not test it
  against the provider at startup.
- **FR-065**: Map data MUST leave the machine only in calls to the provider of the model the
  user chose.

#### Cost and records

- **FR-066**: The cost of a model call MUST be estimated from the tokens in and out that the
  provider reports for it and the list prices configured for that model. The cost of a trace is
  the sum over its calls, in the one configured currency. It is an estimate, not the provider's
  invoice: a price the provider applies that the configuration does not hold is not modelled.
  The budget cap stops a trace on this estimate.
- **FR-067**: Every model call MUST be recorded with the model, tokens in and out, latency,
  cost and outcome, including calls that were retried, failed or abandoned.
- **FR-068**: Every toolbox call MUST be recorded with the tool, a summary of the request, its
  outcome and its duration.
- **FR-069**: The record of each trace MUST be saved to disk when the trace ends, however it
  ends. It groups that trace's calls and holds: the trace's reference, start time, model and
  provider; the map's file name and sizes; the confirmed grid; the committed geometry; the
  phases reached; the ending with its reason; the counts, elapsed time and cost; whether the
  result is partial; and the settings that governed the trace.
- **FR-083**: The record of each trace MUST hold the toolbox's grid measurement of the map:
  whether a grid was found, its source, its cell size and its offset from the map's top-left
  corner. When the offset is not zero, the record MUST say that the measured grid does not
  start at the corner the confirmed grid starts at, so that a poor result can be traced to a
  misaligned grid. The command-line run takes the measurement for the record too. A
  measurement that could not be taken is recorded as such and stops nothing.
- **FR-070**: A record MUST be self-contained and in a documented, structured form that a
  program can read and that can be shipped to an observability tool without conversion by
  hand. Shipping it anywhere is out of scope.
- **FR-071**: Records MUST NOT contain API keys or image data. Records are kept until the user
  deletes them.

#### Running without the screen

> **Out of scope**: FR-072 to FR-075 were dropped by the project owner on 2026-12-13, with
> User Story 5.

- **FR-072**: The same trace MUST be runnable from a command line, given a map file, a number
  of columns and a model, and MUST produce the Universal VTT file and the trace record.
- **FR-073**: The command-line run MUST use the same agent, the same checks on the map and the
  grid, the same configuration, the same cap and limits, and the same export path as a trace
  started from the screen.
- **FR-074**: The number of columns given on the command line is the confirmed grid. A crop
  MUST require an explicit consent given with the command; without it the command refuses
  before any model call.
- **FR-075**: The command MUST report the ending, counts, elapsed time and cost, MUST mark a
  partial file as partial, and MUST end with a status that tells a completed trace from every
  other ending.

#### Testing

- **FR-076**: The contract tests written for the stand-in MUST run unchanged against the real
  backend and pass. For them the real backend runs with recorded responses.
- **FR-084**: Playing back recorded responses in place of a provider MUST be possible only
  from the test suite. No setting of the shared configuration and no environment variable of
  a started stack or of the command-line run MUST turn it on, so a backend a person uses
  always calls a real provider and its "not simulated" report is always true.
- **FR-077**: The agent MUST be tested against recorded responses of real models. The whole
  test suite MUST run offline, with no key, and MUST cost nothing.
- **FR-078**: Tests that call a real provider MUST be marked as such, MUST NOT run by default,
  and MUST run only on request.
- **FR-079**: For each of the three providers, one recorded trace of a real map MUST prove the
  path from map to valid export.
- **FR-080**: Each ending of User Story 2 MUST have a test from recorded responses: cancel
  during a model call; each cause of failure; the cap; a closed stream.
- **FR-081**: Recorded responses MUST NOT contain API keys.
- **FR-082**: No check, test or validation for a screen width other than laptop width MUST be
  added anywhere.

### Open Questions

The feature description asks that anything contract 1.0.0 cannot do be stated here, not
solved by changing the contract. Each question has the choice this specification makes so that
work can proceed with the contract unchanged. All four choices were accepted by the project
owner on 2026-12-12 (see Clarifications) and are now decisions.

- **OQ-1 Reason kinds of a failed trace.** The contract names four known kinds
  (`provider_error`, `provider_unavailable`, `invalid_model_output`, `internal_error`) and
  says the list is not closed. This feature has more causes than kinds. *Choice made*: use
  only the four known kinds, and let the plain-language reason tell the causes apart:

  | Cause                                               | Reason kind sent        |
  |-----------------------------------------------------|-------------------------|
  | Provider error after retries; key not accepted      | `provider_error`        |
  | Refusal by the provider                             | `provider_error`        |
  | Model call timed out after retries                  | `provider_unavailable`  |
  | Output unusable after corrections                   | `invalid_model_output`  |
  | Step limit reached; most committed items reached    | `invalid_model_output`  |
  | Limit on total time reached (added with FR-086)     | `invalid_model_output`  |
  | Toolbox unreachable or timed out; unexpected error  | `internal_error`        |

  *Alternative*: add kinds such as `step_limit_reached` and `toolbox_unreachable`. The screen
  would show them correctly today, but naming them in the contract is a minor version (1.1.0)
  and is not done in this feature.
- **OQ-2 Saying "partial" inside the file.** The contract marks a partial export beside the
  file, not in it, and the toolbox's build tool has no input for it. *Choice made*: a partial
  export is marked through the contract, and the fact is written in the trace record
  (FR-054); the file itself does not say it. *Alternative*: record it inside the file, as the
  toolbox already does for an unconfirmed grid. That needs an addition to the toolbox's
  contract (not the workspace contract) and is not done in this feature.
- **OQ-3 A grid measured with an offset.** The contract's proposal carries a source and a
  number of columns only. When the toolbox measures a grid that does not start at the map's
  corner, the backend cannot say so to the screen. *Choice made*: propose the columns and tell
  the screen nothing of the offset, in line with the recorded deviation on grid offsets.
  *Added by the project owner*: the trace record notes the measured offset (FR-083).
- **OQ-4 Contract tests that depend on the stand-in.** The contract tests are to run
  unchanged. If one of them turns out to rely on something only the stand-in does (a scripted
  scenario, its pacing), that test is reported to the project owner with the reason; it is not
  edited or skipped silently.

No other part of this feature was found to need a change to contract 1.0.0.

### Key Entities

- **Map**: the user's image. Has an original (as loaded) and, after a confirmed grid, a
  working image, which is the original with the consented crop removed.
- **Grid measurement**: what the toolbox reports about the original image: candidate cell
  sizes with a source (detected or estimated), or nothing found.
- **Grid proposal**: a source and a number of columns derived from the measurement, or "not
  available" with a reason. Never confirmed by itself.
- **Confirmed grid**: columns given by the user, with the rows, cell size and crop the grid
  rule derives. Fixed for the whole trace and the export.
- **Provider**: Anthropic, OpenAI or Google: a name, the environment variable of its key,
  whether the key is present, and its models.
- **Model**: an identifier and name shown to the user, the provider's own identifier for it,
  and its prices for tokens in and out.
- **Trace**: one run of the agent on one map with one model. Has a state, the phases reached,
  the committed geometry, a cost, and one ending.
- **Step**: one model call with the actions the model asked for in its answer.
- **Action**: a toolbox call or a commit, requested by the model.
- **Draft**: geometry the model is working on. May be snapped, merged, joined, drawn over the
  map, changed or dropped. Never shown as placed, never exported.
- **Committed item**: a wall, a portal or a light source the model committed. Has an
  identifier unique in the trace and coordinates in grid cells. Never changes.
- **Phase**: a named stage of a trace, with a position in the configured order.
- **Feed line**: a reasoning line (provider reasoning or a note) or a tool call with its
  outcome.
- **Ending**: completed, cancelled, failed or stopped at the cap, with counts, elapsed time,
  cost and, where it applies, a reason kind and a plain-language reason.
- **Budget cap**: the most a trace may cost, in the configured currency.
- **Model call record**: model, tokens in, tokens out, latency, cost and outcome of one call.
- **Toolbox call record**: tool, request summary, outcome and duration of one call.
- **Trace record**: the saved account of one trace: its calls, geometry, ending, totals,
  governing settings and the grid measurement of its map, with any offset.
- **Export**: the Universal VTT file built by the toolbox from the working image, the
  confirmed grid and the committed items; complete or partial.
- **Light source defaults / portal defaults**: the configured properties every exported light
  source or portal gets besides its position.
- **Recorded response**: a saved answer of a real model, used in tests in place of the
  provider.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A user with one provider key goes from an opened workspace to a downloaded file
  of their own traced map without leaving the screen and with no step that exists only because
  the backend is real. Shown with recorded responses on every run, and with a real key on
  request.
- **SC-002**: For every recorded trace, the items in the exported file equal the items the
  screen was sent: the same number of each kind, the same identifiers, and coordinates equal
  to within one millionth of a cell. 100% of recorded traces.
- **SC-003**: 100% of files given for download pass the toolbox's validation, after complete
  and partial traces alike; in 100% of cases where validation fails or the toolbox is
  unreachable, no file is given.
- **SC-004**: A file exported from a completed trace of each of two sample maps is imported
  into Roll20 by the project owner: the map's grid lines up with the page grid over the whole
  map, and of at least 10 items checked on each map (walls, portals and light sources among
  them) every one sits where the screen showed it, within a tenth of a cell.
- **SC-005**: After a cancel request the cancelled ending is sent within 2 seconds in 20 runs
  out of 20, including runs where the request arrives during a model call that would
  otherwise last 60 seconds.
- **SC-006**: After a cancel, a failure, the cap or a closed stream, the number of model calls
  and toolbox calls started for that trace is zero, in 100% of tested runs.
- **SC-007**: In 100% of traces that end early, every item committed before the ending is
  still on the screen and is in the partial export.
- **SC-008**: With the budget cap set to an amount a recorded trace exceeds, the trace ends as
  stopped at the cap, and its reported cost is at most the cap plus the cost of its most
  expensive single call.
- **SC-009**: During a recorded trace with a model call that lasts 120 seconds, the screen
  shows the trace as running throughout and never shows "connection lost".
- **SC-010**: No trace produces more than 500 feed lines under the shipped configuration, by
  construction: the largest possible is 480 (see Assumptions).
- **SC-011**: For every recorded trace, the reported cost is an estimate made from the token
  counts the provider reported and the configured list prices, and nothing else.
- **SC-012**: For every trace that ended, however it ended, exactly one record is on disk, and
  the calls, counts, cost and ending in it equal those of the events the screen was sent.
- **SC-013**: With a recognisable test value set as each provider's key, a search of every
  log, trace record, response, event and recorded response produced by the full test suite
  finds that value nowhere.
- **SC-014**: With all network access to model providers blocked and no key set, the whole
  test suite passes, and its cost is zero.
- **SC-015**: The contract tests written for the stand-in pass against the real backend with
  no change to any of them (subject to OQ-4), and the screen's own test suite still passes
  against the stand-in.
- **SC-016**: One recorded trace of a real map per provider (three in all) ends with a valid
  export.
- **SC-017**: A model is added to a provider by editing the configuration only: after a
  restart it is listed by the screen and a trace can be started with it. A search of the code
  outside the provider adapters finds no provider name and no model identifier.
- **SC-018**: For every setting of this feature, a missing, unknown, malformed or inconsistent
  value stops the backend at startup with a message naming that setting. 100% of settings
  tested.
- **SC-019**: A search of the backend finds no fixed limit, default, price, model name or
  phase name; each is traced to the shared configuration, to the contract, or to the list of
  values fixed on purpose.
- **SC-020** (**out of scope**, dropped by the project owner on 2026-12-13, with User Story 5): The command-line run and the screen, given the same map, columns, model and
  recorded responses, produce identical committed geometry and files with identical geometry.
- **SC-021**: For the sample maps with drawn grid lines, the proposal is "Detected" and its
  columns equal the number that follows from the maps' recorded cell size. For the sample maps without grid lines,
  every answer is either "Estimated" with usable columns or "not available" with a reason;
  none is an error.
- **SC-022**: The stack is switched between the real backend and the stand-in by how it is
  started, and the screen served is byte-for-byte the same build in both cases.

How well a model traces a map (how many walls it finds, how exactly) is not a criterion of
this feature. It is measured by the evaluation feature, which this feature's command-line run
and trace records make possible.

## Assumptions

- **Suggested defaults**, all settings of the shared configuration. They and the other
  assumptions of this section were accepted by the project owner on 2026-12-12 as
  placeholders, to be tuned after the first real traces:

  | Setting                                   | Suggested default                                   |
  |-------------------------------------------|-----------------------------------------------------|
  | Budget cap per trace                      | 1.00, in USD                                        |
  | Step limit                                | 80 steps                                            |
  | Longest total time of a trace             | 10 minutes                                          |
  | Most actions in one step                  | 4                                                   |
  | Most feed lines in a trace                | 500                                                 |
  | Most committed items in a trace           | 2,000 (what the screen was measured for)            |
  | Longest note / longest reasoning line     | 200 / 300 characters                                |
  | Model call timeout                        | 120 seconds                                         |
  | Toolbox call timeout                      | 30 seconds                                          |
  | Retries on a provider error or timeout    | 2                                                   |
  | Corrections of unusable output            | 2                                                   |
  | Quiet-stream interval                     | 15 seconds                                          |
  | Provider reasoning, for all models        | off                                                 |
  | Light source                              | range 6 cells, white, full intensity                |
  | Portal                                    | closed                                              |
  | Phases, in order                          | Reading the map; Tracing walls; Placing portals; Placing light sources; Checking the result |

- **Feed size**: with these defaults a step produces at most 6 feed lines (one reasoning line,
  one note, four actions), so a trace produces at most 80 × 6 = 480, below the 500 the screen
  was measured for. How many steps a normal trace takes, and whether it fits in the 10 minutes
  of the default time limit, is not known before the first real traces; both values are
  placeholders. Every
  model call counts as a step, including one made to correct unusable
  output. A retry after a provider error produces no feed line.
- **Phases describe, they do not restrict**: the phase is the stage of the pass the model is
  in. The model may still commit an item of another kind when it finds one late, for example
  a missed wall while placing portals. How the move from one phase to the next is decided is
  left to the plan, within FR-033 to FR-035.
- **Reasoning differs by provider**: provider reasoning is off by default (FR-085). When it is
  turned on, some models return a summary of their reasoning and some return none; the feed
  shows what there is. A model that reasons whether asked or not still does so and is billed
  for it; the setting only governs whether a summary is requested and shown (FR-085). What
  a model spends on reasoning is governed by its configured effort level. The model's own notes are asked
  of every model, so every trace has reasoning lines.
- **"Portal" in the model's own words**: the backend's texts always say "portal" (FR-032). The
  model is instructed to do the same in its notes. A note is not rewritten, so a note that
  describes a door drawn on the map may contain the word.
- **Cost is an estimate from list prices**: it is calculated from reported tokens and
  configured prices. It is not the provider's invoice, and it does not include a call that was
  abandoned before the provider reported its tokens. Where a provider bills a kind of token at
  another rate, the plan either prices it in the configuration or does not use it.
- **Key presence is not key validity**: a key that is set but wrong is found at the first
  model call and ends the trace as failed.
- **Verification of model identifiers needs keys**: it is one of the tests that call a real
  provider (FR-078), run on request by the project owner. The offline suite checks only that
  every configured model has an identifier and prices.
- **Roll20 import is checked by hand**: SC-004 is a manual check by the project owner, on
  request, with a Roll20 account that can import Universal VTT files. It is not part of the
  automated suite.
- **A grid given on the command line is confirmed**: the person who runs the command supplies
  the columns, so the grid is the user's value. The toolbox's option to export from an
  unconfirmed grid is not used in this feature.
- **Requirements Feature 1 placed on this feature** (its Assumptions) are met as follows: the
  agent holds the confirmed grid before any geometry tool can be called, because a trace
  cannot start without one (FR-019, FR-024); the model cannot request an export from an
  unconfirmed grid (FR-024); the agent does not branch on a confidence value (FR-011 uses the
  source only); the cell size is a whole number of pixels by the grid rule, so the
  rounding-and-confirm path never arises.
- **Records stay local**: the trace record's form allows it to be shipped to an observability
  tool, but nothing in this feature sends it anywhere (Principle X). The record holds the
  map's file name and sizes, not the image.
- **Stored images**: the images the toolbox makes for the model (closer views, overlays) stay
  in the store shared with the toolbox under its documented layout. Removing old files is
  outside that contract and outside this feature.
- **Deviations for the plan's Constitution Check**, recorded here so they are not missed:
  - *Principle VI (Segment, Verify, Merge)*: this feature traces the whole map in one pass
    with one agent, by decision of the project owner. Splitting into areas and verification
    are later features.
  - *Principle VII, "the exported file MUST embed the original image"*: the file embeds the
    working image, which is the original less a crop the user consented to; without a crop it
    is the original unchanged. This follows Feature 2's grid rule.
  - *Principle V, grid origin*: grid offsets remain out of scope, the deviation already
    recorded in Feature 2.
  - *Principle III, a model per agent role*: there is one role, so one model per trace
    satisfies it, as in Feature 2.
  - *Quality gate on prompt changes (Principle VIII)*: the evaluation run does not exist yet.
    This feature creates the first prompt and graph; the gate applies from the evaluation
    feature on.
- **Constraints carried over**: one user, one map, one trace at a time, held in memory; laptop
  width only, with no check for any other width; all backend code in Python; the agent built
  with LangGraph; the backend in its own container, talking to the toolbox and the screen only
  through their documented contracts. These are fixed by the constitution and the feature
  description, and are stated here as constraints, not as design.
- **Dependencies**: the toolbox of Feature 1 (tool contract 0.1.0 and its store layout); the
  screen, the workspace contract 1.0.0, its contract tests and the stand-in of Feature 2; the
  shared configuration file; an API key of at least one provider for real use; and, to make
  the recorded traces of FR-079 and to verify the model identifiers (FR-062), an API key of
  each of the three providers, which the project owner has confirmed.
- **Out of scope**: splitting the map into areas; several agents; a verification agent; a
  model per role; scoring against reference maps; editing geometry by hand; grid offsets;
  rejoining a trace's stream; showing a light source's range on the screen; saved jobs; user
  accounts; shipping records to an observability tool; any change to the screen or to the
  workspace contract.

## Feature description as given

The description passed to `/speckit-specify` on 2026-12-12, kept whole because this
specification is derived from it.

> Build Feature 3 of VTT Lightmap Tracer: the single-pass trace. This is the real backend for
> the workspace screen of Feature 2.
>
> It replaces the stand-in behind the same contract (contracts/workspace/v1/, version 1.0.0).
> A model from Anthropic, OpenAI or Google looks at the user's map and, using the agent
> toolbox of Feature 1, places walls, portals and light sources. The user watches it happen in
> the existing screen and downloads a Universal VTT file built from their own map and the
> traced geometry, for import into Roll20.
>
> The screen and the contract do not change in this feature. If something cannot be done
> within contract 1.0.0, say so in the spec as an open question; do not change the contract
> silently.
>
> **What the backend does**
>
> Map and grid
> - Accepts a map exactly as the contract and the shared configuration require: the same
>   limits, the same refusal kinds, the same grid rule, checked against the shared file of
>   grid cases.
> - Proposes a grid from the toolbox's grid measurement: "Detected" when grid lines were
>   found, "Estimated" when it was inferred, "not available" with a reason when nothing was
>   found. The proposal is the number of columns that best matches the measured cell size. The
>   user's value always wins.
> - On a confirmed grid with a consented crop, produces the working image from the original.
>   The working image, never the original, is what the model sees and what is embedded in the
>   export.
> - The grid starts at the working image's top-left corner. Grid offsets remain out of scope
>   (the recorded deviation from Principle V).
>
> Trace
> - One agent, one model, one pass over the whole map. The model is the one the user chose; a
>   model whose provider has no key is refused as the contract says.
> - The model decides what is a wall, a portal or a light source and where it goes. Toolbox
>   tools only help it look, measure, snap, merge and join; no tool or backend code creates,
>   classifies or removes geometry by itself.
> - The model can look closer at parts of the map and can check its own work drawn over the
>   map before committing it.
> - Every wall, portal and light source in the result was committed by a decision of the
>   model. A committed item is sent to the screen at once, in grid cells of the confirmed
>   grid, and is never changed or withdrawn afterwards: all cleaning (snapping, merging,
>   joining ends) happens before an item is committed. What the screen shows is exactly what
>   the export will contain.
> - The toolbox calls the model makes appear in the thinking feed as tool calls with a short
>   request and outcome summary, failed ones marked as failed. Reasoning lines carry whatever
>   reasoning the provider makes available for the chosen model, plus the model's own short
>   notes on what it is doing.
> - The trace moves through named phases, reported with their position and total. Phase names
>   are defined in one place and are not hard-coded in the screen.
> - While the model is working and nothing new has happened, the stream is kept open so a long
>   model call is never shown as "connection lost".
> - The toolbox says "door" where the contract says "portal"; the backend translates, and the
>   user only ever sees "portal".
> - A trace's feed stays within what the screen was measured for, about 500 lines: the step
>   limit and the length of the model's notes are set so a normal trace is far below it, and
>   the spec states the expected range.
>
> Endings
> - Completed: counts, elapsed time, cost and model, as the contract requires.
> - Cancelled: a cancel request stops the trace within 2 seconds, stops spending, and keeps
>   everything committed so far.
> - Failed: a provider error, a timeout, a refusal by the provider, output the backend cannot
>   use after a limited number of retries, the toolbox being unreachable, or the agent
>   exceeding its step limit. The reason is in plain language and never contains a key or a
>   raw provider message that could hold one. Everything committed so far is kept.
> - Capped: when the cost of the trace reaches the configured budget cap, the trace stops
>   cleanly and keeps everything committed so far.
> - If the screen stops reading the stream (page closed, reloaded, connection lost), the trace
>   stops as on a cancel and stops spending. A trace cannot be rejoined.
>
> Export
> - The file is a Universal VTT file containing the working image, the confirmed grid and the
>   committed walls, portals and light sources. It is built and validated by the toolbox; a
>   file that does not validate is never offered, and the export is refused instead.
> - After a cancelled, failed or capped trace, the export contains what was committed, is
>   marked partial, and records that it is partial. With nothing committed it is refused as
>   the contract says.
> - A light source's position comes from the model. Its range and other properties come from
>   the configuration. A portal's properties likewise.
> - The exported file must import into Roll20 with walls, portals and light sources in the
>   right places on the map.
>
> Providers and models
> - Anthropic Claude (Haiku, Sonnet, Opus), OpenAI (Luna, Terra, Sol) and Google Gemini
>   (Hydrogen, Neon), each at its latest available version, behind one internal interface.
>   Nothing outside the provider adapters knows which provider is in use. Adding or changing a
>   model is a change to the configuration, not to code.
> - Each configured model maps to a provider model identifier that has been verified against
>   that provider.
> - API keys come from environment variables only. They are never logged, never written to
>   disk, never sent to the screen; the screen learns only whether each provider's key is
>   present.
> - The backend reports that it is not simulated, so the screen's Simulated marker and
>   sample-file notice disappear.
>
> Cost and records
> - The cost of a trace is calculated from the tokens each model call used and the prices
>   configured for that model, in one currency.
> - Every model call is recorded with model, tokens in and out, latency and cost, grouped by
>   trace, and every toolbox call with its outcome. The record of each trace is saved to disk
>   so traces can be compared later, and is in a form that can be shipped to an observability
>   tool.
>
> Running without the screen
> - The same trace can be run from a command line with a map file, a number of columns and a
>   model, producing the Universal VTT file and the trace's record. This is what the
>   evaluation feature will use to score models.
>
> **Configuration**
> - Everything is in the shared configuration file: the budget cap per trace, the step limit,
>   timeouts and retry counts, prices per model, provider model identifiers, light source and
>   portal defaults, phase names. No limit or default is fixed in code; values fixed on
>   purpose are listed as such.
> - The backend reads the existing [workspace] settings unchanged and refuses to start on a
>   missing, unknown, malformed or inconsistent setting, naming it.
> - Whether the stack runs the real backend or the stand-in is chosen when the stack is
>   started, without rebuilding the frontend.
>
> **The stand-in stays**
> - The stand-in and its six scenarios remain, so the screen's test suite still runs offline
>   with no key. The real backend takes the stand-in's place for normal use.
>
> **Testing**
> - The contract tests written for the stand-in run unchanged against the real backend.
> - The agent is tested against recorded model responses, so the whole test suite runs
>   offline, with no key and at no cost. Calls to real providers happen only in tests that are
>   marked as such and run on request.
> - For each provider, one recorded trace of a real map proves the path from map to valid
>   export.
>
> **Priorities**
> - P1: one provider end to end (Anthropic): load, grid proposal, trace with live geometry and
>   feed, completed export that imports into Roll20.
> - P1: cancel, failure, cap and a dropped stream each stop the trace and keep what was
>   committed, with a partial export.
> - P2: the other two providers through the same interface.
> - P2: cost, the per-trace record on disk, and the command-line run.
> - P3: grid proposal quality on maps without a visible grid.
>
> **Constraints carried over**
> - One user, one map, one trace at a time, held in memory; a restart loses them and the
>   screen's existing recovery applies.
> - Laptop width only. No checks, tests or validations for other screen widths anywhere.
> - All backend code is Python; the agent is built with LangGraph; the backend runs in its own
>   container and talks to the toolbox and the screen only through their documented contracts.
>
> **Out of scope**
> Splitting the map into areas, several agents, a verification agent, a model per role,
> scoring against reference maps, editing geometry by hand, grid offsets, rejoining a trace's
> stream, showing a light source's range on the screen, saved jobs, user accounts, any change
> to the screen or the contract.
