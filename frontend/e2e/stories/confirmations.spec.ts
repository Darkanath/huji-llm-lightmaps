// The three confirmations, through nginx (T104): the scenarios the first three stories left
// for here. Replacing the map (User Story 1, scenario 6), changing a confirmed grid (User
// Story 2, scenario 10) and starting again (User Story 3, scenario 8) each ask first when,
// and only when, there is a result that has not been downloaded (FR-052): on "yes" what the
// question named is cleared, on "no" nothing at all has changed, and after a download
// nothing is asked.
//
// A result is a result however its trace ended: over what a cancelled trace placed, each of
// the three still asks (the failed and capped endings are in us5-recover.spec.ts, under
// their own scenarios). The cases with nothing to lose, where nothing may be asked, are in
// the stories themselves: a map with no trace (us1, us2) and a trace that placed nothing
// (us5).
//
// The grid is the 10 columns every story confirms on the 1000 × 800 image: 100 px cells in
// 8 rows. It is changed to 20 columns, which fills the image too: 50 px cells in 16 rows.
import { readFileSync } from "node:fs";

import type { Page, Request } from "@playwright/test";

import { expect, test } from "../fixtures/images";
import { expectNoAxeViolations } from "../support/axe";
import {
  choose,
  chooseButton,
  drawing,
  drop,
  mapHeader,
  mapOf,
  openWorkspace,
  panel,
  showPanel,
  stepHeader,
  type GivenMap,
} from "../support/workspace";

const COLUMNS = "10";
const CONFIRMED = "10 × 8 · 100 px · confirmed";
const OTHER_COLUMNS = "20";

/** What every question says is at stake (FR-052). */
const NOT_DOWNLOADED = "The traced result has not been downloaded.";

const STEPS = ["Map image", "Grid", "Model", "Export"] as const;

// ---------------------------------------------------------------------------------------
// The parts of the screen
// ---------------------------------------------------------------------------------------

const gridStep = (page: Page) => panel(page).getByRole("region", { name: "Grid" });
const modelStep = (page: Page) => panel(page).getByRole("region", { name: "Model", exact: true });
const exportStep = (page: Page) => panel(page).getByRole("region", { name: "Export" });
const columnsField = (page: Page) => gridStep(page).getByRole("textbox", { name: "Columns" });
const replaceButton = (page: Page) => panel(page).getByRole("button", { name: "Replace image" });
const startButton = (page: Page) => modelStep(page).getByRole("button", { name: "Start trace" });
const cancelButton = (page: Page) => modelStep(page).getByRole("button", { name: "Cancel trace" });
const downloadButton = (page: Page) => exportStep(page).getByRole("button", { name: "Download Universal VTT file" });
const statusArea = (page: Page) => page.getByRole("region", { name: "Trace status" });
const liveStatus = (page: Page) => statusArea(page).getByRole("status");
const progress = (page: Page) => statusArea(page).getByRole("progressbar", { name: "Trace progress" });
const feed = (page: Page) => page.getByRole("region", { name: "Model thinking" });
const feedLines = (page: Page) => feed(page).getByRole("listitem");
const dialog = (page: Page) => page.getByRole("dialog");
const geometry = (page: Page, map: GivenMap) => drawing(page, map.name).locator('[data-layer="geometry"] [data-shape]');

// ---------------------------------------------------------------------------------------
// What the page asks of the backend
// ---------------------------------------------------------------------------------------

/** Every request from now on that would change something at the backend, as "METHOD path". */
function changes(page: Page): readonly string[] {
  const seen: string[] = [];
  page.on("request", (request: Request) => {
    if (request.method() !== "GET") seen.push(`${request.method()} ${new URL(request.url()).pathname}`);
  });
  return seen;
}

// ---------------------------------------------------------------------------------------
// Getting to a result
// ---------------------------------------------------------------------------------------

