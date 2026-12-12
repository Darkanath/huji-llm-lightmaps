// @vitest-environment node
import { describe, expect, it } from "vitest";

import type { MapViewState } from "../../workspace/state";
import {
  canZoomIn,
  canZoomOut,
  fitZoomPercent,
  largestZoomPercent,
  moved,
  shownView,
  viewBoxOf,
  wheelZoomFactor,
  zoomedAt,
  zoomedIn,
  zoomedOut,
  ZOOM_STEP,
  type ShownView,
  type Size,
} from "./view";

// The arithmetic of zoom and pan (T112; FR-009): what part of the image the map area
// shows. A zoom of 100 is one image pixel on one screen pixel (the contract's
// `max_zoom_percent`); "fit" is the zoom at which the whole image is in the area. Sizes
// here are chosen so that every expected number can be checked by hand.

const fit: MapViewState = { mode: "fit" };
const manual = (zoomPercent: number, x: number, y: number): MapViewState => ({
  mode: "manual",
  zoomPercent,
  centre: { x, y },
});

/** A 2000 × 1000 image in a 500 × 500 area: it fits at 25%, with room above and below. */
const image: Size = { width: 2000, height: 1000 };
const area: Size = { width: 500, height: 500 };
const MAX = 400;

const shown = (view: MapViewState, max = MAX): ShownView => {
  const result = shownView(view, image, area, max);
  if (result === null) throw new Error("the view could not be worked out");
  return result;
};

describe("the fitted zoom", () => {
  it("is the largest zoom at which the whole image is in the area", () => {
    expect(fitZoomPercent(image, area)).toBe(25);
    expect(fitZoomPercent({ width: 1000, height: 2000 }, area)).toBe(25);
    expect(fitZoomPercent({ width: 500, height: 500 }, area)).toBe(100);
    expect(fitZoomPercent({ width: 100, height: 50 }, area)).toBe(500);
  });
});

describe("the largest zoom (FR-009)", () => {
  it("is the configured one", () => {
    expect(largestZoomPercent(image, area, 400)).toBe(400);
    expect(largestZoomPercent(image, area, 800)).toBe(800);
  });

  it("is the fitted zoom for an image so small that it fits above the configured one", () => {
    expect(largestZoomPercent({ width: 100, height: 50 }, area, 400)).toBe(500);
  });
});

describe("what is shown", () => {
  it("fitted: the fitted zoom, centred on the image", () => {
    expect(shown(fit)).toEqual({ fitted: true, zoomPercent: 25, centre: { x: 1000, y: 500 } });
  });

  it("zoomed: the zoom and the centre the state holds", () => {
    expect(shown(manual(100, 800, 400))).toEqual({ fitted: false, zoomPercent: 100, centre: { x: 800, y: 400 } });
  });

  it("a zoom above the largest is the largest", () => {
    expect(shown(manual(900, 1000, 500)).zoomPercent).toBe(400);
  });

  it("a zoom at or below the fitted one is the fitted view", () => {
    expect(shown(manual(25, 300, 300))).toEqual(shown(fit));
    expect(shown(manual(10, 300, 300))).toEqual(shown(fit));
  });

  it("the centre is held where the area stays inside the image", () => {
    // At 100% the area shows 500 × 500 image pixels: the centre runs from 250 to 1750
    // across and from 250 to 750 down.
    expect(shown(manual(100, 0, 0)).centre).toEqual({ x: 250, y: 250 });
    expect(shown(manual(100, 5000, 5000)).centre).toEqual({ x: 1750, y: 750 });
    expect(shown(manual(100, 250, 750)).centre).toEqual({ x: 250, y: 750 });
  });

  it("along a side the image does not fill, the image is centred", () => {
    // At 40% the image is 800 × 400 on the screen: wider than the area, less tall.
    const view = shown(manual(40, 900, 100));
    expect(view.centre.y).toBe(500);
    expect(view.centre.x).toBe(900);
    expect(view.fitted).toBe(false);
  });

  it("is unknown while the area has no size, or the image has none", () => {
    expect(shownView(fit, image, null, MAX)).toBeNull();
    expect(shownView(fit, image, { width: 0, height: 500 }, MAX)).toBeNull();
    expect(shownView(fit, image, { width: 500, height: 0 }, MAX)).toBeNull();
    expect(shownView(manual(100, 1, 1), { width: 0, height: 0 }, area, MAX)).toBeNull();
  });
});

