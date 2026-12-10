import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import type { Problem, Settings } from "../contract/generated/api";
import {
  KNOWN_KINDS,
  acceptedImagesMessage,
  connectionLostMessage,
  mapLockedMessage,
  mapNotSentProblem,
  notAFileMessage,
  problemMessage,
  tooManyFilesMessage,
} from "./messages";

const BACKEND_TEXT = "TEXT WRITTEN BY THE BACKEND";

/** A problem whose own text must never show for a kind the screen knows. */
const problem = (kind: string, extra: Partial<Problem> = {}): Problem => ({
  kind,
  message: BACKEND_TEXT,
  ...extra,
});

const megabytes = (count: number): number => count * 1_048_576;

/** Every kind named in the contract's "Refusals" table. */
function kindsOfTheContract(): string[] {
  const readme = readFileSync(
    resolve(import.meta.dirname, "../../../contracts/workspace/v1/README.md"),
    "utf8",
  );
  const start = readme.indexOf("### Refusals");
  const end = readme.indexOf("\n## ", start);
  expect(start).toBeGreaterThan(-1);
  const rows = readme
    .slice(start, end)
    .split("\n")
    .filter((line) => line.startsWith("|"))
    .slice(2);
  const kinds = rows.flatMap((row) => [...row.matchAll(/`([a-z_]+)`/g)].map((match) => match[1] ?? ""));
  return [...new Set(kinds)].filter((kind) => kind !== "limit" && kind !== "nearest_columns");
}

describe("every kind of the contract", () => {
  const kinds = kindsOfTheContract();

  it("finds the kinds in the contract's table", () => {
    expect(kinds).toContain("format_not_accepted");
    expect(kinds).toContain("internal_error");
    expect(kinds.length).toBeGreaterThanOrEqual(20);
  });

  it("has one sentence builder per kind, and no builder for anything else", () => {
    expect([...KNOWN_KINDS].sort()).toEqual([...kinds].sort());
  });

  it.each(kinds)("%s gets the screen's own sentence, not the backend's", (kind) => {
    const sentence = problemMessage(problem(kind), { fileName: "cellar.png" });
    expect(sentence).not.toContain(BACKEND_TEXT);
    expect(sentence).not.toContain(kind);
    expect(sentence).toMatch(/^[A-Z“].*\.$/s);
  });

  it("gives each kind a different sentence", () => {
    const sentences = kinds.map((kind) => problemMessage(problem(kind), { fileName: "cellar.png" }));
    expect(new Set(sentences).size).toBe(kinds.length);
  });
});

describe("an unknown kind", () => {
  it("falls back to the backend's message", () => {
    expect(problemMessage(problem("quota_exhausted"))).toBe(BACKEND_TEXT);
    expect(problemMessage(problem("quota_exhausted"), { fileName: "cellar.png" })).toBe(BACKEND_TEXT);
  });

  it("is not confused by the names of built-in properties", () => {
    expect(problemMessage(problem("toString"))).toBe(BACKEND_TEXT);
    expect(problemMessage(problem("constructor"))).toBe(BACKEND_TEXT);
    expect(problemMessage(problem("__proto__"))).toBe(BACKEND_TEXT);
  });
});

