/**
 * The controller (specs/002-ui-workspace/plan.md, "Frontend"): the only caller of the client
 * and the only place that dispatches to the two reducers. Components render from its state
 * and call its methods; they hold no logic of their own.
 *
 * It keeps one immutable snapshot `{ workspace, trace }`, replaced whenever either part
 * changes, and tells its subscribers once per change. `getState` and `subscribe` are the two
 * functions React's `useSyncExternalStore` asks for.
 *
 * What it reaches the outside with (the client, the preference storage, the document) can be
 * given, so that a test needs nothing of the browser; left out, each is the browser's own,
 * looked up when it is first needed.
 *
 * So far it loads the settings, keeps the theme, loads and replaces the map, asks for the
 * grid proposal, keeps the columns field and the consent to a crop, confirms the grid,
 * answers a confirmation, switches a layer of the map and opens a step. It holds no limit, default or name: the settings bring
 * them (SC-015). It holds no sentence either: what the screen says is built in
 * `messages.ts` from the state.
 */

import { createClient, type Result, type WorkspaceClient } from "../contract/client";
import type {
  ConfirmedGrid,
  GridConfirmation,
  GridProposal,
  MapDetails,
  Settings,
  Theme,
} from "../contract/generated/api";
import { CONTRACT_VERSION } from "../contract/generated/version";
import { calculateGrid, parseColumns } from "../grid/grid";
import { readPreferences, type PreferenceStorage } from "../preferences/preferences";
import {
  idleTrace,
  isRunning,
  reduceTrace,
  reduceTraceBatch,
  type TraceInput,
  type TraceState,
} from "../trace/machine";
import { gridNotConfirmedProblem, mapNotSentProblem } from "./messages";
import {
  initialWorkspace,
  reduceWorkspace,
  resultNotDownloaded,
  type Layer,
  type Step,
  type WorkspaceAction,
  type WorkspaceState,
} from "./state";

/** Everything the screen renders from. A new object whenever anything in it changes. */
export interface ControllerState {
  readonly workspace: WorkspaceState;
  readonly trace: TraceState;
}

/** The part of a document the controller uses: the element the theme is set on. */
export interface ThemedDocument {
  readonly documentElement: {
    setAttribute(name: string, value: string): void;
    removeAttribute(name: string): void;
    /** Read only to make the browser work the styles out. */
    readonly offsetWidth: number;
  };
}

/** The part of the browser's `URL` the controller shows the user's own file with. */
export interface ObjectUrls {
  createObjectURL(file: File): string;
  revokeObjectURL(address: string): void;
}

/** What the controller reaches the outside with. Left out, each is the browser's own. */
export interface ControllerDependencies {
  client?: WorkspaceClient;
  /** Where the preferences are kept; null for "there is no storage". */
  storage?: PreferenceStorage | null;
  document?: ThemedDocument;
  /** The contract version the screen was built for. Left out, the generated one. */
  contractVersion?: string;
  /** Makes and revokes the address the map's image is shown from. */
  objectUrls?: ObjectUrls;
  /**
   * A seam for tests, and for the tasks that wire the trace until they have: called once,
   * when the controller is made, with the function that puts inputs into the trace machine
   * as one change. Nothing of the screen uses it.
   */
  traceSeam?: (apply: (inputs: readonly TraceInput[]) => void) => void;
}

