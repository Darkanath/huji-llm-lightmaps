import { describe, expect, it } from "vitest";

import type {
  ConfirmedGrid,
  GridProposal,
  MapDetails,
  Problem,
  Settings,
} from "../contract/generated/api";
import type { TraceEvent } from "../contract/generated/events";
import type { Preferences } from "../preferences/preferences";
import { idleTrace, reduceTrace, type TraceState, type TraceStatus } from "../trace/machine";
import {
  exportState,
  incompleteCause,
  initialWorkspace,
  leaveConfirmationNeeded,
  reduceWorkspace,
  resultNotDownloaded,
  startTraceAvailability,
  type PendingConfirmation,
  type WorkspaceAction,
  type WorkspaceState,
} from "./state";

// ---------------------------------------------------------------------------------------
// Values the tests work with. Every name and number here is the test's own.
// ---------------------------------------------------------------------------------------

const settings: Settings = {
  contract_version: "1.0.0",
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
    {
      id: "p-keyed",
      name: "Keyed",
      key_present: true,
      models: [
        { id: "m-1", name: "Model one" },
        { id: "m-2", name: "Model two" },
      ],
    },
    { id: "p-keyless", name: "Keyless", key_present: false, models: [{ id: "m-3", name: "Model three" }] },
  ],
};

const nothingRemembered: Preferences = { lastModelId: null, showToolCalls: null, theme: null, segmentMap: null };

const details: MapDetails = {
  map_id: "map-1",
  file_name: "cellar.f1",
  width_px: 1000,
  height_px: 800,
  format: "f-1",
};
const otherDetails: MapDetails = { ...details, map_id: "map-2", file_name: "attic.f1" };

const file = new File(["one"], details.file_name);
const otherFile = new File(["two"], otherDetails.file_name);

/** A grid that needs no crop: the working size is the size of the map. */
const exactGrid: ConfirmedGrid = {
  columns: 10,
  rows: 8,
  cell_size_px: 100,
  crop_right_px: 0,
  crop_bottom_px: 0,
  working_width_px: 1000,
  working_height_px: 800,
  working_image_url: null,
};

/** A grid with a crop: the working size is smaller than the map. */
const croppedGrid: ConfirmedGrid = {
  columns: 30,
  rows: 24,
  cell_size_px: 33,
  crop_right_px: 10,
  crop_bottom_px: 8,
  working_width_px: 990,
  working_height_px: 792,
  working_image_url: "working-image",
};

const available: GridProposal = { available: true, source: "detected", columns: 20 };
const unavailable: GridProposal = { available: false, reason: "No grid could be proposed." };

const problem: Problem = {
  kind: "file_too_large",
  message: "The file is too large.",
  limit: { name: "max_file_size_bytes", value: 1000 },
};

// ---------------------------------------------------------------------------------------
// Trace states, made with the trace machine itself.
// ---------------------------------------------------------------------------------------

const traceId = "trace-1";
const counts = { walls: 0, portals: 0, lights: 0 };

function ending(status: Exclude<TraceStatus, "idle" | "running">, seq: number): TraceEvent {
  const common = { trace_id: traceId, seq, counts };
  switch (status) {
    case "completed":
      return {
        ...common,
        type: "completed",
        elapsed_seconds: 1,
        cost: { amount: 0, currency: "XXX" },
        model: { id: "m-1", name: "Model one" },
      };
    case "cancelled":
      return { ...common, type: "cancelled" };
    case "failed":
      return { ...common, type: "failed", reason_kind: "k", reason: "It failed." };
    case "capped":
      return {
        ...common,
        type: "capped",
        reason: "It was stopped.",
        elapsed_seconds: 1,
        cost: { amount: 0, currency: "XXX" },
      };
  }
}

/** A trace in the given state that has placed the given number of items. */
function traceIn(status: TraceStatus, items: number): TraceState {
  if (status === "idle") return idleTrace;
  let trace = reduceTrace(idleTrace, {
    kind: "started",
    traceId,
    model: { id: "m-1", name: "Model one" },
    columns: 10,
    rows: 8,
  });
  for (let seq = 1; seq <= items; seq += 1) {
    trace = reduceTrace(trace, {
      kind: "event",
      event: {
        type: "wall_placed",
        trace_id: traceId,
        seq,
        id: `w-${seq}`,
        a: { x: 0, y: 0 },
        b: { x: 1, y: 0 },
      },
    });
  }
  if (status !== "running") {
    trace = reduceTrace(trace, { kind: "event", event: ending(status, items + 1) });
  }
  expect(trace.status).toBe(status);
  return trace;
}

const ENDED = ["completed", "cancelled", "failed", "capped"] as const;
const STARTED = ["running", ...ENDED] as const;

// ---------------------------------------------------------------------------------------
// Workspace states, made with the reducer itself.
// ---------------------------------------------------------------------------------------

function run(
  state: WorkspaceState,
  actions: readonly WorkspaceAction[],
  trace: TraceState = idleTrace,
): WorkspaceState {
  return actions.reduce((current, action) => reduceWorkspace(current, action, trace), state);
}

const settingsLoaded: WorkspaceAction = {
  type: "settings_loaded",
  settings,
  preferences: nothingRemembered,
};
const mapLoaded: WorkspaceAction = { type: "map_loaded", file, objectUrl: "blob:one", details };
const otherMapLoaded: WorkspaceAction = {
  type: "map_loaded",
  file: otherFile,
  objectUrl: "blob:two",
  details: otherDetails,
};

const fresh = initialWorkspace();
const ready = run(fresh, [{ type: "settings_requested" }, settingsLoaded]);
const withMap = run(ready, [{ type: "upload_started", fileName: details.file_name }, mapLoaded]);
const withGrid = run(withMap, [
  { type: "columns_typed", text: "10" },
  { type: "grid_confirmed", grid: exactGrid },
]);
/** A map, a confirmed grid and a selected model: what a trace needs. */
const prepared = run(withGrid, [{ type: "model_selected", modelId: "m-1" }]);

const FIELDS = [
  "settings",
  "map",
  "upload",
  "proposal",
  "columnsInput",
  "cropConsent",
  "grid",
  "gridConfirmation",
  "traceStart",
  "traceCancel",
  "selectedModelId",
  "lastUsedModelId",
  "showToolCalls",
  "segmentMap",
  "theme",
  "openStep",
  "tracingOpen",
  "drawerOpen",
  "layers",
  "view",
  "downloaded",
  "download",
  "pendingConfirmation",
] as const;

/** The names of the fields that differ between two states. */
function changed(before: WorkspaceState, after: WorkspaceState): string[] {
  return FIELDS.filter((field) => before[field] !== after[field]);
}

// ---------------------------------------------------------------------------------------

