// User Story 8, through nginx (T114): acceptance scenarios 2, 4 and 5 of spec.md, with the
// stand-in in its successful scenario. Every test runs at both widths and in both themes;
// which layout a window is in is asked of the page (`hasDrawer`), never worked out from a
// width written here.
//
// Scenario 2, nothing cut off or overlapped: one test goes through the flow and measures the
// screen in each of its states (the empty workspace; a map loaded, the Grid step open; the
// grid confirmed, the Model step open; a trace running; the trace ended, the Export step
// open; a confirmation open). The measuring is one look at the page, taken in the page
// itself so that a running trace cannot move things between two boxes. It asks, of
// everything in the top bar, the map column, the panel and the dialog:
//
//   - that its box is inside the window sideways, and inside every box that would clip it;
//   - that what it holds fits in it, where it is not cut short on purpose (an ellipsis);
//   - that boxes laid out side by side or one beneath the other do not run into each other;
//   - that each control is the thing under its own middle point, so nothing lies over it.
//
// The one overlap allowed is the spec's own: below the switch width the open drawer lies
// over the map column. There the top bar must be one line, and in no state, at either width,
// may the page be wider than the window or be scrolled sideways. A watcher put into the
// page before it loads notes any sideways scroll in between the looks too, such as while
// the drawer slides in by itself.
//
// Scenario 5 and FR-095, FR-096, the drawer: the map column takes the full width, the panel
// lies over it and is opened and closed with the button of the top bar, by pointer and by
// keyboard; it opens by itself after a map is loaded and after a trace ends; Start trace
// closes it, and opened again during the trace it reaches Cancel trace.
//
// Scenario 4 and FR-009, the zoom: in, out, back to the whole map, from the fitted view up
// to the largest zoom of the Settings; moving a map larger than its area with the arrow
// keys, by dragging and with the wheel, never beyond its edges; and the grid and the traced
// geometry staying on the image wherever it is.
import type { ElementHandle, Locator, Page } from "@playwright/test";

import type { Settings } from "../../src/contract/generated/api";
import { expect, test } from "../fixtures/images";
import {
  choose,
  chooseButton,
  drawerButton,
  drawerOpen,
  drawing,
  hasDrawer,
  mapArea,
  mapHeader,
  mapOf,
  openWorkspace,
  panel,
  providerIndicators,
  showMapColumn,
  showPanel,
  simulatedMarker,
  stepHeader,
  type GivenMap,
} from "../support/workspace";

/** How far two measured boxes may disagree before it counts: the rounding of a pixel. */
const TOLERANCE_PX = 1;

/** The most presses of a zoom button or an arrow key a loop here makes before giving up. */
const MOST_PRESSES = 60;

/** The room, in screen pixels, the map must have beyond its area before it is moved. */
const ROOM_PX = 200;

// ---------------------------------------------------------------------------------------
// The parts of the screen
// ---------------------------------------------------------------------------------------

const topBar = (page: Page) => page.getByRole("banner");
const mapColumn = (page: Page) => page.getByRole("main");
const legend = (page: Page) => page.getByRole("region", { name: "Legend" });
const statusArea = (page: Page) => page.getByRole("region", { name: "Trace status" });
const liveStatus = (page: Page) => statusArea(page).getByRole("status");
const progress = (page: Page) => statusArea(page).getByRole("progressbar", { name: "Trace progress" });
const dialog = (page: Page) => page.getByRole("dialog");
const gridStep = (page: Page) => panel(page).getByRole("region", { name: "Grid" });
const modelStep = (page: Page) => panel(page).getByRole("region", { name: "Model", exact: true });
const startButton = (page: Page) => modelStep(page).getByRole("button", { name: "Start trace" });
const cancelButton = (page: Page) => modelStep(page).getByRole("button", { name: "Cancel trace" });
/** The map itself: the stop of the Tab order that the zoom and arrow keys go to. */
const mapView = (page: Page) => mapArea(page).getByRole("group", { name: "Map view" });
const zoomOutButton = (page: Page) => mapHeader(page).getByRole("button", { name: "Zoom out" });
const zoomInButton = (page: Page) => mapHeader(page).getByRole("button", { name: "Zoom in" });
/** The middle zoom button: it returns to the whole map, and says the zoom while zoomed in. */
const fitButton = (page: Page) => mapHeader(page).getByRole("button", { name: /^Fit the whole map/ });

/** The name of the middle button while the whole map is shown, and while it is not. */
const FITTED_NAME = /^Fit the whole map, shown\b/;
const ZOOMED_NAME = /^Fit the whole map, now at ([\d,]+)%$/;

// ---------------------------------------------------------------------------------------
// Sideways scrolling, watched all the time
// ---------------------------------------------------------------------------------------

declare global {
  interface Window {
    /** Every time the page or one of its columns was wider than the window or scrolled sideways. */
    sideways?: string[];
  }
}

/**
 * Puts the watcher into the page, before any of its own code runs. It looks on every frame
 * whether the page is wider than the window, and at every scroll whether the page, or
 * anything that holds the map column or the panel, went sideways.
 */
async function watchSideways(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const seen: string[] = [];
    window.sideways = seen;
    const note = (what: string): void => {
      if (!seen.includes(what)) seen.push(what);
    };
    const lookAtPage = (): void => {
      const root = document.documentElement;
      if (root.scrollWidth > root.clientWidth) {
        note(`the page was ${root.scrollWidth} px wide in a window of ${root.clientWidth} px`);
      }
      if (window.scrollX !== 0 || root.scrollLeft !== 0 || (document.body?.scrollLeft ?? 0) !== 0) {
        note(`the page was scrolled sideways by ${window.scrollX || root.scrollLeft || document.body.scrollLeft} px`);
      }
      requestAnimationFrame(lookAtPage);
    };
    requestAnimationFrame(lookAtPage);
    // Scroll events do not bubble, so they are caught on their way down.
    document.addEventListener(
      "scroll",
      (event) => {
        const target = event.target;
        if (!(target instanceof Element)) return;
        // The columns, and whatever holds them: not a text field scrolling its own text.
        if (target.querySelector("main, aside") === null && !target.matches("main, aside")) return;
        if (target.scrollLeft !== 0) {
          note(`<${target.tagName.toLowerCase()}> was scrolled sideways by ${target.scrollLeft} px`);
        }
      },
      { capture: true },
    );
  });
}

/** What the watcher has seen so far; nothing, on a screen that never went sideways. */
async function sidewaysSeen(page: Page): Promise<string[]> {
  const seen = await page.evaluate(() => window.sideways);
  if (seen === undefined) throw new Error("The page has no watcher.");
  return seen;
}

// ---------------------------------------------------------------------------------------
// The look at one state
// ---------------------------------------------------------------------------------------

type Box = { x: number; y: number; width: number; height: number };

type Look = {
  /** Everything found cut off, overlapped, wider than the window or scrolled sideways. */
  problems: string[];
  /** Whether a trace was running at the moment of the look. */
  running: boolean;
  /** How many elements and how many controls were measured: a look at nothing proves nothing. */
  measured: number;
  controls: number;
  /** How many controls of the map column lay under the open drawer: the allowed overlap. */
  underDrawer: number;
  /** The boxes of the parts, by name; a part that is not on the screen has none. */
  boxes: Record<string, Box>;
};

/** The panel has finished sliding: it is where it stays, or out of sight. */
async function panelAtRest(page: Page): Promise<void> {
  await page
    .locator("aside")
    .evaluate((drawer) => Promise.all(drawer.getAnimations().map((motion) => motion.finished.catch(() => undefined))));
}

/**
 * Measures the screen as it is now, in one visit to the page. The parts are found here by
 * their roles and names; the page then measures them all at the same moment.
 */
