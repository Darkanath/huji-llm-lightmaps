// User Story 7, acceptance scenario 3, "an Estimated grid" (T108): the stand-in plays
// standin/scenarios/estimated-grid.json. After a map is loaded the Grid step shows the
// proposal as "Estimated", with what that means, and not as "Detected"; the columns field
// holds the proposed number and the overlay shows that grid; the proposal confirms nothing,
// so Start trace is unavailable and says why; a value the user types wins over the proposal;
// and the whole flow then goes to its end: the grid is confirmed, a model chosen, the trace
// completes and the file is downloaded.
//
// The proposal's source and the size of its cells are read from the scenario file. The
// columns expected follow from them and from the image by the stand-in's rule: the width
// divided by the cell, to the nearest whole number. The image used is one that such cells
// fill exactly, which the test checks first, so that this number is itself usable. The rows
// and cell of a number of columns follow the grid rule (contracts/workspace/v1/README.md,
// "The grid rule"): cell = floor(W / C), rows = floor(H / cell). The Simulated marker is
// checked in every state the tests pass through (SC-016).
import { readFileSync } from "node:fs";
import { join } from "node:path";

import type { Page, Request } from "@playwright/test";

import { REPO_ROOT } from "../../scripts/stack.mjs";
import type { ConfirmedGrid, GridProposal } from "../../src/contract/generated/api";
import { formatNumber, formatPixels } from "../../src/workspace/format";
import { expect, test } from "../fixtures/images";
import { expectNoAxeViolations } from "../support/axe";
import {
  choose,
  chooseButton,
  drawing,
  expectSimulatedMarker,
  mapHeader,
  mapOf,
  openWorkspace,
  panel,
  stepHeader,
  type GivenMap,
} from "../support/workspace";

/** The one file the simulated backend gives (FR-092), as committed. */
const SAMPLE = readFileSync(join(REPO_ROOT, "standin", "fixtures", "sample.dd2vtt"));

/** Where a trace is started, as the page requests it through its own origin. */
const TRACES_PATH = "/api/v1/traces";

/** The proposal a scenario of the stand-in makes, from its file. */
function proposalOf(name: string): { source: string; cellPx: number } {
  const file: { proposal: { available: boolean; source?: string; cell_px?: number } } = JSON.parse(
    readFileSync(join(REPO_ROOT, "standin", "scenarios", `${name}.json`), "utf8"),
  );
  return { source: file.proposal.source ?? "", cellPx: file.proposal.cell_px ?? 0 };
}

/** A grid as the screen states it: the columns, and the rows and the cell the rule gives them. */
type Grid = { columns: number; rows: number; cell: number };

/** The grid rule for a number of columns on this image. */
function gridOf(map: GivenMap, columns: number): Grid {
  const cell = Math.floor(map.width / columns);
  return { columns, rows: Math.floor(map.height / cell), cell };
}

/** Whether the grid's cells cover the whole image, so that confirming it crops nothing. */
const fillsExactly = (map: GivenMap, grid: Grid): boolean =>
  grid.columns * grid.cell === map.width && grid.rows * grid.cell === map.height;

// ---------------------------------------------------------------------------------------
// The parts of the screen
// ---------------------------------------------------------------------------------------

const gridStep = (page: Page) => panel(page).getByRole("region", { name: "Grid" });
const modelStep = (page: Page) => panel(page).getByRole("region", { name: "Model", exact: true });
const exportStep = (page: Page) => panel(page).getByRole("region", { name: "Export" });
const columnsField = (page: Page) => gridStep(page).getByRole("textbox", { name: "Columns" });
const confirmButton = (page: Page) => gridStep(page).getByRole("button", { name: "Confirm grid" });
/** The value the step states beside a term: "Rows" or "Cell size". */
const stated = (page: Page, term: string) =>
  gridStep(page).locator(`xpath=.//dt[normalize-space()="${term}"]/following-sibling::dd`);
const modelList = (page: Page) => modelStep(page).getByRole("radiogroup", { name: "Model" });
const startButton = (page: Page) => modelStep(page).getByRole("button", { name: "Start trace" });
const cancelButton = (page: Page) => modelStep(page).getByRole("button", { name: "Cancel trace" });
const downloadButton = (page: Page) => exportStep(page).getByRole("button", { name: "Download Universal VTT file" });
const statusArea = (page: Page) => page.getByRole("region", { name: "Trace status" });
const liveStatus = (page: Page) => statusArea(page).getByRole("status");
const drawn = (page: Page, map: GivenMap) => drawing(page, map.name).locator('[data-layer="geometry"] [data-shape]');
/** The grid drawn over the map: one group, hidden from assistive technology. */
const overlay = (page: Page, map: GivenMap) => drawing(page, map.name).locator('g[aria-hidden="true"]');

const isConfirmation = (request: Request): boolean =>
  request.method() === "PUT" && /^\/api\/v1\/maps\/[^/]+\/grid$/.test(new URL(request.url()).pathname);

const isStart = (request: Request): boolean =>
  request.method() === "POST" && new URL(request.url()).pathname === TRACES_PATH;

