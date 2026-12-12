// @vitest-environment node
import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

// The colour tokens meet WCAG contrast in both themes (SC-012; research R10). The file is
// read as text, so a changed token cannot silently fail: this test names every pair of a
// text token and a background it is used on.

const basePath = fileURLToPath(new URL("../src/design/base.css", import.meta.url));
const tokensPath = fileURLToPath(new URL("../src/design/tokens.css", import.meta.url));

type TokenSet = Map<string, string>;

const withoutComments = (css: string): string => css.replace(/\/\*[\s\S]*?\*\//g, "");

/** The declarations of every rule whose selector is exactly `selector`, at any nesting. */
function declarationsOf(css: string, selector: string): TokenSet {
  const tokens: TokenSet = new Map();
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const rule = new RegExp(`(?:^|[{}])\\s*${escaped}\\s*\\{([^{}]*)\\}`, "g");
  for (const match of css.matchAll(rule)) {
    for (const declaration of (match[1] ?? "").matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)) {
      const [, name, value] = declaration;
      if (name !== undefined && value !== undefined) tokens.set(name, value.trim());
    }
  }
  return tokens;
}

function readTokens(): { dark: TokenSet; light: TokenSet; root: TokenSet; css: string } {
  if (!existsSync(tokensPath)) {
    throw new Error("frontend/src/design/tokens.css does not exist");
  }
  const css = withoutComments(readFileSync(tokensPath, "utf8"));
  return {
    dark: declarationsOf(css, '[data-theme="dark"]'),
    light: declarationsOf(css, '[data-theme="light"]'),
    root: declarationsOf(css, ":root"),
    css,
  };
}

// The WCAG 2 contrast formula, written here so the test needs no package.
function channel(value: number): number {
  const c = value / 255;
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

function luminance(hex: string): number {
  const match = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex);
  if (match === null) throw new Error(`"${hex}" is not a six-digit hex colour`);
  const [r, g, b] = [match[1], match[2], match[3]].map((part) => channel(parseInt(part ?? "", 16)));
  return 0.2126 * (r ?? 0) + 0.7152 * (g ?? 0) + 0.0722 * (b ?? 0);
}

function contrast(a: string, b: string): number {
  const [high, low] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return ((high ?? 0) + 0.05) / ((low ?? 0) + 0.05);
}

function colour(set: TokenSet, name: string): string {
  const value = set.get(`--color-${name}`);
  if (value === undefined) throw new Error(`--color-${name} is not defined`);
  return value;
}

const surfaces = ["bg", "bar", "panel", "raised"];

// Every text token against every background it is used on: [text, backgrounds, where].
const textPairs: [string, string[], string][] = [
  ["text", surfaces, "body text on every surface"],
  ["text-muted", surfaces, "secondary text; the legend's labels"],
  ["text-faint", surfaces, "hints; step summaries; feed labels"],
  ["accent-text", surfaces, "links, selected marks, the focus ring"],
  ["text", ["field-bg"], "what is typed in a field"],
  ["text-faint", ["field-bg"], "the value of a field that cannot be changed"],
  ["text", ["info-bg", "warning-bg", "error-bg"], "the explanation in a message of each tone"],
  ["text-muted", ["info-bg", "warning-bg", "error-bg"], "secondary text in a message of each tone"],
  ["on-accent", ["accent", "accent-hover"], "the primary button, also under the pointer; the current step's number"],
  ["accent-text", ["accent-bg"], "the accent badge"],
  ["on-step-done", ["step-done"], "the number of a finished step"],
  ["success-text", ["success-bg", ...surfaces], "badge and message; the key-set indicator in the bar"],
  ["info-text", ["info-bg", ...surfaces], "badge and message"],
  ["warning-text", ["warning-bg", ...surfaces], "badge and message"],
  ["error-text", ["error-bg", ...surfaces], "badge and message; an error under a field"],
  // Geometry is drawn only on the map surface or a casing (R10); checked as strictly as text.
  ["wall", ["map-surface", "map-casing"], "walls on the map and in the legend chip"],
  ["portal", ["map-surface", "map-casing"], "portals on the map and in the legend chip"],
  ["light", ["map-surface", "map-casing"], "light sources and their dark edge"],
];

// Edges that mark a control's boundary, or a state, need 3 to 1 (WCAG 1.4.11).
const edgePairs: [string, string[], string][] = [
  ["border-control", ["bg", "panel", "raised", "field-bg"], "edges of inputs and outline buttons"],
  ["error-text", ["field-bg", "panel"], "the edge of a refused field"],
  ["accent-text", ["accent-bg"], "the edge of the accent badge"],
  ["accent-text", surfaces, "the focus ring"],
  ["accent", ["on-accent"], "the focus ring's gap on a primary button is the surface; its text"],
];

