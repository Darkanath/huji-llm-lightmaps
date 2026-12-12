// User Story 8, acceptance scenario 1, through nginx (T113; FR-067, SC-011): the whole flow,
// from the file picker to the download, with the keyboard alone. Every test here runs at
// both widths and in both themes, since it carries no tag.
//
// Nothing below clicks, fills, checks or focuses: a control is reached with Tab, Shift+Tab
// or the arrow keys, is seen to have the focus, and is then used with Enter, Space or typed
// text. The one act that is not a key is giving the file to the browser's own picker, which
// a test cannot type into; the picker itself is opened with Enter (FR-067).
//
// After every key that moves the focus or acts, the focused control is checked: it is a
// control and not the page itself, it is in view, nothing lies over it, and the focus ring
// of the design system is drawn round it and is not cut by anything that clips. The ring's
// width is read from the page's own token, never written here.
//
// Each of the three confirmations is dismissed with Escape, refused with Enter on the answer
// that loses nothing, and accepted by going to the other answer with Tab; Tab is seen to
// stay between the two answers, and the focus to return to the control that asked.
//
// Below the layout's switch width the panel is a drawer (FR-095, FR-096): it opens by itself
// with the focus on the open step's header, and Start trace closes it and leaves the focus
// on its button. The tests follow the focus there and say which layout they expect by
// asking the page (`hasDrawer`), never by a width. Reaching Cancel trace during a trace and
// the zoom keys are us8-layout.spec.ts's.
import type { JSHandle, Locator, Page } from "@playwright/test";

import type { Settings } from "../../src/contract/generated/api";
import { expect, test } from "../fixtures/images";
import {
  chooseButton,
  drawerButton,
  drawing,
  hasDrawer,
  mapHeader,
  mapOf,
  openWorkspace,
  panel,
  stepHeader,
  type GivenFile,
  type GivenMap,
} from "../support/workspace";

/** The columns every story confirms on the 1000 × 800 image: 100 px cells that fill it. */
const COLUMNS = "10";
/** What the field holds after "2" and then "0" are typed over it: a grid that fills it too. */
const OTHER_COLUMNS = "20";

/** More presses of Tab than the screen has stops: a search that goes on longer is lost. */
const MOST_STOPS = 60;

/** How long a focus that has just moved may take to come to rest (a scroll, the drawer). */
const SETTLE_MS = 3_000;

// ---------------------------------------------------------------------------------------
// The parts of the screen
// ---------------------------------------------------------------------------------------

const mapStep = (page: Page) => panel(page).getByRole("region", { name: "Map image" });
const gridStep = (page: Page) => panel(page).getByRole("region", { name: "Grid" });
const modelStep = (page: Page) => panel(page).getByRole("region", { name: "Model", exact: true });
const exportStep = (page: Page) => panel(page).getByRole("region", { name: "Export" });
const replaceButton = (page: Page) => mapStep(page).getByRole("button", { name: "Replace image" });
const columnsField = (page: Page) => gridStep(page).getByRole("textbox", { name: "Columns" });
const confirmButton = (page: Page) => gridStep(page).getByRole("button", { name: "Confirm grid" });
const models = (page: Page) => modelStep(page).getByRole("radiogroup").getByRole("radio");
const toolCallsBox = (page: Page) => modelStep(page).getByRole("checkbox", { name: /Show tool calls/ });
const startButton = (page: Page) => modelStep(page).getByRole("button", { name: "Start trace" });
const cancelButton = (page: Page) => modelStep(page).getByRole("button", { name: "Cancel trace" });
const downloadButton = (page: Page) => exportStep(page).getByRole("button", { name: "Download Universal VTT file" });
const traceAgainButton = (page: Page) =>
  exportStep(page).getByRole("button", { name: "Trace again with another model" });
const statusArea = (page: Page) => page.getByRole("region", { name: "Trace status" });
const liveStatus = (page: Page) => statusArea(page).getByRole("status");
const dialog = (page: Page) => page.getByRole("dialog");
const answer = (page: Page, label: string) => dialog(page).getByRole("button", { name: label, exact: true });
const geometry = (page: Page, map: GivenMap) => drawing(page, map.name).locator('[data-layer="geometry"] [data-shape]');

