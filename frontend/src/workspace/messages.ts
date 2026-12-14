// What the screen says when something is refused: one sentence builder per refusal kind of
// contracts/workspace/v1/README.md "Refusals", the two kinds the screen decides itself,
// "connection lost", a map that could not be sent, and why a map cannot be replaced while a
// trace runs. With them, the one sentence that states what is accepted as a map, and what
// the Grid, Model and Export steps and the status area say of themselves.
//
// Refusals are told apart by `kind` only. Every value in a sentence comes from the Problem
// (its `limit`, its `nearest_columns`) or from an argument; none is written here, so a
// changed configuration changes the sentence with no rebuild (SC-004, SC-015). A kind this
// file does not know is answered with the backend's own `message`.

import type { ConfirmedGrid, Limit, Problem, Settings } from "../contract/generated/api";
import type { RefusedGrid } from "../grid/grid";
import type {
  ChangeEntry,
  EndedStatus,
  FeedEntry,
  ItemIgnoredEntry,
  ToolCallEntry,
  TraceCounts,
  TraceReason,
} from "../trace/machine";
import { formatFileSize, formatList, formatNumber, formatPixels } from "./format";
import type { ExportState, StartTraceUnavailable } from "./state";

/** What the screen knows about the refused action and the backend does not repeat. */
export interface MessageContext {
  /** The name of the file that was sent, for the kinds that are about a file (FR-014). */
  readonly fileName?: string | undefined;
}

type Builder = (problem: Problem, context: MessageContext) => string;

/** The file by its name, as the subject of a sentence. */
function theFile(context: MessageContext): string {
  return context.fileName === undefined || context.fileName === ""
    ? "This file"
    : `“${context.fileName}”`;
}

/** The number a limit of this name carries, or null when the problem has no such limit. */
function numberLimit(limit: Limit | undefined, name: string): number | null {
  return limit?.name === name && typeof limit.value === "number" && Number.isFinite(limit.value)
    ? limit.value
    : null;
}

/** The labels a limit of this name carries, or null when the problem has no such limit. */
function listLimit(limit: Limit | undefined, name: string): readonly string[] | null {
  return limit?.name === name && Array.isArray(limit.value) && limit.value.length > 0
    ? limit.value
    : null;
}

const builders = {
  // Submit a map.
  format_not_accepted: (problem, context) => {
    const formats = listLimit(problem.limit, "accepted_formats");
    const reason = `${theFile(context)} is not in an accepted format.`;
    return formats === null ? reason : `${reason} Use ${formatList(formats)}.`;
  },
  file_too_large: (problem, context) => {
    const bytes = numberLimit(problem.limit, "max_file_size_bytes");
    const reason = `${theFile(context)} is too large.`;
    return bytes === null ? reason : `${reason} The largest file accepted is ${formatFileSize(bytes)}.`;
  },
  dimension_too_large: (problem, context) => {
    const pixels = numberLimit(problem.limit, "max_image_dimension_px");
    const reason = `${theFile(context)} has too many pixels on one side.`;
    return pixels === null ? reason : `${reason} The longest side accepted is ${formatPixels(pixels)}.`;
  },
  not_an_image: (_problem, context) => `${theFile(context)} could not be read as an image.`,

  // Confirm a grid.
  columns_out_of_range: (problem) => {
    const columns = numberLimit(problem.limit, "max_columns");
    return columns === null
      ? "Enter a whole number of columns within the range allowed."
      : `Enter a whole number of columns, no more than ${formatNumber(columns)}.`;
  },
  cell_too_small: () =>
    "With this many columns a cell would be smaller than one pixel. Enter fewer columns.",
  no_complete_row: () =>
    "With this many columns a cell is taller than the image, so no complete row fits. Enter more columns.",
  crop_too_large: (problem) => {
    const reason = "This number of columns would cut a whole cell or more off an edge of the image.";
    return typeof problem.nearest_columns === "number"
      ? `${reason} The nearest that fits is ${formatNumber(problem.nearest_columns)} columns.`
      : `${reason} No number of columns close to it fits this image.`;
  },
  crop_consent_required: () =>
    "This grid cuts a strip off the right or bottom edge of the image. Accept the crop to confirm the grid.",

  // Start a trace.
  grid_not_confirmed: () => "Confirm the grid before starting a trace.",
  model_unknown: () => "The chosen model is no longer offered. Choose another model.",
  provider_key_missing: () =>
    "The provider of the chosen model has no key configured. Choose a model of another provider.",
  screen_too_old: () =>
    "This page is older than the service it works with and cannot show its traces. Reload the page.",

  // The stream.
  stream_already_opened: () =>
    "The progress of this trace was already opened once, and a trace cannot be rejoined.",

  // Export.
  nothing_to_export: () => "There is nothing to download yet. Run a trace first.",
  export_unavailable: () => "The file could not be produced. Try the download again.",

  // Several requests.
  trace_running: () => "A trace is running. Wait for it to end, or cancel it.",
  map_not_found: () => mapGoneMessage(),
  trace_not_found: () => "The backend no longer has this trace. Start a new trace.",
  invalid_request: () =>
    "The backend did not accept the request as it was sent. Reload the page and try again.",
  internal_error: () => "Something went wrong in the backend. Try again.",
} satisfies Record<string, Builder>;

