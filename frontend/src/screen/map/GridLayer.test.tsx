import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { calculateGrid, type UsableGrid } from "../../grid/grid";
import { GridLayer } from "./GridLayer";

// jsdom lays nothing out, so these check attributes and element counts, never pixels.

/** The largest number of columns these samples allow; the screen reads its own from Settings. */
const MAX_COLUMNS = 500;

function gridOf(width: number, height: number, columns: number): UsableGrid {
  const grid = calculateGrid(width, height, columns, MAX_COLUMNS);
  if (!grid.usable) throw new Error(`the sample ${width} by ${height} refuses ${columns} columns`);
  return grid;
}

// 40 by 30 cells of 70 pixels, nothing left over.
const EXACT = gridOf(2800, 2100, 40);
// 30 by 30 cells of 33 pixels: 10 pixels left at the right, none at the bottom.
const RIGHT_ONLY = gridOf(1000, 990, 30);
// 10 by 8 cells of 100 pixels: none left at the right, 50 at the bottom.
const BOTTOM_ONLY = gridOf(1000, 850, 10);
// 30 by 24 cells of 33 pixels: 10 pixels left at the right, 8 at the bottom.
const BOTH = gridOf(1000, 800, 30);

/** The layer inside a drawing, as the map holds it. */
function setup(grid: UsableGrid | null, visible = true) {
  const view = render(
    <svg>
      <GridLayer grid={grid} visible={visible} />
    </svg>,
  );
  const svg = view.container.querySelector("svg") as SVGSVGElement;
  const layer = svg.firstElementChild;
  const all = (selector: string): Element[] => [...svg.querySelectorAll(selector)];
  /** The rectangles that are drawn, not those inside a pattern's tile. */
  const rects = all("rect").filter((rect) => rect.closest("pattern") === null);
  const filledWith = (pattern: Element | undefined): Element[] =>
    rects.filter((rect) => rect.getAttribute("fill") === `url(#${pattern?.id})`);
  const [cells, hatch] = all("pattern");
  return { ...view, svg, layer, all, rects, cells, hatch, filledWith };
}

const numbers = (element: Element | undefined, names: string[]): number[] =>
  names.map((name) => Number(element?.getAttribute(name)));
const box = (element: Element | undefined): number[] => numbers(element, ["x", "y", "width", "height"]);

