import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import legend from "../../design/components/Legend/Legend.module.css";
import type { TraceLight, TraceSegment } from "../../trace/machine";
import { GeometryLayer, type GeometryLayerProps } from "./GeometryLayer";

// jsdom lays nothing out, so these check attributes and element counts, never pixels.

/** The cell of the samples, in pixels of the image: 40 columns on 2,800 pixels. */
const CELL = 70;

const WALLS: TraceSegment[] = [
  { id: "w1", a: { x: 0, y: 0 }, b: { x: 40, y: 0 }, state: "accepted" },
  { id: "w2", a: { x: 2.5, y: 3 }, b: { x: 2.5, y: 7.25 }, state: "accepted" },
];
const PORTALS: TraceSegment[] = [{ id: "p1", a: { x: 10, y: 4 }, b: { x: 12, y: 4 }, state: "accepted" }];
const LIGHTS: TraceLight[] = [{ id: "l1", position: { x: 5.5, y: 6 }, state: "accepted" }];

/** The layer inside a drawing, as the map holds it. */
function setup(props: Partial<GeometryLayerProps> = {}) {
  const view = render(
    <svg>
      <GeometryLayer walls={WALLS} portals={PORTALS} lights={LIGHTS} cellSize={CELL} visible {...props} />
    </svg>,
  );
  const svg = view.container.querySelector("svg") as SVGSVGElement;
  const all = (selector: string): Element[] => [...svg.querySelectorAll(selector)];
  return { ...view, svg, layer: svg.firstElementChild, all };
}

const numbers = (element: Element | undefined, names: string[]): number[] =>
  names.map((name) => Number(element?.getAttribute(name)));
const ends = (line: Element | undefined): number[] => numbers(line, ["x1", "y1", "x2", "y2"]);
const corners = (polygon: Element | undefined): number[][] =>
  (polygon?.getAttribute("points") ?? "").split(" ").map((corner) => corner.split(",").map(Number));

