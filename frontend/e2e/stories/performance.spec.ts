// Spec SC-019 of feature 004 (T017; first SC-007 of feature 002, T116, at 500 lines), on a
// screen that holds a long trace: with 2,000 items on the map and 2,000 lines in the feed,
// changes and removals among them, typing in the columns field and switching a layer each update the
// screen within 200 milliseconds, a scroll of the feed from its top to its end has no frame
// longer than 100 milliseconds, and every line is still in the document. This is the one
// measurement of the feed (spec FR-065).
//
// The trace is the test-only scenario "long-feed" (e2e/fixtures/long-feed.mjs), mounted into
// the stand-in by compose.e2e.yaml for this file alone. Each measure is taken in five runs
// of the whole flow, a new page and a new trace each time, and its median is what is held
// to the threshold, so that one slow run does not fail the test.
//
// It runs at both widths, in one theme: the figures depend on where the feed's lines wrap,
// which is the width's doing, and not on the colours. A line out of view is sized by an
// estimate of one line (FeedLine.module.css); what the feed's length is by that estimate and
// what it is once every line has been drawn are both recorded, at both widths.
import type { Locator, Page } from "@playwright/test";

import { CHANGE_LINES, FEED_LINES, LONG_FEED, PLACED_ITEMS } from "../fixtures/long-feed.mjs";
import { expect, test } from "../fixtures/images";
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
  stepHeader,
  type GivenMap,
} from "../support/workspace";

/** SC-019: the screen follows a typed value and a switched layer within this long. */
const UPDATE_MS = 200;
/** SC-019: no frame of the feed's scroll is longer than this. */
const FRAME_MS = 100;
/** How many times each measure is taken; the median is what counts. */
const RUNS = 5;

/** Written out, not put together: the runner finds the scenarios to start by reading the test files. */
const SCENARIO_TAG = "@scenario:long-feed";

const COLUMNS = "10";
/** One key that makes another valid number of columns of the field's whole text. */
const OTHER_COLUMNS = "8";

const gridStep = (page: Page) => panel(page).getByRole("region", { name: "Grid" });
const modelStep = (page: Page) => panel(page).getByRole("region", { name: "Model", exact: true });
const exportStep = (page: Page) => panel(page).getByRole("region", { name: "Export" });
const columnsField = (page: Page) => gridStep(page).getByRole("textbox", { name: "Columns" });
const startButton = (page: Page) => modelStep(page).getByRole("button", { name: "Start trace" });
const toolCalls = (page: Page) => modelStep(page).getByRole("checkbox", { name: "Show tool calls in the thinking feed" });
const downloadButton = (page: Page) => exportStep(page).getByRole("button", { name: "Download Universal VTT file" });
const geometrySwitch = (page: Page) => mapHeader(page).getByRole("switch", { name: "Traced geometry" });
const feed = (page: Page) => page.getByRole("region", { name: "Model thinking" });
const placed = (page: Page, map: GivenMap) => drawing(page, map.name).locator('[data-layer="geometry"] [data-shape]');
const overlayCell = (page: Page, map: GivenMap) => drawing(page, map.name).locator('g[aria-hidden="true"] pattern').first();

