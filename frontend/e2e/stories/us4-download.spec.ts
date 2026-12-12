// User Story 4, through nginx (T092): acceptance scenarios 1 to 6 of spec.md, with the
// stand-in in its successful scenario. After a trace the Export step states what the file
// will contain and that the download is a fixed sample; the download saves a file named
// after the map; a failed download says why and can be tried again.
//
// Scenario 6, that the downloaded file is a valid Universal VTT file, is carried by two
// checks that meet here: the toolbox's own test suite runs its validation on
// standin/fixtures/sample.dd2vtt (toolbox/tests/contract/test_standin_sample.py), and every
// test below that downloads compares the bytes saved with that file (research.md R15,
// SC-017). An incomplete trace needs a cancel or another scenario, which User Story 5 brings.
//
// Counts and names expected are taken from what the page itself drew and from its Settings.
import { readFileSync } from "node:fs";
import { join } from "node:path";

import type { Download, Page } from "@playwright/test";

import { REPO_ROOT } from "../../scripts/stack.mjs";
import type { Settings } from "../../src/contract/generated/api";
import { expect, test } from "../fixtures/images";
import { expectNoAxeViolations } from "../support/axe";
import {
  choose,
  chooseButton,
  drawing,
  mapOf,
  openWorkspace,
  panel,
  stepHeader,
  type GivenMap,
} from "../support/workspace";

/** The one file the simulated backend gives (FR-092), as committed. */
const SAMPLE = readFileSync(join(REPO_ROOT, "standin", "fixtures", "sample.dd2vtt"));

const EXPORT_ADDRESS = "**/api/v1/maps/*/export";

/** What the Export step says of a simulated download (FR-058). */
const SAMPLE_NOTICE = /fixed sample file: it does not contain the walls, portals and light sources on the map/;

// ---------------------------------------------------------------------------------------
// The parts of the screen
// ---------------------------------------------------------------------------------------

const gridStep = (page: Page) => panel(page).getByRole("region", { name: "Grid" });
const modelStep = (page: Page) => panel(page).getByRole("region", { name: "Model", exact: true });
const exportStep = (page: Page) => panel(page).getByRole("region", { name: "Export" });
const startButton = (page: Page) => modelStep(page).getByRole("button", { name: "Start trace" });
const downloadButton = (page: Page) => exportStep(page).getByRole("button", { name: "Download Universal VTT file" });
const traceAgainButton = (page: Page) =>
  exportStep(page).getByRole("button", { name: "Trace again with another model" });
const statusArea = (page: Page) => page.getByRole("region", { name: "Trace status" });
const progress = (page: Page) => statusArea(page).getByRole("progressbar", { name: "Trace progress" });
const dialog = (page: Page) => page.getByRole("dialog");
const drawn = (page: Page, map: GivenMap, kind: "wall" | "portal" | "light") =>
  drawing(page, map.name).locator(`[data-layer="geometry"] [data-shape="${kind}"]`);

// ---------------------------------------------------------------------------------------
// Getting to a result
// ---------------------------------------------------------------------------------------

/** Opens the workspace, loads the map, confirms a grid of 10 columns and chooses a model. */
async function prepare(page: Page, map: GivenMap): Promise<Settings> {
  const settings = await openWorkspace(page);
  await choose(page, chooseButton(page), map);
  await expect(drawing(page, map.name)).toBeVisible();
  await expect(gridStep(page).getByText("Looking for a grid in the image")).toHaveCount(0);
  await gridStep(page).getByRole("textbox", { name: "Columns" }).fill("10");
  await gridStep(page).getByRole("button", { name: "Confirm grid" }).click();
  await expect(stepHeader(page, "Model")).toHaveAttribute("aria-expanded", "true");

  const model = settings.providers.find((provider) => provider.key_present)?.models[0];
  if (model === undefined) throw new Error("The settings offer no model of a provider with a key.");
  await modelStep(page).getByRole("radiogroup").getByRole("radio", { name: model.name }).check();
  return settings;
}

/** The same, then a trace run to its end: the Export step is open. */
async function trace(page: Page, map: GivenMap): Promise<Settings> {
  const settings = await prepare(page, map);
  await startButton(page).click();
  await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true", { timeout: 15_000 });
  await expect(progress(page)).toHaveCount(0);
  return settings;
}

/** Chooses the download and returns what the browser saved. */
async function download(page: Page): Promise<{ saved: Download; bytes: Buffer }> {
  const saving = page.waitForEvent("download");
  await downloadButton(page).click();
  const saved = await saving;
  return { saved, bytes: readFileSync(await saved.path()) };
}