async function look(page: Page): Promise<Look> {
  const isDrawer = await hasDrawer(page);
  const isOpen = await drawerOpen(page);
  // What a locator finds is an element; Playwright's own type says only "a node".
  const all = async (locator: Locator) => (await locator.elementHandles()) as ElementHandle<Element>[];
  const one = async (locator: Locator) => (await all(locator))[0] ?? null;
  const found = {
    bar: await one(topBar(page)),
    column: await one(mapColumn(page)),
    details: await one(mapHeader(page)),
    map: await one(mapArea(page)),
    legend: await one(legend(page)),
    status: await one(statusArea(page)),
    // A closed drawer is hidden, and so is not found: there is then no panel to measure.
    panel: await one(panel(page)),
    dialog: await one(dialog(page)),
    // What the top bar holds, each as one piece of its line.
    barItems: [
      ...(await all(topBar(page).getByRole("heading"))),
      ...(await all(simulatedMarker(page))),
      ...(await all(providerIndicators(page).getByRole("listitem"))),
      ...(await all(topBar(page).getByRole("switch"))),
      ...(await all(drawerButton(page))),
    ],
  };

  return page.evaluate(
    ({ parts, drawer, open, tolerance }) => {
      const problems: string[] = [];
      const root = document.documentElement;
      const windowWidth = root.clientWidth;
      const windowHeight = root.clientHeight;

      const round = (value: number): number => Math.round(value * 10) / 10;
      const where = (box: DOMRect): string =>
        `[x ${round(box.left)} to ${round(box.right)}, y ${round(box.top)} to ${round(box.bottom)}]`;
      /** An element as a reader of the report can find it: its tag, its class, its name or text, its box. */
      const called = (element: Element): string => {
        const name =
          element.getAttribute("aria-label") ?? (element.textContent ?? "").replace(/\s+/g, " ").trim().slice(0, 40);
        const kind = typeof element.className === "string" ? (element.className.split(/\s+/)[0] ?? "") : "";
        return `<${element.tagName.toLowerCase()}${kind === "" ? "" : `.${kind}`}> "${name}" ${where(element.getBoundingClientRect())}`;
      };

      const styles = new Map<Element, CSSStyleDeclaration>();
      const styleOf = (element: Element): CSSStyleDeclaration => {
        const known = styles.get(element);
        if (known !== undefined) return known;
        const style = getComputedStyle(element);
        styles.set(element, style);
        return style;
      };

      // Not measured: what is only for assistive technology or only decoration, and the
      // bar of a progress indicator, which moves inside its track on purpose.
      const SET_ASIDE = '.visually-hidden, [aria-hidden="true"], [role="progressbar"], progress';
      /** On the screen as a box of the page: an HTML element that is seen and has a size. */
      const onScreen = (element: Element): element is HTMLElement => {
        if (!(element instanceof HTMLElement) || element.closest(SET_ASIDE) !== null) return false;
        if (!element.checkVisibility({ visibilityProperty: true })) return false;
        const box = element.getBoundingClientRect();
        return box.width > 1 && box.height > 1;
      };
      /** Whether two boxes share more than the rounding of a pixel, both ways. */
      const overlap = (a: DOMRect, b: DOMRect): boolean =>
        Math.min(a.right, b.right) - Math.max(a.left, b.left) > tolerance &&
        Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > tolerance;
      const cutShortOnPurpose = (element: Element): boolean => styleOf(element).textOverflow === "ellipsis";

      // ----- The page: never wider than the window, never scrolled sideways -----
      if (root.scrollWidth > root.clientWidth) {
        problems.push(`the page is ${root.scrollWidth} px wide in a window of ${root.clientWidth} px`);
      }
      if (window.scrollX !== 0) problems.push(`the page is scrolled sideways by ${window.scrollX} px`);
      const holders = new Set<Element>([root, document.body]);
      for (const part of [parts.column, parts.panel]) {
        for (let holder: Element | null = part; holder !== null; holder = holder.parentElement) holders.add(holder);
      }
      for (const holder of holders) {
        if (holder.scrollLeft !== 0) problems.push(`${called(holder)} is scrolled sideways by ${holder.scrollLeft} px`);
      }

      // ----- The parts: where each is -----
      const named: [string, Element | null][] = [
        ["top bar", parts.bar],
        ["map column", parts.column],
        ["map details", parts.details],
        ["map", parts.map],
        ["legend", parts.legend],
        ["trace status", parts.status],
        ["panel", parts.panel],
        ["dialog", parts.dialog],
      ];
      const boxes: Record<string, { x: number; y: number; width: number; height: number }> = {};
      const partBoxes = new Map<string, DOMRect>();
      for (const [name, part] of named) {
        if (part === null || !onScreen(part)) continue;
        const box = part.getBoundingClientRect();
        partBoxes.set(name, box);
        boxes[name] = { x: box.left, y: box.top, width: box.width, height: box.height };
      }
      const bar = partBoxes.get("top bar");
      const column = partBoxes.get("map column");
      const panelBox = partBoxes.get("panel");
      if (bar === undefined) problems.push("there is no top bar on the screen");
      if (column === undefined) problems.push("there is no map column on the screen");

      // The top bar is whole at the top; the column and the panel fill the rest beneath it.
      if (bar !== undefined && (bar.top < -tolerance || bar.bottom > windowHeight + tolerance)) {
        problems.push(`the top bar is not whole in the window: ${where(bar)}`);
      }
      for (const name of ["map column", "panel"]) {
        const box = partBoxes.get(name);
        if (box === undefined || bar === undefined) continue;
        if (box.top < bar.bottom - tolerance || box.bottom > windowHeight + tolerance) {
          problems.push(`the ${name} ${where(box)} is not between the top bar and the bottom of the window`);
        }
      }
      // The parts that are one beneath the other, and the top bar above them all.
      const stacked = ["top bar", "map details", "map", "legend", "trace status"];
      for (const [index, first] of stacked.entries()) {
        for (const second of stacked.slice(index + 1)) {
          const a = partBoxes.get(first);
          const b = partBoxes.get(second);
          if (a !== undefined && b !== undefined && overlap(a, b)) {
            problems.push(`the ${first} ${where(a)} and the ${second} ${where(b)} overlap`);
          }
        }
      }
      if (panelBox !== undefined && bar !== undefined && overlap(panelBox, bar)) {
        problems.push(`the panel ${where(panelBox)} and the top bar ${where(bar)} overlap`);
      }
      // The two layouts (FR-095).
      if (column !== undefined && drawer) {
        if (Math.abs(column.left) > tolerance || Math.abs(column.right - windowWidth) > tolerance) {
          problems.push(`the map column ${where(column)} does not take the full width of ${windowWidth} px`);
        }
        if (open && panelBox === undefined) problems.push("the drawer is said to be open and is not on the screen");
        if (!open && panelBox !== undefined) problems.push(`the drawer is said to be closed and is at ${where(panelBox)}`);
        if (panelBox !== undefined && Math.abs(panelBox.right - windowWidth) > tolerance) {
          problems.push(`the open drawer ${where(panelBox)} is not at the right edge of the window`);
        }
      }
      if (column !== undefined && !drawer) {
        if (panelBox === undefined) {
          problems.push("the panel is not on the screen at a width where it is fixed");
        } else {
          if (overlap(panelBox, column)) {
            problems.push(`the panel ${where(panelBox)} and the map column ${where(column)} overlap`);
          }
          if (Math.abs(column.left) > tolerance || Math.abs(column.right - panelBox.left) > tolerance) {
            problems.push(`the map column ${where(column)} does not reach from the left edge to the panel ${where(panelBox)}`);
          }
          if (Math.abs(panelBox.right - windowWidth) > tolerance) {
            problems.push(`the panel ${where(panelBox)} is not at the right edge of the window`);
          }
        }
      }

      // ----- The top bar below the switch width: one line -----
      if (drawer) {
        const items = parts.barItems
          // A switch is seen as its label, which holds its track.
          .map((item) => item.closest("label") ?? item)
          .filter(onScreen)
          .map((item) => ({ item, box: item.getBoundingClientRect() }));
        if (items.length < 3) problems.push(`only ${items.length} pieces of the top bar were found`);
        // On one line, some height is shared by every piece.
        const lowestTop = Math.max(...items.map(({ box }) => box.top));
        const highestBottom = Math.min(...items.map(({ box }) => box.bottom));
        if (lowestTop >= highestBottom) {
          problems.push(`the top bar is on more than one line: ${items.map(({ item }) => called(item)).join("; ")}`);
        }
      }

      // ----- Everything in the parts -----
      const roots = [parts.bar, parts.column, parts.panel, parts.dialog].filter(
        (part): part is HTMLElement => part !== null && onScreen(part),
      );
      const TEXT_BOXES = "button, label, a, h1, h2, h3, p, li, dt, dd, legend, output";
      let measured = 0;
      for (const top of roots) {
        // A dialog is drawn above the page, and nothing of the page clips it.
        const inDialog = top === parts.dialog;
        const wholeInWindow = inDialog || top === parts.bar;
        for (const element of [top, ...top.querySelectorAll("*")]) {
          if (!onScreen(element)) continue;
          measured += 1;
          const box = element.getBoundingClientRect();
          const style = styleOf(element);

          // In the window, sideways; and whole, where the part does not scroll.
          if (box.left < -tolerance || box.right > windowWidth + tolerance) {
            problems.push(`${called(element)} is outside the window of ${windowWidth} px sideways`);
          } else if (wholeInWindow && (box.top < -tolerance || box.bottom > windowHeight + tolerance)) {
            problems.push(`${called(element)} is outside the window of ${windowHeight} px in height`);
          }

          // Inside every box that would clip it. A box that scrolls up and down clips
          // nothing that way: what is beyond its edge is reached by scrolling.
          let scrolledInHeight = false;
          for (
            let holder = element === top && inDialog ? null : element.parentElement;
            holder !== null;
            holder = inDialog && holder === top ? null : holder.parentElement
          ) {
            if (cutShortOnPurpose(holder)) break;
            const holderStyle = styleOf(holder);
            const holderBox = holder.getBoundingClientRect();
            const left = holderBox.left + holder.clientLeft;
            const upper = holderBox.top + holder.clientTop;
            const clipsSideways = holderStyle.overflowX !== "visible";
            // Inside a box that scrolls up and down, what is beyond a clipping box further
            // out is scrolled away, not cut off: only the scrolling box itself must fit there.
            const clipsInHeight =
              !scrolledInHeight && (holderStyle.overflowY === "hidden" || holderStyle.overflowY === "clip");
            if (holderStyle.overflowY === "auto" || holderStyle.overflowY === "scroll") scrolledInHeight = true;
            const cutSideways =
              clipsSideways && (box.left < left - tolerance || box.right > left + holder.clientWidth + tolerance);
            const cutInHeight =
              clipsInHeight && (box.top < upper - tolerance || box.bottom > upper + holder.clientHeight + tolerance);
            if (cutSideways || cutInHeight) {
              problems.push(`${called(element)} is cut off by ${called(holder)}`);
              break;
            }
          }

          // What it holds fits in it, unless it is cut short on purpose.
          if (element.clientWidth > 0 && !cutShortOnPurpose(element)) {
            const holdsText = style.overflowX !== "visible" || element.matches(TEXT_BOXES);
            if (holdsText && element.scrollWidth > element.clientWidth + tolerance) {
              problems.push(
                `${called(element)} holds ${element.scrollWidth} px of content in ${element.clientWidth} px of width`,
              );
            }
            const clipsInHeight = style.overflowY === "hidden" || style.overflowY === "clip";
            if (clipsInHeight && element.scrollHeight > element.clientHeight + tolerance) {
              problems.push(
                `${called(element)} holds ${element.scrollHeight} px of content in ${element.clientHeight} px of height`,
              );
            }
          }

          // Its children that are laid out in the flow do not run into each other. In a
          // long list (the feed) each is compared with the next one only.
          const children = [...element.children].filter((child): child is HTMLElement => {
            if (!onScreen(child)) return false;
            const { position, display } = styleOf(child);
            return (position === "static" || position === "relative") && display !== "inline" && display !== "contents";
          });
          const reach = children.length > 40 ? 1 : children.length;
          for (const [index, first] of children.entries()) {
            for (const second of children.slice(index + 1, index + 1 + reach)) {
              if (overlap(first.getBoundingClientRect(), second.getBoundingClientRect())) {
                problems.push(`${called(first)} and ${called(second)} overlap`);
              }
            }
          }
        }
      }

      // ----- The controls: nothing lies over one -----
      let controls = 0;
      let underDrawer = 0;
      for (const top of roots) {
        // While a question is asked, the page behind it is out of reach on purpose.
        if (parts.dialog !== null && top !== parts.dialog) continue;
        const frame = top.getBoundingClientRect();
        for (const control of top.querySelectorAll("button, input, select, textarea, a[href]")) {
          if (!onScreen(control)) continue;
          const box = control.getBoundingClientRect();
          const x = box.left + box.width / 2;
          const y = box.top + box.height / 2;
          // Scrolled out of its part, or below the window: reached by scrolling, not covered.
          if (x < 0 || x >= windowWidth || y < 0 || y >= windowHeight) continue;
          if (x < frame.left || x > frame.right || y < frame.top || y > frame.bottom) continue;
          controls += 1;
          const hit = document.elementFromPoint(x, y);
          // The control, something in it, or the rest of its own label.
          if (hit !== null && (control.contains(hit) || control.closest("label")?.contains(hit) === true)) continue;
          // The one overlap allowed: the open drawer over the map column.
          if (drawer && open && hit !== null && parts.panel?.contains(hit) === true && top === parts.column) {
            underDrawer += 1;
            continue;
          }
          problems.push(`${called(control)} is covered by ${hit === null ? "nothing of the page" : called(hit)}`);
        }
      }

      const running = parts.status?.querySelector('[role="progressbar"], progress') != null;
      return { problems, running, measured, controls, underDrawer, boxes };
    },
    { parts: found, drawer: isDrawer, open: isOpen, tolerance: TOLERANCE_PX },
  );
}