describe("GridLayer", () => {
  describe("nothing to draw", () => {
    it("renders nothing when there is no usable grid", () => {
      const { svg } = setup(null);
      expect(svg.childElementCount).toBe(0);
    });

    it("renders nothing when the grid switch is off", () => {
      const { svg } = setup(EXACT, false);
      expect(svg.childElementCount).toBe(0);
    });
  });

  describe("the layer", () => {
    it("is one group, not a drawing of its own", () => {
      const { svg, layer, all } = setup(EXACT);
      expect(svg.childElementCount).toBe(1);
      expect(layer?.tagName.toLowerCase()).toBe("g");
      expect(all("svg")).toHaveLength(0);
    });

    it("is decorative: hidden from assistive technology, with no text", () => {
      const { layer, all } = setup(BOTH);
      expect(layer?.getAttribute("aria-hidden")).toBe("true");
      expect(layer?.textContent).toBe("");
      expect(all("text, title, desc")).toHaveLength(0);
    });
  });

  describe("the cells", () => {
    it("are one pattern of one cell, in pixels of the image, from its top-left corner", () => {
      const { cells } = setup(EXACT);
      expect(cells?.getAttribute("patternUnits")).toBe("userSpaceOnUse");
      expect(box(cells)).toEqual([0, 0, 70, 70]);
    });

    it("are one rectangle filled with the pattern, covering exactly the working area", () => {
      const { cells, filledWith } = setup(BOTH);
      const filled = filledWith(cells);
      expect(filled).toHaveLength(1);
      // 30 columns and 24 rows of 33 pixels.
      expect(box(filled[0])).toEqual([0, 0, 990, 792]);
    });

    it("keep their lines thin at any zoom", () => {
      const { cells } = setup(EXACT);
      const lines = [...(cells?.querySelectorAll("path") ?? [])];
      expect(lines.length).toBeGreaterThan(0);
      for (const line of lines) expect(line.getAttribute("vector-effect")).toBe("non-scaling-stroke");
    });

    it("draw the outer edge of the working area, which the pattern alone would cut", () => {
      const { cells, filledWith } = setup(EXACT);
      const [area] = filledWith(cells);
      // The edge is the rectangle's own stroke: it has a class to take it from, and it too
      // stays thin at any zoom.
      expect(area?.getAttribute("class")).toBeTruthy();
      expect(area?.getAttribute("vector-effect")).toBe("non-scaling-stroke");
    });

    it("cost the same whatever the number of cells", () => {
      // 4 by 3 cells and 400 by 300 cells, both exact.
      const few = setup(gridOf(2800, 2100, 4));
      const many = setup(gridOf(2800, 2100, 400));
      expect(many.all("*").length).toBe(few.all("*").length);
      expect(many.all("line")).toHaveLength(0);
      // 3 by 2 cells and 500 by 400 cells, both with a crop on both edges.
      const fewCropped = setup(gridOf(1000, 800, 3));
      const manyCropped = setup(gridOf(1001, 801, MAX_COLUMNS));
      expect(manyCropped.all("*").length).toBe(fewCropped.all("*").length);
    });

    it("follow a changed grid", () => {
      const { rerender, svg } = setup(EXACT);
      rerender(
        <svg>
          <GridLayer grid={BOTH} visible />
        </svg>,
      );
      const pattern = svg.querySelector("pattern") ?? undefined;
      expect(numbers(pattern, ["width", "height"])).toEqual([33, 33]);
    });

    it("have a pattern of their own for each layer on the page", () => {
      const { container } = render(
        <>
          <svg>
            <GridLayer grid={EXACT} visible />
          </svg>
          <svg>
            <GridLayer grid={BOTH} visible />
          </svg>
        </>,
      );
      const ids = [...container.querySelectorAll("pattern")].map((pattern) => pattern.id);
      expect(ids).toHaveLength(3); // the cells of each, and the hatch of the one with a crop
      expect(new Set(ids).size).toBe(ids.length);
      for (const id of ids) expect(id).not.toBe("");
    });
  });

  describe("the part a crop removes", () => {
    it("is not drawn when the grid fills the image exactly", () => {
      const { rects, all } = setup(EXACT);
      expect(rects).toHaveLength(1);
      expect(all("pattern")).toHaveLength(1);
    });

    it("is one strip at the right, down the whole image, for a crop at the right only", () => {
      const { rects, hatch, filledWith } = setup(RIGHT_ONLY);
      expect(rects).toHaveLength(2);
      expect(filledWith(hatch).map(box)).toEqual([[990, 0, 10, 990]]);
    });

    it("is one strip at the bottom, across the whole image, for a crop at the bottom only", () => {
      const { rects, hatch, filledWith } = setup(BOTTOM_ONLY);
      expect(rects).toHaveLength(2);
      expect(filledWith(hatch).map(box)).toEqual([[0, 800, 1000, 50]]);
    });

    it("is two strips that do not overlap, covering all that is removed, for a crop on both edges", () => {
      const { rects, hatch, filledWith } = setup(BOTH);
      expect(rects).toHaveLength(3);
      expect(filledWith(hatch).map(box)).toEqual([
        // The right strip runs down the whole image, corner included.
        [990, 0, 10, 800],
        // The bottom strip stops where the right one begins.
        [0, 792, 990, 8],
      ]);
    });

    it("is hatched, not only dimmed: a pattern of the cell's size with a line across it", () => {
      const { hatch } = setup(BOTH);
      expect(hatch?.getAttribute("patternUnits")).toBe("userSpaceOnUse");
      expect(box(hatch)).toEqual([0, 0, 33, 33]);
      const lines = [...(hatch?.querySelectorAll("path") ?? [])];
      expect(lines.length).toBeGreaterThan(0);
      expect(lines.some((line) => line.getAttribute("vector-effect") === "non-scaling-stroke")).toBe(true);
    });
  });
});
