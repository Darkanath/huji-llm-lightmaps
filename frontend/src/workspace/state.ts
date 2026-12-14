/**
 * The workspace state (specs/002-ui-workspace/data-model.md, section 3 "Workspace state"):
 * one reducer over exactly the fields listed there, and the four values derived from them.
 *
 * Pure. It imports types, and from the trace machine three selectors; it touches nothing of
 * the browser. It holds no limit, default or name: those arrive in the settings and in the
 * actions (SC-015).
 *
 * The trace state is not a field of the workspace state and is never stored here: the data
 * model lists it beside the workspace state, not in it. The reducer and the derived
 * functions that need it take it as an argument, as it is at the time of the call.
 *
 * The reducer does not send anything, revoke an object URL or reset the trace: the
 * controller does, and tells the reducer what happened. The controller also decides which
 * answer to a confirmation of the grid is still wanted, and refuses every change of the grid
 * while a trace is running (FR-034).
 *
 * Four things are held beyond the data model's first list, because a step has to show them
 * (FR-065, FR-066): a proposal that could not be fetched, which is not "none"; where the
 * confirmation of the grid stands (`gridConfirmation`); where the start of a trace stands
 * (`traceStart`); and a cancel that failed (`traceCancel`).
 */

import type {
  ConfirmedGrid,
  GridProposal,
  MapDetails,
  Problem,
  Settings,
  Theme,
} from "../contract/generated/api";
import type { Preferences } from "../preferences/preferences";
import { isRunning, itemCount, type EndedStatus, type TraceState } from "../trace/machine";

// ---------------------------------------------------------------------------------------
// The fields
// ---------------------------------------------------------------------------------------

export type SettingsState =
  | { readonly status: "not_loaded" }
  | { readonly status: "loading" }
  | { readonly status: "loaded"; readonly settings: Settings }
  | { readonly status: "failed" }
  /** The two versions are kept so that the message can name both. */
  | { readonly status: "unsupported_version"; readonly supported: string; readonly reported: string };

export interface LoadedMap {
  /** The user's own file, never changed (FR-028). */
  readonly file: File;
  /** Made, and revoked when the map is replaced, by the controller. */
  readonly objectUrl: string;
  readonly details: MapDetails;
}

export type UploadState =
  | { readonly status: "idle" }
  | { readonly status: "sending"; readonly fileName: string }
  /** The problem carries the kind and the limit, and the text for a kind not known here. */
  | { readonly status: "rejected"; readonly fileName: string; readonly problem: Problem };

export type ProposalState =
  | { readonly status: "none" }
  | { readonly status: "waiting" }
  | { readonly status: "available"; readonly source: "detected" | "estimated"; readonly columns: number }
  | { readonly status: "not_available"; readonly reason: string }
  /**
   * The request got no usable answer. The field stays usable (FR-066). `loadMapAgain` is set
   * when the answer was that the backend no longer has the map: the recovery is the map.
   */
  | { readonly status: "failed"; readonly loadMapAgain?: true };

/**
 * Where the confirmation of the grid stands: not asked for, awaited (FR-065), or refused,
 * with the backend's Problem or one of the screen's own for "no answer" (FR-066). Once the
 * grid is confirmed it is idle again: the grid itself says so.
 */
export type GridConfirmationState =
  | { readonly status: "idle" }
  | { readonly status: "confirming" }
  | { readonly status: "refused"; readonly problem: Problem };

/**
 * Where the start of a trace stands: not asked for, awaited (FR-065), or refused, with the
 * backend's Problem or one of the screen's own for "no answer" (FR-066). A refusal of the
 * trace's stream is held here too: the Model step shows both beside the button. Once the
 * trace has started it is idle again: the trace itself says so.
 */
export type TraceStartState =
  | { readonly status: "idle" }
  | { readonly status: "starting" }
  | { readonly status: "refused"; readonly problem: Problem };

/**
 * A cancel that failed: nothing, or the backend's Problem or one of the screen's own for
 * "no answer" (FR-066). That a cancel is awaited is not here: it is the trace's
 * `cancelRequested`. Forgotten when the cancel is asked for again, when the trace ends or
 * another starts, on a new map and on a change of the grid.
 */
export type TraceCancelState =
  | { readonly status: "idle" }
  | { readonly status: "refused"; readonly problem: Problem };