/** Opens the workspace, loads the map, confirms the grid and chooses a model. */
async function prepare(page: Page, map: GivenMap): Promise<void> {
  const settings = await openWorkspace(page);
  await choose(page, chooseButton(page), map);
  await expect(drawing(page, map.name)).toBeVisible();
  await expect(gridStep(page).getByText("Looking for a grid in the image")).toHaveCount(0);
  await columnsField(page).fill(COLUMNS);
  await gridStep(page).getByRole("button", { name: "Confirm grid" }).click();
  await expect(stepHeader(page, "Model")).toHaveAttribute("aria-expanded", "true");

  const model = settings.providers.find((provider) => provider.key_present)?.models[0];
  if (model === undefined) throw new Error("The settings offer no model of a provider with a key.");
  await modelStep(page).getByRole("radiogroup").getByRole("radio", { name: model.name }).check();
}

/** The same, then a trace run to its end: a result that is not downloaded, the Export step open. */
async function trace(page: Page, map: GivenMap): Promise<void> {
  await prepare(page, map);
  await startButton(page).click();
  await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true", { timeout: 15_000 });
  await expect(liveStatus(page)).toContainText("Trace complete");
  await expect(progress(page)).toHaveCount(0);
  expect(await geometry(page, map).count()).toBeGreaterThan(0);
}

/** The same, cancelled partway: an incomplete result that is not downloaded, the Model step open. */
async function traceCancelledPartway(page: Page, map: GivenMap): Promise<void> {
  await prepare(page, map);
  await startButton(page).click();
  await expect.poll(() => geometry(page, map).count()).toBeGreaterThanOrEqual(2);
  // Start trace closed the drawer, where the panel is one: Cancel trace is reached by opening it.
  await showPanel(page);
  await cancelButton(page).click();
  await expect(liveStatus(page)).toContainText("Trace cancelled");
  await expect(startButton(page)).toBeVisible();
}

/** Downloads the result and waits until the screen counts it as downloaded. */
async function download(page: Page): Promise<void> {
  if ((await stepHeader(page, "Export").getAttribute("aria-expanded")) !== "true") {
    await stepHeader(page, "Export").click();
  }
  const saving = page.waitForEvent("download");
  await downloadButton(page).click();
  // Read to its end, so that the file is saved before the test goes on.
  readFileSync(await (await saving).path());
  await expect(stepHeader(page, "Export")).toContainText("Downloaded");
}

async function open(page: Page, step: (typeof STEPS)[number]): Promise<void> {
  if ((await stepHeader(page, step).getAttribute("aria-expanded")) !== "true") await stepHeader(page, step).click();
  await expect(stepHeader(page, step)).toHaveAttribute("aria-expanded", "true");
}

// ---------------------------------------------------------------------------------------
// What is on the screen
// ---------------------------------------------------------------------------------------

/**
 * Everything a refusal must leave as it was: the map and its header, the four steps with
 * their summaries and which of them is open, the columns field's text when it is in view,
 * every item drawn, every line of the feed, and what the status area says.
 */
async function everything(page: Page, map: GivenMap): Promise<unknown> {
  const steps = [];
  for (const step of STEPS) {
    const header = stepHeader(page, step);
    steps.push([await header.textContent(), await header.getAttribute("aria-expanded")]);
  }
  return {
    header: await mapHeader(page).textContent(),
    steps,
    columns: (await columnsField(page).count()) === 1 ? await columnsField(page).inputValue() : "(the Grid step is closed)",
    drawn: await geometry(page, map).evaluateAll((items) => items.map((item) => item.outerHTML)),
    feed: await feedLines(page).allTextContents(),
    status: await liveStatus(page).textContent(),
  };
}

/** The question is on the screen, in its own words, and passes the axe check. */
async function expectAsked(page: Page, title: string, confirmLabel: string, cancelLabel: string): Promise<void> {
  await expect(dialog(page)).toBeVisible();
  await expect(dialog(page)).toHaveAccessibleName(title);
  await expect(dialog(page)).toContainText(NOT_DOWNLOADED);
  await expect(dialog(page).getByRole("button")).toHaveText([cancelLabel, confirmLabel]);
  await expectNoAxeViolations(page);
}

