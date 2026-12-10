import { describe, expect, it } from "vitest";

import type { Result, WorkspaceClient } from "../contract/client";
import type { Problem, Settings } from "../contract/generated/api";
import { CONTRACT_VERSION } from "../contract/generated/version";
import {
  PREFERENCES_KEY,
  type Preferences,
  type PreferenceStorage,
} from "../preferences/preferences";
import { idleTrace } from "../trace/machine";
import { createController, isSupportedVersion, type ControllerDependencies } from "./controller";

// ---------------------------------------------------------------------------------------
// Values the tests work with. Every name and number here is the test's own.
// ---------------------------------------------------------------------------------------

const BUILT_FOR = "1.0.0";

function settingsWith(change: Partial<Settings> = {}): Settings {
  return {
    contract_version: BUILT_FOR,
    simulated: true,
    accepted_formats: [{ id: "f-1", label: "F1", media_type: "image/f1", extensions: [".f1"] }],
    max_image_dimension_px: 5000,
    max_file_size_bytes: 1000,
    max_columns: 50,
    suggestion_count: 3,
    max_zoom_percent: 400,
    default_theme: "dark",
    default_show_tool_calls: true,
    providers: [
      { id: "p-1", name: "Keyed", key_present: true, models: [{ id: "m-1", name: "Model one" }] },
    ],
    ...change,
  };
}

const ok = (settings: Settings): Result<Settings> => ({ outcome: "ok", body: settings });
const networkFailure: Result<Settings> = { outcome: "network_failure" };
const problem: Problem = { kind: "internal_error", message: "The settings cannot be read." };
const refused: Result<Settings> = { outcome: "problem", problem };

// ---------------------------------------------------------------------------------------
// Fakes: a client whose settings request the test answers, a storage and a document
// ---------------------------------------------------------------------------------------

interface FakeClient {
  client: WorkspaceClient;
  /** How many times the settings were asked for. */
  requests(): number;
  /** Answers the request with that number, counted from 1; the latest when left out. */
  answer(result: Result<Settings>, request?: number): void;
  /** Makes the request's promise reject, which the real client never does. */
  fail(request?: number): void;
}

function fakeClient(): FakeClient {
  const pending: { resolve(result: Result<Settings>): void; reject(error: Error): void }[] = [];
  const unused = (): never => {
    throw new Error("not used by these tests");
  };
  const client: WorkspaceClient = {
    getSettings: () =>
      new Promise<Result<Settings>>((resolve, reject) => {
        pending.push({ resolve, reject });
      }),
    submitMap: unused,
    getGridProposal: unused,
    confirmGrid: unused,
    startTrace: unused,
    cancelTrace: unused,
    openEventStream: unused,
    exportMap: unused,
  };
  const at = (request = pending.length) => {
    const found = pending[request - 1];
    if (found === undefined) throw new Error(`there is no settings request number ${request}`);
    return found;
  };
  return {
    client,
    requests: () => pending.length,
    answer: (result, request) => at(request).resolve(result),
    fail: (request) => at(request).reject(new Error("rejected")),
  };
}

interface FakeStorage extends PreferenceStorage {
  writes(): number;
}

function fakeStorage(remembered?: Partial<Preferences>): FakeStorage {
  const items = new Map<string, string>();
  if (remembered !== undefined) items.set(PREFERENCES_KEY, JSON.stringify(remembered));
  let writes = 0;
  return {
    getItem: (key) => items.get(key) ?? null,
    setItem: (key, value) => {
      writes += 1;
      items.set(key, value);
    },
    writes: () => writes,
  };
}

interface FakeDocument {
  documentElement: { setAttribute(name: string, value: string): void };
  /** The attribute as it is now; `initial` until the controller sets it. */
  theme(): string | null;
  /** Every value the controller set, in order. */
  applied(): string[];
}

function fakeDocument(initial: string | null = null): FakeDocument {
  let current = initial;
  const applied: string[] = [];
  return {
    documentElement: {
      setAttribute(name, value) {
        if (name !== "data-theme") throw new Error(`unexpected attribute ${name}`);
        current = value;
        applied.push(value);
      },
    },
    theme: () => current,
    applied: () => applied,
  };
}

function setUp(options: { remembered?: Partial<Preferences>; initialTheme?: string; builtFor?: string } = {}) {
  const backend = fakeClient();
  const storage = fakeStorage(options.remembered);
  const page = fakeDocument(options.initialTheme ?? null);
  const dependencies: ControllerDependencies = {
    client: backend.client,
    storage,
    document: page,
    contractVersion: options.builtFor ?? BUILT_FOR,
  };
  const controller = createController(dependencies);
  return { backend, storage, page, controller };
}

