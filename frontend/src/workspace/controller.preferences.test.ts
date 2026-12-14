// @vitest-environment node
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import type { CancelAccepted, ConfirmedGrid, MapDetails, Problem, Settings, TraceStarted } from "../contract/generated/api";
import type { TraceEvent } from "../contract/generated/events";
import { CONTRACT_VERSION } from "../contract/generated/version";
import { PREFERENCES_KEY, readPreferences, type PreferenceStorage } from "../preferences/preferences";
import { createController, type ControllerDependencies, type LeaveEvent } from "./controller";

// What the controller keeps between visits, and what it asks of the browser when the user
// leaves (T102). It remembers exactly three things (FR-089): the model of the most recent
// trace, written when a trace starts; the tool-call setting and the theme, written when
// they change. It restores the three at startup and nothing else (FR-090). Storage that is
// missing, blocked or unreadable gives the configured defaults and no error. The browser's
// leave confirmation is registered only while a trace runs or a result is not downloaded,
// and removed otherwise (FR-097).

// The client's types, by way of the controller (tests/layering.test.ts).
type WorkspaceClient = NonNullable<ControllerDependencies["client"]>;
type StreamHandlers = Parameters<WorkspaceClient["openEventStream"]>[1];
type Exported = Awaited<ReturnType<WorkspaceClient["exportMap"]>>;
type Result<T> = { outcome: "ok"; body: T } | { outcome: "problem"; problem: Problem } | { outcome: "network_failure" };

const examples = join(import.meta.dirname, "../../../contracts/workspace/v1/examples");

function recorded(name: string): TraceEvent[] {
  return readFileSync(join(examples, `${name}.jsonl`), "utf8")
    .split("\n")
    .filter((line) => line.trim() !== "")
    .map((line) => JSON.parse(line) as TraceEvent);
}

const TRACE_ID = recorded("completed")[0]?.trace_id ?? "";

const settings: Settings = {
  contract_version: CONTRACT_VERSION,
  simulated: true,
  accepted_formats: [{ id: "f1", label: "F1", media_type: "image/f1", extensions: [".f1"] }],
  max_image_dimension_px: 8192,
  max_file_size_bytes: 1000,
  max_columns: 60,
  suggestion_count: 4,
  max_zoom_percent: 800,
  default_theme: "dark",
  default_show_tool_calls: true,
  providers: [
    {
      id: "p-1",
      name: "Provider one",
      key_present: true,
      models: [
        { id: "m-1", name: "Model one" },
        { id: "m-2", name: "Model two" },
      ],
    },
    { id: "p-2", name: "Provider two", key_present: false, models: [{ id: "m-3", name: "Model three" }] },
  ],
};

const details: MapDetails = { map_id: "map-1", file_name: "cellar.f1", width_px: 1200, height_px: 800, format: "f1" };
/** 12 by 8 cells: every item of the recorded sequences lies inside it. */
const grid: ConfirmedGrid = {
  columns: 12,
  rows: 8,
  cell_size_px: 100,
  crop_right_px: 0,
  crop_bottom_px: 0,
  working_width_px: 1200,
  working_height_px: 800,
  working_image_url: null,
};

// ---------------------------------------------------------------------------------------
// Fakes: a storage that can be read back, and the part of the page that is asked on leaving
// ---------------------------------------------------------------------------------------

interface MemoryStorage extends PreferenceStorage {
  /** The one stored text, parsed; null while nothing is stored. */
  stored(): Record<string, unknown> | null;
  /** Every key ever written. */
  keys(): string[];
  writes(): number;
}

function memoryStorage(initial?: string): MemoryStorage {
  const items = new Map<string, string>();
  if (initial !== undefined) items.set(PREFERENCES_KEY, initial);
  let writes = 0;
  return {
    getItem: (key) => items.get(key) ?? null,
    setItem: (key, value) => {
      writes += 1;
      items.set(key, value);
    },
    stored: () => {
      const text = items.get(PREFERENCES_KEY);
      return text === undefined ? null : (JSON.parse(text) as Record<string, unknown>);
    },
    keys: () => [...items.keys()],
    writes: () => writes,
  };
}

