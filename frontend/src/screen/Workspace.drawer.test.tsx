// Skipped from 2026-12-12: only laptop width is supported and tested (constitution 2.0.0), so the
// drawer layout is left in the code, working and untested. Remove `.skip` to run these again.
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import type { MapDetails, Settings } from "../contract/generated/api";
import { idleTrace, reduceTrace, type TraceState } from "../trace/machine";
import type { Controller, ControllerState } from "../workspace/controller";
import { initialWorkspace, type WorkspaceState } from "../workspace/state";
import { Workspace } from "./Workspace";

// The two layouts (T111; FR-095, FR-096): at or above the width of the token
// `--layout-switch-width` the panel is fixed beside the map; below it the panel is a drawer
// with a button in the top bar. The width is read from the page and watched with
// `matchMedia`, which this file replaces with one it can turn. Whether the drawer is open
// is the controller's state; the screen shows it and asks for changes.
//
// The drawer does not take the map column away: the Grid step is set while looking at the
// map, so the column stays in view, undimmed and in reach, and using it closes the drawer.
//
// What only a browser can show (that the drawer slides over the map, that the focus is
// never beneath it, that the bar is one line) is in e2e/stories/us8-layout.spec.ts.

const TOKEN = "--layout-switch-width";

const settings: Settings = {
  contract_version: "1.0.0",
  simulated: true,
  accepted_formats: [{ id: "f1", label: "F1", media_type: "image/f1", extensions: [".f1"] }],
  max_image_dimension_px: 8192,
  max_file_size_bytes: 20971520,
  max_columns: 200,
  suggestion_count: 4,
  max_zoom_percent: 800,
  default_theme: "dark",
  default_show_tool_calls: true,
  providers: [
    { id: "house", name: "House", key_present: true, models: [{ id: "h-swift", name: "Swift" }] },
    { id: "lodge", name: "Lodge", key_present: false, models: [{ id: "l-slow", name: "Slow" }] },
  ],
};

const details: MapDetails = { map_id: "map-1", file_name: "cellar.f1", width_px: 800, height_px: 600, format: "f1" };

/** A map loaded and nothing else: step 2 is open, as it is after a load. */
const withMap: Partial<WorkspaceState> = {
  settings: { status: "loaded", settings },
  theme: "dark",
  showToolCalls: true,
  map: { file: new File(["x"], details.file_name), objectUrl: "blob:test-1", details },
  openStep: 2,
};

const runningTrace: TraceState = reduceTrace(idleTrace, {
  kind: "started",
  traceId: "trace-1",
  model: { id: "h-swift", name: "Swift" },
  columns: 8,
  rows: 6,
});

interface FakeController extends Controller {
  set(changes: Partial<WorkspaceState>, trace?: TraceState): void;
  setDrawerOpen: ReturnType<typeof vi.fn<Controller["setDrawerOpen"]>>;
}

function fakeController(changes: Partial<WorkspaceState>, trace: TraceState = idleTrace): FakeController {
  let state: ControllerState = { workspace: { ...initialWorkspace(), ...changes }, trace };
  const listeners = new Set<() => void>();
  return {
    getState: () => state,
    subscribe(listener) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    set(next, nextTrace) {
      act(() => {
        state = { workspace: { ...state.workspace, ...next }, trace: nextTrace ?? state.trace };
        for (const listener of listeners) listener();
      });
    },
    setDrawerOpen: vi.fn<Controller["setDrawerOpen"]>(),
    start: () => Promise.resolve(),
    retrySettings: () => Promise.resolve(),
    setTheme: () => undefined,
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
  };
}

// jsdom has no HTMLDialogElement.showModal/close; this stands in for them, as in the
// dialog's own test.
const dialogProto = HTMLDialogElement.prototype;
const originalDialog = { showModal: dialogProto.showModal, close: dialogProto.close };

beforeAll(() => {
  dialogProto.showModal = function (this: HTMLDialogElement) {
    this.setAttribute("open", "");
  };
  dialogProto.close = function (this: HTMLDialogElement) {
    this.removeAttribute("open");
  };
});

