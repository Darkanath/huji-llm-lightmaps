// User Story 2, through nginx with real files (T074): acceptance scenarios 1 to 9 and 11 of
// spec.md. A grid is proposed, typed, suggested, refused, offered with a crop and confirmed,
// on generated images of 2800 by 2100, 2000 by 1500 and 1000 by 800 pixels; and the overlay
// follows a changed value within 200 ms on an image of the largest size accepted (SC-006).
// Scenario 10, the confirmation on changing a grid with a result, is in confirmations.spec.ts
// (T104).
//
// Every number expected here was worked out by hand from the grid rule (contracts/workspace/
// v1/README.md, "The grid rule") and is written beside its working: nothing is calculated by
// the screen's own grid module, so that the check is an independent one. The rule, for an
// image of W by H pixels and C columns:
//
//   cell = floor(W / C)     rows = floor(H / cell)
//   crop right = W - C * cell     crop bottom = H - rows * cell
//   refused when a crop is a cell or more; exact when both crops are 0.
//
// The limits (the most columns, how many sizes are suggested, the largest image) are read
// from the Settings the page loaded.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";

import type { Locator, Page, Request } from "@playwright/test";

import type { ConfirmedGrid, Problem } from "../../src/contract/generated/api";
import { expect, test } from "../fixtures/images";
import { expectNoAxeViolations } from "../support/axe";
import {
  choose,
  chooseButton,
  drawing,
  mapHeader,
  mapOf,
  openWorkspace,
  panel,
  showMapColumn,
  showPanel,
  shownAddress,
  stepHeader,
  type GivenMap,
} from "../support/workspace";

/** Where maps are submitted, as the page requests it through its own origin. */
const MAPS_PATH = "/api/v1/maps";

// ---------------------------------------------------------------------------------------
// The sentences of the Grid step, as the user reads them
// ---------------------------------------------------------------------------------------

const FILLS_EXACTLY = "This grid fills the image exactly. No cropping is needed.";
const REFUSED_TITLE = "This number of columns cannot be used";
const CONSENT_LABEL = "Crop the image to fit this grid";
const NEEDS_COLUMNS = "Enter a number of columns first.";
const NEEDS_USABLE_COLUMNS = "Enter a number of columns that can be used first.";
const NEEDS_CONSENT = "Tick the box above to accept the crop first.";

// ---------------------------------------------------------------------------------------
// The parts of the screen
// ---------------------------------------------------------------------------------------

/** The body of the Grid step. */
const gridStep = (page: Page) => panel(page).getByRole("region", { name: "Grid" });
const columnsField = (page: Page) => gridStep(page).getByRole("textbox", { name: "Columns" });
const confirmButton = (page: Page) => gridStep(page).getByRole("button", { name: "Confirm grid" });
const consentBox = (page: Page) => gridStep(page).getByRole("checkbox", { name: CONSENT_LABEL });
/** The one-click sizes that fill the image exactly. */
const fitPills = (page: Page) =>
  gridStep(page).getByRole("group", { name: "Sizes that fit this image exactly" }).getByRole("button");
/** The value the step states beside a term: "Rows" or "Cell size". */
const stated = (page: Page, term: string) =>
  gridStep(page).locator(`xpath=.//dt[normalize-space()="${term}"]/following-sibling::dd`);
const gridSwitch = (page: Page) => mapHeader(page).getByRole("switch", { name: "Grid" });

/** The grid drawn over the map: one group, hidden from assistive technology. */
const overlay = (page: Page, map: GivenMap) => drawing(page, map.name).locator('g[aria-hidden="true"]');

/** Loads the map by the picker and returns the identifier the backend gave it. */
async function load(page: Page, map: GivenMap): Promise<string> {
  const answered = page.waitForResponse(
    (response) => response.request().method() === "POST" && new URL(response.url()).pathname === MAPS_PATH,
  );
  await choose(page, chooseButton(page), map);
  const details = (await (await answered).json()) as { map_id: string };
  await expect(drawing(page, map.name)).toBeVisible();
  // The step is open, and the proposal has been answered: nothing is awaited any more.
  await expect(stepHeader(page, "Grid")).toHaveAttribute("aria-expanded", "true");
  await expect(gridStep(page).getByText("Looking for a grid in the image")).toHaveCount(0);
  return details.map_id;
}

const isConfirmation = (request: Request): boolean =>
  request.method() === "PUT" && /^\/api\/v1\/maps\/[^/]+\/grid$/.test(new URL(request.url()).pathname);

/** Every confirmation of a grid the page sends from now on, as the test goes. */
function confirmations(page: Page): readonly Request[] {
  const seen: Request[] = [];
  page.on("request", (request) => {
    if (isConfirmation(request)) seen.push(request);
  });
  return seen;
}

/** Chooses Confirm grid and returns the backend's answer to the confirmation sent. */
async function confirm(page: Page, press: () => Promise<void> = () => confirmButton(page).click()): Promise<ConfirmedGrid> {
  const answered = page.waitForResponse((response) => isConfirmation(response.request()));
  await press();
  const response = await answered;
  expect(response.status()).toBe(200);
  return (await response.json()) as ConfirmedGrid;
}

/** Asks the backend itself to confirm a grid, beside the screen, and returns its refusal. */
async function refusalOf(page: Page, mapId: string, columns: number, cropConsent: boolean): Promise<Problem> {
  const response = await page.request.put(`${MAPS_PATH}/${mapId}/grid`, {
    data: { columns, crop_consent: cropConsent },
  });
  expect(response.status()).toBe(422);
  return (await response.json()) as Problem;
}