/**
 * The look at one state of the flow, with nothing wrong in it. Not the end of the test when
 * something is: every state is still visited, and all that is wrong is reported together.
 */
async function expectWhole(page: Page, state: string): Promise<Look> {
  await panelAtRest(page);
  const seen = await look(page);
  expect.soft(seen.problems, `cut off, overlapped or sideways: ${state}`).toEqual([]);
  expect.soft(await sidewaysSeen(page), `sideways at any moment up to: ${state}`).toEqual([]);
  expect(seen.measured, `elements measured: ${state}`).toBeGreaterThan(10);
  expect(seen.controls, `controls measured: ${state}`).toBeGreaterThan(0);
  return seen;
}

/**
 * The same state in both positions of the drawer, where there is one: as the screen left
 * it, then the other way, then as it was. Beside a fixed panel, one look.
 */
async function expectWholeBothWays(page: Page, state: string): Promise<void> {
  if (!(await hasDrawer(page))) {
    await expectWhole(page, state);
    return;
  }
  const wasOpen = await drawerOpen(page);
  await expectWhole(page, `${state} (drawer ${wasOpen ? "open" : "closed"})`);
  await (wasOpen ? showMapColumn(page) : showPanel(page));
  await expectWhole(page, `${state} (drawer ${wasOpen ? "closed" : "open"})`);
  await (wasOpen ? showPanel(page) : showMapColumn(page));
}

// ---------------------------------------------------------------------------------------
// Getting through the flow
// ---------------------------------------------------------------------------------------

/** Opens the workspace with the watcher in the page. */
async function openWatched(page: Page): Promise<Settings> {
  await watchSideways(page);
  return openWorkspace(page);
}

/** Loads a map with the drop zone's picker and waits until the Grid step has it. */
async function load(page: Page, map: GivenMap): Promise<void> {
  // The drop zone is in the map column, which an open drawer would cover.
  await showMapColumn(page);
  await choose(page, chooseButton(page), map);
  await expect(drawing(page, map.name)).toBeVisible();
  await expect(stepHeader(page, "Grid")).toHaveAttribute("aria-expanded", "true");
  await expect(gridStep(page).getByText("Looking for a grid in the image")).toHaveCount(0);
}

/** Confirms a grid of 10 columns, which fills the 1000 by 800 image, and chooses a model. */
async function confirmGridAndChooseModel(page: Page, settings: Settings): Promise<void> {
  await showPanel(page);
  await gridStep(page).getByRole("textbox", { name: "Columns" }).fill("10");
  await gridStep(page).getByRole("button", { name: "Confirm grid" }).click();
  await expect(stepHeader(page, "Model")).toHaveAttribute("aria-expanded", "true");
  const model = settings.providers.find((provider) => provider.key_present)?.models[0];
  if (model === undefined) throw new Error("The settings offer no model of a provider with a key.");
  await modelStep(page).getByRole("radiogroup").getByRole("radio", { name: model.name }).check();
}

