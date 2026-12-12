// What the three scenario tests of this folder share (T107): the parts of the screen, what a
// scenario's file says it plays, and the flow a user runs from the empty workspace to a trace
// that is running. Each step of the flow looks for the Simulated marker in the state it
// reached (FR-011, SC-016).
//
// Every name, limit and model comes from the Settings the page loaded; every reason, phase
// and count expected comes from the scenario file the stand-in plays (standin/scenarios/),
// never from the text of a test. The numbers of the grid are worked out by hand from the grid
// rule, beside their working, as in the story of User Story 2.
import { readFileSync } from "node:fs";
import { join } from "node:path";

import type { Download, Page, Response } from "@playwright/test";

import { REPO_ROOT } from "../../scripts/stack.mjs";
import type { Settings } from "../../src/contract/generated/api";
import { expect } from "../fixtures/images";
import { expectNoAxeViolations } from "../support/axe";
import {
  choose,
  chooseButton,
  drawing,
  dropZone,
  expectSimulatedMarker,
  mapHeader,
  panel,
  settingsDuring,
  stepHeader,
  type GivenMap,
} from "../support/workspace";

/** The one file the simulated backend gives (FR-092), as committed. */
export const SAMPLE = readFileSync(join(REPO_ROOT, "standin", "fixtures", "sample.dd2vtt"));

/** What the Export step says of a simulated download (FR-058). */
export const SAMPLE_NOTICE = /fixed sample file: it does not contain the walls, portals and light sources on the map/;

/** The longest a trace of the stand-in may take to reach its end on the screen. */
export const TRACE_ENDS_WITHIN = { timeout: 15_000 } as const;

// ---------------------------------------------------------------------------------------
// The parts of the screen
// ---------------------------------------------------------------------------------------

export const gridStep = (page: Page) => panel(page).getByRole("region", { name: "Grid" });
export const modelStep = (page: Page) => panel(page).getByRole("region", { name: "Model", exact: true });
export const exportStep = (page: Page) => panel(page).getByRole("region", { name: "Export" });
export const startButton = (page: Page) => modelStep(page).getByRole("button", { name: "Start trace" });
export const cancelButton = (page: Page) => modelStep(page).getByRole("button", { name: "Cancel trace" });
export const downloadButton = (page: Page) =>
  exportStep(page).getByRole("button", { name: "Download Universal VTT file" });
export const statusArea = (page: Page) => page.getByRole("region", { name: "Trace status" });
export const liveStatus = (page: Page) => statusArea(page).getByRole("status");
export const progress = (page: Page) => statusArea(page).getByRole("progressbar", { name: "Trace progress" });
export const feedLines = (page: Page) =>
  page.getByRole("region", { name: "Model thinking" }).getByRole("listitem");
/** The warning of the Export step after a trace that was stopped. */
export const incompleteWarning = (page: Page) =>
  exportStep(page).locator('[data-tone="warning"]').filter({ hasText: "Incomplete trace" });

const columnsField = (page: Page) => gridStep(page).getByRole("textbox", { name: "Columns" });
/** The value the Grid step states beside a term: "Rows" or "Cell size". */
const stated = (page: Page, term: string) =>
  gridStep(page).locator(`xpath=.//dt[normalize-space()="${term}"]/following-sibling::dd`);
/** The one cell the grid drawn over the map repeats. */
const overlayCell = (page: Page, map: GivenMap) =>
  drawing(page, map.name).locator('g[aria-hidden="true"] pattern').first();
const drawn = (page: Page, map: GivenMap, kind: "wall" | "portal" | "light") =>
  drawing(page, map.name).locator(`[data-layer="geometry"] [data-shape="${kind}"]`);

// ---------------------------------------------------------------------------------------
// Counts
// ---------------------------------------------------------------------------------------

export type Counts = { walls: number; portals: number; lights: number };

export const total = (counts: Counts): number => counts.walls + counts.portals + counts.lights;

