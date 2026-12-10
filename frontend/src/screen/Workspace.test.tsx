import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { Settings, Theme } from "../contract/generated/api";
import { idleTrace } from "../trace/machine";
import type { Controller, ControllerState } from "../workspace/controller";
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

  it("shows nothing of its own once the settings are loaded", () => {
    render(<Workspace controller={loaded()} />);
    expect(within(mapArea()).queryByRole("progressbar")).toBeNull();
    expect(within(mapArea()).queryByRole("alert")).toBeNull();
    expect(within(mapArea()).queryByRole("button")).toBeNull();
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
      expect(document.querySelectorAll("input:not([type=checkbox]), textarea, select")).toHaveLength(0);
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
