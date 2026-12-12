// User Story 5, through nginx (T099): acceptance scenarios 1 to 6 of spec.md. A trace is
// cancelled partway in the stand-in's successful scenario; it fails and is capped in the two
// scenarios made for that; and its stream is cut by the test. In each case the trace stops,
// what was received stays on the map and in the feed, the status area says why, and the two
// ways on, starting again and downloading what there is, each take one action and no reload
// (SC-008, SC-009).
//
// It also carries what User Story 4 could not until a trace could stop short: the download
// after an incomplete trace is the stand-in's sample, byte for byte, marked partial
// (User Story 4, scenario 6; the toolbox's own tests validate that file).
//
// Counts and names expected are taken from what the page itself drew and from its Settings.
// The reason and the counts of a trace that fails or is capped are read from the scenario
// file the stand-in plays (standin/scenarios/), not copied here.
import { readFileSync } from "node:fs";
import { join } from "node:path";

import type { Download, Page, Response } from "@playwright/test";

import { REPO_ROOT } from "../../scripts/stack.mjs";
import type { Settings } from "../../src/contract/generated/api";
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
  showPanel,
  stepHeader,
  type GivenMap,
} from "../support/workspace";

/** The one file the simulated backend gives (FR-092), as committed. */
const SAMPLE = readFileSync(join(REPO_ROOT, "standin", "fixtures", "sample.dd2vtt"));

const EVENTS_ADDRESS = "**/api/v1/traces/*/events";
const SAMPLE_NOTICE = /fixed sample file: it does not contain the walls, portals and light sources on the map/;
const CONNECTION_LOST = "The connection was lost. Everything received until then is kept.";

/** How soon after Cancel trace the trace must be shown as stopped (SC-008). */
const CANCEL_MS = 2_000;

// ---------------------------------------------------------------------------------------
// The parts of the screen
// ---------------------------------------------------------------------------------------

const gridStep = (page: Page) => panel(page).getByRole("region", { name: "Grid" });
const modelStep = (page: Page) => panel(page).getByRole("region", { name: "Model", exact: true });
const exportStep = (page: Page) => panel(page).getByRole("region", { name: "Export" });
const startButton = (page: Page) => modelStep(page).getByRole("button", { name: "Start trace" });
const cancelButton = (page: Page) => modelStep(page).getByRole("button", { name: "Cancel trace" });
const downloadButton = (page: Page) => exportStep(page).getByRole("button", { name: "Download Universal VTT file" });
const statusArea = (page: Page) => page.getByRole("region", { name: "Trace status" });
const liveStatus = (page: Page) => statusArea(page).getByRole("status");
const progress = (page: Page) => statusArea(page).getByRole("progressbar", { name: "Trace progress" });
const feedLines = (page: Page) => page.getByRole("region", { name: "Model thinking" }).getByRole("listitem");
const dialog = (page: Page) => page.getByRole("dialog");
const drawn = (page: Page, map: GivenMap, kind: "wall" | "portal" | "light") =>
  drawing(page, map.name).locator(`[data-layer="geometry"] [data-shape="${kind}"]`);
/** The warning of the Export step after a trace that was stopped. */
const incompleteWarning = (page: Page) =>
  exportStep(page).locator('[data-tone="warning"]').filter({ hasText: "Incomplete trace" });

type Counts = { walls: number; portals: number; lights: number };

async function drawnCounts(page: Page, map: GivenMap): Promise<Counts> {
  return {
    walls: await drawn(page, map, "wall").count(),
    portals: await drawn(page, map, "portal").count(),
    lights: await drawn(page, map, "light").count(),
  };
}

const total = (counts: Counts): number => counts.walls + counts.portals + counts.lights;

/** The three numbers the status area states, in its order: walls, portals, light sources. */
async function statedCounts(page: Page): Promise<Counts> {
  const text = (await liveStatus(page).textContent()) ?? "";
  const numbers = [...text.matchAll(/([\d,]+)\s*(?:wall segments?|portals?|light sources?)/g)].map((match) =>
    Number((match[1] ?? "").replace(/,/g, "")),
  );
  expect(numbers, `three counts in "${text}"`).toHaveLength(3);
  return { walls: numbers[0] ?? -1, portals: numbers[1] ?? -1, lights: numbers[2] ?? -1 };
}