/** Waits until the trace has ended as complete, with the Export step open. */
async function ended(page: Page): Promise<void> {
  await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true", { timeout: 15_000 });
  await expect(liveStatus(page)).toContainText("Trace complete");
  await expect(progress(page)).toHaveCount(0);
}

// ---------------------------------------------------------------------------------------
// Scenario 2: nothing cut off or overlapped, in every state of the flow
// ---------------------------------------------------------------------------------------

test("in every state of the flow nothing is cut off or overlapped except by the open drawer, the page never scrolls sideways, and below the switch width the top bar is one line", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  const settings = await openWatched(page);

  await expectWholeBothWays(page, "the empty workspace");

  await load(page, map);
  await expectWholeBothWays(page, "a map loaded, the Grid step open");

  await confirmGridAndChooseModel(page, settings);
  await expectWholeBothWays(page, "the grid confirmed, the Model step open");

  // A trace is over in a couple of seconds: one look, as soon as the screen shows it running.
  // Where the panel is a drawer, Start trace closed it; the look with it open again is in
  // the drawer's own test below.
  await startButton(page).click();
  if (await hasDrawer(page)) await expect(drawerButton(page)).toHaveAttribute("aria-expanded", "false");
  await expect(progress(page)).toBeVisible();
  const during = await expectWhole(page, "a trace running");
  expect(during.running, "the look was taken while the trace was running").toBe(true);

  await ended(page);
  await expectWholeBothWays(page, "the trace ended, the Export step open");

  // Starting again over a result that is not downloaded asks first (FR-052).
  await showPanel(page);
  await stepHeader(page, "Model").click();
  await startButton(page).click();
  await expect(dialog(page)).toBeVisible();
  const asked = await expectWhole(page, "a confirmation open");
  expect(asked.boxes["dialog"], "the dialog was measured").toBeDefined();
  await dialog(page).getByRole("button", { name: "Keep this result" }).click();
  await expect(dialog(page)).toHaveCount(0);

  await expectWhole(page, "the confirmation answered");
});

// ---------------------------------------------------------------------------------------
// FR-095: the two layouts
// ---------------------------------------------------------------------------------------

/** A length the design system states as a token, in pixels, as the page holds it. */
async function token(page: Page, name: string): Promise<number> {
  const value = await page.evaluate(
    (property) => getComputedStyle(document.documentElement).getPropertyValue(property).trim(),
    name,
  );
  expect(value, `the token ${name}`).toMatch(/^\d+(\.\d+)?px$/);
  return Number.parseFloat(value);
}

/** The box of a part that is on the screen. */
async function boxOf(locator: Locator): Promise<Box> {
  const box = await locator.boundingBox();
  if (box === null) throw new Error("The part is not on the screen.");
  return box;
}

const right = (box: Box): number => box.x + box.width;
const bottom = (box: Box): number => box.y + box.height;

test("at or above the switch width the panel is fixed on the right beside the map, and the top bar has no button for it", async ({
  page,
  images,
}) => {
  await openWatched(page);
  test.skip(await hasDrawer(page), "below the switch width the panel is a drawer: the tests after this one");
  const windowWidth = page.viewportSize()?.width ?? 0;

  const fixed = async (state: string): Promise<void> => {
    await expect(drawerButton(page), state).toHaveCount(0);
    await expect(panel(page), state).toBeVisible();
    const [column, side, bar] = [await boxOf(mapColumn(page)), await boxOf(panel(page)), await boxOf(topBar(page))];
    // The panel: at the right edge, as wide as its token, beneath the top bar.
    expect(Math.abs(right(side) - windowWidth), `${state}: the panel at the right edge`).toBeLessThanOrEqual(TOLERANCE_PX);
    expect(Math.abs(side.width - (await token(page, "--layout-panel-width"))), `${state}: the panel's width`).toBeLessThanOrEqual(
      TOLERANCE_PX,
    );
    expect(side.y, `${state}: the panel beneath the top bar`).toBeGreaterThanOrEqual(bottom(bar) - TOLERANCE_PX);
    // The map column: from the left edge to the panel, and not under it.
    expect(Math.abs(column.x), `${state}: the map column at the left edge`).toBeLessThanOrEqual(TOLERANCE_PX);
    expect(Math.abs(right(column) - side.x), `${state}: the map column ends where the panel begins`).toBeLessThanOrEqual(
      TOLERANCE_PX,
    );
  };

  await fixed("the empty workspace");
  await load(page, mapOf(images.map1000x800));
  await fixed("a map loaded");
  // The map is beside the panel, not beneath it.
  expect(right(await boxOf(mapView(page)))).toBeLessThanOrEqual((await boxOf(panel(page))).x + TOLERANCE_PX);
  expect(await sidewaysSeen(page)).toEqual([]);
});

test("below the switch width the map column takes the full width, and the panel is a drawer over the map, opened and closed with the button of the top bar", async ({
  page,
  images,
}) => {
  await openWatched(page);
  test.skip(!(await hasDrawer(page)), "at this width the panel is fixed beside the map: the test before this one");
  const windowWidth = page.viewportSize()?.width ?? 0;
  const button = drawerButton(page);

  // The button is in the top bar and says what it controls and whether it is open.
  await expect(button).toBeVisible();
  await expect(button).toHaveAttribute("aria-expanded", "false");
  const controlled = await button.getAttribute("aria-controls");
  expect(controlled, "the button names the panel it opens").not.toBeNull();
  await expect(panel(page)).toBeHidden();

  await load(page, mapOf(images.map1000x800));
  await showMapColumn(page);

  // Closed: the column is the whole width, and the map and the status area's column with it
  // (the map is as wide as the column lets it be, up to the token for its largest width).
  const column = await boxOf(mapColumn(page));
  expect(Math.abs(column.x), "the map column at the left edge").toBeLessThanOrEqual(TOLERANCE_PX);
  expect(Math.abs(right(column) - windowWidth), "the map column to the right edge").toBeLessThanOrEqual(TOLERANCE_PX);
  const room = await mapColumn(page).evaluate((element) => {
    const style = getComputedStyle(element);
    return element.clientWidth - Number.parseFloat(style.paddingLeft) - Number.parseFloat(style.paddingRight);
  });
  const widest = Math.min(room, await token(page, "--layout-map-max-width"));
  const mapBox = await boxOf(mapView(page));
  expect(Math.abs(mapBox.width - widest), "the map as wide as its column").toBeLessThanOrEqual(TOLERANCE_PX);
  expect(Math.abs((await boxOf(statusArea(page))).width - widest), "the status area as wide as its column").toBeLessThanOrEqual(
    TOLERANCE_PX,
  );

  // Opened with the button: over the map from the right, beneath the top bar; the column
  // beneath it has not moved or narrowed.
  await button.click();
  await expect(button).toHaveAttribute("aria-expanded", "true");
  await panelAtRest(page);
  await expect(panel(page)).toBeVisible();
  expect(await panel(page).getAttribute("id"), "the panel is what the button says it controls").toBe(controlled);
  const side = await boxOf(panel(page));
  const bar = await boxOf(topBar(page));
  expect(Math.abs(right(side) - windowWidth), "the drawer at the right edge").toBeLessThanOrEqual(TOLERANCE_PX);
  expect(side.x, "the drawer does not cover the whole window").toBeGreaterThan(0);
  expect(side.y, "the drawer beneath the top bar").toBeGreaterThanOrEqual(bottom(bar) - TOLERANCE_PX);
  expect(await boxOf(mapColumn(page)), "the map column beneath the open drawer").toEqual(column);
  expect(await boxOf(mapView(page)), "the map beneath the open drawer").toEqual(mapBox);
  expect(side.x, "the drawer lies over the map").toBeLessThan(right(mapBox));
  // Over it, not under it: the drawer is what is seen where they share the screen.
  const onTop = await panel(page).evaluate((drawer, point) => {
    const hit = document.elementFromPoint(point.x, point.y);
    return hit !== null && drawer.contains(hit);
  }, { x: (side.x + right(mapBox)) / 2, y: mapBox.y + mapBox.height / 2 });
  expect(onTop, "the drawer is above the map where they overlap").toBe(true);
  // The top bar and its button stay in reach while it is open.
  await expect(button).toBeInViewport({ ratio: 1 });
  expect(right(await boxOf(button)), "the button is not under the drawer").toBeLessThanOrEqual(windowWidth + TOLERANCE_PX);
  expect(bottom(await boxOf(button))).toBeLessThanOrEqual(side.y + TOLERANCE_PX);

  // Closed with the same button: out of sight, and out of reach of the keyboard.
  await button.click();
  await expect(button).toHaveAttribute("aria-expanded", "false");
  await panelAtRest(page);
  await expect(panel(page)).toBeHidden();
  expect(await boxOf(mapColumn(page))).toEqual(column);
  await button.focus();
  await page.keyboard.press("Tab");
  expect(
    await page.evaluate(() => document.activeElement?.closest("aside") === null),
    "Tab from the button does not go into the closed drawer",
  ).toBe(true);
  expect(await sidewaysSeen(page)).toEqual([]);
});