/**
 * The steps of the panel of which one is open at a time, by the number each shows: Map image,
 * Grid, Model and Export. Step 4 is Tracing, which is open or closed beside them
 * (`tracingOpen`) and is not one of these.
 */
export type Step = 1 | 2 | 3 | 5;

export interface Layers {
  readonly grid: boolean;
  readonly geometry: boolean;
}

export type Layer = keyof Layers;

/**
 * What the map area shows. "fit" is the zoom and centre at which the whole working image
 * fills the area; they depend on the size of the area, which only the map component knows.
 * Otherwise the zoom, where 100 is one image pixel on one screen pixel, and the point of
 * the image, in its pixels, at the centre of the area.
 */
export type MapViewState =
  | { readonly mode: "fit" }
  | {
      readonly mode: "manual";
      readonly zoomPercent: number;
      readonly centre: { readonly x: number; readonly y: number };
    };

export type DownloadState =
  | { readonly status: "idle" }
  | { readonly status: "in_progress" }
  /** `loadMapAgain` is set when the backend no longer has the map: the retry is another map. */
  | { readonly status: "failed"; readonly reason: string; readonly loadMapAgain?: true };

/** An action that waits for the user's answer, with what is needed to carry it out. */
export type PendingConfirmation =
  | { readonly action: "replace_map"; readonly file: File }
  /** With the text the columns field is to show once the grid is unconfirmed. */
  | { readonly action: "change_grid"; readonly columnsInput: string }
  | { readonly action: "start_trace" };

export interface WorkspaceState {
  readonly settings: SettingsState;
  readonly map: LoadedMap | null;
  readonly upload: UploadState;
  readonly proposal: ProposalState;
  readonly columnsInput: string;
  readonly cropConsent: boolean;
  readonly grid: ConfirmedGrid | null;
  readonly gridConfirmation: GridConfirmationState;
  readonly traceStart: TraceStartState;
  readonly traceCancel: TraceCancelState;
  readonly selectedModelId: string | null;
  /**
   * The model of the most recent trace, which the list marks as last used (FR-037): the
   * remembered one when the settings arrive, if it can still be selected, and then the
   * model of each trace started here. Null when there is none to mark.
   */
  readonly lastUsedModelId: string | null;
  /** Null only until the settings are loaded, when nothing is remembered. */
  readonly showToolCalls: boolean | null;
  /**
   * The switch "Segment the map": the remembered choice, and off when there is none
   * (orchestrated trace, FR-004). Kept also when the backend does not offer segmentation;
   * a start then says unsegmented all the same (FR-005).
   */
  readonly segmentMap: boolean;
  /** Null only until the settings are loaded, when nothing is remembered. */
  readonly theme: Theme | null;
  readonly openStep: Step;
  /**
   * Whether the Tracing step, step 4, shows its body. It is not part of the accordion: one of
   * steps 1, 2, 3 and 5 is open at a time, and this one is open or closed beside them, so that the
   * feed can be watched while the Model step shows Cancel trace.
   */
  readonly tracingOpen: boolean;
  readonly drawerOpen: boolean;
  readonly layers: Layers;
  readonly view: MapViewState;
  readonly downloaded: boolean;
  readonly download: DownloadState;
  readonly pendingConfirmation: PendingConfirmation | null;
}

// ---------------------------------------------------------------------------------------
// What can happen
// ---------------------------------------------------------------------------------------

