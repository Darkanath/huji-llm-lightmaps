// @vitest-environment node
// The test-only scenario of the performance test (e2e/stories/performance.spec.ts; T116 of
// feature 002, raised by T017 of feature 004): a trace that leaves 2,000 items on the map
// and sends 2,000 feed lines, changes and removals among them, the numbers of spec SC-019 of
// feature 004. It is made by a script, written into config/.e2e/ and mounted beside the
// scenarios of the image for that one test; it is never one of them. This checks what the script makes, and that
// the runner adds the mount for this scenario and for no other.
import { describe, expect, it } from "vitest";

import { CHANGE_LINES, FEED_LINES, LONG_FEED, longFeedScenario, PLACED_ITEMS } from "../e2e/fixtures/long-feed.mjs";
import { composeFilesFor, E2E_COMPOSE_FILE } from "../scripts/stack.mjs";

type Point = { u: number; v: number; snap: number };
type Scripted = { type: string; id?: string; text?: string; a?: Point; b?: Point; position?: Point | number; total?: number };
type Timed = { at: number; event: Scripted };

const scenario = longFeedScenario() as {
  description: string;
  providers_without_key: string[];
  upload: { reject: string | null };
  proposal: { available: boolean; source: string; cell_px: number };
  trace: { events: Timed[]; cost: { amount: number; currency: string } };
};
const events = scenario.trace.events;
const ofType = (...types: string[]): Timed[] => events.filter(({ event }) => types.includes(event.type));