test("the drawer is opened and closed with the keyboard: Escape closes it and focus returns to its button", async ({
  page,
  images,
}) => {
  await openWatched(page);
  test.skip(!(await hasDrawer(page)), "at this width the panel is fixed: there is no drawer to close");
  const button = drawerButton(page);
  await load(page, mapOf(images.map1000x800));
  await showMapColumn(page);

  // Opened from the keyboard: the focus goes into it, to the header of the open step.
  await button.focus();
  await page.keyboard.press("Enter");
  await expect(button).toHaveAttribute("aria-expanded", "true");
  await panelAtRest(page);
  await expect(panel(page)).toBeVisible();
  await expect(stepHeader(page, "Grid")).toBeFocused();

  // Escape, from anywhere inside it.
  await page.keyboard.press("Tab");
  expect(await page.evaluate(() => document.activeElement?.closest("aside") !== null), "Tab stays in the open drawer").toBe(
    true,
  );
  await page.keyboard.press("Escape");
  await expect(button).toHaveAttribute("aria-expanded", "false");
  await expect(button).toBeFocused();
  await panelAtRest(page);
  await expect(panel(page)).toBeHidden();

  // And closed with its own button from the keyboard, the focus is still on the button.
  await page.keyboard.press("Space");
  await expect(button).toHaveAttribute("aria-expanded", "true");
  await panelAtRest(page);
  await button.focus();
  await page.keyboard.press("Space");
  await expect(button).toHaveAttribute("aria-expanded", "false");
  await expect(button).toBeFocused();
  expect(await sidewaysSeen(page)).toEqual([]);
});

test("the drawer opens by itself after a map is loaded and after a trace ends, and Start trace closes it so that the map and the status area are seen", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  const settings = await openWatched(page);
  test.skip(!(await hasDrawer(page)), "at this width the panel is fixed: it is always there");
  const button = drawerButton(page);
  await expect(button).toHaveAttribute("aria-expanded", "false");

  // A map is loaded from the map column, with the drawer closed: it opens by itself on the
  // step that opened, without moving the page sideways as it slides in.
  await choose(page, chooseButton(page), map);
  await expect(drawing(page, map.name)).toBeVisible();
  await expect(button).toHaveAttribute("aria-expanded", "true");
  await expect(stepHeader(page, "Grid")).toHaveAttribute("aria-expanded", "true");
  await expect(stepHeader(page, "Grid")).toBeFocused();
  expect(await sidewaysSeen(page), "sideways while the drawer opened by itself").toEqual([]);
  await expectWhole(page, "the drawer opened by itself after a map was loaded");
  await expect(panel(page)).toBeVisible();
  await expect(stepHeader(page, "Grid")).toBeInViewport({ ratio: 1 });

  // The grid is confirmed in it: the step changes on the user's own action, and it stays.
  await expect(gridStep(page).getByText("Looking for a grid in the image")).toHaveCount(0);
  await confirmGridAndChooseModel(page, settings);
  await expect(button).toHaveAttribute("aria-expanded", "true");

  // Start trace closes it: the map and the status area are in view while the trace runs,
  // and the focus, which was in the drawer, is on its button.
  await startButton(page).click();
  await expect(button).toHaveAttribute("aria-expanded", "false");
  await panelAtRest(page);
  await expect(panel(page)).toBeHidden();
  await expect(button).toBeFocused();
  await expect(progress(page)).toBeInViewport();
  await expect(drawing(page, map.name)).toBeInViewport({ ratio: 1 });

  // It stays closed for as long as the trace runs, and opens by itself when it ends, on the
  // Export step.
  await expect(progress(page)).toHaveCount(0, { timeout: 15_000 });
  await expect(button).toHaveAttribute("aria-expanded", "true");
  await ended(page);
  await expect(stepHeader(page, "Export")).toBeFocused();
  expect(await sidewaysSeen(page), "sideways while the drawer opened by itself").toEqual([]);
  await expectWhole(page, "the drawer opened by itself after the trace ended");
  await expect(panel(page)).toBeVisible();
  await expect(stepHeader(page, "Export")).toBeInViewport({ ratio: 1 });
});

test("during a trace the drawer opened again reaches Cancel trace, with nothing cut off, and Escape then closes it", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  const settings = await openWatched(page);
  test.skip(!(await hasDrawer(page)), "at this width the panel is fixed: Cancel trace is always in reach");
  const button = drawerButton(page);
  await load(page, map);
  await confirmGridAndChooseModel(page, settings);

  await startButton(page).click();
  await expect(button).toHaveAttribute("aria-expanded", "false");
  await expect(button).toBeFocused();

  // Opened again from the keyboard, where Start trace left the focus.
  await page.keyboard.press("Enter");
  await expect(button).toHaveAttribute("aria-expanded", "true");
  await expect(cancelButton(page)).toBeVisible();
  const during = await expectWhole(page, "a trace running, the drawer opened again");
  expect(during.running, "the look was taken while the trace was running").toBe(true);
  await expect(cancelButton(page)).toBeInViewport({ ratio: 1 });

  // It is reached: pressed, it stops the trace.
  await cancelButton(page).click();
  await expect(liveStatus(page)).toContainText("Trace cancelled");
  await expect(progress(page)).toHaveCount(0);
  await expect(startButton(page)).toBeVisible();
  // A cancelled trace changes no step for the user, and the drawer stays as they put it.
  await expect(button).toHaveAttribute("aria-expanded", "true");

  await page.keyboard.press("Escape");
  await expect(button).toHaveAttribute("aria-expanded", "false");
  await expect(button).toBeFocused();
  await expectWhole(page, "the trace cancelled, the drawer closed with Escape");
});

// ---------------------------------------------------------------------------------------
// Scenario 4: the zoom
// ---------------------------------------------------------------------------------------

/** One item of the geometry, by where its middle is on the screen. */
type Shape = { kind: string; x: number; y: number };

type View = {
  /** The area the map is drawn in. */
  area: Box;
  /** The whole image, as far as it reaches; beyond the area it is not seen. */
  image: Box;
  /** The grid's overlay, where there is one. */
  grid: Box | null;
  shapes: Shape[];
  /** Whether the map says it is zoomed in. */
  zoomed: boolean;
};

/** Where the image, the grid and the geometry are on the screen now, measured at one moment. */
function viewOf(page: Page, map: GivenMap): Promise<View> {
  return drawing(page, map.name).evaluate((svg) => {
    const boxAround = (element: Element) => {
      const box = element.getBoundingClientRect();
      return { x: box.left, y: box.top, width: box.width, height: box.height };
    };
    const holder = svg.parentElement;
    const image = svg.querySelector("image");
    if (holder === null || image === null) throw new Error("The drawing has no image.");
    const outer = holder.getBoundingClientRect();
    // The overlay's own rectangle: the one filled with the pattern of cells.
    const grid = [...svg.querySelectorAll('g[aria-hidden="true"]:not([data-layer]) > rect')].at(-1);
    return {
      area: {
        x: outer.left + holder.clientLeft,
        y: outer.top + holder.clientTop,
        width: holder.clientWidth,
        height: holder.clientHeight,
      },
      image: boxAround(image),
      grid: grid === undefined ? null : boxAround(grid),
      shapes: [...svg.querySelectorAll('[data-layer="geometry"] [data-shape]')].map((shape) => {
        const box = shape.getBoundingClientRect();
        return {
          kind: shape.getAttribute("data-shape") ?? "",
          x: box.left + box.width / 2,
          y: box.top + box.height / 2,
        };
      }),
      zoomed: holder.hasAttribute("data-zoomed"),
    };
  });
}