describe("the workspace state", () => {
  it("holds exactly the fields of the data model", () => {
    expect(Object.keys(fresh).sort()).toEqual([...FIELDS].sort());
  });

  it("starts with nothing loaded, the first step open and nothing awaiting an answer", () => {
    expect(fresh).toEqual({
      settings: { status: "not_loaded" },
      map: null,
      upload: { status: "idle" },
      proposal: { status: "none" },
      columnsInput: "",
      cropConsent: false,
      grid: null,
      gridConfirmation: { status: "idle" },
      traceStart: { status: "idle" },
      traceCancel: { status: "idle" },
      selectedModelId: null,
      lastUsedModelId: null,
      showToolCalls: null,
      segmentMap: false,
      theme: null,
      openStep: 1,
      tracingOpen: true,
      drawerOpen: false,
      layers: { grid: true, geometry: true },
      view: { mode: "fit" },
      downloaded: false,
      download: { status: "idle" },
      pendingConfirmation: null,
    });
  });

  it("returns the same state for an action that changes nothing", () => {
    expect(reduceWorkspace(withMap, { type: "columns_typed", text: "" }, idleTrace)).toBe(withMap);
    expect(reduceWorkspace(withMap, { type: "step_opened", step: 2 }, idleTrace)).toBe(withMap);
    expect(reduceWorkspace(withMap, { type: "drawer_opened" }, idleTrace)).toBe(withMap);
    expect(reduceWorkspace(withMap, { type: "grid_unconfirmed" }, idleTrace)).toBe(withMap);
  });

  it("never changes the state it is given", () => {
    const before = structuredClone({ ...prepared, map: null });
    const given = { ...prepared, map: null };
    run(given, [
      { type: "columns_typed", text: "12" },
      { type: "layer_switched", layer: "grid", shown: false },
      { type: "view_changed", zoomPercent: 200, centre: { x: 1, y: 2 } },
      { type: "trace_started" },
    ]);
    expect(given).toEqual(before);
  });
});

describe("settings", () => {
  it("are loading once requested", () => {
    const state = reduceWorkspace(fresh, { type: "settings_requested" }, idleTrace);
    expect(state.settings).toEqual({ status: "loading" });
  });

  it("are held as received once loaded", () => {
    expect(ready.settings).toEqual({ status: "loaded", settings });
  });

  it("can fail, and be requested again", () => {
    const failed = run(fresh, [{ type: "settings_requested" }, { type: "settings_failed" }]);
    expect(failed.settings).toEqual({ status: "failed" });
    const retried = reduceWorkspace(failed, { type: "settings_requested" }, idleTrace);
    expect(retried.settings).toEqual({ status: "loading" });
    expect(reduceWorkspace(retried, settingsLoaded, idleTrace).settings.status).toBe("loaded");
  });

  it("of a version the screen cannot work with name both versions", () => {
    const state = run(fresh, [
      { type: "settings_requested" },
      { type: "settings_unsupported", supported: "1.2.0", reported: "2.0.0" },
    ]);
    expect(state.settings).toEqual({
      status: "unsupported_version",
      supported: "1.2.0",
      reported: "2.0.0",
    });
  });

  const beforeLoaded: [string, WorkspaceState][] = [
    ["not loaded", fresh],
    ["loading", run(fresh, [{ type: "settings_requested" }])],
    ["failed", run(fresh, [{ type: "settings_requested" }, { type: "settings_failed" }])],
    [
      "unsupported version",
      run(fresh, [{ type: "settings_unsupported", supported: "1.2.0", reported: "2.0.0" }]),
    ],
  ];

  it.each(beforeLoaded)("when %s, nothing else is available", (_name, state) => {
    const actions: WorkspaceAction[] = [
      { type: "upload_started", fileName: details.file_name },
      { type: "upload_rejected", fileName: details.file_name, problem },
      mapLoaded,
      { type: "columns_typed", text: "10" },
      { type: "crop_consent_changed", consent: true },
      { type: "grid_confirmed", grid: exactGrid },
      { type: "model_selected", modelId: "m-1" },
      { type: "show_tool_calls_changed", show: false },
      { type: "step_opened", step: 3 },
      { type: "layer_switched", layer: "grid", shown: false },
      { type: "view_changed", zoomPercent: 200, centre: { x: 1, y: 2 } },
      { type: "trace_started" },
      { type: "download_started" },
    ];
    for (const action of actions) {
      expect(reduceWorkspace(state, action, idleTrace)).toBe(state);
    }
  });
});

describe("theme and tool-call display", () => {
  it("come from the settings defaults when nothing is remembered", () => {
    for (const theme of ["dark", "light"] as const) {
      for (const show of [true, false]) {
        const state = reduceWorkspace(
          fresh,
          {
            type: "settings_loaded",
            settings: { ...settings, default_theme: theme, default_show_tool_calls: show },
            preferences: nothingRemembered,
          },
          idleTrace,
        );
        expect(state.theme).toBe(theme);
        expect(state.showToolCalls).toBe(show);
      }
    }
  });

  it("come from the preferences when remembered, whatever the defaults", () => {
    const state = reduceWorkspace(
      fresh,
      {
        type: "settings_loaded",
        settings,
        preferences: { lastModelId: null, showToolCalls: false, theme: "light", segmentMap: null },
      },
      idleTrace,
    );
    expect(state.theme).toBe("light");
    expect(state.showToolCalls).toBe(false);
  });

  it("are the remembered ones from the start, before the settings are loaded", () => {
    const state = initialWorkspace({ lastModelId: "m-1", showToolCalls: false, theme: "light", segmentMap: null });
    expect(state.theme).toBe("light");
    expect(state.showToolCalls).toBe(false);
    // The model waits for the settings: only they say whether it is still offered.
    expect(state.selectedModelId).toBeNull();
  });

  it("keep a theme the user chose while the settings were loading", () => {
    const state = run(fresh, [
      { type: "settings_requested" },
      { type: "theme_changed", theme: "light" },
      settingsLoaded,
    ]);
    expect(state.theme).toBe("light");
  });

  it("change when the user changes them, and nothing else does", () => {
    const light = reduceWorkspace(prepared, { type: "theme_changed", theme: "light" }, idleTrace);
    expect(light.theme).toBe("light");
    expect(changed(prepared, light)).toEqual(["theme"]);

    const hidden = reduceWorkspace(
      prepared,
      { type: "show_tool_calls_changed", show: false },
      traceIn("running", 1),
    );
    expect(hidden.showToolCalls).toBe(false);
    expect(changed(prepared, hidden)).toEqual(["showToolCalls"]);
  });
});

