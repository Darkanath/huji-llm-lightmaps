import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { MapViewState } from "../../workspace/state";
import { MapView, type MapViewProps } from "./MapView";
import type { Size } from "./view";

// Zoom and pan of the map (T112; FR-009): the drawing shows the part of the image the view
// names, and the map reports what the keys, a drag and the wheel ask for. The arithmetic
// is view.ts's and is tested there; the numbers here are its, for a 2000 × 1000 image in a
// 500 × 500 area, which fits at 25%. jsdom lays nothing out, so the size of the area is
// given through a ResizeObserver this file puts in its place.

const fit: MapViewState = { mode: "fit" };
const manual = (zoomPercent: number, x: number, y: number): MapViewState => ({
  mode: "manual",
  zoomPercent,
  centre: { x, y },
});

// ---------------------------------------------------------------------------------------
// The size of the area
// ---------------------------------------------------------------------------------------

type Observed = { target: Element; resize(size: Size): void };
let observed: Observed[] = [];
let disconnected = 0;

class FakeResizeObserver {
  private readonly callback: ResizeObserverCallback;
  constructor(callback: ResizeObserverCallback) {
    this.callback = callback;
  }
  observe(target: Element): void {
    observed.push({
      target,
      resize: (size) =>
        act(() => {
          this.callback([{ target, contentRect: size } as unknown as ResizeObserverEntry], this as never);
        }),
    });
  }
  unobserve(): void {}
  disconnect(): void {
    disconnected += 1;
  }
}