// ---------------------------------------------------------------------------------------
// What is on the screen
// ---------------------------------------------------------------------------------------

type Strip = { x: number; y: number; width: number; height: number };

type DrawnGrid = {
  /** The side of the one cell the pattern repeats, in pixels of the image. */
  cell: number;
  /** The area the cells cover, from the top-left corner of the image. */
  width: number;
  height: number;
  /** The strips a crop would remove, at the right and at the bottom; left out when none. */
  right?: Strip;
  bottom?: Strip;
};

const numbers = async (locator: Locator, names: readonly string[]): Promise<number[]> => {
  const values: number[] = [];
  for (const name of names) values.push(Number(await locator.getAttribute(name)));
  return values;
};

/**
 * The overlay shows this grid: one pattern of one cell, over an area of columns by rows of
 * such cells, and a hatched strip over what a crop would remove.
 */
async function expectOverlay(page: Page, map: GivenMap, grid: DrawnGrid): Promise<void> {
  const layer = overlay(page, map);
  await expect(layer).toHaveCount(1);
  const cells = layer.locator("pattern").first();
  await expect(cells).toHaveAttribute("width", String(grid.cell));
  await expect(cells).toHaveAttribute("height", String(grid.cell));

  // The area is the last rectangle; the strips come before it, the right one first.
  const removed = [grid.right, grid.bottom].filter((strip) => strip !== undefined);
  const rectangles = layer.locator("> rect");
  await expect(rectangles).toHaveCount(removed.length + 1);
  expect(await numbers(rectangles.last(), ["x", "y", "width", "height"])).toEqual([0, 0, grid.width, grid.height]);
  for (const [index, strip] of removed.entries()) {
    expect(await numbers(rectangles.nth(index), ["x", "y", "width", "height"])).toEqual([
      strip.x,
      strip.y,
      strip.width,
      strip.height,
    ]);
  }
  // A second pattern, the hatch, only where something would be removed.
  await expect(layer.locator("pattern")).toHaveCount(removed.length > 0 ? 2 : 1);
}

/** The part of the image the map area shows, in pixels of the image, from its corner. */
async function expectVisibleArea(page: Page, map: GivenMap, width: number, height: number): Promise<void> {
  await expect(drawing(page, map.name)).toHaveAttribute("viewBox", `0 0 ${width} ${height}`);
}

/** Confirm grid is unavailable, says why, and choosing it sends nothing. */
async function expectCannotConfirm(page: Page, reason: string, sent: readonly Request[]): Promise<void> {
  const button = confirmButton(page);
  await expect(button).toHaveAttribute("aria-disabled", "true");
  await expect(button).toHaveAccessibleDescription(reason);
  await expect(gridStep(page).getByText(reason, { exact: true })).toBeVisible();
  const before = sent.length;
  // Pressed all the same, with the pointer and with the keyboard. (Forced: Playwright
  // itself would wait for the button to become available.)
  await button.click({ force: true });
  await button.press("Enter");
  await expect(button).not.toHaveAttribute("aria-busy", "true");
  expect(sent, "nothing was sent").toHaveLength(before);
}

/** No grid is confirmed: the step says so, and the header gives the size of the whole image. */
async function expectNotConfirmed(page: Page, map: GivenMap, size: string): Promise<void> {
  await expect(stepHeader(page, "Grid")).not.toContainText("· confirmed");
  await expect(gridStep(page).getByTestId("grid-confirmed")).toHaveCount(0);
  await expect(mapHeader(page)).toContainText(size);
  await expectVisibleArea(page, map, map.width, map.height);
}

const sha256 = (bytes: Buffer): string => createHash("sha256").update(bytes).digest("hex");

/** Moves focus with Tab alone until it is on the control. */
async function tabTo(page: Page, control: Locator): Promise<void> {
  const focused = () => control.evaluate((element) => element === document.activeElement);
  for (let presses = 0; presses < 60 && !(await focused()); presses += 1) await page.keyboard.press("Tab");
  await expect(control).toBeFocused();
}

// ---------------------------------------------------------------------------------------
// Scenario 1: the proposal
// ---------------------------------------------------------------------------------------

