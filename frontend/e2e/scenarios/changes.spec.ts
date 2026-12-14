// The stand-in's "changes" scenario, through nginx (feature 004, T016): the walk of
// specs/004-orchestrated-trace/quickstart.md section 2. Items are placed as provisional,
// two of them move, two leave the map, one wall is opened into two pieces and a portal, and
// everything left is accepted. The switch "Segment the map" is off at first and is
// remembered over a reload.
//
// A trace is over in a couple of seconds, so what happens during it is not asked of the page
// from here: a recorder put into the page before it loads notes each piece of the events'
// stream and what the map and the feed showed after every change of the document, and the
// test reads the record once the trace has ended (as e2e/stories/us3-trace.spec.ts does).
// What the map should hold after each event is worked out here from the events the page
// itself received, and every state the screen showed must be one of those, in order: the
// map and the feed are never ahead of the events, behind one another, or in a state the
// events do not describe (spec SC-001, SC-010).
//
// One run stands for the "20 runs out of 20" of spec SC-001: the scenario is a fixed file
// played in a fixed order and the machine is a pure function of the events, so a second run
// can only repeat the first.
import type { Page } from "@playwright/test";

import type { TraceEvent } from "../../src/contract/generated/events";
import { expect, test } from "../fixtures/images";
import { expectNoAxeViolations } from "../support/axe";
import {
  choose,
  chooseButton,
  drawing,
  expectSimulatedMarker,
  mapOf,
  openWorkspace,
  stepHeader,
} from "../support/workspace";
import {
  drawnCounts,
  exportStep,
  feedLines,
  gridStep,
  incompleteWarning,
  liveStatus,
  modelStep,
  progress,
  reloadWorkspace,
  scenarioOf,
  startTrace,
  statedCounts,
  TRACE_ENDS_WITHIN,
  type Counts,
} from "./flow";

/** The columns `startTrace` confirms for the map of 2800 by 2100, and the cell they give. */
const COLUMNS = 20;
const CELL_PX = 2800 / COLUMNS;

const segmentSwitch = (page: Page) => modelStep(page).getByRole("switch", { name: "Segment the map" });

// ---------------------------------------------------------------------------------------
// The recorder
// ---------------------------------------------------------------------------------------

/** What the screen showed after one change of the document. */
type Shown = {
  /** Every item drawn on the map, one text each (kind, state, where), sorted. */
  shapes: string[];
  /** The lines of the feed that report a change, in order. */
  changes: string[];
};

type Recorded = { pieces: string[]; shown: Shown[] };

declare global {
  interface Window {
    recordedChanges?: Recorded;
  }
}