describe("the selected model (FR-037)", () => {
  function loadedWith(lastModelId: string | null, from: Settings = settings): WorkspaceState {
    return reduceWorkspace(
      fresh,
      { type: "settings_loaded", settings: from, preferences: { ...nothingRemembered, lastModelId } },
      idleTrace,
    );
  }

  it("is the remembered one when it is still offered and its provider has a key", () => {
    expect(loadedWith("m-2").selectedModelId).toBe("m-2");
  });

  it("is none when nothing is remembered", () => {
    expect(loadedWith(null).selectedModelId).toBeNull();
  });

  it("is none when the remembered model is no longer offered", () => {
    expect(loadedWith("m-gone").selectedModelId).toBeNull();
  });

  it("is none when the provider of the remembered model has no key", () => {
    expect(loadedWith("m-3").selectedModelId).toBeNull();
  });

  describe("the model marked as last used (FR-037)", () => {
    it("is the remembered one when it is still offered and its provider has a key", () => {
      expect(loadedWith("m-2").lastUsedModelId).toBe("m-2");
    });

    it("is none on a first visit", () => {
      expect(loadedWith(null).lastUsedModelId).toBeNull();
      expect(fresh.lastUsedModelId).toBeNull();
    });

    it("is none when the remembered model is no longer offered, or its provider has no key", () => {
      expect(loadedWith("m-gone").lastUsedModelId).toBeNull();
      expect(loadedWith("m-3").lastUsedModelId).toBeNull();
    });

    it("is not known before the settings are: what is remembered may no longer be offered", () => {
      expect(initialWorkspace({ lastModelId: "m-2", showToolCalls: null, theme: null, segmentMap: null }).lastUsedModelId).toBeNull();
    });

    it("stays on that model when the user selects another", () => {
      const state = reduceWorkspace(loadedWith("m-2"), { type: "model_selected", modelId: "m-1" }, idleTrace);
      expect(state.selectedModelId).toBe("m-1");
      expect(state.lastUsedModelId).toBe("m-2");
    });

    it("moves to the model a trace was started with, and to nothing else", () => {
      const before = loadedWith("m-2");
      const used = reduceWorkspace(before, { type: "model_used", modelId: "m-1" }, idleTrace);
      expect(used.lastUsedModelId).toBe("m-1");
      expect(changed(before, used)).toEqual(["lastUsedModelId"]);
      // The same model again changes nothing.
      expect(reduceWorkspace(used, { type: "model_used", modelId: "m-1" }, idleTrace)).toBe(used);
    });

    it("is kept when the map is replaced and when the grid changes", () => {
      const used = reduceWorkspace(withMap, { type: "model_used", modelId: "m-1" }, idleTrace);
      const replaced = run(used, [{ type: "map_loaded", file: otherFile, objectUrl: "blob:other", details: otherDetails }]);
      expect(replaced.lastUsedModelId).toBe("m-1");
    });
  });

  it("becomes the model the user selects", () => {
    const state = reduceWorkspace(withMap, { type: "model_selected", modelId: "m-2" }, idleTrace);
    expect(state.selectedModelId).toBe("m-2");
    expect(changed(withMap, state)).toEqual(["selectedModelId"]);
  });

  it("cannot become a model that is not offered or whose provider has no key (FR-036)", () => {
    for (const modelId of ["m-3", "m-gone"]) {
      expect(reduceWorkspace(prepared, { type: "model_selected", modelId }, idleTrace)).toBe(prepared);
    }
  });

  it("is locked while a trace is running (FR-040)", () => {
    const state = reduceWorkspace(
      prepared,
      { type: "model_selected", modelId: "m-2" },
      traceIn("running", 0),
    );
    expect(state).toBe(prepared);
  });
});

describe("upload", () => {
  it("is sending once a file is sent", () => {
    const state = reduceWorkspace(
      ready,
      { type: "upload_started", fileName: details.file_name },
      idleTrace,
    );
    expect(state.upload).toEqual({ status: "sending", fileName: details.file_name });
    expect(changed(ready, state)).toEqual(["upload"]);
  });

  it("is idle again once the map is loaded", () => {
    expect(withMap.upload).toEqual({ status: "idle" });
  });

  it("a rejection holds the file name, the kind and the limit", () => {
    const state = run(ready, [
      { type: "upload_started", fileName: "big.f1" },
      { type: "upload_rejected", fileName: "big.f1", problem },
    ]);
    expect(state.upload).toEqual({ status: "rejected", fileName: "big.f1", problem });
    expect(state.upload.status === "rejected" && state.upload.problem.kind).toBe("file_too_large");
    expect(state.upload.status === "rejected" && state.upload.problem.limit).toEqual(problem.limit);
  });

  it("a rejection changes nothing else (FR-015)", () => {
    const trace = traceIn("completed", 2);
    const before = run(
      prepared,
      [
        { type: "trace_started" },
        { type: "trace_ended", status: "completed" },
        { type: "view_changed", zoomPercent: 200, centre: { x: 10, y: 20 } },
        { type: "layer_switched", layer: "geometry", shown: false },
        { type: "upload_started", fileName: "big.f1" },
      ],
      trace,
    );
    const after = reduceWorkspace(
      before,
      { type: "upload_rejected", fileName: "big.f1", problem },
      trace,
    );
    expect(changed(before, after)).toEqual(["upload"]);
    expect(after.map).toBe(before.map);
    expect(after.grid).toBe(exactGrid);
  });

  it("a rejection with no map loaded changes nothing else either", () => {
    const after = reduceWorkspace(
      ready,
      { type: "upload_rejected", fileName: "big.f1", problem },
      idleTrace,
    );
    expect(changed(ready, after)).toEqual(["upload"]);
    expect(after.map).toBeNull();
  });
});

describe("the map", () => {
  it("is held as the file, its object URL and the backend's details", () => {
    expect(withMap.map).toEqual({ file, objectUrl: "blob:one", details });
    expect(withMap.map?.file).toBe(file);
  });

  it("once loaded closes step 1, opens step 2 and opens the drawer (FR-016, FR-096)", () => {
    expect(ready.openStep).toBe(1);
    expect(ready.drawerOpen).toBe(false);
    expect(withMap.openStep).toBe(2);
    expect(withMap.drawerOpen).toBe(true);
  });

  it("when replaced clears the grid and everything said about the old map (FR-017)", () => {
    const before = run(
      prepared,
      [
        { type: "proposal_requested", mapId: details.map_id },
        { type: "proposal_received", mapId: details.map_id, proposal: available },
        { type: "crop_consent_changed", consent: true },
        { type: "trace_started" },
        { type: "trace_ended", status: "completed" },
        { type: "download_started" },
        { type: "download_succeeded" },
        { type: "view_changed", zoomPercent: 200, centre: { x: 10, y: 20 } },
        { type: "step_opened", step: 5 },
        { type: "drawer_closed" },
      ],
      traceIn("completed", 1),
    );
    const after = reduceWorkspace(before, otherMapLoaded, idleTrace);
    expect(after.map).toEqual({ file: otherFile, objectUrl: "blob:two", details: otherDetails });
    expect(after.grid).toBeNull();
    expect(after.columnsInput).toBe("");
    expect(after.cropConsent).toBe(false);
    expect(after.proposal).toEqual({ status: "none" });
    expect(after.downloaded).toBe(false);
    expect(after.download).toEqual({ status: "idle" });
    expect(after.view).toEqual({ mode: "fit" });
    expect(after.openStep).toBe(2);
    expect(after.drawerOpen).toBe(true);
  });

  it("when replaced keeps the model, the theme, the tool-call display and the layers", () => {
    const before = run(prepared, [{ type: "layer_switched", layer: "grid", shown: false }]);
    const after = reduceWorkspace(before, otherMapLoaded, idleTrace);
    expect(after.selectedModelId).toBe("m-1");
    expect(after.theme).toBe(before.theme);
    expect(after.showToolCalls).toBe(before.showToolCalls);
    expect(after.layers).toBe(before.layers);
    expect(after.settings).toBe(before.settings);
  });
});

describe("the steps", () => {
  it("2, 3 and 5 are unavailable until a map is loaded (FR-004)", () => {
    for (const step of [2, 3, 5] as const) {
      expect(reduceWorkspace(ready, { type: "step_opened", step }, idleTrace)).toBe(ready);
    }
  });

  it("can each be opened at will once a map is loaded, one at a time (FR-002, FR-004)", () => {
    for (const step of [1, 2, 3, 5] as const) {
      const state = reduceWorkspace(withMap, { type: "step_opened", step }, idleTrace);
      expect(state.openStep).toBe(step);
      expect(changed(withMap, state)).toEqual(step === withMap.openStep ? [] : ["openStep"]);
    }
  });
});