/** The name the backend gives the export of a map of this name. */
const exportNameOf = (mapName: string): string => `${mapName.replace(/\.[^.]*$/, "")}.dd2vtt`;

// ---------------------------------------------------------------------------------------
// Scenarios 1 and 4: the step after a completed trace
// ---------------------------------------------------------------------------------------

test("after a completed trace the Export step states the counts of what is drawn, offers the download, and says the download is a fixed sample", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  const settings = await trace(page, map);

  const walls = await drawn(page, map, "wall").count();
  const portals = await drawn(page, map, "portal").count();
  const lights = await drawn(page, map, "light").count();
  expect(walls + portals + lights).toBeGreaterThan(0);

  // The counts the file will contain are the items drawn (FR-054, SC-010), and the same
  // numbers as the status area gives.
  const contents = exportStep(page).getByText(/^The file will contain /);
  await expect(contents).toBeVisible();
  const stated = ((await contents.textContent()) ?? "").match(/\d[\d,]*/g)?.map((number) => Number(number.replace(/,/g, "")));
  expect(stated).toEqual([walls, portals, lights]);
  const summary = ((await statusArea(page).getByRole("status").textContent()) ?? "").match(/\d[\d,]*(?= (?:wall|portal|light))/g);
  expect(summary?.map(Number)).toEqual([walls, portals, lights]);

  await expect(downloadButton(page)).toBeVisible();
  await expect(downloadButton(page)).not.toHaveAttribute("aria-disabled", "true");
  await expect(traceAgainButton(page)).toBeVisible();
  await expect(stepHeader(page, "Export")).toContainText("Ready");

  // Scenario 4: the backend says it is simulated, so the step says what the file is, in
  // view without scrolling the step, and to whoever reaches the button.
  expect(settings.simulated).toBe(true);
  const notice = exportStep(page).getByText(SAMPLE_NOTICE);
  await expect(notice).toBeVisible();
  await expect(notice).toBeInViewport();
  await expect(downloadButton(page)).toHaveAccessibleDescription(SAMPLE_NOTICE);
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// Scenarios 2 and 6: the download
// ---------------------------------------------------------------------------------------

test("the download saves the sample file, byte for byte, under the map's name, and the result then counts as downloaded", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  await trace(page, map);

  // Not downloaded yet: starting again asks first (FR-051).
  await stepHeader(page, "Model").click();
  await startButton(page).click();
  await expect(dialog(page)).toBeVisible();
  await expectNoAxeViolations(page);
  await dialog(page).getByRole("button", { name: "Keep this result" }).click();
  await expect(dialog(page)).toHaveCount(0);
  await stepHeader(page, "Export").click();

  const answered = page.waitForResponse((response) => new URL(response.url()).pathname.endsWith("/export"));
  const { saved, bytes } = await download(page);
  const response = await answered;

  expect(saved.suggestedFilename()).toBe(exportNameOf(map.name));
  // The file the toolbox validated, and nothing else (scenario 6, SC-017).
  expect(bytes.equals(SAMPLE), "the bytes saved are standin/fixtures/sample.dd2vtt").toBe(true);
  expect(response.status()).toBe(200);
  expect(response.headers()["lightmaps-export-completeness"]).toBe("complete");

  await expect(stepHeader(page, "Export")).toContainText("Downloaded");
  await expect(exportStep(page).getByRole("status")).toContainText("The file was downloaded");
  await expect(downloadButton(page)).toBeFocused();
  await expectNoAxeViolations(page);

  // It can be repeated, and gives the same file.
  const again = await download(page);
  expect(again.bytes.equals(SAMPLE)).toBe(true);
  expect(again.saved.suggestedFilename()).toBe(exportNameOf(map.name));

  // Downloaded: "Trace again with another model" opens the Model step, and a new trace
  // starts there without a question (FR-052).
  await traceAgainButton(page).click();
  await expect(stepHeader(page, "Model")).toHaveAttribute("aria-expanded", "true");
  await expect(stepHeader(page, "Model")).toBeFocused();
  await expectNoAxeViolations(page);
  await startButton(page).click();
  await expect(dialog(page)).toHaveCount(0);
  await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true", { timeout: 15_000 });
  // The new result is not downloaded.
  await expect(stepHeader(page, "Export")).toContainText("Ready");
  await expectNoAxeViolations(page);
});

test("the file name derives from the map's: the last extension is replaced, whatever else the name holds", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800, "Großer Saal, v2.final.png");
  await trace(page, map);
  await expectNoAxeViolations(page);

  const { saved, bytes } = await download(page);

  expect(saved.suggestedFilename()).toBe("Großer Saal, v2.final.dd2vtt");
  expect(bytes.equals(SAMPLE)).toBe(true);
});