/** Starts, answers the one request and waits until the controller has taken the answer. */
async function startWith(
  result: Result<Settings>,
  options: Parameters<typeof setUp>[0] = {},
): Promise<ReturnType<typeof setUp>> {
  const context = setUp(options);
  const done = context.controller.start();
  context.backend.answer(result);
  await done;
  return context;
}

// ---------------------------------------------------------------------------------------

describe("before anything is asked", () => {
  it("holds the first state and an idle trace, and asks for nothing", () => {
    const { controller, backend } = setUp();
    const { workspace, trace } = controller.getState();
    expect(workspace.settings).toEqual({ status: "not_loaded" });
    expect(workspace.theme).toBeNull();
    expect(workspace.showToolCalls).toBeNull();
    expect(trace).toBe(idleTrace);
    expect(backend.requests()).toBe(0);
  });

  it("gives the same snapshot until something changes", () => {
    const { controller } = setUp();
    expect(controller.getState()).toBe(controller.getState());
  });

  it("applies a remembered theme at once", () => {
    const { controller, page } = setUp({ remembered: { theme: "light" }, initialTheme: "dark" });
    expect(controller.getState().workspace.theme).toBe("light");
    expect(page.applied()).toEqual(["light"]);
  });

  it("leaves the document's theme as it is when nothing is remembered", () => {
    const { page } = setUp({ initialTheme: "dark" });
    expect(page.applied()).toEqual([]);
    expect(page.theme()).toBe("dark");
  });
});

describe("loading the settings", () => {
  it("says it is loading while the request is out", () => {
    const { controller, backend } = setUp();
    void controller.start();
    expect(controller.getState().workspace.settings).toEqual({ status: "loading" });
    expect(backend.requests()).toBe(1);
  });

  it("loaded: holds the settings and takes theme and tool-call display from their defaults", async () => {
    const settings = settingsWith({ default_theme: "light", default_show_tool_calls: false });
    const { controller, page } = await startWith(ok(settings), { initialTheme: "dark" });
    const { workspace } = controller.getState();
    expect(workspace.settings).toEqual({ status: "loaded", settings });
    expect(workspace.theme).toBe("light");
    expect(workspace.showToolCalls).toBe(false);
    expect(page.applied()).toEqual(["light"]);
  });

  it("loaded: what is remembered wins over the settings' defaults", async () => {
    const settings = settingsWith({ default_theme: "dark", default_show_tool_calls: true });
    const { controller, page } = await startWith(ok(settings), {
      remembered: { theme: "light", showToolCalls: false, lastModelId: "m-1" },
    });
    const { workspace } = controller.getState();
    expect(workspace.theme).toBe("light");
    expect(workspace.showToolCalls).toBe(false);
    expect(workspace.selectedModelId).toBe("m-1");
    // Once, when the controller was made; the settings changed nothing.
    expect(page.applied()).toEqual(["light"]);
  });

  it("loaded: each field falls back by itself", async () => {
    const settings = settingsWith({ default_theme: "light", default_show_tool_calls: true });
    const { controller } = await startWith(ok(settings), { remembered: { showToolCalls: false } });
    expect(controller.getState().workspace.theme).toBe("light");
    expect(controller.getState().workspace.showToolCalls).toBe(false);
  });

  it("failed: a network failure", async () => {
    const { controller, page } = await startWith(networkFailure, { initialTheme: "dark" });
    expect(controller.getState().workspace.settings).toEqual({ status: "failed" });
    expect(controller.getState().workspace.theme).toBeNull();
    expect(page.applied()).toEqual([]);
  });

  it("failed: a refusal by the backend", async () => {
    const { controller } = await startWith(refused);
    expect(controller.getState().workspace.settings).toEqual({ status: "failed" });
  });

  it("failed: a request that rejects", async () => {
    const { controller, backend } = setUp();
    const done = controller.start();
    backend.fail();
    await done;
    expect(controller.getState().workspace.settings).toEqual({ status: "failed" });
  });

  it("failed: an answer that is not a settings object", async () => {
    const { controller } = await startWith({ outcome: "ok", body: null as unknown as Settings });
    expect(controller.getState().workspace.settings).toEqual({ status: "failed" });
  });

  it("a second start while loading does nothing", async () => {
    const { controller, backend } = setUp();
    const first = controller.start();
    const second = controller.start();
    expect(backend.requests()).toBe(1);
    backend.answer(ok(settingsWith()));
    await Promise.all([first, second]);
    expect(controller.getState().workspace.settings.status).toBe("loaded");
  });

  it("a start after the settings are loaded does nothing", async () => {
    const { controller, backend } = await startWith(ok(settingsWith()));
    const before = controller.getState();
    await controller.start();
    await controller.retrySettings();
    expect(backend.requests()).toBe(1);
    expect(controller.getState()).toBe(before);
  });
});