// ---------------------------------------------------------------------------------------
// The focused control and its ring
// ---------------------------------------------------------------------------------------

/** Whether the focus is on the control, or on one of them when the locator is of several. */
function isFocused(control: Locator): Promise<boolean> {
  return control.evaluateAll((elements) => elements.some((element) => element === document.activeElement));
}

/** The focus is on no control: on the page itself, as it is between the last stop and the first. */
function focusOnPageItself(page: Page): Promise<boolean> {
  return page.evaluate(() => document.activeElement === null || document.activeElement === document.body);
}

/** Where the panel is a drawer, it has finished sliding: what is in it is where it stays. */
async function drawerAtRest(page: Page): Promise<void> {
  await page
    .locator('[data-layout="drawer"] aside')
    .evaluateAll((drawers) =>
      Promise.all(drawers.flatMap((drawer) => drawer.getAnimations()).map((motion) => motion.finished.catch(() => undefined))),
    );
}

/**
 * What is wrong with the focus as the page stands, in words; nothing when it is as FR-067
 * asks. The ring is the outline of the focused control, or of the row that holds it where
 * the design system draws it there (the list of models).
 */
function focusProblems(page: Page): Promise<{ control: string; problems: string[] }> {
  return page.evaluate(() => {
    const active = document.activeElement;
    if (!(active instanceof HTMLElement) || active === document.body) {
      return { control: "(none)", problems: ["no control has the focus: it is on the page itself"] };
    }
    const named =
      active.getAttribute("aria-label") ??
      (active instanceof HTMLInputElement ? active.labels?.[0]?.textContent : null) ??
      active.textContent ??
      "";
    const control = `<${active.tagName.toLowerCase()}> “${named.trim().replace(/\s+/g, " ").slice(0, 60)}”`;
    const problems: string[] = [];

    // The ring: an outline that is drawn, at least as wide as the token says, in a colour
    // that is not clear.
    const tokenWidth = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--focus-ring-width"));
    if (!(tokenWidth > 0)) problems.push("the page has no --focus-ring-width token");
    const drawsRing = (element: Element | null): element is HTMLElement => {
      if (!(element instanceof HTMLElement)) return false;
      const style = getComputedStyle(element);
      return style.outlineStyle !== "none" && parseFloat(style.outlineWidth) > 0;
    };
    const owner = [active, active.closest("label")].find(drawsRing);
    if (owner === undefined) {
      problems.push("no focus ring is drawn: neither the control nor its row has an outline");
      return { control, problems };
    }
    const style = getComputedStyle(owner);
    const width = parseFloat(style.outlineWidth);
    if (width < tokenWidth) problems.push(`the ring is ${width}px wide, narrower than the token's ${tokenWidth}px`);
    // Clear is an alpha of nothing, in either way a computed colour is written.
    if (/^rgba\(.*,\s*0\)$|\/\s*0\)$/.test(style.outlineColor)) {
      problems.push(`the ring's colour is clear: ${style.outlineColor}`);
    }
    if (style.visibility !== "visible" || parseFloat(style.opacity) === 0) problems.push("the control is not shown");

    // In view: the control and the ring round it, inside the window.
    const box = owner.getBoundingClientRect();
    if (box.width === 0 || box.height === 0) problems.push("the control has no size");
    const reach = Math.max(0, parseFloat(style.outlineOffset) + width);
    const ring = { left: box.left - reach, top: box.top - reach, right: box.right + reach, bottom: box.bottom + reach };
    const SLACK = 0.5;
    const outside = (edge: { left: number; top: number; right: number; bottom: number }) =>
      ring.left < edge.left - SLACK ||
      ring.top < edge.top - SLACK ||
      ring.right > edge.right + SLACK ||
      ring.bottom > edge.bottom + SLACK;
    if (outside({ left: 0, top: 0, right: window.innerWidth, bottom: window.innerHeight })) {
      problems.push(
        `the ring is not wholly in the window: ${JSON.stringify(ring)} in ${window.innerWidth} × ${window.innerHeight}`,
      );
    }

    // Not cut: everything above it that clips leaves the whole ring inside. A dialog is
    // drawn over the page, so nothing above the dialog clips what is in it.
    for (let above = owner.parentElement; above !== null; above = above.parentElement) {
      const clips = getComputedStyle(above);
      if ([clips.overflowX, clips.overflowY].some((overflow) => overflow !== "visible")) {
        const edge = above.getBoundingClientRect();
        const inner = {
          left: edge.left + above.clientLeft,
          top: edge.top + above.clientTop,
          right: edge.left + above.clientLeft + above.clientWidth,
          bottom: edge.top + above.clientTop + above.clientHeight,
        };
        if (outside(inner)) {
          problems.push(
            `the ring is cut by <${above.tagName.toLowerCase()} class="${above.className}">: ` +
              `${JSON.stringify(ring)} in ${JSON.stringify(inner)}`,
          );
        }
      }
      if (above instanceof HTMLDialogElement) break;
    }

    // Not covered: what is at the control's middle is the control, or part of it or of its row.
    const top = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
    if (top === null || !(owner.contains(top) || active.contains(top))) {
      problems.push(`the control is covered by <${top?.tagName.toLowerCase() ?? "nothing"} class="${top?.getAttribute("class") ?? ""}">`);
    }
    return { control, problems };
  });
}