afterAll(() => {
  dialogProto.showModal = originalDialog.showModal;
  dialogProto.close = originalDialog.close;
});

// ---------------------------------------------------------------------------------------
// The window's width, as the screen asks about it
// ---------------------------------------------------------------------------------------

const realMatchMedia = Object.getOwnPropertyDescriptor(window, "matchMedia");

/** A `matchMedia` the test turns: every query answers what is given until `turn` changes it. */
function media(atLeastThatWide: boolean) {
  const asked: string[] = [];
  const listeners = new Set<() => void>();
  let matches = atLeastThatWide;
  const matchMedia = (query: string) => {
    asked.push(query);
    return {
      media: query,
      get matches() {
        return matches;
      },
      addEventListener: (_type: string, listener: () => void) => listeners.add(listener),
      removeEventListener: (_type: string, listener: () => void) => listeners.delete(listener),
    };
  };
  Object.defineProperty(window, "matchMedia", { configurable: true, writable: true, value: matchMedia });
  return {
    asked,
    listening: () => listeners.size,
    turn(next: boolean) {
      matches = next;
      act(() => {
        for (const listener of listeners) listener();
      });
    },
  };
}

/** A window narrower than the switch width, which is the token's. */
function narrow(width = "1024px") {
  document.documentElement.style.setProperty(TOKEN, width);
  return media(false);
}

function wide(width = "1024px") {
  document.documentElement.style.setProperty(TOKEN, width);
  return media(true);
}

afterEach(() => {
  document.documentElement.style.removeProperty(TOKEN);
  if (realMatchMedia === undefined) Reflect.deleteProperty(window, "matchMedia");
  else Object.defineProperty(window, "matchMedia", realMatchMedia);
});

const page = (): HTMLElement => {
  const element = screen.getByRole("banner").parentElement;
  if (element === null) throw new Error("the top bar has no parent");
  return element;
};
const panel = (): HTMLElement => screen.getByRole("complementary", { name: "Steps", hidden: true });
const main = (): HTMLElement => screen.getByRole("main", { hidden: true });
const drawerButton = (): HTMLElement => within(screen.getByRole("banner")).getByRole("button", { name: "Steps" });
const queryDrawerButton = (): HTMLElement | null =>
  within(screen.getByRole("banner")).queryByRole("button", { name: "Steps" });
const stepHeader = (title: string): HTMLElement =>
  within(panel()).getByRole("button", { name: new RegExp(title), hidden: true });
const gridSwitch = (): HTMLElement => within(main()).getByRole("switch", { name: "Grid" });

// ---------------------------------------------------------------------------------------