/** Screen pixels to one pixel of the image: 1 is the 100% of the Settings. */
const scaleOf = (view: View, map: GivenMap): number => view.image.width / map.width;

/** The scale at which the whole image is in the area, touching it along one side at least. */
const fitScale = (view: View, map: GivenMap): number =>
  Math.min(view.area.width / map.width, view.area.height / map.height);

/** The largest scale: the Settings' largest zoom, or the fitted one where that is larger. */
const largestScale = (view: View, map: GivenMap, settings: Settings): number =>
  Math.max(settings.max_zoom_percent / 100, fitScale(view, map));

/** The view is the fitted one: the whole image in the area, in its middle, as large as it goes. */
function expectFitted(view: View, map: GivenMap, state: string): void {
  expect(view.zoomed, `${state}: the map does not say it is zoomed in`).toBe(false);
  expect(scaleOf(view, map), `${state}: the scale is the fitted one`).toBeCloseTo(fitScale(view, map), 2);
  // The proportions of the image are kept.
  expect(view.image.height / map.height, `${state}: the same scale both ways`).toBeCloseTo(scaleOf(view, map), 2);
  expect(view.image.x, `${state}: inside the area, left`).toBeGreaterThanOrEqual(view.area.x - TOLERANCE_PX);
  expect(view.image.y, `${state}: inside the area, top`).toBeGreaterThanOrEqual(view.area.y - TOLERANCE_PX);
  expect(right(view.image), `${state}: inside the area, right`).toBeLessThanOrEqual(right(view.area) + TOLERANCE_PX);
  expect(bottom(view.image), `${state}: inside the area, bottom`).toBeLessThanOrEqual(bottom(view.area) + TOLERANCE_PX);
  expectSameMiddle(view, state);
}

/** The middle of the image is at the middle of the area. */
function expectSameMiddle(view: View, state: string): void {
  const middle = (box: Box) => ({ x: box.x + box.width / 2, y: box.y + box.height / 2 });
  expect(Math.abs(middle(view.image).x - middle(view.area).x), `${state}: centred sideways`).toBeLessThanOrEqual(TOLERANCE_PX);
  expect(Math.abs(middle(view.image).y - middle(view.area).y), `${state}: centred in height`).toBeLessThanOrEqual(TOLERANCE_PX);
}

/** The zoom the middle button states, as a scale; the button must be saying one. */
async function statedScale(page: Page): Promise<number> {
  await expect(fitButton(page)).toHaveAccessibleName(ZOOMED_NAME);
  const name = (await fitButton(page).getAttribute("aria-label")) ?? "";
  const stated = ZOOMED_NAME.exec(name)?.[1];
  if (stated === undefined) throw new Error(`The button states no zoom: "${name}".`);
  // The same number is what the button shows.
  await expect(fitButton(page)).toHaveText(`${stated}%`);
  return Number(stated.replace(/,/g, "")) / 100;
}

/** Waits for the view to be another one than `before`, and returns it. */
async function changedFrom(page: Page, map: GivenMap, before: View): Promise<View> {
  await expect
    .poll(async () => {
      const now = await viewOf(page, map);
      return now.image.width !== before.image.width || now.image.x !== before.image.x || now.image.y !== before.image.y;
    }, "the view changed")
    .toBe(true);
  return viewOf(page, map);
}

/** Presses Zoom in until the image has room to be moved both ways, and returns that view. */
async function zoomInUntilLarger(page: Page, map: GivenMap): Promise<View> {
  let view = await viewOf(page, map);
  for (
    let presses = 0;
    view.image.width < view.area.width + ROOM_PX || view.image.height < view.area.height + ROOM_PX;
    presses += 1
  ) {
    expect(presses, "presses of Zoom in before the map is larger than its area").toBeLessThan(MOST_PRESSES);
    await zoomInButton(page).click();
    view = await changedFrom(page, map, view);
  }
  return view;
}

test("the zoom controls zoom in step by step from the fitted view up to the largest zoom of the Settings, zoom out again, and return to the whole map", async ({
  page,
  images,
}) => {
  // Larger than any map area of these windows: fitted, it is shown smaller than it is.
  const map = mapOf(images.map2800x2100);
  const settings = await openWatched(page);
  await load(page, map);
  await showMapColumn(page);

  // Fitted to begin with: the whole map, nothing to zoom out to, and the button says so.
  const fitted = await viewOf(page, map);
  expectFitted(fitted, map, "as loaded");
  expect(scaleOf(fitted, map), "the map is larger than the map area").toBeLessThan(1);
  await expect(fitButton(page)).toHaveAccessibleName(FITTED_NAME);
  await expect(fitButton(page)).toHaveText("Fit");
  await expect(zoomOutButton(page)).toHaveAttribute("aria-disabled", "true");
  await expect(zoomOutButton(page)).toHaveAccessibleDescription(/\S/);
  await expect(zoomInButton(page)).not.toHaveAttribute("aria-disabled", "true");
  // Pressing what is unavailable changes nothing.
  await zoomOutButton(page).click({ force: true });
  expect(await viewOf(page, map)).toEqual(fitted);

  const largest = largestScale(fitted, map, settings);
  expect(largest, "the largest zoom is the Settings'").toBeCloseTo(settings.max_zoom_percent / 100, 5);

  // In: each press shows the map larger, about the same middle, never beyond the largest;
  // the button states the zoom shown; Zoom out is available from the first press.
  const scales = [scaleOf(fitted, map)];
  let view = fitted;
  while ((await zoomInButton(page).getAttribute("aria-disabled")) !== "true") {
    expect(scales.length, "presses of Zoom in before the largest zoom").toBeLessThan(MOST_PRESSES);
    await zoomInButton(page).click();
    view = await changedFrom(page, map, view);
    const scale = scaleOf(view, map);
    expect(scale, `press ${scales.length}: larger than before`).toBeGreaterThan(scales.at(-1) ?? 0);
    expect(scale, `press ${scales.length}: not beyond the largest zoom`).toBeLessThanOrEqual(largest * 1.001);
    expect(view.zoomed, `press ${scales.length}: the map says it is zoomed in`).toBe(true);
    expectSameMiddle(view, `press ${scales.length}`);
    expect(Math.abs((await statedScale(page)) - scale), `press ${scales.length}: the zoom stated`).toBeLessThanOrEqual(0.0051);
    await expect(zoomOutButton(page)).not.toHaveAttribute("aria-disabled", "true");
    scales.push(scale);
  }
  expect(scales.length, "zooming in takes more than one step").toBeGreaterThan(2);
  // At the end of the range: exactly the largest zoom, said by the button, and no further.
  expect(scaleOf(view, map), "the last step reaches the largest zoom").toBeCloseTo(largest, 2);
  expect(await statedScale(page)).toBeCloseTo(settings.max_zoom_percent / 100, 5);
  await expect(zoomInButton(page)).toHaveAccessibleDescription(/\S/);
  await zoomInButton(page).click({ force: true });
  expect(await viewOf(page, map)).toEqual(view);
  // Zoomed in, the map is larger than its area: only a part of it is in view.
  expect(view.image.width).toBeGreaterThan(view.area.width);
  expect(view.image.height).toBeGreaterThan(view.area.height);

  // Out: each press shows it smaller, never smaller than fitted; at the fitted view Zoom
  // out is unavailable again and the view is the one the map was loaded with.
  let presses = 0;
  while ((await zoomOutButton(page).getAttribute("aria-disabled")) !== "true") {
    expect(presses, "presses of Zoom out before the fitted view").toBeLessThan(MOST_PRESSES);
    const before = scaleOf(view, map);
    await zoomOutButton(page).click();
    view = await changedFrom(page, map, view);
    presses += 1;
    expect(scaleOf(view, map), `press ${presses} out: smaller than before`).toBeLessThan(before);
    expect(scaleOf(view, map), `press ${presses} out: not smaller than fitted`).toBeGreaterThanOrEqual(
      scaleOf(fitted, map) * 0.999,
    );
    expectSameMiddle(view, `press ${presses} out`);
  }
  expect(presses, "zooming out takes more than one step").toBeGreaterThan(1);
  expect(view).toEqual(fitted);
  await expect(fitButton(page)).toHaveAccessibleName(FITTED_NAME);
  await expect(fitButton(page)).toHaveText("Fit");

  // Back to the whole map in one press, from any zoom.
  await zoomInButton(page).click();
  view = await changedFrom(page, map, view);
  await zoomInButton(page).click();
  view = await changedFrom(page, map, view);
  await fitButton(page).click();
  await expect(fitButton(page)).toHaveAccessibleName(FITTED_NAME);
  expect(await viewOf(page, map)).toEqual(fitted);
  await expect(zoomOutButton(page)).toHaveAttribute("aria-disabled", "true");

  // The same from the keyboard, with the focus on the map: plus zooms in, minus out.
  await mapView(page).focus();
  await page.keyboard.press("+");
  view = await changedFrom(page, map, fitted);
  expect(scaleOf(view, map)).toBeCloseTo(scales[1] ?? 0, 2);
  await page.keyboard.press("-");
  await expect(fitButton(page)).toHaveAccessibleName(FITTED_NAME);
  expect(await viewOf(page, map)).toEqual(fitted);

  // Nothing of this made the screen wider than the window, zoomed in or not.
  await zoomInUntilLarger(page, map);
  await expectWhole(page, "a map zoomed in");
});