beforeEach(() => {
  observed = [];
  disconnected = 0;
  vi.stubGlobal("ResizeObserver", FakeResizeObserver);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function setup(props: Partial<MapViewProps> = {}, area: Size | null = { width: 500, height: 500 }) {
  const onViewChange = vi.fn<(view: MapViewState) => void>();
  const onAreaChange = vi.fn<(area: Size) => void>();
  const all: MapViewProps = {
    imageUrl: "blob:http://test/1",
    width: 2000,
    height: 1000,
    label: "cellar.f1",
    onFile: () => undefined,
    onInvalidDrop: () => undefined,
    view: fit,
    maxZoomPercent: 400,
    onViewChange,
    onAreaChange,
    ...props,
  };
  const rendered = render(<MapView {...all} />);
  const map = screen.getByRole("group", { name: "Map view" });
  const svg = screen.getByRole("img");
  if (area !== null) observed[0]?.resize(area);
  return { ...rendered, all, map, svg, onViewChange, onAreaChange };
}

/** Whether the handler called `preventDefault`: `fireEvent` answers false when it did. */
const prevented = (dispatched: boolean): boolean => !dispatched;

describe("the size of the area", () => {
  it("is watched on the map itself, and reported", () => {
    const { map, onAreaChange } = setup();
    expect(observed).toHaveLength(1);
    expect(observed[0]?.target).toBe(map);
    expect(onAreaChange).toHaveBeenCalledExactlyOnceWith({ width: 500, height: 500 });
  });

  it("is reported again when it changes, and the drawing follows", () => {
    const { svg, onAreaChange } = setup({ view: manual(100, 1000, 500) });
    expect(svg.getAttribute("viewBox")).toBe("750 250 500 500");
    observed[0]?.resize({ width: 600, height: 300 });
    expect(onAreaChange).toHaveBeenLastCalledWith({ width: 600, height: 300 });
    expect(svg.getAttribute("viewBox")).toBe("700 350 600 300");
  });

  it("is no longer watched once the map is taken away", () => {
    const { unmount } = setup();
    unmount();
    expect(disconnected).toBe(1);
  });

  it("not yet known, the whole image is drawn whatever the view says", () => {
    const { svg, onAreaChange } = setup({ view: manual(100, 800, 400) }, null);
    expect(svg.getAttribute("viewBox")).toBe("0 0 2000 1000");
    expect(onAreaChange).not.toHaveBeenCalled();
  });

  it("in a browser that cannot watch a size, the whole image is drawn and nothing zooms", () => {
    vi.stubGlobal("ResizeObserver", undefined);
    const { svg, map, onViewChange } = setup({ view: manual(100, 800, 400) }, null);
    expect(svg.getAttribute("viewBox")).toBe("0 0 2000 1000");
    fireEvent.keyDown(map, { key: "+" });
    expect(onViewChange).not.toHaveBeenCalled();
  });
});

describe("the drawing follows the view", () => {
  it("fitted: the whole image, fitted by the drawing itself", () => {
    const { svg, map } = setup();
    expect(svg.getAttribute("viewBox")).toBe("0 0 2000 1000");
    expect(svg.getAttribute("preserveAspectRatio")).toBe("xMidYMid meet");
    expect(map.hasAttribute("data-zoomed")).toBe(false);
  });

  it("zoomed: the part of the image around the centre, and the map says it can be moved", () => {
    const { svg, map } = setup({ view: manual(100, 800, 400) });
    expect(svg.getAttribute("viewBox")).toBe("550 150 500 500");
    expect(map.getAttribute("data-zoomed")).toBe("true");
  });

  it("after a crop, the view is of the visible part", () => {
    const { svg } = setup({ visibleWidth: 1000, visibleHeight: 1000, view: manual(100, 5000, 0) });
    // 1000 × 1000 in 500 × 500: the centre is held between 250 and 750.
    expect(svg.getAttribute("viewBox")).toBe("500 0 500 500");
  });

  it("the image and every layer are inside the one drawing, so they move together", () => {
    const { svg } = setup({
      view: manual(200, 1000, 500),
      children: <g data-testid="layer" />,
    });
    expect(svg.querySelector("image")).not.toBeNull();
    expect(svg.querySelector("[data-testid=layer]")).not.toBeNull();
    expect(svg.querySelector("image")?.hasAttribute("transform")).toBe(false);
  });
});

describe("the map takes the keyboard (FR-009, FR-067)", () => {
  it("is one stop of the Tab order, named, with what its keys do", () => {
    const { map } = setup();
    expect(map.tabIndex).toBe(0);
    const described = (map.getAttribute("aria-describedby") ?? "")
      .split(/\s+/)
      .map((id) => document.getElementById(id)?.textContent ?? "")
      .join(" ");
    expect(described).toMatch(/plus/i);
    expect(described).toMatch(/minus/i);
    expect(described).toMatch(/arrow/i);
  });

  it.each(["+", "="])("%s zooms in one step", (key) => {
    const { map, onViewChange } = setup();
    expect(prevented(fireEvent.keyDown(map, { key }))).toBe(true);
    expect(onViewChange).toHaveBeenCalledExactlyOnceWith(manual(37.5, 1000, 500));
  });

  it.each(["-", "_"])("%s zooms out one step", (key) => {
    const { map, onViewChange } = setup({ view: manual(150, 1000, 500) });
    expect(prevented(fireEvent.keyDown(map, { key }))).toBe(true);
    expect(onViewChange).toHaveBeenCalledExactlyOnceWith(manual(100, 1000, 500));
  });

  it("minus back at the fitted zoom fits the map", () => {
    const { map, onViewChange } = setup({ view: manual(30, 1000, 500) });
    fireEvent.keyDown(map, { key: "-" });
    expect(onViewChange).toHaveBeenCalledExactlyOnceWith(fit);
  });

  it("plus at the largest zoom and minus at the fitted one ask for nothing", () => {
    const atMax = setup({ view: manual(400, 1000, 500) });
    fireEvent.keyDown(atMax.map, { key: "+" });
    expect(atMax.onViewChange).not.toHaveBeenCalled();
    atMax.unmount();
    observed = [];
    const fitted = setup();
    fireEvent.keyDown(fitted.map, { key: "-" });
    expect(fitted.onViewChange).not.toHaveBeenCalled();
  });

  it.each([
    ["ArrowRight", 1050, 500],
    ["ArrowLeft", 950, 500],
    ["ArrowDown", 1000, 550],
    ["ArrowUp", 1000, 450],
  ])("%s moves the view a tenth of the area that way", (key, x, y) => {
    const { map, onViewChange } = setup({ view: manual(100, 1000, 500) });
    expect(prevented(fireEvent.keyDown(map, { key }))).toBe(true);
    expect(onViewChange).toHaveBeenCalledExactlyOnceWith(manual(100, x, y));
  });

  it("an arrow that can move nothing is left to the page", () => {
    const fitted = setup();
    expect(prevented(fireEvent.keyDown(fitted.map, { key: "ArrowDown" }))).toBe(false);
    expect(fitted.onViewChange).not.toHaveBeenCalled();
    fitted.unmount();
    observed = [];
    const atEdge = setup({ view: manual(100, 1750, 750) });
    expect(prevented(fireEvent.keyDown(atEdge.map, { key: "ArrowRight" }))).toBe(false);
    expect(atEdge.onViewChange).not.toHaveBeenCalled();
  });

  it("any other key, and a key with Control, Alt or Meta, is left alone", () => {
    const { map, onViewChange } = setup({ view: manual(100, 1000, 500) });
    expect(prevented(fireEvent.keyDown(map, { key: "a" }))).toBe(false);
    expect(prevented(fireEvent.keyDown(map, { key: "+", ctrlKey: true }))).toBe(false);
    expect(prevented(fireEvent.keyDown(map, { key: "-", metaKey: true }))).toBe(false);
    expect(prevented(fireEvent.keyDown(map, { key: "ArrowLeft", altKey: true }))).toBe(false);
    expect(onViewChange).not.toHaveBeenCalled();
  });
});

describe("dragging moves the map", () => {
  it("the image follows the pointer: the view moves the other way", () => {
    const { map, onViewChange } = setup({ view: manual(100, 1000, 500) });
    fireEvent.pointerDown(map, { button: 0, pointerId: 1, clientX: 100, clientY: 100 });
    expect(map.getAttribute("data-panning")).toBe("true");
    fireEvent.pointerMove(map, { pointerId: 1, clientX: 60, clientY: 130 });
    expect(onViewChange).toHaveBeenCalledExactlyOnceWith(manual(100, 1040, 470));
  });

  it("each move counts from the last place of the pointer", () => {
    const { map, onViewChange, rerender, all } = setup({ view: manual(100, 1000, 500) });
    fireEvent.pointerDown(map, { button: 0, pointerId: 1, clientX: 100, clientY: 100 });
    fireEvent.pointerMove(map, { pointerId: 1, clientX: 90, clientY: 100 });
    rerender(<MapView {...all} view={manual(100, 1010, 500)} />);
    fireEvent.pointerMove(map, { pointerId: 1, clientX: 70, clientY: 100 });
    expect(onViewChange).toHaveBeenLastCalledWith(manual(100, 1030, 500));
  });

  it("ends when the pointer is released, or lost", () => {
    const { map, onViewChange } = setup({ view: manual(100, 1000, 500) });
    fireEvent.pointerDown(map, { button: 0, pointerId: 1, clientX: 100, clientY: 100 });
    fireEvent.pointerUp(map, { pointerId: 1 });
    expect(map.hasAttribute("data-panning")).toBe(false);
    fireEvent.pointerMove(map, { pointerId: 1, clientX: 0, clientY: 0 });
    fireEvent.pointerDown(map, { button: 0, pointerId: 1, clientX: 100, clientY: 100 });
    fireEvent.pointerCancel(map, { pointerId: 1 });
    expect(map.hasAttribute("data-panning")).toBe(false);
    fireEvent.pointerMove(map, { pointerId: 1, clientX: 0, clientY: 0 });
    expect(onViewChange).not.toHaveBeenCalled();
  });

  it("is of the main button only, and of the pointer that started it", () => {
    const { map, onViewChange } = setup({ view: manual(100, 1000, 500) });
    fireEvent.pointerDown(map, { button: 2, pointerId: 1, clientX: 100, clientY: 100 });
    expect(map.hasAttribute("data-panning")).toBe(false);
    fireEvent.pointerMove(map, { pointerId: 1, clientX: 0, clientY: 0 });
    fireEvent.pointerDown(map, { button: 0, pointerId: 1, clientX: 100, clientY: 100 });
    fireEvent.pointerMove(map, { pointerId: 2, clientX: 0, clientY: 0 });
    expect(onViewChange).not.toHaveBeenCalled();
  });

  it("a fitted map is not dragged", () => {
    const { map, onViewChange } = setup();
    fireEvent.pointerDown(map, { button: 0, pointerId: 1, clientX: 100, clientY: 100 });
    expect(map.hasAttribute("data-panning")).toBe(false);
    fireEvent.pointerMove(map, { pointerId: 1, clientX: 60, clientY: 130 });
    expect(onViewChange).not.toHaveBeenCalled();
  });

  it("a move that reaches no further asks for nothing", () => {
    const { map, onViewChange } = setup({ view: manual(100, 1750, 750) });
    fireEvent.pointerDown(map, { button: 0, pointerId: 1, clientX: 100, clientY: 100 });
    fireEvent.pointerMove(map, { pointerId: 1, clientX: 50, clientY: 50 });
    expect(onViewChange).not.toHaveBeenCalled();
  });
});

describe("scrolling moves the map", () => {
  const wheel = (map: HTMLElement, init: WheelEventInit): boolean =>
    prevented(fireEvent(map, new WheelEvent("wheel", { bubbles: true, cancelable: true, ...init })));

  it("the wheel moves the view by what it turned, and the page does not scroll", () => {
    const { map, onViewChange } = setup({ view: manual(200, 1000, 500) });
    expect(wheel(map, { deltaX: 20, deltaY: 100 })).toBe(true);
    expect(onViewChange).toHaveBeenCalledExactlyOnceWith(manual(200, 1010, 550));
  });

  it("over a fitted map, or at an edge, the wheel is the page's", () => {
    const fitted = setup();
    expect(wheel(fitted.map, { deltaY: 100 })).toBe(false);
    expect(fitted.onViewChange).not.toHaveBeenCalled();
    fitted.unmount();
    observed = [];
    const atEdge = setup({ view: manual(100, 1000, 750) });
    expect(wheel(atEdge.map, { deltaY: 100 })).toBe(false);
    expect(atEdge.onViewChange).not.toHaveBeenCalled();
  });

  it("with the Meta key held the wheel is left alone", () => {
    const { map, onViewChange } = setup({ view: manual(200, 1000, 500) });
    expect(wheel(map, { deltaY: 100, metaKey: true })).toBe(false);
    expect(onViewChange).not.toHaveBeenCalled();
  });

  it("uses the view of the moment, not the one the map was first shown with", () => {
    const { map, onViewChange, rerender, all } = setup({ view: manual(200, 1000, 500) });
    rerender(<MapView {...all} view={manual(100, 1000, 500)} />);
    wheel(map, { deltaY: 100 });
    expect(onViewChange).toHaveBeenCalledExactlyOnceWith(manual(100, 1000, 600));
  });
});

describe("Control with the wheel, which is also what a pinch on a trackpad sends, zooms at the pointer", () => {
  const wheel = (map: HTMLElement, init: WheelEventInit): boolean =>
    prevented(fireEvent(map, new WheelEvent("wheel", { bubbles: true, cancelable: true, ctrlKey: true, ...init })));

  it("turned away from the user it zooms in by one step, and the browser's own zoom is kept away", () => {
    const { map, onViewChange } = setup();
    expect(wheel(map, { deltaY: -100, clientX: 250, clientY: 250 })).toBe(true);
    expect(onViewChange).toHaveBeenCalledExactlyOnceWith(manual(37.5, 1000, 500));
  });

  it("keeps what is under the pointer under it", () => {
    // At 100% the pointer, 150 px right of the middle, is over x = 1150. At 150% that is
    // 100 px of the image from the centre.
    const { map, onViewChange } = setup({ view: manual(100, 1000, 500) });
    wheel(map, { deltaY: -100, clientX: 400, clientY: 250 });
    expect(onViewChange).toHaveBeenCalledExactlyOnceWith(manual(150, 1050, 500));
  });

  it("measures the pointer from the corner of the map, wherever the map is on the page", () => {
    const { map, onViewChange } = setup({ view: manual(100, 1000, 500) });
    vi.spyOn(map, "getBoundingClientRect").mockReturnValue({ left: 30, top: 70, width: 500, height: 500 } as DOMRect);
    wheel(map, { deltaY: -100, clientX: 430, clientY: 320 });
    expect(onViewChange).toHaveBeenCalledExactlyOnceWith(manual(150, 1050, 500));
  });

  it("turned towards the user it zooms out, and at the fitted zoom the view is fitted", () => {
    const { map, onViewChange } = setup({ view: manual(30, 1000, 500) });
    expect(wheel(map, { deltaY: 100, clientX: 250, clientY: 250 })).toBe(true);
    expect(onViewChange).toHaveBeenCalledExactlyOnceWith(fit);
  });

  it("a small turn, as of a pinch, zooms by a small part of a step", () => {
    const { map, onViewChange } = setup({ view: manual(100, 1000, 500) });
    wheel(map, { deltaY: -10, clientX: 250, clientY: 250 });
    const [next] = onViewChange.mock.calls[0] ?? [];
    expect(next?.mode).toBe("manual");
    expect(next?.mode === "manual" ? next.zoomPercent : 0).toBeCloseTo(100 * 1.5 ** 0.1);
  });

  it("at the largest zoom, and fitted when turned out, nothing changes; the browser still does not zoom the page", () => {
    const atMax = setup({ view: manual(400, 1000, 500) });
    expect(wheel(atMax.map, { deltaY: -100, clientX: 250, clientY: 250 })).toBe(true);
    expect(atMax.onViewChange).not.toHaveBeenCalled();
    atMax.unmount();
    observed = [];
    const fitted = setup();
    expect(wheel(fitted.map, { deltaY: 100, clientX: 250, clientY: 250 })).toBe(true);
    expect(fitted.onViewChange).not.toHaveBeenCalled();
  });

  it("with no largest zoom given, nothing zooms in", () => {
    const { map, onViewChange } = setup({ maxZoomPercent: undefined });
    wheel(map, { deltaY: -100, clientX: 250, clientY: 250 });
    expect(onViewChange).not.toHaveBeenCalled();
  });

  it("before the area has been measured, the wheel is left to the browser", () => {
    const { map, onViewChange } = setup({}, null);
    expect(wheel(map, { deltaY: -100, clientX: 250, clientY: 250 })).toBe(false);
    expect(onViewChange).not.toHaveBeenCalled();
  });
});

describe("with nothing listening", () => {
  it("the keys, the drag and the wheel do no harm", () => {
    const { map } = setup({ view: manual(100, 1000, 500), onViewChange: undefined, onAreaChange: undefined });
    fireEvent.keyDown(map, { key: "+" });
    fireEvent.keyDown(map, { key: "ArrowLeft" });
    fireEvent.pointerDown(map, { button: 0, pointerId: 1, clientX: 100, clientY: 100 });
    fireEvent.pointerMove(map, { pointerId: 1, clientX: 60, clientY: 130 });
    fireEvent(map, new WheelEvent("wheel", { bubbles: true, cancelable: true, deltaY: 10 }));
    expect(map.getAttribute("data-zoomed")).toBe("true");
  });

  it("with no largest zoom given, nothing zooms in", () => {
    const { map, onViewChange } = setup({ maxZoomPercent: undefined });
    fireEvent.keyDown(map, { key: "+" });
    expect(onViewChange).not.toHaveBeenCalled();
  });
});