/** The items drawn on the map, by kind. */
export async function drawnCounts(page: Page, map: GivenMap): Promise<Counts> {
  return {
    walls: await drawn(page, map, "wall").count(),
    portals: await drawn(page, map, "portal").count(),
    lights: await drawn(page, map, "light").count(),
  };
}

/** The three numbers the status area states, in its order: walls, portals, light sources. */
export async function statedCounts(page: Page): Promise<Counts> {
  const text = (await liveStatus(page).textContent()) ?? "";
  const numbers = [...text.matchAll(/([\d,]+)\s*(?:wall segments?|portals?|light sources?)/g)].map((match) =>
    Number((match[1] ?? "").replace(/,/g, "")),
  );
  expect(numbers, `three counts in "${text}"`).toHaveLength(3);
  return { walls: numbers[0] ?? -1, portals: numbers[1] ?? -1, lights: numbers[2] ?? -1 };
}

// ---------------------------------------------------------------------------------------
// The scenario's file
// ---------------------------------------------------------------------------------------

/** What a scenario of the stand-in plays, as its file says. */
export type Played = {
  /** The grid it proposes for a map: where the cell size comes from, and the size. */
  proposal: { source: string; cellPx: number };
  /** The phases it goes through before its ending, in order. */
  phases: { name: string; total: number }[];
  /** How it ends: "completed", "failed" or "capped". */
  ending: string;
  /** The reason it gives with its ending, in plain language; empty when it gives none. */
  reason: string;
  /** What it places before its ending. */
  counts: Counts;
  reportsCost: boolean;
};

export function scenarioOf(name: string): Played {
  const file: {
    proposal: { source: string; cell_px: number };
    trace: {
      events: { event: { type: string; reason?: string; name?: string; total?: number } }[];
      cost: unknown;
    };
  } = JSON.parse(readFileSync(join(REPO_ROOT, "standin", "scenarios", `${name}.json`), "utf8"));
  const events = file.trace.events.map((timed) => timed.event);
  const placed = (type: string): number => events.filter((event) => event.type === type).length;
  const last = events.at(-1);
  return {
    proposal: { source: file.proposal.source, cellPx: file.proposal.cell_px },
    phases: events
      .filter((event) => event.type === "phase_started")
      .map((event) => ({ name: event.name ?? "", total: event.total ?? 0 })),
    ending: last?.type ?? "",
    reason: last?.reason ?? "",
    counts: { walls: placed("wall_placed"), portals: placed("portal_placed"), lights: placed("light_placed") },
    reportsCost: file.trace.cost !== null,
  };
}

// ---------------------------------------------------------------------------------------
// The flow, state by state
// ---------------------------------------------------------------------------------------

/**
 * Reloads the page, as the user would, and returns the settings of the new page. The browser
 * asks before leaving a result that was not downloaded; the user confirms leaving.
 */
export function reloadWorkspace(page: Page): Promise<Settings> {
  page.once("dialog", (question) => void question.accept());
  return settingsDuring(page, () => page.reload());
}

/** The workspace as it opens: the backend says it is simulated, and the drop zone waits for a map. */
export async function expectEmptyWorkspace(page: Page, settings: Settings): Promise<void> {
  expect(settings.simulated).toBe(true);
  await expect(dropZone(page)).toBeVisible();
  await expect(chooseButton(page)).toBeVisible();
  await expect(statusArea(page)).toContainText("No trace yet");
  await expectSimulatedMarker(page);
  await expectNoAxeViolations(page);
}

const literally = (text: string): string => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/**
 * From the empty workspace to a trace that is running, as a user goes: the map is chosen,
 * the proposal is read, another number of columns is typed and confirmed, a model is chosen
 * and Start trace is pressed. The map must be the one of 2800 by 2100 pixels: the numbers of
 * the grid below are worked out for it. Returns the model chosen.
 */