test("a map zoomed in beyond its area is moved with the arrow keys, by dragging and with the wheel, never beyond its edges; fitted, it does not move", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map2800x2100);
  await openWatched(page);
  await load(page, map);
  await showMapColumn(page);
  const fitted = await viewOf(page, map);

  // Fitted, there is nowhere to go: the keys and a drag leave the map where it is.
  const middle = { x: fitted.area.x + fitted.area.width / 2, y: fitted.area.y + fitted.area.height / 2 };
  await mapView(page).focus();
  await page.keyboard.press("ArrowRight");
  await page.mouse.move(middle.x, middle.y);
  await page.mouse.down();
  await page.mouse.move(middle.x - 60, middle.y - 40, { steps: 4 });
  await page.mouse.up();
  expect(await viewOf(page, map), "the fitted map does not move").toEqual(fitted);

  // Zoomed in until it is larger than the area both ways, about its middle.
  const start = await zoomInUntilLarger(page, map);
  const size = { width: start.image.width, height: start.image.height };
  const sizeOf = (view: View) => ({ width: view.image.width, height: view.image.height });
  /** The area never shows anything beyond the image: its edges stay outside the area's. */
  const expectAreaFilled = (view: View, state: string): void => {
    expect(view.image.x, `${state}: left edge`).toBeLessThanOrEqual(view.area.x + TOLERANCE_PX);
    expect(view.image.y, `${state}: top edge`).toBeLessThanOrEqual(view.area.y + TOLERANCE_PX);
    expect(right(view.image), `${state}: right edge`).toBeGreaterThanOrEqual(right(view.area) - TOLERANCE_PX);
    expect(bottom(view.image), `${state}: bottom edge`).toBeGreaterThanOrEqual(bottom(view.area) - TOLERANCE_PX);
  };
  expectAreaFilled(start, "zoomed in");

  // The arrow keys, with the focus on the map: right and down show what lies to the right
  // and below, so the image goes left and up; the zoom stays.
  await mapView(page).focus();
  await page.keyboard.press("ArrowRight");
  let view = await changedFrom(page, map, start);
  expect(view.image.x, "ArrowRight: the image goes left").toBeLessThan(start.image.x);
  expect(view.image.y, "ArrowRight: not up or down").toBeCloseTo(start.image.y, 1);
  expect(sizeOf(view)).toEqual(size);
  const afterRight = view;
  await page.keyboard.press("ArrowDown");
  view = await changedFrom(page, map, view);
  expect(view.image.y, "ArrowDown: the image goes up").toBeLessThan(afterRight.image.y);
  expect(view.image.x, "ArrowDown: not sideways").toBeCloseTo(afterRight.image.x, 1);
  // Back the same way.
  await page.keyboard.press("ArrowLeft");
  await page.keyboard.press("ArrowUp");
  view = await viewOf(page, map);
  expect(view.image.x, "ArrowLeft undoes ArrowRight").toBeCloseTo(start.image.x, 1);
  expect(view.image.y, "ArrowUp undoes ArrowDown").toBeCloseTo(start.image.y, 1);

  // To the left edge and no further: the image's edge stops at the area's.
  for (let presses = 0; ; presses += 1) {
    expect(presses, "presses of ArrowLeft before the left edge").toBeLessThan(MOST_PRESSES);
    const before = view;
    await page.keyboard.press("ArrowLeft");
    view = await viewOf(page, map);
    expectAreaFilled(view, `ArrowLeft, press ${presses + 1}`);
    if (view.image.x === before.image.x) break;
    expect(view.image.x, "ArrowLeft: the image goes right").toBeGreaterThan(before.image.x);
  }
  expect(Math.abs(view.image.x - view.area.x), "the left edge of the image at the left edge of the area").toBeLessThanOrEqual(
    TOLERANCE_PX,
  );
  expect(sizeOf(view)).toEqual(size);

  // Dragging: the image follows the pointer, by as far as it went.
  const drag = { x: -90, y: -60 };
  let before = view;
  await page.mouse.move(middle.x, middle.y);
  await page.mouse.down();
  await page.mouse.move(middle.x + drag.x, middle.y + drag.y, { steps: 6 });
  await page.mouse.up();
  view = await changedFrom(page, map, before);
  expect(view.image.x - before.image.x, "dragged sideways").toBeCloseTo(drag.x, 0);
  expect(view.image.y - before.image.y, "dragged in height").toBeCloseTo(drag.y, 0);
  expect(sizeOf(view)).toEqual(size);
  expectAreaFilled(view, "dragged");
  // Released, the pointer moves nothing more.
  await page.mouse.move(middle.x, middle.y, { steps: 3 });
  expect(await viewOf(page, map), "the pointer moves nothing once released").toEqual(view);

  // The wheel moves the map, and does not zoom it; the page beneath does not scroll instead.
  const wheel = { x: 50, y: 30 };
  before = view;
  const scrolledBefore = await mapColumn(page).evaluate((element) => element.scrollTop);
  await page.mouse.wheel(wheel.x, wheel.y);
  view = await changedFrom(page, map, before);
  await expect.poll(async () => (await viewOf(page, map)).image.x - before.image.x, "wheeled sideways").toBeCloseTo(-wheel.x, 0);
  view = await viewOf(page, map);
  expect(view.image.y - before.image.y, "wheeled in height").toBeCloseTo(-wheel.y, 0);
  expect(sizeOf(view), "the wheel does not zoom").toEqual(size);
  expect(await mapColumn(page).evaluate((element) => element.scrollTop), "the page did not scroll").toBe(scrolledBefore);
  expectAreaFilled(view, "wheeled");

  // From wherever it was moved to, one press returns to the whole map.
  await fitButton(page).click();
  await expect(fitButton(page)).toHaveAccessibleName(FITTED_NAME);
  expect(await viewOf(page, map)).toEqual(fitted);
  expect(await sidewaysSeen(page)).toEqual([]);
});