/** Every request of one kind the page sends from now on, as the test goes. */
function requests(page: Page, wanted: (request: Request) => boolean): readonly Request[] {
  const seen: Request[] = [];
  page.on("request", (request) => {
    if (wanted(request)) seen.push(request);
  });
  return seen;
}

/** Loads the map by the picker and returns the proposal the backend answered with. */
async function load(page: Page, map: GivenMap): Promise<GridProposal> {
  const answered = page.waitForResponse((response) =>
    /^\/api\/v1\/maps\/[^/]+\/grid-proposal$/.test(new URL(response.url()).pathname),
  );
  await choose(page, chooseButton(page), map);
  const proposal = (await (await answered).json()) as GridProposal;
  await expect(drawing(page, map.name)).toBeVisible();
  // The step is open, and the proposal has been answered: nothing is awaited any more.
  await expect(stepHeader(page, "Grid")).toHaveAttribute("aria-expanded", "true");
  await expect(gridStep(page).getByText("Looking for a grid in the image")).toHaveCount(0);
  return proposal;
}

/**
 * The Grid step, the map header and the overlay all show this grid, one that fills the
 * image: the rows and the cell stated, and one pattern of one cell over the whole image.
 */
async function expectGridShown(page: Page, map: GivenMap, grid: Grid): Promise<void> {
  await expect(columnsField(page)).toHaveValue(String(grid.columns));
  await expect(stated(page, "Rows")).toHaveText(formatNumber(grid.rows));
  await expect(stated(page, "Cell size")).toHaveText(formatPixels(grid.cell));
  await expect(mapHeader(page)).toContainText(
    `${formatNumber(grid.columns)} × ${formatNumber(grid.rows)} cells · ${formatPixels(grid.cell)}`,
  );

  const layer = overlay(page, map);
  await expect(layer).toHaveCount(1);
  const cells = layer.locator("pattern");
  // One pattern only: no hatch, as nothing would be removed.
  await expect(cells).toHaveCount(1);
  await expect(cells).toHaveAttribute("width", String(grid.cell));
  await expect(cells).toHaveAttribute("height", String(grid.cell));
  const area = layer.locator("> rect");
  await expect(area).toHaveCount(1);
  for (const [name, value] of [
    ["x", 0],
    ["y", 0],
    ["width", grid.columns * grid.cell],
    ["height", grid.rows * grid.cell],
  ] as const) {
    await expect(area).toHaveAttribute(name, String(value));
  }
}

/** The step's summary of this grid, before the word that says whether it is confirmed. */
const summaryOf = (grid: Grid): string =>
  `${formatNumber(grid.columns)} × ${formatNumber(grid.rows)} · ${formatPixels(grid.cell)}`;

// ---------------------------------------------------------------------------------------
// The scenario
// ---------------------------------------------------------------------------------------

