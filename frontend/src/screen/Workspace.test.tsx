import { readFileSync } from "node:fs";
import { join } from "node:path";

import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { PREFERENCES_KEY, type PreferenceStorage } from "../preferences/preferences";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";

import type {
  ConfirmedGrid,
  GridConfirmation,
  GridProposal,
  MapDetails,
  Problem,
  Settings,
  Theme,
} from "../contract/generated/api";
import type { TraceEvent } from "../contract/generated/events";
import { idleTrace, type TraceInput } from "../trace/machine";
import {
  createController,
  type Controller,
  type ControllerDependencies,
  type ControllerState,
} from "../workspace/controller";
import {
  acceptedImagesMessage,
  downloadDoneMessage,
  downloadNotReceivedMessage,
  exportContentsMessage,
  exportIncompleteMessage,
  exportIncompleteTitle,
  exportNothingMessage,
  exportRunningMessage,
  exportSampleMessage,
  gridLockedMessage,
  gridNotConfirmedProblem,
  itemCountLabel,
  loadMapAgainLabel,
  mapLockedMessage,
  mapNotSentProblem,
  modelsLockedMessage,
  notAFileMessage,
  phasePositionMessage,
  problemMessage,
  startUnavailableMessage,
  lastUsedLabel,
  showToolCallsLabel,
  tooManyFilesMessage,
  connectionLostMessage,
  traceCancellingMessage,
  traceIdleMessage,
  tracingIdleMessage,
  traceNotCancelledProblem,
  traceNotCancelledTitle,
  traceOutcomeLabel,
} from "../workspace/messages";
import {
  initialWorkspace,
  startTraceAvailability,
  type SettingsState,
  type WorkspaceState,
} from "../workspace/state";
import { Workspace } from "./Workspace";

// The shell (T054): the five regions of FR-001, the top bar of FR-006 and FR-011, the four
// steps of FR-002 and FR-004, and what stands in place of the drop zone while the settings
// are loading, failed or of a version the screen does not support.
//
// The controller here is a fake holding one state the test sets; the shell only reads the
// state and calls methods.

const settings = (changes: Partial<Settings> = {}): Settings => ({
  contract_version: "1.0.0",
  simulated: true,
  accepted_formats: [{ id: "png", label: "PNG", media_type: "image/png", extensions: [".png"] }],
  max_image_dimension_px: 8192,
  max_file_size_bytes: 20971520,
  max_columns: 200,
  suggestion_count: 4,
  max_zoom_percent: 800,
  default_theme: "dark",
  default_show_tool_calls: true,
  providers: [
    { id: "first", name: "First Provider", key_present: true, models: [] },
    { id: "second", name: "Second Provider", key_present: false, models: [] },
    { id: "third", name: "Third Provider", key_present: true, models: [] },
  ],
  ...changes,
});

interface FakeController extends Controller {
  set(changes: Partial<WorkspaceState>): void;
  start: ReturnType<typeof vi.fn<Controller["start"]>>;
  retrySettings: ReturnType<typeof vi.fn<Controller["retrySettings"]>>;
  setTheme: ReturnType<typeof vi.fn<Controller["setTheme"]>>;
}

function fakeController(settingsState: SettingsState, theme: Theme | null = null): FakeController {
  let state: ControllerState = {
    workspace: { ...initialWorkspace(), settings: settingsState, theme },
    trace: idleTrace,
  };
  const listeners = new Set<() => void>();
  return {
    getState: () => state,
    subscribe(listener) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    set(changes) {
      // As the real one does it, and inside `act` so that the screen has rendered on return.
      act(() => {
        state = { ...state, workspace: { ...state.workspace, ...changes } };
        for (const listener of listeners) listener();
      });
    },
    start: vi.fn<Controller["start"]>(() => Promise.resolve()),
    retrySettings: vi.fn<Controller["retrySettings"]>(() => Promise.resolve()),
    setTheme: vi.fn<Controller["setTheme"]>(),
    loadMap: () => Promise.resolve(),
    loadMapAgain: () => Promise.resolve(),
    answerConfirmation: () => Promise.resolve(),
    setColumns: () => undefined,
    setCropConsent: () => undefined,
    confirmGrid: () => Promise.resolve(),
    selectModel: () => undefined,
    setShowToolCalls: () => undefined,
    setSegmentMap: () => undefined,
    startTrace: () => Promise.resolve(),
    cancelTrace: () => Promise.resolve(),
    download: () => Promise.resolve(),
    setLayer: () => undefined,
    openStep: () => undefined,
    toggleTracing: () => undefined,
    setView: () => undefined,
    setDrawerOpen: () => undefined,
  };
}

const loaded = (changes: Partial<Settings> = {}, theme: Theme | null = "dark"): FakeController =>
  fakeController({ status: "loaded", settings: settings(changes) }, theme);

/** The words that describe an element (`aria-describedby`). */
const describedBy = (element: HTMLElement): string =>
  (element.getAttribute("aria-describedby") ?? "")
    .split(/\s+/)
    .map((id) => document.getElementById(id)?.textContent ?? "")
    .join(" ");

/** The name of a control: its own label, its `label` element, or its text. */
const nameOf = (element: HTMLElement): string =>
  element.getAttribute("aria-label") ?? element.closest("label")?.textContent ?? element.textContent;

const mapArea = (): HTMLElement => screen.getByRole("region", { name: "Map" });

