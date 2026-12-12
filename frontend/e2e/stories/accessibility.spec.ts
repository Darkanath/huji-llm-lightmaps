// Accessibility, through nginx (T115): what the axe check of the other end-to-end tests does
// not reach, and the announcements of FR-069. Every test runs at both widths and in both
// themes; no rule of axe is turned off anywhere (support/axe.ts), so a finding is a defect of
// the screen.
//
//   - The component gallery (FR-063), the page beside the workspace that shows every shared
//     component in every state: checked in the project's theme, and with its dialog open.
//   - The status area's live region (FR-069): one <output>, there before any trace, which is
//     polite and atomic by its role. The phase, the outcome and the reason of a failure are
//     said in it as they change, each change in that same element; the bar and the lines of
//     the feed are outside it, so a feed line is not announced as it arrives.
//   - The states Phase 10 added, each checked with axe: the drawer closed and open with no
//     map, with a map, during a trace (closed, and opened again with Cancel trace in reach)
//     and after a trace; and the map zoomed in, with each zoom button that is unavailable
//     saying why.
//   - The steps of the panel while a trace runs. A trace of the stand-in is over in a couple
//     of seconds, so the tests that measure time during one leave this check out; here the
//     trace is held (below) and each step is checked with nothing moving.
//
// Holding a trace: the page reads a trace's events from one long response. A piece of script
// put into the page before its own code passes that response on untouched until the first
// wall has arrived, and then keeps the rest back until the test lets it go: a slow network,
// as far as the screen can tell. The trace is then running, in a phase, with something on
// the map and in the feed, for as long as the test looks at it.
import type { Locator, Page } from "@playwright/test";

import type { Settings } from "../../src/contract/generated/api";
import { expect, test } from "../fixtures/images";
import { scenarioOf } from "../scenarios/flow";
import { expectNoAxeViolations } from "../support/axe";
import {
  choose,
  chooseButton,
  drawerButton,
  drawing,
  hasDrawer,
  mapHeader,
  mapOf,
  openWorkspace,
  panel,
  showMapColumn,
  showPanel,
  stepHeader,
  type GivenMap,
} from "../support/workspace";

/** Where the frontend serves the gallery: the second page of the build (vite.config.ts). */
const GALLERY_ADDRESS = "/gallery.html";

/** The longest a trace of the stand-in may take to reach its end on the screen. */
const TRACE_ENDS_WITHIN = { timeout: 15_000 } as const;

/** The most presses of a zoom button a loop here makes before giving up. */
const MOST_PRESSES = 60;

// ---------------------------------------------------------------------------------------
// The parts of the screen
// ---------------------------------------------------------------------------------------

const gridStep = (page: Page) => panel(page).getByRole("region", { name: "Grid" });
const modelStep = (page: Page) => panel(page).getByRole("region", { name: "Model", exact: true });
const exportStep = (page: Page) => panel(page).getByRole("region", { name: "Export" });
const startButton = (page: Page) => modelStep(page).getByRole("button", { name: "Start trace" });
const cancelButton = (page: Page) => modelStep(page).getByRole("button", { name: "Cancel trace" });
const statusArea = (page: Page) => page.getByRole("region", { name: "Trace status" });
const liveStatus = (page: Page) => statusArea(page).getByRole("status");
const progress = (page: Page) => statusArea(page).getByRole("progressbar", { name: "Trace progress" });
const feed = (page: Page) => page.getByRole("region", { name: "Model thinking" });
const feedLines = (page: Page) => feed(page).getByRole("listitem");
const walls = (page: Page, map: GivenMap) =>
  drawing(page, map.name).locator('[data-layer="geometry"] [data-shape="wall"]');
const zoomOutButton = (page: Page) => mapHeader(page).getByRole("button", { name: "Zoom out" });
const zoomInButton = (page: Page) => mapHeader(page).getByRole("button", { name: "Zoom in" });
/** The middle zoom button: it returns to the whole map, and says the zoom while zoomed in. */
const fitButton = (page: Page) => mapHeader(page).getByRole("button", { name: /^Fit the whole map/ });

