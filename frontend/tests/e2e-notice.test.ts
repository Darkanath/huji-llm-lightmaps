// The warning the end-to-end runner prints when it starts (scripts/e2e.mjs), and the same
// warning in the README: the stand-in holds a single map, so a workspace open in a browser
// during a run takes the map away from the test that loaded it.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it, vi } from "vitest";

import { announce, SINGLE_MAP_NOTICE } from "../scripts/notice.mjs";

const README = readFileSync(resolve(import.meta.dirname, "../../README.md"), "utf8");
/** The README as one line of text, whatever its line breaks. */
const readme = README.replace(/\s+/g, " ");

describe("the runner's warning about an open workspace", () => {
  it("gives the reason and what not to do", () => {
    expect(SINGLE_MAP_NOTICE).toMatch(/holds a single map/);
    expect(SINGLE_MAP_NOTICE).toMatch(/must not be open in a browser while the end-to-end suite runs/);
  });

  it("is printed on one line, marked as the runner's", () => {
    const log = vi.fn();
    announce(log);
    expect(log.mock.calls).toEqual([[`e2e: ${SINGLE_MAP_NOTICE}`]]);
    expect(SINGLE_MAP_NOTICE).not.toContain("\n");
  });

  it("is in the README in the same words, beside the command", () => {
    expect(readme).toContain(SINGLE_MAP_NOTICE);
    expect(readme).toContain("npm run e2e");
  });

  it("is what the runner prints first", () => {
    const runner = readFileSync(resolve(import.meta.dirname, "../scripts/e2e.mjs"), "utf8");
    const main = runner.slice(runner.indexOf("async function main()"));
    expect(main.indexOf("announce(")).toBeGreaterThan(-1);
    expect(main.indexOf("announce(")).toBeLessThan(main.indexOf("compose(["));
  });
});
