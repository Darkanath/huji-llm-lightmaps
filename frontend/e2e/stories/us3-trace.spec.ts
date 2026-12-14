// User Story 3, through nginx (T085): acceptance scenarios 1 to 7 of spec.md, with the
// stand-in in its successful scenario. A trace is started and watched: the phases, the feed
// and the geometry appear as they are sent, in order and before the trace ends, and the
// summary states what was drawn. Scenario 8, the confirmation on starting again with a
// result, is in confirmations.spec.ts (T104).
//
// Also here, as the plan's first risk check: the events reach the page one by one through
// nginx, not held back and delivered together; and closing the page stops the trace, as the
// stand-in's own log says.
//
// A trace is over in a couple of seconds, so what happens during it is not asked of the
// page from here, which would be too slow to be sure of: a recorder put into the page before
// it loads notes when each piece of the stream arrived and what the screen showed after
// every change, and the test reads the record once the trace has ended. Every name, text
// and count expected is taken from the events the page itself received or from its
// Settings, never from this file.
import type { Locator, Page } from "@playwright/test";

import { compose, STANDIN } from "../../scripts/stack.mjs";
import type { Settings, TraceStarted } from "../../src/contract/generated/api";
import type { TraceEvent } from "../../src/contract/generated/events";
import { expect, test } from "../fixtures/images";
import { expectNoAxeViolations } from "../support/axe";
import {
  choose,
  chooseButton,
  drawing,
  mapArea,
  mapHeader,
  mapOf,
  openWorkspace,
  panel,
  showMapColumn,
  showPanel,
  stepHeader,
  type GivenFile,
  type GivenMap,
} from "../support/workspace";

const MAPS_PATH = "/api/v1/maps";
const TRACES_PATH = "/api/v1/traces";

/** The longest an item may take from its event to the map (SC-007). */
const DRAWN_WITHIN_MS = 1000;

/** What the Map step says while a trace is running (FR-019). */
const MAP_LOCKED = "The map cannot be replaced while a trace is running. Cancel the trace first, or wait for it to end.";

// ---------------------------------------------------------------------------------------
// The parts of the screen
// ---------------------------------------------------------------------------------------

const gridStep = (page: Page) => panel(page).getByRole("region", { name: "Grid" });
const modelStep = (page: Page) => panel(page).getByRole("region", { name: "Model", exact: true });
const modelList = (page: Page) => modelStep(page).getByRole("radiogroup");
const startButton = (page: Page) => modelStep(page).getByRole("button", { name: "Start trace" });
const cancelButton = (page: Page) => modelStep(page).getByRole("button", { name: "Cancel trace" });
const toolCallsBox = (page: Page) => modelStep(page).getByRole("checkbox", { name: /tool calls/i });
const statusArea = (page: Page) => page.getByRole("region", { name: "Trace status" });
const liveStatus = (page: Page) => statusArea(page).getByRole("status");
const progress = (page: Page) => statusArea(page).getByRole("progressbar", { name: "Trace progress" });
const feed = (page: Page) => page.getByRole("region", { name: "Model thinking" });
const feedLines = (page: Page) => feed(page).getByRole("listitem");
const legend = (page: Page) => page.getByRole("region", { name: "Legend" });
const gridSwitch = (page: Page) => mapHeader(page).getByRole("switch", { name: "Grid" });
const geometrySwitch = (page: Page) => mapHeader(page).getByRole("switch", { name: "Traced geometry" });
/** The items drawn on the map, of one kind or of all. */
const drawn = (page: Page, map: GivenMap, kind?: "wall" | "portal" | "light"): Locator =>
  drawing(page, map.name).locator(
    `[data-layer="geometry"] ${kind === undefined ? "[data-shape]" : `[data-shape="${kind}"]`}`,
  );

// ---------------------------------------------------------------------------------------
// The recorder
// ---------------------------------------------------------------------------------------

/** What the screen showed after one change, and when. */
type Shown = {
  /** Milliseconds on the page's own clock. */
  at: number;
  /** How many items are drawn on the map. */
  items: number;
  /** The lines of the feed, in order. */
  feed: string[];
  /** The text of the status area's live region. */
  status: string;
  /** Whether the progress indicator of a running trace is there. */
  running: boolean;
  /** The name of the button of the Model step. */
  button: string;
  /** Whether the tool-call checkbox is ticked; null while the Model step is closed. */
  toolCalls: boolean | null;
};