describe("the proposal", () => {
  const requested: WorkspaceAction = { type: "proposal_requested", mapId: details.map_id };
  const received: WorkspaceAction = {
    type: "proposal_received",
    mapId: details.map_id,
    proposal: available,
  };

  it("is none after a map is loaded, and waiting once requested", () => {
    expect(withMap.proposal).toEqual({ status: "none" });
    expect(run(withMap, [requested]).proposal).toEqual({ status: "waiting" });
  });

  it("when available holds its source and columns and fills the empty columns field (FR-020)", () => {
    const state = run(withMap, [requested, received]);
    expect(state.proposal).toEqual({ status: "available", source: "detected", columns: 20 });
    expect(state.columnsInput).toBe("20");
  });

  it("is never a confirmed grid (FR-030)", () => {
    expect(run(withMap, [requested, received]).grid).toBeNull();
  });

  it("when not available holds the reason and leaves the columns field alone", () => {
    const state = run(withMap, [
      requested,
      { type: "proposal_received", mapId: details.map_id, proposal: unavailable },
    ]);
    expect(state.proposal).toEqual({ status: "not_available", reason: "No grid could be proposed." });
    expect(state.columnsInput).toBe("");
  });

  it("is failed with the map to be loaded again when the backend no longer has the map", () => {
    const state = run(withMap, [requested, { type: "proposal_failed", mapId: details.map_id, loadMapAgain: true }]);
    expect(state.proposal).toEqual({ status: "failed", loadMapAgain: true });
    expect(changed(withMap, state)).toEqual(["proposal"]);
    // Said only when it is so.
    const plain = run(withMap, [requested, { type: "proposal_failed", mapId: details.map_id, loadMapAgain: false }]);
    expect(plain.proposal).toEqual({ status: "failed" });
  });

  it("is failed when the request for it fails, which is not the same as none (FR-066)", () => {
    const state = run(withMap, [requested, { type: "proposal_failed", mapId: details.map_id }]);
    expect(state.proposal).toEqual({ status: "failed" });
    expect(state.columnsInput).toBe("");
    expect(changed(withMap, state)).toEqual(["proposal"]);
  });

  it("a failed one goes with its map", () => {
    const state = run(withMap, [
      requested,
      { type: "proposal_failed", mapId: details.map_id },
      otherMapLoaded,
    ]);
    expect(state.proposal).toEqual({ status: "none" });
  });

  it("never replaces typed text (FR-031)", () => {
    const typed = run(withMap, [
      requested,
      { type: "columns_typed", text: "30" },
      { type: "crop_consent_changed", consent: true },
    ]);
    const state = reduceWorkspace(typed, received, idleTrace);
    expect(state.columnsInput).toBe("30");
    expect(state.cropConsent).toBe(true);
    // The proposal itself is still shown.
    expect(state.proposal).toEqual({ status: "available", source: "detected", columns: 20 });
    expect(changed(typed, state)).toEqual(["proposal"]);
  });

  it("never replaces typed text that is not a number", () => {
    const typed = run(withMap, [requested, { type: "columns_typed", text: "abc" }]);
    expect(reduceWorkspace(typed, received, idleTrace).columnsInput).toBe("abc");
  });

  it("never replaces a confirmed grid or its columns (FR-031)", () => {
    const state = run(withGrid, [requested, received]);
    expect(state.grid).toBe(exactGrid);
    expect(state.columnsInput).toBe("10");
  });

  it("that arrives late, for a map since replaced, is ignored", () => {
    const replaced = run(withMap, [requested, otherMapLoaded]);
    expect(reduceWorkspace(replaced, received, idleTrace)).toBe(replaced);
    expect(
      reduceWorkspace(replaced, { type: "proposal_failed", mapId: details.map_id }, idleTrace),
    ).toBe(replaced);
    expect(reduceWorkspace(replaced, requested, idleTrace)).toBe(replaced);
  });
});

describe("the columns field and the crop consent", () => {
  it("the field holds the text as typed, whatever it is", () => {
    for (const text of ["12", " 12 ", "abc", "2.5", ""]) {
      const state = run(withMap, [
        { type: "columns_typed", text: "7" },
        { type: "columns_typed", text },
      ]);
      expect(state.columnsInput).toBe(text);
    }
  });

  it("the consent is what the user last said", () => {
    const given = run(withMap, [
      { type: "columns_typed", text: "30" },
      { type: "crop_consent_changed", consent: true },
    ]);
    expect(given.cropConsent).toBe(true);
    const withdrawn = reduceWorkspace(given, { type: "crop_consent_changed", consent: false }, idleTrace);
    expect(withdrawn.cropConsent).toBe(false);
  });

  it("cropConsent is cleared when columnsInput changes", () => {
    const consented = run(withMap, [
      { type: "columns_typed", text: "30" },
      { type: "crop_consent_changed", consent: true },
    ]);
    const state = reduceWorkspace(consented, { type: "columns_typed", text: "31" }, idleTrace);
    expect(state.columnsInput).toBe("31");
    expect(state.cropConsent).toBe(false);
  });

  it("cropConsent is cleared when a proposal fills the field", () => {
    const consented = run(withMap, [{ type: "crop_consent_changed", consent: true }]);
    const state = reduceWorkspace(
      consented,
      { type: "proposal_received", mapId: details.map_id, proposal: available },
      idleTrace,
    );
    expect(state.columnsInput).toBe("20");
    expect(state.cropConsent).toBe(false);
  });

  it("cropConsent is kept when the same text is given again", () => {
    const consented = run(withMap, [
      { type: "columns_typed", text: "30" },
      { type: "crop_consent_changed", consent: true },
    ]);
    expect(reduceWorkspace(consented, { type: "columns_typed", text: "30" }, idleTrace)).toBe(consented);
  });
});

describe("the grid", () => {
  it("is set only from the backend's answer", () => {
    const typed = run(withMap, [
      { type: "columns_typed", text: "10" },
      { type: "crop_consent_changed", consent: true },
      { type: "proposal_received", mapId: details.map_id, proposal: available },
    ]);
    expect(typed.grid).toBeNull();
    const confirmed = reduceWorkspace(typed, { type: "grid_confirmed", grid: exactGrid }, idleTrace);
    expect(confirmed.grid).toBe(exactGrid);
  });

  it("returns to unconfirmed when a confirmed grid is changed (FR-033)", () => {
    const state = reduceWorkspace(withGrid, { type: "grid_unconfirmed" }, idleTrace);
    expect(state.grid).toBeNull();
    expect(state.columnsInput).toBe("10");
  });

  it("when confirmed or unconfirmed, forgets the download of the result it ends", () => {
    const downloaded = run(
      prepared,
      [
        { type: "trace_started" },
        { type: "trace_ended", status: "completed" },
        { type: "download_started" },
        { type: "download_succeeded" },
      ],
      traceIn("completed", 1),
    );
    expect(downloaded.downloaded).toBe(true);
    expect(run(downloaded, [{ type: "grid_unconfirmed" }]).downloaded).toBe(false);
    expect(run(downloaded, [{ type: "grid_confirmed", grid: croppedGrid }]).downloaded).toBe(false);
  });
});