/** Nothing of a trace is left: no geometry, no feed, and the status area as before any trace. */
async function expectNoTrace(page: Page, map: GivenMap): Promise<void> {
  await expect(geometry(page, map)).toHaveCount(0);
  await expect(feed(page)).toHaveCount(0);
  await expect(statusArea(page)).toContainText("No trace yet");
  await expect(stepHeader(page, "Export")).toContainText("Nothing to export");
}

/** The second map is the one on the screen, with no grid and nothing traced; the Grid step is open. */
async function expectReplacedBy(page: Page, first: GivenMap, second: GivenMap): Promise<void> {
  await expect(drawing(page, second.name)).toBeVisible();
  await expect(drawing(page, first.name)).toHaveCount(0);
  await expect(mapHeader(page)).toContainText(second.name);
  await expect(mapHeader(page)).not.toContainText(first.name);
  await expect(stepHeader(page, "Map image")).toContainText(second.name);
  await expect(stepHeader(page, "Grid")).toHaveAttribute("aria-expanded", "true");
  await expect(stepHeader(page, "Grid")).not.toContainText("· confirmed");
  await expectNoTrace(page, second);
}

/** The confirmed grid is no longer confirmed, the field holds the new text, and the trace is gone. */
async function expectGridChanged(page: Page, map: GivenMap): Promise<void> {
  await expect(columnsField(page)).toHaveValue(OTHER_COLUMNS);
  await expect(stepHeader(page, "Grid")).not.toContainText("· confirmed");
  await expect(stepHeader(page, "Grid")).toContainText("· not confirmed");
  await expect(gridStep(page).getByRole("button", { name: "Confirm grid" })).toBeVisible();
  await expect(drawing(page, map.name)).toBeVisible();
  await expectNoTrace(page, map);
}

// ---------------------------------------------------------------------------------------
// User Story 1, scenario 6: replacing the map
// ---------------------------------------------------------------------------------------

const REPLACE = ["Replace the map?", "Replace the map", "Keep this map"] as const;

test("Replace image over a result that is not downloaded asks first: keeping changes nothing and sends nothing; replacing loads the new map and clears the grid, the geometry and the feed", async ({
  page,
  images,
}) => {
  const first = mapOf(images.map1000x800);
  const second = mapOf(images.map2000x1500);
  await trace(page, first);
  await open(page, "Map image");
  await expectNoAxeViolations(page);
  const was = await everything(page, first);
  const sent = changes(page);

  await choose(page, replaceButton(page), second);
  await expectAsked(page, ...REPLACE);
  // The question names the file that would be loaded.
  await expect(dialog(page)).toContainText(second.name);
  // Asked before anything is replaced: the result is still there behind the question.
  expect(await everything(page, first)).toEqual(was);

  await dialog(page).getByRole("button", { name: "Keep this map" }).click();
  await expect(dialog(page)).toHaveCount(0);
  expect(await everything(page, first)).toEqual(was);
  expect(sent, "requests after the refusal").toEqual([]);
  // Focus is back on the control that raised the question.
  await expect(replaceButton(page)).toBeFocused();

  await choose(page, replaceButton(page), second);
  await expectAsked(page, ...REPLACE);
  await dialog(page).getByRole("button", { name: "Replace the map" }).click();
  await expect(dialog(page)).toHaveCount(0);
  await expectReplacedBy(page, first, second);
  expect(sent[0], "the first request after the confirmation").toBe("POST /api/v1/maps");
  await expectNoAxeViolations(page);

  // Nothing is left to lose: the next replacement asks nothing.
  await open(page, "Map image");
  await choose(page, replaceButton(page), first);
  await expect(drawing(page, first.name)).toBeVisible();
  await expect(dialog(page)).toHaveCount(0);
  await expectNoAxeViolations(page);
});

