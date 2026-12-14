import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ConfirmedGrid, MapDetails, Settings } from "../contract/generated/api";
import { idleTrace } from "../trace/machine";
import type { Controller, ControllerState } from "../workspace/controller";
import { initialWorkspace, type MapViewState, type WorkspaceState } from "../workspace/state";
import { Workspace } from "./Workspace";

// Zoom and pan on the screen (T112; FR-008, FR-009): the zoom controls of the map header
// and the map itself work on the one view the controller holds, with the limits of the map
// area as the map measures it. The arithmetic is map/view.ts's. Here the image is
// 800 × 600 in an area of 500 × 500, which fits at 62.5%, and the largest zoom is 200.

const settings: Settings = {
  contract_version: "1.0.0",
  simulated: true,
  accepted_formats: [{ id: "f1", label: "F1", media_type: "image/f1", extensions: [".f1"] }],
  max_image_dimension_px: 8192,
  max_file_size_bytes: 20971520,
  max_columns: 200,
  suggestion_count: 4,
  max_zoom_percent: 200,
  default_theme: "dark",
  default_show_tool_calls: true,
  providers: [{ id: "house", name: "House", key_present: true, models: [{ id: "h-swift", name: "Swift" }] }],
};

const details: MapDetails = { map_id: "map-1", file_name: "cellar.f1", width_px: 800, height_px: 600, format: "f1" };

const withMap: Partial<WorkspaceState> = {
  settings: { status: "loaded", settings },
  theme: "dark",
  showToolCalls: true,
  map: { file: new File(["x"], details.file_name), objectUrl: "blob:test-1", details },
  openStep: 2,
};

const fit: MapViewState = { mode: "fit" };
const manual = (zoomPercent: number, x: number, y: number): MapViewState => ({
  mode: "manual",
  zoomPercent,
  centre: { x, y },
});

interface FakeController extends Controller {
  set(changes: Partial<WorkspaceState>): void;
  setView: ReturnType<typeof vi.fn<Controller["setView"]>>;
}

function fakeController(changes: Partial<WorkspaceState>): FakeController {
  let state: ControllerState = { workspace: { ...initialWorkspace(), ...changes }, trace: idleTrace };
  const listeners = new Set<() => void>();
  return {
    getState: () => state,
    subscribe(listener) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    set(next) {
      act(() => {
        state = { ...state, workspace: { ...state.workspace, ...next } };
        for (const listener of listeners) listener();
      });
    },
    setView: vi.fn<Controller["setView"]>(),
    setDrawerOpen: () => undefined,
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
  };
}

// The size of the map area, which jsdom does not lay out: given through a ResizeObserver.
let resize: ((width: number, height: number) => void) | null = null;

class FakeResizeObserver {
  private readonly callback: ResizeObserverCallback;
  constructor(callback: ResizeObserverCallback) {
    this.callback = callback;
  }
  observe(target: Element): void {
    resize = (width, height) =>
      act(() => {
        this.callback([{ target, contentRect: { width, height } } as unknown as ResizeObserverEntry], this as never);
      });
  }
  unobserve(): void {}
  disconnect(): void {}
}