export interface Controller {
  getState(): ControllerState;
  /** The listener is called after each change of the state. Returns the way to stop that. */
  subscribe(listener: () => void): () => void;
  /**
   * Loads the settings. Called once when the page starts; a call when they are loading,
   * loaded or refused does nothing. The promise ends when the answer has been taken, and
   * never rejects.
   */
  start(): Promise<void>;
  /** Loads the settings again after a failure; does nothing in any other state. */
  retrySettings(): Promise<void>;
  setTheme(theme: Theme): void;
  /**
   * Loads the file as the map, or replaces the map with it, whichever way the file came
   * (FR-013). While a trace is running it sends nothing (FR-019): the screen says why, from
   * the same state. With a result that is not downloaded it asks first (FR-018) and sends
   * once `answerConfirmation(true)` is called. A file given while another is being sent is
   * ignored. The promise ends when the file has been answered, or at once when it was not
   * sent; it never rejects.
   */
  loadMap(file: File): Promise<void>;
  /**
   * The user's answer to the pending confirmation: carries the action out, or drops it.
   * Does nothing when none is pending. The promise ends when the action has.
   */
  answerConfirmation(confirmed: boolean): Promise<void>;
  /**
   * The text of the columns field, as typed or as a chosen suggestion gives it. Before a
   * grid is confirmed it only replaces the text, which abandons a confirmation that is
   * awaited. On a confirmed grid it returns the grid to unconfirmed and clears the geometry
   * and the feed (FR-033); with a result that is not downloaded it asks first, and the field
   * and the grid stay as they are until `answerConfirmation(true)` is called. While a trace
   * is running it does nothing (FR-034).
   */
  setColumns(text: string): void;
  /**
   * The user's consent to the crop the columns need (FR-026). It does nothing once the grid
   * is confirmed, and nothing while a trace is running (FR-034).
   */
  setCropConsent(consent: boolean): void;
  /**
   * Asks the backend to confirm the grid of the columns field (FR-030), and keeps its
   * answer as the grid. Nothing is sent unless the grid rule takes the columns and any crop
   * is consented to; nor while a trace is running, while an answer is awaited, or once the
   * grid is confirmed. A refusal, or no answer, is held for the Grid step to show, and the
   * grid can be confirmed again. An answer that arrives after the field or the consent
   * changed, or after the map was replaced, is dropped. The promise ends when the answer
   * has been taken or dropped, or at once when nothing was sent; it never rejects.
   */
  confirmGrid(): Promise<void>;
  /**
   * Shows or hides a layer of the map: a switch of the map header (FR-008). Kept for as long
   * as the page is open, whatever map is loaded; available while a trace is running.
   */
  setLayer(layer: Layer, shown: boolean): void;
  /** Opens a step of the panel, which closes the others. An unavailable step stays closed. */
  openStep(step: Step): void;
}

/** The attribute of the document's root element that the tokens are chosen by. */
const THEME_ATTRIBUTE = "data-theme";
/** On <html> while the theme changes: base.css runs no transition under it. */
const THEME_CHANGING_ATTRIBUTE = "data-theme-changing";

const VERSION = /^(\d+)\.(\d+)\.(\d+)$/;

function majorAndMinor(version: unknown): { major: number; minor: number } | null {
  const match = typeof version === "string" ? VERSION.exec(version) : null;
  return match === null ? null : { major: Number(match[1]), minor: Number(match[2]) };
}

/**
 * The rule of contracts/workspace/v1/README.md, "Versioning": a screen built against `1.m`
 * works with a backend reporting `1.n` where `n >= m`, and with no other version. Something
 * that is not a version is not supported either.
 */
export function isSupportedVersion(builtFor: string, reported: unknown): boolean {
  const screen = majorAndMinor(builtFor);
  const backend = majorAndMinor(reported);
  return (
    screen !== null &&
    backend !== null &&
    backend.major === screen.major &&
    backend.minor >= screen.minor
  );
}