/** The name of the middle button while the whole map is shown, and while it is not. */
const FITTED_NAME = /^Fit the whole map, shown\b/;
const ZOOMED_NAME = /^Fit the whole map, now at [\d,]+%$/;

// ---------------------------------------------------------------------------------------
// In the page: a trace held, and what the live region said
// ---------------------------------------------------------------------------------------

declare global {
  interface Window {
    /** The trace whose events are being kept back, if one is. */
    heldTrace?: { holding: boolean; release(): void };
    /** The text of the status area's live region after each change of it, in order. */
    statusSaid?: string[];
  }
}

/**
 * Puts the hold into the page, before any of its own code runs: every trace started from
 * then on is passed to the screen as far as its first wall, and the rest is kept back until
 * `release` is called. Nothing of the stream is changed or left out.
 */
async function holdTraces(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const original = window.fetch.bind(window);
    window.fetch = async (...given: Parameters<typeof fetch>) => {
      const response = await original(...given);
      const [input] = given;
      const address = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (!/\/traces\/[^/]+\/events$/.test(new URL(address, location.href).pathname) || response.body === null) {
        return response;
      }

      const decoder = new TextDecoder();
      let seen = "";
      let released = false;
      let letGo: () => void = () => undefined;
      let waiting: Promise<void> | null = null;
      const held = {
        holding: false,
        release(): void {
          released = true;
          held.holding = false;
          letGo();
        },
      };
      window.heldTrace = held;

      const passed = response.body.pipeThrough(
        new TransformStream<Uint8Array, Uint8Array>({
          async transform(piece, controller) {
            if (waiting !== null) await waiting;
            controller.enqueue(piece);
            seen += decoder.decode(piece, { stream: true });
            if (!released && waiting === null && /^event:\s*wall_placed$/m.test(seen)) {
              waiting = new Promise<void>((resolve) => {
                letGo = resolve;
              });
              held.holding = true;
            }
          },
        }),
      );
      return new Response(passed, { status: response.status, statusText: response.statusText, headers: response.headers });
    };
  });
}

/** The trace is held: running, in a phase, with its first wall on the map, and nothing arriving. */
async function expectHeld(page: Page, map: GivenMap): Promise<void> {
  await expect.poll(() => page.evaluate(() => window.heldTrace?.holding ?? false), "the trace is held").toBe(true);
  await expect(walls(page, map)).not.toHaveCount(0);
  await expect(liveStatus(page)).toContainText(/Step \d+ of \d+/);
  await expect(progress(page)).toBeVisible();
}

/** Lets the held trace go on, and waits for it to end as complete. */
async function releaseToTheEnd(page: Page): Promise<void> {
  await page.evaluate(() => window.heldTrace?.release());
  await expect(liveStatus(page)).toContainText("Trace complete", TRACE_ENDS_WITHIN);
  await expect(progress(page)).toHaveCount(0);
}

const spaced = (text: string): string => text.replace(/\s+/g, " ").trim();

/**
 * Starts noting what the live region says: its text after every change inside it. The
 * element is the one on the screen now, so what is noted later was said in that element.
 */
async function noteWhatIsSaid(page: Page): Promise<void> {
  await liveStatus(page).evaluate((region) => {
    const texts: string[] = [];
    window.statusSaid = texts;
    new MutationObserver(() => {
      const now = (region.textContent ?? "").replace(/\s+/g, " ").trim();
      if (texts.at(-1) !== now) texts.push(now);
    }).observe(region, { subtree: true, childList: true, characterData: true });
  });
}

/** What the live region has said since `noteWhatIsSaid`, in order. */
async function said(page: Page): Promise<string[]> {
  return (await page.evaluate(() => window.statusSaid)) ?? [];
}

// ---------------------------------------------------------------------------------------
// Getting there
// ---------------------------------------------------------------------------------------

