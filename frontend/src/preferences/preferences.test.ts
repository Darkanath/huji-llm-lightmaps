import { afterEach, describe, expect, it, vi } from "vitest";

import {
  NO_PREFERENCES,
  PREFERENCES_KEY,
  readPreferences,
  writePreferences,
  type PreferenceStorage,
} from "./preferences";

/** A storage held in memory, with the two operations the module uses. */
function memoryStorage(initial?: string): PreferenceStorage & { held: Map<string, string> } {
  const held = new Map<string, string>();
  if (initial !== undefined) held.set(PREFERENCES_KEY, initial);
  return {
    held,
    getItem: (key) => held.get(key) ?? null,
    setItem: (key, value) => {
      held.set(key, value);
    },
  };
}

const refused = (): never => {
  throw new DOMException("refused", "SecurityError");
};

afterEach(() => {
  vi.restoreAllMocks();
  window.localStorage.clear();
});

describe("round trip", () => {
  it("gives none for every field when nothing was ever stored", () => {
    expect(readPreferences(memoryStorage())).toEqual({
      lastModelId: null,
      showToolCalls: null,
      theme: null,
    });
    expect(NO_PREFERENCES).toEqual({ lastModelId: null, showToolCalls: null, theme: null });
  });

  it("reads back the three fields it wrote", () => {
    const storage = memoryStorage();
    writePreferences({ lastModelId: "model-a", showToolCalls: false, theme: "light" }, storage);
    expect(readPreferences(storage)).toEqual({
      lastModelId: "model-a",
      showToolCalls: false,
      theme: "light",
    });
  });

  it("keeps everything in one JSON value under one key", () => {
    const storage = memoryStorage();
    writePreferences({ lastModelId: "model-a" }, storage);
    writePreferences({ showToolCalls: true }, storage);
    writePreferences({ theme: "dark" }, storage);
    expect([...storage.held.keys()]).toEqual([PREFERENCES_KEY]);
    expect(JSON.parse(storage.held.get(PREFERENCES_KEY) ?? "")).toEqual({
      lastModelId: "model-a",
      showToolCalls: true,
      theme: "dark",
    });
  });

  it("changes only the fields given and keeps the others", () => {
    const storage = memoryStorage();
    writePreferences({ lastModelId: "model-a", showToolCalls: true, theme: "dark" }, storage);
    writePreferences({ theme: "light" }, storage);
    expect(readPreferences(storage)).toEqual({
      lastModelId: "model-a",
      showToolCalls: true,
      theme: "light",
    });
  });

  it("forgets a field written as none", () => {
    const storage = memoryStorage();
    writePreferences({ lastModelId: "model-a", theme: "dark" }, storage);
    writePreferences({ lastModelId: null }, storage);
    expect(readPreferences(storage)).toEqual({
      lastModelId: null,
      showToolCalls: null,
      theme: "dark",
    });
  });

  it("uses the browser's storage when none is given", () => {
    writePreferences({ theme: "light", showToolCalls: true });
    expect(window.localStorage.getItem(PREFERENCES_KEY)).not.toBeNull();
    expect(readPreferences()).toEqual({ lastModelId: null, showToolCalls: true, theme: "light" });
  });
});

describe("storage missing", () => {
  it("gives none and writes nothing when there is no storage", () => {
    expect(readPreferences(null)).toEqual(NO_PREFERENCES);
    expect(() => writePreferences({ theme: "dark" }, null)).not.toThrow();
  });

  it("gives none when the browser refuses to hand over its storage", () => {
    vi.spyOn(window, "localStorage", "get").mockImplementation(refused);
    expect(readPreferences()).toEqual(NO_PREFERENCES);
    expect(() => writePreferences({ theme: "dark" })).not.toThrow();
  });

  it("gives none when the browser has no storage at all", () => {
    vi.spyOn(window, "localStorage", "get").mockReturnValue(undefined as unknown as Storage);
    expect(readPreferences()).toEqual(NO_PREFERENCES);
    expect(() => writePreferences({ theme: "dark" })).not.toThrow();
  });
});

