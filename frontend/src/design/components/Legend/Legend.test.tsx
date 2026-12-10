import { readFileSync } from "node:fs";
import { join } from "node:path";

import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Legend } from "./Legend";
import { LightMark, PortalMark, WallMark } from "./marks";

/** The style file as text: the test environment applies no style, so the rules are read. */
const styles = readFileSync(join(import.meta.dirname, "Legend.module.css"), "utf8");

const labels = { wallLabel: "Walls", portalLabel: "Portals", lightLabel: "Light sources" };

const entry = (label: string): HTMLElement => {
  const found = screen.getAllByRole("listitem").find((item) => item.textContent === label);
  if (found === undefined) throw new Error(`no entry labelled ${label}`);
  return found;
};

const mark = (label: string): Element => {
  const found = entry(label).querySelector("[data-shape]");
  if (found === null) throw new Error(`no mark in the entry ${label}`);
  return found;
};

/** The declarations of one class of the style file, as text. */
const rule = (className: string): string => {
  const found = new RegExp(`\\.${className}\\s*\\{([^}]*)\\}`).exec(styles);
  if (found === null) throw new Error(`no rule for .${className}`);
  return found[1] ?? "";
};

const points = (polygon: Element): string[] => (polygon.getAttribute("points") ?? "").trim().split(/\s+/);

describe("Legend", () => {
  it("shows three entries, in order, each with the label it was given", () => {
    render(<Legend {...labels} />);
    const items = within(screen.getByRole("list")).getAllByRole("listitem");
    expect(items.map((item) => item.textContent)).toEqual(["Walls", "Portals", "Light sources"]);
  });

  it("draws each sample in a picture hidden from assistive technology, so the label is the name", () => {
    render(<Legend {...labels} />);
    for (const label of Object.values(labels)) {
      const picture = entry(label).querySelector("svg");
      expect(picture?.getAttribute("aria-hidden")).toBe("true");
      expect(picture?.querySelector("title")).toBeNull();
    }
  });

  it("gives the three marks three different data-shape values", () => {
    render(<Legend {...labels} />);
    expect(mark("Walls").getAttribute("data-shape")).toBe("wall");
    expect(mark("Portals").getAttribute("data-shape")).toBe("portal");
    expect(mark("Light sources").getAttribute("data-shape")).toBe("light");
    expect(document.querySelectorAll("[data-shape]").length).toBe(3);
  });

  it("draws the wall as one solid line over its casing", () => {
    render(<Legend {...labels} />);
    const wall = mark("Walls");
    expect(wall.querySelectorAll("line").length).toBe(2);
    expect(wall.querySelectorAll("polygon").length).toBe(0);
    expect(wall.querySelectorAll('[data-part="dash"], [data-part="bar"]').length).toBe(0);
    const [casing, line] = [...wall.querySelectorAll("line")];
    expect(casing?.getAttribute("class")).toContain("casing");
    expect(line?.getAttribute("class")).toContain("wall");
    expect(rule("wall")).not.toContain("stroke-dasharray");
  });

  it("draws the portal as a dashed line with a bar across each end", () => {
    render(<Legend {...labels} />);
    const portal = mark("Portals");
    const dashes = portal.querySelectorAll('line[data-part="dash"]:not([class*="casing"])');
    const bars = portal.querySelectorAll('line[data-part="bar"]:not([class*="casing"])');
    expect(dashes.length).toBe(1);
    expect(bars.length).toBe(2);
    expect(portal.querySelectorAll('line[class*="casing"]').length).toBe(3);
    expect(dashes[0]?.getAttribute("class")).toContain("portalDash");
    expect(rule("portalDash")).toContain("stroke-dasharray");
    for (const bar of bars) expect(bar.getAttribute("class")).not.toContain("portalDash");
  });

  it("draws the light source as a closed shape of four points", () => {
    render(<Legend {...labels} />);
    const light = mark("Light sources");
    expect(light.querySelectorAll("line").length).toBe(0);
    const polygons = [...light.querySelectorAll("polygon")];
    expect(polygons.length).toBe(2);
    for (const polygon of polygons) expect(new Set(points(polygon)).size).toBe(4);
    expect(light.querySelectorAll("circle, ellipse").length).toBe(0);
  });
});

describe("the marks, in the coordinates of the caller", () => {
  const draw = (piece: React.ReactNode): SVGSVGElement => {
    const { container } = render(<svg viewBox="0 0 100 100">{piece}</svg>);
    return container.querySelector("svg") as SVGSVGElement;
  };
  const ends = (line: Element): number[] => ["x1", "y1", "x2", "y2"].map((name) => Number(line.getAttribute(name)));

  it("WallMark runs from a to b, casing and colour alike", () => {
    const svg = draw(<WallMark a={{ x: 10, y: 20 }} b={{ x: 60, y: 80 }} />);
    const lines = [...svg.querySelectorAll('[data-shape="wall"] line')];
    expect(lines.map(ends)).toEqual([
      [10, 20, 60, 80],
      [10, 20, 60, 80],
    ]);
  });

  it("PortalMark puts a bar of the given length across each end, at a right angle", () => {
    const svg = draw(<PortalMark a={{ x: 20, y: 50 }} b={{ x: 80, y: 50 }} barLength={10} />);
    const colour = ':not([class*="casing"])';
    expect([...svg.querySelectorAll(`line[data-part="dash"]${colour}`)].map(ends)).toEqual([[20, 50, 80, 50]]);
    expect([...svg.querySelectorAll(`line[data-part="bar"]${colour}`)].map(ends)).toEqual([
      [20, 45, 20, 55],
      [80, 45, 80, 55],
    ]);
  });

  it("PortalMark turns its bars with the line", () => {
    const svg = draw(<PortalMark a={{ x: 50, y: 10 }} b={{ x: 50, y: 90 }} barLength={20} />);
    const bars = [...svg.querySelectorAll('line[data-part="bar"]:not([class*="casing"])')].map(ends);
    expect(bars.map((bar) => bar.map((value) => Math.round(value)))).toEqual([
      [60, 10, 40, 10],
      [60, 90, 40, 90],
    ]);
  });

  it("PortalMark of no length still draws, without bars that are not a number", () => {
    const svg = draw(<PortalMark a={{ x: 5, y: 5 }} b={{ x: 5, y: 5 }} barLength={4} />);
    for (const line of svg.querySelectorAll("line")) {
      expect(ends(line).every(Number.isFinite)).toBe(true);
    }
  });

  it("LightMark is a diamond of the given size around its position, and states no range", () => {
    const svg = draw(<LightMark position={{ x: 50, y: 40 }} size={12} />);
    const light = svg.querySelector('[data-shape="light"]') as Element;
    for (const polygon of light.querySelectorAll("polygon")) {
      expect(points(polygon)).toEqual(["50,34", "56,40", "50,46", "44,40"]);
    }
    expect(light.querySelectorAll("circle, ellipse, path").length).toBe(0);
  });

  it("every stroke keeps its width at any zoom", () => {
    for (const name of ["casing", "wall", "portal", "lightCasing"]) {
      expect(rule(name)).toContain("vector-effect: non-scaling-stroke");
    }
  });
});