type Recorded = {
  /** Every piece of the events' stream as it was read, with when. */
  pieces: { at: number; text: string }[];
  /** What the screen showed after every change of it. */
  shown: Shown[];
};

declare global {
  interface Window {
    recorded?: Recorded;
  }
}

/**
 * Puts the recorder into the page, before any of its own code runs. It reads the stream as
 * the page does, by passing each piece on untouched and noting when it came; and it looks at
 * the screen after every change of the document.
 */
async function record(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const recorded: Recorded = { pieces: [], shown: [] };
    window.recorded = recorded;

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
            recorded.pieces.push({ at: performance.now(), text: decoder.decode(piece, { stream: true }) });
            controller.enqueue(piece);
          },
        }),
      );
      return new Response(noted, { status: response.status, statusText: response.statusText, headers: response.headers });
    };

    const text = (element: Element | null): string => (element?.textContent ?? "").replace(/\s+/g, " ").trim();
    const look = (): void => {
      const status = document.querySelector('section[aria-labelledby="status-heading"]');
      // The feed is the body of step 5, in the panel, not in the status area.
      const feedBox =
        [...document.querySelectorAll("aside h3")].find((heading) => text(heading) === "Model thinking")?.parentElement ?? null;
      const now: Shown = {
        at: performance.now(),
        items: document.querySelectorAll('[data-layer="geometry"] [data-shape]').length,
        feed: [...(feedBox?.querySelectorAll("li") ?? [])].map(text),
        status: text(status?.querySelector("output") ?? null),
        running: (status?.querySelector('progress, [role="progressbar"]') ?? null) !== null,
        button: [...document.querySelectorAll("aside button")].map(text).find((name) => /trace$/i.test(name)) ?? "",
        // Not the switch "Segment the map", which is a checkbox too and stands above it.
        toolCalls:
          document.querySelector<HTMLInputElement>('aside input[type="checkbox"]:not([role="switch"])')?.checked ?? null,
      };
      const last = recorded.shown.at(-1);
      const same =
        last !== undefined &&
        last.items === now.items &&
        last.status === now.status &&
        last.running === now.running &&
        last.button === now.button &&
        last.toolCalls === now.toolCalls &&
        last.feed.length === now.feed.length &&
        last.feed.every((line, index) => line === now.feed[index]);
      if (!same) recorded.shown.push(now);
    };
    new MutationObserver(look).observe(document, {
      subtree: true,
      childList: true,
      characterData: true,
      attributes: true,
    });
  });
}

/** One event of the stream, with when the piece that completed it was read. */
type Received = { at: number; event: TraceEvent };

/** The events the page received, in order, each with when it arrived, and the pieces they came in. */
async function received(page: Page): Promise<{ events: Received[]; pieces: number; shown: Shown[] }> {
  const recorded = await page.evaluate(() => window.recorded);
  if (recorded === undefined) throw new Error("The page has no recorder.");
  const events: Received[] = [];
  let waiting = "";
  for (const piece of recorded.pieces) {
    waiting += piece.text.replace(/\r\n?/g, "\n");
    // A message of the stream ends with an empty line; its `data:` lines are the event.
    for (let end = waiting.indexOf("\n\n"); end !== -1; end = waiting.indexOf("\n\n")) {
      const message = waiting.slice(0, end);
      waiting = waiting.slice(end + 2);
      const data = message
        .split("\n")
        .filter((line) => line.startsWith("data:"))
        .map((line) => line.slice("data:".length).trimStart())
        .join("\n");
      if (data !== "") events.push({ at: piece.at, event: JSON.parse(data) as TraceEvent });
    }
  }
  return { events, pieces: recorded.pieces.length, shown: recorded.shown };
}

// ---------------------------------------------------------------------------------------
// Getting to a trace
// ---------------------------------------------------------------------------------------

type Prepared = {
  settings: Settings;
  map: GivenMap;
  /** The model chosen: the first one offered by a provider that has a key. */
  model: { id: string; name: string };
};