describe("the viewBox", () => {
  it("fitted, or not yet known, is the whole image", () => {
    expect(viewBoxOf(shown(fit), image, area)).toBe("0 0 2000 1000");
    expect(viewBoxOf(null, image, null)).toBe("0 0 2000 1000");
  });

  it("zoomed, is the part of the image the area shows around the centre, in image pixels", () => {
    expect(viewBoxOf(shown(manual(100, 800, 400)), image, area)).toBe("550 150 500 500");
    expect(viewBoxOf(shown(manual(200, 1000, 500)), image, area)).toBe("875 375 250 250");
  });

  it("has the proportions of the area, so that nothing is scaled twice", () => {
    const wideArea: Size = { width: 600, height: 300 };
    const view = shownView(manual(100, 1000, 500), image, wideArea, MAX);
    expect(viewBoxOf(view, image, wideArea)).toBe("700 350 600 300");
  });

  it("runs beyond the image along a side the image does not fill", () => {
    expect(viewBoxOf(shown(manual(40, 900, 500)), image, area)).toBe("275 -125 1250 1250");
  });
});

describe("zooming in", () => {
  it("multiplies the zoom by the step, about the same centre", () => {
    const next = zoomedIn(shown(manual(100, 800, 400)), image, area, MAX);
    expect(next).toEqual(manual(100 * ZOOM_STEP, 800, 400));
  });

  it("from fitted, starts at the middle of the image", () => {
    expect(zoomedIn(shown(fit), image, area, MAX)).toEqual(manual(25 * ZOOM_STEP, 1000, 500));
  });

  it("stops at the largest zoom", () => {
    expect(zoomedIn(shown(manual(300, 1000, 500)), image, area, MAX)).toEqual(manual(400, 1000, 500));
    expect(zoomedIn(shown(manual(400, 1000, 500)), image, area, MAX)).toEqual(manual(400, 1000, 500));
  });

  it("is possible below the largest zoom only", () => {
    expect(canZoomIn(shown(fit), image, area, MAX)).toBe(true);
    expect(canZoomIn(shown(manual(399, 1000, 500)), image, area, MAX)).toBe(true);
    expect(canZoomIn(shown(manual(400, 1000, 500)), image, area, MAX)).toBe(false);
    expect(canZoomIn(null, image, null, MAX)).toBe(false);
  });

  it("is not possible at all for an image that fits above the configured largest", () => {
    const small: Size = { width: 100, height: 50 };
    const view = shownView(fit, small, area, MAX);
    expect(view).toEqual({ fitted: true, zoomPercent: 500, centre: { x: 50, y: 25 } });
    expect(canZoomIn(view, small, area, MAX)).toBe(false);
  });
});

describe("zooming out", () => {
  it("divides the zoom by the step, and holds the centre inside the image", () => {
    // From 150% at the left edge (centre 167 of a 333-wide view) to 100%: centre 250.
    const next = zoomedOut(shown(manual(150, 0, 500)), image, area, MAX);
    expect(next).toEqual(manual(100, 250, 500));
  });

  it("back to the fitted zoom or below it, the view is fitted again", () => {
    expect(zoomedOut(shown(manual(30, 1000, 500)), image, area, MAX)).toEqual(fit);
    expect(zoomedOut(shown(manual(25 * ZOOM_STEP, 1000, 500)), image, area, MAX)).toEqual(fit);
    expect(zoomedOut(shown(fit), image, area, MAX)).toEqual(fit);
  });

  it("is possible only while zoomed", () => {
    expect(canZoomOut(shown(fit))).toBe(false);
    expect(canZoomOut(shown(manual(100, 800, 400)))).toBe(true);
    expect(canZoomOut(null)).toBe(false);
  });
});