test("an image dropped on the map over a result that is not downloaded asks the same question: Escape keeps everything; replacing clears", async ({
  page,
  images,
}) => {
  const first = mapOf(images.map1000x800);
  const second = mapOf(images.map2800x2100);
  await trace(page, first);
  await expectNoAxeViolations(page);
  const was = await everything(page, first);
  const sent = changes(page);

  await drop(page, drawing(page, first.name), [second]);
  await expectAsked(page, ...REPLACE);
  await expect(dialog(page)).toContainText(second.name);

  // Dismissed with the keyboard: that is a "no".
  await page.keyboard.press("Escape");
  await expect(dialog(page)).toHaveCount(0);
  expect(await everything(page, first)).toEqual(was);
  expect(sent, "requests after the dismissal").toEqual([]);

  await drop(page, drawing(page, first.name), [second]);
  await expectAsked(page, ...REPLACE);
  await dialog(page).getByRole("button", { name: "Replace the map" }).click();
  await expectReplacedBy(page, first, second);
  await expectNoAxeViolations(page);
});

test("after the download the map is replaced with no question, by the picker and by a drop", async ({
  page,
  images,
}) => {
  const first = mapOf(images.map1000x800);
  const second = mapOf(images.map2000x1500);
  await trace(page, first);
  await download(page);
  await expectNoAxeViolations(page);

  await open(page, "Map image");
  await choose(page, replaceButton(page), second);
  await expectReplacedBy(page, first, second);
  await expect(dialog(page)).toHaveCount(0);
  await expectNoAxeViolations(page);

  // The same by a drop, on a second downloaded result: the workspace is opened again.
  await trace(page, first);
  await download(page);
  await drop(page, drawing(page, first.name), [second]);
  await expectReplacedBy(page, first, second);
  await expect(dialog(page)).toHaveCount(0);
});

// ---------------------------------------------------------------------------------------
// User Story 2, scenario 10: changing a confirmed grid
// ---------------------------------------------------------------------------------------

const CHANGE = ["Change the grid?", "Change the grid", "Keep this grid"] as const;

test("changing a confirmed grid over a result that is not downloaded asks first: keeping leaves the grid confirmed and the field as it was; changing returns the grid to not confirmed and clears the geometry and the feed", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  await trace(page, map);
  await open(page, "Grid");
  await expect(columnsField(page)).toHaveValue(COLUMNS);
  await expect(stepHeader(page, "Grid")).toContainText(CONFIRMED);
  await expectNoAxeViolations(page);
  const was = await everything(page, map);
  const sent = changes(page);

  await columnsField(page).fill(OTHER_COLUMNS);
  await expectAsked(page, ...CHANGE);
  // Asked before anything changes: the field still holds the confirmed number.
  expect(await everything(page, map)).toEqual(was);

  await dialog(page).getByRole("button", { name: "Keep this grid" }).click();
  await expect(dialog(page)).toHaveCount(0);
  await expect(columnsField(page)).toHaveValue(COLUMNS);
  expect(await everything(page, map)).toEqual(was);
  await expect(columnsField(page)).toBeFocused();

  await columnsField(page).fill(OTHER_COLUMNS);
  await expectAsked(page, ...CHANGE);
  await dialog(page).getByRole("button", { name: "Change the grid" }).click();
  await expect(dialog(page)).toHaveCount(0);
  await expectGridChanged(page, map);
  await expectNoAxeViolations(page);
  // Changing a grid is the screen's own business until it is confirmed again.
  expect(sent, "requests for the question and its two answers").toEqual([]);

  // Nothing is left to lose: the field is typed in freely.
  await columnsField(page).fill(COLUMNS);
  await expect(dialog(page)).toHaveCount(0);
  await expect(columnsField(page)).toHaveValue(COLUMNS);
  await expectNoAxeViolations(page);
});