/** The focus is on a control that is in view, uncovered, with the whole focus ring round it. */
async function expectFocusMarked(page: Page, after: string): Promise<void> {
  await drawerAtRest(page);
  await expect(async () => {
    const { control, problems } = await focusProblems(page);
    expect(problems, `the focus ${after}, on ${control}`).toEqual([]);
  }).toPass({ timeout: SETTLE_MS });
}

/** The focus is on this control, and marked. */
async function expectFocusOn(page: Page, control: Locator, after: string, timeout?: number): Promise<void> {
  await expect(control, `the focus ${after}`).toBeFocused(timeout === undefined ? {} : { timeout });
  await expectFocusMarked(page, after);
}

/** Presses one key and checks the focus after it. */
async function press(page: Page, key: string): Promise<void> {
  await page.keyboard.press(key);
  await expectFocusMarked(page, `after ${key}`);
}

/**
 * Moves the focus to the control with Tab alone (Shift+Tab when `backwards`), checking the
 * mark at every stop on the way. Past the last stop the focus may leave the page once, for
 * the browser's own controls, and comes back at the first.
 */
async function tabTo(page: Page, control: Locator, what: string, { backwards = false } = {}): Promise<void> {
  const key = backwards ? "Shift+Tab" : "Tab";
  let leftPage = 0;
  for (let presses = 0; presses < MOST_STOPS && !(await isFocused(control)); presses += 1) {
    await page.keyboard.press(key);
    if (await focusOnPageItself(page)) leftPage += 1;
    else await expectFocusMarked(page, `after ${key}, on the way to ${what}`);
  }
  expect(leftPage, `times the focus was on no control on the way to ${what}`).toBeLessThanOrEqual(1);
  await expect.poll(() => isFocused(control), { message: `${what} is reached with ${key}` }).toBe(true);
  await expectFocusMarked(page, `on ${what}`);
}

/** Opens the browser's picker with Enter on the focused button, and gives it the file. */
async function chooseWithEnter(page: Page, file: GivenFile): Promise<void> {
  const chooser = page.waitForEvent("filechooser");
  await page.keyboard.press("Enter");
  await (await chooser).setFiles(file);
}

// ---------------------------------------------------------------------------------------
// The flow, step by step, with keys
// ---------------------------------------------------------------------------------------

/** From the open workspace: the picker, the file, and the Grid step open with the focus on its header. */
async function loadByKeyboard(page: Page, map: GivenMap): Promise<void> {
  await tabTo(page, chooseButton(page), "Choose an image");
  await chooseWithEnter(page, map);
  await expect(drawing(page, map.name)).toBeVisible();
  // The button is gone with the drop zone: the focus is on the step that opened, in the
  // drawer where the panel is one (FR-096).
  await expect(stepHeader(page, "Grid")).toHaveAttribute("aria-expanded", "true");
  await expectFocusOn(page, stepHeader(page, "Grid"), "after the map loaded");
  if (await hasDrawer(page)) await expect(drawerButton(page)).toHaveAttribute("aria-expanded", "true");
}