export type WorkspaceAction =
  // Settings.
  | { readonly type: "settings_requested" }
  | { readonly type: "settings_loaded"; readonly settings: Settings; readonly preferences: Preferences }
  | { readonly type: "settings_failed" }
  | { readonly type: "settings_unsupported"; readonly supported: string; readonly reported: string }
  // The map.
  | { readonly type: "upload_started"; readonly fileName: string }
  | { readonly type: "upload_rejected"; readonly fileName: string; readonly problem: Problem }
  /** The backend accepted the file. The trace has been reset by then. */
  | {
      readonly type: "map_loaded";
      readonly file: File;
      readonly objectUrl: string;
      readonly details: MapDetails;
    }
  // The grid. A proposal names its map, so that a late answer for a replaced map is dropped.
  | { readonly type: "proposal_requested"; readonly mapId: string }
  | { readonly type: "proposal_received"; readonly mapId: string; readonly proposal: GridProposal }
  | { readonly type: "proposal_failed"; readonly mapId: string; readonly loadMapAgain?: boolean }
  /** The user typed in the columns field, or chose a suggestion. */
  | { readonly type: "columns_typed"; readonly text: string }
  | { readonly type: "crop_consent_changed"; readonly consent: boolean }
  /** "Confirm a grid" was sent. */
  | { readonly type: "grid_confirmation_started" }
  /** The backend refused the grid, or gave no answer: the problem says which. */
  | { readonly type: "grid_confirmation_refused"; readonly problem: Problem }
  /** The backend's answer to "confirm a grid". */
  | { readonly type: "grid_confirmed"; readonly grid: ConfirmedGrid }
  /** A confirmed grid was changed (FR-033). The trace has been reset by then. */
  | { readonly type: "grid_unconfirmed" }
  // The model step.
  | { readonly type: "model_selected"; readonly modelId: string }
  | { readonly type: "show_tool_calls_changed"; readonly show: boolean }
  | { readonly type: "segment_map_changed"; readonly segment: boolean }
  // The trace, as far as it changes fields of the workspace.
  /** "Start a trace" was sent. */
  | { readonly type: "trace_start_requested" }
  /** The backend refused the start or the stream, or gave no answer: the problem says which. */
  | { readonly type: "trace_start_refused"; readonly problem: Problem }
  /** The backend's answer to "start a trace". The trace machine has been started by then. */
  | { readonly type: "trace_started" }
  /** A trace was started with this model: it is the one last used from now on. */
  | { readonly type: "model_used"; readonly modelId: string }
  | { readonly type: "trace_ended"; readonly status: EndedStatus }
  /** "Cancel a trace" was sent. */
  | { readonly type: "trace_cancel_requested" }
  /** The backend refused the cancel, or gave no answer: the problem says which. */
  | { readonly type: "trace_cancel_refused"; readonly problem: Problem }
  // The export.
  | { readonly type: "download_started" }
  | { readonly type: "download_succeeded" }
  /** `loadMapAgain`: the backend no longer has the map, so the same download cannot succeed. */
  | { readonly type: "download_failed"; readonly reason: string; readonly loadMapAgain?: boolean }
  // Confirmations.
  | { readonly type: "confirmation_requested"; readonly pending: PendingConfirmation }
  /** Either answer. The controller reads what was pending before it dispatches this. */
  | { readonly type: "confirmation_answered" }
  // The rest of the screen.
  | { readonly type: "theme_changed"; readonly theme: Theme }
  | { readonly type: "step_opened"; readonly step: Step }
  | { readonly type: "tracing_toggled" }
  | { readonly type: "drawer_opened" }
  | { readonly type: "drawer_closed" }
  | { readonly type: "layer_switched"; readonly layer: Layer; readonly shown: boolean }
  | {
      readonly type: "view_changed";
      readonly zoomPercent: number;
      readonly centre: { readonly x: number; readonly y: number };
    }
  | { readonly type: "view_fitted" };

// ---------------------------------------------------------------------------------------
// The reducer
// ---------------------------------------------------------------------------------------

const idleUpload: UploadState = { status: "idle" };
const noProposal: ProposalState = { status: "none" };
const failedProposal: ProposalState = { status: "failed" };
const failedProposalMapGone: ProposalState = { status: "failed", loadMapAgain: true };
const notConfirming: GridConfirmationState = { status: "idle" };
const notStarting: TraceStartState = { status: "idle" };
const notCancelling: TraceCancelState = { status: "idle" };
const idleDownload: DownloadState = { status: "idle" };
const fitView: MapViewState = { mode: "fit" };

/**
 * The state the screen starts in. The theme and the tool-call display are the remembered
 * ones when there are any, so that a returning user sees their theme before the settings
 * arrive; the remembered model waits for the settings, which say whether it is still offered.
 */
export function initialWorkspace(remembered?: Preferences): WorkspaceState {
  return {
    settings: { status: "not_loaded" },
    map: null,
    upload: idleUpload,
    proposal: noProposal,
    columnsInput: "",
    cropConsent: false,
    grid: null,
    gridConfirmation: notConfirming,
    traceStart: notStarting,
    traceCancel: notCancelling,
    selectedModelId: null,
    lastUsedModelId: null,
    showToolCalls: remembered?.showToolCalls ?? null,
    segmentMap: remembered?.segmentMap ?? false,
    theme: remembered?.theme ?? null,
    openStep: 1,
    tracingOpen: true,
    drawerOpen: false,
    layers: { grid: true, geometry: true },
    view: fitView,
    downloaded: false,
    download: idleDownload,
    pendingConfirmation: null,
  };
}