test("the proposal is shown with its source, fills the columns field, is drawn over the map, and confirms nothing", async ({
  page,
  images,
}) => {
  await openWorkspace(page);
  const sent = confirmations(page);
  const map = mapOf(images.map2800x2100);
  await load(page, map);

  // The scenario proposes cells of 70 px: 2800 / 70 = 40 columns. 2100 / 70 = 30 rows.
  await expect(gridStep(page).getByText("Detected", { exact: true })).toBeVisible();
  await expect(gridStep(page).getByText("from visible grid lines")).toBeVisible();
  await expect(columnsField(page)).toHaveValue("40");
  await expect(stated(page, "Rows")).toHaveText("30");
  await expect(stated(page, "Cell size")).toHaveText("70 px");
  await expectOverlay(page, map, { cell: 70, width: 2800, height: 2100 });
  await expect(mapHeader(page)).toContainText("40 × 30 cells · 70 px");

  // A proposal is never a confirmed grid (FR-030): it waits for the user.
  await expect(stepHeader(page, "Grid")).toContainText("40 × 30 · 70 px · not confirmed");
  await expect(confirmButton(page)).not.toHaveAttribute("aria-disabled", "true");
  expect(sent, "nothing was confirmed").toHaveLength(0);
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// Scenario 2: a value that fills the image
// ---------------------------------------------------------------------------------------

test("on 2800 × 2100, a typed value updates rows, cell size and overlay; 40 columns fill the image exactly and confirm with no crop", async ({
  page,
  images,
}) => {
  await openWorkspace(page);
  const sent = confirmations(page);
  const map = mapOf(images.map2800x2100);
  await load(page, map);

  // 35 columns: cell = floor(2800 / 35) = 80; rows = floor(2100 / 80) = 26.
  // Crop right = 2800 - 35 × 80 = 0; crop bottom = 2100 - 26 × 80 = 20.
  await columnsField(page).fill("35");
  await expect(stated(page, "Rows")).toHaveText("26");
  await expect(stated(page, "Cell size")).toHaveText("80 px");
  await expect(mapHeader(page)).toContainText("35 × 26 cells · 80 px");
  await expectOverlay(page, map, {
    cell: 80,
    width: 2800,
    height: 2080,
    bottom: { x: 0, y: 2080, width: 2800, height: 20 },
  });
  // Only the edge that loses pixels is named.
  await expect(gridStep(page)).toContainText(
    "Confirming it removes 20 pixels from the bottom edge, leaving an image of 2,800 × 2,080 px.",
  );
  await expect(gridStep(page)).not.toContainText("right edge");
  await expectNoAxeViolations(page);

  // 40 columns: cell = 2800 / 40 = 70; rows = 2100 / 70 = 30; nothing is left over.
  await columnsField(page).fill("40");
  await expect(stated(page, "Rows")).toHaveText("30");
  await expect(stated(page, "Cell size")).toHaveText("70 px");
  await expect(gridStep(page).getByText(FILLS_EXACTLY, { exact: true })).toBeVisible();
  await expect(consentBox(page)).toHaveCount(0);
  // 40 by 30 cells: 2800 / 70 across, 2100 / 70 down.
  await expectOverlay(page, map, { cell: 70, width: 2800, height: 2100 });
  await expect(mapHeader(page)).toContainText("40 × 30 cells · 70 px");
  await expectNoAxeViolations(page);

  const answer = await confirm(page);

  expect(sent.map((request) => request.postDataJSON() as unknown)).toEqual([{ columns: 40, crop_consent: false }]);
  expect(answer).toEqual({
    columns: 40,
    rows: 30,
    cell_size_px: 70,
    crop_right_px: 0,
    crop_bottom_px: 0,
    working_width_px: 2800,
    working_height_px: 2100,
    working_image_url: null,
  });
  await expect(stepHeader(page, "Grid")).toContainText("40 × 30 · 70 px · confirmed");
  await expect(mapHeader(page)).toContainText("2,800 × 2,100 px");
  await expect(mapHeader(page)).toContainText("40 × 30 cells · 70 px");
  await expectVisibleArea(page, map, 2800, 2100);
  await expectOverlay(page, map, { cell: 70, width: 2800, height: 2100 });
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// Scenario 3: the sizes that fill the image
// ---------------------------------------------------------------------------------------

test("on 2800 × 2100, sizes that fill the image exactly are offered, at most the configured number and never the one in the field, and choosing one sets the field", async ({
  page,
  images,
}) => {
  const settings = await openWorkspace(page);
  const map = mapOf(images.map2800x2100);
  await load(page, map);

  // A grid fills the image when its cell divides both sides, so when it divides their
  // greatest common divisor, 700. With at most 60 columns the cell is at least 2800 / 60,
  // that is 47 or more: 50, 70, 100, 140, 175, 350 and 700 px, which give
  // 56 × 42, 40 × 30, 28 × 21, 20 × 15, 16 × 12, 8 × 6 and 4 × 3.
  //
  // Nearest the value in the field first, the smaller of two equally near first. From 40,
  // which is itself left out: 28 (12 away), 56 (16), 20 (20), 16 (24), 8 (32), 4 (36).
  const from40 = [
    [28, 21],
    [56, 42],
    [20, 15],
    [16, 12],
    [8, 6],
    [4, 3],
  ] as const;
  // From 30: 28 (2 away), 20 (10), 40 (10), 16 (14), 8 (22), 4 (26), 56 (26).
  const from30 = [
    [28, 21],
    [20, 15],
    [40, 30],
    [16, 12],
    [8, 6],
    [4, 3],
    [56, 42],
  ] as const;
  const offered = (pairs: readonly (readonly [number, number])[]): string[] =>
    pairs
      .filter(([columns]) => columns <= settings.max_columns)
      .slice(0, settings.suggestion_count)
      .map(([columns, rows]) => `${columns} × ${rows}`);
  expect(settings.suggestion_count, "the configuration suggests sizes").toBeGreaterThan(0);

  await expect(columnsField(page)).toHaveValue("40");
  await expect(fitPills(page)).toHaveText(offered(from40));
  expect(await fitPills(page).count()).toBeLessThanOrEqual(settings.suggestion_count);
  await expect(fitPills(page).filter({ hasText: /^40 × 30$/ })).toHaveCount(0);

  await columnsField(page).fill("30");
  await expect(fitPills(page)).toHaveText(offered(from30));
  expect(await fitPills(page).count()).toBeLessThanOrEqual(settings.suggestion_count);
  await expect(fitPills(page).filter({ hasText: /^28 × 21$/ })).toHaveCount(1);
  await expectNoAxeViolations(page);

  // Choosing one sets the field, which takes the focus; the value is then no suggestion.
  await fitPills(page).filter({ hasText: /^40 × 30$/ }).click();
  await expect(columnsField(page)).toHaveValue("40");
  await expect(columnsField(page)).toBeFocused();
  await expect(stated(page, "Rows")).toHaveText("30");
  await expect(gridStep(page).getByText(FILLS_EXACTLY, { exact: true })).toBeVisible();
  await expect(fitPills(page)).toHaveText(offered(from40));

  await fitPills(page).filter({ hasText: /^28 × 21$/ }).click();
  await expect(columnsField(page)).toHaveValue("28");
  // 2800 / 28 = 100 px; 2100 / 100 = 21 rows.
  await expect(stated(page, "Cell size")).toHaveText("100 px");
  await expectOverlay(page, map, { cell: 100, width: 2800, height: 2100 });
  await expect(fitPills(page).filter({ hasText: /^28 × 21$/ })).toHaveCount(0);
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// Scenarios 4, 5 and 6: a crop is offered, needs consent, and is confirmed
// ---------------------------------------------------------------------------------------

/**
 * 2000 × 1500 at 30 columns: cell = floor(2000 / 30) = 66; rows = floor(1500 / 66) = 22.
 * Crop right = 2000 - 30 × 66 = 20; crop bottom = 1500 - 22 × 66 = 48. Both are less than
 * a cell, so the grid is usable with a crop, and what is left is 1980 × 1452.
 */
const CROP_SENTENCE =
  "This grid does not fill the image. Confirming it removes 20 pixels from the right edge and 48 pixels from the bottom edge, leaving an image of 1,980 × 1,452 px. Your file is not changed.";

const CROPPED_GRID: ConfirmedGrid = {
  columns: 30,
  rows: 22,
  cell_size_px: 66,
  crop_right_px: 20,
  crop_bottom_px: 48,
  working_width_px: 1980,
  working_height_px: 1452,
  working_image_url: expect.stringMatching(/working-image$/) as unknown as string,
};

/** The offer of 30 columns on 2000 × 1500, as the step and the map show it. */
async function expectCropOffer(page: Page, map: GivenMap): Promise<void> {
  await expect(stated(page, "Cell size")).toHaveText("66 px");
  await expect(stated(page, "Rows")).toHaveText("22");
  await expect(gridStep(page).getByText(CROP_SENTENCE, { exact: true })).toBeVisible();
  await expect(consentBox(page)).not.toBeChecked();
  // The right strip runs down the whole image; the bottom one stops where it begins.
  await expectOverlay(page, map, {
    cell: 66,
    width: 1980,
    height: 1452,
    right: { x: 1980, y: 0, width: 20, height: 1500 },
    bottom: { x: 0, y: 1452, width: 1980, height: 48 },
  });
}

/** The crop of 30 columns on 2000 × 1500 is confirmed: the header and the map show it. */
async function expectCropConfirmed(page: Page, map: GivenMap): Promise<void> {
  await expect(stepHeader(page, "Grid")).toContainText("30 × 22 · 66 px · confirmed");
  await expect(mapHeader(page)).toContainText("1,980 × 1,452 px");
  await expect(mapHeader(page)).not.toContainText("2,000 × 1,500 px");
  await expect(mapHeader(page)).toContainText("30 × 22 cells · 66 px");
  await expectVisibleArea(page, map, 1980, 1452);
  // Nothing is left over on the working image.
  await expectOverlay(page, map, { cell: 66, width: 1980, height: 1452 });
  // The Grid step is done: the next one is open.
  await expect(stepHeader(page, "Model")).toHaveAttribute("aria-expanded", "true");
}

test("on 2000 × 1500, 30 columns offer the crop in the exact words; without consent nothing is confirmed; with it the map is shown at the cropped size and the file is unchanged", async ({
  page,
  images,
}) => {
  await openWorkspace(page);
  const sent = confirmations(page);
  const map = mapOf(images.map2000x1500);
  const fileBefore = sha256(readFileSync(images.map2000x1500.path));
  const mapId = await load(page, map);
  const address = await shownAddress(page, map.name);

  // The proposal: 2000 / 70 = 28.57, so 29 columns. Cell = floor(2000 / 29) = 68;
  // rows = floor(1500 / 68) = 22; crops 2000 - 1972 = 28 and 1500 - 1496 = 4: usable.
  await expect(columnsField(page)).toHaveValue("29");
  await expect(stated(page, "Cell size")).toHaveText("68 px");
  await expect(stated(page, "Rows")).toHaveText("22");

  // Scenario 4.
  await columnsField(page).fill("30");
  await expectCropOffer(page, map);
  await expect(mapHeader(page)).toContainText("30 × 22 cells · 66 px");
  await expectNoAxeViolations(page);

  // Scenario 5: without the consent the grid cannot be confirmed, by the screen or beside it.
  await expectCannotConfirm(page, NEEDS_CONSENT, sent);
  expect((await refusalOf(page, mapId, 30, false)).kind).toBe("crop_consent_required");
  await expectNotConfirmed(page, map, "2,000 × 1,500 px");

  // Scenario 6.
  await consentBox(page).check();
  await expect(confirmButton(page)).not.toHaveAttribute("aria-disabled", "true");
  const answer = await confirm(page);

  expect(sent.map((request) => request.postDataJSON() as unknown)).toEqual([{ columns: 30, crop_consent: true }]);
  expect(answer).toEqual(CROPPED_GRID);
  await expectCropConfirmed(page, map);
  await expectNoAxeViolations(page);

  // The image shown is still the user's own, whole: only less of it is in view (FR-028).
  const image = drawing(page, map.name).locator("image");
  expect(await shownAddress(page, map.name), "the same image is drawn").toBe(address);
  expect(await numbers(image, ["x", "y", "width", "height"])).toEqual([0, 0, 2000, 1500]);
  const held = await page.evaluate(async (source) => {
    const picture = new Image();
    picture.src = source;
    await picture.decode();
    return { width: picture.naturalWidth, height: picture.naturalHeight };
  }, address);
  expect(held).toEqual({ width: 2000, height: 1500 });
  // And the file on the disk is what it was.
  expect(sha256(readFileSync(images.map2000x1500.path)), "the file on the disk").toBe(fileBefore);
  expect(sha256(map.buffer)).toBe(fileBefore);

  // The Grid step, opened again, states the confirmed grid and the crop.
  await stepHeader(page, "Grid").click();
  const confirmed = gridStep(page).getByTestId("grid-confirmed");
  await expect(confirmed.getByText("Confirmed", { exact: true })).toBeVisible();
  await expect(confirmed).toContainText(
    "30 × 22 cells of 66 px. The image was cropped to 1,980 × 1,452 px; your file is not changed.",
  );
  await expect(confirmButton(page)).toHaveCount(0);
  await expectNoAxeViolations(page);
});

test("the crop of scenario 4 is typed, accepted and confirmed with the keyboard alone", async ({ page, images }) => {
  await openWorkspace(page);
  const sent = confirmations(page);
  const map = mapOf(images.map2000x1500);
  await load(page, map);

  await tabTo(page, columnsField(page));
  await page.keyboard.press("ControlOrMeta+a");
  await page.keyboard.type("30");
  await expectCropOffer(page, map);

  await tabTo(page, consentBox(page));
  await page.keyboard.press("Space");
  await expect(consentBox(page)).toBeChecked();

  await tabTo(page, confirmButton(page));
  const answer = await confirm(page, () => page.keyboard.press("Enter"));

  expect(sent.map((request) => request.postDataJSON() as unknown)).toEqual([{ columns: 30, crop_consent: true }]);
  expect(answer).toEqual(CROPPED_GRID);
  await expectCropConfirmed(page, map);
  // The button is gone with its step; focus is on something in the page, not lost.
  await expect(page.locator("body")).not.toBeFocused();
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// FR-027 and FR-033: a confirmed grid is changed, and confirmed again
// ---------------------------------------------------------------------------------------

test("changing a confirmed grid returns it to not confirmed, and the next grid is calculated from the original image, not from the crop", async ({
  page,
  images,
}) => {
  await openWorkspace(page);
  const sent = confirmations(page);
  const map = mapOf(images.map2000x1500);
  await load(page, map);

  await columnsField(page).fill("30");
  await consentBox(page).check();
  await confirm(page);
  await expectCropConfirmed(page, map);

  // Changed: not confirmed any more, and the whole image is back, with no question asked,
  // since nothing has been traced.
  await stepHeader(page, "Grid").click();
  await columnsField(page).fill("40");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByRole("alertdialog")).toHaveCount(0);
  await expect(columnsField(page)).toHaveValue("40");
  await expect(stepHeader(page, "Grid")).toContainText("· not confirmed");
  await expectNotConfirmed(page, map, "2,000 × 1,500 px");
  await expect(confirmButton(page)).toBeVisible();

  // From the original, 2000 × 1500: cell = 2000 / 40 = 50; rows = 1500 / 50 = 30; exact.
  // From the crop, 1980 × 1452, it would be cell = floor(1980 / 40) = 49 and
  // rows = floor(1452 / 49) = 29, with a crop of 20 and 31: that must not be shown.
  await expect(stated(page, "Cell size")).toHaveText("50 px");
  await expect(stated(page, "Rows")).toHaveText("30");
  await expect(gridStep(page).getByText(FILLS_EXACTLY, { exact: true })).toBeVisible();
  await expect(consentBox(page)).toHaveCount(0);
  await expectOverlay(page, map, { cell: 50, width: 2000, height: 1500 });
  await expectNoAxeViolations(page);

  const answer = await confirm(page);

  expect(sent.map((request) => request.postDataJSON() as unknown)).toEqual([
    { columns: 30, crop_consent: true },
    { columns: 40, crop_consent: false },
  ]);
  expect(answer).toEqual({
    columns: 40,
    rows: 30,
    cell_size_px: 50,
    crop_right_px: 0,
    crop_bottom_px: 0,
    working_width_px: 2000,
    working_height_px: 1500,
    working_image_url: null,
  });
  await expect(stepHeader(page, "Grid")).toContainText("40 × 30 · 50 px · confirmed");
  await expect(mapHeader(page)).toContainText("2,000 × 1,500 px");
  await expect(mapHeader(page)).toContainText("40 × 30 cells · 50 px");
  await expectVisibleArea(page, map, 2000, 1500);
  await expectOverlay(page, map, { cell: 50, width: 2000, height: 1500 });
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// Scenario 7: a value refused for its crop
// ---------------------------------------------------------------------------------------

test("on 1000 × 800, 60 columns are refused with the reason and cannot be confirmed; the nearest usable number is one click away", async ({
  page,
  images,
}) => {
  const settings = await openWorkspace(page);
  // The numbers below hold while 60 columns are within the range.
  expect(settings.max_columns, "60 columns must be within the configured range").toBeGreaterThanOrEqual(60);
  const sent = confirmations(page);
  const map = mapOf(images.map1000x800);
  const mapId = await load(page, map);

  // The proposal: 1000 / 70 = 14.29, so 14 columns. Cell = floor(1000 / 14) = 71;
  // rows = floor(800 / 71) = 11; crops 1000 - 994 = 6 and 800 - 781 = 19: usable.
  await expect(columnsField(page)).toHaveValue("14");
  await expect(stated(page, "Cell size")).toHaveText("71 px");
  await expect(stated(page, "Rows")).toHaveText("11");

  // 60 columns: cell = floor(1000 / 60) = 16; crop right = 1000 - 60 × 16 = 40, more than
  // a cell: refused. The nearest usable: 59 gives cell 16 and a crop of 56, refused; 61
  // gives cell 16 and a crop of 24, refused; 58 gives cell 17, crop right 1000 - 986 = 14,
  // rows = floor(800 / 17) = 47, crop bottom 800 - 799 = 1: usable, two away. (62 is as
  // near; of two equally near the smaller is offered.)
  await columnsField(page).fill("60");
  const refusal = gridStep(page).getByRole("status").filter({ hasText: REFUSED_TITLE });
  await expect(refusal).toContainText(
    "This number of columns would cut a whole cell or more off an edge of the image. The nearest that fits is 58 columns.",
  );
  const suggestion = refusal.getByRole("button", { name: "Use 58", exact: true });
  await expect(suggestion).toBeVisible();
  // Nothing is stated or drawn for a refused value.
  await expect(stated(page, "Rows")).toHaveCount(0);
  await expect(stated(page, "Cell size")).toHaveCount(0);
  await expect(overlay(page, map)).toHaveCount(0);
  await expect(mapHeader(page)).not.toContainText("cells");
  await expect(stepHeader(page, "Grid")).toContainText("Not confirmed");
  await expectCannotConfirm(page, NEEDS_USABLE_COLUMNS, sent);
  await expectNoAxeViolations(page);

  // The backend refuses it too, whatever is consented to, and names the same number.
  const problem = await refusalOf(page, mapId, 60, true);
  expect(problem.kind).toBe("crop_too_large");
  expect(problem.nearest_columns).toBe(58);
  await expectNotConfirmed(page, map, "1,000 × 800 px");

  // One click: the field holds 58, and 58 is usable.
  await suggestion.click();
  await expect(columnsField(page)).toHaveValue("58");
  await expect(refusal).toHaveCount(0);
  await expect(stated(page, "Cell size")).toHaveText("17 px");
  await expect(stated(page, "Rows")).toHaveText("47");
  await expect(gridStep(page)).toContainText(
    "Confirming it removes 14 pixels from the right edge and 1 pixel from the bottom edge, leaving an image of 986 × 799 px.",
  );
  await expectOverlay(page, map, {
    cell: 17,
    width: 986,
    height: 799,
    right: { x: 986, y: 0, width: 14, height: 800 },
    bottom: { x: 0, y: 799, width: 986, height: 1 },
  });
  await expectNoAxeViolations(page);

  await consentBox(page).check();
  const answer = await confirm(page);
  expect(answer).toMatchObject({ columns: 58, rows: 47, cell_size_px: 17, working_width_px: 986, working_height_px: 799 });
  await expect(mapHeader(page)).toContainText("986 × 799 px");
  await expect(mapHeader(page)).toContainText("58 × 47 cells · 17 px");
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// Scenario 8: the user's value comes before the proposal
// ---------------------------------------------------------------------------------------

test("a value typed before the proposal arrives is kept when it does, and is the grid confirmed", async ({
  page,
  images,
}) => {
  await openWorkspace(page);
  const sent = confirmations(page);
  const map = mapOf(images.map2800x2100);

  // The proposal is held back until the user has typed.
  let release: () => void = () => {};
  const typed = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/grid-proposal", async (route) => {
    await typed;
    await route.continue();
  });

  await choose(page, chooseButton(page), map);
  await expect(drawing(page, map.name)).toBeVisible();
  // Awaited, and the field is usable meanwhile (FR-065).
  await expect(gridStep(page).getByRole("progressbar", { name: "Looking for a grid in the image" })).toBeVisible();
  await expect(columnsField(page)).toHaveValue("");
  await expectNoAxeViolations(page);
  await columnsField(page).fill("35");

  const proposed = page.waitForResponse((response) => response.url().endsWith("/grid-proposal"));
  release();
  // It proposes 40 columns (2800 / 70), and is shown as what it is; the field keeps 35.
  expect(await (await proposed).json()).toEqual({ available: true, source: "detected", columns: 40 });
  await expect(gridStep(page).getByText("Detected", { exact: true })).toBeVisible();
  await expect(columnsField(page)).toHaveValue("35");
  await expectNoAxeViolations(page);

  // 35 columns: cell 80, 26 rows, 20 pixels off the bottom (worked in the test above).
  await expect(stated(page, "Rows")).toHaveText("26");
  await consentBox(page).check();
  const answer = await confirm(page);

  expect(sent.map((request) => request.postDataJSON() as unknown)).toEqual([{ columns: 35, crop_consent: true }]);
  expect(answer).toMatchObject({ columns: 35, rows: 26, cell_size_px: 80, crop_right_px: 0, crop_bottom_px: 20 });
  await expect(stepHeader(page, "Grid")).toContainText("35 × 26 · 80 px · confirmed");
  await expect(mapHeader(page)).toContainText("2,800 × 2,080 px");
  await expect(mapHeader(page)).toContainText("35 × 26 cells · 80 px");
  await expectVisibleArea(page, map, 2800, 2080);

  // Afterwards too: the proposal is still stated, and the field still holds 35.
  await stepHeader(page, "Grid").click();
  await expect(gridStep(page).getByText("Detected", { exact: true })).toBeVisible();
  await expect(columnsField(page)).toHaveValue("35");
  await expect(gridStep(page).getByTestId("grid-confirmed")).toContainText("35 × 26 cells of 80 px.");
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// Scenario 9: no trace before the grid is confirmed
// ---------------------------------------------------------------------------------------

test("while the grid is not confirmed, Start trace in the Model step is unavailable and says why", async ({
  page,
  images,
}) => {
  await openWorkspace(page);
  const map = mapOf(images.map2800x2100);
  await load(page, map);

  await stepHeader(page, "Model").click();
  const start = panel(page).getByRole("region", { name: "Model", exact: true }).getByRole("button", { name: "Start trace" });
  await expect(start).toHaveAttribute("aria-disabled", "true");
  await expect(start).toHaveAccessibleDescription("Confirm the grid before starting a trace.");
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// Scenario 11: values outside the permitted range
// ---------------------------------------------------------------------------------------

test("a value below 1, above the configured maximum or not a whole number is refused with the permitted range; an empty field is no error", async ({
  page,
  images,
}) => {
  const settings = await openWorkspace(page);
  const max = settings.max_columns;
  const sent = confirmations(page);
  const map = mapOf(images.map1000x800);
  await load(page, map);

  // The range in the words of the settings. (Written plainly: no maximum is so large that
  // it is grouped by thousands.)
  expect(max).toBeLessThan(1000);
  const range = `Enter a whole number of columns from 1 to ${max}.`;
  const refusal = gridStep(page).getByRole("status").filter({ hasText: REFUSED_TITLE });

  for (const text of ["0", String(max + 1), "2.5", "-3", "1e1", "ten"]) {
    await columnsField(page).fill(text);
    await expect(columnsField(page), "the field shows what was typed").toHaveValue(text);
    await expect(refusal, `"${text}"`).toContainText(range);
    // Out of range has no nearest value to offer.
    await expect(refusal.getByRole("button")).toHaveCount(0);
    await expect(stated(page, "Rows")).toHaveCount(0);
    await expect(overlay(page, map)).toHaveCount(0);
    await expect(mapHeader(page)).not.toContainText("cells");
    await expectCannotConfirm(page, NEEDS_USABLE_COLUMNS, sent);
  }
  await expectNoAxeViolations(page);

  // The ends of the range are inside it. 1 column on 1000 × 800: cell = 1000, taller than
  // the image, so rows = floor(800 / 1000) = 0: refused, but not for the range.
  await columnsField(page).fill("1");
  await expect(refusal).toContainText(
    "With this many columns a cell is taller than the image, so no complete row fits. Enter more columns.",
  );
  await expect(refusal).not.toContainText(range);
  await expectNoAxeViolations(page);
  await columnsField(page).fill(String(max));
  await expect(columnsField(page)).toHaveValue(String(max));
  await expect(gridStep(page).getByText(range, { exact: true })).toHaveCount(0);
  await expectNoAxeViolations(page);

  // Empty: no value and no error.
  await columnsField(page).fill("");
  await expect(refusal).toHaveCount(0);
  await expect(columnsField(page)).not.toHaveAttribute("aria-invalid", "true");
  await expect(stated(page, "Rows")).toHaveCount(0);
  await expect(overlay(page, map)).toHaveCount(0);
  await expect(stepHeader(page, "Grid")).toContainText("Not confirmed");
  await expectCannotConfirm(page, NEEDS_COLUMNS, sent);
  await expectNotConfirmed(page, map, "1,000 × 800 px");
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// The overlay: its switch, and its cost
// ---------------------------------------------------------------------------------------

test("the Grid switch of the map header hides and shows the overlay, which is one pattern however many cells it draws", async ({
  page,
  images,
}) => {
  const settings = await openWorkspace(page);
  const map = mapOf(images.map2800x2100);
  await load(page, map);
  await expectOverlay(page, map, { cell: 70, width: 2800, height: 2100 });

  // Hidden: nothing is drawn, and the header still states the grid.
  // The switch is in the map column and the field in the panel: where the panel is a
  // drawer over the map, the user closes it for the one and opens it for the other.
  await showMapColumn(page);
  await expect(gridSwitch(page)).toBeChecked();
  await gridSwitch(page).click();
  await expect(gridSwitch(page)).not.toBeChecked();
  await expect(overlay(page, map)).toHaveCount(0);
  await expect(mapHeader(page)).toContainText("40 × 30 cells · 70 px");
  await expectNoAxeViolations(page);
  // It stays hidden while the value changes. 28 columns: 100 px cells, 21 rows.
  await showPanel(page);
  await columnsField(page).fill("28");
  await expect(mapHeader(page)).toContainText("28 × 21 cells · 100 px");
  await expect(overlay(page, map)).toHaveCount(0);

  await showMapColumn(page);
  await gridSwitch(page).click();
  await expect(gridSwitch(page)).toBeChecked();
  await expectOverlay(page, map, { cell: 100, width: 2800, height: 2100 });
  await expectNoAxeViolations(page);
  await showPanel(page);

  // One pattern on one rectangle: 4 × 3 = 12 cells and 56 × 42 = 2,352 cells are drawn
  // with the same number of elements.
  expect(settings.max_columns, "56 columns must be within the configured range").toBeGreaterThanOrEqual(56);
  const elements = () => overlay(page, map).locator("*").count();
  await columnsField(page).fill("4");
  await expectOverlay(page, map, { cell: 700, width: 2800, height: 2100 });
  const few = await elements();
  await columnsField(page).fill("56");
  await expectOverlay(page, map, { cell: 50, width: 2800, height: 2100 });
  expect(await elements(), "elements drawn for 2,352 cells and for 12").toBe(few);
  expect(few).toBeLessThanOrEqual(4);

  // With a crop on both edges too. 6 columns: cell = floor(2800 / 6) = 466, rows =
  // floor(2100 / 466) = 4, crops 2800 - 2796 = 4 and 2100 - 1864 = 236: 24 cells.
  // 59 columns: cell = floor(2800 / 59) = 47, rows = floor(2100 / 47) = 44, crops
  // 2800 - 2773 = 27 and 2100 - 2068 = 32: 2,596 cells.
  await columnsField(page).fill("6");
  await expectOverlay(page, map, {
    cell: 466,
    width: 2796,
    height: 1864,
    right: { x: 2796, y: 0, width: 4, height: 2100 },
    bottom: { x: 0, y: 1864, width: 2796, height: 236 },
  });
  const fewCropped = await elements();
  await columnsField(page).fill("59");
  await expectOverlay(page, map, {
    cell: 47,
    width: 2773,
    height: 2068,
    right: { x: 2773, y: 0, width: 27, height: 2100 },
    bottom: { x: 0, y: 2068, width: 2773, height: 32 },
  });
  expect(await elements(), "elements drawn for 2,596 cells and for 24").toBe(fewCropped);
  expect(fewCropped).toBeLessThanOrEqual(10);
  await expectNoAxeViolations(page);
});

/** The longest the overlay may take to follow a changed value (SC-006), in milliseconds. */
const OVERLAY_BUDGET_MS = 200;

test("on an image of the largest size accepted, the overlay follows a changed number of columns within 200 ms (SC-006)", async ({
  page,
  images,
}, testInfo) => {
  test.setTimeout(120_000);
  const settings = await openWorkspace(page);
  const side = settings.max_image_dimension_px;
  const image = images.atLimit(side);
  expect([image.width, image.height]).toEqual([side, side]);
  const map = mapOf(image);
  await load(page, map);

  // The image is decoded before anything is timed: the time is the overlay's.
  await page.evaluate(async (source) => {
    const picture = new Image();
    picture.src = source;
    await picture.decode();
  }, await shownAddress(page, map.name));

  // On a square image of side S, C columns leave S mod C pixels over, fewer than C, and
  // the cell, floor(S / C), is at least C whenever C × C is at most S: so every number of
  // columns up to the square root of S is usable, and its cell is floor(S / C), step 2 of
  // the rule. Five changes, each to a cell of another size than the one before.
  const most = Math.min(settings.max_columns, Math.floor(Math.sqrt(side)));
  expect(most, "columns to choose from").toBeGreaterThanOrEqual(10);
  const cellOf = (columns: number) => Math.floor(side / columns);
  const changes = [2, 3, 1, 4, 5].map((part) => {
    const columns = part === 1 ? most - 1 : Math.floor(most / part);
    return { columns, cell: cellOf(columns) };
  });
  // The start: the most columns, drawn before the first change is timed.
  await columnsField(page).fill(String(most));
  await expectOverlay(page, map, { cell: cellOf(most), width: most * cellOf(most), height: most * cellOf(most), ...squareStrips(side, most) });

  const times = await columnsField(page).evaluate(async (input, steps) => {
    const field = input as HTMLInputElement;
    const setValue = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
    if (setValue === undefined) throw new Error("no value setter");
    const frame = () => new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
    const cellDrawn = () =>
      document.querySelector('svg[role="img"] g[aria-hidden="true"] pattern')?.getAttribute("width") ?? null;

    const measured: number[] = [];
    for (const { columns, cell } of steps) {
      // From rest: whatever the last change left to do is done.
      await frame();
      await frame();
      if (cellDrawn() === String(cell)) throw new Error(`The overlay already shows ${cell} px cells.`);

      const start = performance.now();
      // The change, as typing makes it: the field's value, then the input event.
      setValue.call(field, String(columns));
      field.dispatchEvent(new Event("input", { bubbles: true }));
      while (cellDrawn() !== String(cell)) {
        if (performance.now() - start > 5000) throw new Error(`The overlay never showed ${cell} px cells.`);
        await frame();
      }
      // The pattern holds the new size. The next frame draws it; the one after begins
      // only once that one has been painted.
      await frame();
      await frame();
      measured.push(performance.now() - start);
    }
    return measured;
  }, changes);

  expect(times).toHaveLength(5);
  const median = [...times].sort((a, b) => a - b)[2] ?? Number.NaN;
  const report = `median ${median.toFixed(1)} ms of ${times.map((time) => time.toFixed(1)).join(", ")} ms, on ${side} × ${side} px`;
  testInfo.annotations.push({ type: "SC-006", description: report });
  console.log(`SC-006 [${testInfo.project.name}]: ${report}`);
  expect(median, "the median time from the change to the painted overlay, in ms").toBeLessThan(OVERLAY_BUDGET_MS);

  // What is on the screen at the end is the last value's grid.
  const last = changes[changes.length - 1];
  if (last === undefined) throw new Error("no change");
  await expect(columnsField(page)).toHaveValue(String(last.columns));
  await expect(stated(page, "Cell size")).toContainText(" px");
  await expect(overlay(page, map).locator("pattern").first()).toHaveAttribute("width", String(last.cell));
  await expectNoAxeViolations(page);
});

/** The strips of a square image of the side given at this many columns, as the rule gives them. */
function squareStrips(side: number, columns: number): Pick<DrawnGrid, "right" | "bottom"> {
  const cell = Math.floor(side / columns);
  const over = side - columns * cell;
  if (over === 0) return {};
  return {
    right: { x: columns * cell, y: 0, width: over, height: side },
    bottom: { x: 0, y: columns * cell, width: columns * cell, height: over },
  };
}