/** What the user chose before the trace, as the screen states it (FR-047). */
async function chosen(page: Page): Promise<string[]> {
  return [
    (await mapHeader(page).textContent()) ?? "",
    (await stepHeader(page, "Map image").textContent()) ?? "",
    (await stepHeader(page, "Grid").textContent()) ?? "",
    (await stepHeader(page, "Model").textContent()) ?? "",
    String(await modelStep(page).getByRole("radio", { checked: true }).count()),
  ];
}

// ---------------------------------------------------------------------------------------
// Getting to a trace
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

/** What a scenario of the stand-in ends with, and what it places before that, from its file. */
function scenarioOf(name: string): { reason: string; counts: Counts; reportsCost: boolean } {
  const file: {
    trace: { events: { event: { type: string; reason?: string } }[]; cost: unknown };
  } = JSON.parse(readFileSync(join(REPO_ROOT, "standin", "scenarios", `${name}.json`), "utf8"));
  const events = file.trace.events.map((timed) => timed.event);
  const placed = (type: string): number => events.filter((event) => event.type === type).length;
  return {
    reason: events.at(-1)?.reason ?? "",
    counts: { walls: placed("wall_placed"), portals: placed("portal_placed"), lights: placed("light_placed") },
    reportsCost: file.trace.cost !== null,
  };
}

/** Chooses the download and returns what the browser saved and what the backend answered. */
async function download(page: Page): Promise<{ saved: Download; bytes: Buffer; response: Response }> {
  const saving = page.waitForEvent("download");
  const answered = page.waitForResponse((response) => new URL(response.url()).pathname.endsWith("/export"));
  await downloadButton(page).click();
  const saved = await saving;
  return { saved, bytes: readFileSync(await saved.path()), response: await answered };
}

const exportNameOf = (mapName: string): string => `${mapName.replace(/\.[^.]*$/, "")}.dd2vtt`;

/**
 * The Export step after a trace that was stopped with geometry on the map (acceptance 4,
 * and User Story 4 scenario 6): the "incomplete trace" warning lists what is drawn, above
 * the sample notice; one action downloads the sample, marked partial by a backend whose
 * own trace stopped short (`backendStopped`).
 */
async function downloadsWhatThereIs(
  page: Page,
  map: GivenMap,
  settings: Settings,
  backendStopped = true,
): Promise<void> {
  const counts = await drawnCounts(page, map);
  expect(total(counts)).toBeGreaterThan(0);

  // Not opened for the user: the outcome is said beneath the map.
  await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "false");
  await expect(stepHeader(page, "Export")).toContainText("Incomplete trace");
  await stepHeader(page, "Export").click();

  const warning = incompleteWarning(page);
  await expect(warning).toBeVisible();
  const stated = ((await warning.textContent()) ?? "")
    .match(/\d[\d,]*(?= (?:wall|portal|light))/g)
    ?.map((number) => Number(number.replace(/,/g, "")));
  expect(stated, "the counts the warning lists are the items drawn").toEqual([
    counts.walls,
    counts.portals,
    counts.lights,
  ]);

  // The warning first, then the sample notice as information, then the download.
  expect(settings.simulated).toBe(true);
  const notice = exportStep(page).locator('[data-tone="info"]').filter({ hasText: SAMPLE_NOTICE });
  await expect(notice).toBeVisible();
  const [warningBox, noticeBox, buttonBox] = await Promise.all([
    warning.boundingBox(),
    notice.boundingBox(),
    downloadButton(page).boundingBox(),
  ]);
  expect(warningBox?.y ?? 0).toBeLessThan(noticeBox?.y ?? 0);
  expect(noticeBox?.y ?? 0).toBeLessThan(buttonBox?.y ?? 0);
  await expect(exportStep(page).locator('[data-tone="warning"]')).toHaveCount(1);
  await expectNoAxeViolations(page);

  // One action, no reload (SC-009).
  const { saved, bytes, response } = await download(page);
  expect(response.status()).toBe(200);
  if (backendStopped) expect(response.headers()["lightmaps-export-completeness"]).toBe("partial");
  expect(saved.suggestedFilename()).toBe(exportNameOf(map.name));
  expect(bytes.equals(SAMPLE), "the bytes saved are standin/fixtures/sample.dd2vtt").toBe(true);
  await expect(stepHeader(page, "Export")).toContainText("Downloaded");
  await expect(warning).toBeVisible();
  // Nothing on the map changed for it.
  expect(await drawnCounts(page, map)).toEqual(counts);
  await expectNoAxeViolations(page);
}

// ---------------------------------------------------------------------------------------
// Scenario 1: cancel
// ---------------------------------------------------------------------------------------