describe("the confirmation of a grid (FR-065, FR-066)", () => {
  const typed = run(withMap, [{ type: "columns_typed", text: "10" }]);
  const started: WorkspaceAction = { type: "grid_confirmation_started" };
  const refusal: Problem = { kind: "crop_too_large", message: "Too large a crop.", nearest_columns: 9 };
  const refusedAction: WorkspaceAction = { type: "grid_confirmation_refused", problem: refusal };
  const confirming = run(typed, [started]);
  const refused = run(confirming, [refusedAction]);

  it("is idle until it is asked for, and after a map is loaded", () => {
    expect(withMap.gridConfirmation).toEqual({ status: "idle" });
    expect(run(confirming, [otherMapLoaded]).gridConfirmation).toEqual({ status: "idle" });
    expect(run(refused, [otherMapLoaded]).gridConfirmation).toEqual({ status: "idle" });
  });

  it("is confirming while the answer is awaited, and nothing else changes", () => {
    expect(confirming.gridConfirmation).toEqual({ status: "confirming" });
    expect(changed(typed, confirming)).toEqual(["gridConfirmation"]);
  });

  it("is not started with no map, or with a grid already confirmed", () => {
    expect(reduceWorkspace(ready, started, idleTrace)).toBe(ready);
    expect(reduceWorkspace(withGrid, started, idleTrace)).toBe(withGrid);
  });

  it("holds the backend's refusal, and the grid stays unconfirmed", () => {
    expect(refused.gridConfirmation).toEqual({ status: "refused", problem: refusal });
    expect(refused.grid).toBeNull();
    expect(changed(confirming, refused)).toEqual(["gridConfirmation"]);
  });

  it("takes a refusal only while an answer is awaited", () => {
    expect(reduceWorkspace(typed, refusedAction, idleTrace)).toBe(typed);
  });

  it("can be asked for again after a refusal", () => {
    expect(run(refused, [started]).gridConfirmation).toEqual({ status: "confirming" });
  });

  it("a refusal is cleared by the next change of the field or of the consent", () => {
    expect(run(refused, [{ type: "columns_typed", text: "9" }]).gridConfirmation).toEqual({ status: "idle" });
    expect(run(refused, [{ type: "crop_consent_changed", consent: true }]).gridConfirmation).toEqual({
      status: "idle",
    });
  });

  it("a change of the field or of the consent while it is awaited abandons it", () => {
    expect(run(confirming, [{ type: "columns_typed", text: "9" }]).gridConfirmation).toEqual({ status: "idle" });
    expect(run(confirming, [{ type: "crop_consent_changed", consent: true }]).gridConfirmation).toEqual({
      status: "idle",
    });
  });

  it("the same text or the same consent given again changes nothing", () => {
    expect(reduceWorkspace(refused, { type: "columns_typed", text: "10" }, idleTrace)).toBe(refused);
    expect(reduceWorkspace(refused, { type: "crop_consent_changed", consent: false }, idleTrace)).toBe(refused);
  });

  it("is idle once the grid is confirmed", () => {
    const state = run(confirming, [{ type: "grid_confirmed", grid: exactGrid }]);
    expect(state.grid).toBe(exactGrid);
    expect(state.gridConfirmation).toEqual({ status: "idle" });
  });
});

describe("the view", () => {
  const moved: WorkspaceAction = { type: "view_changed", zoomPercent: 250, centre: { x: 400, y: 300 } };

  it("holds the zoom and the centre the user set", () => {
    const state = reduceWorkspace(withMap, moved, idleTrace);
    expect(state.view).toEqual({ mode: "manual", zoomPercent: 250, centre: { x: 400, y: 300 } });
    expect(changed(withMap, state)).toEqual(["view"]);
  });

  it("returns to fit when asked", () => {
    expect(run(withMap, [moved, { type: "view_fitted" }]).view).toEqual({ mode: "fit" });
  });

  it("is reset to fit when the map changes", () => {
    expect(run(withMap, [moved, otherMapLoaded]).view).toEqual({ mode: "fit" });
  });

  it("is reset to fit when the working size changes (FR-027)", () => {
    const cropped = run(withMap, [moved, { type: "grid_confirmed", grid: croppedGrid }]);
    expect(cropped.view).toEqual({ mode: "fit" });
    // And back, when the crop is given up.
    expect(run(cropped, [moved, { type: "grid_unconfirmed" }]).view).toEqual({ mode: "fit" });
  });

  it("is kept when a grid is confirmed or changed without the working size changing", () => {
    const confirmed = run(withMap, [moved, { type: "grid_confirmed", grid: exactGrid }]);
    expect(confirmed.view).toEqual({ mode: "manual", zoomPercent: 250, centre: { x: 400, y: 300 } });
    expect(run(confirmed, [{ type: "grid_unconfirmed" }]).view).toBe(confirmed.view);
  });

  it("is kept by everything that is not about the map or the grid", () => {
    const state = run(
      reduceWorkspace(prepared, moved, idleTrace),
      [
        { type: "columns_typed", text: "11" },
        { type: "step_opened", step: 3 },
        { type: "trace_started" },
        { type: "trace_ended", status: "completed" },
      ],
      traceIn("completed", 1),
    );
    expect(state.view).toEqual({ mode: "manual", zoomPercent: 250, centre: { x: 400, y: 300 } });
  });
});

describe("the layers", () => {
  it("are the two switches of the map header, each on its own", () => {
    const gridHidden = reduceWorkspace(
      withMap,
      { type: "layer_switched", layer: "grid", shown: false },
      idleTrace,
    );
    expect(gridHidden.layers).toEqual({ grid: false, geometry: true });
    const bothHidden = reduceWorkspace(
      gridHidden,
      { type: "layer_switched", layer: "geometry", shown: false },
      idleTrace,
    );
    expect(bothHidden.layers).toEqual({ grid: false, geometry: false });
    const gridShown = reduceWorkspace(
      bothHidden,
      { type: "layer_switched", layer: "grid", shown: true },
      idleTrace,
    );
    expect(gridShown.layers).toEqual({ grid: true, geometry: false });
    expect(changed(bothHidden, gridShown)).toEqual(["layers"]);
  });
});

describe("the drawer (FR-095, FR-096)", () => {
  it("opens and closes on request, before the settings are loaded too", () => {
    const open = reduceWorkspace(fresh, { type: "drawer_opened" }, idleTrace);
    expect(open.drawerOpen).toBe(true);
    expect(reduceWorkspace(open, { type: "drawer_closed" }, idleTrace).drawerOpen).toBe(false);
  });

  it("is closed by Start trace", () => {
    expect(prepared.drawerOpen).toBe(true);
    const state = reduceWorkspace(prepared, { type: "trace_started" }, idleTrace);
    expect(state.drawerOpen).toBe(false);
  });

  it("a trace that starts opens no step: the Model step stays open, and Tracing, step 4, as it was", () => {
    const before = run(prepared, [{ type: "step_opened", step: 3 }]);
    const state = reduceWorkspace(before, { type: "trace_started" }, idleTrace);
    expect(state.openStep).toBe(3);
    expect(state.tracingOpen).toBe(before.tracingOpen);
  });

  it("a trace that completes opens Export, step 5, and leaves Tracing, step 4, as it was", () => {
    const running = run(prepared, [{ type: "step_opened", step: 3 }, { type: "trace_started" }]);
    const state = reduceWorkspace(running, { type: "trace_ended", status: "completed" }, traceIn("completed", 1));
    expect(state.openStep).toBe(5);
    expect(state.tracingOpen).toBe(running.tracingOpen);
  });

  it("opens by itself, with the Export step, when a trace completes (FR-046)", () => {
    const running = run(prepared, [{ type: "step_opened", step: 3 }, { type: "trace_started" }]);
    const state = reduceWorkspace(
      running,
      { type: "trace_ended", status: "completed" },
      traceIn("completed", 1),
    );
    expect(state.openStep).toBe(5);
    expect(state.drawerOpen).toBe(true);
  });

  it.each(["cancelled", "failed", "capped"] as const)(
    "opens by itself, on the step that was open, when a trace ends %s (FR-096)",
    (status) => {
      const running = run(prepared, [{ type: "step_opened", step: 3 }, { type: "trace_started" }]);
      expect(running.drawerOpen).toBe(false);
      const state = reduceWorkspace(running, { type: "trace_ended", status }, traceIn(status, 1));
      expect(state.openStep).toBe(3);
      expect(state.drawerOpen).toBe(true);
    },
  );

  it.each(["cancelled", "failed", "capped"] as const)(
    "opens when a trace ends %s having placed nothing, too",
    (status) => {
      const running = run(prepared, [{ type: "step_opened", step: 3 }, { type: "trace_started" }]);
      const state = reduceWorkspace(running, { type: "trace_ended", status }, traceIn(status, 0));
      expect(state.openStep).toBe(3);
      expect(state.drawerOpen).toBe(true);
    },
  );
});