/** A model that is offered and whose provider has a key (FR-036, FR-037). */
function isSelectable(settings: Settings, modelId: string): boolean {
  return settings.providers.some(
    (provider) => provider.key_present && provider.models.some((model) => model.id === modelId),
  );
}

/** The size of the image the map area shows: the working size once a grid is confirmed. */
function shownSize(state: WorkspaceState): { width: number; height: number } | null {
  if (state.grid !== null) {
    return { width: state.grid.working_width_px, height: state.grid.working_height_px };
  }
  if (state.map !== null) {
    return { width: state.map.details.width_px, height: state.map.details.height_px };
  }
  return null;
}

function isCurrentMap(state: WorkspaceState, mapId: string): boolean {
  return state.map !== null && state.map.details.map_id === mapId;
}

/**
 * The text of the columns field replaced, and with it the consent given for the old text
 * and whatever was said or awaited about confirming it.
 */
function withColumns(state: WorkspaceState, text: string): WorkspaceState {
  return text === state.columnsInput
    ? state
    : { ...state, columnsInput: text, cropConsent: false, gridConfirmation: notConfirming };
}

function apply(state: WorkspaceState, action: WorkspaceAction, trace: TraceState): WorkspaceState {
  // Available whatever the settings are: they concern the top bar only.
  switch (action.type) {
    case "settings_requested":
      return state.settings.status === "not_loaded" || state.settings.status === "failed"
        ? { ...state, settings: { status: "loading" } }
        : state;
    case "settings_failed":
      return state.settings.status === "loaded" ? state : { ...state, settings: { status: "failed" } };
    case "settings_unsupported":
      return state.settings.status === "loaded"
        ? state
        : {
            ...state,
            settings: {
              status: "unsupported_version",
              supported: action.supported,
              reported: action.reported,
            },
          };
    case "settings_loaded": {
      if (state.settings.status === "loaded") return state;
      const { settings, preferences } = action;
      const { lastModelId } = preferences;
      // Selected and marked together, or neither (FR-037).
      const lastUsed = lastModelId !== null && isSelectable(settings, lastModelId) ? lastModelId : null;
      return {
        ...state,
        settings: { status: "loaded", settings },
        theme: state.theme ?? preferences.theme ?? settings.default_theme,
        showToolCalls:
          state.showToolCalls ?? preferences.showToolCalls ?? settings.default_show_tool_calls,
        selectedModelId: lastUsed,
        lastUsedModelId: lastUsed,
      };
    }
    case "theme_changed":
      return action.theme === state.theme ? state : { ...state, theme: action.theme };
    case "drawer_opened":
      return state.drawerOpen ? state : { ...state, drawerOpen: true };
    case "drawer_closed":
      return state.drawerOpen ? { ...state, drawerOpen: false } : state;
    default:
      break;
  }

  // Nothing else is available until the settings are loaded.
  if (state.settings.status !== "loaded") return state;
  const { settings } = state.settings;

  switch (action.type) {
    case "upload_started":
      return { ...state, upload: { status: "sending", fileName: action.fileName } };
    case "upload_rejected":
      // Nothing else changes (FR-015).
      return {
        ...state,
        upload: { status: "rejected", fileName: action.fileName, problem: action.problem },
      };
    case "map_loaded":
      // Everything said about the previous map goes with it (FR-017); step 1 closes and
      // step 2 opens, which opens the drawer (FR-016, FR-096).
      return {
        ...state,
        map: { file: action.file, objectUrl: action.objectUrl, details: action.details },
        upload: idleUpload,
        proposal: noProposal,
        columnsInput: "",
        cropConsent: false,
        grid: null,
        gridConfirmation: notConfirming,
        traceStart: notStarting,
        traceCancel: notCancelling,
        openStep: 2,
        drawerOpen: true,
        downloaded: false,
        download: idleDownload,
        pendingConfirmation: null,
      };

    case "proposal_requested":
      return isCurrentMap(state, action.mapId) ? { ...state, proposal: { status: "waiting" } } : state;
    case "proposal_failed":
      if (!isCurrentMap(state, action.mapId)) return state;
      return { ...state, proposal: action.loadMapAgain === true ? failedProposalMapGone : failedProposal };
    case "proposal_received": {
      if (!isCurrentMap(state, action.mapId)) return state;
      const { proposal } = action;
      if (!proposal.available) {
        return { ...state, proposal: { status: "not_available", reason: proposal.reason } };
      }
      const shown: WorkspaceState = {
        ...state,
        proposal: { status: "available", source: proposal.source, columns: proposal.columns },
      };
      // It fills the field only while the field holds nothing and no grid is confirmed: a
      // value the user entered always comes first (FR-031).
      return state.columnsInput.trim() === "" && state.grid === null
        ? withColumns(shown, String(proposal.columns))
        : shown;
    }
    case "columns_typed":
      return withColumns(state, action.text);
    case "crop_consent_changed":
      // What was said or awaited about confirming was about the old consent.
      return action.consent === state.cropConsent
        ? state
        : { ...state, cropConsent: action.consent, gridConfirmation: notConfirming };
    case "grid_confirmation_started":
      return state.map === null || state.grid !== null
        ? state
        : { ...state, gridConfirmation: { status: "confirming" } };
    case "grid_confirmation_refused":
      return state.gridConfirmation.status === "confirming"
        ? { ...state, gridConfirmation: { status: "refused", problem: action.problem } }
        : state;
    case "grid_confirmed":
      return {
        ...state,
        grid: action.grid,
        gridConfirmation: notConfirming,
        traceStart: notStarting,
        traceCancel: notCancelling,
        downloaded: false,
        download: idleDownload,
      };
    case "grid_unconfirmed":
      return state.grid === null
        ? state
        : {
            ...state,
            grid: null,
            traceStart: notStarting,
            traceCancel: notCancelling,
            downloaded: false,
            download: idleDownload,
          };

    case "model_selected":
      // Locked while a trace runs (FR-040).
      if (isRunning(trace) || action.modelId === state.selectedModelId) return state;
      // A refusal was of the start with the model before.
      return isSelectable(settings, action.modelId)
        ? {
            ...state,
            selectedModelId: action.modelId,
            traceStart: state.traceStart.status === "refused" ? notStarting : state.traceStart,
          }
        : state;
    case "show_tool_calls_changed":
      return action.show === state.showToolCalls ? state : { ...state, showToolCalls: action.show };
    case "segment_map_changed":
      return action.segment === state.segmentMap ? state : { ...state, segmentMap: action.segment };

    case "trace_start_requested":
      return state.grid === null || state.selectedModelId === null
        ? state
        : { ...state, traceStart: { status: "starting" }, traceCancel: notCancelling };
    case "trace_start_refused":
      return { ...state, traceStart: { status: "refused", problem: action.problem } };
    case "model_used":
      return action.modelId === state.lastUsedModelId ? state : { ...state, lastUsedModelId: action.modelId };
    case "trace_started":
      // Start trace closes the drawer, so that the map and the status area are seen (FR-096).
      return {
        ...state,
        traceStart: notStarting,
        traceCancel: notCancelling,
        drawerOpen: false,
        downloaded: false,
        download: idleDownload,
        pendingConfirmation: null,
      };
    case "trace_ended":
      // "Downloaded" counts from here. On completion the panel opens the Export step
      // (FR-046). However the trace ended, the drawer opens: what can be done next (the
      // download, or Start trace again) is in the panel (FR-096).
      // A cancel that failed is over with the trace: there is nothing left to cancel.
      return action.status === "completed"
        ? { ...state, traceCancel: notCancelling, downloaded: false, openStep: 5, drawerOpen: true }
        : { ...state, traceCancel: notCancelling, downloaded: false, drawerOpen: true };

    case "trace_cancel_requested":
      return state.traceCancel === notCancelling ? state : { ...state, traceCancel: notCancelling };
    case "trace_cancel_refused":
      return { ...state, traceCancel: { status: "refused", problem: action.problem } };

    case "download_started":
      return { ...state, download: { status: "in_progress" } };
    case "download_succeeded":
      // An answer that arrives after a new trace started is not about the new result.
      return state.download.status === "in_progress"
        ? { ...state, download: idleDownload, downloaded: true }
        : state;
    case "download_failed":
      return state.download.status === "in_progress"
        ? {
            ...state,
            download:
              action.loadMapAgain === true
                ? { status: "failed", reason: action.reason, loadMapAgain: true }
                : { status: "failed", reason: action.reason },
          }
        : state;

    case "confirmation_requested":
      // The one definition, for all three (FR-052).
      return resultNotDownloaded(state, trace)
        ? { ...state, pendingConfirmation: action.pending }
        : state;
    case "confirmation_answered":
      return state.pendingConfirmation === null ? state : { ...state, pendingConfirmation: null };

    case "step_opened":
      // Steps 2 to 5 are unavailable until a map is loaded (FR-004).
      if (action.step === state.openStep || (state.map === null && action.step !== 1)) return state;
      return { ...state, openStep: action.step };
    case "tracing_toggled":
      // Unavailable until a map is loaded, like the other steps after the first (FR-004).
      return state.map === null ? state : { ...state, tracingOpen: !state.tracingOpen };
    case "layer_switched":
      return state.layers[action.layer] === action.shown
        ? state
        : { ...state, layers: { ...state.layers, [action.layer]: action.shown } };
    case "view_changed":
      return {
        ...state,
        view: {
          mode: "manual",
          zoomPercent: action.zoomPercent,
          centre: { x: action.centre.x, y: action.centre.y },
        },
      };
    case "view_fitted":
      return state.view.mode === "fit" ? state : { ...state, view: fitView };
  }
}