export function createController(dependencies: ControllerDependencies = {}): Controller {
  const builtFor = dependencies.contractVersion ?? CONTRACT_VERSION;

  // Looked up at each use, so that nothing of the browser is touched before it is needed.
  let ownClient: WorkspaceClient | null = null;
  const client = (): WorkspaceClient => dependencies.client ?? (ownClient ??= createClient());
  const page = (): ThemedDocument => dependencies.document ?? globalThis.document;
  // `undefined` lets the preferences module find the browser's storage itself.
  const remembered = () => readPreferences(dependencies.storage);

  const objectUrls = (): ObjectUrls => dependencies.objectUrls ?? globalThis.URL;

  let state: ControllerState = { workspace: initialWorkspace(remembered()), trace: idleTrace };
  const listeners = new Set<{ readonly listener: () => void }>();

  /** The theme last set on the document by this controller; null when it has set none. */
  let appliedTheme: Theme | null = null;

  /**
   * The document follows the state's theme whenever it is known. Until then the attribute
   * stays as the page was served, so the page is readable from the first paint.
   *
   * The change is instant. Transitions are off while the styles of the new theme are worked
   * out, which reading a measurement forces before the mark is removed; otherwise colours
   * that have a transition would lag behind those that have none, and a frame would mix the
   * two themes.
   */
  function applyTheme(): void {
    const { theme } = state.workspace;
    if (theme === null || theme === appliedTheme) return;
    appliedTheme = theme;
    const root = page().documentElement;
    root.setAttribute(THEME_CHANGING_ATTRIBUTE, "");
    root.setAttribute(THEME_ATTRIBUTE, theme);
    void root.offsetWidth;
    root.removeAttribute(THEME_CHANGING_ATTRIBUTE);
  }

  /** The one place the snapshot is replaced: effects first, then the subscribers. */
  function replace(next: ControllerState): void {
    state = next;
    applyTheme();
    for (const { listener } of [...listeners]) listener();
  }

  function dispatch(action: WorkspaceAction): void {
    const workspace = reduceWorkspace(state.workspace, action, state.trace);
    if (workspace !== state.workspace) replace({ workspace, trace: state.trace });
  }

  /** The workspace after several actions, for a change that is to be seen as one. */
  function reduceAll(actions: readonly WorkspaceAction[], trace: TraceState): WorkspaceState {
    return actions.reduce(
      (workspace, action) => reduceWorkspace(workspace, action, trace),
      state.workspace,
    );
  }

  // -------------------------------------------------------------------------------------
  // Settings
  // -------------------------------------------------------------------------------------

  /** Counts the loads, so that only the answer to the latest one is taken. */
  let latestLoad = 0;

  function settingsAnswered(result: Result<Settings>): void {
    // Whatever the reason, the user is offered the same thing: to try again.
    if (result.outcome !== "ok") return dispatch({ type: "settings_failed" });
    const settings: unknown = result.body;
    // The client does not check bodies; an answer that is no object says nothing at all.
    if (typeof settings !== "object" || settings === null) {
      return dispatch({ type: "settings_failed" });
    }
    const reported: unknown = (settings as Partial<Settings>).contract_version;
    if (!isSupportedVersion(builtFor, reported)) {
      return dispatch({
        type: "settings_unsupported",
        supported: builtFor,
        reported: typeof reported === "string" ? reported : String(reported),
      });
    }
    // Read again: what is remembered may have been written since the page started.
    dispatch({ type: "settings_loaded", settings: result.body, preferences: remembered() });
  }

  async function loadSettings(): Promise<void> {
    const load = ++latestLoad;
    dispatch({ type: "settings_requested" });
    let result: Result<Settings>;
    try {
      result = await client().getSettings();
    } catch {
      // The client never rejects; one that does has given no answer.
      result = { outcome: "network_failure" };
    }
    if (load === latestLoad) settingsAnswered(result);
  }

  /** The load in flight, so that a caller who was refused a second one can wait for it. */
  let loading: Promise<void> | null = null;

  function loadSettingsFrom(status: "not_loaded" | "failed"): Promise<void> {
    if (state.workspace.settings.status !== status) return loading ?? Promise.resolve();
    const load = loadSettings().finally(() => {
      if (loading === load) loading = null;
    });
    loading = load;
    return load;
  }

  // -------------------------------------------------------------------------------------
  // The map
  // -------------------------------------------------------------------------------------

  /** Whether the answer is a map's details, as far as the controller relies on them. */
  function isMapDetails(body: unknown): body is MapDetails {
    return typeof body === "object" && body !== null && typeof (body as Partial<MapDetails>).map_id === "string";
  }

  /**
   * Sends the file and takes the answer. Only one file is out at a time, since `loadMap`
   * ignores a file while another is being sent and nothing else calls this; so the answer is
   * always for the latest file, and an answer for a file that was superseded cannot happen.
   */
  async function sendMap(file: File): Promise<void> {
    dispatch({ type: "upload_started", fileName: file.name });
    let result: Result<MapDetails>;
    try {
      result = await client().submitMap(file);
    } catch {
      // The client never rejects; one that does has given no answer.
      result = { outcome: "network_failure" };
    }

    if (result.outcome === "problem") {
      // Nothing else changes (FR-015).
      return dispatch({ type: "upload_rejected", fileName: file.name, problem: result.problem });
    }
    if (result.outcome !== "ok" || !isMapDetails(result.body)) {
      // The workspace state has no field for "not sent": it is held as a rejection of the
      // file whose problem says so, and is shown where rejections are (FR-066).
      return dispatch({
        type: "upload_rejected",
        fileName: file.name,
        problem: mapNotSentProblem(file.name),
      });
    }

    const previous = state.workspace.map;
    const details = result.body;
    const objectUrl = objectUrls().createObjectURL(file);
    // The trace goes with the old map (FR-017), and the proposal is awaited (FR-065), in the
    // same change as the new map arrives.
    const trace = reduceTrace(state.trace, { kind: "reset" });
    replace({
      workspace: reduceAll(
        [
          { type: "map_loaded", file, objectUrl, details },
          { type: "proposal_requested", mapId: details.map_id },
        ],
        trace,
      ),
      trace,
    });
    // After the screen has let go of it.
    if (previous !== null) objectUrls().revokeObjectURL(previous.objectUrl);
    // Not waited for: the map is loaded whatever becomes of its proposal.
    void requestProposal(details.map_id);
  }

  /** What `loadMap` and a confirmed replacement both need before anything is sent. */
  function mapCanBeSent(): boolean {
    return (
      state.workspace.settings.status === "loaded" &&
      // FR-019. The reducer does not refuse a map during a trace; this does.
      !isRunning(state.trace) &&
      state.workspace.upload.status !== "sending"
    );
  }

  // -------------------------------------------------------------------------------------
  // The grid
  // -------------------------------------------------------------------------------------

  /** Whether the answer is a proposal, as far as the reducer relies on it. */
  function isGridProposal(body: unknown): body is GridProposal {
    if (typeof body !== "object" || body === null) return false;
    const { available, source, columns, reason } = body as Record<string, unknown>;
    if (available === false) return typeof reason === "string";
    return (
      available === true &&
      (source === "detected" || source === "estimated") &&
      typeof columns === "number" &&
      Number.isInteger(columns)
    );
  }

  /**
   * Asks for the proposal of a map and takes the answer. Anything but a proposal is "could
   * not be fetched": the user types the columns instead (FR-066). The actions name the map,
   * and the reducer drops those for a map that has since been replaced.
   */
  async function requestProposal(mapId: string): Promise<void> {
    let result: Result<GridProposal>;
    try {
      result = await client().getGridProposal(mapId);
    } catch {
      // The client never rejects; one that does has given no answer.
      result = { outcome: "network_failure" };
    }
    if (result.outcome === "ok" && isGridProposal(result.body)) {
      dispatch({ type: "proposal_received", mapId, proposal: result.body });
    } else {
      dispatch({ type: "proposal_failed", mapId });
    }
  }

  /** Whether the answer is a confirmed grid, as far as the screen relies on it. */
  function isConfirmedGrid(body: unknown): body is ConfirmedGrid {
    if (typeof body !== "object" || body === null) return false;
    const grid = body as Record<string, unknown>;
    return [
      grid.columns,
      grid.rows,
      grid.cell_size_px,
      grid.crop_right_px,
      grid.crop_bottom_px,
      grid.working_width_px,
      grid.working_height_px,
    ].every((value) => typeof value === "number" && Number.isFinite(value));
  }

  /** Counts the confirmations sent, so that only the answer to the latest one is taken. */
  let latestConfirmation = 0;

  /**
   * Sends the confirmation and takes the answer, unless it has been abandoned meanwhile. The
   * reducer ends "confirming" on every change of the field or of the consent and on a new
   * map, and the count tells this confirmation from one sent after it; so an answer is taken
   * only while its own confirmation is still the one awaited.
   */
  async function sendConfirmation(mapId: string, confirmation: GridConfirmation): Promise<void> {
    const sent = ++latestConfirmation;
    dispatch({ type: "grid_confirmation_started" });
    let result: Result<ConfirmedGrid>;
    try {
      result = await client().confirmGrid(mapId, confirmation);
    } catch {
      // The client never rejects; one that does has given no answer.
      result = { outcome: "network_failure" };
    }
    if (sent !== latestConfirmation || state.workspace.gridConfirmation.status !== "confirming") return;

    if (result.outcome === "problem") {
      return dispatch({ type: "grid_confirmation_refused", problem: result.problem });
    }
    if (result.outcome !== "ok" || !isConfirmedGrid(result.body)) {
      // Held as a refusal whose problem says so, and shown where refusals are (FR-066).
      return dispatch({ type: "grid_confirmation_refused", problem: gridNotConfirmedProblem() });
    }
    // The backend's answer is the grid (CR-002), and confirming discards the trace of the
    // map there (CR-004), so here too. The grid is done: the next step opens.
    const trace = reduceTrace(state.trace, { kind: "reset" });
    replace({
      workspace: reduceAll(
        [
          { type: "grid_confirmed", grid: result.body },
          { type: "step_opened", step: 3 },
        ],
        trace,
      ),
      trace,
    });
  }

  /**
   * A confirmed grid changed (FR-033): unconfirmed, with the new text in the field, and the
   * geometry and the feed cleared, as one change.
   */
  function changeConfirmedGrid(text: string): void {
    const trace = reduceTrace(state.trace, { kind: "reset" });
    replace({
      workspace: reduceAll([{ type: "grid_unconfirmed" }, { type: "columns_typed", text }], trace),
      trace,
    });
  }

  /** Whether the grid can be changed at all: there is a map, and no trace is running (FR-034). */
  function gridCanChange(): boolean {
    return state.workspace.map !== null && !isRunning(state.trace);
  }

  dependencies.traceSeam?.((inputs) => {
    const trace = reduceTraceBatch(state.trace, inputs);
    if (trace !== state.trace) replace({ workspace: state.workspace, trace });
  });

  // A returning user sees their theme before the settings arrive.
  applyTheme();

  return {
    getState: () => state,

    subscribe(listener) {
      // Wrapped, so that the same function subscribed twice is two subscriptions.
      const entry = { listener };
      listeners.add(entry);
      return () => {
        listeners.delete(entry);
      };
    },

    start: () => loadSettingsFrom("not_loaded"),

    retrySettings: () => loadSettingsFrom("failed"),

    setTheme(theme) {
      dispatch({ type: "theme_changed", theme });
      // Remembering the choice is added here with the preferences (FR-089).
    },

    loadMap(file) {
      if (!mapCanBeSent()) return Promise.resolve();
      if (resultNotDownloaded(state.workspace, state.trace)) {
        dispatch({ type: "confirmation_requested", pending: { action: "replace_map", file } });
        return Promise.resolve();
      }
      return sendMap(file);
    },

    answerConfirmation(confirmed) {
      // Read before it is answered: the reducer forgets it then.
      const pending = state.workspace.pendingConfirmation;
      if (pending === null) return Promise.resolve();
      dispatch({ type: "confirmation_answered" });
      if (!confirmed) return Promise.resolve();
      switch (pending.action) {
        case "replace_map":
          return mapCanBeSent() ? sendMap(pending.file) : Promise.resolve();
        case "change_grid":
          // FR-034: a trace may have started since the question was asked.
          if (gridCanChange() && state.workspace.grid !== null) {
            changeConfirmedGrid(pending.columnsInput);
          }
          return Promise.resolve();
        // Raised, and carried out, by the tasks that build the trace.
        case "start_trace":
          return Promise.resolve();
      }
    },

    setColumns(text) {
      const { workspace } = state;
      if (!gridCanChange() || text === workspace.columnsInput) return;
      if (workspace.grid === null) return dispatch({ type: "columns_typed", text });
      if (resultNotDownloaded(workspace, state.trace)) {
        return dispatch({
          type: "confirmation_requested",
          pending: { action: "change_grid", columnsInput: text },
        });
      }
      changeConfirmedGrid(text);
    },

    setCropConsent(consent) {
      // A confirmed grid has its crop already: there is nothing left to consent to.
      if (!gridCanChange() || state.workspace.grid !== null) return;
      dispatch({ type: "crop_consent_changed", consent });
    },

    confirmGrid() {
      const { workspace } = state;
      const { map, settings } = workspace;
      if (!gridCanChange() || map === null || settings.status !== "loaded") return Promise.resolve();
      if (workspace.grid !== null || workspace.gridConfirmation.status === "confirming") {
        return Promise.resolve();
      }
      // The same rule the Grid step shows (CR-002), on the original image (FR-027).
      const maxColumns = settings.settings.max_columns;
      const parsed = parseColumns(workspace.columnsInput, maxColumns);
      if (parsed.kind !== "columns") return Promise.resolve();
      const grid = calculateGrid(map.details.width_px, map.details.height_px, parsed.columns, maxColumns);
      if (!grid.usable || (!grid.exact && !workspace.cropConsent)) return Promise.resolve();
      return sendConfirmation(map.details.map_id, {
        columns: grid.columns,
        crop_consent: workspace.cropConsent,
      });
    },

    setLayer(layer, shown) {
      dispatch({ type: "layer_switched", layer, shown });
    },

    openStep(step) {
      dispatch({ type: "step_opened", step });
    },
  };
}
