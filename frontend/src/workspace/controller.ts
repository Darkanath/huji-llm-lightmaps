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
 * So far it loads the settings and keeps the theme. It holds no limit, default or name: the
 * settings bring them (SC-015).
 */

import { createClient, type Result, type WorkspaceClient } from "../contract/client";
import type { Settings, Theme } from "../contract/generated/api";
import { CONTRACT_VERSION } from "../contract/generated/version";
import { readPreferences, type PreferenceStorage } from "../preferences/preferences";
import { idleTrace, type TraceState } from "../trace/machine";
import {
  initialWorkspace,
  reduceWorkspace,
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
  readonly documentElement: { setAttribute(name: string, value: string): void };
}

/** What the controller reaches the outside with. Left out, each is the browser's own. */
export interface ControllerDependencies {
  client?: WorkspaceClient;
  /** Where the preferences are kept; null for "there is no storage". */
  storage?: PreferenceStorage | null;
  document?: ThemedDocument;
  /** The contract version the screen was built for. Left out, the generated one. */
  contractVersion?: string;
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
}

/** The attribute of the document's root element that the tokens are chosen by. */
const THEME_ATTRIBUTE = "data-theme";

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

  let state: ControllerState = { workspace: initialWorkspace(remembered()), trace: idleTrace };
  const listeners = new Set<{ readonly listener: () => void }>();

  /** The theme last set on the document by this controller; null when it has set none. */
  let appliedTheme: Theme | null = null;

  /**
   * The document follows the state's theme whenever it is known. Until then the attribute
   * stays as the page was served, so the page is readable from the first paint.
   */
  function applyTheme(): void {
    const { theme } = state.workspace;
    if (theme === null || theme === appliedTheme) return;
    appliedTheme = theme;
    page().documentElement.setAttribute(THEME_ATTRIBUTE, theme);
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
  };
}
