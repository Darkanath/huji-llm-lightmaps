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
 * keeps the selected model and the tool-call setting, starts a trace and reads its stream,
 * asks for a cancel, downloads the export, answers a confirmation, switches a layer of the
 * map and opens a step.
 * It holds no limit, default or name: the settings bring them (SC-015). It holds no sentence
 * either: what the screen says is built in `messages.ts` from the state.
 *
 * A trace (research.md R6, R11): the start is sent, and its stream is opened as soon as it
 * is answered. Each message of the stream is checked with the generated validator and put
 * in a queue as an input of the trace machine; the queue is applied once per animation
 * frame, as one change, so a burst of events is one render. The stream is closed when an
 * ending event is read, so a stream that ends after it is never "connection lost".
 *
 * The download (FR-057): the export is fetched through the client and its bytes are handed
 * to the browser under the backend's file name, through an object URL that is revoked
 * afterwards. "Downloaded" is set only when all of that succeeded.
 */

import { createClient, type Result, type WorkspaceClient } from "../contract/client";
import type {
  ConfirmedGrid,
  GridConfirmation,
  GridProposal,
  MapDetails,
  Problem,
  Settings,
  Theme,
  TraceStarted,
} from "../contract/generated/api";
import type { TraceEvent } from "../contract/generated/events";
import { validate as validateEvent } from "../contract/generated/validateEvent";
import { CONTRACT_VERSION } from "../contract/generated/version";
import { calculateGrid, parseColumns } from "../grid/grid";
import {
  readPreferences,
  writePreferences,
  type PreferenceStorage,
  type Preferences,
} from "../preferences/preferences";
import {
  idleTrace,
  isEnded,
  isRunning,
  reduceTrace,
  reduceTraceBatch,
  type TraceInput,
  type TraceModel,
  type TraceState,
} from "../trace/machine";
import {
  downloadNotReceivedMessage,
  downloadNotSavedMessage,
  gridNotConfirmedProblem,
  mapMustBeLoadedAgain,
  traceIsGone,
  mapNotSentProblem,
  problemMessage,
  traceNotCancelledProblem,
  traceNotStartedProblem,
} from "./messages";
import {
  exportState,
  initialWorkspace,
  reduceWorkspace,
  leaveConfirmationNeeded,
  resultNotDownloaded,
  type Layer,
  type MapViewState,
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

/** What the controller does to the event of a page that is about to be left. */
export interface LeaveEvent {
  preventDefault(): void;
  /** Read by older browsers in place of `preventDefault`. */
  returnValue: unknown;
}

/**
 * The part of the page the leave confirmation is registered on (FR-097): the window's
 * `beforeunload`. The confirmation shown is the browser's own; the screen has no say in
 * its words.
 */
export interface LeaveTarget {
  addEventListener(type: "beforeunload", listener: (event: LeaveEvent) => void): void;
  removeEventListener(type: "beforeunload", listener: (event: LeaveEvent) => void): void;
}

/**
 * The part of the browser's `URL` the controller shows the user's own file with, and hands
 * a downloaded one to the browser with.
 */
export interface ObjectUrls {
  createObjectURL(file: Blob): string;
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
   * Asks for `callback` to be called once, before the next repaint: the events of a trace are
   * applied then, together. Left out, the browser's animation frame.
   */
  requestFrame?: (callback: () => void) => void;
  /**
   * Saves what is at the address as a file of this name: the last step of a download. It
   * throws when the browser does not take the file. Left out, a link that is clicked.
   */
  saveFile?: (address: string, fileName: string) => void;
  /**
   * Asks for `callback` to be called once, after the work in hand: the object URL of a
   * downloaded file is revoked then. Left out, the browser's next task.
   */
  defer?: (callback: () => void) => void;
  /** Where the leave confirmation is registered. Left out, the browser's window. */
  leave?: LeaveTarget;
  /**
   * A seam for tests: called once, when the controller is made, with the function that puts
   * inputs into the trace machine as one change. Nothing of the screen uses it.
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
   * Sends the file of the map the screen holds once more, for when the backend has
   * reported that it no longer has the map (`map_not_found`). It does not ask first, even
   * with a result that is not downloaded: the backend can no longer give that result, so
   * nothing is left to lose. It sends nothing with no map, while a trace is running
   * (FR-019) or while a file is being sent. The promise ends as `loadMap`'s does.
   */
  loadMapAgain(): Promise<void>;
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
   * Selects a model of the list (FR-035). A model that is not offered, or whose provider has
   * no key, is not selected (FR-036); nor is any while a trace is running (FR-040).
   */
  selectModel(modelId: string): void;
  /** Whether tool calls are shown in the feed (FR-038). Available at any time. */
  setShowToolCalls(show: boolean): void;
  /**
   * The switch "Segment the map" (orchestrated trace, FR-004): remembered when it changes.
   * Not changed while a trace runs or its start is awaited.
   */
  setSegmentMap(segment: boolean): void;
  /**
   * Starts a trace of the map with the selected model, and opens its stream as soon as the
   * backend has answered. Nothing is sent without a confirmed grid and a selected model
   * (FR-039), while a trace is running (FR-053) or while a start is awaited. With a result
   * that is not downloaded it asks first (FR-051) and sends once `answerConfirmation(true)`
   * is called; the earlier geometry and feed are replaced when the new trace starts. A
   * refusal, or no answer, is held for the Model step to show, and the trace can be started
   * again. The promise ends when the start has been answered, or at once when nothing was
   * sent; it never rejects.
   */
  startTrace(): Promise<void>;
  /**
   * Asks the backend to cancel the running trace. The trace ends when its ending event
   * arrives, not before (FR-047). A cancel that is not accepted is held for the Model step,
   * and the trace runs on; one refused because the backend no longer has the trace ends
   * the trace here, as a lost connection (FR-066). Does nothing when no trace is running or the cancel was
   * already asked for. The promise ends when the request has been answered; it never rejects.
   */
  cancelTrace(): Promise<void>;
  /**
   * Downloads the export of the map (FR-054, FR-057): fetches it from the backend and saves
   * its bytes under the name the backend gave. Nothing is fetched while there is no geometry
   * on the map (FR-056), while a trace is running, or while a download is awaited. The
   * result counts as downloaded only when the file was received and handed to the browser;
   * a failure is held with its reason for the Export step to show, and the download can be
   * asked for again, as it can after a success (FR-059). An answer that arrives after a new
   * trace started, the grid changed or the map was replaced is dropped. The promise ends
   * when the answer has been taken or dropped, or at once when nothing was fetched; it
   * never rejects.
   */
  download(): Promise<void>;
  /**
   * Shows or hides a layer of the map: a switch of the map header (FR-008). Kept for as long
   * as the page is open, whatever map is loaded; available while a trace is running.
   */
  setLayer(layer: Layer, shown: boolean): void;
  /** Opens a step of the panel, which closes the others. An unavailable step stays closed. */
  openStep(step: Step): void;
  /** Opens or closes the Tracing step, step 4, which is open beside the accordion, not in it. */
  toggleTracing(): void;
  /**
   * What the map area shows (FR-009): fitted, or a zoom about a centre, as the zoom controls
   * and the map ask for it. Held as asked; the map holds it inside its limits when it draws.
   * It returns to fitted by itself when the map or its working size changes. Available
   * while a trace is running, and not remembered.
   */
  setView(view: MapViewState): void;
  /**
   * Opens or closes the drawer the panel is below the layout's switch width (FR-095): the
   * button of the top bar, and Escape. It also opens and closes by itself (FR-096). Kept
   * for as long as the page is open, and not remembered.
   */
  setDrawerOpen(open: boolean): void;
}

/** The attribute of the document's root element that the tokens are chosen by. */
const THEME_ATTRIBUTE = "data-theme";
/** On <html> while the theme changes: base.css runs no transition under it. */
const THEME_CHANGING_ATTRIBUTE = "data-theme-changing";

/** The events that end a trace: reading one closes the stream. */
const ENDINGS: ReadonlySet<TraceEvent["type"]> = new Set(["completed", "failed", "capped", "cancelled"]);

/**
 * One message of a trace's stream as an input of the trace machine. Anything the generated
 * validator does not take is "invalid event", which includes an event of a type this
 * version does not know; with its position when that much can be read, so that the events
 * after it are not mistaken for a gap.
 */
export function traceInputOf(data: string): TraceInput {
  let value: unknown;
  try {
    value = JSON.parse(data);
  } catch {
    return { kind: "invalid_event", seq: null };
  }
  if (validateEvent(value)) return { kind: "event", event: value };
  const seq: unknown = typeof value === "object" && value !== null ? (value as { seq?: unknown }).seq : undefined;
  return { kind: "invalid_event", seq: typeof seq === "number" && Number.isInteger(seq) ? seq : null };
}

/** The browser's animation frame; without one, as soon as the current work is done. */
function nextFrame(callback: () => void): void {
  if (typeof globalThis.requestAnimationFrame === "function") {
    globalThis.requestAnimationFrame(() => callback());
  } else {
    setTimeout(callback);
  }
}

/**
 * Saves what is at the address as a file of this name, the way a page can: a link with the
 * `download` attribute, put in the page, clicked and removed again. The browser then saves
 * the file where the user's settings say, or asks.
 */
export function saveWithLink(address: string, fileName: string, page: Document = globalThis.document): void {
  const link = page.createElement("a");
  link.href = address;
  link.download = fileName;
  link.hidden = true;
  page.body.append(link);
  try {
    link.click();
  } finally {
    link.remove();
  }
}

/** The browser's next task. */
function nextTask(callback: () => void): void {
  setTimeout(callback);
}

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
  /**
   * Remembers one of the three things (FR-089). It never fails: where the storage cannot be
   * written, the choice holds for this visit only.
   */
  const remember = (change: Partial<Preferences>): void => writePreferences(change, dependencies.storage);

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

  /** Whether the leave confirmation is registered now. */
  let askingOnLeave = false;
  /** Asks the browser to confirm leaving, in both of the ways browsers read. */
  const onLeave = (event: LeaveEvent): void => {
    event.preventDefault();
    event.returnValue = "";
  };

  /**
   * The leave confirmation follows the state (FR-097): registered while a trace runs or a
   * result is not downloaded, and removed otherwise. A page with the listener registered is
   * treated differently by browsers even when it would not ask, so it is not left there.
   */
  function applyLeaveConfirmation(): void {
    const needed = leaveConfirmationNeeded(state.workspace, state.trace);
    if (needed === askingOnLeave) return;
    askingOnLeave = needed;
    // Outside a browser there is no page to leave, and so nothing to register.
    const target: LeaveTarget | undefined = dependencies.leave ?? globalThis.window;
    if (target === undefined) return;
    if (needed) target.addEventListener("beforeunload", onLeave);
    else target.removeEventListener("beforeunload", onLeave);
  }

  /** The one place the snapshot is replaced: effects first, then the subscribers. */
  function replace(next: ControllerState): void {
    state = next;
    applyTheme();
    applyLeaveConfirmation();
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
   * not be fetched": the user types the columns instead (FR-066). One refusal is told
   * apart, that the backend no longer has the map: its recovery is the map, not the field.
   * The actions name the map,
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
      const loadMapAgain = result.outcome === "problem" && mapMustBeLoadedAgain(result.problem);
      dispatch({ type: "proposal_failed", mapId, loadMapAgain });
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

  // -------------------------------------------------------------------------------------
  // The trace
  // -------------------------------------------------------------------------------------

  const requestFrame = dependencies.requestFrame ?? nextFrame;

  /** The open stream of the running trace, or null. Its handlers speak only while it is this one. */
  let stream: { close(): void } | null = null;
  /** Inputs of the trace machine that wait for the next frame, in the order received. */
  let queue: TraceInput[] = [];
  let frameAsked = false;

  function closeStream(): void {
    const open = stream;
    stream = null;
    open?.close();
  }

  /**
   * Puts inputs into the trace machine and tells the workspace what follows from them, as
   * one change. A trace that ended has its stream closed and, on completion, the Export
   * step opened by the reducer (FR-046).
   */
  function applyTrace(inputs: readonly TraceInput[], also: readonly WorkspaceAction[] = []): void {
    const before = state.trace;
    const trace = reduceTraceBatch(before, inputs);
    const ended = isRunning(before) && isEnded(trace);
    const actions: WorkspaceAction[] = ended ? [{ type: "trace_ended", status: trace.status }, ...also] : [...also];
    const workspace = reduceAll(actions, trace);
    if (trace !== before || workspace !== state.workspace) replace({ workspace, trace });
    if (ended) closeStream();
  }

  /** Everything received since the last frame, applied together (research.md R11). */
  function applyQueue(also: readonly WorkspaceAction[] = []): void {
    const inputs = queue;
    queue = [];
    if (inputs.length > 0 || also.length > 0) applyTrace(inputs, also);
  }

  function enqueue(input: TraceInput): void {
    queue.push(input);
    if (frameAsked) return;
    frameAsked = true;
    requestFrame(() => {
      frameAsked = false;
      applyQueue();
    });
  }

  /** Opens the stream of the trace that has just started. It is never opened again (CR-010). */
  function openStream(traceId: string): void {
    const mine: { close(): void } = { close: () => {} };
    stream = mine;
    const opened = client().openEventStream(traceId, {
      onData(data) {
        if (stream !== mine) return;
        const input = traceInputOf(data);
        // Closed as it is read, so that the stream ending after it is not "connection lost".
        if (input.kind === "event" && ENDINGS.has(input.event.type)) closeStream();
        enqueue(input);
      },
      onRefused(problem) {
        if (stream !== mine) return;
        closeStream();
        // The backend's reason goes beside the button, and the trace ends as failed.
        queue.push({ kind: "stream_lost" });
        applyQueue([{ type: "trace_start_refused", problem }]);
      },
      onLost() {
        if (stream !== mine) return;
        closeStream();
        enqueue({ kind: "stream_lost" });
      },
    });
    mine.close = () => opened.close();
  }

  /** Whether the answer is a started trace, as far as the controller relies on it. */
  function isTraceStarted(body: unknown): body is TraceStarted {
    return typeof body === "object" && body !== null && typeof (body as Partial<TraceStarted>).trace_id === "string";
  }

  /** What a start needs, or null while Start trace is unavailable (FR-039, FR-053). */
  function startable(): { mapId: string; model: TraceModel; grid: ConfirmedGrid; segment: boolean } | null {
    const { map, grid, selectedModelId, settings, traceStart } = state.workspace;
    if (settings.status !== "loaded" || map === null || grid === null || selectedModelId === null) return null;
    if (isRunning(state.trace) || traceStart.status === "starting") return null;
    const offered = settings.settings.providers
      .flatMap((provider) => provider.models)
      .find((model) => model.id === selectedModelId);
    // The name the status area shows until the backend reports the model itself.
    return {
      mapId: map.details.map_id,
      model: { id: selectedModelId, name: offered?.name ?? selectedModelId },
      grid,
      segment: settings.settings.offers_segmentation === true && state.workspace.segmentMap,
    };
  }

  /** Counts the starts sent, so that only the answer to the latest one is taken. */
  let latestStart = 0;

  /**
   * Sends the start and takes the answer, unless it has been abandoned meanwhile: the
   * reducer ends "starting" on a new map and on every change of the grid.
   */
  async function sendStart(start: {
    mapId: string;
    model: TraceModel;
    grid: ConfirmedGrid;
    segment: boolean;
  }): Promise<void> {
    const sent = ++latestStart;
    dispatch({ type: "trace_start_requested" });
    let result: Result<TraceStarted>;
    try {
      result = await client().startTrace({
        map_id: start.mapId,
        model_id: start.model.id,
        // The user's choice, and off with a backend that does not offer it (FR-005, FR-006).
        segment: start.segment,
        // Always: this screen applies changes to items already placed (contract CR-014).
        changeable_geometry: true,
      });
    } catch {
      // The client never rejects; one that does has given no answer.
      result = { outcome: "network_failure" };
    }
    if (sent !== latestStart || state.workspace.traceStart.status !== "starting") return;

    const refuse = (problem: Problem): void => dispatch({ type: "trace_start_refused", problem });
    if (result.outcome === "problem") return refuse(result.problem);
    // Held as a refusal whose problem says so, and shown where refusals are (FR-066).
    if (result.outcome !== "ok" || !isTraceStarted(result.body)) return refuse(traceNotStartedProblem());

    // The new trace replaces the geometry and the feed of the one before (FR-051), in the
    // same change as the start is over.
    closeStream();
    queue = [];
    const trace = reduceTrace(state.trace, {
      kind: "started",
      traceId: result.body.trace_id,
      model: start.model,
      columns: start.grid.columns,
      rows: start.grid.rows,
    });
    replace({
      workspace: reduceAll([{ type: "trace_started" }, { type: "model_used", modelId: start.model.id }], trace),
      trace,
    });
    // The model of the most recent trace, written when the trace starts (FR-089).
    remember({ lastModelId: start.model.id });
    openStream(result.body.trace_id);
  }

  // -------------------------------------------------------------------------------------
  // The download
  // -------------------------------------------------------------------------------------

  const saveFile = dependencies.saveFile ?? saveWithLink;
  const defer = dependencies.defer ?? nextTask;

  /** Counts the downloads asked for, so that only the answer to the latest one is taken. */
  let latestDownload = 0;

  /** The map whose export can be fetched, or null while there is no download to offer. */
  function downloadable(): string | null {
    const { map, download } = state.workspace;
    const result = exportState(state.trace);
    if (map === null || (result !== "complete" && result !== "incomplete")) return null;
    return download.status === "in_progress" ? null : map.details.map_id;
  }

  /**
   * Hands the bytes to the browser as a file of this name. The object URL is revoked once
   * the browser has had its turn, whether or not the file was taken.
   */
  function save(file: Blob, fileName: string): void {
    const address = objectUrls().createObjectURL(file);
    try {
      saveFile(address, fileName);
    } finally {
      defer(() => objectUrls().revokeObjectURL(address));
    }
  }

  /**
   * Fetches the export and saves it, unless the download has been abandoned meanwhile: the
   * reducer ends "in progress" on a new trace, a change of the grid and a new map, and the
   * count tells this download from one asked for after it.
   */
  async function sendDownload(mapId: string): Promise<void> {
    const sent = ++latestDownload;
    dispatch({ type: "download_started" });
    let result: Awaited<ReturnType<WorkspaceClient["exportMap"]>>;
    try {
      result = await client().exportMap(mapId);
    } catch {
      // The client never rejects; one that does has given no answer.
      result = { outcome: "network_failure" };
    }
    if (sent !== latestDownload || state.workspace.download.status !== "in_progress") return;

    const fail = (reason: string, loadMapAgain = false): void =>
      dispatch({ type: "download_failed", reason, loadMapAgain });
    // Without the map the same download cannot succeed: the step offers the map again.
    if (result.outcome === "problem") {
      return fail(problemMessage(result.problem), mapMustBeLoadedAgain(result.problem));
    }
    if (result.outcome !== "ok") return fail(downloadNotReceivedMessage());
    try {
      save(result.body.file, result.body.fileName);
    } catch {
      return fail(downloadNotSavedMessage());
    }
    // Only now (FR-052): the confirmations for replacing the map, changing the grid and
    // starting again all ask until this has happened.
    dispatch({ type: "download_succeeded" });
  }

  /**
   * Sends the cancel. Accepted, it changes nothing here: the trace ends with its ending
   * event, or with its stream (FR-047). Not accepted, it is said beside the button and can
   * be asked for again (FR-066), unless the trace has ended or been replaced meanwhile.
   */
  async function sendCancel(traceId: string): Promise<void> {
    let result: Awaited<ReturnType<WorkspaceClient["cancelTrace"]>>;
    try {
      result = await client().cancelTrace(traceId);
    } catch {
      // The client never rejects; one that does has given no answer.
      result = { outcome: "network_failure" };
    }
    if (result.outcome === "ok") return;
    const { trace } = state;
    if (!isRunning(trace) || trace.traceId !== traceId || !trace.cancelRequested) return;

    const problem = result.outcome === "problem" ? result.problem : traceNotCancelledProblem();
    const refused: WorkspaceAction = { type: "trace_cancel_refused", problem };
    if (traceIsGone(problem)) {
      // The backend has no such trace, so nothing more will come of it: it is over here
      // too, as a lost connection, with everything received kept. Nothing stays locked.
      closeStream();
      queue.push({ kind: "stream_lost" });
      applyQueue([refused]);
      return;
    }
    applyTrace([{ kind: "cancel_failed" }], [refused]);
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
      if (theme === state.workspace.theme) return;
      dispatch({ type: "theme_changed", theme });
      remember({ theme });
    },

    loadMap(file) {
      if (!mapCanBeSent()) return Promise.resolve();
      if (resultNotDownloaded(state.workspace, state.trace)) {
        dispatch({ type: "confirmation_requested", pending: { action: "replace_map", file } });
        return Promise.resolve();
      }
      return sendMap(file);
    },

    loadMapAgain() {
      const { map } = state.workspace;
      if (map === null || !mapCanBeSent()) return Promise.resolve();
      return sendMap(map.file);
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
        case "start_trace": {
          const start = startable();
          return start === null ? Promise.resolve() : sendStart(start);
        }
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

    selectModel(modelId) {
      dispatch({ type: "model_selected", modelId });
    },

    setShowToolCalls(show) {
      if (show === state.workspace.showToolCalls) return;
      dispatch({ type: "show_tool_calls_changed", show });
      remember({ showToolCalls: show });
    },

    setSegmentMap(segment) {
      if (segment === state.workspace.segmentMap) return;
      if (isRunning(state.trace) || state.workspace.traceStart.status === "starting") return;
      dispatch({ type: "segment_map_changed", segment });
      remember({ segmentMap: segment });
    },

    startTrace() {
      const start = startable();
      if (start === null) return Promise.resolve();
      if (resultNotDownloaded(state.workspace, state.trace)) {
        dispatch({ type: "confirmation_requested", pending: { action: "start_trace" } });
        return Promise.resolve();
      }
      return sendStart(start);
    },

    cancelTrace() {
      const { trace } = state;
      if (!isRunning(trace) || trace.cancelRequested) return Promise.resolve();
      applyTrace([{ kind: "cancel_requested" }], [{ type: "trace_cancel_requested" }]);
      return sendCancel(trace.traceId);
    },

    download() {
      const mapId = downloadable();
      return mapId === null ? Promise.resolve() : sendDownload(mapId);
    },

    setLayer(layer, shown) {
      dispatch({ type: "layer_switched", layer, shown });
    },

    openStep(step) {
      dispatch({ type: "step_opened", step });
    },

    toggleTracing() {
      dispatch({ type: "tracing_toggled" });
    },

    setView(view) {
      dispatch(
        view.mode === "fit"
          ? { type: "view_fitted" }
          : { type: "view_changed", zoomPercent: view.zoomPercent, centre: view.centre },
      );
    },

    setDrawerOpen(open) {
      dispatch({ type: open ? "drawer_opened" : "drawer_closed" });
    },
  };
}