/** A refusal kind the screen has its own sentence for. */
export type KnownKind = keyof typeof builders;

/** Every kind the screen has its own sentence for. */
export const KNOWN_KINDS = Object.keys(builders) as readonly KnownKind[];

function isKnown(kind: string): kind is KnownKind {
  return Object.hasOwn(builders, kind);
}

/**
 * The sentence for a refusal. For a kind this screen does not know, the backend's message.
 */
export function problemMessage(problem: Problem, context: MessageContext = {}): string {
  if (!isKnown(problem.kind)) return problem.message;
  const build: Builder = builders[problem.kind];
  return build(problem, context);
}

/** What is said wherever the backend has reported that it no longer has the map. */
export function mapGoneMessage(): string {
  return "The backend no longer has this map. Load the map again.";
}

/**
 * Whether the refusal says that the backend no longer has the map. The place that shows
 * such a refusal offers to load the map again (plan.md, "Failures"): the screen still holds
 * the file, and the backend does not. A trace that is missing is not this: the map may
 * well be there, and a new trace is its recovery.
 */
export function mapMustBeLoadedAgain(problem: Problem): boolean {
  return problem.kind === "map_not_found";
}

/**
 * Whether the refusal says that the backend no longer has the trace. Nothing more will come
 * of such a trace, so the screen ends it too.
 */
export function traceIsGone(problem: Problem): boolean {
  return problem.kind === "trace_not_found";
}

/** The button of that recovery: it sends the file the screen holds once more. */
export function loadMapAgainLabel(): string {
  return "Load the map again";
}

// The two reasons the screen decides before anything is sent, so they are not kinds of the
// contract.

/** More than one file was dropped or chosen. */
export function tooManyFilesMessage(fileCount: number): string {
  return `Drop one file at a time. ${formatNumber(fileCount)} files were dropped.`;
}

/** What was dropped is not a file (text or a link, for instance). */
export function notAFileMessage(): string {
  return "That is not a file. Drop an image file, or choose one.";
}

/** The stream of a running trace was lost. */
export function connectionLostMessage(): string {
  return "The connection was lost. Everything received until then is kept.";
}

// The map.

/**
 * What is accepted as a map, in the words and numbers of the settings (FR-012). The one
 * sentence for it: the drop zone and the Map step both show this.
 */
export function acceptedImagesMessage(
  settings: Pick<Settings, "accepted_formats" | "max_image_dimension_px" | "max_file_size_bytes">,
): string {
  const labels = settings.accepted_formats.map((format) => format.label);
  return `Use ${formatList(labels)}. The longest side may be up to ${formatPixels(
    settings.max_image_dimension_px,
  )} and the file up to ${formatFileSize(settings.max_file_size_bytes)}.`;
}

/**
 * Why a map cannot be loaded or replaced while a trace is running (FR-019). The one
 * sentence for it: the Map step and the map area both show this.
 */
export function mapLockedMessage(): string {
  return "The map cannot be replaced while a trace is running. Cancel the trace first, or wait for it to end.";
}

/** The kind of `mapNotSentProblem`. Not a kind of the contract: the screen's own. */
const MAP_NOT_SENT = "map_not_sent";

/**
 * A file that got no answer from the backend (FR-066), in the shape of a refusal, so that
 * it is shown where refusals of a file are shown. Its kind is not one of the contract's, so
 * `problemMessage` gives its message as written here.
 */
export function mapNotSentProblem(fileName: string): Problem {
  return {
    kind: MAP_NOT_SENT,
    message: `${theFile({ fileName })} could not be sent: the backend did not answer. Check that it is running, then choose the file again.`,
  };
}

