// The four things the screen remembers on this device and browser (FR-089), kept as one
// JSON value under one key (specs/002-ui-workspace/data-model.md section 3 "Preferences").
//
// Nothing here ever throws. Storage that is missing, full, blocked or holds something
// unreadable gives "none" (null) and the caller falls back to the configured defaults, with
// no error shown (the edge case "Remembered preferences are unavailable or unreadable").

export type Theme = "dark" | "light";

/** Each field is its remembered value, or null for "none". */
export interface Preferences {
  /** The model of the most recent trace; written when a trace starts. */
  readonly lastModelId: string | null;
  /** The tool-call checkbox. */
  readonly showToolCalls: boolean | null;
  readonly theme: Theme | null;
  /** The switch "Segment the map"; none reads as off. Written when the switch is used. */
  readonly segmentMap: boolean | null;
}

/** The two operations of the browser's storage this module uses. */
export type PreferenceStorage = Pick<Storage, "getItem" | "setItem">;

/** The one key everything is stored under. */
export const PREFERENCES_KEY = "lightmaps.preferences";

export const NO_PREFERENCES: Preferences = Object.freeze({
  lastModelId: null,
  showToolCalls: null,
  theme: null,
  segmentMap: null,
});

/**
 * The browser's storage, or null when there is none or the browser refuses to hand it over:
 * reading the property itself can throw when storage is blocked.
 */
function browserStorage(): PreferenceStorage | null {
  try {
    return window.localStorage ?? null;
  } catch {
    return null;
  }
}

/** One stored field at a time: a value of the wrong type is "none" for that field only. */
function fromStored(stored: unknown): Preferences {
  if (typeof stored !== "object" || stored === null || Array.isArray(stored)) {
    return NO_PREFERENCES;
  }
  const { lastModelId, showToolCalls, theme, segmentMap } = stored as Record<string, unknown>;
  return {
    lastModelId: typeof lastModelId === "string" && lastModelId !== "" ? lastModelId : null,
    showToolCalls: typeof showToolCalls === "boolean" ? showToolCalls : null,
    theme: theme === "dark" || theme === "light" ? theme : null,
    segmentMap: typeof segmentMap === "boolean" ? segmentMap : null,
  };
}

/**
 * What is remembered. Pass a storage to use it instead of the browser's; pass null for
 * "there is no storage".
 */
export function readPreferences(
  storage: PreferenceStorage | null = browserStorage(),
): Preferences {
  if (storage === null) return NO_PREFERENCES;
  try {
    const text = storage.getItem(PREFERENCES_KEY);
    return text === null ? NO_PREFERENCES : fromStored(JSON.parse(text));
  } catch {
    return NO_PREFERENCES;
  }
}

/**
 * Remember the fields given and keep the others as they are. A field given as null is
 * forgotten. When the storage cannot be written, nothing happens.
 */
export function writePreferences(
  change: Partial<Preferences>,
  storage: PreferenceStorage | null = browserStorage(),
): void {
  if (storage === null) return;
  // Through fromStored again, so that only valid values of the four fields are ever stored.
  const next = fromStored({ ...readPreferences(storage), ...change });
  try {
    storage.setItem(PREFERENCES_KEY, JSON.stringify(next));
  } catch {
    // Full or blocked: the preference is simply not remembered.
  }
}