describe.skip("which layout (FR-095)", () => {
  it("asks about the width the token states, once, and not a width of its own", () => {
    const window900 = narrow("900px");
    render(<Workspace controller={fakeController(withMap)} />);
    expect(window900.asked).toEqual(["(min-width: 900px)"]);
    expect(page().getAttribute("data-layout")).toBe("drawer");
  });

  it("at or above that width the panel is fixed: no button, nothing put out of reach", () => {
    wide();
    render(<Workspace controller={fakeController({ ...withMap, drawerOpen: false })} />);
    expect(page().getAttribute("data-layout")).toBe("fixed");
    expect(queryDrawerButton()).toBeNull();
    expect(panel().hasAttribute("inert")).toBe(false);
    expect(panel().hasAttribute("data-open")).toBe(false);
    expect(main().hasAttribute("inert")).toBe(false);
    expect(screen.getByRole("banner").hasAttribute("data-compact")).toBe(false);
  });

  it("the fixed panel is the same whether the state says the drawer is open or not", () => {
    wide();
    render(<Workspace controller={fakeController({ ...withMap, drawerOpen: true })} />);
    expect(panel().hasAttribute("inert")).toBe(false);
    expect(panel().hasAttribute("data-open")).toBe(false);
    expect(main().hasAttribute("inert")).toBe(false);
  });

  it("below it the panel is a drawer with a button in the top bar", () => {
    narrow();
    render(<Workspace controller={fakeController(withMap)} />);
    expect(page().getAttribute("data-layout")).toBe("drawer");
    expect(drawerButton()).not.toBeNull();
    expect(screen.getByRole("banner").getAttribute("data-compact")).toBe("true");
  });

  it("follows the window as it is made narrower and wider", () => {
    const window1024 = wide();
    render(<Workspace controller={fakeController({ ...withMap, drawerOpen: false })} />);
    expect(queryDrawerButton()).toBeNull();
    window1024.turn(false);
    expect(page().getAttribute("data-layout")).toBe("drawer");
    expect(drawerButton().getAttribute("aria-expanded")).toBe("false");
    expect(panel().hasAttribute("inert")).toBe(true);
    window1024.turn(true);
    expect(page().getAttribute("data-layout")).toBe("fixed");
    expect(queryDrawerButton()).toBeNull();
    expect(panel().hasAttribute("inert")).toBe(false);
  });

  it("stops watching the window when the screen is taken away", () => {
    const window1024 = narrow();
    const { unmount } = render(<Workspace controller={fakeController(withMap)} />);
    expect(window1024.listening()).toBe(1);
    unmount();
    expect(window1024.listening()).toBe(0);
  });

  it("with no such token on the page the panel is fixed, and nothing is asked", () => {
    const anyWindow = media(false);
    render(<Workspace controller={fakeController(withMap)} />);
    expect(anyWindow.asked).toEqual([]);
    expect(page().getAttribute("data-layout")).toBe("fixed");
    expect(queryDrawerButton()).toBeNull();
  });

  it("in a browser that cannot be asked about its width the panel is fixed", () => {
    document.documentElement.style.setProperty(TOKEN, "1024px");
    Object.defineProperty(window, "matchMedia", { configurable: true, writable: true, value: undefined });
    render(<Workspace controller={fakeController(withMap)} />);
    expect(page().getAttribute("data-layout")).toBe("fixed");
    expect(queryDrawerButton()).toBeNull();
  });
});

describe.skip("the drawer, closed (FR-095)", () => {
  it("is out of reach, and the map column is not", () => {
    narrow();
    render(<Workspace controller={fakeController({ ...withMap, drawerOpen: false })} />);
    expect(panel().hasAttribute("inert")).toBe(true);
    expect(panel().getAttribute("data-open")).toBe("false");
    expect(main().hasAttribute("inert")).toBe(false);
  });

  it("using the map column asks for nothing", () => {
    narrow();
    const controller = fakeController({ ...withMap, drawerOpen: false });
    render(<Workspace controller={controller} />);
    gridSwitch().focus();
    fireEvent.pointerDown(main());
    expect(controller.setDrawerOpen).not.toHaveBeenCalled();
  });

  it("its button says it is closed and names the panel", () => {
    narrow();
    render(<Workspace controller={fakeController({ ...withMap, drawerOpen: false })} />);
    expect(drawerButton().getAttribute("aria-expanded")).toBe("false");
    expect(panel().id).not.toBe("");
    expect(drawerButton().getAttribute("aria-controls")).toBe(panel().id);
  });

  it("the button asks for it to be opened", async () => {
    narrow();
    const controller = fakeController({ ...withMap, drawerOpen: false });
    render(<Workspace controller={controller} />);
    await userEvent.setup().click(drawerButton());
    expect(controller.setDrawerOpen).toHaveBeenCalledExactlyOnceWith(true);
  });

  it("Escape asks for nothing", async () => {
    narrow();
    const controller = fakeController({ ...withMap, drawerOpen: false });
    render(<Workspace controller={controller} />);
    drawerButton().focus();
    await userEvent.setup().keyboard("{Escape}");
    expect(controller.setDrawerOpen).not.toHaveBeenCalled();
  });
});