/** Types the columns over what the field holds and confirms: the Model step opens. */
async function confirmGridByKeyboard(page: Page): Promise<void> {
  await expect(gridStep(page).getByText("Looking for a grid in the image")).toHaveCount(0);
  await tabTo(page, columnsField(page), "the columns field");
  await page.keyboard.press("ControlOrMeta+a");
  await page.keyboard.type(COLUMNS);
  await expect(columnsField(page)).toHaveValue(COLUMNS);
  await expectFocusOn(page, columnsField(page), "after typing the columns");

  await tabTo(page, confirmButton(page), "Confirm grid");
  await page.keyboard.press("Enter");
  await expect(stepHeader(page, "Grid")).toContainText("· confirmed");
  await expect(stepHeader(page, "Model")).toHaveAttribute("aria-expanded", "true");
  // Confirm grid is gone with its step: the focus is on the step that opened.
  await expectFocusOn(page, stepHeader(page, "Model"), "after the grid was confirmed");
}

/** Goes into the list of models with Tab and to the first model that can be used with the arrows. */
async function chooseModelByKeyboard(page: Page, settings: Settings): Promise<void> {
  const model = settings.providers.find((provider) => provider.key_present)?.models[0];
  if (model === undefined) throw new Error("The settings offer no model of a provider with a key.");
  const wanted = modelStep(page).getByRole("radiogroup").getByRole("radio", { name: model.name });

  // One stop for the whole list (the selected model, or the first that can be).
  await tabTo(page, models(page), "the list of models");
  const count = await models(page).count();
  for (let moves = 0; moves < count && !(await isFocused(wanted)); moves += 1) await press(page, "ArrowDown");
  await expectFocusOn(page, wanted, "on the model");
  // An arrow selects as it moves; a model the focus arrived on with Tab is selected with Space.
  if (!(await wanted.isChecked())) await press(page, "Space");
  await expect(wanted).toBeChecked();
  await expect(stepHeader(page, "Model")).toContainText(model.name);
}

/**
 * Enter on Start trace, answered as given if a question is asked, and the trace to its end.
 * While it runs the focus is on Cancel trace beside a fixed panel, and on the drawer's
 * button where Start trace closed the drawer; when it ends the Export step opens, with the
 * focus on its header.
 */
async function runTraceByKeyboard(page: Page, start: () => Promise<void>): Promise<void> {
  await start();
  if (await hasDrawer(page)) {
    await expect(drawerButton(page)).toHaveAttribute("aria-expanded", "false");
    await expectFocusOn(page, drawerButton(page), "after Start trace closed the drawer");
  } else {
    await expectFocusOn(page, cancelButton(page), "while the trace runs");
  }
  await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true", { timeout: 15_000 });
  await expect(liveStatus(page)).toContainText("Trace complete");
  await expectFocusOn(page, stepHeader(page, "Export"), "after the trace ended");
}

/** The whole way to a result that is not downloaded, by keys: the Export step is open. */
async function traceByKeyboard(page: Page, map: GivenMap): Promise<Settings> {
  const settings = await openWorkspace(page);
  await loadByKeyboard(page, map);
  await confirmGridByKeyboard(page);
  await chooseModelByKeyboard(page, settings);
  await tabTo(page, startButton(page), "Start trace");
  await runTraceByKeyboard(page, () => page.keyboard.press("Enter"));
  expect(await geometry(page, map).count()).toBeGreaterThan(0);
  return settings;
}

/** Goes to a step's header and opens the step with Enter; the focus stays on the header. */
async function openStepByKeyboard(page: Page, title: string, { backwards = false } = {}): Promise<void> {
  await tabTo(page, stepHeader(page, title), `the header of the ${title} step`, { backwards });
  await page.keyboard.press("Enter");
  await expect(stepHeader(page, title)).toHaveAttribute("aria-expanded", "true");
  await expectFocusOn(page, stepHeader(page, title), `after the ${title} step opened`);
}

/** The name the backend gives the export of a map of this name. */
const exportNameOf = (mapName: string): string => `${mapName.replace(/\.[^.]*$/, "")}.dd2vtt`;

// ---------------------------------------------------------------------------------------
// A confirmation, with keys
// ---------------------------------------------------------------------------------------

/** A question: its title, the answer that goes on, the answer that loses nothing. */
type Question = { readonly title: string; readonly yes: string; readonly no: string };