/**
 * The reducer. `trace` is the trace state as it is when the action happens; it is read,
 * never kept. An action that changes nothing returns the same state.
 */
export function reduceWorkspace(
  state: WorkspaceState,
  action: WorkspaceAction,
  trace: TraceState,
): WorkspaceState {
  const next = apply(state, action, trace);
  if (next === state || next.view.mode === "fit") return next;
  // The view is reset to fit when the map or the working size changes.
  const before = shownSize(state);
  const after = shownSize(next);
  const sameSize = before?.width === after?.width && before?.height === after?.height;
  return next.map === state.map && sameSize ? next : { ...next, view: fitView };
}

// ---------------------------------------------------------------------------------------
// Derived, never stored
// ---------------------------------------------------------------------------------------

/**
 * "A result that has not been downloaded" (FR-052): the trace holds at least one item, no
 * trace is running, and no download has succeeded since it ended. The three confirmations
 * and the leave confirmation all use this one function.
 */
export function resultNotDownloaded(state: WorkspaceState, trace: TraceState): boolean {
  return itemCount(trace) > 0 && !isRunning(trace) && !state.downloaded;
}

/** Whether leaving the page is to be confirmed (FR-097). */
export function leaveConfirmationNeeded(state: WorkspaceState, trace: TraceState): boolean {
  return isRunning(trace) || resultNotDownloaded(state, trace);
}