describe("the download", () => {
  const ended = run(
    prepared,
    [{ type: "trace_started" }, { type: "trace_ended", status: "completed" }],
    traceIn("completed", 1),
  );
  const trace = traceIn("completed", 1);

  it("is in progress once started", () => {
    const state = reduceWorkspace(ended, { type: "download_started" }, trace);
    expect(state.download).toEqual({ status: "in_progress" });
    expect(state.downloaded).toBe(false);
  });

  it("once succeeded is idle, and the result is downloaded", () => {
    const state = run(ended, [{ type: "download_started" }, { type: "download_succeeded" }], trace);
    expect(state.download).toEqual({ status: "idle" });
    expect(state.downloaded).toBe(true);
  });

  it("once failed holds the reason, and the result is not downloaded", () => {
    const state = run(
      ended,
      [{ type: "download_started" }, { type: "download_failed", reason: "It could not be produced." }],
      trace,
    );
    expect(state.download).toEqual({ status: "failed", reason: "It could not be produced." });
    expect(state.downloaded).toBe(false);
  });

  it("can be started again after a failure", () => {
    const state = run(
      ended,
      [
        { type: "download_started" },
        { type: "download_failed", reason: "It could not be produced." },
        { type: "download_started" },
        { type: "download_succeeded" },
      ],
      trace,
    );
    expect(state.download).toEqual({ status: "idle" });
    expect(state.downloaded).toBe(true);
  });

  it("a failed download keeps an earlier success of the same result", () => {
    const state = run(
      ended,
      [
        { type: "download_started" },
        { type: "download_succeeded" },
        { type: "download_started" },
        { type: "download_failed", reason: "It could not be produced." },
      ],
      trace,
    );
    expect(state.downloaded).toBe(true);
  });

  it("is forgotten when a new trace starts, and when it ends", () => {
    const downloaded = run(ended, [{ type: "download_started" }, { type: "download_succeeded" }], trace);
    const started = reduceWorkspace(downloaded, { type: "trace_started" }, trace);
    expect(started.downloaded).toBe(false);
    expect(started.download).toEqual({ status: "idle" });
    const endedAgain = reduceWorkspace(
      { ...started, downloaded: true },
      { type: "trace_ended", status: "cancelled" },
      traceIn("cancelled", 1),
    );
    expect(endedAgain.downloaded).toBe(false);
  });

  it("that succeeds after a new trace started does not count for the new result", () => {
    const state = run(
      ended,
      [{ type: "download_started" }, { type: "trace_started" }, { type: "download_succeeded" }],
      trace,
    );
    expect(state.downloaded).toBe(false);
    expect(state.download).toEqual({ status: "idle" });
  });
});

// ---------------------------------------------------------------------------------------
// Derived values
// ---------------------------------------------------------------------------------------

/** Every combination of the inputs: the state of the trace, items on the map, downloaded. */
const combinations: { status: TraceStatus; items: number; downloaded: boolean }[] = [];
for (const downloaded of [false, true]) {
  combinations.push({ status: "idle", items: 0, downloaded });
  for (const status of STARTED) {
    for (const items of [0, 1, 3]) combinations.push({ status, items, downloaded });
  }
}

describe("result not downloaded (FR-052)", () => {
  // Written out, not calculated: true only for an ended trace with items and no download.
  const expected: [TraceStatus, number, boolean, boolean][] = [
    ["idle", 0, false, false],
    ["idle", 0, true, false],
    ["running", 0, false, false],
    ["running", 0, true, false],
    ["running", 1, false, false],
    ["running", 1, true, false],
    ["running", 3, false, false],
    ["running", 3, true, false],
    ["completed", 0, false, false],
    ["completed", 0, true, false],
    ["completed", 1, false, true],
    ["completed", 1, true, false],
    ["completed", 3, false, true],
    ["completed", 3, true, false],
    ["cancelled", 0, false, false],
    ["cancelled", 0, true, false],
    ["cancelled", 1, false, true],
    ["cancelled", 1, true, false],
    ["cancelled", 3, false, true],
    ["cancelled", 3, true, false],
    ["failed", 0, false, false],
    ["failed", 0, true, false],
    ["failed", 1, false, true],
    ["failed", 1, true, false],
    ["failed", 3, false, true],
    ["failed", 3, true, false],
    ["capped", 0, false, false],
    ["capped", 0, true, false],
    ["capped", 1, false, true],
    ["capped", 1, true, false],
    ["capped", 3, false, true],
    ["capped", 3, true, false],
  ];

  it("the table holds every combination", () => {
    expect(expected).toHaveLength(combinations.length);
    for (const { status, items, downloaded } of combinations) {
      expect(
        expected.filter(([s, i, d]) => s === status && i === items && d === downloaded),
      ).toHaveLength(1);
    }
  });

  it.each(expected)(
    "trace %s, %i item(s) on the map, downloaded %s: %s",
    (status, items, downloaded, result) => {
      expect(resultNotDownloaded({ ...prepared, downloaded }, traceIn(status, items))).toBe(result);
    },
  );

  it("a trace that lost its connection after placing items counts as ended with items", () => {
    const lost = reduceTrace(traceIn("running", 2), { kind: "stream_lost" });
    expect(resultNotDownloaded({ ...prepared, downloaded: false }, lost)).toBe(true);
    expect(resultNotDownloaded({ ...prepared, downloaded: true }, lost)).toBe(false);
  });

  it("depends on nothing else in the workspace state", () => {
    const trace = traceIn("completed", 1);
    expect(resultNotDownloaded({ ...fresh, downloaded: false }, trace)).toBe(true);
    expect(resultNotDownloaded({ ...fresh, downloaded: true }, trace)).toBe(false);
  });
});