describe("a rejected file (FR-014)", () => {
  const formats = { name: "accepted_formats", value: ["PNG", "JPG", "WebP"] };
  const size = { name: "max_file_size_bytes", value: megabytes(25) };
  const dimension = { name: "max_image_dimension_px", value: 8192 };

  it.each([
    ["format_not_accepted", { limit: formats }],
    ["file_too_large", { limit: size }],
    ["dimension_too_large", { limit: dimension }],
    ["not_an_image", {}],
  ])("%s names the file", (kind, extra) => {
    expect(problemMessage(problem(kind, extra), { fileName: "old cellar.gif" })).toContain(
      "“old cellar.gif”",
    );
  });

  it.each([
    ["format_not_accepted", { limit: formats }],
    ["file_too_large", { limit: size }],
    ["dimension_too_large", { limit: dimension }],
    ["not_an_image", {}],
  ])("%s still reads as a sentence when the file's name is not known", (kind, extra) => {
    const sentence = problemMessage(problem(kind, extra));
    expect(sentence).toMatch(/^This file /);
    expect(sentence).not.toContain("undefined");
  });

  it("states the accepted formats from the problem", () => {
    expect(problemMessage(problem("format_not_accepted", { limit: formats }), { fileName: "a.gif" })).toBe(
      "“a.gif” is not in an accepted format. Use PNG, JPG, or WebP.",
    );
  });

  it("states other accepted formats when the configuration changes (SC-004)", () => {
    const changed = { name: "accepted_formats", value: ["TIFF", "AVIF"] };
    const sentence = problemMessage(problem("format_not_accepted", { limit: changed }), {
      fileName: "a.gif",
    });
    expect(sentence).toBe("“a.gif” is not in an accepted format. Use TIFF or AVIF.");
    expect(sentence).not.toMatch(/PNG|JPG|WebP/);
  });

  it("states the largest file size from the problem", () => {
    expect(problemMessage(problem("file_too_large", { limit: size }), { fileName: "a.png" })).toBe(
      "“a.png” is too large. The largest file accepted is 25 MB.",
    );
  });

  it("states another file size when the configuration changes (SC-004)", () => {
    const changed = { name: "max_file_size_bytes", value: megabytes(40) };
    const sentence = problemMessage(problem("file_too_large", { limit: changed }), { fileName: "a.png" });
    expect(sentence).toContain("40 MB");
    expect(sentence).not.toContain("25");
  });

  it("states the largest dimension from the problem", () => {
    expect(problemMessage(problem("dimension_too_large", { limit: dimension }), { fileName: "a.png" })).toBe(
      "“a.png” has too many pixels on one side. The longest side accepted is 8,192 px.",
    );
  });

  it("states another dimension when the configuration changes (SC-004)", () => {
    const changed = { name: "max_image_dimension_px", value: 4096 };
    const sentence = problemMessage(problem("dimension_too_large", { limit: changed }), {
      fileName: "a.png",
    });
    expect(sentence).toContain("4,096 px");
    expect(sentence).not.toContain("8,192");
  });

  it("says a file is not an image", () => {
    expect(problemMessage(problem("not_an_image"), { fileName: "notes.png" })).toBe(
      "“notes.png” could not be read as an image.",
    );
  });
});

describe("a refused number of columns (FR-023, FR-024)", () => {
  it("states the largest number of columns from the problem", () => {
    const limit = { name: "max_columns", value: 60 };
    expect(problemMessage(problem("columns_out_of_range", { limit }))).toBe(
      "Enter a whole number of columns, no more than 60.",
    );
  });

  it("states another number of columns when the configuration changes (SC-004)", () => {
    const limit = { name: "max_columns", value: 1200 };
    const sentence = problemMessage(problem("columns_out_of_range", { limit }));
    expect(sentence).toContain("1,200");
    expect(sentence).not.toContain("60");
  });

  it("offers the nearest usable number of columns from the problem", () => {
    const sentence = problemMessage(problem("crop_too_large", { nearest_columns: 24 }));
    expect(sentence).toContain("24 columns");
    expect(problemMessage(problem("crop_too_large", { nearest_columns: 31 }))).toContain("31 columns");
    expect(problemMessage(problem("crop_too_large", { nearest_columns: 31 }))).not.toContain("24");
  });

  it("says so when no number of columns is usable", () => {
    const sentence = problemMessage(problem("crop_too_large"));
    expect(sentence).not.toMatch(/\d/);
    expect(sentence).not.toContain("undefined");
    expect(sentence).not.toBe(problemMessage(problem("crop_too_large", { nearest_columns: 24 })));
  });

  it("does not name a file", () => {
    for (const kind of ["columns_out_of_range", "cell_too_small", "no_complete_row", "crop_too_large"]) {
      expect(problemMessage(problem(kind), { fileName: "cellar.png" })).not.toContain("cellar.png");
    }
  });
});