export type StartTraceUnavailable = "grid_not_confirmed" | "no_model_selected" | "start_in_flight";

export type StartTraceAvailability =
  | { readonly available: true }
  | { readonly available: false; readonly reason: StartTraceUnavailable };

/**
 * Whether Start trace is available, and otherwise why not (FR-039). Whether a start request
 * is in flight is not a field of the state: the controller, which sends it, says so.
 */
export function startTraceAvailability(
  state: WorkspaceState,
  startInFlight: boolean,
): StartTraceAvailability {
  if (state.grid === null) return { available: false, reason: "grid_not_confirmed" };
  if (state.selectedModelId === null) return { available: false, reason: "no_model_selected" };
  if (startInFlight) return { available: false, reason: "start_in_flight" };
  return { available: true };
}

export type ExportState = "nothing_to_export" | "running" | "complete" | "incomplete";

/**
 * What the Export step is about (FR-054 to FR-056): a trace is running; or nothing is on
 * the map; or what is on the map is all of a completed trace, or what an ended one left.
 */
export function exportState(trace: TraceState): ExportState {
  if (isRunning(trace)) return "running";
  if (itemCount(trace) === 0) return "nothing_to_export";
  return trace.status === "completed" ? "complete" : "incomplete";
}

/**
 * How a stopped trace ended, for the Export step's warning to name; null for a trace that
 * was not stopped. A lost connection is a failure.
 */
export function incompleteCause(trace: TraceState): "cancelled" | "failed" | "capped" | null {
  const { status } = trace;
  return status === "cancelled" || status === "failed" || status === "capped" ? status : null;
}
