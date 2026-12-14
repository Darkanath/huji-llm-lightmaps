import { readFileSync } from "node:fs";
import { join } from "node:path";

import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Legend } from "./Legend";
import { LightMark, PortalMark, WallMark } from "./marks";

/** The style file as text: the test environment applies no style, so the rules are read. */
const styles = readFileSync(join(import.meta.dirname, "Legend.module.css"), "utf8");

const labels = {
  wallLabel: "Walls",
  portalLabel: "Portals",
  lightLabel: "Light sources",
  provisionalLabel: "Can still change",
};
const kinds = [labels.wallLabel, labels.portalLabel, labels.lightLabel];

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
  it("shows four entries, in order, each with the label it was given", () => {
    render(<Legend {...labels} />);
    const items = within(screen.getByRole("list")).getAllByRole("listitem");
    expect(items.map((item) => item.textContent)).toEqual([
      "Walls",
      "Portals",
      "Light sources",
      "Can still change",
    ]);
  });

  it("draws the three kinds as accepted items, and one row of items that can still change", () => {
    render(<Legend {...labels} />);
    for (const label of kinds) expect(mark(label).getAttribute("data-state")).toBe("accepted");
    const row = entry(labels.provisionalLabel);
    const marks = [...row.querySelectorAll("[data-shape]")];
    // A broken line and a hollow marker: the two looks an item has before it is accepted.
    expect(marks.map((found) => found.getAttribute("data-shape"))).toEqual(["wall", "light"]);
    expect(marks.map((found) => found.getAttribute("data-state"))).toEqual(["provisional", "provisional"]);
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
    expect(document.querySelectorAll('[data-shape][data-state="accepted"]').length).toBe(3);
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

describe("a provisional mark (SC-002)", () => {
  const draw = (piece: React.ReactNode): SVGSVGElement => {
    const { container } = render(<svg viewBox="0 0 100 100">{piece}</svg>);
    return container.querySelector("svg") as SVGSVGElement;
  };
  const classes = (svg: SVGSVGElement, selector: string): string[] =>
    [...svg.querySelectorAll(selector)].map((found) => found.getAttribute("class") ?? "");
  /** One declaration of a class of the style file, or null when the class does not state it. */
  const declared = (className: string, property: string): string | null =>
    new RegExp(`(?:^|;|\\s)${property}\\s*:\\s*([^;]+);`).exec(rule(className))?.[1]?.trim() ?? null;

  it("is accepted unless it is said to be provisional", () => {
    const svg = draw(
      <>
        <WallMark a={{ x: 0, y: 0 }} b={{ x: 9, y: 9 }} />
        <PortalMark a={{ x: 0, y: 0 }} b={{ x: 9, y: 9 }} barLength={4} state="accepted" />
        <LightMark position={{ x: 5, y: 5 }} size={4} state="provisional" />
      </>,
    );
    expect([...svg.querySelectorAll("[data-shape]")].map((found) => found.getAttribute("data-state"))).toEqual([
      "accepted",
      "accepted",
      "provisional",
    ]);
  });

  it("is drawn in the same place as the accepted mark", () => {
    const ends = (svg: SVGSVGElement): (string | null)[][] =>
      [...svg.querySelectorAll("line, polygon")].map((found) =>
        ["x1", "y1", "x2", "y2", "points"].map((name) => found.getAttribute(name)),
      );
    const marks = (state: "accepted" | "provisional"): React.ReactNode => (
      <>
        <WallMark a={{ x: 10, y: 20 }} b={{ x: 60, y: 80 }} state={state} />
        <PortalMark a={{ x: 20, y: 50 }} b={{ x: 80, y: 50 }} barLength={10} state={state} />
        <LightMark position={{ x: 50, y: 40 }} size={12} state={state} />
      </>
    );
    expect(ends(draw(marks("provisional")))).toEqual(ends(draw(marks("accepted"))));
  });

  it("a provisional wall is a broken line where the accepted wall is solid", () => {
    const line = ':not([class*="casing"])';
    expect(classes(draw(<WallMark a={{ x: 0, y: 0 }} b={{ x: 9, y: 9 }} />), `line${line}`)).toEqual(["wall"]);
    const provisional = classes(
      draw(<WallMark a={{ x: 0, y: 0 }} b={{ x: 9, y: 9 }} state="provisional" />),
      `line${line}`,
    );
    expect(provisional).toEqual(["wall wallProvisional"]);
    expect(declared("wall", "stroke-dasharray")).toBeNull();
    expect(declared("wallProvisional", "stroke-dasharray")).not.toBeNull();
  });

  it("a provisional portal is a dotted line where the accepted portal is dashed, with the same bars", () => {
    const dash = 'line[data-part="dash"]:not([class*="casing"])';
    const bar = 'line[data-part="bar"]:not([class*="casing"])';
    const accepted = draw(<PortalMark a={{ x: 0, y: 0 }} b={{ x: 9, y: 9 }} barLength={4} />);
    const provisional = draw(<PortalMark a={{ x: 0, y: 0 }} b={{ x: 9, y: 9 }} barLength={4} state="provisional" />);
    expect(classes(accepted, dash)).toEqual(["portal portalDash"]);
    expect(classes(provisional, dash)).toEqual(["portal portalDots"]);
    expect(classes(provisional, bar)).toEqual(classes(accepted, bar));
    // Dots, not shorter dashes: a dash of no length with a round end.
    expect(declared("portalDots", "stroke-dasharray")).toMatch(/^0 /);
    expect(declared("portalDots", "stroke-linecap")).toBe("round");
    expect(declared("portalDots", "stroke-dasharray")).not.toBe(declared("portalDash", "stroke-dasharray"));
  });

  it("a provisional light source is a hollow diamond where the accepted one is filled", () => {
    const accepted = draw(<LightMark position={{ x: 5, y: 5 }} size={4} />);
    const provisional = draw(<LightMark position={{ x: 5, y: 5 }} size={4} state="provisional" />);
    expect(classes(accepted, "polygon")).toEqual(["lightCasing", "light"]);
    expect(classes(provisional, "polygon")).toEqual(["lightCasingHollow", "lightHollow"]);
    expect(declared("light", "fill")).toBe("var(--color-light)");
    expect(declared("lightHollow", "fill")).toBe("none");
    expect(declared("lightCasingHollow", "fill")).toBe("none");
  });

  it("differs from the accepted mark of its kind in its dash or its shape, and not in a colour", () => {
    // The colour of each kind is one token, used by the accepted and the provisional mark alike:
    // with all colour removed, what is left to tell them apart is the dash or the fill.
    const colours = (className: string): string[] =>
      [...rule(className).matchAll(/var\((--color-[a-z-]+)\)/g)].map((found) => found[1] ?? "");
    expect(colours("wallProvisional")).toEqual([]);
    expect(colours("portalDots")).toEqual([]);
    expect(colours("lightHollow")).toEqual(["--color-light"]);
    expect(colours("light")).toEqual(["--color-light"]);
    expect(colours("lightCasingHollow")).toEqual(colours("lightCasing").slice(0, 1));
    const difference = {
      wall: [declared("wall", "stroke-dasharray"), declared("wallProvisional", "stroke-dasharray")],
      portal: [declared("portalDash", "stroke-dasharray"), declared("portalDots", "stroke-dasharray")],
      light: [declared("light", "fill"), declared("lightHollow", "fill")],
    };
    for (const [accepted, provisional] of Object.values(difference)) {
      expect(provisional).not.toBeNull();
      expect(provisional).not.toBe(accepted);
    }
  });

  it("keeps its line width at any zoom", () => {
    for (const name of ["lightCasingHollow", "lightHollow"]) {
      expect(rule(name)).toContain("vector-effect: non-scaling-stroke");
    }
  });
});