/** The part of the page the controller registers the leave confirmation on. */
function fakePage() {
  const listeners: ((event: LeaveEvent) => void)[] = [];
  const log: string[] = [];
  return {
    target: {
      addEventListener(type: string, listener: (event: LeaveEvent) => void) {
        log.push(`add ${type}`);
        listeners.push(listener);
      },
      removeEventListener(type: string, listener: (event: LeaveEvent) => void) {
        log.push(`remove ${type}`);
        const at = listeners.indexOf(listener);
        if (at !== -1) listeners.splice(at, 1);
      },
    },
    /** How many listeners are registered now. */
    asking: () => listeners.length,
    log: () => log,
    /** The user tries to leave: what the page's listeners did to the browser's event. */
    leave() {
      const event = { prevented: false, returnValue: undefined as unknown, preventDefault() {} };
      event.preventDefault = () => {
        event.prevented = true;
      };
      for (const listener of [...listeners]) listener(event);
      // The browser asks when the event was prevented, or (older browsers) given a value.
      return { asked: event.prevented || event.returnValue !== undefined, event };
    },
  };
}

interface Deferred<T> {
  promise: Promise<T>;
  resolve(value: T): void;
}

function deferred<T>(): Deferred<T> {
  let resolve: (value: T) => void = () => {};
  const promise = new Promise<T>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

/** A workspace with its settings loaded, and the ways to take it through the flow. */
async function opened(options: { storage?: PreferenceStorage | null; from?: Settings } = {}) {
  const streams: StreamHandlers[] = [];
  const starts: Deferred<Result<TraceStarted>>[] = [];
  const sent: Parameters<WorkspaceClient["startTrace"]>[0][] = [];
  const maps: Deferred<Result<MapDetails>>[] = [];
  const grids: Deferred<Result<ConfirmedGrid>>[] = [];
  const exports: Deferred<Exported>[] = [];
  let frames: (() => void)[] = [];
  const page = fakePage();

  const client: WorkspaceClient = {
    getSettings: () => Promise.resolve({ outcome: "ok", body: options.from ?? settings }),
    submitMap: () => {
      const answer = deferred<Result<MapDetails>>();
      maps.push(answer);
      return answer.promise;
    },
    getGridProposal: () => Promise.resolve({ outcome: "ok", body: { available: false, reason: "none" } }),
    confirmGrid: () => {
      const answer = deferred<Result<ConfirmedGrid>>();
      grids.push(answer);
      return answer.promise;
    },
    startTrace: (start) => {
      sent.push(start);
      const answer = deferred<Result<TraceStarted>>();
      starts.push(answer);
      return answer.promise;
    },
    cancelTrace: (traceId) => Promise.resolve<Result<CancelAccepted>>({ outcome: "ok", body: { trace_id: traceId } }),
    openEventStream: (_traceId, handlers) => {
      streams.push(handlers);
      return { close: () => {} };
    },
    exportMap: () => {
      const answer = deferred<Exported>();
      exports.push(answer);
      return answer.promise;
    },
  };

  const dependencies: ControllerDependencies = {
    client,
    storage: options.storage === undefined ? null : options.storage,
    document: { documentElement: { setAttribute: () => {}, removeAttribute: () => {}, offsetWidth: 0 } },
    objectUrls: { createObjectURL: () => "blob:made", revokeObjectURL: () => {} },
    requestFrame: (callback) => {
      frames.push(callback);
    },
    saveFile: () => {},
    defer: (callback) => callback(),
    leave: page.target,
  };
  const controller = createController(dependencies);
  await controller.start();

  const context = {
    controller,
    page,
    /** Every start sent to the backend, in order. */
    sent,
    workspace: () => controller.getState().workspace,
    trace: () => controller.getState().trace,
    /** Answers the file sent last: it is the map from then on. */
    answerMap(name: string, mapId: string): void {
      maps.at(-1)?.resolve({ outcome: "ok", body: { ...details, file_name: name, map_id: mapId } });
    },
    async loadMap(name = details.file_name, mapId = details.map_id): Promise<void> {
      const loaded = controller.loadMap(new File(["map"], name));
      context.answerMap(name, mapId);
      await loaded;
    },
    async confirmGrid(): Promise<void> {
      controller.setColumns("12");
      const confirmed = controller.confirmGrid();
      grids.at(-1)?.resolve({ outcome: "ok", body: grid });
      await confirmed;
    },
    /** A map, a confirmed grid and a model: everything a trace needs. */
    async ready(model = "m-1"): Promise<void> {
      await context.loadMap();
      await context.confirmGrid();
      controller.selectModel(model);
    },
    /** Asks for a trace and answers the start. */
    async start(answer?: Result<TraceStarted>): Promise<void> {
      const done = controller.startTrace();
      starts.at(-1)?.resolve(answer ?? { outcome: "ok", body: { trace_id: TRACE_ID, events_url: "/somewhere" } });
      await done;
    },
    /** Plays events on the stream opened last and applies them. */
    play(events: readonly TraceEvent[]): void {
      const stream = streams.at(-1);
      if (stream === undefined) throw new Error("no stream was opened");
      for (const event of events) stream.onData(JSON.stringify(event));
      const due = frames;
      frames = [];
      for (const callback of due) callback();
    },
    /** A whole recorded trace, from the start to its ending. */
    async traced(name = "completed"): Promise<void> {
      await context.start();
      context.play(recorded(name));
      expect(context.trace().status).toBe(name);
    },
    /** A trace that ended that way before it placed anything. */
    async tracedWithNothing(name: "cancelled" | "failed" | "capped"): Promise<void> {
      await context.start();
      const sequence = recorded(name);
      const last = { ...(sequence.at(-1) as TraceEvent), seq: 2, counts: { walls: 0, portals: 0, lights: 0 } };
      context.play([sequence[0] as TraceEvent, last as TraceEvent]);
      expect(context.trace().status).toBe(name);
    },
    async download(answer?: Exported): Promise<void> {
      const done = controller.download();
      exports.at(-1)?.resolve(
        answer ?? { outcome: "ok", body: { file: new Blob(["{}"]), fileName: "cellar.dd2vtt", completeness: "complete" } },
      );
      await done;
    },
  };
  return context;
}

// ---------------------------------------------------------------------------------------

describe("what is remembered (FR-089)", () => {
  it("writes nothing when the page opens: the configured defaults are not preferences", async () => {
    const storage = memoryStorage();
    const { workspace } = await opened({ storage });
    expect(workspace().theme).toBe("dark");
    expect(workspace().showToolCalls).toBe(true);
    expect(storage.writes()).toBe(0);
    expect(storage.stored()).toBeNull();
  });

  describe("the theme", () => {
    it("is written when it changes", async () => {
      const storage = memoryStorage();
      const { controller } = await opened({ storage });
      controller.setTheme("light");
      expect(readPreferences(storage).theme).toBe("light");
      controller.setTheme("dark");
      expect(readPreferences(storage).theme).toBe("dark");
    });

    it("is not written when it is set to what it is", async () => {
      const storage = memoryStorage();
      const { controller } = await opened({ storage });
      controller.setTheme("dark");
      expect(storage.writes()).toBe(0);
    });

    it("is written even before the settings are there: the switch works from the first moment", () => {
      const storage = memoryStorage();
      const controller = createController({
        client: { getSettings: () => new Promise(() => {}) } as unknown as WorkspaceClient,
        storage,
        document: { documentElement: { setAttribute: () => {}, removeAttribute: () => {}, offsetWidth: 0 } },
        leave: fakePage().target,
      });
      controller.setTheme("light");
      expect(readPreferences(storage).theme).toBe("light");
    });
  });

  describe("the tool-call setting", () => {
    it("is written when it changes", async () => {
      const storage = memoryStorage();
      const { controller } = await opened({ storage });
      controller.setShowToolCalls(false);
      expect(readPreferences(storage).showToolCalls).toBe(false);
      controller.setShowToolCalls(true);
      expect(readPreferences(storage).showToolCalls).toBe(true);
    });

    it("is not written when it is set to what it is", async () => {
      const storage = memoryStorage();
      const { controller } = await opened({ storage });
      controller.setShowToolCalls(true);
      expect(storage.writes()).toBe(0);
    });

    it("is written while a trace is running too (FR-038)", async () => {
      const storage = memoryStorage();
      const context = await opened({ storage });
      await context.ready();
      await context.start();
      context.controller.setShowToolCalls(false);
      expect(readPreferences(storage).showToolCalls).toBe(false);
    });
  });

  describe("the model of the most recent trace", () => {
    it("is not written when a model is selected: selecting is not using", async () => {
      const storage = memoryStorage();
      const context = await opened({ storage });
      await context.ready("m-2");
      expect(storage.writes()).toBe(0);
    });

    it("is written when a trace starts, and is the model that trace was started with", async () => {
      const storage = memoryStorage();
      const context = await opened({ storage });
      await context.ready("m-2");
      await context.start();
      expect(context.trace().status).toBe("running");
      expect(readPreferences(storage).lastModelId).toBe("m-2");
    });

    it("is marked as last used from then on, whatever is selected next", async () => {
      const context = await opened({ storage: memoryStorage() });
      await context.ready("m-2");
      expect(context.workspace().lastUsedModelId).toBeNull();
      await context.traced();
      expect(context.workspace().lastUsedModelId).toBe("m-2");
      context.controller.selectModel("m-1");
      expect(context.workspace().lastUsedModelId).toBe("m-2");
    });

    it("follows the next trace, started with another model", async () => {
      const storage = memoryStorage();
      const context = await opened({ storage });
      await context.ready("m-2");
      await context.tracedWithNothing("cancelled");
      context.controller.selectModel("m-1");
      await context.start();
      expect(readPreferences(storage).lastModelId).toBe("m-1");
      expect(context.workspace().lastUsedModelId).toBe("m-1");
    });

    it.each<[string, Result<TraceStarted>]>([
      ["refused", { outcome: "problem", problem: { kind: "provider_key_missing", message: "No key." } }],
      ["not answered", { outcome: "network_failure" }],
    ])("is not written by a start that was %s: no trace started", async (_name, answer) => {
      const storage = memoryStorage();
      const context = await opened({ storage });
      await context.ready("m-2");
      await context.start(answer);
      expect(context.trace().status).not.toBe("running");
      expect(storage.writes()).toBe(0);
      expect(context.workspace().lastUsedModelId).toBeNull();
    });

    it("is written with no storage to no effect: the mark is still shown for this visit", async () => {
      const context = await opened({ storage: null });
      await context.ready("m-2");
      await context.start();
      expect(context.workspace().lastUsedModelId).toBe("m-2");
    });
  });

  it("keeps each of the three when another is written", async () => {
    const storage = memoryStorage();
    const context = await opened({ storage });
    context.controller.setTheme("light");
    context.controller.setShowToolCalls(false);
    await context.ready("m-2");
    await context.start();
    expect(readPreferences(storage)).toEqual({
      lastModelId: "m-2",
      showToolCalls: false,
      theme: "light",
      segmentMap: null,
    });
  });

  it("stores exactly those three under one key, and nothing of the map, the grid, the trace or the feed (FR-090)", async () => {
    const storage = memoryStorage();
    const context = await opened({ storage });
    context.controller.setTheme("light");
    context.controller.setShowToolCalls(false);
    await context.ready("m-2");
    context.controller.setLayer("grid", false);
    await context.traced();
    await context.download();
    await context.loadMap("attic.f1", "map-2");

    expect(storage.keys()).toEqual([PREFERENCES_KEY]);
    expect(Object.keys(storage.stored() ?? {}).sort()).toEqual(["lastModelId", "segmentMap", "showToolCalls", "theme"]);
    const text = JSON.stringify(storage.stored());
    for (const kept of ["cellar", "attic", "map-1", "map-2", TRACE_ID, "blob:", "columns", "wall", "12"]) {
      expect(text).not.toContain(kept);
    }
  });
});

describe("the switch Segment the map (orchestrated trace, T040; spec FR-004 to FR-006)", () => {
  const offering: Settings = { ...settings, offers_segmentation: true };

  it("is off on a first visit, and nothing is written", async () => {
    const storage = memoryStorage();
    const context = await opened({ storage, from: offering });
    expect(context.workspace().segmentMap).toBe(false);
    expect(storage.writes()).toBe(0);
  });

  it("is written when it changes, and not when it is set to what it is", async () => {
    const storage = memoryStorage();
    const { controller, workspace } = await opened({ storage, from: offering });
    controller.setSegmentMap(false);
    expect(storage.writes()).toBe(0);
    controller.setSegmentMap(true);
    expect(workspace().segmentMap).toBe(true);
    expect(readPreferences(storage).segmentMap).toBe(true);
    controller.setSegmentMap(false);
    expect(readPreferences(storage).segmentMap).toBe(false);
  });

  it("is restored on the next visit", async () => {
    const storage = memoryStorage();
    (await opened({ storage, from: offering })).controller.setSegmentMap(true);
    const next = await opened({ storage, from: offering });
    expect(next.workspace().segmentMap).toBe(true);
  });

  it("is sent with the start: on when it is on, off when it is off", async () => {
    const context = await opened({ from: offering });
    await context.ready();
    await context.start();
    expect(context.sent.at(-1)).toEqual({
      map_id: "map-1",
      model_id: "m-1",
      segment: false,
      changeable_geometry: true,
    });

    const on = await opened({ from: offering });
    on.controller.setSegmentMap(true);
    await on.ready();
    await on.start();
    expect(on.sent.at(-1)?.segment).toBe(true);
  });

  it("is not changed while a trace runs or while its start is awaited", async () => {
    const storage = memoryStorage();
    const context = await opened({ storage, from: offering });
    await context.ready();
    const awaited = context.controller.startTrace();
    context.controller.setSegmentMap(true);
    expect(context.workspace().segmentMap).toBe(false);
    void awaited;

    const running = await opened({ storage, from: offering });
    await running.ready();
    await running.start();
    running.controller.setSegmentMap(true);
    expect(running.workspace().segmentMap).toBe(false);
    expect(readPreferences(storage).segmentMap).toBeNull();
  });

  it("can be changed again after the trace ended", async () => {
    const context = await opened({ from: offering });
    await context.ready();
    await context.traced();
    context.controller.setSegmentMap(true);
    expect(context.workspace().segmentMap).toBe(true);
  });

  it.each([
    ["does not say whether it offers segmentation", settings],
    ["says it does not", { ...settings, offers_segmentation: false }],
  ])("starts unsegmented with a backend that %s, and keeps the remembered choice", async (_name, from) => {
    const storage = memoryStorage(JSON.stringify({ segmentMap: true }));
    const context = await opened({ storage, from });
    await context.ready();
    await context.start();
    expect(context.sent.at(-1)?.segment).toBe(false);
    expect(readPreferences(storage).segmentMap).toBe(true);
  });

  it("works for this visit when the storage cannot be used", async () => {
    const context = await opened({ storage: null, from: offering });
    context.controller.setSegmentMap(true);
    await context.ready();
    await context.start();
    expect(context.sent.at(-1)?.segment).toBe(true);
  });
});

describe("what is restored on the next visit (FR-089, FR-090, SC-013)", () => {
  /** A visit that changes all three and leaves a result on the screen. */
  async function earlierVisit(storage: MemoryStorage): Promise<void> {
    const context = await opened({ storage });
    context.controller.setTheme("light");
    context.controller.setShowToolCalls(false);
    await context.ready("m-2");
    await context.traced();
  }

  it("restores the model, the tool-call setting and the theme", async () => {
    const storage = memoryStorage();
    await earlierVisit(storage);
    const { workspace } = await opened({ storage });
    expect(workspace().theme).toBe("light");
    expect(workspace().showToolCalls).toBe(false);
    expect(workspace().selectedModelId).toBe("m-2");
    expect(workspace().lastUsedModelId).toBe("m-2");
  });

  it("restores nothing else: no map, no grid, no trace, no feed, nothing to download", async () => {
    const storage = memoryStorage();
    await earlierVisit(storage);
    const { workspace, trace, page } = await opened({ storage });
    expect(workspace().map).toBeNull();
    expect(workspace().grid).toBeNull();
    expect(workspace().columnsInput).toBe("");
    expect(workspace().openStep).toBe(1);
    expect(workspace().downloaded).toBe(false);
    expect(workspace().layers).toEqual({ grid: true, geometry: true });
    expect(trace().status).toBe("idle");
    expect(page.asking()).toBe(0);
  });

  it("writes nothing while restoring", async () => {
    const storage = memoryStorage();
    await earlierVisit(storage);
    const before = storage.writes();
    await opened({ storage });
    expect(storage.writes()).toBe(before);
  });

  it.each([
    ["is no longer offered", { ...settings, providers: [{ ...settings.providers[0], models: [{ id: "m-1", name: "Model one" }] }] }],
    ["belongs to a provider that has no key now", { ...settings, providers: [{ ...settings.providers[0], key_present: false }] }],
  ] as [string, Settings][])("selects and marks no model when the remembered one %s (FR-037)", async (_name, from) => {
    const storage = memoryStorage();
    await earlierVisit(storage);
    const { workspace } = await opened({ storage, from });
    expect(workspace().selectedModelId).toBeNull();
    expect(workspace().lastUsedModelId).toBeNull();
    // The other two are restored all the same.
    expect(workspace().theme).toBe("light");
    expect(workspace().showToolCalls).toBe(false);
  });

  it("selects and marks no model on a first visit", async () => {
    const { workspace } = await opened({ storage: memoryStorage() });
    expect(workspace().selectedModelId).toBeNull();
    expect(workspace().lastUsedModelId).toBeNull();
  });
});

describe("when the browser's storage cannot be used", () => {
  const blocked: PreferenceStorage = {
    getItem: () => {
      throw new Error("storage is blocked");
    },
    setItem: () => {
      throw new Error("storage is blocked");
    },
  };
  /** Reads, and refuses every write: full, or read-only. */
  const full = (text: string): PreferenceStorage => ({
    getItem: () => text,
    setItem: () => {
      throw new Error("the quota is used up");
    },
  });

  it.each<[string, PreferenceStorage | null]>([
    ["there is none", null],
    ["it throws on every use", blocked],
    ["it holds something unreadable", memoryStorage("{not json")],
    ["it holds something of another shape", memoryStorage(JSON.stringify(["light", false, "m-2"]))],
    ["it holds values of the wrong types", memoryStorage(JSON.stringify({ theme: 3, showToolCalls: "no", lastModelId: 7 }))],
  ])("uses the configured defaults and shows no error when %s", async (_name, storage) => {
    const { workspace } = await opened({ storage });
    expect(workspace().settings.status).toBe("loaded");
    expect(workspace().theme).toBe(settings.default_theme);
    expect(workspace().showToolCalls).toBe(settings.default_show_tool_calls);
    expect(workspace().selectedModelId).toBeNull();
    expect(workspace().lastUsedModelId).toBeNull();
  });

  it("follows other defaults when the configuration has others", async () => {
    const from: Settings = { ...settings, default_theme: "light", default_show_tool_calls: false };
    const { workspace } = await opened({ storage: blocked, from });
    expect(workspace().theme).toBe("light");
    expect(workspace().showToolCalls).toBe(false);
  });

  it.each<[string, PreferenceStorage | null]>([
    ["there is none", null],
    ["it throws on every use", blocked],
    ["it cannot be written", full(JSON.stringify({ theme: "light" }))],
  ])("still does everything for this visit when %s: only the remembering is lost", async (_name, storage) => {
    const context = await opened({ storage });
    context.controller.setTheme("light");
    context.controller.setTheme("dark");
    context.controller.setShowToolCalls(false);
    await context.ready("m-2");
    await context.traced();
    await context.download();

    expect(context.workspace().theme).toBe("dark");
    expect(context.workspace().showToolCalls).toBe(false);
    expect(context.workspace().lastUsedModelId).toBe("m-2");
    expect(context.workspace().downloaded).toBe(true);
    // No error of any kind is held for the screen to show.
    expect(context.workspace().upload.status).toBe("idle");
    expect(context.workspace().traceStart).toEqual({ status: "idle" });
    expect(context.workspace().download).toEqual({ status: "idle" });
  });
});

describe("the leave confirmation (FR-097)", () => {
  it("is not registered when the page opens, nor with a map, a confirmed grid or a model selected", async () => {
    const context = await opened();
    expect(context.page.asking()).toBe(0);
    await context.loadMap();
    expect(context.page.asking()).toBe(0);
    await context.confirmGrid();
    context.controller.selectModel("m-1");
    expect(context.page.asking()).toBe(0);
    expect(context.page.leave().asked).toBe(false);
    expect(context.page.log()).toEqual([]);
  });

  it("is not registered while the start of a trace is awaited: nothing would be lost yet", async () => {
    const context = await opened();
    await context.ready();
    void context.controller.startTrace();
    expect(context.workspace().traceStart).toEqual({ status: "starting" });
    expect(context.page.asking()).toBe(0);
  });

  it("is registered while a trace runs, once, and asks the browser to confirm leaving", async () => {
    const context = await opened();
    await context.ready();
    await context.start();
    expect(context.page.asking()).toBe(1);
    context.play(recorded("completed").slice(0, 5));
    expect(context.page.asking()).toBe(1);
    expect(context.page.log()).toEqual(["add beforeunload"]);

    const { asked, event } = context.page.leave();
    expect(asked).toBe(true);
    // Both ways a browser is asked: the standard one, and the one older browsers read.
    expect(event.prevented).toBe(true);
    expect(event.returnValue).toBe("");
  });

  it("stays after a completed trace whose result is not downloaded, and is removed by the download", async () => {
    const context = await opened();
    await context.ready();
    await context.traced();
    expect(context.page.asking()).toBe(1);
    expect(context.page.leave().asked).toBe(true);

    await context.download();
    expect(context.workspace().downloaded).toBe(true);
    expect(context.page.asking()).toBe(0);
    expect(context.page.leave().asked).toBe(false);
    expect(context.page.log()).toEqual(["add beforeunload", "remove beforeunload"]);
  });

  it.each(["cancelled", "failed", "capped"] as const)(
    "stays after a trace that ended as %s with geometry placed, until that is downloaded",
    async (name) => {
      const context = await opened();
      await context.ready();
      await context.traced(name);
      expect(context.page.asking()).toBe(1);
      await context.download();
      expect(context.page.asking()).toBe(0);
    },
  );

  it.each(["cancelled", "failed", "capped"] as const)(
    "is removed when a trace ends as %s with nothing placed: there is nothing to lose",
    async (name) => {
      const context = await opened();
      await context.ready();
      await context.tracedWithNothing(name);
      expect(context.page.asking()).toBe(0);
      expect(context.page.log()).toEqual(["add beforeunload", "remove beforeunload"]);
    },
  );

  it("stays when a download fails: the result is still not downloaded", async () => {
    const context = await opened();
    await context.ready();
    await context.traced();
    await context.download({ outcome: "problem", problem: { kind: "export_unavailable", message: "No file." } });
    expect(context.workspace().downloaded).toBe(false);
    expect(context.page.asking()).toBe(1);
  });

  it("is removed when the map is replaced after the user confirmed losing the result", async () => {
    const context = await opened();
    await context.ready();
    await context.traced();
    void context.controller.loadMap(new File(["other"], "attic.f1"));
    expect(context.workspace().pendingConfirmation).not.toBeNull();
    // Still asked for while the question is open.
    expect(context.page.asking()).toBe(1);
    const replaced = context.controller.answerConfirmation(true);
    context.answerMap("attic.f1", "map-2");
    await replaced;
    expect(context.workspace().map?.details.map_id).toBe("map-2");
    expect(context.page.asking()).toBe(0);
  });

  it("is registered again by the next trace, and never twice", async () => {
    const context = await opened();
    await context.ready();
    await context.traced();
    await context.download();
    expect(context.page.asking()).toBe(0);

    await context.start();
    expect(context.page.asking()).toBe(1);
    context.play(recorded("completed"));
    expect(context.page.asking()).toBe(1);
    expect(context.page.log()).toEqual(["add beforeunload", "remove beforeunload", "add beforeunload"]);
  });

  it("is left out where there is no page to register it on, and nothing else is affected", async () => {
    // This file runs outside a browser: with no `leave` given there is no window either.
    expect("window" in globalThis).toBe(false);
    const starts: ((answer: Result<TraceStarted>) => void)[] = [];
    const base = await opened();
    const controller = createController({
      client: {
        getSettings: () => Promise.resolve({ outcome: "ok", body: settings }),
        submitMap: () => Promise.resolve({ outcome: "ok", body: details }),
        getGridProposal: () => Promise.resolve({ outcome: "ok", body: { available: false, reason: "none" } }),
        confirmGrid: () => Promise.resolve({ outcome: "ok", body: grid }),
        startTrace: () => new Promise((resolve) => starts.push(resolve)),
        openEventStream: () => ({ close: () => {} }),
      } as unknown as WorkspaceClient,
      storage: null,
      document: { documentElement: { setAttribute: () => {}, removeAttribute: () => {}, offsetWidth: 0 } },
      objectUrls: { createObjectURL: () => "blob:made", revokeObjectURL: () => {} },
      requestFrame: () => {},
    });
    await controller.start();
    await controller.loadMap(new File(["map"], details.file_name));
    controller.setColumns("12");
    await controller.confirmGrid();
    controller.selectModel("m-1");
    const started = controller.startTrace();
    starts[0]?.({ outcome: "ok", body: { trace_id: TRACE_ID, events_url: "/somewhere" } });
    await started;
    expect(controller.getState().trace.status).toBe("running");
    expect(base.page.asking()).toBe(0);
  });

  it("does not depend on the preferences: it is the same with no storage and with one", async () => {
    for (const storage of [null, memoryStorage()]) {
      const context = await opened({ storage });
      await context.ready();
      await context.start();
      expect(context.page.asking()).toBe(1);
    }
  });
});