const START: Question = { title: "Start a new trace?", yes: "Start a new trace", no: "Keep this result" };
const CHANGE: Question = { title: "Change the grid?", yes: "Change the grid", no: "Keep this grid" };
const REPLACE: Question = { title: "Replace the map?", yes: "Replace the map", no: "Keep this map" };

/** The question is on the screen, and the focus is on the answer that loses nothing. */
async function expectAsked(page: Page, question: Question): Promise<void> {
  await expect(dialog(page)).toBeVisible();
  await expect(dialog(page)).toHaveAccessibleName(question.title);
  await expectFocusOn(page, answer(page, question.no), `when “${question.title}” is asked`);
}

/** The question is gone, and the focus is back on the control that raised it. */
async function expectAnswered(page: Page, opener: Locator, how: string): Promise<void> {
  await expect(dialog(page)).toHaveCount(0);
  await expectFocusOn(page, opener, `after the question was ${how}`);
}

/** Tab and Shift+Tab go between the two answers and nowhere else, in both directions. */
async function expectTabStaysInside(page: Page, question: Question): Promise<void> {
  for (const [key, lands] of [
    ["Tab", question.yes],
    ["Tab", question.no],
    ["Shift+Tab", question.yes],
    ["Shift+Tab", question.no],
  ] as const) {
    await page.keyboard.press(key);
    await expectFocusOn(page, answer(page, lands), `after ${key} in “${question.title}”`);
  }
}

/**
 * The question is raised three times by `raise`, from `opener`, which has the focus:
 * dismissed with Escape, refused with Enter on the answer the focus starts on, and, after
 * `unchanged` has held both times, accepted with Tab and Enter.
 */
async function dismissRefuseAccept(
  page: Page,
  question: Question,
  opener: Locator,
  raise: () => Promise<void>,
  unchanged: () => Promise<void>,
): Promise<void> {
  await raise();
  await expectAsked(page, question);
  await page.keyboard.press("Escape");
  await expectAnswered(page, opener, "dismissed with Escape");
  await unchanged();

  await raise();
  await expectAsked(page, question);
  await expectTabStaysInside(page, question);
  await page.keyboard.press("Enter");
  await expectAnswered(page, opener, `answered “${question.no}” with Enter`);
  await unchanged();

  await raise();
  await expectAsked(page, question);
  await page.keyboard.press("Tab");
  await expectFocusOn(page, answer(page, question.yes), `after Tab in “${question.title}”`);
  await page.keyboard.press("Enter");
  await expect(dialog(page)).toHaveCount(0);
}

// ---------------------------------------------------------------------------------------
// Acceptance scenario 1: the whole flow
// ---------------------------------------------------------------------------------------

test("us8-keyboard: the whole flow, from the file picker to the download, is completed with keys alone, and after every step the focused control is in view with its focus ring", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  const settings = await openWorkspace(page);

  await loadByKeyboard(page, map);
  await confirmGridByKeyboard(page);
  await chooseModelByKeyboard(page, settings);

  // The checkbox on the way is worked with Space, and left as it was.
  await tabTo(page, toolCallsBox(page), "the tool calls checkbox");
  const shown = await toolCallsBox(page).isChecked();
  await press(page, "Space");
  await expect(toolCallsBox(page)).toBeChecked({ checked: !shown });
  await press(page, "Space");
  await expect(toolCallsBox(page)).toBeChecked({ checked: shown });

  await tabTo(page, startButton(page), "Start trace");
  await runTraceByKeyboard(page, () => page.keyboard.press("Enter"));
  await expect(dialog(page)).toHaveCount(0);
  expect(await geometry(page, map).count()).toBeGreaterThan(0);

  await tabTo(page, downloadButton(page), "the download button");
  const saving = page.waitForEvent("download");
  await page.keyboard.press("Enter");
  const saved = await saving;
  expect(saved.suggestedFilename()).toBe(exportNameOf(map.name));
  expect(await saved.failure()).toBeNull();
  await expect(stepHeader(page, "Export")).toContainText("Downloaded");
  await expectFocusOn(page, downloadButton(page), "after the download");
});

// ---------------------------------------------------------------------------------------
// Acceptance scenario 1: the confirmations
// ---------------------------------------------------------------------------------------