export async function startTrace(
  page: Page,
  map: GivenMap,
  settings: Settings,
  played: Played,
): Promise<{ id: string; name: string }> {
  expect([map.width, map.height], "the map the grid below is worked out for").toEqual([2800, 2100]);

  // The map is loaded: the Grid step is open and shows the scenario's proposal.
  await choose(page, chooseButton(page), map);
  await expect(drawing(page, map.name)).toBeVisible();
  await expect(mapHeader(page)).toContainText(map.name);
  await expect(stepHeader(page, "Grid")).toHaveAttribute("aria-expanded", "true");
  await expect(gridStep(page).getByText("Looking for a grid in the image")).toHaveCount(0);
  const source = played.proposal.source === "detected" ? "Detected" : "Estimated";
  await expect(gridStep(page).getByText(source, { exact: true })).toBeVisible();
  // The cells proposed divide the width exactly, so the columns are the one divided by the other.
  expect(map.width % played.proposal.cellPx, "the proposed cell divides the width").toBe(0);
  await expect(columnsField(page)).toHaveValue(String(map.width / played.proposal.cellPx));
  await expect(overlayCell(page, map)).toHaveAttribute("width", String(played.proposal.cellPx));
  await expect(stepHeader(page, "Grid")).toContainText("not confirmed");
  await expectSimulatedMarker(page);
  await expectNoAxeViolations(page);

  // A value is typed, and the overlay follows it.
  // 20 columns: cell = floor(2800 / 20) = 140; rows = floor(2100 / 140) = 15; no crop.
  await columnsField(page).fill("20");
  await expect(stated(page, "Rows")).toHaveText("15");
  await expect(stated(page, "Cell size")).toHaveText("140 px");
  await expect(overlayCell(page, map)).toHaveAttribute("width", "140");
  await expect(mapHeader(page)).toContainText("20 × 15 cells · 140 px");
  await expectSimulatedMarker(page);
  await expectNoAxeViolations(page);

  // The grid is confirmed: the Model step opens.
  await gridStep(page).getByRole("button", { name: "Confirm grid" }).click();
  await expect(stepHeader(page, "Grid")).toContainText("20 × 15 · 140 px · confirmed");
  await expect(stepHeader(page, "Model")).toHaveAttribute("aria-expanded", "true");
  await expect(startButton(page)).toBeVisible();
  await expectSimulatedMarker(page);
  await expectNoAxeViolations(page);

  // A model is chosen: the first one offered by a provider that has a key.
  const model = settings.providers.find((provider) => provider.key_present)?.models[0];
  if (model === undefined) throw new Error("The settings offer no model of a provider with a key.");
  const choice = modelStep(page).getByRole("radiogroup").getByRole("radio", { name: model.name });
  await choice.check();
  await expect(choice).toBeChecked();
  await expect(stepHeader(page, "Model")).toContainText(model.name);
  await expect(startButton(page)).not.toHaveAttribute("aria-disabled", "true");
  await expectSimulatedMarker(page);
  await expectNoAxeViolations(page);

  // The trace is running: Cancel trace stands where Start trace was. The marker is looked at
  // first, and the phase after it, so that the trace is known to have been running still when
  // the marker was seen. A trace lasts a second or two here: the accessibility of this state
  // is checked in the story of User Story 3, not again in this short while.
  await startButton(page).click();
  await expect(cancelButton(page)).toBeVisible();
  await expectSimulatedMarker(page);
  expect(played.phases.length).toBeGreaterThan(0);
  const names = played.phases.map((phase) => literally(phase.name)).join("|");
  const phases = played.phases[0]?.total ?? 0;
  await expect(liveStatus(page)).toContainText(new RegExp(`(?:${names})[\\s\\S]*Step \\d+ of ${phases}`));
  await expect(progress(page)).toBeVisible();
  return model;
}

/** Chooses the download and returns what the browser saved and what the backend answered. */
export async function download(page: Page): Promise<{ saved: Download; bytes: Buffer; response: Response }> {
  const saving = page.waitForEvent("download");
  const answered = page.waitForResponse((response) => new URL(response.url()).pathname.endsWith("/export"));
  await downloadButton(page).click();
  const saved = await saving;
  return { saved, bytes: readFileSync(await saved.path()), response: await answered };
}