test("Cancel trace stops the trace within two seconds, keeps everything received, and returns the button to Start trace", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  const settings = await prepare(page, map);
  await startButton(page).click();
  // Start trace closed the drawer, where the panel is one: Cancel trace is reached by
  // opening it again, and the steps are read from it.
  await showPanel(page);

  // Partway: some walls are on the map, and more would follow.
  await expect.poll(() => drawn(page, map, "wall").count()).toBeGreaterThanOrEqual(2);
  const was = await chosen(page);
  const before = { counts: await drawnCounts(page, map), lines: await feedLines(page).allTextContents() };

  const asked = page.waitForResponse(
    (response) => response.request().method() === "POST" && new URL(response.url()).pathname.endsWith("/cancel"),
  );
  const pressed = Date.now();
  await cancelButton(page).click();

  // The request is sent and accepted; the stream then ends with "cancelled".
  expect((await asked).status()).toBe(202);
  await expect(liveStatus(page)).toContainText("Trace cancelled", { timeout: CANCEL_MS });
  expect(Date.now() - pressed, "shown as stopped within 2 seconds (SC-008)").toBeLessThan(CANCEL_MS);

  // The button is Start trace again, in the same place, and nothing is running.
  await expect(startButton(page)).toBeVisible();
  await expect(startButton(page)).toBeFocused();
  await expect(cancelButton(page)).toHaveCount(0);
  await expect(progress(page)).toHaveCount(0);
  await expect(modelStep(page).getByRole("radiogroup")).not.toHaveAttribute("aria-disabled", "true");

  // Everything received before the stop is still shown, and nothing arrives after it.
  const after = { counts: await drawnCounts(page, map), lines: await feedLines(page).allTextContents() };
  expect(after.counts.walls).toBeGreaterThanOrEqual(before.counts.walls);
  expect(after.lines.slice(0, before.lines.length)).toEqual(before.lines);
  // The counts stated are the backend's, of what it sent: they equal what is drawn (SC-010).
  expect(await statedCounts(page)).toEqual(after.counts);
  // Stopped partway: the light sources of this trace were never placed.
  expect(after.counts.lights).toBe(0);
  await page.waitForTimeout(500);
  expect(await drawnCounts(page, map)).toEqual(after.counts);
  expect(await feedLines(page).allTextContents()).toEqual(after.lines);

  // Nothing else changed (FR-047).
  expect(await chosen(page)).toEqual(was);
  await expect(stepHeader(page, "Model")).toHaveAttribute("aria-expanded", "true");
  await expectNoAxeViolations(page);

  // Scenario 4, and the incomplete download.
  await downloadsWhatThereIs(page, map, settings);

  // The retry, in one action: downloaded, so nothing is asked, and it runs to its end.
  await stepHeader(page, "Model").click();
  await startButton(page).click();
  await expect(dialog(page)).toHaveCount(0);
  await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true", { timeout: 15_000 });
  await expect(liveStatus(page)).toContainText("Trace complete");
  await expect(incompleteWarning(page)).toHaveCount(0);
  await expectNoAxeViolations(page);
});