test.describe("the stand-in's scenario of an estimated grid", { tag: "@scenario:estimated-grid" }, () => {
  const played = proposalOf("estimated-grid");

  /** The map, and the grid the scenario proposes for it: cells of the file's size. */
  function proposedFor(map: GivenMap): Grid {
    expect(played.source, "the scenario's proposal is an estimate").toBe("estimated");
    expect(played.cellPx, "the scenario gives the size of a cell").toBeGreaterThan(0);
    // The width over the cell, to the nearest whole number, a half upwards.
    const proposed = gridOf(map, Math.floor((2 * map.width + played.cellPx) / (2 * played.cellPx)));
    expect(proposed.cell, "the image divides into cells of the scenario's size").toBe(played.cellPx);
    expect(fillsExactly(map, proposed), "cells of the scenario's size fill the image exactly").toBe(true);
    return proposed;
  }

  test("the proposal is shown as Estimated with what that means, fills the columns field, is drawn over the map, and confirms nothing", async ({
    page,
    images,
  }) => {
    const settings = await openWorkspace(page);
    const confirmed = requests(page, isConfirmation);
    const started = requests(page, isStart);
    const map = mapOf(images.map2800x2100);
    const proposed = proposedFor(map);
    expect(proposed.columns).toBeLessThanOrEqual(settings.max_columns);
    await expectSimulatedMarker(page);

    // The backend's answer is the scenario's, and the screen shows what it answered.
    expect(await load(page, map)).toMatchObject({ available: true, source: played.source, columns: proposed.columns });

    await expect(gridStep(page).getByText("Estimated", { exact: true })).toBeVisible();
    await expect(gridStep(page).getByText("the image shows no grid, so this is a guess to check")).toBeVisible();
    await expect(gridStep(page).getByText("Detected", { exact: true })).toHaveCount(0);
    await expect(gridStep(page).getByText("from visible grid lines")).toHaveCount(0);
    await expectGridShown(page, map, proposed);

    // A proposal is never a confirmed grid (FR-030): it waits for the user.
    await expect(stepHeader(page, "Grid")).toContainText(`${summaryOf(proposed)} · not confirmed`);
    await expect(gridStep(page).getByTestId("grid-confirmed")).toHaveCount(0);
    await expect(confirmButton(page)).not.toHaveAttribute("aria-disabled", "true");
    expect(confirmed, "nothing was confirmed").toHaveLength(0);
    await expectSimulatedMarker(page);
    await expectNoAxeViolations(page);

    // So no trace can start: Start trace is unavailable, says why, and sends nothing, even
    // with a model chosen.
    await stepHeader(page, "Model").click();
    await expect(stepHeader(page, "Model")).toHaveAttribute("aria-expanded", "true");
    const model = settings.providers.find((provider) => provider.key_present)?.models[0];
    if (model === undefined) throw new Error("The settings offer no model of a provider with a key.");
    await modelList(page).getByRole("radio", { name: model.name }).check();
    await expect(startButton(page)).toHaveAttribute("aria-disabled", "true");
    await expect(startButton(page)).toHaveAccessibleDescription("Confirm the grid before starting a trace.");
    await expect(modelStep(page).getByText("Confirm the grid before starting a trace.", { exact: true })).toBeVisible();
    await startButton(page).click({ force: true });
    await startButton(page).press("Enter");
    await expect(cancelButton(page)).toHaveCount(0);
    expect(started, "no trace was asked for").toHaveLength(0);
    expect(confirmed, "nothing was confirmed").toHaveLength(0);
    await expect(stepHeader(page, "Grid")).toContainText("· not confirmed");
    await expectSimulatedMarker(page);
    await expectNoAxeViolations(page);
  });

  test("a typed value wins over the proposal, and with it confirmed the trace completes and the file is downloaded", async ({
    page,
    images,
  }) => {
    const settings = await openWorkspace(page);
    const confirmed = requests(page, isConfirmation);
    const map = mapOf(images.map2800x2100);
    const proposed = proposedFor(map);
    // The user's own number: half the columns proposed, in cells twice as wide.
    const typed = gridOf(map, proposed.columns / 2);
    expect(Number.isInteger(typed.columns), "the proposal has an even number of columns").toBe(true);
    expect(fillsExactly(map, typed), "the typed grid fills the image exactly").toBe(true);

    await load(page, map);
    await expect(gridStep(page).getByText("Estimated", { exact: true })).toBeVisible();
    await expectGridShown(page, map, proposed);
    await expectSimulatedMarker(page);
    await expectNoAxeViolations(page);

    // Typed over the proposal: the step, the header and the overlay follow the user's value.
    await columnsField(page).fill(String(typed.columns));
    await expectGridShown(page, map, typed);
    await expect(stepHeader(page, "Grid")).toContainText(`${summaryOf(typed)} · not confirmed`);
    await expectSimulatedMarker(page);
    await expectNoAxeViolations(page);

    // Confirmed: what is sent and what the backend confirms is the user's value.
    const answered = page.waitForResponse((response) => isConfirmation(response.request()));
    await confirmButton(page).click();
    const response = await answered;
    expect(response.status()).toBe(200);
    expect((await response.json()) as ConfirmedGrid).toMatchObject({
      columns: typed.columns,
      rows: typed.rows,
      cell_size_px: typed.cell,
      crop_right_px: 0,
      crop_bottom_px: 0,
    });
    expect(confirmed.map((request) => request.postDataJSON() as unknown)).toEqual([
      { columns: typed.columns, crop_consent: false },
    ]);
    await expect(stepHeader(page, "Grid")).toContainText(`${summaryOf(typed)} · confirmed`);
    await expect(mapHeader(page)).toContainText(
      `${formatNumber(typed.columns)} × ${formatNumber(typed.rows)} cells · ${formatPixels(typed.cell)}`,
    );
    await expect(stepHeader(page, "Model")).toHaveAttribute("aria-expanded", "true");
    await expectSimulatedMarker(page);
    await expectNoAxeViolations(page);

    // The rest of the flow: a model, the trace to its end, the download.
    const model = settings.providers.find((provider) => provider.key_present)?.models[0];
    if (model === undefined) throw new Error("The settings offer no model of a provider with a key.");
    await modelList(page).getByRole("radio", { name: model.name }).check();
    await expect(startButton(page)).not.toHaveAttribute("aria-disabled", "true");
    await expectNoAxeViolations(page);
    await startButton(page).click();
    await expect(cancelButton(page)).toBeVisible();
    await expectSimulatedMarker(page);

    await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true", { timeout: 15_000 });
    await expect(liveStatus(page)).toContainText("Trace complete");
    expect(await drawn(page, map).count()).toBeGreaterThan(0);
    await expect(stepHeader(page, "Export")).toContainText("Ready");
    await expectSimulatedMarker(page);
    await expectNoAxeViolations(page);

    const saving = page.waitForEvent("download");
    await downloadButton(page).click();
    const saved = await saving;
    expect(saved.suggestedFilename()).toBe(`${map.name.replace(/\.[^.]*$/, "")}.dd2vtt`);
    expect(readFileSync(await saved.path()).equals(SAMPLE), "the bytes saved are standin/fixtures/sample.dd2vtt").toBe(true);
    await expect(stepHeader(page, "Export")).toContainText("Downloaded");
    await expectSimulatedMarker(page);
    await expectNoAxeViolations(page);
  });
});