/** Puts the recorder into the page, before any of its own code runs. */
async function record(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const recorded: Recorded = { pieces: [], shown: [] };
    window.recordedChanges = recorded;

    const original = window.fetch.bind(window);
    window.fetch = async (...given: Parameters<typeof fetch>) => {
      const response = await original(...given);
      const [input] = given;
      const address = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (!/\/traces\/[^/]+\/events$/.test(new URL(address, location.href).pathname) || response.body === null) {
        return response;
      }
      const decoder = new TextDecoder();
      const noted = response.body.pipeThrough(
        new TransformStream<Uint8Array, Uint8Array>({
          transform(piece, controller) {
            recorded.pieces.push(decoder.decode(piece, { stream: true }));
            controller.enqueue(piece);
          },
        }),
      );
      return new Response(noted, { status: response.status, statusText: response.statusText, headers: response.headers });
    };

    const round = (value: number): number => Math.round(value * 1000) / 1000;
    const numbers = (element: Element | null, names: readonly string[]): number[] =>
      names.map((name) => round(Number(element?.getAttribute(name))));
    /** One item drawn, as the test writes the item it expects (`written`, below). */
    const describe = (shape: Element): string => {
      const kind = shape.getAttribute("data-shape") ?? "";
      const state = shape.getAttribute("data-state") ?? "";
      if (kind === "light") {
        // The middle of the diamond: the mean of its corners.
        const corners = (shape.querySelector("polygon")?.getAttribute("points") ?? "")
          .trim()
          .split(/\s+/)
          .map((corner) => corner.split(",").map(Number));
        const mean = (index: number): number =>
          round(corners.reduce((sum, corner) => sum + (corner[index] ?? Number.NaN), 0) / corners.length);
        return `light ${state} ${mean(0)},${mean(1)}`;
      }
      const line = kind === "portal" ? shape.querySelector('line[data-part="dash"]') : shape.querySelector("line");
      const [x1, y1, x2, y2] = numbers(line, ["x1", "y1", "x2", "y2"]);
      return `${kind} ${state} ${x1},${y1} ${x2},${y2}`;
    };
    const text = (element: Element): string => (element.textContent ?? "").replace(/\s+/g, " ").trim();

    const look = (): void => {
      const now: Shown = {
        shapes: [...document.querySelectorAll('[data-layer="geometry"] [data-shape]')].map(describe).sort(),
        changes: [...document.querySelectorAll('aside li[data-kind="change"]')].map(text),
      };
      const last = recorded.shown.at(-1);
      if (last === undefined || JSON.stringify(last) !== JSON.stringify(now)) recorded.shown.push(now);
    };
    new MutationObserver(look).observe(document, {
      subtree: true,
      childList: true,
      characterData: true,
      attributes: true,
    });
  });
}

/** The events the page received, in order, and what the screen showed. */
async function received(page: Page): Promise<{ events: TraceEvent[]; shown: Shown[] }> {
  const recorded = await page.evaluate(() => window.recordedChanges);
  if (recorded === undefined) throw new Error("The page has no recorder.");
  const events: TraceEvent[] = [];
  const messages = recorded.pieces.join("").replace(/\r\n?/g, "\n").split("\n\n");
  for (const message of messages) {
    const data = message
      .split("\n")
      .filter((line) => line.startsWith("data:"))
      .map((line) => line.slice("data:".length).trimStart())
      .join("\n");
    if (data !== "") events.push(JSON.parse(data) as TraceEvent);
  }
  return { events, shown: recorded.shown };
}

// ---------------------------------------------------------------------------------------
// What the events say is on the map
// ---------------------------------------------------------------------------------------

type Cell = { x: number; y: number };
type Item =
  | { kind: "wall" | "portal"; state: string; a: Cell; b: Cell }
  | { kind: "light"; state: string; position: Cell };

const px = (cells: number): number => Math.round(cells * CELL_PX * 1000) / 1000;

/** One item as the recorder writes the item drawn. */
function written(item: Item): string {
  if (item.kind === "light") return `light ${item.state} ${px(item.position.x)},${px(item.position.y)}`;
  return `${item.kind} ${item.state} ${px(item.a.x)},${px(item.a.y)} ${px(item.b.x)},${px(item.b.y)}`;
}

/** What the screen shows after a number of the events: the items, and how many change lines. */
type Step = { shapes: string[]; changes: number; items: Map<string, Item> };