describe("moving", () => {
  it("moves the centre by the distance on the screen, in image pixels of the zoom", () => {
    // At 200% one screen pixel is half an image pixel.
    expect(moved(shown(manual(200, 1000, 500)), 100, -50, image, area)).toEqual(manual(200, 1050, 475));
    expect(moved(shown(manual(100, 1000, 500)), -100, 50, image, area)).toEqual(manual(100, 900, 550));
  });

  it("stops at the edges of the image", () => {
    expect(moved(shown(manual(100, 1700, 700)), 500, 500, image, area)).toEqual(manual(100, 1750, 750));
    expect(moved(shown(manual(100, 300, 300)), -500, -500, image, area)).toEqual(manual(100, 250, 250));
  });

  it("moves nothing along a side the image does not fill", () => {
    expect(moved(shown(manual(40, 900, 500)), 40, 40, image, area)).toEqual(manual(40, 1000, 500));
  });

  it("answers null when nothing moved, so that the caller can leave the event alone", () => {
    expect(moved(shown(manual(100, 1750, 750)), 10, 10, image, area)).toBeNull();
    expect(moved(shown(manual(100, 800, 400)), 0, 0, image, area)).toBeNull();
  });

  it("a fitted view does not move", () => {
    expect(moved(shown(fit), 100, 100, image, area)).toBeNull();
    expect(moved(null, 100, 100, image, null)).toBeNull();
  });
});

describe("zoom at a point (Control with the wheel, or a pinch)", () => {
  const middle = { x: 250, y: 250 };

  it("from the fitted view, about the middle, is the same zoom about the same centre", () => {
    expect(zoomedAt(shown(fit), 2, middle, image, area, MAX)).toEqual(manual(50, 1000, 500));
  });

  it("keeps the point of the image under the pointer where it is", () => {
    // At 100% the area shows 500 px. The pointer is 100 px right of and 100 px above the
    // middle, over (1100, 400). At 200% that point is 50 px from the centre each way.
    expect(zoomedAt(shown(manual(100, 1000, 500)), 2, { x: 350, y: 150 }, image, area, MAX)).toEqual(
      manual(200, 1050, 450),
    );
  });

  it("from the fitted view at the left edge, holds the image's left edge at the area's", () => {
    // Fitted at 25%, the pointer at x = 0 is over x = 0 of the image. At 100% the area
    // shows 500 px, so the centre is at 250.
    expect(zoomedAt(shown(fit), 4, { x: 0, y: 250 }, image, area, MAX)).toEqual(manual(100, 250, 500));
  });

  it("never goes beyond the largest zoom, and at it changes nothing", () => {
    expect(zoomedAt(shown(manual(200, 1000, 500)), 4, middle, image, area, MAX)).toEqual(manual(400, 1000, 500));
    expect(zoomedAt(shown(manual(400, 1000, 500)), 2, middle, image, area, MAX)).toBeNull();
  });

  it("out to the fitted zoom or below it is the fitted view, and from there changes nothing", () => {
    expect(zoomedAt(shown(manual(50, 1000, 500)), 0.25, middle, image, area, MAX)).toEqual(fit);
    expect(zoomedAt(shown(fit), 0.5, middle, image, area, MAX)).toBeNull();
  });

  it("is nothing while the view or the area is not known, or for a turn of nothing", () => {
    expect(zoomedAt(null, 2, middle, image, area, MAX)).toBeNull();
    expect(zoomedAt(shown(fit), 2, middle, image, null, MAX)).toBeNull();
    expect(zoomedAt(shown(manual(100, 1000, 500)), 1, middle, image, area, MAX)).toBeNull();
  });
});

describe("what a turn of the wheel multiplies the zoom by", () => {
  it("one notch of a mouse wheel is one step: away from the user in, towards them out", () => {
    expect(wheelZoomFactor(-100, 0)).toBeCloseTo(ZOOM_STEP);
    expect(wheelZoomFactor(100, 0)).toBeCloseTo(1 / ZOOM_STEP);
  });

  it("a small turn, as a pinch sends many of, is a small part of a step", () => {
    expect(wheelZoomFactor(-10, 0)).toBeCloseTo(ZOOM_STEP ** 0.1);
    expect(wheelZoomFactor(0, 0)).toBe(1);
  });

  it("no one event is more than one step, however far it says it turned", () => {
    expect(wheelZoomFactor(-1000, 0)).toBeCloseTo(ZOOM_STEP);
    expect(wheelZoomFactor(1000, 0)).toBeCloseTo(1 / ZOOM_STEP);
  });

  it("a turn counted in lines or pages is one step in its direction", () => {
    expect(wheelZoomFactor(-3, 1)).toBeCloseTo(ZOOM_STEP);
    expect(wheelZoomFactor(1, 2)).toBeCloseTo(1 / ZOOM_STEP);
    expect(wheelZoomFactor(0, 1)).toBe(1);
  });
});