describe.each(["dark", "light"] as const)("colour tokens, %s theme", (theme) => {
  for (const [text, backgrounds, where] of textPairs) {
    for (const background of backgrounds) {
      it(`${text} on ${background} reaches 4.5 to 1 (${where})`, () => {
        const set = readTokens()[theme];
        expect(contrast(colour(set, text), colour(set, background))).toBeGreaterThanOrEqual(4.5);
      });
    }
  }

  for (const [edge, backgrounds, where] of edgePairs) {
    for (const background of backgrounds) {
      it(`${edge} against ${background} reaches 3 to 1 (${where})`, () => {
        const set = readTokens()[theme];
        expect(contrast(colour(set, edge), colour(set, background))).toBeGreaterThanOrEqual(3);
      });
    }
  }
});

describe("the two theme sets", () => {
  it("define exactly the same token names", () => {
    const { dark, light } = readTokens();
    expect(dark.size).toBeGreaterThan(0);
    expect([...dark.keys()].sort()).toEqual([...light.keys()].sort());
  });

  it("define only colours, and no colour is defined outside them", () => {
    const { dark, light, root } = readTokens();
    for (const name of [...dark.keys(), ...light.keys()]) expect(name).toMatch(/^--color-/);
    expect([...root.keys()].filter((name) => name.startsWith("--color-"))).toEqual([]);
  });

  it("give the plan's values to the tokens the owner chose", () => {
    const { dark, light } = readTokens();
    expect(colour(dark, "bg").toUpperCase()).toBe("#12151A");
    expect(colour(light, "bg").toUpperCase()).toBe("#F3F4F6");
    expect(colour(dark, "accent-text").toUpperCase()).toBe("#F0B429");
    expect(colour(light, "accent-text").toUpperCase()).toBe("#7A5000");
    for (const set of [dark, light]) {
      expect(colour(set, "accent").toUpperCase()).toBe("#F0B429");
      expect(colour(set, "map-surface").toUpperCase()).toBe("#1B1E24");
      expect(colour(set, "wall").toUpperCase()).toBe("#4FC3F7");
      expect(colour(set, "portal").toUpperCase()).toBe("#FF8A3D");
      expect(colour(set, "light").toUpperCase()).toBe("#FFE066");
    }
  });
});

describe("the tokens that do not depend on the theme", () => {
  it("put the layout switch between the two supported widths", () => {
    expect(readTokens().root.get("--layout-switch-width")).toBe("1024px");
  });

  it("give the panel a third of the window, and no less than its least width, through tokens", () => {
    const { root } = readTokens();
    expect(root.get("--layout-panel-min-width")).toBe("380px");
    expect(root.get("--layout-panel-share")).toBe("33.3333vw");
    expect(root.get("--layout-panel-width")).toBe("max(var(--layout-panel-min-width), var(--layout-panel-share))");
  });

  it("make every motion duration zero when the user prefers reduced motion", () => {
    const { root, css } = readTokens();
    const durations = [...root.keys()].filter((name) => name.startsWith("--motion-duration-"));
    expect(durations.length).toBeGreaterThan(0);
    const reduced = /@media\s*\(prefers-reduced-motion:\s*reduce\)\s*\{\s*:root\s*\{([^{}]*)\}/.exec(css);
    const block = reduced?.[1] ?? "";
    for (const name of durations) {
      expect(block).toMatch(new RegExp(`${name}\\s*:\\s*0(ms|s)\\s*;`));
    }
  });
});

describe("a change of theme", () => {
  // The controller marks <html> while it changes the theme (controller.ts). With the mark,
  // nothing may run a transition, or one frame would show colours of both themes.
  it("runs no transition anywhere while the page is marked as changing theme", () => {
    const css = withoutComments(readFileSync(basePath, "utf8"));
    const rule = /([^{}]*\[data-theme-changing\][^{}]*)\{([^{}]*)\}/.exec(css);
    expect(rule, "base.css has a rule for [data-theme-changing]").not.toBeNull();
    const selectors = (rule?.[1] ?? "").split(",").map((selector) => selector.trim());
    expect(selectors.toSorted()).toEqual(
      [
        "html[data-theme-changing]",
        "html[data-theme-changing] *",
        "html[data-theme-changing] *::after",
        "html[data-theme-changing] *::before",
      ].toSorted(),
    );
    expect((rule?.[2] ?? "").replace(/\s+/g, " ").trim()).toBe("transition: none !important;");
  });
});