describe.skip("the drawer, open (FR-095, FR-096)", () => {
  it("is in reach, and so is the map column it lies over", () => {
    narrow();
    render(<Workspace controller={fakeController({ ...withMap, drawerOpen: true })} />);
    expect(panel().hasAttribute("inert")).toBe(false);
    expect(panel().getAttribute("data-open")).toBe("true");
    expect(main().hasAttribute("inert")).toBe(false);
    expect(drawerButton().getAttribute("aria-expanded")).toBe("true");
  });

  it("the button asks for it to be closed", async () => {
    narrow();
    const controller = fakeController({ ...withMap, drawerOpen: true });
    render(<Workspace controller={controller} />);
    await userEvent.setup().click(drawerButton());
    expect(controller.setDrawerOpen).toHaveBeenCalledExactlyOnceWith(false);
  });

  it("Escape asks for it to be closed, wherever the focus is", async () => {
    narrow();
    const user = userEvent.setup();
    const controller = fakeController({ ...withMap, drawerOpen: true });
    render(<Workspace controller={controller} />);
    stepHeader("Grid").focus();
    await user.keyboard("{Escape}");
    expect(controller.setDrawerOpen).toHaveBeenCalledExactlyOnceWith(false);
    drawerButton().focus();
    await user.keyboard("{Escape}");
    expect(controller.setDrawerOpen).toHaveBeenCalledTimes(2);
  });

  it("another key asks for nothing", async () => {
    narrow();
    const controller = fakeController({ ...withMap, drawerOpen: true });
    render(<Workspace controller={controller} />);
    stepHeader("Grid").focus();
    await userEvent.setup().keyboard("{ArrowDown}a");
    expect(controller.setDrawerOpen).not.toHaveBeenCalled();
  });

  it("Escape that answers a confirmation does not close the drawer as well", async () => {
    narrow();
    const controller = fakeController({
      ...withMap,
      drawerOpen: true,
      pendingConfirmation: { action: "start_trace" },
    });
    render(<Workspace controller={controller} />);
    await userEvent.setup().keyboard("{Escape}");
    expect(controller.setDrawerOpen).not.toHaveBeenCalled();
  });

  it("pressing the map column asks for it to be closed", () => {
    narrow();
    const controller = fakeController({ ...withMap, drawerOpen: true });
    render(<Workspace controller={controller} />);
    fireEvent.pointerDown(screen.getByRole("region", { name: "Legend" }));
    expect(controller.setDrawerOpen).toHaveBeenCalledExactlyOnceWith(false);
  });

  it("moving the focus into the map column asks for it to be closed, so the focus is never beneath it", () => {
    narrow();
    const controller = fakeController({ ...withMap, drawerOpen: true });
    render(<Workspace controller={controller} />);
    stepHeader("Grid").focus();
    expect(controller.setDrawerOpen).not.toHaveBeenCalled();
    gridSwitch().focus();
    expect(controller.setDrawerOpen).toHaveBeenCalledExactlyOnceWith(false);
  });

  it("pressing the panel itself, or the top bar, asks for nothing", () => {
    narrow();
    const controller = fakeController({ ...withMap, drawerOpen: true });
    render(<Workspace controller={controller} />);
    fireEvent.pointerDown(panel());
    fireEvent.pointerDown(screen.getByRole("banner"));
    screen.getByRole("switch", { name: "Dark theme" }).focus();
    expect(controller.setDrawerOpen).not.toHaveBeenCalled();
  });

  it("beside a fixed panel, using the map column asks for nothing", () => {
    wide();
    const controller = fakeController({ ...withMap, drawerOpen: true });
    render(<Workspace controller={controller} />);
    gridSwitch().focus();
    fireEvent.pointerDown(main());
    expect(controller.setDrawerOpen).not.toHaveBeenCalled();
  });

  it("beside a fixed panel Escape asks for nothing", async () => {
    wide();
    const controller = fakeController({ ...withMap, drawerOpen: true });
    render(<Workspace controller={controller} />);
    stepHeader("Grid").focus();
    await userEvent.setup().keyboard("{Escape}");
    expect(controller.setDrawerOpen).not.toHaveBeenCalled();
  });
});