const median = (values: readonly number[]): number => {
  const sorted = values.toSorted((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 1 ? (sorted[middle] as number) : ((sorted[middle - 1] as number) + (sorted[middle] as number)) / 2;
};

/**
 * How long the screen takes to follow what `act` does: from the event of the user's doing
 * (`startedBy`, as the browser stamps it) to the end of the frame in which the drawing was
 * first different. `act` must cause exactly that event.
 */
async function updateTime(svg: Locator, startedBy: "keydown" | "click", act: () => Promise<void>): Promise<number> {
  await svg.evaluate((drawingElement, eventName) => {
    (window as unknown as { measured: Promise<number> }).measured = new Promise<number>((resolve) => {
      let started: number | null = null;
      document.addEventListener(
        eventName,
        (event) => {
          started = event.timeStamp;
        },
        { capture: true, once: true },
      );
      const observer = new MutationObserver(() => {
        const from = started;
        if (from === null) return;
        observer.disconnect();
        // The frame that shows the change, and then the first moment after it was drawn.
        requestAnimationFrame(() => {
          const channel = new MessageChannel();
          channel.port1.addEventListener("message", () => resolve(performance.now() - from), { once: true });
          channel.port1.start();
          channel.port2.postMessage(null);
        });
      });
      observer.observe(drawingElement, { subtree: true, childList: true, attributes: true });
    });
  }, startedBy);
  await act();
  return svg.evaluate(() => (window as unknown as { measured: Promise<number> }).measured);
}

type Scroll = { frames: number; longest: number; estimated: number; drawn: number; height: number };

/**
 * Scrolls the feed from its top to its end, one height of the feed in each frame, so that
 * every line comes into view once. Returns the longest time between two frames, and the
 * feed's length before (lines out of view sized by the estimate) and after.
 */
function scrollThrough(box: Locator): Promise<Scroll> {
  return box.evaluate(
    (element) =>
      new Promise<Scroll>((resolve) => {
        element.scrollTop = 0;
        const estimated = element.scrollHeight;
        let last: number | null = null;
        let longest = 0;
        let frames = 0;
        const frame = (now: number): void => {
          if (last !== null) {
            frames += 1;
            longest = Math.max(longest, now - last);
          }
          last = now;
          if (element.scrollHeight - element.scrollTop - element.clientHeight <= 1) {
            resolve({ frames, longest, estimated, drawn: element.scrollHeight, height: element.clientHeight });
            return;
          }
          element.scrollTop += element.clientHeight;
          requestAnimationFrame(frame);
        };
        requestAnimationFrame(frame);
      }),
  );
}

type Run = { hidden: number; shown: number; typed: number; scroll: Scroll; traceSeconds: number };

/** One run of the whole flow on a new page: the trace, and then each measure once. */
async function run(page: Page, map: GivenMap): Promise<Run> {
  const settings = await openWorkspace(page);
  await choose(page, chooseButton(page), map);
  const svg = drawing(page, map.name);
  await expect(svg).toBeVisible();
  await expect(gridStep(page).getByText("Looking for a grid in the image")).toHaveCount(0);
  await columnsField(page).fill(COLUMNS);
  await gridStep(page).getByRole("button", { name: "Confirm grid" }).click();
  await expect(stepHeader(page, "Model")).toHaveAttribute("aria-expanded", "true");
  const model = settings.providers.find((provider) => provider.key_present)?.models[0];
  if (model === undefined) throw new Error("The settings offer no model of a provider with a key.");
  await modelStep(page).getByRole("radiogroup").getByRole("radio", { name: model.name }).check();
  await toolCalls(page).check();
  const started = Date.now();
  await startButton(page).click();
  await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true", { timeout: 60_000 });
  // Not held to a threshold: how long the screen took to show a trace the stand-in sends
  // in the tests' short duration, for the record.
  const traceSeconds = (Date.now() - started) / 1000;

  // What SC-019 speaks of is on the screen: every item, all of them accepted, and every
  // line, those of the changes and removals among them.
  await expect(placed(page, map)).toHaveCount(PLACED_ITEMS);
  await expect(drawing(page, map.name).locator('[data-layer="geometry"] [data-state="provisional"]')).toHaveCount(0);
  await expect(feed(page).getByRole("listitem")).toHaveCount(FEED_LINES);
  await expect(feed(page).locator('li[data-kind="change"]')).toHaveCount(CHANGE_LINES);

  // A layer switched off and on again. The switch is in the map column.
  await showMapColumn(page);
  const hidden = await updateTime(svg, "click", () => geometrySwitch(page).click());
  await expect(placed(page, map)).toHaveCount(0);
  const shown = await updateTime(svg, "click", () => geometrySwitch(page).click());
  await expect(placed(page, map)).toHaveCount(PLACED_ITEMS);

  // The feed from its top to its end; and after it, every line is still there.
  const scroll = await scrollThrough(feed(page));
  await expect(feed(page).getByRole("listitem")).toHaveCount(FEED_LINES);
  await expect(feed(page).getByRole("listitem").first()).toContainText("Step 1.");
  await expect(feed(page).getByRole("listitem").last()).toBeAttached();

  // A value typed in the columns field. The result is downloaded first, so that the screen
  // changes the grid at once and does not ask; the items and the lines are still on it.
  await showPanel(page);
  const saving = page.waitForEvent("download");
  await downloadButton(page).click();
  await saving;
  await stepHeader(page, "Grid").click();
  await expect(columnsField(page)).toHaveValue(COLUMNS);
  await expect(placed(page, map)).toHaveCount(PLACED_ITEMS);
  const cell = await overlayCell(page, map).getAttribute("width");
  await columnsField(page).focus();
  await columnsField(page).press("ControlOrMeta+a");
  const typed = await updateTime(svg, "keydown", () => page.keyboard.press(OTHER_COLUMNS));
  await expect(columnsField(page)).toHaveValue(OTHER_COLUMNS);
  await expect(overlayCell(page, map)).not.toHaveAttribute("width", cell ?? "");

  return { hidden, shown, typed, scroll, traceSeconds };
}

test(
  "with 2,000 items on the map and 2,000 lines in the feed, a typed value and a switched layer are followed within 200 ms, the feed scrolls with no frame over 100 ms, and every line is kept (SC-019)",
  { tag: [SCENARIO_TAG, "@one-theme"] },
  async ({ page, images, viewport }, testInfo) => {
    test.setTimeout(RUNS * 120_000);
    expect(SCENARIO_TAG, "the tag names the scenario the fixture makes").toBe(`@scenario:${LONG_FEED}`);
    const map = mapOf(images.map1000x800);
    const runs: Run[] = [];
    for (let index = 0; index < RUNS; index += 1) {
      runs.push(await run(page, map));
      // The next run starts from nothing: the page is left, whatever it would ask.
      page.once("dialog", (question) => void question.accept());
      await page.goto("about:blank");
    }

    const of = (pick: (one: Run) => number) => runs.map((one) => Math.round(pick(one) * 10) / 10);
    const figures = {
      width: viewport?.width ?? null,
      geometryHiddenMs: of((one) => one.hidden),
      geometryShownMs: of((one) => one.shown),
      columnsTypedMs: of((one) => one.typed),
      longestFrameMs: of((one) => one.scroll.longest),
      traceShownSeconds: of((one) => one.traceSeconds),
      scrollFrames: of((one) => one.scroll.frames),
      feedHeightPx: of((one) => one.scroll.height),
      feedLengthEstimatedPx: of((one) => one.scroll.estimated),
      feedLengthDrawnPx: of((one) => one.scroll.drawn),
    };
    const medians = Object.fromEntries(
      Object.entries(figures).map(([name, value]) => [name, Array.isArray(value) ? median(value) : value]),
    );
    // The figures, for the record under T017 in tasks.md.
    console.log(`performance (${testInfo.project.name}): runs ${JSON.stringify(figures)}`);
    console.log(`performance (${testInfo.project.name}): medians ${JSON.stringify(medians)}`);
    await testInfo.attach("performance.json", {
      body: JSON.stringify({ figures, medians }, null, 2),
      contentType: "application/json",
    });

    expect(median(figures.geometryHiddenMs), "median time to hide the traced geometry").toBeLessThanOrEqual(UPDATE_MS);
    expect(median(figures.geometryShownMs), "median time to show the traced geometry").toBeLessThanOrEqual(UPDATE_MS);
    expect(median(figures.columnsTypedMs), "median time for the overlay to follow a typed value").toBeLessThanOrEqual(UPDATE_MS);
    expect(median(figures.longestFrameMs), "median of the longest frame of the feed's scroll").toBeLessThanOrEqual(FRAME_MS);
  },
);