/** The name the backend gives the export of a map of this name. */
export const exportNameOf = (mapName: string): string => `${mapName.replace(/\.[^.]*$/, "")}.dd2vtt`;

// ---------------------------------------------------------------------------------------
// A trace that is stopped partway: what the failure and the capped scenarios share
// ---------------------------------------------------------------------------------------

/**
 * The trace has stopped partway with this outcome: the status area gives the outcome and the
 * scenario's reason, what was placed stays on the map and in the feed, and Start trace is
 * available again. Returns the counts drawn.
 */
export async function expectStoppedPartway(
  page: Page,
  map: GivenMap,
  played: Played,
  outcome: string,
): Promise<Counts> {
  await expect(liveStatus(page)).toContainText(outcome, TRACE_ENDS_WITHIN);
  // The reason in plain language, as the scenario's file gives it (FR-048).
  expect(played.reason).not.toBe("");
  await expect(liveStatus(page)).toContainText(played.reason);
  await expect(liveStatus(page)).not.toContainText("Trace complete");
  await expect(progress(page)).toHaveCount(0);

  // What was placed before the stop is on the map, and the counts stated are of it (SC-010).
  const counts = await drawnCounts(page, map);
  expect(total(counts)).toBeGreaterThan(0);
  expect(counts).toEqual(played.counts);
  expect(await statedCounts(page)).toEqual(counts);
  // Partway: fewer items than the trace that completes would have placed.
  expect(total(counts)).toBeLessThan(total(scenarioOf("success").counts));
  expect(await feedLines(page).count()).toBeGreaterThan(0);

  // The screen is ready to go on: Start trace is back, and the Export step was not opened.
  await expect(startButton(page)).toBeVisible();
  await expect(startButton(page)).not.toHaveAttribute("aria-disabled", "true");
  await expect(cancelButton(page)).toHaveCount(0);
  await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "false");
  await expect(stepHeader(page, "Export")).toContainText("Incomplete trace");
  return counts;
}

/**
 * The Export step is opened after a trace that stopped partway: it warns that the trace is
 * incomplete, lists what is drawn, and still offers the download.
 */
export async function openExportOfIncompleteTrace(page: Page, counts: Counts): Promise<void> {
  await stepHeader(page, "Export").click();
  await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true");
  const warning = incompleteWarning(page);
  await expect(warning).toBeVisible();
  const listed = ((await warning.textContent()) ?? "")
    .match(/\d[\d,]*(?= (?:wall|portal|light))/g)
    ?.map((number) => Number(number.replace(/,/g, "")));
  expect(listed, "the counts the warning lists are the items drawn").toEqual([
    counts.walls,
    counts.portals,
    counts.lights,
  ]);
  await expect(exportStep(page).getByText(SAMPLE_NOTICE)).toBeVisible();
  await expect(downloadButton(page)).toBeVisible();
  await expect(downloadButton(page)).not.toHaveAttribute("aria-disabled", "true");
}

/**
 * The download of an incomplete trace: the sample file, byte for byte, under the map's name,
 * marked partial by the backend; the warning stays, and nothing on the map changes for it.
 */
export async function downloadPartialResult(page: Page, map: GivenMap, counts: Counts): Promise<void> {
  const { saved, bytes, response } = await download(page);
  expect(response.status()).toBe(200);
  expect(response.headers()["lightmaps-export-completeness"]).toBe("partial");
  expect(saved.suggestedFilename()).toBe(exportNameOf(map.name));
  expect(bytes.equals(SAMPLE), "the bytes saved are standin/fixtures/sample.dd2vtt").toBe(true);
  await expect(stepHeader(page, "Export")).toContainText("Downloaded");
  await expect(incompleteWarning(page)).toBeVisible();
  expect(await drawnCounts(page, map)).toEqual(counts);
}