/** Opens the workspace, loads a map of 1000 by 800 and confirms a grid of 10 columns (cells of 100). */
async function prepare(page: Page, map: GivenMap): Promise<Prepared> {
  await record(page);
  const settings = await openWorkspace(page);
  await choose(page, chooseButton(page), map);
  await expect(drawing(page, map.name)).toBeVisible();
  await expect(gridStep(page).getByText("Looking for a grid in the image")).toHaveCount(0);
  await gridStep(page).getByRole("textbox", { name: "Columns" }).fill("10");
  await gridStep(page).getByRole("button", { name: "Confirm grid" }).click();
  await expect(stepHeader(page, "Model")).toHaveAttribute("aria-expanded", "true");

  const model = settings.providers.find((provider) => provider.key_present)?.models[0];
  if (model === undefined) throw new Error("The settings offer no model of a provider with a key.");
  await modelList(page).getByRole("radio", { name: model.name }).check();
  return { settings, map, model };
}

const isStart = (address: string, method: string): boolean =>
  method === "POST" && new URL(address).pathname === TRACES_PATH;

/** Chooses Start trace and returns the backend's answer. */
async function start(page: Page): Promise<TraceStarted> {
  const answered = page.waitForResponse((response) => isStart(response.url(), response.request().method()));
  await startButton(page).click();
  const response = await answered;
  expect(response.status()).toBe(201);
  return (await response.json()) as TraceStarted;
}

/** Waits until the trace has ended on the screen. */
async function ended(page: Page): Promise<void> {
  await expect(startButton(page).or(stepHeader(page, "Export"))).not.toHaveCount(0);
  await expect(progress(page)).toHaveCount(0, { timeout: 15_000 });
  await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true");
}

const placed = (event: TraceEvent): boolean =>
  event.type === "wall_placed" || event.type === "portal_placed" || event.type === "light_placed";

const ofType = <T extends TraceEvent["type"]>(events: readonly Received[], type: T) =>
  events.map(({ event }) => event).filter((event): event is Extract<TraceEvent, { type: T }> => event.type === type);

/** Drops a file on the target: a real drop, with a `DataTransfer` made in the page. */
async function drop(page: Page, target: Locator, file: GivenFile): Promise<void> {
  const dataTransfer = await page.evaluateHandle(
    ({ name, mimeType, base64 }) => {
      const transfer = new DataTransfer();
      const bytes = Uint8Array.from(atob(base64), (character) => character.charCodeAt(0));
      transfer.items.add(new File([bytes], name, { type: mimeType }));
      return transfer;
    },
    { name: file.name, mimeType: file.mimeType, base64: file.buffer.toString("base64") },
  );
  await target.dispatchEvent("dragenter", { dataTransfer });
  await target.dispatchEvent("dragover", { dataTransfer });
  await target.dispatchEvent("drop", { dataTransfer });
  await dataTransfer.dispose();
}

// ---------------------------------------------------------------------------------------
// Scenario 1: starting
// ---------------------------------------------------------------------------------------