describe("retrying", () => {
  it("retried: asks again after a failure and loads", async () => {
    const { controller, backend } = await startWith(networkFailure);
    const done = controller.retrySettings();
    expect(controller.getState().workspace.settings).toEqual({ status: "loading" });
    expect(backend.requests()).toBe(2);
    const settings = settingsWith();
    backend.answer(ok(settings));
    await done;
    expect(controller.getState().workspace.settings).toEqual({ status: "loaded", settings });
  });

  it("retried: can fail again, and be retried again", async () => {
    const { controller, backend } = await startWith(networkFailure);
    const second = controller.retrySettings();
    backend.answer(refused);
    await second;
    expect(controller.getState().workspace.settings).toEqual({ status: "failed" });
    const third = controller.retrySettings();
    backend.answer(ok(settingsWith()));
    await third;
    expect(controller.getState().workspace.settings.status).toBe("loaded");
    expect(backend.requests()).toBe(3);
  });

  it("does nothing before the first load, and nothing while loading", async () => {
    const { controller, backend } = setUp();
    await controller.retrySettings();
    expect(backend.requests()).toBe(0);
    expect(controller.getState().workspace.settings).toEqual({ status: "not_loaded" });
    void controller.start();
    void controller.retrySettings();
    expect(backend.requests()).toBe(1);
  });

  it("does nothing once the version is found unsupported", async () => {
    const { controller, backend } = await startWith(ok(settingsWith({ contract_version: "2.0.0" })));
    await controller.retrySettings();
    await controller.start();
    expect(backend.requests()).toBe(1);
    expect(controller.getState().workspace.settings.status).toBe("unsupported_version");
  });
});

describe("the contract version", () => {
  it("the rule: the same major version and a minor version not below the screen's", () => {
    expect(isSupportedVersion("1.0.0", "1.0.0")).toBe(true);
    expect(isSupportedVersion("1.0.0", "1.1.0")).toBe(true);
    expect(isSupportedVersion("1.0.0", "1.0.7")).toBe(true);
    expect(isSupportedVersion("1.2.5", "1.2.0")).toBe(true);
    expect(isSupportedVersion("1.2.0", "1.10.0")).toBe(true);
    expect(isSupportedVersion("1.2.0", "1.1.9")).toBe(false);
    expect(isSupportedVersion("1.0.0", "2.0.0")).toBe(false);
    expect(isSupportedVersion("1.0.0", "0.9.0")).toBe(false);
    expect(isSupportedVersion("2.0.0", "1.4.0")).toBe(false);
  });

  it.each(["", "1", "1.0", "1.0.0.0", "v1.0.0", "1.x.0", "1.0.0-beta", " 1.0.0", "one", null, 1, undefined])(
    "the rule: %j is not a version",
    (reported) => {
      expect(isSupportedVersion("1.0.0", reported)).toBe(false);
    },
  );

  it("a 1.0.0 screen accepts a 1.1.0 backend", async () => {
    const settings = settingsWith({ contract_version: "1.1.0" });
    const { controller } = await startWith(ok(settings), { builtFor: "1.0.0" });
    expect(controller.getState().workspace.settings).toEqual({ status: "loaded", settings });
  });

  it.each(["2.0.0", "0.9.0"])("unsupported version: a 1.0.0 screen refuses a %s backend", async (reported) => {
    const settings = settingsWith({ contract_version: reported, default_theme: "light" });
    const { controller, page } = await startWith(ok(settings), { builtFor: "1.0.0", initialTheme: "dark" });
    const { workspace } = controller.getState();
    expect(workspace.settings).toEqual({
      status: "unsupported_version",
      supported: "1.0.0",
      reported,
    });
    // Nothing of the refused settings is used.
    expect(workspace.theme).toBeNull();
    expect(page.applied()).toEqual([]);
  });

  it("unsupported version: a 1.2.0 screen refuses a 1.1.0 backend", async () => {
    const { controller } = await startWith(ok(settingsWith({ contract_version: "1.1.0" })), {
      builtFor: "1.2.0",
    });
    expect(controller.getState().workspace.settings).toEqual({
      status: "unsupported_version",
      supported: "1.2.0",
      reported: "1.1.0",
    });
  });

  it("unsupported version: a malformed version", async () => {
    const { controller } = await startWith(ok(settingsWith({ contract_version: "latest" })));
    expect(controller.getState().workspace.settings).toEqual({
      status: "unsupported_version",
      supported: BUILT_FOR,
      reported: "latest",
    });
  });

  it("unsupported version: no version at all", async () => {
    const { contract_version: _, ...withoutVersion } = settingsWith();
    const { controller } = await startWith(ok(withoutVersion as Settings));
    const state = controller.getState().workspace.settings;
    expect(state.status).toBe("unsupported_version");
    expect(state.status === "unsupported_version" && typeof state.reported).toBe("string");
  });

  it("is the generated version when none is given", async () => {
    const backend = fakeClient();
    const controller = createController({ client: backend.client, storage: null, document: fakeDocument() });
    const done = controller.start();
    backend.answer(ok(settingsWith({ contract_version: CONTRACT_VERSION })));
    await done;
    expect(controller.getState().workspace.settings.status).toBe("loaded");
  });
});