describe("storage failing", () => {
  it("gives none when reading throws", () => {
    const storage: PreferenceStorage = { getItem: refused, setItem: () => {} };
    expect(readPreferences(storage)).toEqual(NO_PREFERENCES);
  });

  it("does not throw when writing throws, and what was stored stays", () => {
    const working = memoryStorage();
    writePreferences({ theme: "dark" }, working);
    const full: PreferenceStorage = {
      getItem: working.getItem,
      setItem: () => {
        throw new DOMException("full", "QuotaExceededError");
      },
    };
    expect(() => writePreferences({ theme: "light" }, full)).not.toThrow();
    expect(readPreferences(full)).toEqual({ lastModelId: null, showToolCalls: null, theme: "dark" });
  });

  it("still writes when reading throws", () => {
    const setItem = vi.fn<PreferenceStorage["setItem"]>();
    writePreferences({ theme: "light" }, { getItem: refused, setItem });
    expect(setItem).toHaveBeenCalledTimes(1);
    expect(setItem.mock.calls[0]?.[0]).toBe(PREFERENCES_KEY);
    expect(JSON.parse(setItem.mock.calls[0]?.[1] ?? "")).toEqual({
      lastModelId: null,
      showToolCalls: null,
      theme: "light",
    });
  });
});

describe("unreadable content", () => {
  it.each([
    ["invalid JSON", "{not json"],
    ["an empty text", ""],
    ["a JSON null", "null"],
    ["a JSON number", "42"],
    ["a JSON text", '"dark"'],
    ["a JSON list", '["dark"]'],
  ])("gives none for every field when the value is %s", (_name, value) => {
    expect(readPreferences(memoryStorage(value))).toEqual(NO_PREFERENCES);
  });

  it("replaces unreadable content on the next write", () => {
    const storage = memoryStorage("{not json");
    writePreferences({ showToolCalls: true }, storage);
    expect(readPreferences(storage)).toEqual({
      lastModelId: null,
      showToolCalls: true,
      theme: null,
    });
  });
});

describe("a wrong type for one field", () => {
  const stored = (fields: Record<string, unknown>): PreferenceStorage =>
    memoryStorage(JSON.stringify({ lastModelId: "model-a", showToolCalls: true, theme: "dark", ...fields }));

  it.each([
    ["a number", 7],
    ["a boolean", true],
    ["an empty text", ""],
    ["an object", { id: "model-a" }],
  ])("gives none for lastModelId when it holds %s, and keeps the others", (_name, value) => {
    expect(readPreferences(stored({ lastModelId: value }))).toEqual({
      lastModelId: null,
      showToolCalls: true,
      theme: "dark",
    });
  });

  it.each([
    ["a text", "true"],
    ["a number", 1],
  ])("gives none for showToolCalls when it holds %s, and keeps the others", (_name, value) => {
    expect(readPreferences(stored({ showToolCalls: value }))).toEqual({
      lastModelId: "model-a",
      showToolCalls: null,
      theme: "dark",
    });
  });

  it.each([
    ["an unknown theme", "sepia"],
    ["a boolean", false],
    ["a list", ["dark"]],
  ])("gives none for theme when it holds %s, and keeps the others", (_name, value) => {
    expect(readPreferences(stored({ theme: value }))).toEqual({
      lastModelId: "model-a",
      showToolCalls: true,
      theme: null,
    });
  });

  it("ignores fields it does not know and does not write them back", () => {
    const storage = memoryStorage(JSON.stringify({ theme: "dark", mapName: "cellar" }));
    expect(readPreferences(storage)).toEqual({ lastModelId: null, showToolCalls: null, theme: "dark" });
    writePreferences({ showToolCalls: false }, storage);
    expect(JSON.parse(storage.held.get(PREFERENCES_KEY) ?? "")).toEqual({
      lastModelId: null,
      showToolCalls: false,
      theme: "dark",
    });
  });
});