// The grid.

/** A grid's columns, rows and cell size, as every grid sentence takes them. */
type GridSize = { readonly columns: number; readonly rows: number; readonly cell_size_px: number };

/** A count of pixels in words, as the specification writes a crop: "20 pixels", "1 pixel". */
function pixelCount(pixels: number): string {
  return `${formatNumber(pixels)} ${pixels === 1 ? "pixel" : "pixels"}`;
}

/** A size as width by height: "1,980 × 1,452 px". */
function pixelSize(width: number, height: number): string {
  return `${formatNumber(width)} × ${formatPixels(height)}`;
}

/** What each source of a proposal means, in one line beside its badge (FR-020). */
export function proposalSourceExplanation(source: "detected" | "estimated"): string {
  return source === "detected"
    ? "from visible grid lines"
    : "the image shows no grid, so this is a guess to check";
}

/** The name of the progress shown while the proposal is awaited (FR-065). */
export function proposalWaitingMessage(): string {
  return "Looking for a grid in the image";
}

/** The backend answered that it has no proposal for this image. */
export function noProposalMessage(): string {
  return "No proposal available. Enter the number of columns yourself.";
}

/** The proposal got no answer. The field stays usable (FR-066). */
export function proposalFailedMessage(): string {
  return "The grid proposal could not be fetched. Enter the number of columns yourself.";
}

/**
 * The Grid step in one line (FR-003): the grid and whether it is confirmed. With no grid
 * to state, only that none is confirmed.
 */
export function gridSummaryMessage(grid: GridSize | null, confirmed: boolean): string {
  if (grid === null) return "Not confirmed";
  const size = `${exactFitLabel(grid.columns, grid.rows)} · ${formatPixels(grid.cell_size_px)}`;
  return `${size} · ${confirmed ? "confirmed" : "not confirmed"}`;
}

/** The grid as the map header states it (FR-008): "12 × 8 cells · 140 px". */
export function gridCellsMessage(grid: GridSize): string {
  return `${exactFitLabel(grid.columns, grid.rows)} cells · ${formatPixels(grid.cell_size_px)}`;
}

/** The heading of the exact-fit suggestions (FR-025). */
export function exactFitsHeading(): string {
  return "Sizes that fit this image exactly";
}

/** A pair of columns and rows: "40 × 30". */
export function exactFitLabel(columns: number, rows: number): string {
  return `${formatNumber(columns)} × ${formatNumber(rows)}`;
}

/** The entered columns need no crop. */
export function gridFillsImageMessage(): string {
  return "This grid fills the image exactly. No cropping is needed.";
}

/**
 * What confirming a grid that does not fill the image removes (FR-026): the pixels from the
 * right edge and from the bottom edge, each stated only when it loses any, and the size of
 * the image that is left.
 */
export function cropOfferMessage(
  grid: GridSize & { readonly crop_right_px: number; readonly crop_bottom_px: number },
): string {
  const edges = [
    grid.crop_right_px > 0 ? `${pixelCount(grid.crop_right_px)} from the right edge` : null,
    grid.crop_bottom_px > 0 ? `${pixelCount(grid.crop_bottom_px)} from the bottom edge` : null,
  ].filter((edge) => edge !== null);
  const left = pixelSize(grid.columns * grid.cell_size_px, grid.rows * grid.cell_size_px);
  return `This grid does not fill the image. Confirming it removes ${edges.join(" and ")}, leaving an image of ${left}. Your file is not changed.`;
}

/** The label of the consent to a crop (FR-026). */
export function cropConsentLabel(): string {
  return "Crop the image to fit this grid";
}

/**
 * Why the screen itself refuses a number of columns (FR-023), before anything is sent. Out
 * of range states the permitted range from the configured maximum; the other reasons read
 * as the same refusal from the backend does.
 */
export function gridRefusalMessage(refusal: RefusedGrid, maxColumns: number): string {
  if (refusal.kind === "columns_out_of_range") {
    return `Enter a whole number of columns from ${formatNumber(1)} to ${formatNumber(maxColumns)}.`;
  }
  const nearest = refusal.kind === "crop_too_large" ? refusal.nearest_columns : null;
  return problemMessage({
    kind: refusal.kind,
    message: "",
    ...(nearest === null ? {} : { nearest_columns: nearest }),
  });
}