test("Start trace becomes Cancel trace in the same place, the model list is locked, and the status area shows the first phase, its position, the model and a progress indicator", async ({
  page,
  images,
}) => {
  const { map, model } = await prepare(page, mapOf(images.map1000x800));
  await expect(startButton(page)).not.toHaveAttribute("aria-disabled", "true");
  // Wholly in view first, so that pressing it scrolls nothing and the two places compare.
  await startButton(page).scrollIntoViewIfNeeded();
  await startButton(page).hover();
  const place = await startButton(page).boundingBox();

  await start(page);

  // While it runs: the other button, where the first one was, and the list locked. Where
  // the panel is a drawer, Start trace closed it; opened again, the button is in that place.
  await showPanel(page);
  await expect(cancelButton(page)).toBeVisible();
  await expect(startButton(page)).toHaveCount(0);
  expect(await cancelButton(page).boundingBox()).toEqual(place);
  await expect(modelList(page)).toHaveAttribute("aria-disabled", "true");
  await expect(modelList(page)).toHaveAccessibleDescription(/while a trace is running/i);
  await expect(progress(page)).toBeVisible();
  await expectNoAxeViolations(page);

  await ended(page);
  const { events, shown } = await received(page);
  const [first] = ofType(events, "phase_started");
  if (first === undefined) throw new Error("The stream had no phase.");

  // The first phase was on the screen by its name, with its position and the model, beside
  // the progress indicator and the Cancel trace button.
  const duringFirst = shown.filter((state) => state.status.includes(first.name));
  expect(duringFirst.length, `the phase "${first.name}" in the status area`).toBeGreaterThan(0);
  for (const state of duringFirst) {
    expect(state.status).toContain(`${first.position} of ${first.total}`);
    expect(state.status).toContain(model.name);
    expect(state.running).toBe(true);
    expect(state.button).toBe("Cancel trace");
  }

  // Every phase was shown, in the order sent.
  const names = ofType(events, "phase_started").map((phase) => phase.name);
  const seen = shown.map((state) => names.find((name) => state.status.includes(name))).filter((name) => name !== undefined);
  expect(seen.filter((name, index) => name !== seen[index - 1])).toEqual(names);
  expect(await drawn(page, map).count()).toBeGreaterThan(0);
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// Scenarios 2 and 3, and the stream through nginx
// ---------------------------------------------------------------------------------------

test("events arrive one by one through nginx; each item is on the map within a second of its event, while the trace is running; the feed's lines are in the order received", async ({
  page,
  images,
}) => {
  const { map } = await prepare(page, mapOf(images.map1000x800));
  await start(page);
  await ended(page);
  const { events, pieces, shown } = await received(page);

  // In order, with nothing missing.
  expect(events.map(({ event }) => event.seq)).toEqual(events.map((_event, index) => index + 1));
  const last = events.at(-1);
  const first = events[0];
  if (first === undefined || last === undefined) throw new Error("The stream had no event.");
  expect(last.event.type).toBe("completed");

  // One by one: the stream came in many pieces over the length of the trace, not together
  // at its end. A proxy that held the response back would deliver one piece.
  const items = events.filter(({ event }) => placed(event));
  expect(items.length).toBeGreaterThan(2);
  expect(pieces, "pieces the stream was read in").toBeGreaterThan(events.length / 2);
  const spread = last.at - first.at;
  expect(spread, "milliseconds from the first event to the last").toBeGreaterThan(1000);
  const firstItem = items[0] as Received;
  expect(last.at - firstItem.at, "milliseconds the first item arrived before the ending").toBeGreaterThan(500);

  // Scenario 2: the n-th item sent is the n-th drawn, within a second, the trace still running.
  items.forEach((item, index) => {
    const state = shown.find((candidate) => candidate.items >= index + 1);
    if (state === undefined) throw new Error(`Item ${index + 1} was never drawn.`);
    expect(state.at - item.at, `milliseconds from event ${item.event.seq} to the map`).toBeLessThan(DRAWN_WITHIN_MS);
    expect(state.at, `item ${index + 1} drawn before the ending arrived`).toBeLessThan(last.at + DRAWN_WITHIN_MS);
    expect(state.running, `the trace running when item ${index + 1} was drawn`).toBe(true);
  });
  // Never more on the map than was sent by then.
  for (const state of shown) {
    const sentByThen = items.filter((item) => item.at <= state.at).length;
    expect(state.items).toBeLessThanOrEqual(sentByThen);
  }

  // Scenario 3: reasoning and tool calls, in the order received, each tool call with its outcome.
  const lines = events
    .map(({ event }) => event)
    .filter((event) => event.type === "reasoning" || event.type === "tool_call");
  expect(lines.length).toBeGreaterThan(2);
  const finalFeed = await feedLines(page).allInnerTexts();
  expect(finalFeed).toHaveLength(lines.length);
  lines.forEach((event, index) => {
    const line = finalFeed[index] ?? "";
    if (event.type === "reasoning") expect(line).toContain(event.text);
    if (event.type === "tool_call") {
      expect(line).toContain(event.tool);
      expect(line).toContain(event.outcome_summary);
    }
  });
  // And it grew a line at a time while the trace ran: every state of it is the start of the last.
  const growing = shown.filter((state) => state.running && state.feed.length > 0);
  expect(growing.length).toBeGreaterThan(2);
  const unspaced = (line: string): string => line.replace(/\s+/g, "");
  for (const state of shown) {
    expect(state.feed.map(unspaced)).toEqual(finalFeed.slice(0, state.feed.length).map(unspaced));
  }
  expect(await drawn(page, map).count()).toBe(items.length);
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// Scenario 4: the tool-call checkbox
// ---------------------------------------------------------------------------------------

test("with the tool-call checkbox off the feed shows reasoning only; turned on during the trace, the tool calls received appear in their places", async ({
  page,
  images,
}) => {
  await prepare(page, mapOf(images.map1000x800));
  await toolCallsBox(page).uncheck();
  await expectNoAxeViolations(page);
  await start(page);

  // During the trace, once something has been said.
  await expect(feedLines(page)).not.toHaveCount(0);
  // Start trace closed the drawer, where the panel is one: the checkbox is reached by opening it.
  await showPanel(page);
  await toolCallsBox(page).check();

  await ended(page);
  const { events, shown } = await received(page);
  const tools = ofType(events, "tool_call").map((event) => event.tool);
  const reasoning = ofType(events, "reasoning").map((event) => event.text);
  expect(tools.length).toBeGreaterThan(0);

  // Off: lines of reasoning only, though tool calls had been received.
  const off = shown.filter((state) => state.feed.length > 0 && state.toolCalls === false && state.running);
  expect(off.length, "states of the feed with the checkbox off, during the trace").toBeGreaterThan(0);
  for (const state of off) {
    for (const line of state.feed) {
      expect(reasoning.some((text) => line.includes(text)), `a line of reasoning: ${line}`).toBe(true);
    }
  }

  // Turned on while the trace was still running.
  expect(shown.some((state) => state.toolCalls === true && state.running)).toBe(true);

  // On: every line received, in the order received.
  const lines = events.map(({ event }) => event).filter((event) => event.type === "reasoning" || event.type === "tool_call");
  const finalFeed = await feedLines(page).allInnerTexts();
  expect(finalFeed).toHaveLength(lines.length);
  lines.forEach((event, index) => {
    expect(finalFeed[index] ?? "").toContain(event.type === "reasoning" ? event.text : event.tool);
  });

  // And off again, after the trace: the reasoning only, still in order.
  await stepHeader(page, "Model").click();
  await toolCallsBox(page).uncheck();
  await expect(feedLines(page)).toHaveCount(reasoning.length);
  const without = await feedLines(page).allTextContents();
  reasoning.forEach((text, index) => expect(without[index] ?? "").toContain(text));
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// Scenarios 5, 6 and 7: the ending, the switches and the legend
// ---------------------------------------------------------------------------------------

test("on completion the status area shows the counts, the model, the time and the cost; the counts equal the items drawn; the feed stays; Start trace is back; and the Export step opens", async ({
  page,
  images,
}) => {
  const { map, model } = await prepare(page, mapOf(images.map1000x800));
  await start(page);
  await ended(page);
  const { events } = await received(page);
  const [completed] = ofType(events, "completed");
  if (completed === undefined) throw new Error("The trace did not complete.");

  // What is drawn is what was sent, and what the ending counts (SC-010).
  const walls = await drawn(page, map, "wall").count();
  const portals = await drawn(page, map, "portal").count();
  const lights = await drawn(page, map, "light").count();
  expect({ walls, portals, lights }).toEqual({
    walls: ofType(events, "wall_placed").length,
    portals: ofType(events, "portal_placed").length,
    lights: ofType(events, "light_placed").length,
  });
  expect({ walls, portals, lights }).toEqual(completed.counts);

  const status = liveStatus(page);
  await expect(status).toContainText("Trace complete");
  await expect(status).toContainText(new RegExp(`(?<!\\d)${walls} wall`));
  await expect(status).toContainText(new RegExp(`(?<!\\d)${portals} portal`));
  await expect(status).toContainText(new RegExp(`(?<!\\d)${lights} light`));
  await expect(status).toContainText(completed.model?.name ?? model.name);
  // The time and the cost the backend reported, in the screen's own form.
  await expect(status).toContainText(/\d\s?(s|sec|seconds?)\b|\d:\d\d/);
  if (completed.cost !== null && completed.cost !== undefined) {
    await expect(status).toContainText(String(completed.cost.amount));
  }

  // The feed stays, the Export step is open, and the Model step is as before the trace.
  await expect(feedLines(page)).not.toHaveCount(0);
  await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true");
  await expectNoAxeViolations(page);
  await stepHeader(page, "Model").click();
  await expect(startButton(page)).toBeVisible();
  await expect(startButton(page)).not.toHaveAttribute("aria-disabled", "true");
  await expect(cancelButton(page)).toHaveCount(0);
  await expect(modelList(page)).not.toHaveAttribute("aria-disabled", "true");
  await expect(modelList(page).getByRole("radio", { name: model.name })).toBeChecked();
  await expectNoAxeViolations(page);
});

test("the geometry switch hides and shows the traced geometry, the grid switch the grid; and the legend names walls, portals and light sources with marks of different shapes", async ({
  page,
  images,
}) => {
  const { map } = await prepare(page, mapOf(images.map1000x800));
  await start(page);
  await ended(page);
  const all = await drawn(page, map).count();
  expect(all).toBeGreaterThan(0);
  const grid = drawing(page, map.name).locator("pattern");
  await expect(grid).toHaveCount(1);

  // The switches are in the map column: the drawer the ended trace opened is closed first.
  await showMapColumn(page);
  await geometrySwitch(page).click();
  await expect(geometrySwitch(page)).not.toBeChecked();
  await expect(drawn(page, map)).toHaveCount(0);
  await expectNoAxeViolations(page);
  await expect(grid).toHaveCount(1);
  await geometrySwitch(page).click();
  await expect(drawn(page, map)).toHaveCount(all);

  await gridSwitch(page).click();
  await expect(grid).toHaveCount(0);
  await expectNoAxeViolations(page);
  await expect(drawn(page, map)).toHaveCount(all);
  await gridSwitch(page).click();
  await expect(grid).toHaveCount(1);

  // The legend, beneath the map: one entry each, and each mark the shape drawn on the map;
  // and after them the entry of an item that can still change, in the provisional look
  // (feature 004, contract 1.1.0).
  const entries = legend(page).getByRole("listitem");
  await expect(entries).toHaveText([/Walls/, /Portals/, /Light sources/, /Can still change/]);
  const marks = await entries.evaluateAll((items) =>
    items.map((item) => {
      const mark = item.querySelector("[data-shape]");
      return [mark?.getAttribute("data-shape") ?? null, mark?.getAttribute("data-state") ?? null];
    }),
  );
  expect(marks).toEqual([
    ["wall", "accepted"],
    ["portal", "accepted"],
    ["light", "accepted"],
    ["wall", "provisional"],
  ]);
  for (const kind of ["wall", "portal", "light"] as const) {
    expect(await drawn(page, map, kind).count(), `${kind}s on the map`).toBeGreaterThan(0);
  }
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// A file dropped during a trace (FR-019)
// ---------------------------------------------------------------------------------------

test("a file dropped on the map while the trace runs sends no request, leaves the map and the trace as they are, and shows the Map step's reason", async ({
  page,
  images,
}) => {
  const { map } = await prepare(page, mapOf(images.map1000x800));
  const submissions: string[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST" && new URL(request.url()).pathname === MAPS_PATH) submissions.push(request.url());
  });

  await start(page);
  await expect(drawn(page, map)).not.toHaveCount(0);
  await drop(page, drawing(page, map.name), mapOf(images.map2000x1500, "another.png"));

  await expect(mapArea(page).getByRole("status")).toHaveText(MAP_LOCKED);
  await expect(progress(page)).toBeVisible();
  await expect(drawing(page, map.name)).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expectNoAxeViolations(page);

  // The trace goes on to its end, on the same map.
  await ended(page);
  const { events } = await received(page);
  expect(events.at(-1)?.event.type).toBe("completed");
  expect(await drawn(page, map).count()).toBe(events.filter(({ event }) => placed(event)).length);
  await expect(drawing(page, map.name)).toBeVisible();
  expect(submissions).toEqual([]);
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// Closing the page (CR-010)
// ---------------------------------------------------------------------------------------

test("closing the page stops the trace, as the stand-in's log says", async ({ page, images }) => {
  const { map } = await prepare(page, mapOf(images.map1000x800));
  const { trace_id: traceId } = await start(page);
  await expect(drawn(page, map)).not.toHaveCount(0);
  await expect(progress(page)).toBeVisible();

  await page.close();

  // The stand-in says how each trace ended. This one was dropped: nobody was reading.
  await expect
    .poll(() => compose(["logs", "--no-color", "--since", "2m", STANDIN]), { timeout: 15_000 })
    .toMatch(new RegExp(`trace ${traceId} ended: dropped\\b`));
  expect(compose(["logs", "--no-color", "--since", "2m", STANDIN])).not.toMatch(
    new RegExp(`trace ${traceId} ended: completed`),
  );
});