test("after the download a confirmed grid is changed with no question, and the geometry and the feed are cleared", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  await trace(page, map);
  await download(page);

  await open(page, "Grid");
  await columnsField(page).fill(OTHER_COLUMNS);
  await expectGridChanged(page, map);
  await expect(dialog(page)).toHaveCount(0);
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// User Story 3, scenario 8: starting again
// ---------------------------------------------------------------------------------------

const START = ["Start a new trace?", "Start a new trace", "Keep this result"] as const;

test("Start trace over a result that is not downloaded asks first: keeping starts nothing; starting replaces the geometry and the feed with the new trace's", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  await trace(page, map);
  await open(page, "Model");
  await expectNoAxeViolations(page);
  const was = await everything(page, map);
  const items = await geometry(page, map).count();
  const lines = await feedLines(page).count();
  const sent = changes(page);

  await startButton(page).click();
  await expectAsked(page, ...START);
  expect(await everything(page, map)).toEqual(was);

  await dialog(page).getByRole("button", { name: "Keep this result" }).click();
  await expect(dialog(page)).toHaveCount(0);
  expect(await everything(page, map)).toEqual(was);
  expect(sent, "requests after the refusal").toEqual([]);
  await expect(startButton(page)).toBeFocused();

  await startButton(page).click();
  await expectAsked(page, ...START);
  await dialog(page).getByRole("button", { name: "Start a new trace" }).click();
  await expect(dialog(page)).toHaveCount(0);

  // The new trace runs, on a map cleared for it: what is drawn is its own, from the start.
  await expect(cancelButton(page)).toBeVisible();
  expect(await geometry(page, map).count(), "items drawn as the new trace starts").toBeLessThan(items);
  expect(await feedLines(page).count(), "feed lines as the new trace starts").toBeLessThan(lines);
  expect(sent[0], "the first request after the confirmation").toBe("POST /api/v1/traces");

  // It ends as the one before, and holds one trace's items and lines, not two.
  await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true", { timeout: 15_000 });
  await expect(liveStatus(page)).toContainText("Trace complete");
  await expect(geometry(page, map)).toHaveCount(items);
  await expect(feedLines(page)).toHaveCount(lines);
  await expectNoAxeViolations(page);
});

test("after the download Start trace starts the next trace with no question", async ({ page, images }) => {
  const map = mapOf(images.map1000x800);
  await trace(page, map);
  await download(page);

  await open(page, "Model");
  await startButton(page).click();
  await expect(cancelButton(page)).toBeVisible();
  await expect(dialog(page)).toHaveCount(0);
  await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true", { timeout: 15_000 });
  // The new result is not downloaded: over it the question is asked again.
  await open(page, "Model");
  await startButton(page).click();
  await expectAsked(page, ...START);
});

// ---------------------------------------------------------------------------------------
// An incomplete result is a result
// ---------------------------------------------------------------------------------------

test("over what a cancelled trace placed, each of the three asks first, and the retry starts only on the answer", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  const other = mapOf(images.map2000x1500);
  await traceCancelledPartway(page, map);
  await expectNoAxeViolations(page);
  const was = await everything(page, map);
  const sent = changes(page);

  // The retry (FR-050), over a stopped and incomplete result: asked first.
  await startButton(page).click();
  await expectAsked(page, ...START);
  await dialog(page).getByRole("button", { name: "Keep this result" }).click();
  expect(await everything(page, map)).toEqual(was);

  await open(page, "Grid");
  await columnsField(page).fill(OTHER_COLUMNS);
  await expectAsked(page, ...CHANGE);
  await dialog(page).getByRole("button", { name: "Keep this grid" }).click();
  await expect(columnsField(page)).toHaveValue(COLUMNS);

  await open(page, "Map image");
  await choose(page, replaceButton(page), other);
  await expectAsked(page, ...REPLACE);
  await dialog(page).getByRole("button", { name: "Keep this map" }).click();
  await expect(drawing(page, map.name)).toBeVisible();
  expect(sent, "requests after three refusals").toEqual([]);

  // Back where it was, the retry is one action and its confirmation (SC-009).
  await open(page, "Model");
  expect(await everything(page, map)).toEqual(was);
  await startButton(page).click();
  await dialog(page).getByRole("button", { name: "Start a new trace" }).click();
  await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true", { timeout: 15_000 });
  await expect(liveStatus(page)).toContainText("Trace complete");
  await expectNoAxeViolations(page);
});