test("us8-keyboard: the question before a new trace is dismissed with Escape, refused and accepted with Tab and Enter, and the focus returns to Start trace", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  await traceByKeyboard(page, map);
  const items = await geometry(page, map).count();

  // The Model step's header is the stop before the Export step's.
  await openStepByKeyboard(page, "Model", { backwards: true });
  await tabTo(page, startButton(page), "Start trace");

  // The third answer starts the trace, which is followed to its end as the first was.
  await runTraceByKeyboard(page, () =>
    dismissRefuseAccept(
      page,
      START,
      startButton(page),
      () => page.keyboard.press("Enter"),
      async () => {
        await expect(startButton(page)).toBeVisible();
        await expect(geometry(page, map)).toHaveCount(items);
        await expect(stepHeader(page, "Export")).toContainText("Ready");
      },
    ),
  );
  await expect(geometry(page, map)).toHaveCount(items);
});

test("us8-keyboard: the question before a confirmed grid is changed is dismissed with Escape, refused and accepted with Tab and Enter, and the focus returns to the columns field", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  await traceByKeyboard(page, map);
  const items = await geometry(page, map).count();

  await openStepByKeyboard(page, "Grid", { backwards: true });
  await tabTo(page, columnsField(page), "the columns field");
  await expect(columnsField(page)).toHaveValue(COLUMNS);

  // The first key typed over the confirmed number raises the question.
  await dismissRefuseAccept(
    page,
    CHANGE,
    columnsField(page),
    async () => {
      await page.keyboard.press("ControlOrMeta+a");
      await page.keyboard.type(OTHER_COLUMNS.slice(0, 1));
    },
    async () => {
      await expect(columnsField(page)).toHaveValue(COLUMNS);
      await expect(stepHeader(page, "Grid")).toContainText("· confirmed");
      await expect(geometry(page, map)).toHaveCount(items);
    },
  );

  // Accepted: the key that asked is in the field, the focus is there, and typing goes on.
  await expectFocusOn(page, columnsField(page), "after the question was answered “Change the grid”");
  await expect(columnsField(page)).toHaveValue(OTHER_COLUMNS.slice(0, 1));
  // The caret is after it, where the user left it, not before.
  expect(
    await columnsField(page).evaluate((field: HTMLInputElement) => [field.selectionStart, field.selectionEnd]),
    "the caret in the columns field after the question",
  ).toEqual([1, 1]);
  await page.keyboard.type(OTHER_COLUMNS.slice(1));
  await expect(dialog(page)).toHaveCount(0);
  await expect(columnsField(page)).toHaveValue(OTHER_COLUMNS);
  await expect(stepHeader(page, "Grid")).toContainText("· not confirmed");
  await expect(geometry(page, map)).toHaveCount(0);
  await expectFocusOn(page, columnsField(page), "after typing the new columns");
});

test("us8-keyboard: the question before the map is replaced is dismissed with Escape, refused and accepted with Tab and Enter, and the focus returns to Replace image", async ({
  page,
  images,
}) => {
  const first = mapOf(images.map1000x800);
  const second = mapOf(images.map2000x1500);
  await traceByKeyboard(page, first);
  const items = await geometry(page, first).count();

  await openStepByKeyboard(page, "Map image", { backwards: true });
  await tabTo(page, replaceButton(page), "Replace image");

  await dismissRefuseAccept(
    page,
    REPLACE,
    replaceButton(page),
    () => chooseWithEnter(page, second),
    async () => {
      await expect(drawing(page, first.name)).toBeVisible();
      await expect(geometry(page, first)).toHaveCount(items);
    },
  );

  // Accepted: the second map is loaded, and the focus is on the step that opened for it.
  await expect(drawing(page, second.name)).toBeVisible();
  await expect(drawing(page, first.name)).toHaveCount(0);
  await expect(stepHeader(page, "Grid")).toHaveAttribute("aria-expanded", "true");
  await expectFocusOn(page, stepHeader(page, "Grid"), "after the map was replaced");
});

// ---------------------------------------------------------------------------------------
// The name of the file, in full
// ---------------------------------------------------------------------------------------