/** The label of the one-click suggestion of a number of columns (FR-024). */
export function columnsSuggestionLabel(columns: number): string {
  return `Use ${formatNumber(columns)}`;
}

/** Why Confirm grid is unavailable, when the reason is in the step itself. */
export type ConfirmUnavailable = "no_columns" | "refused" | "consent_needed";

export function confirmUnavailableMessage(reason: ConfirmUnavailable): string {
  switch (reason) {
    case "no_columns":
      return "Enter a number of columns first.";
    case "refused":
      return "Enter a number of columns that can be used first.";
    case "consent_needed":
      return "Tick the box above to accept the crop first.";
  }
}

/** The kind of `gridNotConfirmedProblem`. Not a kind of the contract: the screen's own. */
const GRID_NOT_CONFIRMED = "grid_not_confirmed_no_answer";

/**
 * A confirmation of the grid that got no answer from the backend (FR-066), in the shape of
 * a refusal, so that it is shown where refusals of a grid are shown: under the columns
 * field. Its kind is not one of the contract's, so `problemMessage` gives its message as
 * written here.
 */
export function gridNotConfirmedProblem(): Problem {
  return {
    kind: GRID_NOT_CONFIRMED,
    message:
      "The grid could not be confirmed: the backend did not answer. Check that it is running, then confirm again.",
  };
}

/** A confirmed grid in words, with the cropped size when the image was cropped (FR-027). */
export function gridConfirmedMessage(grid: ConfirmedGrid): string {
  const size = `${exactFitLabel(grid.columns, grid.rows)} cells of ${formatPixels(grid.cell_size_px)}.`;
  return grid.crop_right_px > 0 || grid.crop_bottom_px > 0
    ? `${size} The image was cropped to ${pixelSize(grid.working_width_px, grid.working_height_px)}; your file is not changed.`
    : size;
}

/** What changing a confirmed grid does (FR-033). */
export function gridChangeNote(): string {
  return "Changing a confirmed grid clears the trace, since wall positions depend on it.";
}

/** Why the grid cannot be changed while a trace is running (FR-034). */
export function gridLockedMessage(): string {
  return "The grid cannot be changed while a trace is running. Cancel the trace first, or wait for it to end.";
}

// The trace. Phase names, tool names and the model's own lines are shown as received
// (FR-042); what is written here is only what the screen itself says around them.

/** What the status area says while there is no trace on this map and grid. */
export function traceIdleMessage(): string {
  return "No trace yet. Confirm the grid, choose a model and start the trace: its progress appears here.";
}

/** What step 4, Tracing, says while no trace has begun: what it will hold. */
export function tracingIdleMessage(): string {
  return "What the model writes, line by line, appears here once a trace starts.";
}

/** What the status area says between the start of a trace and its first phase. */
export function traceStartingMessage(): string {
  return "Starting the trace";
}

/**
 * What the status area says, in place of the phase, between Cancel trace and the ending
 * event: the trace is over only when the backend says so (FR-047, FR-065).
 */
export function traceCancellingMessage(): string {
  return "Cancelling the trace";
}

/** A phase's position among the phases, from the backend's numbers (FR-041): "Step 2 of 4". */
export function phasePositionMessage(phase: { readonly position: number; readonly total: number }): string {
  return `Step ${formatNumber(phase.position)} of ${formatNumber(phase.total)}`;
}

/**
 * What stands between two parts of the status area in its text, where the screen shows only
 * space: the end of a phrase. It is not seen; it is there so that the text reads as phrases
 * when it is read out (FR-069).
 */
export function statusPhraseBreak(): string {
  return ". ";
}

/** The same between the items of a list in the status area: the three counts. */
export function statusListBreak(): string {
  return ", ";
}

/** The outcome of a trace, as its badge says it. */
export function traceOutcomeLabel(status: EndedStatus): string {
  switch (status) {
    case "completed":
      return "Trace complete";
    case "cancelled":
      return "Trace cancelled";
    case "failed":
      return "Trace failed";
    case "capped":
      return "Stopped at the budget cap";
  }
}

/** What a count counts, in the singular for one: "wall segments", "portal". */
export function itemCountLabel(kind: "walls" | "portals" | "lights", count: number): string {
  const one = count === 1;
  switch (kind) {
    case "walls":
      return one ? "wall segment" : "wall segments";
    case "portals":
      return one ? "portal" : "portals";
    case "lights":
      return one ? "light source" : "light sources";
  }
}

