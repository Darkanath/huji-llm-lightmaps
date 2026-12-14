import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import type { Problem, Settings } from "../contract/generated/api";
import {
  KNOWN_KINDS,
  acceptedImagesMessage,
  confirmUnavailableMessage,
  connectionLostMessage,
  cropConsentLabel,
  cropOfferMessage,
  downloadDoneMessage,
  downloadNotReceivedMessage,
  downloadNotSavedMessage,
  exactFitLabel,
  exactFitsHeading,
  exportContentsMessage,
  exportIncompleteCause,
  exportIncompleteMessage,
  exportIncompleteTitle,
  exportNothingMessage,
  exportRunningMessage,
  exportSampleMessage,
  exportSummaryMessage,
  gridChangeNote,
  gridCellsMessage,
  gridConfirmedMessage,
  gridNotConfirmedProblem,
  gridFillsImageMessage,
  gridLockedMessage,
  gridRefusalMessage,
  gridSummaryMessage,
  mapLockedMessage,
  mapNotSentProblem,
  noProposalMessage,
  notAFileMessage,
  problemMessage,
  proposalFailedMessage,
  proposalSourceExplanation,
  proposalWaitingMessage,
  tooManyFilesMessage,
  columnsSuggestionLabel,
  changeMessage,
  feedLabel,
  itemCountLabel,
  itemIgnoredMessage,
  lastUsedLabel,
  loadMapAgainLabel,
  mapGoneMessage,
  mapMustBeLoadedAgain,
  traceIsGone,
  modelsLockedMessage,
  phasePositionMessage,
  showToolCallsLabel,
  startUnavailableMessage,
  toolCallMessage,
  traceCancellingMessage,
  traceIdleMessage,
  tracingIdleMessage,
  traceNotCancelledProblem,
  traceNotCancelledTitle,
  traceNotStartedProblem,
  traceOutcomeLabel,
  traceReasonMessage,
  traceStartingMessage,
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

describe("the grid in the map header (FR-008)", () => {
  it("is columns by rows with the cell size", () => {
    expect(gridCellsMessage({ columns: 12, rows: 8, cell_size_px: 140 })).toBe("12 × 8 cells · 140 px");
    expect(gridCellsMessage({ columns: 1200, rows: 1, cell_size_px: 1500 })).toBe("1,200 × 1 cells · 1,500 px");
  });
});

describe("a grid whose confirmation got no answer (FR-066)", () => {
  it("is a problem of a kind of the screen's own, whose message says what to do", () => {
    const notConfirmed = gridNotConfirmedProblem();
    expect(KNOWN_KINDS).not.toContain(notConfirmed.kind);
    expect(notConfirmed.message).toBe(
      "The grid could not be confirmed: the backend did not answer. Check that it is running, then confirm again.",
    );
    expect(notConfirmed.nearest_columns).toBeUndefined();
    // Shown through the same function as a refusal, it reads as written.
    expect(problemMessage(notConfirmed)).toBe(notConfirmed.message);
  });
});

// The Grid step (T071): every sentence it shows is built here.

describe("the grid proposal (FR-020)", () => {
  it("explains each source in one line", () => {
    expect(proposalSourceExplanation("detected")).toBe("from visible grid lines");
    expect(proposalSourceExplanation("estimated")).toBe("the image shows no grid, so this is a guess to check");
  });

  it("says of a proposal refused for a lost map what every such refusal says", () => {
    expect(mapGoneMessage()).toBe("The backend no longer has this map. Load the map again.");
    expect(mapGoneMessage()).toBe(problemMessage({ kind: "map_not_found", message: "m" }));
  });

  it("has the words of the mark on the model of the most recent trace (FR-037)", () => {
    expect(lastUsedLabel()).toBe("Last used");
  });

  it("says that a proposal is awaited, that there is none, and that it could not be fetched", () => {
    expect(proposalWaitingMessage()).toBe("Looking for a grid in the image");
    expect(noProposalMessage()).toBe("No proposal available. Enter the number of columns yourself.");
    expect(proposalFailedMessage()).toBe(
      "The grid proposal could not be fetched. Enter the number of columns yourself.",
    );
  });
});

describe("a grid in one line (FR-003)", () => {
  const grid = { columns: 40, rows: 30, cell_size_px: 70 };

  it("is the columns by the rows, the cell size, and whether it is confirmed", () => {
    expect(gridSummaryMessage(grid, true)).toBe("40 × 30 · 70 px · confirmed");
    expect(gridSummaryMessage(grid, false)).toBe("40 × 30 · 70 px · not confirmed");
    expect(gridSummaryMessage({ columns: 1200, rows: 1000, cell_size_px: 4 }, false)).toBe(
      "1,200 × 1,000 · 4 px · not confirmed",
    );
  });

  it("says only that nothing is confirmed when there is no grid to state", () => {
    expect(gridSummaryMessage(null, false)).toBe("Not confirmed");
  });
});

describe("exact fits (FR-025)", () => {
  it("names the pairs and heads them", () => {
    expect(exactFitsHeading()).toBe("Sizes that fit this image exactly");
    expect(exactFitLabel(40, 30)).toBe("40 × 30");
    expect(exactFitLabel(1400, 1050)).toBe("1,400 × 1,050");
  });

  it("says that a grid fills the image exactly", () => {
    expect(gridFillsImageMessage()).toBe("This grid fills the image exactly. No cropping is needed.");
  });
});

describe("the crop offer (FR-026)", () => {
  const offer = (crop_right_px: number, crop_bottom_px: number) =>
    cropOfferMessage({ columns: 30, rows: 22, cell_size_px: 66, crop_right_px, crop_bottom_px });

  it("states the pixels removed from each edge, in the words of the specification, and the size left", () => {
    expect(offer(20, 48)).toBe(
      "This grid does not fill the image. Confirming it removes 20 pixels from the right edge and 48 pixels from the bottom edge, leaving an image of 1,980 × 1,452 px. Your file is not changed.",
    );
  });

  it("names only the edge that loses pixels when the other loses none", () => {
    expect(offer(20, 0)).toContain("removes 20 pixels from the right edge, leaving");
    expect(offer(20, 0)).not.toContain("bottom");
    expect(offer(0, 48)).toContain("removes 48 pixels from the bottom edge, leaving");
    expect(offer(0, 48)).not.toContain("right");
  });

  it("writes one pixel in the singular", () => {
    expect(offer(14, 1)).toContain("14 pixels from the right edge and 1 pixel from the bottom edge");
  });

  it("labels the consent", () => {
    expect(cropConsentLabel()).toBe("Crop the image to fit this grid");
  });
});

describe("a number of columns the screen refuses itself (FR-023, FR-024)", () => {
  it("states the permitted range, from the configured maximum (SC-004)", () => {
    expect(gridRefusalMessage({ usable: false, kind: "columns_out_of_range" }, 200)).toBe(
      "Enter a whole number of columns from 1 to 200.",
    );
    expect(gridRefusalMessage({ usable: false, kind: "columns_out_of_range" }, 1200)).toBe(
      "Enter a whole number of columns from 1 to 1,200.",
    );
  });

  it("says the other reasons as a refusal of the backend would", () => {
    expect(gridRefusalMessage({ usable: false, kind: "cell_too_small" }, 200)).toBe(
      problemMessage(problem("cell_too_small")),
    );
    expect(gridRefusalMessage({ usable: false, kind: "no_complete_row" }, 200)).toBe(
      problemMessage(problem("no_complete_row")),
    );
    expect(gridRefusalMessage({ usable: false, kind: "crop_too_large", nearest_columns: 58 }, 200)).toBe(
      "This number of columns would cut a whole cell or more off an edge of the image. The nearest that fits is 58 columns.",
    );
    expect(gridRefusalMessage({ usable: false, kind: "crop_too_large", nearest_columns: null }, 200)).toBe(
      problemMessage(problem("crop_too_large")),
    );
  });

  it("labels the one-click suggestion", () => {
    expect(columnsSuggestionLabel(58)).toBe("Use 58");
    expect(columnsSuggestionLabel(1024)).toBe("Use 1,024");
  });
});

describe("confirming a grid (FR-030, FR-033, FR-034)", () => {
  it("says why the grid cannot be confirmed yet", () => {
    expect(confirmUnavailableMessage("no_columns")).toBe("Enter a number of columns first.");
    expect(confirmUnavailableMessage("refused")).toBe("Enter a number of columns that can be used first.");
    expect(confirmUnavailableMessage("consent_needed")).toBe("Tick the box above to accept the crop first.");
  });

  it("states a confirmed grid, and the cropped size when it was cropped", () => {
    const grid = {
      columns: 40,
      rows: 30,
      cell_size_px: 70,
      crop_right_px: 0,
      crop_bottom_px: 0,
      working_width_px: 2800,
      working_height_px: 2100,
      working_image_url: null,
    };
    expect(gridConfirmedMessage(grid)).toBe("40 × 30 cells of 70 px.");
    expect(
      gridConfirmedMessage({
        ...grid,
        columns: 30,
        rows: 22,
        cell_size_px: 66,
        crop_right_px: 20,
        crop_bottom_px: 48,
        working_width_px: 1980,
        working_height_px: 1452,
        working_image_url: "/working.png",
      }),
    ).toBe("30 × 22 cells of 66 px. The image was cropped to 1,980 × 1,452 px; your file is not changed.");
  });

  it("says what changing a confirmed grid does, and why it cannot be changed during a trace", () => {
    expect(gridChangeNote()).toBe(
      "Changing a confirmed grid clears the trace, since wall positions depend on it.",
    );
    expect(gridLockedMessage()).toBe(
      "The grid cannot be changed while a trace is running. Cancel the trace first, or wait for it to end.",
    );
  });
});

describe("the trace", () => {
  it("says what to do while there is no trace", () => {
    expect(traceIdleMessage()).toMatch(/no trace/i);
    expect(traceStartingMessage()).toMatch(/starting/i);
  });

  it("says what step 4, Tracing, is for while no trace has begun", () => {
    expect(tracingIdleMessage()).toMatch(/what the model writes/i);
    expect(tracingIdleMessage()).toMatch(/trace starts|starts/i);
  });

  it("states a phase's position among the phases, from the numbers given", () => {
    expect(phasePositionMessage({ position: 2, total: 4 })).toBe("Step 2 of 4");
    expect(phasePositionMessage({ position: 11, total: 12 })).toBe("Step 11 of 12");
  });

  it("names each outcome differently", () => {
    const labels = (["completed", "cancelled", "failed", "capped"] as const).map(traceOutcomeLabel);
    expect(new Set(labels).size).toBe(4);
    expect(traceOutcomeLabel("completed")).toBe("Trace complete");
    expect(traceOutcomeLabel("capped")).toMatch(/budget/i);
  });

  it("names what was counted, in the singular for one", () => {
    expect(itemCountLabel("walls", 20)).toBe("wall segments");
    expect(itemCountLabel("walls", 1)).toBe("wall segment");
    expect(itemCountLabel("portals", 0)).toBe("portals");
    expect(itemCountLabel("portals", 1)).toBe("portal");
    expect(itemCountLabel("lights", 2)).toBe("light sources");
    expect(itemCountLabel("lights", 1)).toBe("light source");
  });

  it("gives the backend's reason as written, and its own sentence for a lost connection", () => {
    expect(traceReasonMessage({ source: "backend", text: BACKEND_TEXT })).toBe(BACKEND_TEXT);
    expect(traceReasonMessage({ source: "connection_lost" })).toBe(connectionLostMessage());
  });

  it("writes a tool call as the tool, what it was asked and what came of it", () => {
    const call = {
      kind: "tool_call",
      seq: 3,
      tool: "a_tool",
      requestSummary: "whole map",
      outcome: "succeeded",
      outcomeSummary: "image returned",
    } as const;
    expect(toolCallMessage(call)).toBe("a_tool(whole map) → image returned");
    expect(toolCallMessage({ ...call, requestSummary: "" })).toBe("a_tool → image returned");
    expect(toolCallMessage({ ...call, outcomeSummary: "" })).toBe("a_tool(whole map)");
  });

  it("says what was ignored, differently for each cause", () => {
    expect(itemIgnoredMessage("outside_grid")).toMatch(/outside the grid/);
    expect(itemIgnoredMessage("invalid_event")).not.toBe(itemIgnoredMessage("outside_grid"));
  });

  it("labels the kinds of feed line differently", () => {
    const labels = (["reasoning", "tool_call", "item_ignored", "change"] as const).map(feedLabel);
    expect(new Set(labels).size).toBe(4);
  });

  describe("a change of items on the map (orchestrated trace, FR-034)", () => {
    // Who and why are the backend's words; the screen adds what happened and to how many.
    const entry = { kind: "change", seq: 5, by: "Whoever, part 2", reason: "The backend's own reason." } as const;

    it("says who, what happened, to how many items, and why", () => {
      expect(changeMessage({ ...entry, what: "changed", count: 3 })).toBe(
        "Whoever, part 2 changed 3 items. The backend's own reason.",
      );
      expect(changeMessage({ ...entry, what: "removed", count: 2 })).toBe(
        "Whoever, part 2 removed 2 items. The backend's own reason.",
      );
    });

    it("says one item as one item", () => {
      expect(changeMessage({ ...entry, what: "changed", count: 1 })).toBe(
        "Whoever, part 2 changed 1 item. The backend's own reason.",
      );
      expect(changeMessage({ ...entry, what: "removed", count: 1 })).toBe(
        "Whoever, part 2 removed 1 item. The backend's own reason.",
      );
    });

    it("says an opened wall as a wall replaced by its pieces and a portal, whatever the count", () => {
      expect(changeMessage({ ...entry, what: "opened", count: 1 })).toBe(
        "Whoever, part 2 opened a wall for a portal. The backend's own reason.",
      );
    });

    it("writes a large count as the screen writes numbers", () => {
      expect(changeMessage({ ...entry, what: "removed", count: 1200 })).toContain("removed 1,200 items.");
    });

    it("says what happened without a name when the backend gives none", () => {
      expect(changeMessage({ ...entry, by: "", what: "changed", count: 2 })).toBe(
        "Changed 2 items. The backend's own reason.",
      );
      expect(changeMessage({ ...entry, by: "  ", what: "removed", count: 1 })).toBe(
        "Removed 1 item. The backend's own reason.",
      );
      expect(changeMessage({ ...entry, by: "", what: "opened", count: 1 })).toBe(
        "Opened a wall for a portal. The backend's own reason.",
      );
    });

    it("ends after what happened when the backend gives no reason", () => {
      expect(changeMessage({ ...entry, reason: "", what: "removed", count: 2 })).toBe(
        "Whoever, part 2 removed 2 items.",
      );
      expect(changeMessage({ ...entry, reason: " ", what: "opened", count: 1 })).toBe(
        "Whoever, part 2 opened a wall for a portal.",
      );
    });

    it("shows who and why as received, with no word of its own for a role", () => {
      const said = changeMessage({ ...entry, by: "<b>R</b>", reason: "a reason without a full stop", what: "changed", count: 2 });
      expect(said).toBe("<b>R</b> changed 2 items. a reason without a full stop");
    });
  });

  it("says why Start trace is unavailable, differently for each reason (FR-039)", () => {
    expect(startUnavailableMessage("grid_not_confirmed")).toMatch(/grid/i);
    expect(startUnavailableMessage("no_model_selected")).toMatch(/model/i);
    expect(startUnavailableMessage("start_in_flight")).toMatch(/starting/i);
  });

  it("says why the models are locked while a trace runs (FR-040)", () => {
    expect(modelsLockedMessage()).toMatch(/while a trace is running/);
    expect(showToolCallsLabel()).toMatch(/tool calls/);
  });

  it("has a problem of its own for a start that got no answer, shown as written", () => {
    const notStarted = traceNotStartedProblem();
    expect(KNOWN_KINDS).not.toContain(notStarted.kind);
    expect(problemMessage(notStarted)).toBe(notStarted.message);
    expect(notStarted.message).toMatch(/did not answer/);
  });
});

describe("the export (FR-054 to FR-059)", () => {
  it("lists what the file will contain, each count with its own word", () => {
    expect(exportContentsMessage({ walls: 9, portals: 2, lights: 3 })).toBe(
      "The file will contain 9 wall segments, 2 portals, and 3 light sources.",
    );
    expect(exportContentsMessage({ walls: 1, portals: 1, lights: 1 })).toBe(
      "The file will contain 1 wall segment, 1 portal, and 1 light source.",
    );
  });

  it("states a count of zero as zero, and groups the digits of a large one", () => {
    expect(exportContentsMessage({ walls: 1200, portals: 0, lights: 0 })).toBe(
      "The file will contain 1,200 wall segments, 0 portals, and 0 light sources.",
    );
  });

  it("says there is nothing to export, and what would change that (FR-056)", () => {
    expect(exportNothingMessage()).toMatch(/nothing to export/i);
    expect(exportNothingMessage()).toMatch(/trace/i);
  });

  it("says, while a trace runs, that the download appears when it ends", () => {
    expect(exportRunningMessage()).toMatch(/download/i);
    expect(exportRunningMessage()).toMatch(/when the trace ends/);
  });

  it("says plainly that a simulated download is a fixed sample without the map's geometry (FR-058)", () => {
    const text = exportSampleMessage();
    expect(text).toMatch(/fixed sample file/);
    expect(text).toMatch(/does not contain/);
    expect(text).toMatch(/on the map/);
    expect(text).toMatch(/simulated/i);
  });

  it("states the export in one line, differently for each state (FR-003)", () => {
    const lines = [
      exportSummaryMessage("nothing_to_export", false),
      exportSummaryMessage("running", false),
      exportSummaryMessage("complete", false),
      exportSummaryMessage("incomplete", false),
      exportSummaryMessage("complete", true),
    ];
    expect(new Set(lines).size).toBe(lines.length);
    expect(exportSummaryMessage("complete", false)).toBe("Ready");
    expect(exportSummaryMessage("complete", true)).toBe("Downloaded");
    expect(exportSummaryMessage("incomplete", true)).toBe("Downloaded");
    expect(exportSummaryMessage("incomplete", false)).toMatch(/incomplete/i);
  });

  it("says a download is only a download once there is something to download", () => {
    // "Downloaded" is about the result on the map: with none, or a trace running, it is not said.
    expect(exportSummaryMessage("nothing_to_export", true)).toBe(exportSummaryMessage("nothing_to_export", false));
    expect(exportSummaryMessage("running", true)).toBe(exportSummaryMessage("running", false));
  });

  it("says a download failed for as long as its error is shown, whether or not one succeeded before", () => {
    expect(exportSummaryMessage("complete", false, true)).toBe("Download failed");
    expect(exportSummaryMessage("complete", true, true)).toBe("Download failed");
    expect(exportSummaryMessage("incomplete", true, true)).toBe("Download failed");
    // The error is gone: what was true before it is said again.
    expect(exportSummaryMessage("complete", true, false)).toBe("Downloaded");
    expect(exportSummaryMessage("complete", false, false)).toBe("Ready");
  });

  it("says nothing of a failed download where there is no download to speak of", () => {
    expect(exportSummaryMessage("nothing_to_export", true, true)).toBe(exportSummaryMessage("nothing_to_export", false));
    expect(exportSummaryMessage("running", true, true)).toBe(exportSummaryMessage("running", false));
  });

  it("lists what the file of an incomplete trace will contain, a kind with none included (FR-055)", () => {
    expect(exportIncompleteTitle()).toBe("Incomplete trace");
    expect(exportIncompleteMessage({ walls: 5, portals: 0, lights: 0 }, "cancelled")).toBe(
      "The trace was cancelled. The file will contain only what was placed until then: 5 wall segments, 0 portals, and 0 light sources.",
    );
    expect(exportIncompleteMessage({ walls: 1, portals: 1, lights: 1 }, "failed")).toContain(
      "1 wall segment, 1 portal, and 1 light source.",
    );
    expect(exportIncompleteMessage({ walls: 1234, portals: 0, lights: 0 }, "capped")).toContain("1,234 wall segments");
  });

  it("names in the warning why the trace is incomplete, in one short phrase", () => {
    const counts = { walls: 5, portals: 0, lights: 0 };
    const rest = " The file will contain only what was placed until then: 5 wall segments, 0 portals, and 0 light sources.";
    expect(exportIncompleteMessage(counts, "cancelled")).toBe(`The trace was cancelled.${rest}`);
    expect(exportIncompleteMessage(counts, "failed")).toBe(`The trace failed.${rest}`);
    expect(exportIncompleteMessage(counts, "capped")).toBe(`The trace was stopped at the budget cap.${rest}`);
    // The cause only: the backend's reason is the status area's to give.
    for (const cause of ["cancelled", "failed", "capped"] as const) {
      expect(exportIncompleteCause(cause)).toBe(exportIncompleteMessage(counts, cause).slice(0, -rest.length));
    }
  });

  it("says the same of an incomplete trace in the step's summary as in its warning", () => {
    expect(exportSummaryMessage("incomplete", false)).toBe(exportIncompleteTitle());
  });

  it("knows the one refusal after which the map must be loaded again (plan.md, \"Failures\")", () => {
    expect(mapMustBeLoadedAgain({ kind: "map_not_found", message: "m" })).toBe(true);
    // Only the trace is missing: a new trace is the recovery, not another map.
    expect(mapMustBeLoadedAgain({ kind: "trace_not_found", message: "m" })).toBe(false);
    for (const kind of ["trace_running", "internal_error", "export_unavailable", "grid_not_confirmed", "something_new"]) {
      expect(mapMustBeLoadedAgain({ kind, message: "m" })).toBe(false);
    }
    expect(mapMustBeLoadedAgain(traceNotCancelledProblem())).toBe(false);
    expect(mapMustBeLoadedAgain(traceNotStartedProblem())).toBe(false);
  });

  it("knows the refusal that says the backend no longer has the trace", () => {
    expect(traceIsGone({ kind: "trace_not_found", message: "m" })).toBe(true);
    for (const kind of ["map_not_found", "trace_running", "internal_error", "something_new"]) {
      expect(traceIsGone({ kind, message: "m" })).toBe(false);
    }
    expect(traceIsGone(traceNotCancelledProblem())).toBe(false);
  });

  it("names the recovery of each refusal: the map again for a lost map, a new trace for a lost trace", () => {
    expect(loadMapAgainLabel()).toBe("Load the map again");
    expect(problemMessage({ kind: "map_not_found", message: "m" })).toBe(
      "The backend no longer has this map. Load the map again.",
    );
    expect(problemMessage({ kind: "trace_not_found", message: "m" })).toBe(
      "The backend no longer has this trace. Start a new trace.",
    );
  });

  it("has a refusal of its own for a cancel that got no answer, shown as written", () => {
    const noAnswer = traceNotCancelledProblem();
    expect(problemMessage(noAnswer)).toBe(noAnswer.message);
    expect(noAnswer.message).toBe(
      "The trace could not be cancelled: the backend did not answer. The trace is still running. Check that the backend is running, then cancel again.",
    );
    expect(noAnswer.kind).not.toBe(traceNotStartedProblem().kind);
    expect(traceNotCancelledTitle()).toBe("The trace was not cancelled");
  });

  it("says a trace is being cancelled, in its own words", () => {
    expect(traceCancellingMessage()).toBe("Cancelling the trace");
    expect(traceCancellingMessage()).not.toBe(traceStartingMessage());
  });

  it("has its own sentences for a file that did not arrive and one that could not be saved (FR-059)", () => {
    expect(downloadNotReceivedMessage()).toMatch(/did not answer/);
    expect(downloadNotSavedMessage()).toMatch(/could not be saved/);
    expect(downloadNotSavedMessage()).not.toBe(downloadNotReceivedMessage());
    expect(downloadDoneMessage()).toMatch(/downloaded/i);
  });
});