describe("the leave rule (FR-097)", () => {
  it.each(combinations)(
    "trace $status, $items item(s), downloaded $downloaded",
    ({ status, items, downloaded }) => {
      const state = { ...prepared, downloaded };
      const trace = traceIn(status, items);
      const ask = status === "running" || (status !== "idle" && items > 0 && !downloaded);
      expect(leaveConfirmationNeeded(state, trace)).toBe(ask);
    },
  );

  it("asks while a trace is running, whatever it has placed and whatever was downloaded", () => {
    expect(leaveConfirmationNeeded({ ...prepared, downloaded: true }, traceIn("running", 0))).toBe(true);
    expect(leaveConfirmationNeeded({ ...prepared, downloaded: false }, traceIn("running", 2))).toBe(true);
  });

  it("asks when a result is not downloaded", () => {
    expect(leaveConfirmationNeeded({ ...prepared, downloaded: false }, traceIn("cancelled", 1))).toBe(true);
  });

  it("does not ask in any other state", () => {
    expect(leaveConfirmationNeeded(fresh, idleTrace)).toBe(false);
    expect(leaveConfirmationNeeded(prepared, idleTrace)).toBe(false);
    expect(leaveConfirmationNeeded({ ...prepared, downloaded: true }, traceIn("completed", 2))).toBe(false);
    expect(leaveConfirmationNeeded({ ...prepared, downloaded: false }, traceIn("failed", 0))).toBe(false);
  });
});

describe("Start trace (FR-039)", () => {
  it("is available with a confirmed grid, a selected model and no start in flight", () => {
    expect(startTraceAvailability(prepared, false)).toEqual({ available: true });
  });

  it("is unavailable while the grid is unconfirmed, and says so", () => {
    const state = run(withMap, [{ type: "model_selected", modelId: "m-1" }]);
    expect(startTraceAvailability(state, false)).toEqual({
      available: false,
      reason: "grid_not_confirmed",
    });
  });

  it("is unavailable while no model is selected, and says so", () => {
    expect(startTraceAvailability(withGrid, false)).toEqual({
      available: false,
      reason: "no_model_selected",
    });
  });

  it("is unavailable while a start request is in flight, and says so", () => {
    expect(startTraceAvailability(prepared, true)).toEqual({
      available: false,
      reason: "start_in_flight",
    });
  });

  it("gives the grid as the reason when both the grid and the model are missing", () => {
    expect(startTraceAvailability(withMap, false)).toEqual({
      available: false,
      reason: "grid_not_confirmed",
    });
    expect(startTraceAvailability(withMap, true)).toEqual({
      available: false,
      reason: "grid_not_confirmed",
    });
  });

  it("is unavailable again when a confirmed grid is changed", () => {
    const state = reduceWorkspace(prepared, { type: "grid_unconfirmed" }, idleTrace);
    expect(startTraceAvailability(state, false)).toEqual({
      available: false,
      reason: "grid_not_confirmed",
    });
  });

  it("is available again after any trace has ended (FR-050)", () => {
    for (const status of ENDED) {
      const state = run(prepared, [{ type: "trace_started" }, { type: "trace_ended", status }]);
      expect(startTraceAvailability(state, false)).toEqual({ available: true });
    }
  });
});

describe("the export state (FR-054 to FR-056)", () => {
  const expected: [TraceStatus, number, ReturnType<typeof exportState>][] = [
    ["idle", 0, "nothing_to_export"],
    ["running", 0, "running"],
    ["running", 2, "running"],
    ["completed", 0, "nothing_to_export"],
    ["completed", 2, "complete"],
    ["cancelled", 0, "nothing_to_export"],
    ["cancelled", 2, "incomplete"],
    ["failed", 0, "nothing_to_export"],
    ["failed", 2, "incomplete"],
    ["capped", 0, "nothing_to_export"],
    ["capped", 2, "incomplete"],
  ];

  it.each(expected)("trace %s with %i item(s): %s", (status, items, result) => {
    expect(exportState(traceIn(status, items))).toBe(result);
  });

  it("is incomplete after a lost connection with items placed", () => {
    expect(exportState(reduceTrace(traceIn("running", 1), { kind: "stream_lost" }))).toBe("incomplete");
  });

  it("names why a stopped trace is incomplete: its ending; a lost connection is a failure", () => {
    expect(incompleteCause(traceIn("cancelled", 3))).toBe("cancelled");
    expect(incompleteCause(traceIn("failed", 3))).toBe("failed");
    expect(incompleteCause(traceIn("capped", 3))).toBe("capped");
    expect(incompleteCause(reduceTrace(traceIn("running", 1), { kind: "stream_lost" }))).toBe("failed");
  });

  it("names no cause for a trace that is not stopped", () => {
    expect(incompleteCause(traceIn("completed", 3))).toBeNull();
    expect(incompleteCause(traceIn("running", 3))).toBeNull();
    expect(incompleteCause(traceIn("idle", 0))).toBeNull();
  });
});

describe("the three confirmations (FR-018, FR-033, FR-051)", () => {
  const pendings: [string, PendingConfirmation][] = [
    ["replace map", { action: "replace_map", file: otherFile }],
    ["change grid", { action: "change_grid", columnsInput: "12" }],
    ["start trace", { action: "start_trace" }],
  ];

  describe.each(pendings)("%s", (_name, pending) => {
    const request: WorkspaceAction = { type: "confirmation_requested", pending };

    it.each(combinations)(
      "is raised only when a result is not downloaded: trace $status, $items item(s), downloaded $downloaded",
      ({ status, items, downloaded }) => {
        const before = { ...prepared, downloaded };
        const trace = traceIn(status, items);
        const after = reduceWorkspace(before, request, trace);
        if (resultNotDownloaded(before, trace)) {
          expect(after.pendingConfirmation).toEqual(pending);
          expect(changed(before, after)).toEqual(["pendingConfirmation"]);
        } else {
          expect(after).toBe(before);
          expect(after.pendingConfirmation).toBeNull();
        }
      },
    );

    it("is raised for a completed trace with items and no download", () => {
      const state = reduceWorkspace(prepared, request, traceIn("completed", 1));
      expect(state.pendingConfirmation).toEqual(pending);
    });

    it("is not raised once the result is downloaded", () => {
      const state = reduceWorkspace({ ...prepared, downloaded: true }, request, traceIn("completed", 1));
      expect(state.pendingConfirmation).toBeNull();
    });

    it("is not raised with nothing on the map", () => {
      expect(reduceWorkspace(prepared, request, idleTrace).pendingConfirmation).toBeNull();
    });

    it("is gone once answered, and nothing else has changed", () => {
      const trace = traceIn("cancelled", 2);
      const asked = reduceWorkspace(prepared, request, trace);
      const answered = reduceWorkspace(asked, { type: "confirmation_answered" }, trace);
      expect(answered.pendingConfirmation).toBeNull();
      expect(changed(prepared, answered)).toEqual([]);
    });
  });

  it("the replace-map confirmation holds the file that is waiting", () => {
    const state = reduceWorkspace(
      prepared,
      { type: "confirmation_requested", pending: { action: "replace_map", file: otherFile } },
      traceIn("completed", 1),
    );
    expect(state.pendingConfirmation?.action === "replace_map" && state.pendingConfirmation.file).toBe(
      otherFile,
    );
  });

  it("a confirmation still awaiting an answer is dropped when a trace starts or the map is replaced", () => {
    const trace = traceIn("completed", 1);
    const asked = reduceWorkspace(
      prepared,
      { type: "confirmation_requested", pending: { action: "start_trace" } },
      trace,
    );
    expect(reduceWorkspace(asked, { type: "trace_started" }, trace).pendingConfirmation).toBeNull();
    expect(reduceWorkspace(asked, otherMapLoaded, idleTrace).pendingConfirmation).toBeNull();
  });
});

