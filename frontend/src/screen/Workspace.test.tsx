import { readFileSync } from "node:fs";
import { join } from "node:path";

import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";

import type { MapDetails, Problem, Settings, Theme } from "../contract/generated/api";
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
  mapLockedMessage,
  mapNotSentProblem,
  notAFileMessage,
  problemMessage,
  tooManyFilesMessage,
} from "../workspace/messages";
import { initialWorkspace, type SettingsState, type WorkspaceState } from "../workspace/state";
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
    answerConfirmation: () => Promise.resolve(),
    setColumns: () => undefined,
    setCropConsent: () => undefined,
    confirmGrid: () => Promise.resolve(),
    setLayer: () => undefined,
    openStep: () => undefined,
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
    expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(4);
  });

  it("the legend names walls, portals and light sources beneath the map (FR-010)", () => {
    render(<Workspace controller={loaded()} />);
    const legend = screen.getByRole("region", { name: "Legend" });
    const entries = within(legend).getAllByRole("listitem").map((entry) => entry.textContent);
    expect(entries).toEqual(["Walls", "Portals", "Light sources"]);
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

  it("holds the four steps in order, the first current and open", () => {
    render(<Workspace controller={loaded()} />);
    expect(steps().map((step) => step.textContent.replace(/\s+/g, " ").trim())).toEqual([
      "1Map image (current)",
      "2Grid (unavailable)",
      "3Model (unavailable)",
      "4Export (unavailable)",
    ]);
    expect(steps()[0]?.getAttribute("aria-expanded")).toBe("true");
  });

  it("steps 2 to 4 are unavailable, closed, and say why in plain words", async () => {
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
    for (let stop = 0; stop < 6; stop += 1) {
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
      "4Export (unavailable)",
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

const MEGABYTE = 1024 * 1024;

const storySettings = settings({
  accepted_formats: [
    { id: "png", label: "PNG", media_type: "image/png", extensions: [".png"] },
    { id: "jpeg", label: "JPG", media_type: "image/jpeg", extensions: [".jpg", ".jpeg"] },
    { id: "webp", label: "WebP", media_type: "image/webp", extensions: [".webp"] },
  ],
  max_image_dimension_px: 8192,
  max_file_size_bytes: 25 * MEGABYTE,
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
}

/** The screen as it opens: the real controller, started, with the settings loaded. */
async function openWorkspace(): Promise<Story> {
  const sent: File[] = [];
  const revoked: string[] = [];
  const waiting: ((result: MapAnswer) => void)[] = [];
  let made = 0;
  let apply: (inputs: readonly TraceInput[]) => void = () => undefined;
  const unused = (): never => {
    throw new Error("not used by these tests");
  };
  const client: WorkspaceClient = {
    getSettings: () => Promise.resolve({ outcome: "ok", body: storySettings }),
    submitMap: (file) =>
      new Promise<MapAnswer>((resolve) => {
        sent.push(file);
        waiting.push(resolve);
      }),
    // Asked for with every map; never answered in the stories of User Story 1.
    getGridProposal: () => new Promise(() => undefined),
    confirmGrid: unused,
    startTrace: unused,
    cancelTrace: unused,
    openEventStream: unused,
    exportMap: unused,
  };
  const controller = createController({
    client,
    storage: null,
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
const stepHeader = (number: 1 | 2 | 3 | 4): HTMLElement => stepHeaders()[number - 1] as HTMLElement;
const stepText = (number: 1 | 2 | 3 | 4): string => stepHeader(number).textContent.replace(/\s+/g, " ").trim();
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

  it("the Map step states the limits with the same sentence, and steps 2 to 4 are unavailable", async () => {
    await openWorkspace();
    expect(within(panel()).getByText(LIMITS)).not.toBeNull();
    expect([1, 2, 3, 4].map((step) => stepText(step as 1))).toEqual([
      "1Map image (current)",
      "2Grid (unavailable)",
      "3Model (unavailable)",
      "4Export (unavailable)",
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
    expect(stepText(2)).toBe("2Grid (current)");
    expect(stepHeader(2).getAttribute("aria-expanded")).toBe("true");
    expect(stepText(3)).toBe("3Model (not reached)");
    expect(stepHeader(4).hasAttribute("aria-disabled")).toBe(false);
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
    const open = () => [1, 2, 3, 4].filter((step) => stepHeader(step as 1).getAttribute("aria-expanded") === "true");
    expect(open()).toEqual([2]);
    await user.click(stepHeader(1));
    expect(open()).toEqual([1]);
    expect(within(panel()).getByRole("button", { name: "Replace image" })).not.toBeNull();
    await user.click(stepHeader(4));
    expect(open()).toEqual([4]);
    // The Map step stays done whichever step is open.
    expect(stepText(1)).toContain("(done)");
    expect(stepText(2)).toBe("2Grid (current)");
  });
});