/** Loads a map with the drop zone's picker and waits until the Grid step has it. */
async function load(page: Page, map: GivenMap): Promise<void> {
  // The drop zone is in the map column, which an open drawer would cover.
  await showMapColumn(page);
  await choose(page, chooseButton(page), map);
  await expect(drawing(page, map.name)).toBeVisible();
  await expect(stepHeader(page, "Grid")).toHaveAttribute("aria-expanded", "true");
  await expect(gridStep(page).getByText("Looking for a grid in the image")).toHaveCount(0);
}

/** Confirms a grid of 10 columns and chooses the first model of a provider that has a key. */
async function confirmGridAndChooseModel(page: Page, settings: Settings): Promise<{ name: string }> {
  await showPanel(page);
  await gridStep(page).getByRole("textbox", { name: "Columns" }).fill("10");
  await gridStep(page).getByRole("button", { name: "Confirm grid" }).click();
  await expect(stepHeader(page, "Model")).toHaveAttribute("aria-expanded", "true");
  const model = settings.providers.find((provider) => provider.key_present)?.models[0];
  if (model === undefined) throw new Error("The settings offer no model of a provider with a key.");
  await modelStep(page).getByRole("radiogroup").getByRole("radio", { name: model.name }).check();
  return model;
}

/** Opens a step of the panel, if it is not the open one. */
async function open(page: Page, step: string): Promise<void> {
  if ((await stepHeader(page, step).getAttribute("aria-expanded")) !== "true") await stepHeader(page, step).click();
  await expect(stepHeader(page, step)).toHaveAttribute("aria-expanded", "true");
}

// ---------------------------------------------------------------------------------------
// The component gallery (FR-063)
// ---------------------------------------------------------------------------------------