describe("GeometryLayer", () => {
  describe("nothing to draw", () => {
    it("renders nothing when the geometry switch is off", () => {
      const { svg } = setup({ visible: false });
      expect(svg.childElementCount).toBe(0);
    });

    it("renders nothing while nothing has been placed", () => {
      const { svg } = setup({ walls: [], portals: [], lights: [] });
      expect(svg.childElementCount).toBe(0);
    });
  });

  describe("the layer", () => {
    it("is one group, not a drawing of its own, with no text", () => {
      const { svg, layer, all } = setup();
      expect(svg.childElementCount).toBe(1);
      expect(layer?.tagName.toLowerCase()).toBe("g");
      expect(all("svg")).toHaveLength(0);
      expect(layer?.textContent).toBe("");
    });

    it("is hidden from assistive technology: the status area states the counts", () => {
      const { layer } = setup();
      expect(layer?.getAttribute("aria-hidden")).toBe("true");
    });

    it("draws one mark for each item received", () => {
      const { all } = setup();
      expect(all('[data-shape="wall"]')).toHaveLength(2);
      expect(all('[data-shape="portal"]')).toHaveLength(1);
      expect(all('[data-shape="light"]')).toHaveLength(1);
    });

    it("draws walls first, then portals, then light sources above them", () => {
      const { all } = setup();
      expect(all("[data-shape]").map((mark) => mark.getAttribute("data-shape"))).toEqual([
        "wall",
        "wall",
        "portal",
        "light",
      ]);
    });
  });

  describe("positions, from grid cells to pixels of the image", () => {
    it("places a wall's ends at its cells times the cell size", () => {
      const { all } = setup();
      const [first, second] = all('[data-shape="wall"]');
      expect(ends(first?.querySelector(`.${legend.wall}`) ?? undefined)).toEqual([0, 0, 2800, 0]);
      // Fractions of a cell are kept (CR-001).
      expect(ends(second?.querySelector(`.${legend.wall}`) ?? undefined)).toEqual([175, 210, 175, 507.5]);
    });

    it("places a portal's dashed line between its ends", () => {
      const { all } = setup();
      const dash = all('[data-shape="portal"] [data-part="dash"]').at(-1);
      expect(ends(dash)).toEqual([700, 280, 840, 280]);
    });

    it("centres a light source's marker on its position", () => {
      const { all } = setup();
      const points = corners(all('[data-shape="light"] polygon').at(-1));
      expect(points).toHaveLength(4);
      const xs = points.map(([x]) => x as number);
      const ys = points.map(([, y]) => y as number);
      expect((Math.min(...xs) + Math.max(...xs)) / 2).toBe(385);
      expect((Math.min(...ys) + Math.max(...ys)) / 2).toBe(420);
    });

    it("follows another cell size", () => {
      const { all } = setup({ cellSize: 16 });
      const [first] = all('[data-shape="wall"]');
      expect(ends(first?.querySelector(`.${legend.wall}`) ?? undefined)).toEqual([0, 0, 640, 0]);
    });
  });

  describe("the marks are the legend's, told apart by shape (FR-010)", () => {
    it("draws a wall as one solid line over a casing", () => {
      const { all } = setup();
      const [wall] = all('[data-shape="wall"]');
      const lines = [...(wall?.querySelectorAll("line") ?? [])];
      expect(lines).toHaveLength(2);
      expect(lines[0]?.classList.contains(legend.casing as string)).toBe(true);
      expect(lines[1]?.classList.contains(legend.wall as string)).toBe(true);
      expect(ends(lines[0])).toEqual(ends(lines[1]));
    });

    it("draws a portal as a dashed line with a bar across each end, each over a casing", () => {
      const { all } = setup();
      const [portal] = all('[data-shape="portal"]');
      expect(portal?.querySelectorAll('[data-part="dash"]')).toHaveLength(2);
      const bars = [...(portal?.querySelectorAll(`[data-part="bar"].${legend.portal}`) ?? [])];
      expect(bars).toHaveLength(2);
      expect(portal?.querySelector(`.${legend.portalDash}`)).not.toBeNull();
      // The portal runs left to right, so each bar stands upright through an end of it.
      const [left, right] = bars.map((bar) => ends(bar));
      expect([left?.[0], left?.[2]]).toEqual([700, 700]);
      expect([right?.[0], right?.[2]]).toEqual([840, 840]);
      expect(((left?.[1] ?? 0) + (left?.[3] ?? 0)) / 2).toBe(280);
      // Smaller than the cell it stands in, and of some length.
      const length = Math.abs((left?.[3] ?? 0) - (left?.[1] ?? 0));
      expect(length).toBeGreaterThan(0);
      expect(length).toBeLessThan(CELL);
    });

    it("draws a light source as a diamond over a casing, smaller than a cell", () => {
      const { all } = setup();
      const polygons = all('[data-shape="light"] polygon');
      expect(polygons).toHaveLength(2);
      expect(polygons[0]?.classList.contains(legend.lightCasing as string)).toBe(true);
      expect(polygons[1]?.classList.contains(legend.light as string)).toBe(true);
      const xs = corners(polygons[1]).map(([x]) => x as number);
      const width = Math.max(...xs) - Math.min(...xs);
      expect(width).toBeGreaterThan(0);
      expect(width).toBeLessThan(CELL);
    });

    it("draws a light source as a marker only: nothing shows a range (FR-098)", () => {
      const { all } = setup();
      expect(all("circle, ellipse")).toHaveLength(0);
      expect(all('[data-shape="light"] > *')).toHaveLength(2);
    });

    it("sets no line width of its own: the marks' styles keep them the same at any zoom", () => {
      const { all } = setup();
      for (const shape of all("line, polygon")) {
        expect(shape.hasAttribute("stroke-width")).toBe(false);
        expect(shape.hasAttribute("stroke")).toBe(false);
      }
    });
  });

  describe("items that can still change (contract 1.1.0)", () => {
    const provisional = <T extends { state: string }>(items: readonly T[]): T[] =>
      items.map((item) => ({ ...item, state: "provisional" }));
    const drawn = (svg: SVGSVGElement, shape: string): Element[] => [
      ...svg.querySelectorAll(`[data-shape="${shape}"]`),
    ];
    const layer = (walls: TraceSegment[], portals = PORTALS, lights = LIGHTS) => (
      <svg>
        <GeometryLayer walls={walls} portals={portals} lights={lights} cellSize={CELL} visible />
      </svg>
    );

    it("draws each item with the mark of its state", () => {
      const walls: TraceSegment[] = [WALLS[0] as TraceSegment, { ...(WALLS[1] as TraceSegment), state: "provisional" }];
      const { all } = setup({ walls, portals: provisional(PORTALS), lights: provisional(LIGHTS) });
      const states = (shape: string): (string | null)[] =>
        all(`[data-shape="${shape}"]`).map((mark) => mark.getAttribute("data-state"));
      expect(states("wall")).toEqual(["accepted", "provisional"]);
      expect(states("portal")).toEqual(["provisional"]);
      expect(states("light")).toEqual(["provisional"]);
    });

    it("keeps an item's element when the item is accepted: the same mark changes its look", () => {
      const { svg, rerender } = setup({
        walls: provisional(WALLS),
        portals: provisional(PORTALS),
        lights: provisional(LIGHTS),
      });
      const before = ["wall", "portal", "light"].flatMap((shape) => drawn(svg, shape));

      rerender(layer(WALLS));

      const after = ["wall", "portal", "light"].flatMap((shape) => drawn(svg, shape));
      expect(after).toHaveLength(4);
      after.forEach((mark, index) => {
        expect(mark).toBe(before[index]);
        expect(mark.getAttribute("data-state")).toBe("accepted");
      });
    });

    it("keeps an item's element when the item moves, and draws it at its new position", () => {
      const { svg, rerender } = setup();
      const before = drawn(svg, "wall");
      const moved: TraceSegment[] = [
        WALLS[0] as TraceSegment,
        { ...(WALLS[1] as TraceSegment), a: { x: 1, y: 1 }, b: { x: 3, y: 1 } },
      ];

      rerender(layer(moved));

      const after = drawn(svg, "wall");
      expect(after[1]).toBe(before[1]);
      expect(ends(after[1]?.querySelector("line") ?? undefined)).toEqual([CELL, CELL, 3 * CELL, CELL]);
    });

    it("keeps the elements of the items that stay when an earlier one leaves the map", () => {
      const { svg, rerender } = setup();
      const before = drawn(svg, "wall");

      rerender(layer([WALLS[1] as TraceSegment]));

      const after = drawn(svg, "wall");
      expect(after).toHaveLength(1);
      expect(after[0]).toBe(before[1]);
      expect(svg.contains(before[0] ?? null)).toBe(false);
    });

    it("draws nothing once every item has left the map", () => {
      const { svg, rerender } = setup();
      rerender(layer([], [], []));
      expect(svg.childElementCount).toBe(0);
    });
  });

  describe("as items arrive", () => {
    it("adds the new item and keeps the elements of those already drawn", () => {
      const { svg, rerender } = setup();
      const before = [...svg.querySelectorAll('[data-shape="wall"]')];
      const more: TraceSegment[] = [...WALLS, { id: "w3", a: { x: 1, y: 1 }, b: { x: 2, y: 2 }, state: "accepted" }];

      rerender(
        <svg>
          <GeometryLayer walls={more} portals={PORTALS} lights={LIGHTS} cellSize={CELL} visible />
        </svg>,
      );

      const after = [...svg.querySelectorAll('[data-shape="wall"]')];
      expect(after).toHaveLength(3);
      expect(after[0]).toBe(before[0]);
      expect(after[1]).toBe(before[1]);
    });

    it("draws two items that share an id: what the backend sent is what is shown", () => {
      const twice: TraceSegment[] = [WALLS[0] as TraceSegment, WALLS[0] as TraceSegment];
      const { all } = setup({ walls: twice });
      expect(all('[data-shape="wall"]')).toHaveLength(2);
    });

    it("renders 2,000 items", () => {
      const walls: TraceSegment[] = Array.from({ length: 1200 }, (_, index) => ({
        id: `w${index}`,
        a: { x: index % 40, y: Math.floor(index / 40) },
        b: { x: (index % 40) + 1, y: Math.floor(index / 40) },
        state: "accepted",
      }));
      const portals: TraceSegment[] = Array.from({ length: 400 }, (_, index) => ({
        id: `p${index}`,
        a: { x: index % 40, y: 30 },
        b: { x: index % 40, y: 31 },
        state: "provisional",
      }));
      const lights: TraceLight[] = Array.from({ length: 400 }, (_, index) => ({
        id: `l${index}`,
        position: { x: (index % 40) + 0.5, y: 15.5 },
        state: "provisional",
      }));

      const { all } = setup({ walls, portals, lights });

      expect(all('[data-shape="wall"]')).toHaveLength(1200);
      expect(all('[data-shape="portal"]')).toHaveLength(400);
      expect(all('[data-shape="light"]')).toHaveLength(400);
    });
  });
});
