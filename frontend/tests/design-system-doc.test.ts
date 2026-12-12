// @vitest-environment node
import { readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

// docs/design-system.md against the code (FR-063, T118): every token of tokens.css is
// listed and no token is listed that does not exist; every prop a component section
// names exists in that component's source; and the few facts the sections must state.

const at = (relative: string): string => fileURLToPath(new URL(relative, import.meta.url));
const doc = readFileSync(at("../../docs/design-system.md"), "utf8");
const tokensCss = readFileSync(at("../src/design/tokens.css"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");

describe("docs/design-system.md", () => {
  it("lists every token of tokens.css, and only tokens that exist", () => {
    const defined = new Set([...tokensCss.matchAll(/(--[\w-]+)\s*:/g)].map((m) => m[1]));
    const listed = new Set([...doc.matchAll(/`(--[a-z0-9-]+)`/g)].map((m) => m[1]));
    expect([...defined].filter((n) => !listed.has(n as string))).toEqual([]);
    expect([...listed].filter((n) => !defined.has(n as string) && !/^--(motion|color|font|size)-?$/.test(n as string))).toEqual([]);
  });

  it("lists every component of src/design/components", () => {
    const dirs = readdirSync(at("../src/design/components"));
    for (const dir of dirs) expect(doc, dir).toContain(`\`${dir}.tsx\``);
  });

  it("names only props that exist in the component", () => {
    const section = doc.slice(doc.indexOf("\n## Components"));
    const parts = section.split(/\n### /).slice(1);
    expect(parts.length).toBe(13);
    for (const part of parts) {
      const file = /^`?([A-Za-z]+)\.tsx`?/m.exec(part.slice(part.indexOf("\n")))?.[1];
      const dir = file ?? "";
      const source = readdirSync(at(`../src/design/components/${dir}`))
        .filter((f) => /^[A-Za-z]+\.tsx$/.test(f))
        .map((f) => readFileSync(at(`../src/design/components/${dir}/${f}`), "utf8"))
        .join("\n");
      for (const row of part.matchAll(/^\| `([a-z][A-Za-z]*)\??` \|/gm)) {
        if (dir === "Button" && row[1] === "disabled") continue; // the native attribute, inherited
        expect(source, `${dir}.${row[1]}`).toMatch(new RegExp(`\\b${row[1]}\\??:`));
      }
    }
  });

  it("says where ConfirmDialog puts the caret, and whose the compact top bar is", () => {
    const dialog = doc.slice(doc.indexOf("### ConfirmDialog"), doc.indexOf("### FeedLine"));
    expect(dialog).toMatch(/caret[^.]*after the text/);
    expect(doc).toContain("TopBar.module.css");
  });
});