test("while the cancel is awaited the button is busy and the status area says the trace is being cancelled", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  await prepare(page, map);
  // The answer to the cancel is held back, so that the awaited state can be looked at.
  let release: () => void = () => undefined;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/v1/traces/*/cancel", async (route) => {
    await held;
    await route.continue();
  });
  await startButton(page).click();
  await expect.poll(() => drawn(page, map, "wall").count()).toBeGreaterThanOrEqual(1);

  await showPanel(page);
  await cancelButton(page).click();
  await expect(cancelButton(page)).toHaveAttribute("aria-busy", "true");
  await expect(liveStatus(page)).toContainText("Cancelling the trace");
  await expect(progress(page)).toBeVisible();
  await expectNoAxeViolations(page);

  release();
  // Whichever ending the backend sends is the outcome: here the cancel reached it in time
  // or the trace completed first. Either way the trace is over and the button starts another.
  await expect(liveStatus(page)).toContainText(/Trace cancelled|Trace complete/, { timeout: 15_000 });
  await expect(cancelButton(page)).toHaveCount(0);
  await expect(progress(page)).toHaveCount(0);
  // A trace that completed opened the Export step, which closed the Model step.
  if ((await stepHeader(page, "Model").getAttribute("aria-expanded")) !== "true") {
    await stepHeader(page, "Model").click();
  }
  await expect(startButton(page)).toBeVisible();
  await expect(startButton(page)).not.toHaveAttribute("aria-busy", "true");
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// Scenarios 2, 3, 4 and 6: a trace that fails, and one stopped at the budget cap
// ---------------------------------------------------------------------------------------

// Each tag is written out in full: the runner (scripts/e2e.mjs) finds the scenarios to run
// by reading the test files for them.
const STOPPED = [
  { tag: "@scenario:failure", scenario: "failure", ending: "failed", outcome: "Trace failed" },
  { tag: "@scenario:capped", scenario: "capped", ending: "capped", outcome: "Stopped at the budget cap" },
] as const;

for (const { tag, scenario, ending: expected, outcome } of STOPPED) {
  const played = scenarioOf(scenario);

  test.describe(`a trace that ends as ${expected}`, { tag }, () => {
    test("shows the outcome and the reason in the status area, keeps the geometry and the feed, and changes nothing else", async ({
      page,
      images,
    }) => {
      const map = mapOf(images.map1000x800);
      await prepare(page, map);
      const was = await chosen(page);
      await startButton(page).click();
      await expect(cancelButton(page)).toBeVisible();

      await expect(liveStatus(page)).toContainText(outcome, { timeout: 15_000 });
      // The reason in plain language, as the backend gave it (FR-048).
      expect(played.reason).not.toBe("");
      await expect(liveStatus(page)).toContainText(played.reason);
      await expect(progress(page)).toHaveCount(0);

      // What was placed is on the map, and the counts are the backend's (FR-049, SC-010).
      const counts = await drawnCounts(page, map);
      expect(total(counts)).toBeGreaterThan(0);
      expect(counts).toEqual(played.counts);
      expect(await statedCounts(page)).toEqual(counts);
      expect(await feedLines(page).count()).toBeGreaterThan(0);
      if (played.reportsCost) await expect(liveStatus(page)).toContainText("$");

      // Scenario 6: the map, the grid and the selected model are as they were, and the
      // screen is ready to go on: Start trace is available, the list is unlocked.
      expect(await chosen(page)).toEqual(was);
      await expect(drawing(page, map.name)).toBeVisible();
      await expect(startButton(page)).toBeVisible();
      await expect(startButton(page)).not.toHaveAttribute("aria-disabled", "true");
      await expect(modelStep(page).getByRole("radiogroup")).not.toHaveAttribute("aria-disabled", "true");
      // Said beneath the map, where it happened, and not as an error in the panel.
      await expect(panel(page).getByRole("alert")).toHaveCount(0);
      await expectNoAxeViolations(page);
    });

    test("the partial result is downloaded in one action, and the retry then starts in one action, with no reload", async ({
      page,
      images,
    }) => {
      const map = mapOf(images.map1000x800);
      const settings = await prepare(page, map);
      let loads = 0;
      page.on("load", () => {
        loads += 1;
      });
      await startButton(page).click();
      await expect(liveStatus(page)).toContainText(outcome, { timeout: 15_000 });
      const counts = await drawnCounts(page, map);

      await downloadsWhatThereIs(page, map, settings);

      // The retry: one action. The same scenario plays again, to the same end.
      await stepHeader(page, "Model").click();
      await startButton(page).click();
      await expect(dialog(page)).toHaveCount(0);
      // It runs: the map is cleared for it, and it ends as the one before.
      await expect(cancelButton(page)).toBeVisible();
      await expect(liveStatus(page)).toContainText(outcome, { timeout: 15_000 });
      expect(await drawnCounts(page, map)).toEqual(counts);
      // The new result is not downloaded.
      await expect(stepHeader(page, "Export")).toContainText("Incomplete trace");
      expect(loads).toBe(0);
      await expectNoAxeViolations(page);
    });

    test("starting again before any download asks first, and then replaces the geometry and the feed", async ({
      page,
      images,
    }) => {
      const map = mapOf(images.map1000x800);
      await prepare(page, map);
      await startButton(page).click();
      await expect(liveStatus(page)).toContainText(outcome, { timeout: 15_000 });
      const counts = await drawnCounts(page, map);

      await startButton(page).click();
      await expect(dialog(page)).toBeVisible();
      await expectNoAxeViolations(page);
      await dialog(page).getByRole("button", { name: "Keep this result" }).click();
      expect(await drawnCounts(page, map)).toEqual(counts);
      await expect(liveStatus(page)).toContainText(outcome);

      await startButton(page).click();
      await dialog(page).getByRole("button", { name: "Start a new trace" }).click();
      await expect(cancelButton(page)).toBeVisible();
      await expect(liveStatus(page)).toContainText(outcome, { timeout: 15_000 });
      expect(await drawnCounts(page, map)).toEqual(counts);
      await expectNoAxeViolations(page);
    });
  });
}

// ---------------------------------------------------------------------------------------
// The connection is lost
// ---------------------------------------------------------------------------------------

test("a stream that is cut partway ends the trace as connection lost with what was received, and a new trace runs on the same map", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  const settings = await prepare(page, map);
  const was = await chosen(page);

  // The stream reaches the page only as far as its third wall, and then ends, with no
  // ending event: what a connection cut partway looks like to the screen.
  let kept = 0;
  await page.route(EVENTS_ADDRESS, async (route) => {
    const response = await route.fetch();
    const events = (await response.text()).split(/\r?\n\r?\n/).filter((event) => event.trim() !== "");
    const cut = events.findIndex((event, index) => {
      const walls = events.slice(0, index + 1).filter((earlier) => /^event:\s*wall_placed$/m.test(earlier)).length;
      return walls === 3;
    });
    expect(cut, "the stream holds a third wall").toBeGreaterThan(0);
    kept = cut + 1;
    await route.fulfill({ response, body: `${events.slice(0, kept).join("\n\n")}\n\n` });
  });
  await startButton(page).click();

  await expect(liveStatus(page)).toContainText("Trace failed", { timeout: 15_000 });
  await expect(liveStatus(page)).toContainText(CONNECTION_LOST);
  // Everything received until then is kept, and the counts are of what was received.
  const counts = await drawnCounts(page, map);
  expect(counts).toEqual({ walls: 3, portals: 0, lights: 0 });
  expect(await statedCounts(page)).toEqual(counts);
  expect(await feedLines(page).count()).toBeGreaterThan(0);
  expect(kept).toBeGreaterThan(3);
  await expect(liveStatus(page)).not.toContainText("$");
  await expect(progress(page)).toHaveCount(0);
  expect(await chosen(page)).toEqual(was);
  await expectNoAxeViolations(page);

  // What there is can be downloaded. The cut was made by this test on the way to the page,
  // so the backend's own trace ran to its end, and how it marks the file is not looked at.
  await downloadsWhatThereIs(page, map, settings, false);

  // A new trace on the same map, with no reload: it runs to its end.
  await page.unroute(EVENTS_ADDRESS);
  await stepHeader(page, "Model").click();
  await startButton(page).click();
  await expect(dialog(page)).toHaveCount(0);
  await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true", { timeout: 15_000 });
  await expect(liveStatus(page)).toContainText("Trace complete");
  expect(await statedCounts(page)).toEqual(await drawnCounts(page, map));
  expect((await drawnCounts(page, map)).lights).toBeGreaterThan(0);
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// Scenario 5: a stopped trace that placed nothing
// ---------------------------------------------------------------------------------------

test("a trace stopped before it placed anything leaves nothing to export, and the next trace starts with no question", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  await prepare(page, map);

  // The stream is aborted as it is opened: the trace is over before anything was received.
  await page.route(EVENTS_ADDRESS, (route) => route.abort("connectionfailed"));
  await startButton(page).click();

  await expect(liveStatus(page)).toContainText("Trace failed");
  await expect(liveStatus(page)).toContainText(CONNECTION_LOST);
  expect(await drawnCounts(page, map)).toEqual({ walls: 0, portals: 0, lights: 0 });
  expect(await statedCounts(page)).toEqual({ walls: 0, portals: 0, lights: 0 });
  await expectNoAxeViolations(page);

  await stepHeader(page, "Export").click();
  await expect(stepHeader(page, "Export")).toContainText("Nothing to export");
  await expect(exportStep(page).getByText(/nothing to export/i)).toBeVisible();
  await expect(downloadButton(page)).toHaveCount(0);
  await expect(exportStep(page).locator('[data-tone="warning"]')).toHaveCount(0);
  // The one action of the step: "Trace again", which opens the Model step.
  await expect(exportStep(page).getByRole("button")).toHaveCount(1);
  await expectNoAxeViolations(page);
  await exportStep(page).getByRole("button", { name: "Trace again with another model" }).click();
  await expect(stepHeader(page, "Model")).toHaveAttribute("aria-expanded", "true");
  await expectNoAxeViolations(page);

  // Nothing would be lost, so nothing is asked; the backend takes the new trace at once.
  await page.unroute(EVENTS_ADDRESS);
  await startButton(page).click();
  await expect(dialog(page)).toHaveCount(0);
  await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true", { timeout: 15_000 });
  await expect(liveStatus(page)).toContainText("Trace complete");
  await expectNoAxeViolations(page);
});
