// The generated contract files (specs/002-ui-workspace/research.md R5): they are current,
// the validator is plain code, and it accepts the contract's examples and nothing malformed.
import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { generate } from "../../scripts/contract.mjs";
import validateEvent from "../../src/contract/generated/validateEvent.js";

const generatedDir = resolve(import.meta.dirname, "../../src/contract/generated");
const examplesDir = resolve(import.meta.dirname, "../../../contracts/workspace/v1/examples");

const read = (dir: string, name: string): string => readFileSync(join(dir, name), "utf8");

const exampleLines = readdirSync(examplesDir)
  .filter((name) => name.endsWith(".jsonl"))
  .sort()
  .flatMap((name) =>
    read(examplesDir, name)
      .split("\n")
      .map((text, index) => ({ name, line: index + 1, text }))
      .filter(({ text }) => text.trim() !== ""),
  );

const reasoning = { type: "reasoning", trace_id: "trace-0001", seq: 2, text: "A stone hall." };

describe("the generated contract files", () => {
  it("equal a fresh generation", async () => {
    const fresh = await generate();

    expect(Object.keys(fresh).sort()).toEqual(
      ["api.d.ts", "events.d.ts", "validateEvent.d.ts", "validateEvent.js", "version.ts"].sort(),
    );
    expect(readdirSync(generatedDir).sort()).toEqual(Object.keys(fresh).sort());
    for (const [name, text] of Object.entries(fresh)) {
      expect(read(generatedDir, name), name).toBe(text);
    }
  });

  it("say they are generated", () => {
    for (const name of readdirSync(generatedDir)) {
      expect(read(generatedDir, name), name).toMatch(/Generated[^\n]*do not edit/i);
    }
  });

  it("describe a model's optional description", () => {
    expect(read(generatedDir, "api.d.ts")).toMatch(/export interface Model \{[^}]*\bdescription\?: string;/);
  });
});

describe("the event validator", () => {
  it("is plain code: it imports nothing and requires nothing", () => {
    const code = read(generatedDir, "validateEvent.js");

    expect(code).not.toMatch(/\brequire\s*\(/);
    expect(code).not.toMatch(/\bimport\s*[("'{*]/);
    expect(code).not.toMatch(/^\s*import\s/m);
    expect(code).not.toMatch(/\bnew Function\b|\beval\s*\(/);
  });

  it("has examples to check", () => {
    expect(exampleLines.length).toBeGreaterThan(0);
  });

  it.each(exampleLines)("accepts $name line $line", ({ text }) => {
    const valid = validateEvent(JSON.parse(text));

    expect(validateEvent.errors ?? []).toEqual([]);
    expect(valid).toBe(true);
  });

  it("accepts a property the contract does not name", () => {
    expect(validateEvent({ ...reasoning, added_later: true })).toBe(true);
  });

  it("rejects an event with a missing field", () => {
    const { text: _text, ...withoutText } = reasoning;

    expect(validateEvent(reasoning)).toBe(true);
    expect(validateEvent(withoutText)).toBe(false);
    expect(validateEvent.errors?.[0]).toMatchObject({
      keyword: "required",
      params: { missingProperty: "text" },
    });
  });

  it("rejects an event with an unknown type", () => {
    expect(validateEvent({ ...reasoning, type: "not_in_the_contract" })).toBe(false);
    expect(validateEvent.errors?.[0]).toMatchObject({ keyword: "discriminator" });
  });

  it("rejects an event with no type, and a value that is not an object", () => {
    const { type: _type, ...withoutType } = reasoning;

    expect(validateEvent(withoutType)).toBe(false);
    expect(validateEvent("reasoning")).toBe(false);
    expect(validateEvent(null)).toBe(false);
  });
});