test("Control with the wheel zooms at the pointer: what is under it stays under it, the range is from the whole map to the largest zoom, and the page is not zoomed", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map2800x2100);
  const settings = await openWatched(page);
  await load(page, map);
  await showMapColumn(page);

  // Larger than its area both ways first, so that the image is free to stay under the pointer.
  const start = await zoomInUntilLarger(page, map);
  const pointer = { x: start.area.x + start.area.width / 2 + 60, y: start.area.y + start.area.height / 2 - 40 };
  /** The point of the image under the pointer, in pixels of the image. */
  const under = (view: View) => ({
    x: (pointer.x - view.image.x) / scaleOf(view, map),
    y: (pointer.y - view.image.y) / scaleOf(view, map),
  });
  const turn = async (deltaY: number): Promise<void> => {
    await page.keyboard.down("Control");
    await page.mouse.wheel(0, deltaY);
    await page.keyboard.up("Control");
  };
  const pageScale = () => page.evaluate(() => [window.devicePixelRatio, window.visualViewport?.scale ?? 1]);
  const scaleOfPage = await pageScale();
  await page.mouse.move(pointer.x, pointer.y);

  // One notch away from the user: in, about the pointer.
  let before = start;
  await turn(-100);
  let view = await changedFrom(page, map, before);
  expect(scaleOf(view, map), "zoomed in").toBeGreaterThan(scaleOf(before, map));
  expect(scaleOf(view, map), "within the largest zoom").toBeLessThanOrEqual(largestScale(view, map, settings) + 0.001);
  // Held to a screen pixel, which is this much of the image at this scale.
  const onePixel = () => TOLERANCE_PX / scaleOf(view, map) + 0.5;
  expect(Math.abs(under(view).x - under(before).x), "the same point under the pointer, sideways").toBeLessThanOrEqual(onePixel());
  expect(Math.abs(under(view).y - under(before).y), "the same point under the pointer, in height").toBeLessThanOrEqual(onePixel());
  expect(scaleOf(view, map), "the button states the zoom").toBeCloseTo(await statedScale(page), 1);

  // Towards the user: out again, about the pointer.
  before = view;
  await turn(100);
  view = await changedFrom(page, map, before);
  expect(scaleOf(view, map), "zoomed out").toBeLessThan(scaleOf(before, map));
  expect(Math.abs(under(view).x - under(before).x), "the same point after zooming out, sideways").toBeLessThanOrEqual(onePixel());
  expect(Math.abs(under(view).y - under(before).y), "the same point after zooming out, in height").toBeLessThanOrEqual(onePixel());

  // In as far as it goes: the largest zoom of the Settings, and no further.
  for (let turns = 0; (await zoomInButton(page).getAttribute("aria-disabled")) !== "true"; turns += 1) {
    expect(turns, "turns of the wheel before the largest zoom").toBeLessThan(MOST_PRESSES);
    await turn(-100);
  }
  view = await viewOf(page, map);
  expect(scaleOf(view, map), "the largest zoom").toBeCloseTo(largestScale(view, map, settings), 2);
  await turn(-100);
  expect(await viewOf(page, map), "at the largest zoom the wheel changes nothing").toEqual(view);

  // Out as far as it goes: the whole map, and no smaller.
  for (let turns = 0; (await zoomOutButton(page).getAttribute("aria-disabled")) !== "true"; turns += 1) {
    expect(turns, "turns of the wheel before the whole map").toBeLessThan(MOST_PRESSES);
    await turn(100);
  }
  await expect(fitButton(page)).toHaveAccessibleName(FITTED_NAME);
  const fitted = await viewOf(page, map);
  expectFitted(fitted, map, "wheeled out");
  await turn(100);
  expect(await viewOf(page, map), "fitted, the wheel changes nothing").toEqual(fitted);

  // It was the map that was zoomed, never the page.
  expect(await pageScale(), "the page's own zoom").toEqual(scaleOfPage);
  expect(await sidewaysSeen(page)).toEqual([]);
});

test("the grid overlay and the traced geometry stay on the image while it is zoomed and moved", async ({ page, images }) => {
  // The grid of 10 columns fills this image exactly, so its overlay is as large as the image.
  const map = mapOf(images.map1000x800);
  const settings = await openWatched(page);
  await load(page, map);
  await confirmGridAndChooseModel(page, settings);
  await startButton(page).click();
  await ended(page);
  await showMapColumn(page);

  const fitted = await viewOf(page, map);
  expectFitted(fitted, map, "after the trace");
  for (const kind of ["wall", "portal", "light"]) {
    expect(fitted.shapes.filter((shape) => shape.kind === kind).length, `${kind}s drawn`).toBeGreaterThan(0);
  }
  if (fitted.grid === null) throw new Error("The grid's overlay is not drawn.");

  // Where each item is on the image, as a share of its width and height: that is what must
  // not change, however the image is shown.
  const onImage = (view: View) =>
    view.shapes.map((shape) => ({
      kind: shape.kind,
      x: (shape.x - view.image.x) / view.image.width,
      y: (shape.y - view.image.y) / view.image.height,
    }));
  const places = onImage(fitted);
  // Not all in one spot: a layer left behind could not pass for one that moved.
  expect(new Set(places.map((place) => `${place.x.toFixed(3)} ${place.y.toFixed(3)}`)).size).toBeGreaterThan(2);

  /** The grid covers the image, and every item is where it was on the image. */
  const expectTogether = (view: View, state: string): void => {
    const grid = view.grid;
    if (grid === null) throw new Error(`${state}: the grid's overlay is not drawn.`);
    // The overlay's edge is drawn with a line of its own width: two pixels of leeway.
    for (const [side, of] of [
      ["left", (box: Box) => box.x],
      ["top", (box: Box) => box.y],
      ["right", right],
      ["bottom", bottom],
    ] as const) {
      expect(Math.abs(of(grid) - of(view.image)), `${state}: the grid's ${side} edge on the image's`).toBeLessThanOrEqual(
        2 * TOLERANCE_PX,
      );
    }
    expect(view.shapes.length, `${state}: the items drawn`).toBe(places.length);
    for (const [index, place] of places.entries()) {
      const shape = view.shapes[index];
      if (shape === undefined) continue;
      const expected = { x: view.image.x + place.x * view.image.width, y: view.image.y + place.y * view.image.height };
      expect(Math.abs(shape.x - expected.x), `${state}: ${place.kind} ${index + 1}, sideways`).toBeLessThanOrEqual(
        2 * TOLERANCE_PX,
      );
      expect(Math.abs(shape.y - expected.y), `${state}: ${place.kind} ${index + 1}, in height`).toBeLessThanOrEqual(
        2 * TOLERANCE_PX,
      );
    }
  };
  expectTogether(fitted, "fitted");

  // Zoomed in: everything is larger by the same amount, about the same middle.
  const zoomedIn = await zoomInUntilLarger(page, map);
  expect(zoomedIn.zoomed).toBe(true);
  expect(scaleOf(zoomedIn, map)).toBeGreaterThan(scaleOf(fitted, map));
  expectTogether(zoomedIn, "zoomed in");
  // The items did move on the screen: they are not simply where they were.
  const movedSince = (view: View, before: View): number =>
    view.shapes.filter((shape, index) => {
      const was = before.shapes[index];
      return was !== undefined && (Math.abs(shape.x - was.x) > TOLERANCE_PX || Math.abs(shape.y - was.y) > TOLERANCE_PX);
    }).length;
  expect(movedSince(zoomedIn, fitted), "items that moved with the zoom").toBeGreaterThan(places.length / 2);

  // Moved by dragging: the image, the grid and every item go the same way by the same distance.
  const drag = { x: -80, y: -50 };
  const middle = { x: zoomedIn.area.x + zoomedIn.area.width / 2, y: zoomedIn.area.y + zoomedIn.area.height / 2 };
  await page.mouse.move(middle.x, middle.y);
  await page.mouse.down();
  await page.mouse.move(middle.x + drag.x, middle.y + drag.y, { steps: 6 });
  await page.mouse.up();
  const dragged = await changedFrom(page, map, zoomedIn);
  expect(dragged.image.x - zoomedIn.image.x).toBeCloseTo(drag.x, 0);
  expect(dragged.image.y - zoomedIn.image.y).toBeCloseTo(drag.y, 0);
  expectTogether(dragged, "dragged");
  expect(movedSince(dragged, zoomedIn), "items that moved with the drag").toBe(places.length);
  if (dragged.grid === null || zoomedIn.grid === null) throw new Error("The grid's overlay is not drawn.");
  expect(dragged.grid.x - zoomedIn.grid.x, "the grid moved with the drag").toBeCloseTo(drag.x, 0);
  expect(dragged.grid.y - zoomedIn.grid.y).toBeCloseTo(drag.y, 0);

  // Moved with the keys, and zoomed once more where it now is.
  await mapView(page).focus();
  await page.keyboard.press("ArrowLeft");
  const keyed = await changedFrom(page, map, dragged);
  expectTogether(keyed, "moved with a key");
  await page.keyboard.press("+");
  const closer = await changedFrom(page, map, keyed);
  expectTogether(closer, "zoomed in again");

  // And back: the whole map, with everything where it was at the start.
  await fitButton(page).click();
  await expect(fitButton(page)).toHaveAccessibleName(FITTED_NAME);
  const again = await viewOf(page, map);
  expect(again).toEqual(fitted);
  expect(await sidewaysSeen(page)).toEqual([]);
});