/** Why a trace failed or was capped: the backend's own sentence, or the screen's for a lost stream. */
export function traceReasonMessage(reason: TraceReason): string {
  return reason.source === "backend" ? reason.text : connectionLostMessage();
}

/** The faint label of a feed line, by its kind (FR-043). */
export function feedLabel(kind: FeedEntry["kind"]): string {
  switch (kind) {
    case "reasoning":
      return "Thinking";
    case "tool_call":
      return "Tool";
    case "item_ignored":
      return "Ignored";
    case "change":
      return "Changed";
  }
}

/**
 * A change of items already on the map, in one line (orchestrated trace, FR-034): who, what
 * happened, to how many items, and why. Who and why are the backend's words, shown as
 * received; the screen has no name of its own for whoever made the change.
 */
export function changeMessage(change: Pick<ChangeEntry, "what" | "by" | "reason" | "count">): string {
  const items = `${formatNumber(change.count)} ${change.count === 1 ? "item" : "items"}`;
  const happened = {
    changed: `changed ${items}`,
    removed: `removed ${items}`,
    opened: "opened a wall for a portal",
  }[change.what];
  const by = change.by.trim();
  const said =
    by === "" ? `${happened.charAt(0).toUpperCase()}${happened.slice(1)}.` : `${by} ${happened}.`;
  const reason = change.reason.trim();
  return reason === "" ? said : `${said} ${reason}`;
}

/** A tool call in one line: the tool, what it was asked, and what came of it. */
export function toolCallMessage(
  call: Pick<ToolCallEntry, "tool" | "requestSummary" | "outcomeSummary">,
): string {
  const asked = call.requestSummary === "" ? call.tool : `${call.tool}(${call.requestSummary})`;
  return call.outcomeSummary === "" ? asked : `${asked} → ${call.outcomeSummary}`;
}

/** The word beside the mark of a failed tool call (FR-043). */
export function toolCallFailedWord(): string {
  return "failed";
}

/** The note the feed holds for something received that was not drawn. */
export function itemIgnoredMessage(cause: ItemIgnoredEntry["cause"]): string {
  return cause === "outside_grid"
    ? "An item placed outside the grid was received and not drawn."
    : "An event that could not be read was received and ignored.";
}

/** Why Start trace is unavailable (FR-039). */
export function startUnavailableMessage(reason: StartTraceUnavailable): string {
  switch (reason) {
    case "grid_not_confirmed":
      return "Confirm the grid before starting a trace.";
    case "no_model_selected":
      return "Choose a model first.";
    case "start_in_flight":
      return "The trace is starting.";
  }
}

/** Why the model list cannot be changed while a trace is running (FR-040). */
export function modelsLockedMessage(): string {
  return "The model cannot be changed while a trace is running.";
}

/** Why the models of a provider without a key cannot be chosen (FR-036), after its name. */
/** The mark on the model of the most recent trace (FR-037). */
export function lastUsedLabel(): string {
  return "Last used";
}

export function providerWithoutKeyReason(): string {
  return "no API key";
}

/** The label of the checkbox that shows or hides tool calls in the feed (FR-038). */
export function showToolCallsLabel(): string {
  return "Show tool calls in the thinking feed";
}

/** The label of the switch at the top of the Model step (orchestrated trace, FR-004). */
export function segmentMapLabel(): string {
  return "Segment the map";
}

/** The one line beneath the switch that says what it does. */
export function segmentMapHelp(): string {
  return "Cuts the map into overlapping tiles and traces them one at a time. Slower and costlier; for large or detailed maps.";
}

/** Why the switch is unavailable while a trace runs. */
export function segmentMapLockedReason(): string {
  return "It cannot be changed while a trace is running.";
}

/** The kind of `traceNotStartedProblem`. Not a kind of the contract: the screen's own. */
const TRACE_NOT_STARTED = "trace_not_started_no_answer";

/**
 * A start of a trace that got no answer from the backend (FR-066), in the shape of a
 * refusal, so that it is shown where refusals of a start are shown: beside the button.
 */
export function traceNotStartedProblem(): Problem {
  return {
    kind: TRACE_NOT_STARTED,
    message:
      "The trace could not be started: the backend did not answer. Check that it is running, then start again.",
  };
}

/** The kind of `traceNotCancelledProblem`. Not a kind of the contract: the screen's own. */
const TRACE_NOT_CANCELLED = "trace_not_cancelled_no_answer";