/** The state before any event, and then after each one. */
function stepsOf(events: readonly TraceEvent[]): Step[] {
  const items = new Map<string, Item>();
  let changes = 0;
  const step = (): Step => ({ shapes: [...items.values()].map(written).sort(), changes, items: new Map(items) });
  const held = (id: string): Item => {
    const item = items.get(id);
    if (item === undefined) throw new Error(`An event names "${id}", which is not on the map.`);
    return item;
  };
  const steps = [step()];
  for (const event of events) {
    switch (event.type) {
      case "wall_placed":
        items.set(event.id, { kind: "wall", state: event.state ?? "accepted", a: event.a, b: event.b });
        break;
      case "portal_placed":
        items.set(event.id, { kind: "portal", state: event.state ?? "accepted", a: event.a, b: event.b });
        break;
      case "light_placed":
        items.set(event.id, { kind: "light", state: event.state ?? "accepted", position: event.position });
        break;
      case "items_changed":
        for (const changed of event.items) {
          const item = held(changed.id);
          items.set(
            changed.id,
            item.kind === "light"
              ? { ...item, position: changed["position"] as Cell }
              : { ...item, a: changed["a"] as Cell, b: changed["b"] as Cell },
          );
        }
        changes += 1;
        break;
      case "items_removed":
        for (const id of event.ids) {
          held(id);
          items.delete(id);
        }
        changes += 1;
        break;
      case "wall_opened":
        held(event.wall_id);
        items.delete(event.wall_id);
        for (const piece of event.pieces) items.set(piece.id, { kind: "wall", state: piece.state, a: piece.a, b: piece.b });
        items.set(event.portal.id, { kind: "portal", state: event.portal.state, a: event.portal.a, b: event.portal.b });
        changes += 1;
        break;
      case "items_accepted":
        for (const id of event.ids) items.set(id, { ...held(id), state: "accepted" });
        break;
      default:
        break;
    }
    steps.push(step());
  }
  return steps;
}

const countsOf = (items: ReadonlyMap<string, Item>): Counts => {
  const of = (kind: Item["kind"]): number => [...items.values()].filter((item) => item.kind === kind).length;
  return { walls: of("wall"), portals: of("portal"), lights: of("light") };
};

const same = (shown: Shown, step: Step): boolean =>
  shown.changes.length === step.changes &&
  shown.shapes.length === step.shapes.length &&
  shown.shapes.every((shape, index) => shape === step.shapes[index]);