// ---------------------------------------------------------------------------------------
// Scenario 3: nothing to export
// ---------------------------------------------------------------------------------------

test("with no geometry on the map the Export step says there is nothing to export and offers no download", async ({
  page,
  images,
}) => {
  const settings = await prepare(page, mapOf(images.map1000x800));
  await stepHeader(page, "Export").click();

  await expect(exportStep(page).getByText(/nothing to export/i)).toBeVisible();
  await expect(exportStep(page).getByRole("button")).toHaveCount(0);
  await expect(stepHeader(page, "Export")).toContainText("Nothing to export");
  // Scenario 4 holds in this state too.
  expect(settings.simulated).toBe(true);
  await expect(exportStep(page).getByText(SAMPLE_NOTICE)).toBeVisible();
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// Scenario 5: a download that fails
// ---------------------------------------------------------------------------------------

test("a failed download shows the reason in the Export step, the result is still not downloaded, and trying again downloads the file", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  await trace(page, map);

  // The request is cut off on its way: the backend gives no answer.
  await page.route(EXPORT_ADDRESS, (route) => route.abort("connectionfailed"));
  let saved = 0;
  page.on("download", () => {
    saved += 1;
  });
  await downloadButton(page).click();

  const reason = exportStep(page).getByRole("alert");
  await expect(reason).toBeVisible();
  await expect(reason).toContainText("The file was not downloaded");
  await expect(reason).toContainText("The backend did not answer");
  expect(saved).toBe(0);
  // The button is still there, and nothing else was lost (FR-059, FR-066).
  await expect(downloadButton(page)).toBeVisible();
  await expect(downloadButton(page)).not.toHaveAttribute("aria-busy", "true");
  await expect(stepHeader(page, "Export")).toContainText("Download failed");
  expect(await drawn(page, map, "wall").count()).toBeGreaterThan(0);
  await expectNoAxeViolations(page);

  // Still not downloaded: starting again asks.
  await stepHeader(page, "Model").click();
  await startButton(page).click();
  await expect(dialog(page)).toBeVisible();
  await dialog(page).getByRole("button", { name: "Keep this result" }).click();
  await stepHeader(page, "Export").click();
  await expect(reason).toBeVisible();

  // Tried again, in one action and with no reload.
  await page.unroute(EXPORT_ADDRESS);
  const { saved: file, bytes } = await download(page);
  expect(file.suggestedFilename()).toBe(exportNameOf(map.name));
  expect(bytes.equals(SAMPLE)).toBe(true);
  await expect(reason).toHaveCount(0);
  await expect(stepHeader(page, "Export")).toContainText("Downloaded");
  await expectNoAxeViolations(page);

  // A repeated download that fails: the summary says so while the error is shown, and the
  // result still counts as downloaded, so starting again does not ask (FR-052).
  await page.route(EXPORT_ADDRESS, (route) => route.abort("connectionfailed"));
  await downloadButton(page).click();
  await expect(reason).toBeVisible();
  await expect(stepHeader(page, "Export")).toContainText("Download failed");
  await expect(stepHeader(page, "Export")).not.toContainText("Downloaded");
  await expectNoAxeViolations(page);
  await page.unroute(EXPORT_ADDRESS);
  const retried = await download(page);
  expect(retried.bytes.equals(SAMPLE)).toBe(true);
  await expect(stepHeader(page, "Export")).toContainText("Downloaded");
  await page.route(EXPORT_ADDRESS, (route) => route.abort("connectionfailed"));
  await downloadButton(page).click();
  await expect(stepHeader(page, "Export")).toContainText("Download failed");
  await stepHeader(page, "Model").click();
  await startButton(page).click();
  await expect(dialog(page)).toHaveCount(0);
  await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true", { timeout: 15_000 });
  await expectNoAxeViolations(page);
});

test("a refusal by the backend is shown in the screen's words, and the download can be tried again", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  await trace(page, map);

  await page.route(EXPORT_ADDRESS, (route) =>
    route.fulfill({
      status: 503,
      contentType: "application/json",
      body: JSON.stringify({ kind: "export_unavailable", message: "A valid file could not be produced." }),
    }),
  );
  await downloadButton(page).click();
  await expect(exportStep(page).getByRole("alert")).toContainText("The file could not be produced. Try the download again.");
  await expect(stepHeader(page, "Export")).toContainText("Download failed");
  await expectNoAxeViolations(page);

  await page.unroute(EXPORT_ADDRESS);
  const { bytes } = await download(page);
  expect(bytes.equals(SAMPLE)).toBe(true);
});