/**
 * A cancel that got no answer from the backend (FR-066), in the shape of a refusal, so that
 * it is shown where refusals of a cancel are shown: beside the button.
 */
export function traceNotCancelledProblem(): Problem {
  return {
    kind: TRACE_NOT_CANCELLED,
    message:
      "The trace could not be cancelled: the backend did not answer. The trace is still running. Check that the backend is running, then cancel again.",
  };
}

/** The title of a cancel that failed, beside the button. */
export function traceNotCancelledTitle(): string {
  return "The trace was not cancelled";
}

// The export.

/** The three counts, each with its word, as a list: "9 wall segments, 2 portals, and 3 light sources". */
function countsList(counts: TraceCounts): string {
  const parts = (["walls", "portals", "lights"] as const).map(
    (kind) => `${formatNumber(counts[kind])} ${itemCountLabel(kind, counts[kind])}`,
  );
  return formatList(parts, "and");
}

/** What the downloaded file will contain (FR-054): the three counts, each with its word. */
export function exportContentsMessage(counts: TraceCounts): string {
  return `The file will contain ${countsList(counts)}.`;
}

/** The title of the warning after a trace that was stopped, and the step's summary then (FR-055). */
export function exportIncompleteTitle(): string {
  return "Incomplete trace";
}

/** How a trace that is incomplete ended. */
export type IncompleteCause = "cancelled" | "failed" | "capped";

/**
 * Why the trace is incomplete, in one short phrase. The backend's reason is not repeated
 * here: it is in the status area.
 */
export function exportIncompleteCause(cause: IncompleteCause): string {
  switch (cause) {
    case "cancelled":
      return "The trace was cancelled.";
    case "failed":
      return "The trace failed.";
    case "capped":
      return "The trace was stopped at the budget cap.";
  }
}

/**
 * The warning after a cancelled, failed or capped trace that placed something (FR-055): why
 * the trace is incomplete, and that the file, which can be downloaded, holds only what was
 * placed.
 */
export function exportIncompleteMessage(counts: TraceCounts, cause: IncompleteCause): string {
  return `${exportIncompleteCause(cause)} The file will contain only what was placed until then: ${countsList(counts)}.`;
}

/** Nothing is on the map (FR-056). */
export function exportNothingMessage(): string {
  return "There is nothing to export yet. Once a trace has placed walls, portals or light sources on the map, the download appears here.";
}

/** A trace is running: what is on the map is not finished. */
export function exportRunningMessage(): string {
  return "A trace is running. The download appears here when the trace ends.";
}

/** The title of the notice that the download is a sample (FR-058). */
export function exportSampleTitle(): string {
  return "The download is a sample";
}

/**
 * What a simulated backend gives for download (FR-058): a fixed sample, not the geometry on
 * the map. Shown in every state of the step while the backend is simulated.
 */
export function exportSampleMessage(): string {
  return "This backend is simulated. The download is a fixed sample file: it does not contain the walls, portals and light sources on the map.";
}

/**
 * The Export step in one line (FR-003). "Downloaded" is about the result on the map, so it
 * is said only while there is one and no trace is running. So is "Download failed", which
 * is said for as long as the error of a download is shown in the step, whether or not an
 * earlier download succeeded: the line then agrees with what the open step says.
 */
export function exportSummaryMessage(state: ExportState, downloaded: boolean, downloadFailed = false): string {
  switch (state) {
    case "nothing_to_export":
      return "Nothing to export";
    case "running":
      return "After the trace";
    case "complete":
      if (downloadFailed) return "Download failed";
      return downloaded ? "Downloaded" : "Ready";
    case "incomplete":
      if (downloadFailed) return "Download failed";
      return downloaded ? "Downloaded" : exportIncompleteTitle();
  }
}

/** The title of a failed download (FR-059). */
export function downloadFailedTitle(): string {
  return "The file was not downloaded";
}

/** A download that got no usable answer from the backend (FR-059). */
export function downloadNotReceivedMessage(): string {
  return "The backend did not answer, or its answer could not be read. Check that it is running, then download again.";
}

/** The file arrived and the browser did not take it (FR-059). */
export function downloadNotSavedMessage(): string {
  return "The file arrived and could not be saved by the browser. Download again.";
}

/** A download succeeded. It can be repeated (the specification's edge cases). */
export function downloadDoneMessage(): string {
  return "The file was downloaded. You can download it again.";
}