describe("the theme", () => {
  it("is changed and applied by setTheme", async () => {
    const { controller, page } = await startWith(ok(settingsWith({ default_theme: "dark" })));
    controller.setTheme("light");
    expect(controller.getState().workspace.theme).toBe("light");
    expect(page.theme()).toBe("light");
    expect(page.applied()).toEqual(["dark", "light"]);
  });

  it("is not applied again when it does not change", async () => {
    const { controller, page } = await startWith(ok(settingsWith({ default_theme: "dark" })));
    const before = controller.getState();
    controller.setTheme("dark");
    expect(controller.getState()).toBe(before);
    expect(page.applied()).toEqual(["dark"]);
  });

  it("can be changed before the settings are loaded, and is then kept", async () => {
    const { controller, backend, page } = setUp();
    controller.setTheme("light");
    expect(page.applied()).toEqual(["light"]);
    const done = controller.start();
    backend.answer(ok(settingsWith({ default_theme: "dark" })));
    await done;
    expect(controller.getState().workspace.theme).toBe("light");
    expect(page.applied()).toEqual(["light"]);
  });

  it("is not yet written to the preferences", async () => {
    const { controller, storage } = await startWith(ok(settingsWith()));
    controller.setTheme("light");
    expect(storage.writes()).toBe(0);
  });

  it("works with no storage at all", async () => {
    const backend = fakeClient();
    const page = fakeDocument();
    const controller = createController({ client: backend.client, storage: null, document: page });
    const done = controller.start();
    backend.answer(ok(settingsWith({ contract_version: CONTRACT_VERSION, default_theme: "light" })));
    await done;
    expect(page.applied()).toEqual(["light"]);
  });
});

describe("subscribers", () => {
  it("are told once per change", async () => {
    const { controller, backend } = setUp();
    let calls = 0;
    controller.subscribe(() => {
      calls += 1;
    });
    const done = controller.start();
    expect(calls).toBe(1); // loading
    backend.answer(ok(settingsWith({ default_theme: "dark" })));
    await done;
    expect(calls).toBe(2); // loaded, theme and tool-call display together
    controller.setTheme("light");
    expect(calls).toBe(3);
  });

  it("are not told when nothing changes", async () => {
    const { controller } = await startWith(ok(settingsWith({ default_theme: "dark" })));
    let calls = 0;
    controller.subscribe(() => {
      calls += 1;
    });
    controller.setTheme("dark");
    await controller.start();
    expect(calls).toBe(0);
  });

  it("see the new state, already applied to the document, when they are told", async () => {
    const { controller, page } = await startWith(ok(settingsWith({ default_theme: "dark" })));
    const seen: (string | null)[] = [];
    controller.subscribe(() => {
      seen.push(controller.getState().workspace.theme, page.theme());
    });
    controller.setTheme("light");
    expect(seen).toEqual(["light", "light"]);
  });

  it("are not told after unsubscribing, and the others still are", () => {
    const { controller } = setUp();
    let first = 0;
    let second = 0;
    const unsubscribe = controller.subscribe(() => {
      first += 1;
    });
    controller.subscribe(() => {
      second += 1;
    });
    controller.setTheme("light");
    unsubscribe();
    unsubscribe();
    controller.setTheme("dark");
    expect(first).toBe(1);
    expect(second).toBe(2);
  });

  it("the same function subscribed twice is told twice, and each unsubscribes by itself", () => {
    const { controller } = setUp();
    let calls = 0;
    const listener = (): void => {
      calls += 1;
    };
    const unsubscribeFirst = controller.subscribe(listener);
    controller.subscribe(listener);
    controller.setTheme("light");
    expect(calls).toBe(2);
    unsubscribeFirst();
    controller.setTheme("dark");
    expect(calls).toBe(3);
  });

  it("one that unsubscribes while being told does not disturb the others", () => {
    const { controller } = setUp();
    let second = 0;
    const unsubscribe = controller.subscribe(() => unsubscribe());
    controller.subscribe(() => {
      second += 1;
    });
    controller.setTheme("light");
    controller.setTheme("dark");
    expect(second).toBe(2);
  });

  it("each change gives a new snapshot, and an old one is not altered", () => {
    const { controller } = setUp();
    const before = controller.getState();
    controller.setTheme("light");
    expect(controller.getState()).not.toBe(before);
    expect(before.workspace.theme).toBeNull();
  });
});