// The tag is written out in full: the runner (scripts/e2e.mjs) finds the scenarios to run by
// reading the test files for them.
test.describe("the scenario of a trace whose geometry changes", { tag: "@scenario:changes" }, () => {
  const played = scenarioOf("changes");

  test("the switch is off at first and remembered over a reload; items appear as provisional, two move, two leave, one wall is opened, all are accepted; the map and the feed follow the events at every step and the counts stated are the items drawn", async ({
    page,
    images,
  }) => {
    expect(played.ending).toBe("completed");
    const map = mapOf(images.map2800x2100);
    await record(page);
    await openWorkspace(page);

    // Step 2 of the walk: the switch stands in the Model step, off; turned on, it is still
    // on after the page is loaded anew.
    await choose(page, chooseButton(page), map);
    await expect(drawing(page, map.name)).toBeVisible();
    await expect(gridStep(page).getByText("Looking for a grid in the image")).toHaveCount(0);
    await gridStep(page).getByRole("button", { name: "Confirm grid" }).click();
    await expect(stepHeader(page, "Model")).toHaveAttribute("aria-expanded", "true");
    await expect(segmentSwitch(page)).toBeVisible();
    await expect(segmentSwitch(page)).not.toBeChecked();
    await segmentSwitch(page).check();
    await expect(segmentSwitch(page)).toBeChecked();
    await expectNoAxeViolations(page);

    const settings = await reloadWorkspace(page);
    expect(settings.offers_segmentation).toBe(true);

    // Steps 1 and 3: the map, the grid, the model, and the trace is running.
    await startTrace(page, map, settings, played);
    await expect(segmentSwitch(page)).toBeChecked();
    await expect(segmentSwitch(page)).toHaveAttribute("aria-disabled", "true");

    await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true", TRACE_ENDS_WITHIN);
    await expect(liveStatus(page)).toContainText("Trace complete");
    await expect(progress(page)).toHaveCount(0);

    const { events, shown } = await received(page);
    const steps = stepsOf(events);
    const last = steps.at(-1);
    if (last === undefined) throw new Error("No step.");

    // The stream is the scenario's: two changes, two removals and one opened wall.
    const moved = events.filter((event) => event.type === "items_changed");
    const removed = events.filter((event) => event.type === "items_removed");
    const opened = events.filter((event) => event.type === "wall_opened");
    expect([moved.length, removed.length, opened.length]).toEqual([2, 2, 1]);

    // Every state the screen showed is the state after some number of the events, and the
    // screen only ever went forward through them: the map and the feed's change lines
    // together, at every step.
    let reached = 0;
    const reachedSteps: number[] = [];
    shown.forEach((state, index) => {
      const at = steps.findIndex((step, position) => position >= reached && same(state, step));
      expect(
        at,
        `state ${index} of the screen (${state.shapes.length} items, ${state.changes.length} change lines) is what the events give, at or after event ${reached}:\n${state.shapes.join("\n")}`,
      ).not.toBe(-1);
      reached = at;
      reachedSteps.push(at);
    });
    // The ending event changes nothing on the map, so the last state shown is compared
    // itself and not by its place among the steps.
    const final = shown.at(-1);
    expect(final !== undefined && same(final, last), "the screen ended on the state after the last event").toBe(true);

    // Step 3, as it was seen: items with the provisional look; each item that left was on
    // the map before it left, and each item that moved was seen where it first stood.
    const seen = new Set(reachedSteps);
    const stepBefore = (event: TraceEvent): number => events.indexOf(event);
    expect(shown.some((state) => state.shapes.some((shape) => shape.includes(" provisional "))), "provisional items were drawn").toBe(true);
    for (const event of [...moved, ...removed, ...opened]) {
      // The state after the events before this one; any earlier state since the item was
      // placed holds it too, so one of those having been shown is enough.
      const before = stepBefore(event);
      const ids =
        event.type === "items_changed"
          ? event.items.map((item) => item.id)
          : event.type === "items_removed"
            ? event.ids
            : event.type === "wall_opened"
              ? [event.wall_id]
              : [];
      for (const id of ids) {
        const wasShown = [...seen].some((position) => position <= before && steps[position]?.items.has(id) === true);
        expect(wasShown, `"${id}" was on the map before the ${event.type} event that names it`).toBe(true);
      }
      expect([...seen].some((position) => position > before), `the screen showed a state after the ${event.type} event`).toBe(true);
    }

    // At the end everything left is accepted, and none of what left is drawn.
    expect(last.shapes.length).toBeGreaterThan(0);
    expect(last.shapes.filter((shape) => !shape.includes(" accepted "))).toEqual([]);
    expect(final?.shapes).toEqual(last.shapes);

    // Step 4: the counts stated are the items drawn, which are what the events leave, which
    // are what the backend counted (SC-010).
    const counts = await drawnCounts(page, map);
    expect(counts).toEqual(countsOf(last.items));
    expect(await statedCounts(page)).toEqual(counts);
    const ending = events.at(-1);
    if (ending?.type !== "completed") throw new Error("The stream did not end with a completed trace.");
    expect({ walls: ending.counts.walls, portals: ending.counts.portals, lights: ending.counts.lights }).toEqual(counts);

    // The feed: one line for each change, removal and opened wall, in the order sent, each
    // with who made it and why, in the backend's words. They are there whatever the
    // tool-call setting is.
    const changeLines = feedLines(page).and(page.locator('[data-kind="change"]'));
    const told = [...moved, ...removed, ...opened].sort((one, other) => one.seq - other.seq);
    await expect(changeLines).toHaveCount(told.length);
    for (const [index, event] of told.entries()) {
      const line = changeLines.nth(index);
      const happened =
        event.type === "items_changed"
          ? `changed ${event.items.length} item`
          : event.type === "items_removed"
            ? `removed ${event.ids.length} item`
            : "opened a wall";
      await expect(line).toContainText(`${event.by} ${happened}`);
      await expect(line).toContainText(event.reason);
      await expect(line.locator('[data-mark="change"]')).toHaveCount(1);
    }
    expect(final?.changes).toHaveLength(told.length);

    // The Export step: the result is ready and nothing warns of an incomplete trace.
    await expect(stepHeader(page, "Export")).toContainText("Ready");
    await expect(exportStep(page).getByText(/^The file will contain /)).toBeVisible();
    await expect(incompleteWarning(page)).toHaveCount(0);
    await expectSimulatedMarker(page);
    await expectNoAxeViolations(page);
  });
});