describe("the long-feed scenario (SC-019)", () => {
  it("is named as the runner and the test name it", () => {
    expect(LONG_FEED).toBe("long-feed");
  });

  it("leaves exactly 2,000 items on the map: walls, portals and light sources, each id placed once, every one accepted", () => {
    expect(PLACED_ITEMS).toBe(2000);
    const items = ofType("wall_placed", "portal_placed", "light_placed");
    expect(new Set(items.map(({ event }) => event.id)).size).toBe(items.length);
    for (const type of ["wall_placed", "portal_placed", "light_placed"]) {
      expect(ofType(type).length).toBeGreaterThan(0);
    }
    // The map as the events leave it, and what was accepted of it.
    const onMap = new Set<string>();
    const accepted = new Set<string>();
    for (const { event } of events) {
      const named = event as { ids?: string[]; items?: { id: string }[]; state?: string };
      if (event.type.endsWith("_placed")) {
        expect(named.state).toBe("provisional");
        onMap.add(event.id ?? "");
      } else if (event.type === "items_removed") {
        for (const id of named.ids ?? []) expect(onMap.delete(id), `${id} was on the map`).toBe(true);
      } else if (event.type === "items_changed") {
        for (const { id } of named.items ?? []) expect(onMap.has(id), `${id} is on the map`).toBe(true);
      } else if (event.type === "items_accepted") {
        for (const id of named.ids ?? []) {
          expect(onMap.has(id), `${id} is on the map`).toBe(true);
          accepted.add(id);
        }
      }
    }
    expect(onMap.size).toBe(2000);
    expect(accepted).toEqual(onMap);
  });

  it("sends exactly 2,000 feed lines: reasoning, tool calls, some of which failed, and changes and removals", () => {
    expect(FEED_LINES).toBe(2000);
    expect(ofType("reasoning", "tool_call", "items_changed", "items_removed")).toHaveLength(2000);
    expect(ofType("items_changed", "items_removed")).toHaveLength(CHANGE_LINES);
    expect(ofType("items_changed").length).toBeGreaterThan(0);
    expect(ofType("items_removed").length).toBeGreaterThan(0);
    for (const { event } of ofType("items_changed", "items_removed")) {
      const said = event as { by?: string; reason?: string };
      expect(said.by).not.toBe("");
      expect(said.reason).not.toBe("");
    }
    expect(ofType("reasoning").length).toBeGreaterThan(0);
    const outcomes = new Set(ofType("tool_call").map(({ event }) => (event as { outcome?: string }).outcome));
    expect(outcomes).toEqual(new Set(["succeeded", "failed"]));
  });

  it("has lines of one line and lines that wrap at any supported width", () => {
    const lengths = ofType("reasoning").map(({ event }) => event.text?.length ?? 0);
    expect(Math.min(...lengths)).toBeLessThan(60);
    expect(Math.max(...lengths)).toBeGreaterThan(200);
    // Not one text repeated: the lines can be told apart when one is missing.
    expect(new Set(ofType("reasoning").map(({ event }) => event.text)).size).toBe(ofType("reasoning").length);
  });

  it("ends once, completed, at the end, and reports a cost", () => {
    expect(events.at(-1)).toEqual({ at: 1, event: { type: "completed" } });
    expect(ofType("completed", "failed", "capped")).toHaveLength(1);
    expect(scenario.trace.cost.amount).toBeGreaterThanOrEqual(0);
    expect(scenario.trace.cost.currency).toMatch(/^[A-Z]{3}$/);
  });

  it("is timed in order, every time a fraction of the duration", () => {
    let last = 0;
    for (const { at } of events) {
      expect(at).toBeGreaterThanOrEqual(last);
      expect(at).toBeLessThanOrEqual(1);
      last = at;
    }
    expect(events[0]?.at).toBe(0);
  });

  it("starts with its first phase and numbers its phases in order", () => {
    const phases = ofType("phase_started");
    expect(events[0]?.event.type).toBe("phase_started");
    expect(phases.length).toBeGreaterThanOrEqual(3);
    expect(phases.map(({ event }) => event.position)).toEqual(phases.map((_, index) => index + 1));
    for (const { event } of phases) expect(event.total).toBe(phases.length);
  });

  it("places every item inside the grid, whatever its size", () => {
    const points = events.flatMap(({ event }) =>
      [event.a, event.b, typeof event.position === "object" ? event.position : undefined].filter(
        (point): point is Point => point !== undefined,
      ),
    );
    expect(points.length).toBeGreaterThan(2000);
    for (const { u, v, snap } of points) {
      expect(u).toBeGreaterThanOrEqual(0);
      expect(u).toBeLessThanOrEqual(1);
      expect(v).toBeGreaterThanOrEqual(0);
      expect(v).toBeLessThanOrEqual(1);
      expect(Number.isInteger(snap) && snap >= 1).toBe(true);
    }
  });

  it("has the other parts a scenario file must have, and rejects no upload", () => {
    expect(scenario.description.length).toBeGreaterThan(0);
    expect(scenario.providers_without_key).toEqual([]);
    expect(scenario.upload).toEqual({ reject: null });
    expect(scenario.proposal).toEqual({ available: true, source: "detected", cell_px: expect.any(Number) });
  });

  it("is the same every time it is made", () => {
    expect(JSON.stringify(longFeedScenario())).toBe(JSON.stringify(scenario));
  });
});

describe("the compose files the runner starts the stand-in with", () => {
  it("for the long-feed scenario, the end-to-end file after whatever is already named", () => {
    expect(composeFilesFor(LONG_FEED, undefined)).toBe(`compose.yaml:${E2E_COMPOSE_FILE}`);
    expect(composeFilesFor(LONG_FEED, "compose.yaml:/elsewhere/offline.yaml")).toBe(
      `compose.yaml:/elsewhere/offline.yaml:${E2E_COMPOSE_FILE}`,
    );
  });

  it("is not named twice", () => {
    const once = composeFilesFor(LONG_FEED, undefined);
    expect(composeFilesFor(LONG_FEED, once)).toBe(once);
  });

  it("for every other scenario, and for none, what the caller's environment names, unchanged", () => {
    expect(composeFilesFor("success", undefined)).toBeUndefined();
    expect(composeFilesFor(undefined, undefined)).toBeUndefined();
    expect(composeFilesFor("success", "compose.yaml:/elsewhere/offline.yaml")).toBe(
      "compose.yaml:/elsewhere/offline.yaml",
    );
  });
});