beforeEach(() => {
  resize = null;
  vi.stubGlobal("ResizeObserver", FakeResizeObserver);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

/** The screen with the map loaded and its area measured at 500 × 500. */
function open(changes: Partial<WorkspaceState> = {}, measured = true): FakeController {
  const controller = fakeController({ ...withMap, ...changes });
  render(<Workspace controller={controller} />);
  if (measured) resize?.(500, 500);
  return controller;
}

const header = (): HTMLElement => screen.getByRole("region", { name: "Map details" });
const zoomIn = (): HTMLElement => within(header()).getByRole("button", { name: "Zoom in" });
const zoomOut = (): HTMLElement => within(header()).getByRole("button", { name: "Zoom out" });
const fitButton = (): HTMLElement => within(header()).getByRole("button", { name: /^Fit the whole map/ });
const mapView = (): HTMLElement => screen.getByRole("group", { name: "Map view" });
const drawing = (): HTMLElement => screen.getByRole("img", { name: "cellar.f1" });

describe("the zoom controls of the map header (FR-008, FR-009)", () => {
  it("are not there until a map is loaded", () => {
    render(<Workspace controller={fakeController({ settings: { status: "loaded", settings } })} />);
    expect(within(header()).queryByRole("button")).toBeNull();
  });

  it("come after the two switches", () => {
    open();
    const geometry = within(header()).getByRole("switch", { name: "Traced geometry" });
    expect(geometry.compareDocumentPosition(zoomOut()) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("fitted: Fit with the fitted zoom, zoom out unavailable, zoom in available", () => {
    open();
    expect(fitButton().textContent).toBe("Fit");
    expect(fitButton().getAttribute("aria-label")).toBe("Fit the whole map, shown at 63%");
    expect(zoomOut().getAttribute("aria-disabled")).toBe("true");
    expect(zoomIn().hasAttribute("aria-disabled")).toBe(false);
  });

  it("until the map area is measured: Fit alone, and neither zoom is available", () => {
    open({}, false);
    expect(fitButton().getAttribute("aria-label")).toBe("Fit the whole map");
    expect(zoomOut().getAttribute("aria-disabled")).toBe("true");
    expect(zoomIn().getAttribute("aria-disabled")).toBe("true");
  });

  it("zoom in asks for one step in from what is shown", async () => {
    const controller = open();
    await userEvent.setup().click(zoomIn());
    expect(controller.setView).toHaveBeenCalledExactlyOnceWith(manual(93.75, 400, 300));
  });

  it("zoomed: the button shows the zoom, and both ways are open", () => {
    open({ view: manual(125, 400, 300) });
    expect(fitButton().textContent).toBe("125%");
    expect(zoomOut().hasAttribute("aria-disabled")).toBe(false);
    expect(zoomIn().hasAttribute("aria-disabled")).toBe(false);
  });

  it("zoom out asks for one step out, and for the fitted view once that is reached", async () => {
    const user = userEvent.setup();
    const controller = open({ view: manual(150, 400, 300) });
    await user.click(zoomOut());
    expect(controller.setView).toHaveBeenLastCalledWith(manual(100, 400, 300));
    controller.set({ view: manual(90, 400, 300) });
    await user.click(zoomOut());
    expect(controller.setView).toHaveBeenLastCalledWith(fit);
  });

  it("the middle button asks for the fitted view", async () => {
    const controller = open({ view: manual(150, 400, 300) });
    await userEvent.setup().click(fitButton());
    expect(controller.setView).toHaveBeenCalledExactlyOnceWith(fit);
  });

  it("at the configured largest zoom, zoom in is unavailable and asks for nothing", async () => {
    const controller = open({ view: manual(200, 400, 300) });
    expect(fitButton().textContent).toBe("200%");
    expect(zoomIn().getAttribute("aria-disabled")).toBe("true");
    await userEvent.setup().click(zoomIn());
    expect(controller.setView).not.toHaveBeenCalled();
  });

  it("the largest zoom is the settings', not a number of the screen's", async () => {
    const controller = open({
      settings: { status: "loaded", settings: { ...settings, max_zoom_percent: 120 } },
      view: manual(100, 400, 300),
    });
    await userEvent.setup().click(zoomIn());
    expect(controller.setView).toHaveBeenCalledExactlyOnceWith(manual(120, 400, 300));
  });

  it("follows the map area as it changes size", () => {
    open();
    resize?.(400, 150);
    // 800 × 600 in 400 × 150 fits at 25%.
    expect(fitButton().getAttribute("aria-label")).toBe("Fit the whole map, shown at 25%");
  });

  it("after a crop, works on the working size", () => {
    const grid: ConfirmedGrid = {
      columns: 10,
      rows: 10,
      cell_size_px: 50,
      crop_right_px: 300,
      crop_bottom_px: 100,
      working_width_px: 500,
      working_height_px: 500,
      working_image_url: null,
    };
    open({ grid });
    expect(fitButton().getAttribute("aria-label")).toBe("Fit the whole map, shown at 100%");
  });
});

describe("the map shows the view the controller holds (FR-009)", () => {
  it("fitted: the whole image", () => {
    open();
    expect(drawing().getAttribute("viewBox")).toBe("0 0 800 600");
  });

  it("zoomed: the part around the centre, with the grid and the geometry in the same drawing", () => {
    open({ view: manual(125, 400, 300), columnsInput: "8" });
    expect(drawing().getAttribute("viewBox")).toBe("200 100 400 400");
    // The grid is a group of the drawing the viewBox belongs to, so it moves with the image.
    expect(drawing().querySelector("pattern")).not.toBeNull();
    expect(drawing().querySelector("image")).not.toBeNull();
  });

  it("the keys of the map ask the controller for the next view", () => {
    const controller = open({ view: manual(125, 400, 300) });
    fireEvent.keyDown(mapView(), { key: "ArrowRight" });
    // A tenth of 500 screen pixels at 125% is 40 image pixels.
    expect(controller.setView).toHaveBeenLastCalledWith(manual(125, 440, 300));
    fireEvent.keyDown(mapView(), { key: "-" });
    expect(controller.setView).toHaveBeenLastCalledWith(manual(125 / 1.5, 400, 300));
  });

  it("a drag on the map asks the controller for the view moved", () => {
    const controller = open({ view: manual(125, 400, 300) });
    fireEvent.pointerDown(mapView(), { button: 0, pointerId: 1, clientX: 200, clientY: 200 });
    fireEvent.pointerMove(mapView(), { pointerId: 1, clientX: 150, clientY: 200 });
    expect(controller.setView).toHaveBeenLastCalledWith(manual(125, 440, 300));
  });
});