test("the component gallery passes the axe check in the project's theme, with its dialog closed and open", async ({
  page,
  colorScheme,
}) => {
  const theme = colorScheme === "light" ? "light" : "dark";
  await page.goto(GALLERY_ADDRESS);
  await expect(page.getByRole("heading", { level: 1, name: "Design system" })).toBeVisible();

  // The gallery opens dark and has its own switch: it is brought to the project's theme.
  if (theme === "light") await page.getByRole("button", { name: "Light mode" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
  await expect(page.getByText(`Theme: ${theme}.`)).toBeVisible();
  // The page is drawn in that theme, not only marked with it: a dark page is darker than
  // its own text, and a light one lighter.
  const lightness = await page.evaluate(() => {
    const of = (colour: string): number => {
      const [red = 0, green = 0, blue = 0] = (colour.match(/[\d.]+/g) ?? []).map(Number);
      return red + green + blue;
    };
    const style = getComputedStyle(document.body);
    return { page: of(style.backgroundColor), text: of(style.color) };
  });
  expect(lightness.page).not.toBe(lightness.text);
  expect(lightness.page < lightness.text ? "dark" : "light", "the theme the page is drawn in").toBe(theme);

  // Every section of it is there: one for each shared component (FR-062), after the tokens.
  for (const title of [
    "Colour tokens",
    "Button",
    "Switch",
    "Checkbox",
    "NumberField",
    "RadioGroup",
    "AccordionStep",
    "Badge",
    "Message",
    "StatusIndicator",
    "Progress",
    "ConfirmDialog",
    "FeedLine",
    "Legend and map marks",
  ]) {
    await expect(page.getByRole("region", { name: title, exact: true })).toBeVisible();
  }
  await expectNoAxeViolations(page);

  // The one component that is not on the page until asked for.
  await page.getByRole("button", { name: "Open the dialog" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog).toHaveAccessibleName("Replace what is here?");
  await expectNoAxeViolations(page);

  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(page.getByText("Cancelled.")).toBeVisible();
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// FR-069: the live region of the status area
// ---------------------------------------------------------------------------------------

/**
 * The live region as it is built: one <output>, whose role is `status`, which is polite and
 * atomic of itself; no attribute on it says otherwise. Nothing else in the status area is a
 * live region, and neither the bar nor the feed is inside this one.
 */
async function expectLiveRegionAsBuilt(page: Page): Promise<void> {
  const region = liveStatus(page);
  await expect(region).toHaveCount(1);
  expect(
    await region.evaluate((element) => ({
      element: element.tagName.toLowerCase(),
      role: element.getAttribute("role"),
      live: element.getAttribute("aria-live"),
      atomic: element.getAttribute("aria-atomic"),
      hidden: element.getAttribute("aria-hidden"),
    })),
  ).toEqual({ element: "output", role: null, live: null, atomic: null, hidden: null });
  await expect(
    statusArea(page).locator('output, [aria-live], [role="status"], [role="alert"], [role="log"]'),
    "live regions in the status area",
  ).toHaveCount(1);
  await expect(region.getByRole("progressbar")).toHaveCount(0);
  await expect(region.getByRole("listitem")).toHaveCount(0);
  await expect(region.locator("ul, li, section")).toHaveCount(0);
}

/** No line of the feed is in a live region: the feed has lines, and nothing around them announces. */
async function expectFeedNotAnnounced(page: Page): Promise<void> {
  expect(await feedLines(page).count(), "lines in the feed").toBeGreaterThan(0);
  const announcing = await feedLines(page).evaluateAll(
    (lines) =>
      lines.filter(
        (line) => line.closest('output, [aria-live], [role="status"], [role="alert"], [role="log"]') !== null,
      ).length,
  );
  expect(announcing, "feed lines inside a live region").toBe(0);
  await expect(feed(page).locator("xpath=ancestor-or-self::output")).toHaveCount(0);
}

/** Whether the live region on the screen now is this very element. */
const isStill = (region: Locator, element: Awaited<ReturnType<Locator["elementHandle"]>>): Promise<boolean> =>
  region.evaluate((now, before) => now === before, element);

test("the status area's live region is there before any trace, says each phase as it starts and then the outcome, in the same element, and no feed line is in it", async ({
  page,
  images,
}) => {
  const played = scenarioOf("success");
  expect(played.ending).toBe("completed");
  expect(played.phases.length).toBeGreaterThan(1);
  const map = mapOf(images.map1000x800);
  const settings = await openWorkspace(page);

  // There from the start, saying that nothing has been traced: a region added together with
  // its first words would not be announced.
  await expectLiveRegionAsBuilt(page);
  await expect(liveStatus(page)).toContainText("No trace yet");
  const region = await liveStatus(page).elementHandle();

  await load(page, map);
  const model = await confirmGridAndChooseModel(page, settings);
  await expectLiveRegionAsBuilt(page);
  await noteWhatIsSaid(page);

  await startButton(page).click();
  await expect(liveStatus(page)).toContainText("Trace complete", TRACE_ENDS_WITHIN);
  await expect(progress(page)).toHaveCount(0);

  // The same element all along: each change was a change of a live region already there.
  expect(await isStill(liveStatus(page), region), "the live region is the element the page opened with").toBe(true);
  await expectLiveRegionAsBuilt(page);

  // Every phase was said by name, with its position and the model, in the order played.
  const heard = await said(page);
  const names = played.phases.map((phase) => phase.name);
  const phasesHeard = heard.map((text) => names.find((name) => text.includes(name))).filter((name) => name !== undefined);
  expect(phasesHeard.filter((name, index) => name !== phasesHeard[index - 1])).toEqual(names);
  for (const [index, phase] of played.phases.entries()) {
    const during = heard.filter((text) => text.includes(phase.name));
    for (const text of during) {
      expect(text).toContain(`Step ${index + 1} of ${phase.total}`);
      expect(text).toContain(model.name);
    }
  }
  // Then the outcome, said once, with what was placed; nothing of the phases is left in it.
  const outcome = spaced((await liveStatus(page).textContent()) ?? "");
  expect(heard.at(-1)).toBe(outcome);
  expect(outcome).toContain("Trace complete");
  expect(outcome).toMatch(/\d+ wall segments?/);
  expect(outcome).toContain(model.name);
  for (const name of names) expect(outcome).not.toContain(name);
  expect(heard.filter((text) => text.includes("Trace complete")).length, "states that say the outcome").toBeGreaterThan(0);
  expect(heard.findIndex((text) => text.includes("Trace complete"))).toBeGreaterThan(
    heard.findLastIndex((text) => names.some((name) => text.includes(name))),
  );

  // The feed has its lines, and none of them was ever in what was said.
  await expectFeedNotAnnounced(page);
  const lines = (await feedLines(page).allTextContents()).map(spaced);
  for (const line of lines) {
    expect(heard.some((text) => text.includes(line)), `said in the live region: ${line}`).toBe(false);
  }
  await expectNoAxeViolations(page);
});

test("a cancelled trace is said in the live region: that it is being cancelled, then that it was", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  const settings = await openWorkspace(page);
  await load(page, map);
  await confirmGridAndChooseModel(page, settings);
  const region = await liveStatus(page).elementHandle();
  await noteWhatIsSaid(page);

  await startButton(page).click();
  // Start trace closed the drawer, where the panel is one: Cancel trace is reached by opening it.
  await showPanel(page);
  await expect.poll(() => walls(page, map).count()).toBeGreaterThanOrEqual(1);
  await cancelButton(page).click();

  await expect(liveStatus(page)).toContainText("Trace cancelled");
  await expect(progress(page)).toHaveCount(0);
  await expect(startButton(page)).toBeVisible();
  expect(await isStill(liveStatus(page), region), "the live region is the element the page opened with").toBe(true);
  await expectLiveRegionAsBuilt(page);

  const heard = await said(page);
  const cancelling = heard.findIndex((text) => text.includes("Cancelling the trace"));
  const cancelled = heard.findIndex((text) => text.includes("Trace cancelled"));
  expect(cancelling, "said that the trace is being cancelled").toBeGreaterThanOrEqual(0);
  expect(cancelled, "said that the trace was cancelled, after that").toBeGreaterThan(cancelling);
  expect(heard.at(-1)).toBe(spaced((await liveStatus(page).textContent()) ?? ""));
  await expectFeedNotAnnounced(page);
  await expectNoAxeViolations(page);
});

// The tag is written out in full: the runner (scripts/e2e.mjs) finds the scenarios to run by
// reading the test files for them.
test(
  "a failed trace is said in the live region: the outcome and the reason, in plain language, and no feed line",
  { tag: "@scenario:failure" },
  async ({ page, images }) => {
    const played = scenarioOf("failure");
    expect(played.ending).toBe("failed");
    expect(played.reason).not.toBe("");
    const map = mapOf(images.map1000x800);
    const settings = await openWorkspace(page);
    await expectLiveRegionAsBuilt(page);
    const region = await liveStatus(page).elementHandle();

    await load(page, map);
    await confirmGridAndChooseModel(page, settings);
    await noteWhatIsSaid(page);
    await startButton(page).click();

    await expect(liveStatus(page)).toContainText("Trace failed", TRACE_ENDS_WITHIN);
    await expect(liveStatus(page)).toContainText(played.reason);
    await expect(progress(page)).toHaveCount(0);
    expect(await isStill(liveStatus(page), region), "the live region is the element the page opened with").toBe(true);
    await expectLiveRegionAsBuilt(page);

    // A phase was said before the failure; the failure and its reason arrived together, so
    // the reason is never said without the outcome, nor the outcome without it.
    const heard = await said(page);
    const firstPhase = played.phases[0]?.name ?? "";
    expect(firstPhase).not.toBe("");
    const phaseAt = heard.findIndex((text) => text.includes(firstPhase));
    const failedAt = heard.findIndex((text) => text.includes("Trace failed"));
    expect(phaseAt, `said the phase "${firstPhase}"`).toBeGreaterThanOrEqual(0);
    expect(failedAt, "said the failure, after the phase").toBeGreaterThan(phaseAt);
    for (const text of heard) {
      expect(text.includes("Trace failed"), `the outcome and the reason together in "${text}"`).toBe(
        text.includes(played.reason),
      );
    }
    expect(heard.at(-1)).toBe(spaced((await liveStatus(page).textContent()) ?? ""));
    expect(heard.some((text) => text.includes("Trace complete"))).toBe(false);

    await expectFeedNotAnnounced(page);
    const lines = (await feedLines(page).allTextContents()).map(spaced);
    for (const line of lines) {
      expect(heard.some((text) => text.includes(line)), `said in the live region: ${line}`).toBe(false);
    }
    await expectNoAxeViolations(page);
  },
);

// ---------------------------------------------------------------------------------------
// The drawer, in every state it is open or closed in (FR-095, FR-096)
// ---------------------------------------------------------------------------------------

test("the drawer passes the axe check closed and open: with no map, with a map, during a trace with Cancel trace in reach, and after the trace", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  await holdTraces(page);
  const settings = await openWorkspace(page);
  test.skip(!(await hasDrawer(page)), "at this width the panel is fixed beside the map: there is no drawer");
  const button = drawerButton(page);

  // No map: closed as the workspace opens, then opened with its button.
  await showMapColumn(page);
  await expect(chooseButton(page)).toBeVisible();
  await expectNoAxeViolations(page);
  await showPanel(page);
  await expect(stepHeader(page, "Map image")).toHaveAttribute("aria-expanded", "true");
  await expectNoAxeViolations(page);

  // A map is loaded with the drawer closed: it opens by itself, on the Grid step.
  await showMapColumn(page);
  await choose(page, chooseButton(page), map);
  await expect(drawing(page, map.name)).toBeVisible();
  await expect(button).toHaveAttribute("aria-expanded", "true");
  await expect(gridStep(page).getByText("Looking for a grid in the image")).toHaveCount(0);
  // Already open: this only waits until it has finished sliding in.
  await showPanel(page);
  await expect(stepHeader(page, "Grid")).toBeInViewport({ ratio: 1 });
  await expectNoAxeViolations(page);
  // Closed over the map: the map, its header and the zoom buttons are in reach.
  await showMapColumn(page);
  await expect(zoomInButton(page)).toBeVisible();
  await expectNoAxeViolations(page);

  // During a trace: Start trace closes the drawer, and the map and the status area are seen.
  await confirmGridAndChooseModel(page, settings);
  await startButton(page).click();
  await expect(button).toHaveAttribute("aria-expanded", "false");
  await showMapColumn(page);
  await expectHeld(page, map);
  await expect(progress(page)).toBeInViewport();
  await expectNoAxeViolations(page);
  // Opened again, it reaches Cancel trace.
  await showPanel(page);
  await expect(cancelButton(page)).toBeVisible();
  await expect(cancelButton(page)).toBeInViewport({ ratio: 1 });
  await expect(progress(page)).toBeVisible();
  await expectNoAxeViolations(page);
  // And closed again with the keyboard, the trace still running.
  await page.keyboard.press("Escape");
  await expect(button).toHaveAttribute("aria-expanded", "false");
  await expect(button).toBeFocused();

  // After the trace: the drawer opens by itself on the Export step; then it is closed.
  await releaseToTheEnd(page);
  await expect(button).toHaveAttribute("aria-expanded", "true");
  await showPanel(page);
  await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true");
  await expect(exportStep(page).getByRole("button", { name: "Download Universal VTT file" })).toBeVisible();
  await expectNoAxeViolations(page);
  await showMapColumn(page);
  await expect(liveStatus(page)).toContainText("Trace complete");
  await expect(feedLines(page)).not.toHaveCount(0);
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// The steps of the panel while a trace runs (FR-019, FR-034)
// ---------------------------------------------------------------------------------------

test("while a trace runs, each step of the panel passes the axe check: Cancel trace and the locked list, the locked grid, the locked map, and the Export step that waits", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  await holdTraces(page);
  const settings = await openWorkspace(page);
  await load(page, map);
  await confirmGridAndChooseModel(page, settings);

  await startButton(page).click();
  await expectHeld(page, map);
  // Start trace closed the drawer, where the panel is one: the steps are read by opening it.
  await showPanel(page);

  // The Model step: Cancel trace where Start trace was, and the list locked, with the reason.
  await expect(cancelButton(page)).toBeVisible();
  await expect(startButton(page)).toHaveCount(0);
  await expect(modelStep(page).getByRole("radiogroup")).toHaveAttribute("aria-disabled", "true");
  await expect(modelStep(page).getByRole("radiogroup")).toHaveAccessibleDescription(/while a trace is running/i);
  await expectNoAxeViolations(page);

  await open(page, "Grid");
  await expect(gridStep(page).getByRole("textbox", { name: "Columns" })).toBeDisabled();
  await expect(gridStep(page)).toContainText("The grid cannot be changed while a trace is running.");
  await expectNoAxeViolations(page);

  await open(page, "Export");
  await expect(exportStep(page)).toContainText("A trace is running. The download appears here when the trace ends.");
  await expect(stepHeader(page, "Export")).toContainText("After the trace");
  await expectNoAxeViolations(page);

  await open(page, "Map image");
  await expect(panel(page).getByRole("button", { name: "Replace image" })).toHaveAttribute("aria-disabled", "true");
  await expect(panel(page)).toContainText("The map cannot be replaced while a trace is running.");
  await expectNoAxeViolations(page);

  // Running through all of that, and then to its end.
  await expect(progress(page)).toBeVisible();
  await expect(liveStatus(page)).not.toContainText("Trace complete");
  await releaseToTheEnd(page);
  await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true");
});

// ---------------------------------------------------------------------------------------
// The zoom (FR-009)
// ---------------------------------------------------------------------------------------

test("the map passes the axe check fitted, zoomed in, and at its largest zoom, and each zoom button that is unavailable says why", async ({
  page,
  images,
}) => {
  // Larger than any map area of these windows: fitted, it is shown smaller than it is.
  const map = mapOf(images.map2800x2100);
  await openWorkspace(page);
  await load(page, map);
  // The zoom buttons are in the map column: the drawer the loaded map opened is closed first.
  await showMapColumn(page);

  // Fitted: there is nothing to zoom out to, and the button says so.
  await expect(fitButton(page)).toHaveAccessibleName(FITTED_NAME);
  await expect(fitButton(page)).toHaveText("Fit");
  await expect(zoomOutButton(page)).toHaveAttribute("aria-disabled", "true");
  await expect(zoomOutButton(page)).toHaveAccessibleDescription("The whole map is shown.");
  await expect(zoomInButton(page)).not.toHaveAttribute("aria-disabled", "true");
  await expectNoAxeViolations(page);

  // Zoomed in by one step: the middle button states the zoom, and both others are available.
  await zoomInButton(page).click();
  await expect(fitButton(page)).toHaveAccessibleName(ZOOMED_NAME);
  await expect(fitButton(page)).toHaveText(/^[\d,]+%$/);
  await expect(zoomOutButton(page)).not.toHaveAttribute("aria-disabled", "true");
  await expect(zoomOutButton(page)).toHaveAccessibleDescription("");
  await expect(zoomInButton(page)).not.toHaveAttribute("aria-disabled", "true");
  await expectNoAxeViolations(page);

  // To the largest zoom: Zoom in is unavailable there, and says why.
  for (let presses = 0; (await zoomInButton(page).getAttribute("aria-disabled")) !== "true"; presses += 1) {
    expect(presses, "presses of Zoom in before the largest zoom").toBeLessThan(MOST_PRESSES);
    const stated = (await fitButton(page).textContent()) ?? "";
    await zoomInButton(page).click();
    await expect(fitButton(page)).not.toHaveText(stated);
  }
  await expect(zoomInButton(page)).toHaveAccessibleDescription("The map is at its largest zoom.");
  await expect(zoomOutButton(page)).not.toHaveAttribute("aria-disabled", "true");
  await expect(fitButton(page)).toHaveAccessibleName(ZOOMED_NAME);
  await expectNoAxeViolations(page);

  // Back to the whole map in one press: as it was.
  await fitButton(page).click();
  await expect(fitButton(page)).toHaveAccessibleName(FITTED_NAME);
  await expect(zoomOutButton(page)).toHaveAttribute("aria-disabled", "true");
  await expect(zoomInButton(page)).toHaveAccessibleDescription("");
  await expectNoAxeViolations(page);
});