describe("no number of its own (SC-004, SC-015)", () => {
  it("writes no digit into any sentence when the problem carries none", () => {
    for (const kind of KNOWN_KINDS) {
      expect(problemMessage(problem(kind), { fileName: "cellar.png" })).not.toMatch(/\d/);
    }
    expect(notAFileMessage()).not.toMatch(/\d/);
    expect(connectionLostMessage()).not.toMatch(/\d/);
  });
});

describe("a limit that is missing or not the expected one", () => {
  it.each([
    ["format_not_accepted", undefined],
    ["format_not_accepted", { name: "accepted_formats", value: 3 }],
    ["format_not_accepted", { name: "accepted_formats", value: [] }],
    ["file_too_large", undefined],
    ["file_too_large", { name: "max_file_size_bytes", value: ["PNG"] }],
    ["file_too_large", { name: "max_image_dimension_px", value: 8192 }],
    ["dimension_too_large", undefined],
    ["dimension_too_large", { name: "max_file_size_bytes", value: 1024 }],
    ["columns_out_of_range", undefined],
    ["columns_out_of_range", { name: "max_columns", value: ["60"] }],
  ])("%s with limit %o still gives the reason, without a value", (kind, limit) => {
    const sentence = problemMessage(problem(kind, limit === undefined ? {} : { limit }), {
      fileName: "cellar.png",
    });
    expect(sentence).not.toContain(BACKEND_TEXT);
    expect(sentence).not.toMatch(/\d|undefined|NaN/);
    expect(sentence).toMatch(/\.$/);
  });
});

describe("the kinds decided by the screen", () => {
  it("says how many files were dropped, from the argument", () => {
    expect(tooManyFilesMessage(3)).toBe("Drop one file at a time. 3 files were dropped.");
    expect(tooManyFilesMessage(12)).toContain("12 files");
  });

  it("says that what was dropped is not a file", () => {
    expect(notAFileMessage()).toBe("That is not a file. Drop an image file, or choose one.");
  });

  it("says the connection was lost and that what arrived is kept", () => {
    expect(connectionLostMessage()).toBe(
      "The connection was lost. Everything received until then is kept.",
    );
  });
});

describe("what is accepted as a map (FR-012)", () => {
  const limits: Pick<Settings, "accepted_formats" | "max_image_dimension_px" | "max_file_size_bytes"> = {
    accepted_formats: [
      { id: "png", label: "PNG", media_type: "image/png", extensions: [".png"] },
      { id: "jpeg", label: "JPG", media_type: "image/jpeg", extensions: [".jpg", ".jpeg"] },
      { id: "webp", label: "WebP", media_type: "image/webp", extensions: [".webp"] },
    ],
    max_image_dimension_px: 8192,
    max_file_size_bytes: 26214400,
  };

  it("names the formats by their labels, the longest side and the largest file", () => {
    expect(acceptedImagesMessage(limits)).toBe(
      "Use PNG, JPG, or WebP. The longest side may be up to 8,192 px and the file up to 25 MB.",
    );
  });

  it("follows the settings (SC-004)", () => {
    expect(
      acceptedImagesMessage({
        accepted_formats: [{ id: "tiff", label: "TIFF", media_type: "image/tiff", extensions: [".tif"] }],
        max_image_dimension_px: 1000,
        max_file_size_bytes: 1572864,
      }),
    ).toBe("Use TIFF. The longest side may be up to 1,000 px and the file up to 1.5 MB.");
  });
});

describe("a map while a trace is running (FR-019)", () => {
  it("says why the map cannot be loaded or replaced, and what to do", () => {
    expect(mapLockedMessage()).toBe(
      "The map cannot be replaced while a trace is running. Cancel the trace first, or wait for it to end.",
    );
  });
});

describe("a map that could not be sent (FR-066)", () => {
  it("is a problem of a kind of the screen's own, whose message names the file and the way on", () => {
    const notSent = mapNotSentProblem("cellar.png");
    expect(KNOWN_KINDS).not.toContain(notSent.kind);
    expect(notSent.message).toBe(
      "“cellar.png” could not be sent: the backend did not answer. Check that it is running, then choose the file again.",
    );
    // Shown through the same function as a refusal, it reads as written.
    expect(problemMessage(notSent, { fileName: "cellar.png" })).toBe(notSent.message);
  });
});