test("us8-keyboard: a file name too long for one line is read in full by opening the Map image step with keys: nothing of it is cut", async ({
  page,
  images,
}) => {
  await openWorkspace(page);
  // Longer than the panel is wide, as in us1-load-map.spec.ts, where the header shortens it.
  const map = mapOf(
    images.map1000x800,
    "The sunken temple of the tide mother, lower crypt and flooded vaults, north wing.png",
  );
  await loadByKeyboard(page, map);

  // The Map image step's header is the stop before the Grid step's.
  await openStepByKeyboard(page, "Map image", { backwards: true });

  const name = mapStep(page).getByText(map.name, { exact: true });
  await expect(name).toBeVisible();
  await expect(name).toHaveText(map.name);
  await expect(name).toBeInViewport({ ratio: 1 });
  const shape = await name.evaluate((element) => {
    const box = element.getBoundingClientRect();
    const within = element.closest("aside")?.getBoundingClientRect();
    return {
      cutAcross: element.scrollWidth > element.clientWidth,
      cutDown: element.scrollHeight > element.clientHeight,
      shortened: getComputedStyle(element).textOverflow !== "clip",
      insidePanel: within !== undefined && box.left >= within.left && box.right <= within.right,
    };
  });
  expect(shape, "the name in the body of the Map image step").toEqual({
    cutAcross: false,
    cutDown: false,
    shortened: false,
    insidePanel: true,
  });
  // The rest of the step is still within reach beneath the longer name.
  await tabTo(page, replaceButton(page), "Replace image");
});

// ---------------------------------------------------------------------------------------
// Every stop of the screen
// ---------------------------------------------------------------------------------------

test("us8-keyboard: with a result on the screen, Tab goes once round every control, each in view with its focus ring, and is held nowhere", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  await traceByKeyboard(page, map);
  const drawer = await hasDrawer(page);

  // From the first stop of the panel, so that the whole panel is passed before the focus
  // goes to the top bar and the map column, where it closes the drawer behind it.
  await tabTo(page, stepHeader(page, "Map image"), "the header of the Map image step", { backwards: true });

  const banner = page.getByRole("banner");
  const awaited: [what: string, control: Locator][] = [
    ["the header of the Grid step", stepHeader(page, "Grid")],
    ["the header of the Model step", stepHeader(page, "Model")],
    ["the header of the Export step", stepHeader(page, "Export")],
    ["the download button", downloadButton(page)],
    ["Trace again with another model", traceAgainButton(page)],
    ["the theme switch", banner.getByRole("switch", { name: "Dark theme" })],
    ...(drawer ? ([["the drawer's button", drawerButton(page)]] as [string, Locator][]) : []),
    ["Zoom out", mapHeader(page).getByRole("button", { name: "Zoom out" })],
    ["the fit button", mapHeader(page).getByRole("button", { name: /^Fit the whole map/ })],
    ["Zoom in", mapHeader(page).getByRole("button", { name: "Zoom in" })],
    ["the Grid switch", mapHeader(page).getByRole("switch", { name: "Grid" })],
    ["the Traced geometry switch", mapHeader(page).getByRole("switch", { name: "Traced geometry" })],
    ["the map", page.getByRole("group", { name: "Map view" })],
    ["the thinking feed", page.getByRole("region", { name: "Model thinking" })],
  ];

  const stops: JSHandle[] = [await page.evaluateHandle(() => document.activeElement)];
  let leftPage = 0;
  for (let presses = 0; presses < MOST_STOPS; presses += 1) {
    await page.keyboard.press("Tab");
    if (await focusOnPageItself(page)) {
      // Past the last stop, on the browser's own controls: once in a round, no more.
      leftPage += 1;
      if (leftPage > 1) break;
      continue;
    }
    // Round: the focus is on a stop it has been on.
    if (await page.evaluate((been) => been.includes(document.activeElement), stops)) break;
    stops.push(await page.evaluateHandle(() => document.activeElement));
    await expectFocusMarked(page, `at stop ${stops.length} of the round`);
    for (const entry of [...awaited]) {
      if (await isFocused(entry[1])) awaited.splice(awaited.indexOf(entry), 1);
    }
  }

  expect(
    awaited.map(([what]) => what),
    "controls the round did not stop on",
  ).toEqual([]);
  // The round came back to where it began, or to the first stop of the page where the
  // drawer closed behind it: it did not run out of presses inside something.
  expect(stops.length).toBeLessThan(MOST_STOPS);
  if (drawer) await expect(drawerButton(page)).toHaveAttribute("aria-expanded", "false");
});