describe("a cancel that failed, as the Model step shows it (FR-066)", () => {
  const refusal: Problem = { kind: "internal_error", message: "Something broke." };
  const tracing = run(prepared, [{ type: "trace_start_requested" }, { type: "trace_started" }]);
  const refused = run(tracing, [{ type: "trace_cancel_refused", problem: refusal }]);

  it("is nothing until a cancel fails", () => {
    expect(prepared.traceCancel).toEqual({ status: "idle" });
    expect(tracing.traceCancel).toEqual({ status: "idle" });
  });

  it("holds the refusal with its problem, and nothing else changes", () => {
    expect(refused.traceCancel).toEqual({ status: "refused", problem: refusal });
    expect(changed(tracing, refused)).toEqual(["traceCancel"]);
  });

  it("forgets it when the cancel is asked for again, and nothing else changes", () => {
    const again = run(refused, [{ type: "trace_cancel_requested" }]);
    expect(again.traceCancel).toEqual({ status: "idle" });
    expect(changed(refused, again)).toEqual(["traceCancel"]);
    // Asked for with nothing held: the same state.
    expect(reduceWorkspace(tracing, { type: "trace_cancel_requested" }, idleTrace)).toBe(tracing);
  });

  it.each(["completed", "cancelled", "failed", "capped"] as const)(
    "forgets it when the trace ends as %s: there is nothing left to cancel",
    (status) => {
      expect(run(refused, [{ type: "trace_ended", status }]).traceCancel).toEqual({ status: "idle" });
    },
  );

  it("keeps one that is told after the trace ended: the backend no longer had the trace", () => {
    const lost: Problem = { kind: "trace_not_found", message: "Gone." };
    const after = run(tracing, [
      { type: "trace_ended", status: "failed" },
      { type: "trace_cancel_refused", problem: lost },
    ]);
    expect(after.traceCancel).toEqual({ status: "refused", problem: lost });
  });

  it("forgets it at the next start, on a new map and on a change of the grid", () => {
    expect(run(refused, [{ type: "trace_start_requested" }]).traceCancel).toEqual({ status: "idle" });
    expect(run(refused, [{ type: "trace_started" }]).traceCancel).toEqual({ status: "idle" });
    expect(run(refused, [{ type: "upload_started", fileName: "x" }, otherMapLoaded]).traceCancel).toEqual({
      status: "idle",
    });
    expect(run(refused, [{ type: "grid_unconfirmed" }]).traceCancel).toEqual({ status: "idle" });
    expect(run(refused, [{ type: "grid_confirmed", grid: exactGrid }]).traceCancel).toEqual({ status: "idle" });
  });
});

describe("a download that failed because the backend no longer has the map (FR-066)", () => {
  const traced = traceIn("completed", 1);
  const downloading = reduceWorkspace(prepared, { type: "download_started" }, traced);

  it("says so, so that the step can offer to load the map again", () => {
    const failed = reduceWorkspace(downloading, { type: "download_failed", reason: "Gone.", loadMapAgain: true }, traced);
    expect(failed.download).toEqual({ status: "failed", reason: "Gone.", loadMapAgain: true });
  });

  it("says nothing of it for any other failure", () => {
    const failed = reduceWorkspace(downloading, { type: "download_failed", reason: "No." }, traced);
    expect(failed.download).toEqual({ status: "failed", reason: "No." });
    const other = reduceWorkspace(downloading, { type: "download_failed", reason: "No.", loadMapAgain: false }, traced);
    expect(other.download).toEqual({ status: "failed", reason: "No." });
  });
});

describe("the start of a trace, as the Model step shows it (FR-065, FR-066)", () => {
  const refusal: Problem = { kind: "model_unknown", message: "No such model." };
  const starting = run(prepared, [{ type: "trace_start_requested" }]);
  const refused = run(starting, [{ type: "trace_start_refused", problem: refusal }]);

  it("is awaited from the request to the answer, and nothing else changes", () => {
    expect(prepared.traceStart).toEqual({ status: "idle" });
    expect(starting.traceStart).toEqual({ status: "starting" });
    expect(changed(prepared, starting)).toEqual(["traceStart"]);
  });

  it("is not requested without a confirmed grid and a selected model", () => {
    expect(reduceWorkspace(withGrid, { type: "trace_start_requested" }, idleTrace)).toBe(withGrid);
    expect(reduceWorkspace(withMap, { type: "trace_start_requested" }, idleTrace)).toBe(withMap);
  });

  it("holds a refusal with its problem, and nothing else changes", () => {
    expect(refused.traceStart).toEqual({ status: "refused", problem: refusal });
    expect(changed(starting, refused)).toEqual(["traceStart"]);
  });

  it("is over once the trace has started", () => {
    expect(run(starting, [{ type: "trace_started" }]).traceStart).toEqual({ status: "idle" });
  });

  it("forgets a refusal at the next start, and when another model is chosen", () => {
    expect(run(refused, [{ type: "trace_start_requested" }]).traceStart).toEqual({ status: "starting" });
    expect(run(refused, [{ type: "model_selected", modelId: "m-2" }]).traceStart).toEqual({ status: "idle" });
  });

  it("is abandoned by a new map and by a change of the grid", () => {
    for (const before of [starting, refused]) {
      expect(run(before, [{ type: "upload_started", fileName: "x" }, otherMapLoaded]).traceStart).toEqual({
        status: "idle",
      });
      expect(run(before, [{ type: "grid_unconfirmed" }]).traceStart).toEqual({ status: "idle" });
    }
  });

  it("holds a refusal of the stream after the trace has started, for the same place", () => {
    const started = run(starting, [{ type: "trace_started" }]);
    const state = reduceWorkspace(started, { type: "trace_start_refused", problem: refusal }, traceIn("running", 0));
    expect(state.traceStart).toEqual({ status: "refused", problem: refusal });
  });
});

describe("the switch Segment the map (orchestrated trace, T040)", () => {
  it("is off when nothing is remembered, and the remembered choice otherwise", () => {
    expect(initialWorkspace().segmentMap).toBe(false);
    expect(initialWorkspace({ ...nothingRemembered, segmentMap: true }).segmentMap).toBe(true);
    expect(initialWorkspace({ ...nothingRemembered, segmentMap: false }).segmentMap).toBe(false);
  });

  it("changes with the switch, and is the same state when set to what it is", () => {
    const off = reduceWorkspace(
      initialWorkspace(),
      { type: "settings_loaded", settings, preferences: nothingRemembered },
      idleTrace,
    );
    const on = reduceWorkspace(off, { type: "segment_map_changed", segment: true }, idleTrace);
    expect(on.segmentMap).toBe(true);
    expect(reduceWorkspace(on, { type: "segment_map_changed", segment: true }, idleTrace)).toBe(on);
    expect(reduceWorkspace(on, { type: "segment_map_changed", segment: false }, idleTrace).segmentMap).toBe(false);
  });

  it("is kept when the settings arrive, whatever they offer", () => {
    const on = initialWorkspace({ ...nothingRemembered, segmentMap: true });
    const loaded = reduceWorkspace(
      on,
      { type: "settings_loaded", settings: { ...settings, offers_segmentation: false }, preferences: nothingRemembered },
      idleTrace,
    );
    expect(loaded.segmentMap).toBe(true);
  });
});