describe("the five regions (FR-001)", () => {
  it("exist and are named", () => {
    render(<Workspace controller={loaded()} />);
    expect(screen.getByRole("banner")).not.toBeNull();
    expect(screen.getByRole("main")).not.toBeNull();
    expect(screen.getByRole("region", { name: "Map details" })).not.toBeNull();
    expect(mapArea()).not.toBeNull();
    expect(screen.getByRole("region", { name: "Trace status" })).not.toBeNull();
    expect(screen.getByRole("complementary", { name: "Steps" })).not.toBeNull();
  });

  it("have a heading structure: the name, then one heading per region, then the steps", () => {
    render(<Workspace controller={loaded()} />);
    expect(screen.getByRole("heading", { level: 1, name: "VTT Lightmap Tracer" })).not.toBeNull();
    const second = screen.getAllByRole("heading", { level: 2 }).map((heading) => heading.textContent);
    expect(second).toEqual(["Map details", "Map", "Legend", "Trace status", "Steps"]);
    expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(5);
  });

  it("the legend names walls, portals and light sources beneath the map (FR-010)", () => {
    render(<Workspace controller={loaded()} />);
    const legend = screen.getByRole("region", { name: "Legend" });
    const entries = within(legend).getAllByRole("listitem").map((entry) => entry.textContent);
    expect(entries).toEqual([
      "Walls",
      "Portals",
      "Light sources",
      "Can still change",
    ]);
    expect(mapArea().compareDocumentPosition(legend) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe("in place of the drop zone", () => {
  it("shows that the settings are loading, before and while they are asked for", () => {
    for (const status of ["not_loaded", "loading"] as const) {
      const { unmount } = render(<Workspace controller={fakeController({ status })} />);
      expect(within(mapArea()).getByRole("progressbar", { name: "Loading settings" })).not.toBeNull();
      expect(screen.queryByRole("alert")).toBeNull();
      unmount();
    }
  });

  it("shows the failure, announced, with Retry, which asks the controller", async () => {
    const user = userEvent.setup();
    const controller = fakeController({ status: "failed" });
    render(<Workspace controller={controller} />);

    const alert = within(mapArea()).getByRole("alert");
    expect(alert.textContent).toMatch(/settings could not be loaded/i);
    expect(within(mapArea()).queryByRole("progressbar")).toBeNull();

    await user.click(within(alert).getByRole("button", { name: "Retry" }));
    expect(controller.retrySettings).toHaveBeenCalledTimes(1);
  });

  it("follows the controller from failed to loading to loaded", () => {
    const controller = fakeController({ status: "failed" });
    render(<Workspace controller={controller} />);
    controller.set({ settings: { status: "loading" } });
    expect(screen.queryByRole("alert")).toBeNull();
    expect(within(mapArea()).getByRole("progressbar")).not.toBeNull();
    controller.set({ settings: { status: "loaded", settings: settings() } });
    expect(within(mapArea()).queryByRole("progressbar")).toBeNull();
  });

  it("names both versions when the backend's is not supported, and offers no retry", () => {
    const controller = fakeController({ status: "unsupported_version", supported: "1.2.0", reported: "2.0.1" });
    render(<Workspace controller={controller} />);
    const alert = within(mapArea()).getByRole("alert");
    expect(alert.textContent).toContain("1.2.0");
    expect(alert.textContent).toContain("2.0.1");
    expect(within(mapArea()).queryByRole("button")).toBeNull();
  });

  it("gives way to the drop zone once the settings are loaded", () => {
    render(<Workspace controller={loaded()} />);
    expect(within(mapArea()).queryByRole("progressbar")).toBeNull();
    expect(within(mapArea()).queryByRole("alert")).toBeNull();
    expect(within(mapArea()).queryByRole("button", { name: "Retry" })).toBeNull();
    expect(within(mapArea()).getByRole("button", { name: "Choose an image" })).not.toBeNull();
  });
});

describe("the top bar", () => {
  it("shows the Simulated marker while the backend says it is simulated (FR-011)", () => {
    render(<Workspace controller={loaded({ simulated: true })} />);
    expect(within(screen.getByRole("banner")).getByText("Simulated")).not.toBeNull();
  });

  it("has no marker in the document when the backend is not simulated (US7, 5)", () => {
    render(<Workspace controller={loaded({ simulated: false })} />);
    expect(screen.queryByText(/simulated/i)).toBeNull();
  });

  it("has no marker and no indicator before the settings are loaded", () => {
    for (const status of ["not_loaded", "loading", "failed"] as const) {
      const { unmount } = render(<Workspace controller={fakeController({ status })} />);
      expect(screen.queryByText(/simulated/i)).toBeNull();
      expect(within(screen.getByRole("banner")).queryByRole("listitem")).toBeNull();
      unmount();
    }
  });

  it("shows one indicator per provider, in the order received, saying whether its key is set (FR-006)", () => {
    render(<Workspace controller={loaded()} />);
    const list = within(screen.getByRole("banner")).getByRole("list", { name: "Provider keys" });
    const indicators = within(list).getAllByRole("listitem").map((item) => item.textContent);
    expect(indicators).toEqual([
      "First Provider · key set",
      "Second Provider · no key",
      "Third Provider · key set",
    ]);
  });

  it("shows the marker before the indicators", () => {
    render(<Workspace controller={loaded()} />);
    const marker = screen.getByText("Simulated");
    const list = screen.getByRole("list", { name: "Provider keys" });
    expect(marker.compareDocumentPosition(list) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("the theme switch shows the theme and, by keyboard, asks the controller for the other one", async () => {
    const user = userEvent.setup();
    const controller = loaded({}, "dark");
    render(<Workspace controller={controller} />);
    const theme = screen.getByRole<HTMLInputElement>("switch", { name: "Dark theme" });
    expect(theme.checked).toBe(true);

    await user.tab();
    expect(document.activeElement).toBe(theme);
    await user.keyboard(" ");
    expect(controller.setTheme).toHaveBeenCalledExactlyOnceWith("light");

    controller.set({ theme: "light" });
    expect(theme.checked).toBe(false);
    await user.keyboard(" ");
    expect(controller.setTheme).toHaveBeenLastCalledWith("dark");
  });

  it("the theme switch shows the page's own appearance until the theme is known", () => {
    document.documentElement.setAttribute("data-theme", "light");
    try {
      render(<Workspace controller={fakeController({ status: "loading" })} />);
      expect(screen.getByRole<HTMLInputElement>("switch", { name: "Dark theme" }).checked).toBe(false);
    } finally {
      document.documentElement.removeAttribute("data-theme");
    }
  });
});

describe("the panel (FR-002, FR-004)", () => {
  const steps = (): HTMLElement[] =>
    within(screen.getByRole("complementary", { name: "Steps" })).getAllByRole("button");

  it("holds the five steps in order, the first current and open", () => {
    render(<Workspace controller={loaded()} />);
    expect(steps().map((step) => step.textContent.replace(/\s+/g, " ").trim())).toEqual([
      "1Map image (current)",
      "2Grid (unavailable)",
      "3Model (unavailable)",
      "4Tracing (unavailable)",
      "5Export (unavailable)",
    ]);
    expect(steps()[0]?.getAttribute("aria-expanded")).toBe("true");
  });

  it("steps 2 to 5 are unavailable, closed, and say why in plain words", async () => {
    const user = userEvent.setup();
    render(<Workspace controller={loaded()} />);
    for (const step of steps().slice(1)) {
      expect(step.getAttribute("aria-disabled")).toBe("true");
      expect(step.getAttribute("aria-expanded")).toBe("false");
      expect(describedBy(step)).toMatch(/load a map/i);
      await user.click(step);
      expect(step.getAttribute("aria-expanded")).toBe("false");
    }
    expect(steps()[0]?.getAttribute("aria-expanded")).toBe("true");
  });

  it("the first step stays open when its header is pressed and no map is loaded", async () => {
    const user = userEvent.setup();
    render(<Workspace controller={loaded()} />);
    await user.click(steps()[0] as HTMLElement);
    expect(steps()[0]?.getAttribute("aria-expanded")).toBe("true");
  });
});

describe("the whole screen", () => {
  it("offers no control for an API key or a budget, in any settings state (US6, 7)", () => {
    const states: SettingsState[] = [
      { status: "loading" },
      { status: "failed" },
      { status: "unsupported_version", supported: "1.0.0", reported: "2.0.0" },
      { status: "loaded", settings: settings() },
    ];
    for (const state of states) {
      const { unmount } = render(<Workspace controller={fakeController(state, "dark")} />);
      const controls = [
        ...screen.queryAllByRole("button"),
        ...screen.queryAllByRole("textbox"),
        ...screen.queryAllByRole("spinbutton"),
        ...screen.queryAllByRole("switch"),
        ...screen.queryAllByRole("checkbox"),
        ...screen.queryAllByRole("link"),
        ...screen.queryAllByRole("combobox"),
      ];
      expect(controls.length).toBeGreaterThan(0);
      for (const control of controls) {
        expect(nameOf(control)).not.toMatch(/key|budget|cap\b|cost|spend/i);
      }
      // The file picker of the drop zone is the one input that is no switch: it takes a map.
      expect(
        document.querySelectorAll("input:not([type=checkbox]):not([type=file]), textarea, select"),
      ).toHaveLength(0);
      unmount();
    }
  });

  it("is walked by Tab in the order it is seen: top bar, map area, then the steps", async () => {
    const user = userEvent.setup();
    render(<Workspace controller={fakeController({ status: "failed" }, "dark")} />);
    const order: (string | null)[] = [];
    for (let stop = 0; stop < 7; stop += 1) {
      await user.tab();
      const element = document.activeElement;
      order.push(element instanceof HTMLElement ? nameOf(element) : null);
    }
    expect(order.map((name) => name?.replace(/\s+/g, " ").trim())).toEqual([
      "Dark theme",
      "Retry",
      "1Map image (current)",
      "2Grid (unavailable)",
      "3Model (unavailable)",
      "4Tracing (unavailable)",
      "5Export (unavailable)",
    ]);
  });
});

// ---------------------------------------------------------------------------------------
// User Story 1, Load a map (T066): the drop zone, the map with its header, and the Map step,
// over the real controller and a client whose answers the test gives.
// ---------------------------------------------------------------------------------------

// jsdom has no HTMLDialogElement.showModal/close; this stands in for them, as in the
// dialog's own test. The browser's focus handling is checked end to end.
const dialogProto = HTMLDialogElement.prototype;
const originalDialog = { showModal: dialogProto.showModal, close: dialogProto.close };

beforeAll(() => {
  dialogProto.showModal = function (this: HTMLDialogElement) {
    this.setAttribute("open", "");
  };
  dialogProto.close = function (this: HTMLDialogElement) {
    if (!this.hasAttribute("open")) return;
    this.removeAttribute("open");
    this.dispatchEvent(new Event("close"));
  };
});

afterAll(() => {
  dialogProto.showModal = originalDialog.showModal;
  dialogProto.close = originalDialog.close;
});

// The client as the controller takes it: the screen itself never names the client's module.
type WorkspaceClient = NonNullable<ControllerDependencies["client"]>;
type MapAnswer = Awaited<ReturnType<WorkspaceClient["submitMap"]>>;
type ProposalAnswer = Awaited<ReturnType<WorkspaceClient["getGridProposal"]>>;
type GridAnswer = Awaited<ReturnType<WorkspaceClient["confirmGrid"]>>;
type StartAnswer = Awaited<ReturnType<WorkspaceClient["startTrace"]>>;
type StreamHandlers = Parameters<WorkspaceClient["openEventStream"]>[1];
type ExportAnswer = Awaited<ReturnType<WorkspaceClient["exportMap"]>>;
type CancelAnswer = Awaited<ReturnType<WorkspaceClient["cancelTrace"]>>;

const MEGABYTE = 1024 * 1024;

const storySettings = settings({
  accepted_formats: [
    { id: "png", label: "PNG", media_type: "image/png", extensions: [".png"] },
    { id: "jpeg", label: "JPG", media_type: "image/jpeg", extensions: [".jpg", ".jpeg"] },
    { id: "webp", label: "WebP", media_type: "image/webp", extensions: [".webp"] },
  ],
  max_image_dimension_px: 8192,
  max_file_size_bytes: 25 * MEGABYTE,
  providers: [
    {
      id: "first",
      name: "First Provider",
      key_present: true,
      models: [
        { id: "m-1", name: "Model one", description: "Quick" },
        { id: "m-2", name: "Model two" },
      ],
    },
    { id: "second", name: "Second Provider", key_present: false, models: [{ id: "m-3", name: "Model three" }] },
  ],
});

const LIMITS = "Use PNG, JPG, or WebP. The longest side may be up to 8,192 px and the file up to 25 MB.";

const png = (name = "crypt.png"): File => new File(["map"], name, { type: "image/png" });

const detailsOf = (file: File, width = 1680, height = 1120): MapDetails => ({
  map_id: `map-of-${file.name}`,
  file_name: file.name,
  width_px: width,
  height_px: height,
  format: "png",
});

// The recorded sequence of the contract: a trace with one wall that completed.
const recordedEvents = readFileSync(
  join(import.meta.dirname, "../../../contracts/workspace/v1/examples/completed.jsonl"),
  "utf8",
)
  .split("\n")
  .filter((line) => line.trim() !== "")
  .map((line) => JSON.parse(line) as TraceEvent);

function recordedEvent(type: TraceEvent["type"]): TraceEvent {
  const found = recordedEvents.find((candidate) => candidate.type === type);
  if (found === undefined) throw new Error(`completed.jsonl holds no ${type}`);
  return found;
}

const traceStarted: TraceInput = {
  kind: "started",
  traceId: recordedEvents[0]?.trace_id ?? "",
  model: { id: "m-1", name: "Model one" },
  columns: 8,
  rows: 6,
};
const traceResult: readonly TraceInput[] = [
  { kind: "event", event: { ...recordedEvent("wall_placed"), seq: 1 } },
  { kind: "event", event: { ...recordedEvent("completed"), seq: 2 } },
];

interface Story {
  controller: Controller;
  /** Every file sent as a map, in order. */
  sent: File[];
  /** Every object URL revoked, in order. */
  revoked: string[];
  /** Answers the file being sent, and waits until the screen shows the answer. */
  answer(result: MapAnswer): Promise<void>;
  /** Accepts the file being sent. */
  accept(): Promise<void>;
  /** Refuses the file being sent. */
  reject(problem: Problem): Promise<void>;
  /** Puts inputs into the trace machine, as the trace wiring will. */
  trace(inputs: readonly TraceInput[]): void;
  /** Answers the latest request for a proposal, and waits until the screen shows the answer. */
  propose(result: ProposalAnswer): Promise<void>;
  /** Every confirmation of a grid sent, in order. */
  confirmations: { mapId: string; confirmation: GridConfirmation }[];
  /** Answers the latest confirmation of a grid, and waits until the screen shows the answer. */
  answerGrid(result: GridAnswer): Promise<void>;
  /** Every start of a trace sent, in order. */
  starts: { map_id: string; model_id: string; changeable_geometry?: boolean }[];
  /** Answers the latest start of a trace, and waits until the screen shows the answer. */
  answerStart(result: StartAnswer): Promise<void>;
  /** Every stream opened, in order, with whether the screen has closed it. */
  streams: { traceId: string; handlers: StreamHandlers; closed: boolean }[];
  /** Sends events on the latest stream and lets the frame that applies them pass. */
  events(events: readonly unknown[]): void;
  /** The trace of every cancel asked for, in order. */
  cancels: string[];
  /** How the cancels asked for from now on are answered; accepted until a test says otherwise. */
  answerCancelsWith(result: CancelAnswer): void;
  /** The map of every export asked for, in order. */
  exports: string[];
  /** Answers the latest export, and waits until the screen shows the answer. */
  answerExport(result: ExportAnswer): Promise<void>;
  /** Every file handed to the browser to save, in order. */
  saved: { address: string; fileName: string }[];
}

/** The screen as it opens: the real controller, started, with the settings loaded. */
async function openWorkspace(storage: PreferenceStorage | null = null): Promise<Story> {
  const sent: File[] = [];
  const revoked: string[] = [];
  const waiting: ((result: MapAnswer) => void)[] = [];
  const proposals: ((result: ProposalAnswer) => void)[] = [];
  const confirmations: { mapId: string; confirmation: GridConfirmation }[] = [];
  const grids: ((result: GridAnswer) => void)[] = [];
  const starts: Story["starts"] = [];
  const startAnswers: ((result: StartAnswer) => void)[] = [];
  const streams: Story["streams"] = [];
  const cancels: string[] = [];
  let cancelAnswer: CancelAnswer | null = null;
  const exports: string[] = [];
  const exportAnswers: ((result: ExportAnswer) => void)[] = [];
  const saved: Story["saved"] = [];
  let frames: (() => void)[] = [];
  let made = 0;
  let apply: (inputs: readonly TraceInput[]) => void = () => undefined;
  const client: WorkspaceClient = {
    getSettings: () => Promise.resolve({ outcome: "ok", body: storySettings }),
    submitMap: (file) =>
      new Promise<MapAnswer>((resolve) => {
        sent.push(file);
        waiting.push(resolve);
      }),
    // Asked for with every map; never answered in the stories of User Story 1.
    getGridProposal: () =>
      new Promise<ProposalAnswer>((resolve) => {
        proposals.push(resolve);
      }),
    confirmGrid: (mapId, confirmation) =>
      new Promise<GridAnswer>((resolve) => {
        confirmations.push({ mapId, confirmation });
        grids.push(resolve);
      }),
    startTrace: (start) =>
      new Promise<StartAnswer>((resolve) => {
        starts.push(start);
        startAnswers.push(resolve);
      }),
    cancelTrace: (traceId) => {
      cancels.push(traceId);
      return Promise.resolve(cancelAnswer ?? { outcome: "ok", body: { trace_id: traceId } });
    },
    openEventStream: (traceId, handlers) => {
      const stream = { traceId, handlers, closed: false };
      streams.push(stream);
      return {
        close: () => {
          stream.closed = true;
        },
      };
    },
    exportMap: (mapId) =>
      new Promise<ExportAnswer>((resolve) => {
        exports.push(mapId);
        exportAnswers.push(resolve);
      }),
  };
  const controller = createController({
    client,
    requestFrame: (callback) => {
      frames.push(callback);
    },
    saveFile: (address, fileName) => {
      saved.push({ address, fileName });
    },
    defer: (callback) => callback(),
    storage,
    document: { documentElement: { setAttribute: () => undefined, removeAttribute: () => undefined, offsetWidth: 0 } },
    contractVersion: storySettings.contract_version,
    objectUrls: {
      createObjectURL: () => `blob:story-${(made += 1)}`,
      revokeObjectURL: (address) => {
        revoked.push(address);
      },
    },
    traceSeam: (seam) => {
      apply = seam;
    },
  });
  render(<Workspace controller={controller} />);
  await act(() => controller.start());

  const answer = async (result: MapAnswer): Promise<void> => {
    const resolve = waiting.pop();
    if (resolve === undefined) throw new Error("no file is being sent");
    await act(async () => {
      resolve(result);
      await Promise.resolve();
    });
  };
  return {
    controller,
    sent,
    revoked,
    answer,
    accept: () => {
      const file = sent.at(-1);
      if (file === undefined) throw new Error("no file was sent");
      return answer({ outcome: "ok", body: detailsOf(file) });
    },
    reject: (problem) => answer({ outcome: "problem", problem }),
    trace: (inputs) => act(() => apply(inputs)),
    propose: async (result) => {
      const resolve = proposals.at(-1);
      if (resolve === undefined) throw new Error("no proposal was asked for");
      await act(async () => {
        resolve(result);
        await Promise.resolve();
      });
    },
    confirmations,
    answerGrid: async (result) => {
      const resolve = grids.at(-1);
      if (resolve === undefined) throw new Error("no grid was sent");
      await act(async () => {
        resolve(result);
        await Promise.resolve();
      });
    },
    starts,
    answerStart: async (result) => {
      const resolve = startAnswers.at(-1);
      if (resolve === undefined) throw new Error("no trace was started");
      await act(async () => {
        resolve(result);
        await Promise.resolve();
      });
    },
    streams,
    events: (events) => {
      const stream = streams.at(-1);
      if (stream === undefined) throw new Error("no stream was opened");
      act(() => {
        for (const event of events) stream.handlers.onData(JSON.stringify(event));
        const due = frames;
        frames = [];
        for (const frame of due) frame();
      });
    },
    cancels,
    answerCancelsWith: (result) => {
      cancelAnswer = result;
    },
    exports,
    answerExport: async (result) => {
      const resolve = exportAnswers.at(-1);
      if (resolve === undefined) throw new Error("no export was asked for");
      await act(async () => {
        resolve(result);
        await Promise.resolve();
      });
    },
    saved,
  };
}

const dropZone = (): HTMLElement => screen.getByTestId("drop-zone");
const pickerOf = (within_: HTMLElement): HTMLInputElement => {
  const input = within_.querySelector<HTMLInputElement>('input[type="file"]');
  if (input === null) throw new Error("no file picker");
  return input;
};
const panel = (): HTMLElement => screen.getByRole("complementary", { name: "Steps" });
const stepHeaders = (): HTMLElement[] =>
  within(panel())
    .getAllByRole("button")
    .filter((button) => button.hasAttribute("aria-controls"));
const stepHeader = (number: 1 | 2 | 3 | 4 | 5): HTMLElement => stepHeaders()[number - 1] as HTMLElement;
const stepText = (number: 1 | 2 | 3 | 4 | 5): string => stepHeader(number).textContent.replace(/\s+/g, " ").trim();
const mapDetails = (): HTMLElement => screen.getByRole("region", { name: "Map details" });
/** The map: the drawing, named by the file. */
const drawing = (name: string): HTMLElement => within(mapArea()).getByRole("img", { name });
/** The element drops on the map land on. */
const mapSurface = (name: string): HTMLElement => drawing(name).parentElement as HTMLElement;
const dropOn = (target: HTMLElement, ...files: File[]) =>
  fireEvent.drop(target, { dataTransfer: { files, types: ["Files"], items: [] } });
const dialog = (): HTMLDialogElement => document.querySelector("dialog") as HTMLDialogElement;
const textOf = (element: Element): string => element.textContent.replace(/\s+/g, " ").trim();

/** Opens the screen and loads one map through the drop zone. */
async function withMap(name = "crypt.png"): Promise<Story> {
  const story = await openWorkspace();
  dropOn(dropZone(), png(name));
  await story.accept();
  return story;
}

describe("US1, acceptance 1: the workspace opens with no map", () => {
  it("the map area is a drop zone stating the configured formats and limits, with a file picker", async () => {
    await openWorkspace();
    expect(mapArea().contains(dropZone())).toBe(true);
    expect(textOf(within(dropZone()).getByTestId("drop-zone-limits"))).toBe(LIMITS);
    expect(LIMITS).toBe(acceptedImagesMessage(storySettings));
    expect(within(dropZone()).getByRole("button", { name: "Choose an image" })).not.toBeNull();
    expect(pickerOf(dropZone()).accept).toContain("image/webp");
  });

  it("the Map step states the limits with the same sentence, and steps 2 to 5 are unavailable", async () => {
    await openWorkspace();
    expect(within(panel()).getByText(LIMITS)).not.toBeNull();
    expect([1, 2, 3, 4, 5].map((step) => stepText(step as 1))).toEqual([
      "1Map image (current)",
      "2Grid (unavailable)",
      "3Model (unavailable)",
      "4Tracing (unavailable)",
      "5Export (unavailable)",
    ]);
    expect(within(mapDetails()).queryByText(/px/)).toBeNull();
  });
});

describe("US1, acceptance 2 and 3: an accepted image", () => {
  const loadedAsExpected = (story: Story, file: File) => {
    expect(story.sent).toEqual([file]);
    expect(story.sent[0]).toBe(file);
    // The map, from the object URL of the user's own file.
    expect(screen.queryByTestId("drop-zone")).toBeNull();
    expect(drawing("crypt.png").querySelector("image")?.getAttribute("href")).toBe("blob:story-1");
    expect(drawing("crypt.png").getAttribute("viewBox")).toBe("0 0 1680 1120");
    // Name and size above it.
    expect(textOf(mapDetails())).toContain("crypt.png·1,680 × 1,120 px");
    // Step 1 closed, done, with its one-line summary; step 2 open.
    expect(stepText(1)).toBe("1Map image (done) crypt.png");
    expect(stepHeader(1).getAttribute("aria-expanded")).toBe("false");
    expect(stepText(2)).toBe("2Grid (current) Not confirmed");
    expect(stepHeader(2).getAttribute("aria-expanded")).toBe("true");
    expect(stepText(3)).toBe("3Model (not reached)");
    expect(stepHeader(5).hasAttribute("aria-disabled")).toBe(false);
    // The legend is still beneath the map.
    const legend = screen.getByRole("region", { name: "Legend" });
    expect(mapArea().compareDocumentPosition(legend) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  };

  it("dropped on the drop zone: sent, shown as being sent, then the map, its header and the Grid step", async () => {
    const story = await openWorkspace();
    const file = png();
    dropOn(dropZone(), file);
    expect(within(dropZone()).getByRole("progressbar", { name: "Sending “crypt.png”" })).not.toBeNull();
    await story.accept();
    loadedAsExpected(story, file);
  });

  it("picked with the file picker: the same", async () => {
    const user = userEvent.setup();
    const story = await openWorkspace();
    const file = png();
    await user.upload(pickerOf(dropZone()), file);
    await story.accept();
    loadedAsExpected(story, file);
  });

  it("focus is not lost when the picker's button leaves the page: it moves to the step that opened", async () => {
    const user = userEvent.setup();
    const story = await openWorkspace();
    const choose = within(dropZone()).getByRole("button", { name: "Choose an image" });
    // As in a browser: the button is pressed, and the picker hands the file over while the
    // button still has focus.
    await user.click(choose);
    expect(document.activeElement).toBe(choose);
    fireEvent.change(pickerOf(dropZone()), { target: { files: [png()] } });
    await story.accept();
    expect(choose.isConnected).toBe(false);
    expect(document.activeElement).toBe(stepHeader(2));
  });

  it("focus stays on a control that is still there", async () => {
    const story = await openWorkspace();
    const theme = screen.getByRole("switch", { name: "Dark theme" });
    theme.focus();
    dropOn(dropZone(), png());
    await story.accept();
    expect(document.activeElement).toBe(theme);
  });
});

describe("US1, acceptance 4: a rejected file with no map", () => {
  const rejections: [string, Problem, string][] = [
    [
      "too large",
      { kind: "file_too_large", message: "x", limit: { name: "max_file_size_bytes", value: 25 * MEGABYTE } },
      "“huge.png” is too large. The largest file accepted is 25 MB.",
    ],
    [
      "wrong format",
      { kind: "format_not_accepted", message: "x", limit: { name: "accepted_formats", value: ["PNG", "JPG", "WebP"] } },
      "“huge.png” is not in an accepted format. Use PNG, JPG, or WebP.",
    ],
    [
      "too large in dimension",
      { kind: "dimension_too_large", message: "x", limit: { name: "max_image_dimension_px", value: 8192 } },
      "“huge.png” has too many pixels on one side. The longest side accepted is 8,192 px.",
    ],
    ["not an image", { kind: "not_an_image", message: "x" }, "“huge.png” could not be read as an image."],
  ];

  it.each(rejections)("%s: the drop zone names the file and the limit, and no map is loaded", async (_name, problem, sentence) => {
    const story = await openWorkspace();
    dropOn(dropZone(), png("huge.png"));
    await story.reject(problem);
    expect(sentence).toBe(problemMessage(problem, { fileName: "huge.png" }));
    expect(textOf(within(dropZone()).getByRole("status"))).toContain(sentence);
    expect(within(mapArea()).queryByRole("img")).toBeNull();
    expect(textOf(mapDetails())).toBe("Map details");
    expect(stepText(1)).toBe("1Map image (current)");
    expect(stepText(2)).toBe("2Grid (unavailable)");
    // The way on is in place: another file can be chosen.
    dropOn(dropZone(), png());
    await story.accept();
    expect(drawing("crypt.png")).not.toBeNull();
  });

  it("no answer from the backend: said in the drop zone, and the file can be chosen again (FR-066)", async () => {
    const story = await openWorkspace();
    dropOn(dropZone(), png());
    await story.answer({ outcome: "network_failure" });
    expect(textOf(within(dropZone()).getByRole("status"))).toContain(mapNotSentProblem("crypt.png").message);
    dropOn(dropZone(), png());
    await story.accept();
    expect(drawing("crypt.png")).not.toBeNull();
  });
});

describe("US1: more than one file, or no file", () => {
  it("two files on the drop zone: nothing is sent, and the zone says exactly one image is needed", async () => {
    const story = await openWorkspace();
    dropOn(dropZone(), png("a.png"), png("b.png"));
    expect(story.sent).toEqual([]);
    expect(textOf(within(dropZone()).getByRole("status"))).toContain("Exactly one image is needed");
    expect(textOf(within(dropZone()).getByRole("status"))).toContain(tooManyFilesMessage(2));
  });

  it("two files on the map: nothing is sent, the map area says so, and the next file clears it", async () => {
    const story = await withMap();
    dropOn(mapSurface("crypt.png"), png("a.png"), png("b.png"));
    expect(story.sent).toHaveLength(1);
    const notice = within(mapArea()).getByRole("alert");
    expect(textOf(notice)).toContain("Exactly one image is needed");
    expect(textOf(notice)).toContain(tooManyFilesMessage(2));
    expect(drawing("crypt.png")).not.toBeNull();

    dropOn(mapSurface("crypt.png"), png("other.png"));
    expect(within(mapArea()).queryByRole("alert")).toBeNull();
    expect(story.sent).toHaveLength(2);
  });

  it("something that is no file on the map: the map area says so", async () => {
    const story = await withMap();
    fireEvent.drop(mapSurface("crypt.png"), { dataTransfer: { files: [], types: ["text/plain"], items: [] } });
    expect(story.sent).toHaveLength(1);
    expect(textOf(within(mapArea()).getByRole("alert"))).toContain(notAFileMessage());
  });
});

describe("US1, acceptance 5: a rejected file with a map loaded", () => {
  const tooLarge: Problem = {
    kind: "file_too_large",
    message: "x",
    limit: { name: "max_file_size_bytes", value: 25 * MEGABYTE },
  };
  const sentence = "“huge.png” is too large. The largest file accepted is 25 MB.";

  const unchanged = (story: Story) => {
    expect(drawing("crypt.png").querySelector("image")?.getAttribute("href")).toBe("blob:story-1");
    expect(textOf(mapDetails())).toContain("crypt.png·1,680 × 1,120 px");
    expect(stepText(1)).toBe("1Map image (done) crypt.png");
    expect(story.revoked).toEqual([]);
    expect(story.controller.getState().workspace.map?.details.file_name).toBe("crypt.png");
  };

  it("through Replace image: the Map step gives the reason, and the map is unchanged", async () => {
    const user = userEvent.setup();
    const story = await withMap();
    await user.click(stepHeader(1));
    await user.upload(pickerOf(panel()), png("huge.png"));
    expect(within(panel()).getByRole("progressbar", { name: /huge\.png/ })).not.toBeNull();
    await story.reject(tooLarge);
    expect(textOf(within(panel()).getByRole("alert"))).toContain(sentence);
    // Said once: the step is open, so the map area does not repeat it.
    expect(within(mapArea()).queryByRole("alert")).toBeNull();
    expect(stepHeader(1).getAttribute("aria-expanded")).toBe("true");
    unchanged(story);
  });

  it("dropped on the map with the Map step closed: the map area gives the reason, and the map is unchanged", async () => {
    const story = await withMap();
    dropOn(mapSurface("crypt.png"), png("huge.png"));
    expect(within(mapArea()).getByRole("progressbar", { name: /huge\.png/ })).not.toBeNull();
    await story.reject(tooLarge);
    expect(textOf(within(mapArea()).getByRole("alert"))).toContain(sentence);
    expect(textOf(within(mapArea()).getByRole("alert"))).toContain("crypt.png is still loaded.");
    expect(stepHeader(2).getAttribute("aria-expanded")).toBe("true");
    unchanged(story);
  });
});

describe("US1, acceptance 7: replacing a map with no result, without a confirmation", () => {
  it("dropped on the map: sent at once, and the new map takes the place of the old", async () => {
    const story = await withMap();
    const second = png("tower.png");
    dropOn(mapSurface("crypt.png"), second);
    expect(dialog().hasAttribute("open")).toBe(false);
    expect(story.sent.at(-1)).toBe(second);
    await story.answer({ outcome: "ok", body: detailsOf(second, 800, 600) });

    expect(within(mapArea()).queryByRole("img", { name: "crypt.png" })).toBeNull();
    expect(drawing("tower.png").querySelector("image")?.getAttribute("href")).toBe("blob:story-2");
    expect(drawing("tower.png").getAttribute("viewBox")).toBe("0 0 800 600");
    expect(textOf(mapDetails())).toContain("tower.png·800 × 600 px");
    expect(stepText(1)).toBe("1Map image (done) tower.png");
    expect(story.revoked).toEqual(["blob:story-1"]);
  });

  it("through Replace image: the same, and focus moves to the step that opened", async () => {
    const user = userEvent.setup();
    const story = await withMap();
    await user.click(stepHeader(1));
    const replace = within(panel()).getByRole("button", { name: "Replace image" });
    await user.click(replace);
    expect(document.activeElement).toBe(replace);
    fireEvent.change(pickerOf(panel()), { target: { files: [png("tower.png")] } });
    await story.accept();
    expect(drawing("tower.png")).not.toBeNull();
    expect(stepHeader(2).getAttribute("aria-expanded")).toBe("true");
    expect(replace.isConnected).toBe(false);
    expect(document.activeElement).toBe(stepHeader(2));
  });
});

describe("US1, acceptance 6: replacing a map whose result is not downloaded", () => {
  async function withResult(): Promise<Story> {
    const story = await withMap();
    story.trace([traceStarted, ...traceResult]);
    return story;
  }

  it("asks first, in plain words, and sends nothing", async () => {
    const story = await withResult();
    expect(dialog().hasAttribute("open")).toBe(false);
    dropOn(mapSurface("crypt.png"), png("tower.png"));
    expect(dialog().hasAttribute("open")).toBe(true);
    expect(story.sent).toHaveLength(1);
    expect(textOf(dialog())).toContain("Replace the map?");
    expect(textOf(dialog())).toContain("has not been downloaded");
    expect(textOf(dialog())).toContain("tower.png");
    expect(within(dialog()).getByRole("button", { name: "Keep this map", hidden: true })).not.toBeNull();
    expect(within(dialog()).getByRole("button", { name: "Replace the map", hidden: true })).not.toBeNull();
  });

  it("refused: everything is kept", async () => {
    const user = userEvent.setup();
    const story = await withResult();
    const before = story.controller.getState();
    dropOn(mapSurface("crypt.png"), png("tower.png"));
    await user.click(within(dialog()).getByRole("button", { name: "Keep this map", hidden: true }));
    expect(dialog().hasAttribute("open")).toBe(false);
    expect(story.sent).toHaveLength(1);
    expect(story.controller.getState()).toEqual(before);
    expect(story.controller.getState().trace).toBe(before.trace);
    expect(drawing("crypt.png")).not.toBeNull();
  });

  it("confirmed: the file is sent, and the new map replaces the old with its trace", async () => {
    const user = userEvent.setup();
    const story = await withResult();
    const second = png("tower.png");
    dropOn(mapSurface("crypt.png"), second);
    await user.click(within(dialog()).getByRole("button", { name: "Replace the map", hidden: true }));
    expect(dialog().hasAttribute("open")).toBe(false);
    expect(story.sent.at(-1)).toBe(second);
    await story.accept();
    expect(drawing("tower.png")).not.toBeNull();
    expect(story.controller.getState().trace).toEqual(idleTrace);
    expect(story.controller.getState().workspace.grid).toBeNull();
  });

  it("is not asked for through Replace image either when there is no result", async () => {
    const user = userEvent.setup();
    const story = await withMap();
    await user.click(stepHeader(1));
    await user.upload(pickerOf(panel()), png("tower.png"));
    expect(dialog().hasAttribute("open")).toBe(false);
    expect(story.sent).toHaveLength(2);
  });
});

describe("US1: while a trace is running (FR-019)", () => {
  it("a drop on the map sends nothing, and the map area gives the Map step's reason", async () => {
    const user = userEvent.setup();
    const story = await withMap();
    story.trace([traceStarted]);
    dropOn(mapSurface("crypt.png"), png("tower.png"));
    expect(story.sent).toHaveLength(1);
    expect(dialog().hasAttribute("open")).toBe(false);
    expect(textOf(within(mapArea()).getByRole("status"))).toBe(mapLockedMessage());

    await user.click(stepHeader(1));
    const replace = within(panel()).getByRole("button", { name: "Replace image" });
    expect(replace.getAttribute("aria-disabled")).toBe("true");
    expect(describedBy(replace)).toContain(mapLockedMessage());
    expect(drawing("crypt.png")).not.toBeNull();
  });
});

describe("the steps open and close (FR-002, FR-004)", () => {
  it("any step opens once a map is loaded, and one is open at a time", async () => {
    const user = userEvent.setup();
    await withMap();
    // The four steps of which one is open at a time; step 4, Tracing, is open beside them.
    const open = () =>
      [1, 2, 3, 5].filter(
        (step) =>
          stepHeader(step as 1).getAttribute("aria-expanded") === "true",
      );
    expect(open()).toEqual([2]);
    await user.click(stepHeader(1));
    expect(open()).toEqual([1]);
    expect(within(panel()).getByRole("button", { name: "Replace image" })).not.toBeNull();
    await user.click(stepHeader(5));
    expect(open()).toEqual([5]);
    // The Map step stays done whichever step is open.
    expect(stepText(1)).toContain("(done)");
    expect(stepText(2)).toBe("2Grid (current) Not confirmed");
  });
});

// ---------------------------------------------------------------------------------------
// User Story 2, Set and confirm the grid (T072, T073): the Grid step, the grid over the map
// and the map header, over the real controller. The numbers are the specification's.
// ---------------------------------------------------------------------------------------

/** Opens the screen and loads one map of that size, whose proposal is still awaited. */
async function withMapOf(width: number, height: number, name = "crypt.png"): Promise<Story> {
  const story = await openWorkspace();
  const file = png(name);
  dropOn(dropZone(), file);
  await story.answer({ outcome: "ok", body: detailsOf(file, width, height) });
  return story;
}

const proposal = (columns: number, source: "detected" | "estimated" = "detected"): ProposalAnswer => ({
  outcome: "ok",
  body: { available: true, source, columns } satisfies GridProposal,
});

/** What a backend that follows the grid rule answers, for a usable number of columns. */
function gridOf(width: number, height: number, columns: number): ConfirmedGrid {
  const cell = Math.floor(width / columns);
  const rows = Math.floor(height / cell);
  const cropped = columns * cell !== width || rows * cell !== height;
  return {
    columns,
    rows,
    cell_size_px: cell,
    crop_right_px: width - columns * cell,
    crop_bottom_px: height - rows * cell,
    working_width_px: columns * cell,
    working_height_px: rows * cell,
    working_image_url: cropped ? "/api/v1/maps/m/working-image" : null,
  };
}

const columnsField = (): HTMLInputElement =>
  within(panel()).getByRole("textbox", { name: "Columns" }) as HTMLInputElement;
const confirmButton = (): HTMLElement => within(panel()).getByRole("button", { name: "Confirm grid" });
const panelText = (): string => textOf(panel());
const viewBox = (): string | null => drawing("crypt.png").getAttribute("viewBox");
/** The side of the cell the overlay draws, in pixels of the image; null with no overlay. */
const overlayCell = (): number | null => {
  const tile = drawing("crypt.png").querySelector("pattern");
  return tile === null ? null : Number(tile.getAttribute("width"));
};
/** The area the overlay's cells cover: its width and height in pixels of the image. */
const overlayArea = (): number[] => {
  const tile = drawing("crypt.png").querySelector("pattern");
  const area = [...drawing("crypt.png").querySelectorAll("rect")].find(
    (rect) => rect.getAttribute("fill") === `url(#${tile?.id})`,
  );
  return [Number(area?.getAttribute("width")), Number(area?.getAttribute("height"))];
};

async function typeColumns(user: ReturnType<typeof userEvent.setup>, text: string): Promise<void> {
  await user.clear(columnsField());
  if (text !== "") await user.type(columnsField(), text);
}

describe("US2, acceptance 1: the proposal", () => {
  it("is shown as awaited, then with its source, in the field, on the map and in the header", async () => {
    const story = await withMapOf(2800, 2100);
    expect(within(panel()).getByRole("progressbar", { name: "Looking for a grid in the image" })).not.toBeNull();
    expect(columnsField().value).toBe("");
    expect(overlayCell()).toBeNull();
    expect(textOf(mapDetails())).not.toContain("cells");

    await story.propose(proposal(40));
    expect(within(panel()).queryByRole("progressbar")).toBeNull();
    expect(panelText()).toContain("Detected");
    expect(panelText()).toContain("from visible grid lines");
    expect(columnsField().value).toBe("40");
    expect(overlayCell()).toBe(70);
    expect(overlayArea()).toEqual([2800, 2100]);
    expect(textOf(mapDetails())).toContain("crypt.png·2,800 × 2,100 px·40 × 30 cells · 70 px");
    // A proposal is not a confirmed grid (FR-030).
    expect(stepText(2)).toBe("2Grid (current) 40 × 30 · 70 px · not confirmed");
    expect(story.confirmations).toEqual([]);
  });

  it("says Estimated, with what that means, when the image shows no grid", async () => {
    const story = await withMapOf(2800, 2100);
    await story.propose(proposal(28, "estimated"));
    expect(panelText()).toContain("Estimated");
    expect(panelText()).toContain("the image shows no grid, so this is a guess to check");
    expect(columnsField().value).toBe("28");
  });

  it("that cannot be fetched is said in the step, and the field stays usable (FR-066)", async () => {
    const user = userEvent.setup();
    const story = await withMapOf(2800, 2100);
    await story.propose({ outcome: "network_failure" });
    expect(panelText()).toContain("The grid proposal could not be fetched. Enter the number of columns yourself.");
    await typeColumns(user, "40");
    expect(overlayCell()).toBe(70);
  });

  it("that the backend does not have is said with its reason", async () => {
    const story = await withMapOf(2800, 2100);
    await story.propose({ outcome: "ok", body: { available: false, reason: "The image is too dark." } });
    expect(panelText()).toContain("No proposal available. Enter the number of columns yourself.");
    expect(panelText()).toContain("The image is too dark.");
  });
});

describe("US2, acceptance 2: a number of columns that fills the image", () => {
  it("2800 by 2100 at 40: 30 rows, cells of 70 pixels, an exact fit, and 40 by 30 cells on the map", async () => {
    const user = userEvent.setup();
    await withMapOf(2800, 2100);
    await typeColumns(user, "40");
    expect(panelText()).toContain("Rows30");
    expect(panelText()).toContain("Cell size70 px");
    expect(panelText()).toContain("This grid fills the image exactly. No cropping is needed.");
    expect(overlayCell()).toBe(70);
    expect(overlayArea()).toEqual([40 * 70, 30 * 70]);
    expect(textOf(mapDetails())).toContain("40 × 30 cells · 70 px");
  });

  it("the overlay follows the field on every change, for every usable value (FR-029)", async () => {
    const user = userEvent.setup();
    await withMapOf(2800, 2100);
    await user.type(columnsField(), "4");
    expect(overlayCell()).toBe(700);
    await user.type(columnsField(), "0");
    expect(overlayCell()).toBe(70);
    await user.type(columnsField(), "{Backspace}");
    expect(overlayCell()).toBe(700);
    await user.type(columnsField(), "{Backspace}");
    expect(overlayCell()).toBeNull();
    expect(textOf(mapDetails())).not.toContain("cells");
  });

  it("the Grid switch of the header hides the overlay and shows it again, by keyboard", async () => {
    const user = userEvent.setup();
    await withMapOf(2800, 2100);
    await typeColumns(user, "40");
    const control = within(mapDetails()).getByRole("switch", { name: "Grid" }) as HTMLInputElement;
    expect(control.checked).toBe(true);
    control.focus();
    await user.keyboard(" ");
    expect(control.checked).toBe(false);
    expect(overlayCell()).toBeNull();
    // The header still states the grid: only the drawing is hidden.
    expect(textOf(mapDetails())).toContain("40 × 30 cells · 70 px");
    await user.keyboard(" ");
    expect(overlayCell()).toBe(70);
  });
});

describe("US2, acceptance 3: the pairs that fill the image exactly", () => {
  it("2800 by 2100: 40 by 30 and 28 by 21 are offered, and choosing one sets the field", async () => {
    const user = userEvent.setup();
    await withMapOf(2800, 2100);
    await typeColumns(user, "35");
    expect(within(panel()).getByRole("button", { name: "40 × 30" })).not.toBeNull();
    await user.click(within(panel()).getByRole("button", { name: "28 × 21" }));
    expect(columnsField().value).toBe("28");
    expect(overlayCell()).toBe(100);
    expect(panelText()).toContain("Rows21");
    await user.click(within(panel()).getByRole("button", { name: "40 × 30" }));
    expect(columnsField().value).toBe("40");
    expect(overlayCell()).toBe(70);
  });
});

describe("US2, acceptance 4 and 5: a crop is offered", () => {
  it("2000 by 1500 at 30: cells of 66 pixels, 22 rows, and the crop in exact words", async () => {
    const user = userEvent.setup();
    await withMapOf(2000, 1500);
    await typeColumns(user, "30");
    expect(panelText()).toContain("Rows22");
    expect(panelText()).toContain("Cell size66 px");
    expect(panelText()).toContain("20 pixels from the right edge and 48 pixels from the bottom edge");
    // The whole original is still shown, with the grid over the part that would be kept.
    expect(viewBox()).toBe("0 0 2000 1500");
    expect(overlayArea()).toEqual([1980, 1452]);
    expect(textOf(mapDetails())).toContain("2,000 × 1,500 px·30 × 22 cells · 66 px");
  });

  it("without the consent the grid cannot be confirmed, and the image is not cropped", async () => {
    const user = userEvent.setup();
    const story = await withMapOf(2000, 1500);
    await typeColumns(user, "30");
    const consent = within(panel()).getByRole("checkbox", { name: "Crop the image to fit this grid" });
    expect(consent).toHaveProperty("checked", false);
    expect(confirmButton().getAttribute("aria-disabled")).toBe("true");
    expect(describedBy(confirmButton())).toContain("Tick the box above to accept the crop first.");
    await user.click(confirmButton());
    expect(story.confirmations).toEqual([]);
    expect(story.controller.getState().workspace.grid).toBeNull();
    expect(viewBox()).toBe("0 0 2000 1500");
    expect(stepText(2)).toBe("2Grid (current) 30 × 22 · 66 px · not confirmed");
  });
});

describe("US2, acceptance 6: a consented crop is confirmed", () => {
  async function cropConfirmed(user: ReturnType<typeof userEvent.setup>): Promise<Story> {
    const story = await withMapOf(2000, 1500);
    await typeColumns(user, "30");
    await user.click(within(panel()).getByRole("checkbox", { name: "Crop the image to fit this grid" }));
    await user.click(confirmButton());
    expect(story.confirmations).toEqual([
      { mapId: "map-of-crypt.png", confirmation: { columns: 30, crop_consent: true } },
    ]);
    // Awaited, and shown as such (FR-065).
    expect(confirmButton().getAttribute("aria-busy")).toBe("true");
    await story.answerGrid({ outcome: "ok", body: gridOf(2000, 1500, 30) });
    return story;
  }

  it("the map is redrawn at the cropped size, from the user's own image", async () => {
    const story = await cropConfirmed(userEvent.setup());
    expect(viewBox()).toBe("0 0 1980 1452");
    const image = drawing("crypt.png").querySelector("image");
    expect(image?.getAttribute("href")).toBe("blob:story-1");
    expect(image?.getAttribute("width")).toBe("2000");
    expect(image?.getAttribute("height")).toBe("1500");
    // The grid covers what is shown, and no strip is marked as going any more.
    expect(overlayCell()).toBe(66);
    expect(overlayArea()).toEqual([1980, 1452]);
    expect(drawing("crypt.png").querySelectorAll("pattern")).toHaveLength(1);
    // The file is the one the user gave, and its address was not given up.
    expect(story.controller.getState().workspace.map?.file).toBe(story.sent[0]);
    expect(story.sent).toHaveLength(1);
    expect(story.revoked).toEqual([]);
  });

  it("the header shows the cropped size, and the step is done and says confirmed", async () => {
    await cropConfirmed(userEvent.setup());
    expect(textOf(mapDetails())).toContain("crypt.png·1,980 × 1,452 px·30 × 22 cells · 66 px");
    expect(textOf(mapDetails())).not.toContain("2,000");
    expect(stepText(2)).toBe("2Grid (done) 30 × 22 · 66 px · confirmed");
  });

  it("step 3 opens, and focus goes to its header rather than being lost with the button", async () => {
    await cropConfirmed(userEvent.setup());
    expect(stepHeader(2).getAttribute("aria-expanded")).toBe("false");
    expect(stepHeader(3).getAttribute("aria-expanded")).toBe("true");
    expect(stepText(3)).toBe("3Model (current)");
    expect(document.activeElement).toBe(stepHeader(3));
  });

  it("the step, opened again, states the confirmed grid and the cropped size", async () => {
    const user = userEvent.setup();
    await cropConfirmed(user);
    await user.click(stepHeader(2));
    expect(textOf(within(panel()).getByTestId("grid-confirmed"))).toContain(
      "30 × 22 cells of 66 px. The image was cropped to 1,980 × 1,452 px; your file is not changed.",
    );
    expect(within(panel()).queryByRole("button", { name: "Confirm grid" })).toBeNull();
  });

  it("a second confirmation is calculated from the original, never from the cropped image (FR-027)", async () => {
    const user = userEvent.setup();
    const story = await cropConfirmed(user);
    await user.click(stepHeader(2));
    // 40 columns: cells of 50 on the original's 2,000 pixels; of 49 on the cropped 1,980.
    await typeColumns(user, "40");
    expect(story.controller.getState().workspace.grid).toBeNull();
    expect(viewBox()).toBe("0 0 2000 1500");
    expect(textOf(mapDetails())).toContain("2,000 × 1,500 px·40 × 30 cells · 50 px");
    expect(panelText()).toContain("Rows30");
    expect(panelText()).toContain("Cell size50 px");
    expect(panelText()).toContain("This grid fills the image exactly.");
    expect(stepText(2)).toBe("2Grid (current) 40 × 30 · 50 px · not confirmed");

    await user.click(confirmButton());
    expect(story.confirmations.at(-1)).toEqual({
      mapId: "map-of-crypt.png",
      confirmation: { columns: 40, crop_consent: false },
    });
    await story.answerGrid({ outcome: "ok", body: gridOf(2000, 1500, 40) });
    expect(viewBox()).toBe("0 0 2000 1500");
    expect(textOf(mapDetails())).toContain("2,000 × 1,500 px·40 × 30 cells · 50 px");
    expect(stepText(2)).toBe("2Grid (done) 40 × 30 · 50 px · confirmed");
  });
});

describe("US2, acceptance 7: a number of columns that would crop too much", () => {
  it("1000 by 800 at 60: refused with the reason, 58 offered in one click, and not confirmable", async () => {
    const user = userEvent.setup();
    const story = await withMapOf(1000, 800);
    await typeColumns(user, "60");
    expect(panelText()).toContain("This number of columns would cut a whole cell or more off an edge of the image.");
    expect(panelText()).toContain("The nearest that fits is 58 columns.");
    expect(overlayCell()).toBeNull();
    expect(confirmButton().getAttribute("aria-disabled")).toBe("true");
    await user.click(confirmButton());
    expect(story.confirmations).toEqual([]);

    await user.click(within(panel()).getByRole("button", { name: "Use 58" }));
    expect(columnsField().value).toBe("58");
    expect(overlayCell()).toBe(17);
    expect(within(panel()).queryByRole("button", { name: "Use 58" })).toBeNull();
  });

  it("a refusal by the backend is shown under the field, and its Use N sets the field (FR-066)", async () => {
    const user = userEvent.setup();
    const story = await withMapOf(2800, 2100);
    await typeColumns(user, "40");
    await user.click(confirmButton());
    await story.answerGrid({
      outcome: "problem",
      problem: { kind: "crop_too_large", message: "Written by the backend.", nearest_columns: 28 },
    });
    expect(describedBy(columnsField())).toContain("The nearest that fits is 28 columns.");
    expect(story.controller.getState().workspace.grid).toBeNull();
    expect(stepHeader(2).getAttribute("aria-expanded")).toBe("true");

    await user.click(within(panel()).getByRole("button", { name: "Use 28" }));
    expect(columnsField().value).toBe("28");
    // The next change takes the refusal away.
    expect(describedBy(columnsField())).not.toContain("The nearest that fits");
    expect(within(panel()).queryByRole("button", { name: "Use 28" })).toBeNull();
  });

  it("no answer from the backend is said under the field, and confirming again works", async () => {
    const user = userEvent.setup();
    const story = await withMapOf(2800, 2100);
    await typeColumns(user, "40");
    await user.click(confirmButton());
    await story.answerGrid({ outcome: "network_failure" });
    expect(describedBy(columnsField())).toContain(gridNotConfirmedProblem().message);
    expect(columnsField().value).toBe("40");
    expect(drawing("crypt.png")).not.toBeNull();

    await user.click(confirmButton());
    expect(story.confirmations).toHaveLength(2);
    await story.answerGrid({ outcome: "ok", body: gridOf(2800, 2100, 40) });
    expect(stepText(2)).toBe("2Grid (done) 40 × 30 · 70 px · confirmed");
  });
});

describe("US2, acceptance 8: the user's value comes before the proposal", () => {
  it("typed 35 against a proposal of 40: 35 is confirmed, and the proposal never replaces it", async () => {
    const user = userEvent.setup();
    const story = await withMapOf(2800, 2100);
    await story.propose(proposal(40));
    await typeColumns(user, "35");
    await user.click(within(panel()).getByRole("checkbox", { name: "Crop the image to fit this grid" }));
    await user.click(confirmButton());
    expect(story.confirmations).toEqual([
      { mapId: "map-of-crypt.png", confirmation: { columns: 35, crop_consent: true } },
    ]);
    await story.answerGrid({ outcome: "ok", body: gridOf(2800, 2100, 35) });
    expect(story.controller.getState().workspace.grid?.columns).toBe(35);
    expect(story.controller.getState().workspace.columnsInput).toBe("35");
    expect(stepText(2)).toBe("2Grid (done) 35 × 26 · 80 px · confirmed");
  });

  it("a proposal that arrives after the user typed does not replace the text", async () => {
    const user = userEvent.setup();
    const story = await withMapOf(2800, 2100);
    await typeColumns(user, "35");
    await story.propose(proposal(40));
    expect(columnsField().value).toBe("35");
    expect(panelText()).toContain("Detected");
    expect(overlayCell()).toBe(80);
  });
});

describe("US2, acceptance 9: no trace before the grid is confirmed", () => {
  // The state the Start trace button reads, and the step's number; the button itself is in
  // "US3: the Model step" below.
  it("with the grid not confirmed, Start trace is unavailable for that reason, and step 3 is not reached", async () => {
    const user = userEvent.setup();
    const story = await withMapOf(2800, 2100);
    await typeColumns(user, "40");
    expect(startTraceAvailability(story.controller.getState().workspace, false)).toEqual({
      available: false,
      reason: "grid_not_confirmed",
    });
    expect(stepText(3)).toBe("3Model (not reached)");

    await user.click(confirmButton());
    await story.answerGrid({ outcome: "ok", body: gridOf(2800, 2100, 40) });
    expect(startTraceAvailability(story.controller.getState().workspace, false)).not.toEqual({
      available: false,
      reason: "grid_not_confirmed",
    });
  });
});

describe("US2, acceptance 10: changing a confirmed grid", () => {
  async function confirmedWithResult(user: ReturnType<typeof userEvent.setup>): Promise<Story> {
    const story = await withMapOf(2800, 2100);
    await typeColumns(user, "40");
    await user.click(confirmButton());
    await story.answerGrid({ outcome: "ok", body: gridOf(2800, 2100, 40) });
    story.trace([traceStarted, ...traceResult]);
    await user.click(stepHeader(2));
    return story;
  }

  it("with a result not downloaded it asks first; refused, the field and the grid are as they were", async () => {
    const user = userEvent.setup();
    const story = await confirmedWithResult(user);
    await user.type(columnsField(), "0");
    expect(dialog().hasAttribute("open")).toBe(true);
    expect(textOf(dialog())).toContain("Change the grid?");
    expect(columnsField().value).toBe("40");
    await user.click(within(dialog()).getByRole("button", { name: "Keep this grid", hidden: true }));
    expect(columnsField().value).toBe("40");
    expect(stepText(2)).toBe("2Grid (done) 40 × 30 · 70 px · confirmed");
    expect(story.controller.getState().trace.status).toBe("completed");
  });

  it("confirmed, the grid is unconfirmed with the new text, and the trace is cleared", async () => {
    const user = userEvent.setup();
    const story = await confirmedWithResult(user);
    await user.type(columnsField(), "0");
    await user.click(within(dialog()).getByRole("button", { name: "Change the grid", hidden: true }));
    expect(columnsField().value).toBe("400");
    expect(story.controller.getState().workspace.grid).toBeNull();
    expect(story.controller.getState().trace).toEqual(idleTrace);
  });
});

describe("US2, acceptance 11: a value that is not a whole number in the permitted range", () => {
  it.each(["0", "201", "2.5", "abc", "-3"])("“%s” is refused with the permitted range, and cannot be confirmed", async (text) => {
    const user = userEvent.setup();
    const story = await withMapOf(2800, 2100);
    await typeColumns(user, text);
    expect(panelText()).toContain("Enter a whole number of columns from 1 to 200.");
    expect(overlayCell()).toBeNull();
    expect(confirmButton().getAttribute("aria-disabled")).toBe("true");
    await user.click(confirmButton());
    expect(story.confirmations).toEqual([]);
  });
});

describe("US2: while a trace is running (FR-034)", () => {
  it("nothing of the grid can be changed, and the step says why", async () => {
    const user = userEvent.setup();
    const story = await withMapOf(2800, 2100);
    await typeColumns(user, "40");
    await user.click(confirmButton());
    await story.answerGrid({ outcome: "ok", body: gridOf(2800, 2100, 40) });
    story.trace([traceStarted]);
    await user.click(stepHeader(2));
    expect(describedBy(columnsField())).toContain(gridLockedMessage());
    await user.type(columnsField(), "0");
    expect(columnsField().value).toBe("40");
    expect(story.controller.getState().workspace.grid?.columns).toBe(40);
    // The overlay can still be hidden.
    const control = within(mapDetails()).getByRole("switch", { name: "Grid" }) as HTMLInputElement;
    await user.click(control);
    expect(overlayCell()).toBeNull();
  });
});

// ---------------------------------------------------------------------------------------
// User Story 3: trace the map and watch it happen
// ---------------------------------------------------------------------------------------

const TRACE_ID = recordedEvents[0]?.trace_id ?? "";
const statusArea = (): HTMLElement => screen.getByRole("region", { name: "Trace status" });
const liveStatus = (): HTMLElement => within(statusArea()).getByRole("status");
/** The feed is the body of step 4, Tracing, in the panel; the status area holds none. */
const feedRegion = (): HTMLElement | null => within(panel()).queryByRole("region", { name: "Model thinking" });
const feedLines = (): string[] =>
  within(within(panel()).getByRole("region", { name: "Model thinking" }))
    .queryAllByRole("listitem")
    .map(textOf);
const geometry = (): Element | null => drawing("crypt.png").querySelector('[data-layer="geometry"]');
const drawn = (): number => geometry()?.querySelectorAll("[data-shape]").length ?? 0;
const startButton = (): HTMLElement => within(panel()).getByRole("button", { name: "Start trace" });
const geometrySwitch = (): HTMLInputElement =>
  within(mapDetails()).getByRole<HTMLInputElement>("switch", { name: "Traced geometry" });

/** A 1200 by 800 map with a confirmed grid of 12 by 8: the recorded items all lie inside it. */
async function withGrid(): Promise<{ story: Story; user: ReturnType<typeof userEvent.setup> }> {
  const user = userEvent.setup();
  const story = await withMapOf(1200, 800);
  await typeColumns(user, "12");
  await user.click(confirmButton());
  await story.answerGrid({ outcome: "ok", body: gridOf(1200, 800, 12) });
  return { story, user };
}

/** The same, with a model chosen and the trace started: its stream is open. */
async function tracing(): Promise<{ story: Story; user: ReturnType<typeof userEvent.setup> }> {
  const context = await withGrid();
  await context.user.click(within(panel()).getByRole("radio", { name: /Model one/ }));
  await context.user.click(startButton());
  await context.story.answerStart({ outcome: "ok", body: { trace_id: TRACE_ID, events_url: "/somewhere" } });
  return context;
}

describe("US3: the Model step", () => {
  it("opens after the grid is confirmed, with the models of the settings grouped by provider (FR-035)", async () => {
    await withGrid();
    const list = within(panel()).getByRole("radiogroup");
    expect(within(list).getAllByRole("radio").map((radio) => (radio as HTMLInputElement).value)).toEqual([
      "m-1",
      "m-2",
      "m-3",
    ]);
    expect(textOf(list)).toContain("First Provider");
    expect(textOf(list)).toContain("Quick");
  });

  it("shows the selected model's name as the step's summary (FR-003)", async () => {
    const { user } = await withGrid();
    expect(stepText(3)).not.toContain("Model two");
    await user.click(within(panel()).getByRole("radio", { name: /Model two/ }));
    expect(stepText(3)).toContain("Model two");
  });

  it("has Start trace unavailable, with the reason, until a model is chosen (FR-039)", async () => {
    const { story, user } = await withGrid();
    expect(startButton().getAttribute("aria-disabled")).toBe("true");
    expect(describedBy(startButton())).toContain(startUnavailableMessage("no_model_selected"));
    await user.click(startButton());
    expect(story.starts).toHaveLength(0);

    await user.click(within(panel()).getByRole("radio", { name: /Model one/ }));
    expect(startButton().getAttribute("aria-disabled")).toBeNull();
  });

  it("has Start trace unavailable, with the reason, while the grid is not confirmed (US2, acceptance 9)", async () => {
    const user = userEvent.setup();
    const story = await withMapOf(1200, 800);
    await typeColumns(user, "12");
    await user.click(stepHeader(3));
    expect(startButton().getAttribute("aria-disabled")).toBe("true");
    expect(describedBy(startButton())).toContain(startUnavailableMessage("grid_not_confirmed"));
    await user.click(startButton());
    expect(story.starts).toHaveLength(0);
  });

  it("shows or hides the tool calls of the feed with its checkbox, also during a trace (FR-038)", async () => {
    const { story, user } = await tracing();
    story.events(recordedEvents.slice(0, 3));
    expect(feedLines()).toHaveLength(2);
    await user.click(within(panel()).getByRole("checkbox", { name: /tool calls/i }));
    expect(feedLines()).toHaveLength(1);
    expect(feedLines()[0]).toContain("A stone hall with one corridor leading east.");
  });
});

describe("US3, acceptance 1: starting a trace", () => {
  it("sends the map and the model, and shows the start as awaited", async () => {
    const { story, user } = await withGrid();
    await user.click(within(panel()).getByRole("radio", { name: /Model two/ }));
    await user.click(startButton());
    expect(story.starts).toEqual([
      {
        map_id: "map-of-crypt.png",
        model_id: "m-2",
        segment: false,
        changeable_geometry: true,
      },
    ]);
    expect(startButton().getAttribute("aria-busy")).toBe("true");
    expect(textOf(liveStatus())).toBe(traceIdleMessage());
  });

  it("then has Cancel trace in place of Start trace, the list locked, and the status area running", async () => {
    const { story } = await tracing();
    expect(story.streams.map((stream) => stream.traceId)).toEqual([TRACE_ID]);
    expect(within(panel()).queryByRole("button", { name: "Start trace" })).toBeNull();
    expect(within(panel()).getByRole("button", { name: "Cancel trace" })).not.toBeNull();
    const list = within(panel()).getByRole("radiogroup");
    expect(list.getAttribute("aria-disabled")).toBe("true");
    expect(describedBy(list)).toContain(modelsLockedMessage());
    expect(within(statusArea()).getByRole("progressbar", { name: "Trace progress" })).not.toBeNull();
    expect(textOf(liveStatus())).toContain("Model one");
  });

  it("shows a refusal beside the button, and the trace can be started again (FR-066)", async () => {
    const { story, user } = await withGrid();
    await user.click(within(panel()).getByRole("radio", { name: /Model one/ }));
    await user.click(startButton());
    const problem: Problem = { kind: "provider_key_missing", message: "No key." };
    await story.answerStart({ outcome: "problem", problem });
    expect(textOf(within(panel()).getByRole("alert"))).toContain(problemMessage(problem));
    expect(textOf(liveStatus())).toBe(traceIdleMessage());

    await user.click(startButton());
    expect(story.starts).toHaveLength(2);
    expect(within(panel()).queryByRole("alert")).toBeNull();
  });

  it("asks the backend to cancel when Cancel trace is pressed, and waits for the ending", async () => {
    const { story, user } = await tracing();
    await user.click(within(panel()).getByRole("button", { name: "Cancel trace" }));
    expect(story.cancels).toEqual([TRACE_ID]);
    expect(within(statusArea()).getByRole("progressbar", { name: "Trace progress" })).not.toBeNull();
  });
});

describe("US3, acceptance 2 to 4: the trace is watched", () => {
  it("shows the phase and its position in the status area as they arrive (FR-042)", async () => {
    const { story } = await tracing();
    story.events(recordedEvents.slice(0, 1));
    expect(textOf(liveStatus())).toContain("Reading the map");
    expect(textOf(liveStatus())).toContain(phasePositionMessage({ position: 1, total: 3 }));
    story.events(recordedEvents.slice(1, 4));
    expect(textOf(liveStatus())).toContain("Tracing walls");
    expect(textOf(liveStatus())).toContain(phasePositionMessage({ position: 2, total: 3 }));
  });

  it("draws each item on the map as it arrives, before the trace ends (FR-044)", async () => {
    const { story } = await tracing();
    expect(drawn()).toBe(0);
    story.events(recordedEvents.slice(0, 5));
    expect(drawn()).toBe(1);
    story.events(recordedEvents.slice(5, 7));
    expect(drawn()).toBe(2);
    story.events(recordedEvents.slice(7, 10));
    expect(drawn()).toBe(4);
    expect(within(statusArea()).getByRole("progressbar", { name: "Trace progress" })).not.toBeNull();
    // Above the grid: drawn after it.
    const tile = drawing("crypt.png").querySelector("pattern");
    expect(tile).not.toBeNull();
    expect((tile as Element).compareDocumentPosition(geometry() as Element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("shows the feed's lines in the order received (FR-043)", async () => {
    const { story } = await tracing();
    story.events(recordedEvents.slice(0, 7));
    const lines = feedLines();
    expect(lines).toHaveLength(3);
    expect(lines[0]).toContain("A stone hall with one corridor leading east.");
    expect(lines[1]).toContain("crop_region");
    expect(lines[2]).toContain("snap_points");
  });

  it("hides and shows the traced geometry with the switch of the map header (FR-008)", async () => {
    const { story, user } = await tracing();
    story.events(recordedEvents.slice(0, 7));
    expect(geometrySwitch().checked).toBe(true);
    await user.click(geometrySwitch());
    expect(geometrySwitch().checked).toBe(false);
    expect(drawn()).toBe(0);
    // Hidden, not forgotten: what arrives meanwhile is there when it is shown again.
    story.events(recordedEvents.slice(7, 10));
    await user.click(geometrySwitch());
    expect(drawn()).toBe(4);
  });

  it("has the two switches of the map header in order: the grid, then the traced geometry", async () => {
    await withGrid();
    expect(within(mapDetails()).getAllByRole("switch").map(nameOf)).toEqual(["Grid", "Traced geometry"]);
  });
});

describe("US3, acceptance 5: the trace completes", () => {
  it("shows the outcome and counts equal to the items drawn, and opens the Export step (FR-046, SC-010)", async () => {
    const { story } = await tracing();
    story.events(recordedEvents);
    const status = textOf(liveStatus());
    expect(status).toContain(traceOutcomeLabel("completed"));
    expect(status).toContain(itemCountLabel("walls", 2));
    expect(status).toContain(itemCountLabel("portals", 1));
    expect(status).toContain(itemCountLabel("lights", 1));
    expect(drawn()).toBe(4);
    expect(within(statusArea()).queryByRole("progressbar")).toBeNull();
    expect(story.streams[0]?.closed).toBe(true);

    expect(stepHeader(5).getAttribute("aria-expanded")).toBe("true");
    expect(stepHeader(3).getAttribute("aria-expanded")).toBe("false");
    expect(stepText(3)).toContain("Model one");
  });

  it("has Start trace back, and the list unlocked", async () => {
    const { story, user } = await tracing();
    story.events(recordedEvents);
    await user.click(stepHeader(3));
    expect(startButton().getAttribute("aria-disabled")).toBeNull();
    expect(within(panel()).getByRole("radiogroup").getAttribute("aria-disabled")).toBeNull();
  });
});

describe("US3: starting again (FR-051)", () => {
  it("asks first when the result is not downloaded, and replaces geometry and feed once confirmed", async () => {
    const { story, user } = await tracing();
    story.events(recordedEvents);
    await user.click(stepHeader(3));
    await user.click(startButton());
    expect(dialog().hasAttribute("open")).toBe(true);
    expect(textOf(dialog())).toContain("Start a new trace?");
    expect(story.starts).toHaveLength(1);

    await user.click(within(dialog()).getByRole("button", { name: "Start a new trace" }));
    expect(story.starts).toHaveLength(2);
    await story.answerStart({ outcome: "ok", body: { trace_id: "another-trace", events_url: "/somewhere" } });
    expect(drawn()).toBe(0);
    expect(feedLines()).toEqual([]);
    expect(story.streams.at(-1)?.traceId).toBe("another-trace");
  });

  it("keeps the result when the user declines", async () => {
    const { story, user } = await tracing();
    story.events(recordedEvents);
    await user.click(stepHeader(3));
    await user.click(startButton());
    await user.click(within(dialog()).getByRole("button", { name: "Keep this result" }));
    expect(story.starts).toHaveLength(1);
    expect(drawn()).toBe(4);
    expect(feedLines()).toHaveLength(3);
  });
});

describe("US3: progress and outcome are shown beneath the map (FR-005)", () => {
  it("has nothing of phase, progress or outcome in the panel, during a trace and after it; of the counts, only what the file will contain, in the Export step; the feed is there, in step 5", async () => {
    const { story, user } = await tracing();
    story.events(recordedEvents.slice(0, 7));
    const contents = exportContentsMessage({ walls: 2, portals: 1, lights: 1 });
    // The one thing of a trace the panel may state (FR-005 as amended, FR-054): the counts,
    // as what the file will contain. The step's own live region speaks of the download only.
    const onlyTheFileOfTheTrace = (): void => {
      expect(within(panel()).queryByRole("progressbar")).toBeNull();
      expect(within(panel()).queryAllByRole("status").map(textOf).join("")).toBe("");
      const text = panelText().replace(contents, "");
      for (const words of ["Tracing walls", traceOutcomeLabel("completed"), itemCountLabel("walls", 2)]) {
        expect(text).not.toContain(words);
      }
    };
    onlyTheFileOfTheTrace();
    expect(panelText()).not.toContain(contents);
    story.events(recordedEvents.slice(7));
    onlyTheFileOfTheTrace();
    // Both places state the counts once the trace has ended: the status area and the Export step.
    expect(panelText()).toContain(contents);
    expect(textOf(liveStatus())).toContain(itemCountLabel("walls", 2));
    await user.click(stepHeader(3));
    onlyTheFileOfTheTrace();
    expect(panelText()).not.toContain(contents);
  });

  it("has the status area idle, with its sentence and no feed, before any trace", async () => {
    await withGrid();
    expect(textOf(liveStatus())).toBe(traceIdleMessage());
    expect(within(statusArea()).queryByRole("region", { name: "Model thinking" })).toBeNull();
    expect(feedRegion()).toBeNull();
    expect(geometry()).toBeNull();
  });
});

describe("step 4, Tracing: the feed, above Export", () => {
  it("is the fourth step, before Export, and holds the feed and not the status area", async () => {
    const { story } = await tracing();
    story.events(recordedEvents.slice(0, 7));
    expect(stepHeaders()).toHaveLength(5);
    expect(stepText(4).startsWith("4Tracing")).toBe(true);
    expect(stepText(5).startsWith("5Export")).toBe(true);
    expect(stepNumber(4)).not.toBeNull();
    const feed = feedRegion();
    expect(feed).not.toBeNull();
    expect(statusArea().contains(feed)).toBe(false);
    expect(feedLines()).toHaveLength(3);
    expect(feedLines()[0]).toContain("A stone hall");
    // Above Export in the panel's order (FR-056, the owner's decision of 2026-12-14).
    const header = (title: string): HTMLElement =>
      stepHeaders().find((candidate) =>
        candidate.textContent.includes(title),
      ) as HTMLElement;
    expect(
      header("Tracing").compareDocumentPosition(header("Export")) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("before any trace says what it is for, with no feed", async () => {
    await withGrid();
    expect(stepHeader(4).getAttribute("aria-expanded")).toBe("true");
    expect(feedRegion()).toBeNull();
    expect(panelText()).toContain(tracingIdleMessage());
  });

  it("is opened and closed by its own header, and leaves the step that is open alone", async () => {
    const { story, user } = await tracing();
    story.events(recordedEvents.slice(0, 7));
    expect(stepHeader(3).getAttribute("aria-expanded")).toBe("true");
    expect(stepHeader(4).getAttribute("aria-expanded")).toBe("true");
    await user.click(stepHeader(4));
    expect(stepHeader(4).getAttribute("aria-expanded")).toBe("false");
    expect(feedRegion()).toBeNull();
    expect(stepHeader(3).getAttribute("aria-expanded")).toBe("true");
    await user.click(stepHeader(4));
    expect(feedLines()).toHaveLength(3);
  });

  it("is unavailable while no map is loaded", () => {
    render(<Workspace controller={loaded()} />);
    expect(stepHeader(4).getAttribute("aria-disabled")).toBe("true");
  });
});

// ---------------------------------------------------------------------------------------
// User Story 4: download the result
// ---------------------------------------------------------------------------------------

const downloadButton = (): HTMLElement => within(panel()).getByRole("button", { name: "Download Universal VTT file" });
const queryDownloadButton = (): HTMLElement | null => within(panel()).queryByRole("button", { name: /download/i });
const stepNumber = (number: 1 | 2 | 3 | 4 | 5): string | null =>
  stepHeader(number).querySelector("[data-state]")?.getAttribute("data-state") ?? null;
const exportedFile = (fileName = "crypt.dd2vtt"): ExportAnswer => ({
  outcome: "ok",
  body: { file: new Blob(["{}"]), fileName, completeness: "complete" },
});

/** A trace that completed with two walls, a portal and a light: the Export step is open. */
async function traced(): Promise<{ story: Story; user: ReturnType<typeof userEvent.setup> }> {
  const context = await tracing();
  context.story.events(recordedEvents);
  return context;
}

describe("US4, acceptance 1: the Export step after a completed trace", () => {
  it("states what the file will contain and offers the download (FR-054)", async () => {
    await traced();
    expect(panelText()).toContain(exportContentsMessage({ walls: 2, portals: 1, lights: 1 }));
    expect(downloadButton().getAttribute("aria-disabled")).toBeNull();
    expect(stepText(5)).toContain("Ready");
    // Counts equal to the items drawn (SC-010).
    expect(drawn()).toBe(4);
  });

  it("is the current step until the file is downloaded", async () => {
    await traced();
    expect(stepNumber(3)).toBe("done");
    expect(stepNumber(5)).toBe("current");
  });
});

describe("US4, acceptance 2: downloading", () => {
  it("fetches the export of the map and shows the download in progress (FR-065)", async () => {
    const { story, user } = await traced();
    await user.click(downloadButton());
    expect(story.exports).toEqual(["map-of-crypt.png"]);
    expect(downloadButton().getAttribute("aria-busy")).toBe("true");
    expect(story.saved).toEqual([]);
  });

  it("saves the file under the backend's name, and the result counts as downloaded", async () => {
    const { story, user } = await traced();
    await user.click(downloadButton());
    await story.answerExport(exportedFile("crypt.dd2vtt"));
    expect(story.saved.map((file) => file.fileName)).toEqual(["crypt.dd2vtt"]);
    expect(story.controller.getState().workspace.downloaded).toBe(true);
    expect(stepText(5)).toContain("Downloaded");
    expect(stepNumber(5)).toBe("done");
    expect(panelText()).toContain(downloadDoneMessage());
    expect(downloadButton().getAttribute("aria-busy")).toBeNull();
  });

  it("keeps focus on the button through the download, and it can be repeated", async () => {
    const { story, user } = await traced();
    await user.click(downloadButton());
    await story.answerExport(exportedFile());
    expect(document.activeElement).toBe(downloadButton());
    await user.keyboard("{Enter}");
    expect(story.exports).toHaveLength(2);
    await story.answerExport(exportedFile());
    expect(story.saved).toHaveLength(2);
  });

  it("then starts a new trace without asking (FR-051, FR-052)", async () => {
    const { story, user } = await traced();
    await user.click(downloadButton());
    await story.answerExport(exportedFile());
    await user.click(stepHeader(3));
    await user.click(startButton());
    expect(dialog().hasAttribute("open")).toBe(false);
    expect(story.starts).toHaveLength(2);
  });
});

describe("US4, acceptance 3: nothing to export", () => {
  it("says so and offers no download while no trace has placed anything (FR-056)", async () => {
    const { user } = await withGrid();
    await user.click(stepHeader(5));
    expect(panelText()).toContain(exportNothingMessage());
    expect(queryDownloadButton()).toBeNull();
    expect(stepText(5)).toContain("Nothing to export");
    expect(stepNumber(5)).toBe("not_reached");
  });

  it("says the download comes when the trace ends, while one is running", async () => {
    const { story, user } = await tracing();
    story.events(recordedEvents.slice(0, 7));
    await user.click(stepHeader(5));
    expect(panelText()).toContain(exportRunningMessage());
    expect(queryDownloadButton()).toBeNull();
  });

  it("has no summary and cannot be opened before a map is loaded (FR-004)", async () => {
    await openWorkspace();
    expect(stepText(5)).toBe("5Export (unavailable)");
  });
});

describe("US4, acceptance 4: a simulated backend", () => {
  it("says in the Export step that the download is a fixed sample without the map's geometry (FR-058)", async () => {
    const { user } = await withGrid();
    await user.click(stepHeader(5));
    expect(panelText()).toContain(exportSampleMessage());
  });

  it("says so beside the download too, and as the button's description", async () => {
    await traced();
    expect(panelText()).toContain(exportSampleMessage());
    expect(describedBy(downloadButton())).toContain(exportSampleMessage());
  });
});

describe("US4, acceptance 5: a download that fails", () => {
  it("shows the reason in the step, the result is still not downloaded, and it can be tried again (FR-059)", async () => {
    const { story, user } = await traced();
    await user.click(downloadButton());
    await story.answerExport({ outcome: "network_failure" });
    const alert = within(panel()).getByRole("alert");
    expect(textOf(alert)).toContain(downloadNotReceivedMessage());
    expect(story.controller.getState().workspace.downloaded).toBe(false);
    expect(stepText(5)).toContain("Download failed");
    expect(stepNumber(5)).toBe("current");
    expect(panelText()).not.toContain(downloadDoneMessage());
    // The map, the grid, the geometry and the feed are as they were (FR-066).
    expect(drawn()).toBe(4);
    expect(feedLines()).toHaveLength(3);

    await user.click(downloadButton());
    expect(story.exports).toHaveLength(2);
    expect(within(panel()).queryByRole("alert")).toBeNull();
    expect(stepText(5)).toContain("Ready");
    await story.answerExport(exportedFile());
    expect(story.saved).toHaveLength(1);
    expect(stepText(5)).toContain("Downloaded");
  });

  it("shows the backend's own refusal in the screen's words", async () => {
    const { story, user } = await traced();
    const problem: Problem = { kind: "export_unavailable", message: "No file." };
    await user.click(downloadButton());
    await story.answerExport({ outcome: "problem", problem });
    expect(textOf(within(panel()).getByRole("alert"))).toContain(problemMessage(problem));
  });

  it("still asks before a new trace replaces the result", async () => {
    const { story, user } = await traced();
    await user.click(downloadButton());
    await story.answerExport({ outcome: "network_failure" });
    await user.click(stepHeader(3));
    await user.click(startButton());
    expect(dialog().hasAttribute("open")).toBe(true);
    expect(story.starts).toHaveLength(1);
  });
});

describe("US4: a repeated download that fails", () => {
  /** Downloaded once, then a second download that got no answer. */
  async function failedAgain(): Promise<{ story: Story; user: ReturnType<typeof userEvent.setup> }> {
    const context = await traced();
    await context.user.click(downloadButton());
    await context.story.answerExport(exportedFile());
    await context.user.click(downloadButton());
    await context.story.answerExport({ outcome: "network_failure" });
    return context;
  }

  it("reads \"Download failed\" in the step's summary while the error is shown", async () => {
    await failedAgain();
    expect(within(panel()).getByRole("alert")).not.toBeNull();
    expect(stepText(5)).toContain("Download failed");
    expect(stepText(5)).not.toContain("Downloaded");
    expect(panelText()).not.toContain(downloadDoneMessage());
  });

  it("still counts the result as downloaded: the step is done and a new trace starts without asking", async () => {
    const { story, user } = await failedAgain();
    expect(story.controller.getState().workspace.downloaded).toBe(true);
    expect(stepNumber(5)).toBe("done");
    await user.click(stepHeader(3));
    expect(stepText(5)).toContain("Download failed");
    await user.click(startButton());
    expect(dialog().hasAttribute("open")).toBe(false);
    expect(story.starts).toHaveLength(2);
  });

  it("returns to \"Downloaded\" when the error clears with the next attempt", async () => {
    const { story, user } = await failedAgain();
    await user.click(downloadButton());
    expect(within(panel()).queryByRole("alert")).toBeNull();
    expect(stepText(5)).toContain("Downloaded");
    await story.answerExport({ outcome: "network_failure" });
    expect(stepText(5)).toContain("Download failed");
  });

  it("returns to \"Downloaded\" when a retry succeeds", async () => {
    const { story, user } = await failedAgain();
    await user.click(downloadButton());
    await story.answerExport(exportedFile());
    expect(stepText(5)).toContain("Downloaded");
    expect(stepText(5)).not.toContain("Download failed");
    expect(panelText()).toContain(downloadDoneMessage());
    expect(story.saved).toHaveLength(2);
  });
});

describe("US4: Trace again with another model", () => {
  it("opens the Model step, and focus goes to its header rather than being lost with the button", async () => {
    const { user } = await traced();
    await user.click(within(panel()).getByRole("button", { name: "Trace again with another model" }));
    expect(stepHeader(3).getAttribute("aria-expanded")).toBe("true");
    expect(stepHeader(5).getAttribute("aria-expanded")).toBe("false");
    expect(document.activeElement).toBe(stepHeader(3));
    // Nothing was started, and nothing was lost.
    expect(drawn()).toBe(4);
    expect(startButton().getAttribute("aria-disabled")).toBeNull();
  });
});

// --------------------------------------------------------------------
// User Story 5: stop, fail and recover (T096)
// --------------------------------------------------------------------

/** A recorded sequence of the contract that did not complete. */
function recordedSequence(name: "cancelled" | "failed" | "capped"): TraceEvent[] {
  return readFileSync(join(import.meta.dirname, `../../../contracts/workspace/v1/examples/${name}.jsonl`), "utf8")
    .split("\n")
    .filter((line) => line.trim() !== "")
    .map((line) => JSON.parse(line) as TraceEvent);
}

const cancelButton = (): HTMLElement => within(panel()).getByRole("button", { name: "Cancel trace" });
const isPlaced = (event: TraceEvent): boolean => event.type.endsWith("_placed");
const isFeedLine = (event: TraceEvent): boolean => event.type === "reasoning" || event.type === "tool_call";

/** What the user chose before the trace, as the screen states it. */
const chosen = (): { map: string; grid: string; model: string; selected: string | undefined } => ({
  map: stepText(1),
  grid: stepText(2),
  model: stepText(3),
  selected: within(panel())
    .getAllByRole<HTMLInputElement>("radio")
    .find((radio) => radio.checked)?.value,
});

describe("US5, acceptance 1: cancelling a trace", () => {
  const events = recordedSequence("cancelled");
  const before = events.slice(0, -1);

  it("sends one cancel, and shows it as awaited in the step and in the status area (FR-065)", async () => {
    const { story, user } = await tracing();
    story.events(before);
    await user.click(cancelButton());

    expect(story.cancels).toEqual([TRACE_ID]);
    expect(cancelButton().getAttribute("aria-busy")).toBe("true");
    expect(textOf(liveStatus())).toContain(traceCancellingMessage());
    // Still running until the backend says otherwise (FR-047).
    expect(within(statusArea()).getByRole("progressbar", { name: "Trace progress" })).not.toBeNull();
    expect(story.streams.at(-1)?.closed).toBe(false);

    await user.click(cancelButton());
    await user.keyboard("{Enter}");
    expect(story.cancels).toHaveLength(1);
  });

  it("when the ending arrives, states that the trace was cancelled and returns the button to Start trace", async () => {
    const { story, user } = await tracing();
    story.events(before);
    await user.click(cancelButton());
    const button = cancelButton();
    story.events(events.slice(-1));

    expect(textOf(liveStatus())).toContain(traceOutcomeLabel("cancelled"));
    expect(textOf(liveStatus())).not.toContain(traceCancellingMessage());
    expect(within(statusArea()).queryByRole("progressbar")).toBeNull();
    expect(within(panel()).queryByRole("button", { name: "Cancel trace" })).toBeNull();
    // The same button, so focus is where it was; it is ready for the next trace.
    expect(startButton()).toBe(button);
    expect(document.activeElement).toBe(button);
    expect(startButton().getAttribute("aria-busy")).toBeNull();
    expect(startButton().getAttribute("aria-disabled")).toBeNull();
    expect(within(panel()).getByRole("radiogroup").getAttribute("aria-disabled")).toBeNull();
    expect(story.streams.at(-1)?.closed).toBe(true);
  });

  it("keeps everything received: the geometry, the feed and the counts (SC-008)", async () => {
    const { story, user } = await tracing();
    story.events(before);
    const lines = feedLines();
    const items = drawn();
    expect(items).toBe(before.filter(isPlaced).length);
    expect(lines).toHaveLength(before.filter(isFeedLine).length);

    await user.click(cancelButton());
    expect(drawn()).toBe(items);
    expect(feedLines()).toEqual(lines);
    story.events(events.slice(-1));
    expect(drawn()).toBe(items);
    expect(feedLines()).toEqual(lines);
    expect(textOf(liveStatus())).toContain(`${items} ${itemCountLabel("walls", items)}`);
  });

  it("changes nothing else: the map, the grid, the selected model and the open step (FR-047)", async () => {
    const { story, user } = await tracing();
    story.events(before);
    const was = chosen();
    const view = viewBox();
    await user.click(cancelButton());
    story.events(events.slice(-1));

    expect(chosen()).toEqual(was);
    expect(was.selected).toBe("m-1");
    expect(viewBox()).toBe(view);
    expect(drawing("crypt.png")).not.toBeNull();
    expect(stepHeader(3).getAttribute("aria-expanded")).toBe("true");
    expect(story.controller.getState().workspace.grid).not.toBeNull();
  });

  it("takes whatever ending the backend sends: a trace that completed first is complete (CR-003)", async () => {
    const { story, user } = await tracing();
    story.events(recordedEvents.slice(0, -1));
    await user.click(cancelButton());
    story.events(recordedEvents.slice(-1));
    expect(textOf(liveStatus())).toContain(traceOutcomeLabel("completed"));
    expect(textOf(liveStatus())).not.toContain(traceCancellingMessage());
  });
});

describe.each(["failed", "capped"] as const)("US5, acceptance 2 and 3: a trace that ends as %s", (name) => {
  const events = recordedSequence(name);
  const reason = (events.at(-1) as { reason: string }).reason;

  it("shows the outcome and the backend's reason in the status area (FR-048)", async () => {
    const { story } = await tracing();
    story.events(events);
    expect(textOf(liveStatus())).toContain(traceOutcomeLabel(name));
    expect(textOf(liveStatus())).toContain(reason);
    expect(within(statusArea()).queryByRole("progressbar")).toBeNull();
    // Said where it happened, beneath the map, and not as a refusal in the panel.
    expect(within(panel()).queryByRole("alert")).toBeNull();
  });

  it("keeps the geometry and the feed", async () => {
    const { story } = await tracing();
    story.events(events.slice(0, -1));
    const lines = feedLines();
    const items = drawn();
    expect(items).toBeGreaterThan(0);
    story.events(events.slice(-1));
    expect(drawn()).toBe(items);
    expect(feedLines()).toEqual(lines);
  });

  it("leaves the map, the grid and the selected model as they were, with no reload (acceptance 6)", async () => {
    const { story } = await tracing();
    story.events(events.slice(0, -1));
    const was = chosen();
    story.events(events.slice(-1));
    expect(chosen()).toEqual(was);
    expect(stepHeader(3).getAttribute("aria-expanded")).toBe("true");
    expect(story.sent).toHaveLength(1);
  });

  it("has Start trace available as the retry: it asks first, the result not being downloaded (FR-050, FR-051)", async () => {
    const { story, user } = await tracing();
    story.events(events);
    expect(startButton().getAttribute("aria-disabled")).toBeNull();
    expect(within(panel()).getByRole("radiogroup").getAttribute("aria-disabled")).toBeNull();

    await user.click(startButton());
    expect(dialog().hasAttribute("open")).toBe(true);
    expect(story.starts).toHaveLength(1);
    await user.click(within(dialog()).getByRole("button", { name: "Start a new trace" }));
    expect(story.starts).toEqual([
        {
          map_id: "map-of-crypt.png",
          model_id: "m-1",
          segment: false,
          changeable_geometry: true,
        },
        {
          map_id: "map-of-crypt.png",
          model_id: "m-1",
          segment: false,
          changeable_geometry: true,
        },
    ]);
  });
});

describe("US5: retrying a stopped trace that placed nothing", () => {
  it.each(["cancelled", "failed", "capped"] as const)("after %s, starts again at once, with no question", async (name) => {
    const { story, user } = await tracing();
    const sequence = recordedSequence(name);
    const first = sequence[0] as TraceEvent;
    const last = { ...(sequence.at(-1) as TraceEvent), seq: 2, counts: { walls: 0, portals: 0, lights: 0 } };
    story.events([first, last]);
    expect(textOf(liveStatus())).toContain(traceOutcomeLabel(name));
    expect(drawn()).toBe(0);

    await user.click(startButton());
    expect(dialog().hasAttribute("open")).toBe(false);
    expect(story.starts).toHaveLength(2);
  });
});

describe.each(["cancelled", "failed", "capped"] as const)(
  "US5, acceptance 4: the Export step after a trace that ended as %s with geometry",
  (name) => {
    const events = recordedSequence(name);
    const counts = (events.at(-1) as { counts: { walls: number; portals: number; lights: number } }).counts;

    /** The trace ended that way, and the user opened the Export step. */
    async function stopped(): Promise<{ story: Story; user: ReturnType<typeof userEvent.setup> }> {
      const context = await tracing();
      context.story.events(events);
      await context.user.click(stepHeader(5));
      return context;
    }

    it("is not opened for the user: the outcome is beneath the map, and the step says \"Incomplete trace\"", async () => {
      const { story } = await tracing();
      story.events(events);
      expect(stepHeader(5).getAttribute("aria-expanded")).toBe("false");
      expect(stepText(5)).toContain(exportIncompleteTitle());
    });

    it("shows the \"incomplete trace\" warning listing what the file will contain (FR-055)", async () => {
      await stopped();
      const warning = within(panel()).getByText(exportIncompleteTitle(), { selector: "[data-tone] *" }).closest("[data-tone]");
      expect(warning?.getAttribute("data-tone")).toBe("warning");
      expect(textOf(warning as Element)).toContain(exportIncompleteMessage(counts, name));
      // The same counts as the status area and as the items drawn (SC-010).
      expect(drawn()).toBe(counts.walls + counts.portals + counts.lights);
      expect(textOf(liveStatus())).toContain(`${counts.walls} ${itemCountLabel("walls", counts.walls)}`);
    });

    it("has the warning above the sample notice, and both above the download", async () => {
      await stopped();
      const warning = within(panel()).getByText(exportIncompleteMessage(counts, name));
      const sample = within(panel()).getByText(exportSampleMessage());
      expect(warning.compareDocumentPosition(sample) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      expect(sample.compareDocumentPosition(downloadButton()) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      expect(sample.closest("[data-tone]")?.getAttribute("data-tone")).toBe("info");
    });

    it("downloads what there is, in one action, and the result then counts as downloaded (SC-009)", async () => {
      const { story, user } = await stopped();
      await user.click(downloadButton());
      expect(story.exports).toEqual(["map-of-crypt.png"]);
      await story.answerExport({
        outcome: "ok",
        body: { file: new Blob(["{}"]), fileName: "crypt.dd2vtt", completeness: "partial" },
      });
      expect(story.saved.map((file) => file.fileName)).toEqual(["crypt.dd2vtt"]);
      expect(stepText(5)).toContain("Downloaded");
      // Still said, beside the download that was made of it.
      expect(panelText()).toContain(exportIncompleteMessage(counts, name));

      // Downloaded: the retry starts with no question.
      await user.click(stepHeader(3));
      await user.click(startButton());
      expect(dialog().hasAttribute("open")).toBe(false);
      expect(story.starts).toHaveLength(2);
    });
  },
);

describe.each(["cancelled", "failed", "capped"] as const)(
  "US5, acceptance 5: the Export step after a trace that ended as %s with nothing placed",
  (name) => {
    it("states that there is nothing to export, with no warning and no download (FR-056)", async () => {
      const { story, user } = await tracing();
      const sequence = recordedSequence(name);
      const last = { ...(sequence.at(-1) as TraceEvent), seq: 2, counts: { walls: 0, portals: 0, lights: 0 } };
      story.events([sequence[0] as TraceEvent, last]);
      await user.click(stepHeader(5));

      expect(panelText()).toContain(exportNothingMessage());
      expect(panelText()).not.toContain(exportIncompleteTitle());
      expect(stepText(5)).toContain("Nothing to export");
      expect(queryDownloadButton()).toBeNull();
      expect(panel().querySelector('[data-tone="warning"]')).toBeNull();

      // "Trace again" opens the Model step, as it does beside a result.
      await user.click(within(panel()).getByRole("button", { name: "Trace again with another model" }));
      expect(stepHeader(3).getAttribute("aria-expanded")).toBe("true");
      expect(startButton().getAttribute("aria-disabled")).toBeNull();
      // It starts nothing by itself.
      expect(story.starts).toHaveLength(1);
    });

    it("is not offered before any trace: there is none to do again", async () => {
      const { user } = await withGrid();
      await user.click(stepHeader(5));
      expect(panelText()).toContain(exportNothingMessage());
      expect(within(panel()).queryByRole("button", { name: "Trace again with another model" })).toBeNull();
    });
  },
);

// --------------------------------------------------------------------
// User Story 5: failures shown where they happen, recovered in place (T098, FR-066)
// --------------------------------------------------------------------

const loadAgainButton = (): HTMLElement => within(panel()).getByRole("button", { name: loadMapAgainLabel() });
const queryLoadAgain = (): HTMLElement | null => within(panel()).queryByRole("button", { name: loadMapAgainLabel() });
const MAP_GONE: Problem = { kind: "map_not_found", message: "Gone." };

describe("US5: the connection to a running trace is lost", () => {
  it("says so in the status area, keeps what was received, and Start trace is the retry", async () => {
    const { story, user } = await tracing();
    story.events(recordedEvents.slice(0, 5));
    const lines = feedLines();
    expect(drawn()).toBe(1);

    act(() => story.streams.at(-1)?.handlers.onLost());
    story.events([]);

    expect(textOf(liveStatus())).toContain(traceOutcomeLabel("failed"));
    expect(textOf(liveStatus())).toContain(connectionLostMessage());
    expect(drawn()).toBe(1);
    expect(feedLines()).toEqual(lines);
    expect(story.streams.at(-1)?.closed).toBe(true);
    expect(stepText(1)).toContain("crypt.png");
    expect(startButton().getAttribute("aria-disabled")).toBeNull();

    // A new trace on the same map, with no reload: asked first, the result not being downloaded.
    await user.click(startButton());
    await user.click(within(dialog()).getByRole("button", { name: "Start a new trace" }));
    await story.answerStart({ outcome: "ok", body: { trace_id: "trace-second", events_url: "/elsewhere" } });
    expect(story.streams.map((stream) => stream.traceId)).toEqual([TRACE_ID, "trace-second"]);
    expect(drawn()).toBe(0);
    expect(within(panel()).getByRole("button", { name: "Cancel trace" })).not.toBeNull();
  });

  it("is the same for a gap in the sequence: events were lost", async () => {
    const { story } = await tracing();
    story.events([recordedEvents[0], recordedEvents[1], recordedEvents[3]]);
    expect(textOf(liveStatus())).toContain(connectionLostMessage());
    expect(story.streams.at(-1)?.closed).toBe(true);
  });
});

describe("US5: a cancel that fails", () => {
  it("is said beside the button, the trace goes on, and the cancel can be asked for again", async () => {
    const { story, user } = await tracing();
    story.events(recordedEvents.slice(0, 5));
    story.answerCancelsWith({ outcome: "network_failure" });
    await user.click(cancelButton());

    const alert = within(panel()).getByRole("alert");
    expect(textOf(alert)).toContain(traceNotCancelledTitle());
    expect(textOf(alert)).toContain(traceNotCancelledProblem().message);
    // Still running, and not said to be cancelling.
    expect(cancelButton().getAttribute("aria-busy")).toBeNull();
    expect(textOf(liveStatus())).not.toContain(traceCancellingMessage());
    expect(textOf(liveStatus())).toContain("Tracing walls");
    expect(drawn()).toBe(1);
    expect(queryLoadAgain()).toBeNull();

    story.answerCancelsWith({ outcome: "ok", body: { trace_id: TRACE_ID } });
    await user.click(cancelButton());
    expect(story.cancels).toEqual([TRACE_ID, TRACE_ID]);
    expect(within(panel()).queryByRole("alert")).toBeNull();
    expect(cancelButton().getAttribute("aria-busy")).toBe("true");
  });

  it("because the backend no longer has the trace ends the trace, and offers only a new trace; the map again once that says the map is gone", async () => {
    const { story, user } = await tracing();
    story.events(recordedEvents.slice(0, 3));
    story.answerCancelsWith({ outcome: "problem", problem: { kind: "trace_not_found", message: "Gone." } });
    await user.click(cancelButton());

    expect(textOf(liveStatus())).toContain(connectionLostMessage());
    expect(textOf(within(panel()).getByRole("alert"))).toContain(traceNotCancelledTitle());
    expect(startButton().getAttribute("aria-disabled")).toBeNull();
    expect(queryLoadAgain()).toBeNull();

    // Nothing was placed, so the new trace is asked for at once. The map is gone as well.
    await user.click(startButton());
    await story.answerStart({ outcome: "problem", problem: MAP_GONE });
    expect(textOf(within(panel()).getByRole("alert"))).toContain(problemMessage(MAP_GONE));
    await user.click(loadAgainButton());
    expect(story.sent).toHaveLength(2);
    expect(story.sent[1]).toBe(story.sent[0]);
  });
});

describe("US5: the backend no longer has the map (plan.md, \"Failures\")", () => {
  it("at the start of a trace: said beside the button, with the map loaded again in one action", async () => {
    const { story, user } = await withGrid();
    await user.click(within(panel()).getByRole("radio", { name: /Model one/ }));
    await user.click(startButton());
    await story.answerStart({ outcome: "problem", problem: MAP_GONE });
    expect(textOf(within(panel()).getByRole("alert"))).toContain(problemMessage(MAP_GONE));

    await user.click(loadAgainButton());
    // The file the screen holds, sent again: nothing was chosen anew.
    expect(story.sent).toHaveLength(2);
    expect(story.sent[1]).toBe(story.sent[0]);
    await story.accept();

    // A new map for the backend: its grid is to be confirmed again, and the refusal is gone.
    expect(stepText(1)).toContain("crypt.png");
    expect(stepHeader(2).getAttribute("aria-expanded")).toBe("true");
    expect(within(panel()).queryByRole("alert")).toBeNull();
    expect(queryLoadAgain()).toBeNull();
    expect(story.controller.getState().workspace.grid).toBeNull();
    expect(story.controller.getState().workspace.selectedModelId).toBe("m-1");
  });

  it("at the grid proposal: said in the Grid step in place of the generic failure, with the same recovery", async () => {
    const story = await withMapOf(1200, 800);
    const user = userEvent.setup();
    await story.propose({ outcome: "problem", problem: MAP_GONE });
    expect(panelText()).toContain(problemMessage(MAP_GONE));
    expect(panelText()).not.toContain("could not be fetched");

    await user.click(loadAgainButton());
    expect(story.sent).toHaveLength(2);
    expect(story.sent[1]).toBe(story.sent[0]);
    await story.accept();
    // The map is the backend's again, and its proposal is awaited anew.
    expect(queryLoadAgain()).toBeNull();
    expect(panelText()).not.toContain(problemMessage(MAP_GONE));
  });

  it("at the confirmation of a grid: said under the field, with the same recovery", async () => {
    const user = userEvent.setup();
    const story = await withMapOf(1200, 800);
    await typeColumns(user, "12");
    await user.click(confirmButton());
    await story.answerGrid({ outcome: "problem", problem: MAP_GONE });
    expect(panelText()).toContain(problemMessage(MAP_GONE));

    await user.click(loadAgainButton());
    expect(story.sent).toHaveLength(2);
    expect(story.sent[1]).toBe(story.sent[0]);
  });

  it("at the download: said in the Export step; loading again does not ask, the result being out of reach already", async () => {
    const { story, user } = await traced();
    await user.click(downloadButton());
    await story.answerExport({ outcome: "problem", problem: MAP_GONE });
    const alert = within(panel()).getByRole("alert");
    expect(textOf(alert)).toContain(problemMessage(MAP_GONE));
    expect(drawn()).toBe(4);

    await user.click(within(alert).getByRole("button", { name: loadMapAgainLabel() }));
    // One action: the file is sent at once, and nothing is asked.
    expect(document.querySelector("dialog[open]")).toBeNull();
    expect(story.sent).toHaveLength(2);
    expect(story.sent[1]).toBe(story.sent[0]);
    await story.accept();
    expect(drawn()).toBe(0);
    expect(stepHeader(2).getAttribute("aria-expanded")).toBe("true");
  });

  it("after a stopped trace with geometry: the start refused with the map gone, and the map loaded again with no question", async () => {
    const { story, user } = await tracing();
    story.events(recordedEvents.slice(0, 5));
    act(() => story.streams.at(-1)?.handlers.onLost());
    story.events([]);
    expect(drawn()).toBe(1);

    await user.click(startButton());
    await user.click(within(dialog()).getByRole("button", { name: "Start a new trace" }));
    await story.answerStart({ outcome: "problem", problem: MAP_GONE });
    await user.click(loadAgainButton());
    expect(document.querySelector("dialog[open]")).toBeNull();
    expect(story.sent).toHaveLength(2);
    expect(story.sent[1]).toBe(story.sent[0]);
  });

  it("is not offered for a refusal of another kind", async () => {
    const { story, user } = await withGrid();
    await user.click(within(panel()).getByRole("radio", { name: /Model one/ }));
    await user.click(startButton());
    await story.answerStart({ outcome: "problem", problem: { kind: "provider_key_missing", message: "No key." } });
    expect(within(panel()).getByRole("alert")).not.toBeNull();
    expect(queryLoadAgain()).toBeNull();
  });
});

// ---------------------------------------------------------------------------------------
// User Story 6: the model and what is remembered
// ---------------------------------------------------------------------------------------

/** A storage the test can read, holding what an earlier visit left, if anything. */
function storageWith(remembered?: Record<string, unknown>): PreferenceStorage & { stored(): Record<string, unknown> } {
  const items = new Map<string, string>();
  if (remembered !== undefined) items.set(PREFERENCES_KEY, JSON.stringify(remembered));
  return {
    getItem: (key) => items.get(key) ?? null,
    setItem: (key, value) => void items.set(key, value),
    stored: () => JSON.parse(items.get(PREFERENCES_KEY) ?? "{}") as Record<string, unknown>,
  };
}

/** Opens the screen on that storage and loads a map, so that the Model step can be opened. */
async function returning(storage: PreferenceStorage | null): Promise<{ story: Story; user: ReturnType<typeof userEvent.setup> }> {
  const user = userEvent.setup();
  const story = await openWorkspace(storage);
  const file = png("crypt.png");
  dropOn(dropZone(), file);
  await story.answer({ outcome: "ok", body: detailsOf(file, 1200, 800) });
  await user.click(stepHeader(3));
  return { story, user };
}

const modelRadio = (name: RegExp): HTMLInputElement => within(panel()).getByRole<HTMLInputElement>("radio", { name });
const lastUsedMarks = (): HTMLElement[] => within(panel()).queryAllByText(lastUsedLabel());

describe("US6, acceptance 3 and 4: the model of the last visit (FR-037)", () => {
  it("is selected and marked \"Last used\" when it is still offered and its provider has a key", async () => {
    await returning(storageWith({ lastModelId: "m-2" }));
    expect(modelRadio(/Model two/).checked).toBe(true);
    expect(lastUsedMarks()).toHaveLength(1);
    expect(modelRadio(/Model two/).closest("label")?.textContent).toContain(lastUsedLabel());
    expect(stepText(3)).toContain("Model two");
  });

  it("nothing is selected or marked on a first visit, and Start trace says a model is to be chosen", async () => {
    const { story, user } = await returning(storageWith());
    expect(within(panel()).getAllByRole<HTMLInputElement>("radio").some((radio) => radio.checked)).toBe(false);
    expect(lastUsedMarks()).toHaveLength(0);
    expect(startButton().getAttribute("aria-disabled")).toBe("true");
    await user.click(stepHeader(2));
    await typeColumns(user, "12");
    await user.click(confirmButton());
    await story.answerGrid({ outcome: "ok", body: gridOf(1200, 800, 12) });
    // The grid is confirmed: the one thing missing is the model.
    expect(describedBy(startButton())).toContain(startUnavailableMessage("no_model_selected"));
  });

  it.each([
    ["its provider has no key", "m-3"],
    ["it is no longer offered", "m-gone"],
  ])("nothing is selected or marked when %s", async (_name, lastModelId) => {
    await returning(storageWith({ lastModelId }));
    expect(within(panel()).getAllByRole<HTMLInputElement>("radio").some((radio) => radio.checked)).toBe(false);
    expect(lastUsedMarks()).toHaveLength(0);
    expect(startButton().getAttribute("aria-disabled")).toBe("true");
  });

  it("the mark stays where it is when another model is selected, and moves when a trace starts with that one", async () => {
    const storage = storageWith({ lastModelId: "m-2" });
    const user = userEvent.setup();
    const story = await openWorkspace(storage);
    const file = png("crypt.png");
    dropOn(dropZone(), file);
    await story.answer({ outcome: "ok", body: detailsOf(file, 1200, 800) });
    await typeColumns(user, "12");
    await user.click(confirmButton());
    await story.answerGrid({ outcome: "ok", body: gridOf(1200, 800, 12) });

    await user.click(modelRadio(/Model one/));
    expect(modelRadio(/Model two/).closest("label")?.textContent).toContain(lastUsedLabel());
    expect(storage.stored().lastModelId).toBe("m-2");

    await user.click(startButton());
    await story.answerStart({ outcome: "ok", body: { trace_id: TRACE_ID, events_url: "/elsewhere" } });
    expect(lastUsedMarks()).toHaveLength(1);
    expect(modelRadio(/Model one/).closest("label")?.textContent).toContain(lastUsedLabel());
    expect(storage.stored().lastModelId).toBe("m-1");
  });
});

describe("US6, acceptance 5: the theme and the tool-call setting are kept", () => {
  it("opens with what the last visit left, and writes each when it is changed", async () => {
    const storage = storageWith({ theme: "light", showToolCalls: false });
    const { story, user } = await returning(storage);
    expect(story.controller.getState().workspace.theme).toBe("light");
    const toolCalls = within(panel()).getByRole<HTMLInputElement>("checkbox", { name: showToolCallsLabel() });
    expect(toolCalls.checked).toBe(false);

    await user.click(toolCalls);
    expect(storage.stored()).toEqual({
      lastModelId: null,
      showToolCalls: true,
      theme: "light",
      segmentMap: null,
    });
    await user.click(screen.getByRole("switch", { name: "Dark theme" }));
    expect(storage.stored()).toEqual({
      lastModelId: null,
      showToolCalls: true,
      theme: "dark",
      segmentMap: null,
    });
  });
});