describe.skip("where the focus goes (FR-096)", () => {
  it("opened, the drawer takes the focus on the header of the open step", () => {
    narrow();
    const controller = fakeController({ ...withMap, drawerOpen: false });
    render(<Workspace controller={controller} />);
    drawerButton().focus();
    controller.set({ drawerOpen: true });
    expect(document.activeElement).toBe(stepHeader("Grid"));
  });

  it("takes the focus without scrolling to it: the drawer is still sliding in from beyond the edge", () => {
    narrow();
    const controller = fakeController({ ...withMap, drawerOpen: false });
    render(<Workspace controller={controller} />);
    const focus = vi.spyOn(stepHeader("Grid"), "focus");
    controller.set({ drawerOpen: true });
    expect(focus).toHaveBeenCalledExactlyOnceWith({ preventScroll: true });
  });

  it("opened by itself when a trace ends, it takes the focus on the step that opened with it", () => {
    narrow();
    const controller = fakeController({ ...withMap, drawerOpen: false, openStep: 3 }, runningTrace);
    render(<Workspace controller={controller} />);
    drawerButton().focus();
    controller.set({ drawerOpen: true, openStep: 5 });
    expect(document.activeElement).toBe(stepHeader("Export"));
  });

  it("closed by the user going to the map column, it leaves the focus where they put it", () => {
    narrow();
    const controller = fakeController({ ...withMap, drawerOpen: true });
    render(<Workspace controller={controller} />);
    gridSwitch().focus();
    controller.set({ drawerOpen: false });
    expect(document.activeElement).toBe(gridSwitch());
  });

  it("closed with the focus lost, it gives the focus to its button", () => {
    narrow();
    const controller = fakeController({ ...withMap, drawerOpen: true });
    render(<Workspace controller={controller} />);
    expect(document.activeElement).not.toBe(drawerButton());
    (document.activeElement as HTMLElement | null)?.blur();
    expect(document.activeElement).toBe(document.body);
    controller.set({ drawerOpen: false });
    expect(document.activeElement).toBe(drawerButton());
  });

  it("closed, it returns the focus to its button", () => {
    narrow();
    const controller = fakeController({ ...withMap, drawerOpen: true });
    render(<Workspace controller={controller} />);
    stepHeader("Model").focus();
    controller.set({ drawerOpen: false });
    expect(document.activeElement).toBe(drawerButton());
  });

  it("closed by Start trace, the focus is on the button that reopens it to reach Cancel trace", () => {
    narrow();
    const controller = fakeController({ ...withMap, drawerOpen: true, openStep: 3 });
    render(<Workspace controller={controller} />);
    stepHeader("Model").focus();
    controller.set({ drawerOpen: false }, runningTrace);
    expect(document.activeElement).toBe(drawerButton());
    controller.set({ drawerOpen: true });
    expect(panel().hasAttribute("inert")).toBe(false);
    expect(within(panel()).getByRole("button", { name: "Cancel trace" })).not.toBeNull();
  });

  it("a step opened in the open drawer leaves the focus where the user put it", () => {
    narrow();
    const controller = fakeController({ ...withMap, drawerOpen: true });
    render(<Workspace controller={controller} />);
    stepHeader("Map image").focus();
    controller.set({ openStep: 1 });
    expect(document.activeElement).toBe(stepHeader("Map image"));
  });

  it("shown open from the start, with no map, the drawer does not take the focus from the page", () => {
    narrow();
    render(
      <Workspace controller={fakeController({ settings: { status: "loaded", settings }, drawerOpen: true })} />,
    );
    expect(panel().hasAttribute("inert")).toBe(false);
    expect(document.activeElement).toBe(document.body);
  });

  it("beside a fixed panel nothing moves the focus when the state's drawer opens or closes", () => {
    wide();
    const controller = fakeController({ ...withMap, drawerOpen: false });
    render(<Workspace controller={controller} />);
    const grid = stepHeader("Grid");
    grid.focus();
    controller.set({ drawerOpen: true });
    expect(document.activeElement).toBe(grid);
    controller.set({ drawerOpen: false });
    expect(document.activeElement).toBe(grid);
  });

  it("a window made wide while the drawer is open leaves the focus where it is", () => {
    const window1024 = narrow();
    const controller = fakeController({ ...withMap, drawerOpen: true });
    render(<Workspace controller={controller} />);
    const grid = stepHeader("Grid");
    grid.focus();
    window1024.turn(true);
    expect(document.activeElement).toBe(grid);
    expect(panel().hasAttribute("inert")).toBe(false);
  });
});
