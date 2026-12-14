import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import type {
  Completed,
  ItemsAccepted,
  ItemsChanged,
  ItemsRemoved,
  LightPlaced,
  PhaseStarted,
  PortalPlaced,
  Reasoning,
  ToolCall,
  TraceEvent,
  WallOpened,
  WallPlaced,
} from "../contract/generated/events";
import {
  idleTrace,
  isEnded,
  itemCount,
  reduceTrace,
  reduceTraceBatch,
  shownCounts,
  visibleFeed,
  type EndedTrace,
  type RunningTrace,
  type TraceInput,
  type TraceState,
  type TraceStatus,
} from "./machine";

// The recorded sequences of the contract. Every phase name, tool name and line of text in
// these tests comes from them, so none is written in this folder (SC-015).
const examples = join(import.meta.dirname, "../../../contracts/workspace/v1/examples");

function recorded(name: string): TraceEvent[] {
  return readFileSync(join(examples, `${name}.jsonl`), "utf8")
    .split("\n")
    .filter((line) => line.trim() !== "")
    .map((line) => JSON.parse(line) as TraceEvent);
}

const completedSequence = recorded("completed");

function first<T extends TraceEvent>(type: T["type"]): T {
  const found = completedSequence.find((candidate) => candidate.type === type);
  if (found === undefined) throw new Error(`completed.jsonl holds no ${type}`);
  return found as T;
}

const traceId = completedSequence[0]?.trace_id ?? "";
const phaseEvent = first<PhaseStarted>("phase_started");
const reasoningEvent = first<Reasoning>("reasoning");
const toolCallEvent = first<ToolCall>("tool_call");
const wallEvent = first<WallPlaced>("wall_placed");
const portalEvent = first<PortalPlaced>("portal_placed");
const lightEvent = first<LightPlaced>("light_placed");
const completedEvent = first<Completed>("completed");
const failedEvent = recorded("failed").at(-1) as TraceEvent;
const cappedEvent = recorded("capped").at(-1) as TraceEvent;
const cancelledEvent = recorded("cancelled").at(-1) as TraceEvent;

// A grid that holds every item of the recorded sequences.
const columns = 8;
const rows = 6;
const model = { id: "m-1", name: "Model one" };

const started: TraceInput = { kind: "started", traceId, model, columns, rows };
const cancelRequested: TraceInput = { kind: "cancel_requested" };
const streamLost: TraceInput = { kind: "stream_lost" };
const reset: TraceInput = { kind: "reset" };

function event(value: TraceEvent, seq?: number): TraceInput {
  return { kind: "event", event: seq === undefined ? value : { ...value, seq } };
}

function run(inputs: readonly TraceInput[], from: TraceState = idleTrace): TraceState {
  return inputs.reduce(reduceTrace, from);
}

function replay(events: readonly TraceEvent[]): TraceState {
  return run([started, ...events.map((value) => event(value))]);
}

function running(state: TraceState): RunningTrace {
  if (state.status !== "running") throw new Error(`expected running, got ${state.status}`);
  return state;
}

function ended(state: TraceState): EndedTrace {
  if (!isEnded(state)) throw new Error(`expected an ended state, got ${state.status}`);
  return state;
}

const freshlyStarted = run([started]);

describe("trace started", () => {
  it("goes from idle to running with empty feed and geometry", () => {
    expect(freshlyStarted).toEqual({
      status: "running",
      traceId,
      model,
      grid: { columns, rows },
      phase: null,
      feed: [],
      walls: [],
      portals: [],
      lights: [],
      ignoredIds: new Set(),
      lastSeq: 0,
      cancelRequested: false,
    });
  });

  it.each(["completed", "failed", "capped", "cancelled"])(
    "replaces the feed and geometry of a trace that ended %s",
    (name) => {
      const before = replay(recorded(name));
      expect(before.status).toBe(name);
      const after = run([{ kind: "started", traceId: "another", model, columns, rows }], before);
      expect(after).toEqual({ ...freshlyStarted, traceId: "another" });
    },
  );

  it("replaces a connection-lost trace too, and clears the cancel request", () => {
    const before = run([started, event(wallEvent, 1), cancelRequested, streamLost]);
    expect(run([started], before)).toEqual(freshlyStarted);
  });

  it("changes nothing while a trace is running (FR-053)", () => {
    const before = run([started, event(wallEvent, 1)]);
    const after = run([{ kind: "started", traceId: "another", model, columns, rows }], before);
    expect(after).toBe(before);
  });
});

describe("running", () => {
  it("phase_started replaces the phase", () => {
    const one = running(run([started, event(phaseEvent, 1)]));
    expect(one.phase).toEqual({
      name: phaseEvent.name,
      position: phaseEvent.position,
      total: phaseEvent.total,
    });
    const next: PhaseStarted = { ...phaseEvent, seq: 2, position: 2, name: `${phaseEvent.name}!` };
    const two = running(run([event(next)], one));
    expect(two.phase).toEqual({ name: next.name, position: 2, total: phaseEvent.total });
    expect(two.lastSeq).toBe(2);
    expect(two.feed).toEqual([]);
  });

  it("reasoning and tool_call are appended to the feed in order", () => {
    const state = running(
      run([started, event(reasoningEvent, 1), event(toolCallEvent, 2), event(reasoningEvent, 3)]),
    );
    expect(state.feed).toEqual([
      { kind: "reasoning", seq: 1, text: reasoningEvent.text },
      {
        kind: "tool_call",
        seq: 2,
        tool: toolCallEvent.tool,
        requestSummary: toolCallEvent.request_summary,
        outcome: toolCallEvent.outcome,
        outcomeSummary: toolCallEvent.outcome_summary,
      },
      { kind: "reasoning", seq: 3, text: reasoningEvent.text },
    ]);
    expect(state.lastSeq).toBe(3);
  });

  it("a wall, a portal and a light inside the grid are added", () => {
    const state = running(
      run([started, event(wallEvent, 1), event(portalEvent, 2), event(lightEvent, 3)]),
    );
    // The recorded sequence of 1.0.0 states no state: an item without one is accepted.
    expect(state.walls).toEqual([{ id: wallEvent.id, a: wallEvent.a, b: wallEvent.b, state: "accepted" }]);
    expect(state.portals).toEqual([
      { id: portalEvent.id, a: portalEvent.a, b: portalEvent.b, state: "accepted" },
    ]);
    expect(state.lights).toEqual([{ id: lightEvent.id, position: lightEvent.position, state: "accepted" }]);
    expect(state.feed).toEqual([]);
    expect(itemCount(state)).toBe(3);
  });

  it("the edges of the grid are inside it, and positions may be fractional (CR-001)", () => {
    const corner: WallPlaced = { ...wallEvent, seq: 1, a: { x: 0, y: 0 }, b: { x: columns, y: rows } };
    const light: LightPlaced = { ...lightEvent, seq: 2, position: { x: columns - 0.5, y: 0.25 } };
    const state = running(run([started, event(corner), event(light)]));
    expect(state.walls).toHaveLength(1);
    expect(state.lights).toHaveLength(1);
    expect(state.feed).toEqual([]);
  });

  const outside: [string, TraceEvent][] = [
    ["a wall whose first end is left of the grid", { ...wallEvent, a: { x: -0.1, y: 1 } }],
    ["a wall whose second end is right of the grid", { ...wallEvent, b: { x: columns + 0.1, y: 1 } }],
    ["a wall whose end is above the grid", { ...wallEvent, a: { x: 1, y: -1 } }],
    ["a portal whose end is below the grid", { ...portalEvent, b: { x: 1, y: rows + 1 } }],
    ["a light right of the grid", { ...lightEvent, position: { x: columns + 1, y: 1 } }],
    ["a light below the grid", { ...lightEvent, position: { x: 1, y: rows + 0.01 } }],
  ];

  it.each(outside)("%s is not added, is noted in the feed, and the trace continues", (_name, item) => {
    const state = running(run([started, event(reasoningEvent, 1), event(item, 2)]));
    expect(itemCount(state)).toBe(0);
    expect(state.feed.at(-1)).toEqual({ kind: "item_ignored", seq: 2, cause: "outside_grid" });
    expect(state.lastSeq).toBe(2);

    const after = running(run([event(wallEvent, 3)], state));
    expect(after.walls).toHaveLength(1);
  });

  it("an event that does not validate is noted in the feed and the trace continues", () => {
    const state = running(
      run([started, event(reasoningEvent, 1), { kind: "invalid_event", seq: 2 }, event(wallEvent, 3)]),
    );
    expect(state.feed).toEqual([
      { kind: "reasoning", seq: 1, text: reasoningEvent.text },
      { kind: "item_ignored", seq: 2, cause: "invalid_event" },
    ]);
    expect(state.walls).toHaveLength(1);
    expect(state.lastSeq).toBe(3);
  });

  it("an invalid event whose position could not be read takes the next position", () => {
    const state = running(
      run([started, event(reasoningEvent, 1), { kind: "invalid_event", seq: null }, event(wallEvent, 3)]),
    );
    expect(state.feed.at(-1)).toEqual({ kind: "item_ignored", seq: 2, cause: "invalid_event" });
    expect(state.walls).toHaveLength(1);
  });

  it("cancel failed clears the flag and changes nothing else: the cancel can be asked for again", () => {
    const before = running(run([started, event(phaseEvent, 1), event(wallEvent, 2)]));
    const asked = run([cancelRequested], before);
    const after = run([{ kind: "cancel_failed" }], asked);
    expect(after).toEqual(before);
    expect(run([cancelRequested], after)).toEqual(asked);
  });

  it("cancel failed changes nothing where no cancel is awaited: running, ended or idle", () => {
    const before = run([started, event(wallEvent, 1)]);
    expect(run([{ kind: "cancel_failed" }], before)).toBe(before);
    const over = run([cancelRequested, event(cancelledEvent, 2)], before);
    expect(over.status).toBe("cancelled");
    expect(run([{ kind: "cancel_failed" }], over)).toBe(over);
    expect(run([{ kind: "cancel_failed" }], idleTrace)).toBe(idleTrace);
  });

  it("cancel requested sets the flag and changes nothing else", () => {
    const before = running(run([started, event(phaseEvent, 1), event(wallEvent, 2)]));
    const after = run([cancelRequested], before);
    expect(after).toEqual({ ...before, cancelRequested: true });

    const later = running(run([event(wallEvent, 3)], after));
    expect(later.status).toBe("running");
    expect(later.cancelRequested).toBe(true);
    expect(later.walls).toHaveLength(2);
  });

  it("an event of another trace changes nothing", () => {
    const before = run([started, event(wallEvent, 1)]);
    const foreign = { ...completedEvent, trace_id: `${traceId}-other`, seq: 2 };
    expect(run([event(foreign)], before)).toBe(before);
    // Not even its position in the sequence counts.
    const gap = { ...wallEvent, trace_id: `${traceId}-other`, seq: 40 };
    expect(run([event(gap)], before)).toBe(before);
  });
});

describe("endings", () => {
  it("completed stores the summary", () => {
    const state = ended(run([started, event(wallEvent, 1), event(completedEvent, 2)]));
    expect(state.status).toBe("completed");
    expect(state.counts).toEqual({
      walls: completedEvent.counts.walls,
      portals: completedEvent.counts.portals,
      lights: completedEvent.counts.lights,
    });
    expect(state.elapsedSeconds).toBe(completedEvent.elapsed_seconds);
    expect(state.cost).toEqual({
      amount: completedEvent.cost.amount,
      currency: completedEvent.cost.currency,
    });
    expect(state.reason).toBeNull();
    expect(state.model).toEqual({ id: completedEvent.model.id, name: completedEvent.model.name });
    expect(state.walls).toHaveLength(1);
    expect(state.lastSeq).toBe(2);
  });

  it("cancelled stores the summary, with no time and no cost when the backend gives none", () => {
    const state = ended(run([started, event(cancelledEvent, 1)]));
    expect(state.status).toBe("cancelled");
    expect(state.elapsedSeconds).toBeNull();
    expect(state.cost).toBeNull();
    expect(state.reason).toBeNull();
    expect(state.model).toEqual(model);
  });

  it("an ending that leaves time and cost out stores none", () => {
    const bare = { ...cancelledEvent, seq: 1 } as Record<string, unknown>;
    delete bare["elapsed_seconds"];
    delete bare["cost"];
    const state = ended(run([started, event(bare as TraceEvent)]));
    expect(state.elapsedSeconds).toBeNull();
    expect(state.cost).toBeNull();
  });

  it("failed stores the backend's reason and the summary", () => {
    const state = ended(run([started, event(failedEvent, 1)]));
    expect(state.status).toBe("failed");
    expect(state.reason).toEqual({ source: "backend", text: (failedEvent as { reason: string }).reason });
    expect(state.elapsedSeconds).toBe((failedEvent as { elapsed_seconds: number }).elapsed_seconds);
    expect(state.cost).not.toBeNull();
  });

  it("capped stores the backend's reason and the summary", () => {
    const state = ended(run([started, event(cappedEvent, 1)]));
    expect(state.status).toBe("capped");
    expect(state.reason).toEqual({ source: "backend", text: (cappedEvent as { reason: string }).reason });
    expect(state.cost).not.toBeNull();
  });

  it("cancel requested then completed shows completed", () => {
    const state = run([started, event(wallEvent, 1), cancelRequested, event(completedEvent, 2)]);
    expect(state.status).toBe("completed");
  });
});

describe("connection lost", () => {
  const received = [started, event(phaseEvent, 1), event(reasoningEvent, 2), event(wallEvent, 3)];

  function expectLost(state: TraceState): void {
    const before = running(run(received));
    const lost = ended(state);
    expect(lost.status).toBe("failed");
    expect(lost.reason).toEqual({ source: "connection_lost" });
    // Everything received is kept.
    expect(lost.feed).toEqual(before.feed);
    expect(lost.walls).toEqual(before.walls);
    expect(lost.phase).toEqual(before.phase);
    expect(lost.lastSeq).toBe(3);
    // Counts are taken from what was received.
    expect(lost.counts).toEqual({ walls: 1, portals: 0, lights: 0 });
    expect(lost.elapsedSeconds).toBeNull();
    expect(lost.cost).toBeNull();
  }

  it("a lost stream gives failed and keeps everything received", () => {
    expectLost(run([...received, streamLost]));
  });

  it("a gap in seq gives failed and the event is not applied", () => {
    expectLost(run([...received, event(wallEvent, 5)]));
  });

  it("a repeated seq gives failed", () => {
    expectLost(run([...received, event(wallEvent, 3)]));
  });

  it("an ending event after a gap does not count as the ending", () => {
    expectLost(run([...received, event(completedEvent, 9)]));
  });

  it("an invalid event out of sequence gives failed", () => {
    expectLost(run([...received, { kind: "invalid_event", seq: 7 }]));
  });

  it("a stream that does not start at 1 gives failed", () => {
    const state = ended(run([started, event(phaseEvent, 2)]));
    expect(state.reason).toEqual({ source: "connection_lost" });
    expect(state.phase).toBeNull();
  });
});

describe("after the ending (CR-003)", () => {
  const endings: [TraceStatus, TraceState][] = [
    ["completed", replay(recorded("completed"))],
    ["failed", replay(recorded("failed"))],
    ["capped", replay(recorded("capped"))],
    ["cancelled", replay(recorded("cancelled"))],
    ["failed", run([started, event(wallEvent, 1), streamLost])],
  ];

  it.each(endings)("a trace that ended %s ignores every later input but start and reset", (status, state) => {
    expect(state.status).toBe(status);
    const next = ended(state).lastSeq + 1;
    const later: TraceInput[] = [
      event(wallEvent, next),
      event(reasoningEvent, next),
      event(phaseEvent, next),
      event(completedEvent, next),
      event(failedEvent, next),
      event(cancelledEvent, next),
      event(wallEvent, next + 5),
      { kind: "invalid_event", seq: next },
      cancelRequested,
      streamLost,
    ];
    for (const input of later) expect(reduceTrace(state, input)).toBe(state);
  });
});

describe("reset", () => {
  it.each([
    ["idle", idleTrace],
    ["running", run([started, event(wallEvent, 1)])],
    ["completed", replay(recorded("completed"))],
    ["failed", replay(recorded("failed"))],
    ["capped", replay(recorded("capped"))],
    ["cancelled", replay(recorded("cancelled"))],
  ])("from %s clears everything", (_name, state) => {
    expect(run([reset], state)).toEqual({ status: "idle" });
  });
});

describe("idle", () => {
  it("ignores everything but a start", () => {
    const inputs: TraceInput[] = [
      event(wallEvent, 1),
      event(completedEvent, 1),
      { kind: "invalid_event", seq: 1 },
      cancelRequested,
      streamLost,
    ];
    for (const input of inputs) expect(reduceTrace(idleTrace, input)).toBe(idleTrace);
    expect(itemCount(idleTrace)).toBe(0);
    expect(shownCounts(idleTrace)).toEqual({ walls: 0, portals: 0, lights: 0 });
    expect(visibleFeed(idleTrace, true)).toEqual([]);
  });
});

describe("the recorded sequences (SC-010)", () => {
  it.each(["completed", "failed", "capped", "cancelled"])(
    "%s ends in its state with counts equal to the items held",
    (name) => {
      const events = recorded(name);
      const state = ended(replay(events));
      expect(state.status).toBe(name);
      expect(state.counts).toEqual({
        walls: state.walls.length,
        portals: state.portals.length,
        lights: state.lights.length,
      });
      expect(shownCounts(state)).toEqual(state.counts);
      expect(itemCount(state)).toBe(state.walls.length + state.portals.length + state.lights.length);
      expect(state.lastSeq).toBe(events.length);
      expect(state.feed.some((entry) => entry.kind === "item_ignored")).toBe(false);
      expect(state.feed).toHaveLength(
        events.filter((value) => value.type === "reasoning" || value.type === "tool_call").length,
      );
    },
  );
});

describe("the feed and the tool-call checkbox (FR-038)", () => {
  const state = replay(recorded("completed"));

  it("stores tool calls whatever is shown", () => {
    const stored = ended(state).feed;
    expect(stored.filter((entry) => entry.kind === "tool_call")).toHaveLength(
      completedSequence.filter((value) => value.type === "tool_call").length,
    );
  });

  it("shows them in their original positions when asked, and leaves them out otherwise", () => {
    expect(visibleFeed(state, true)).toEqual(ended(state).feed);
    const without = visibleFeed(state, false);
    expect(without.some((entry) => entry.kind === "tool_call")).toBe(false);
    expect(without).toEqual(ended(state).feed.filter((entry) => entry.kind !== "tool_call"));
  });

  it("keeps the notes of ignored items when tool calls are hidden", () => {
    const noted = run([started, event(toolCallEvent, 1), { kind: "invalid_event", seq: 2 }]);
    expect(visibleFeed(noted, false)).toEqual([{ kind: "item_ignored", seq: 2, cause: "invalid_event" }]);
  });
});

describe("shown counts while running", () => {
  it("are the items received so far", () => {
    const state = run([started, event(wallEvent, 1), event(wallEvent, 2), event(lightEvent, 3)]);
    expect(shownCounts(state)).toEqual({ walls: 2, portals: 0, lights: 1 });
  });
});

describe("a batch of inputs", () => {
  const inputs: TraceInput[] = [
    started,
    ...completedSequence.slice(0, 6).map((value) => event(value)),
    { kind: "invalid_event", seq: 7 },
    cancelRequested,
  ];

  it("gives the state that one input at a time gives", () => {
    for (const name of ["completed", "failed", "capped", "cancelled"]) {
      const all = [started, ...recorded(name).map((value) => event(value))];
      expect(reduceTraceBatch(idleTrace, all)).toEqual(run(all));
    }
    expect(reduceTraceBatch(idleTrace, inputs)).toEqual(run(inputs));
    expect(reduceTraceBatch(idleTrace, [...inputs, streamLost, started])).toEqual(freshlyStarted);
    expect(reduceTraceBatch(run(inputs), [reset])).toEqual(idleTrace);
  });

  it("returns the same state when nothing changes", () => {
    const state = run(inputs);
    expect(reduceTraceBatch(state, [])).toBe(state);
    const foreign = { ...wallEvent, trace_id: `${traceId}-other` };
    expect(reduceTraceBatch(state, [event(foreign), event(foreign)])).toBe(state);
  });

  it("never changes the state it was given, nor the arrays that state holds", () => {
    const before = running(run(inputs.slice(0, 4)));
    const snapshot = structuredClone(before);
    const feed = before.feed;
    const walls = before.walls;

    const after = running(reduceTraceBatch(before, inputs.slice(4)));
    expect(before).toEqual(snapshot);
    expect(before.feed).toBe(feed);
    expect(before.walls).toBe(walls);
    expect(after.feed).not.toBe(feed);
    expect(after.feed.length).toBeGreaterThan(feed.length);

    // A second batch from the same state is not disturbed by the first.
    const again = running(reduceTraceBatch(before, inputs.slice(4)));
    expect(again).toEqual(after);
    expect(again.feed).not.toBe(after.feed);
  });

  it("leaves untouched lists as they were, so what renders them need not render again", () => {
    const before = running(run([started, event(wallEvent, 1)]));
    const after = running(reduceTraceBatch(before, [event(reasoningEvent, 2), event(reasoningEvent, 3)]));
    expect(after.walls).toBe(before.walls);
    expect(after.portals).toBe(before.portals);
    expect(after.lights).toBe(before.lights);
    expect(after.feed).toHaveLength(2);
  });
});

// Contract 1.1.0: items that change, leave the map and are accepted (CR-011, CR-015).
describe("geometry that changes", () => {
  // Who changed something and why are the backend's words: taken from the recorded sequence.
  const changesSequence = recorded("changes");
  const changesGrid: TraceInput = { kind: "started", traceId, model, columns: 40, rows: 30 };

  function firstChange<T extends TraceEvent>(type: T["type"]): T {
    const found = changesSequence.find((candidate) => candidate.type === type);
    if (found === undefined) throw new Error(`changes.jsonl holds no ${type}`);
    return found as T;
  }

  const changedEvent = firstChange<ItemsChanged>("items_changed");
  const removedEvent = firstChange<ItemsRemoved>("items_removed");
  const openedEvent = firstChange<WallOpened>("wall_opened");
  const acceptedEvent = firstChange<ItemsAccepted>("items_accepted");

  const wall = (id: string, y: number, state?: "provisional" | "accepted"): WallPlaced => ({
    ...wallEvent,
    id,
    a: { x: 1, y },
    b: { x: 5, y },
    ...(state === undefined ? {} : { state }),
  });
  const portal = (id: string, y: number): PortalPlaced => ({
    ...portalEvent,
    id,
    a: { x: 2, y },
    b: { x: 3, y },
    state: "provisional",
  });
  const light = (id: string, x: number): LightPlaced => ({
    ...lightEvent,
    id,
    position: { x, y: 2 },
    state: "provisional",
  });

  /** Two walls, two portals and two lights, all provisional, at positions 1 to 6. */
  const placed: TraceInput[] = [
    started,
    event(wall("w1", 1, "provisional"), 1),
    event(wall("w2", 2, "provisional"), 2),
    event(portal("p1", 3), 3),
    event(portal("p2", 4), 4),
    event(light("l1", 1), 5),
    event(light("l2", 2), 6),
  ];
  const next = 7;

  function after(...events: TraceEvent[]): TraceState {
    return run([...placed, ...events.map((value, index) => event(value, next + index))]);
  }

  function ids(state: RunningTrace | EndedTrace): Record<"walls" | "portals" | "lights", string[]> {
    return {
      walls: state.walls.map((item) => item.id),
      portals: state.portals.map((item) => item.id),
      lights: state.lights.map((item) => item.id),
    };
  }

  describe("the state of a placed item", () => {
    it("is the one the event states", () => {
      const state = running(
        run([started, event(wall("w1", 1, "provisional"), 1), event(wall("w2", 2, "accepted"), 2)]),
      );
      expect(state.walls.map((item) => item.state)).toEqual(["provisional", "accepted"]);
      expect(running(run(placed)).portals.map((item) => item.state)).toEqual(["provisional", "provisional"]);
      expect(running(run(placed)).lights.map((item) => item.state)).toEqual(["provisional", "provisional"]);
    });

    it("is accepted when the event states none", () => {
      const noState: TraceEvent[] = [wall("w1", 1), { ...portalEvent }, { ...lightEvent }];
      const state = running(run([started, ...noState.map((value, index) => event(value, index + 1))]));
      expect([state.walls[0]?.state, state.portals[0]?.state, state.lights[0]?.state]).toEqual([
        "accepted",
        "accepted",
        "accepted",
      ]);
    });
  });

  describe("items_changed", () => {
    const moved: ItemsChanged = {
      ...changedEvent,
      items: [
        { id: "w2", a: { x: 0, y: 6 }, b: { x: 8, y: 6 } },
        { id: "p1", a: { x: 4, y: 3 }, b: { x: 5, y: 3 } },
        { id: "l2", position: { x: 7.5, y: 0.5 } },
      ],
    };

    it("redraws each named item at its new position, and nothing else of it changes", () => {
      const before = running(run(placed));
      const state = running(run([event(moved, next)], before));
      expect(state.walls).toEqual([
        before.walls[0],
        { id: "w2", a: { x: 0, y: 6 }, b: { x: 8, y: 6 }, state: "provisional" },
      ]);
      expect(state.portals).toEqual([
        { id: "p1", a: { x: 4, y: 3 }, b: { x: 5, y: 3 }, state: "provisional" },
        before.portals[1],
      ]);
      expect(state.lights).toEqual([
        before.lights[0],
        { id: "l2", position: { x: 7.5, y: 0.5 }, state: "provisional" },
      ]);
      expect(state.lastSeq).toBe(next);
      // The items that were not named are the same objects: what draws them need not draw again.
      expect(state.walls[0]).toBe(before.walls[0]);
      expect(state.lights[0]).toBe(before.lights[0]);
    });

    it("keeps the state of an accepted item", () => {
      const state = running(
        after({ ...acceptedEvent, ids: ["w2"] }, { ...moved, items: [{ id: "w2", a: { x: 0, y: 0 }, b: { x: 1, y: 1 } }] }),
      );
      expect(state.walls[1]).toEqual({ id: "w2", a: { x: 0, y: 0 }, b: { x: 1, y: 1 }, state: "accepted" });
    });

    it("is one line of the feed, with who, why and how many items", () => {
      expect(running(after(moved)).feed).toEqual([
        { kind: "change", seq: next, what: "changed", by: moved.by, reason: moved.reason, count: 3 },
      ]);
    });
  });

  describe("items_removed", () => {
    const removed: ItemsRemoved = { ...removedEvent, ids: ["w1", "p2", "l1"] };

    it("takes each named item off the map, and the counts follow", () => {
      const state = running(after(removed));
      expect(ids(state)).toEqual({ walls: ["w2"], portals: ["p1"], lights: ["l2"] });
      expect(shownCounts(state)).toEqual({ walls: 1, portals: 1, lights: 1 });
      expect(itemCount(state)).toBe(3);
    });

    it("is one line of the feed, with who, why and how many items", () => {
      expect(running(after(removed)).feed).toEqual([
        { kind: "change", seq: next, what: "removed", by: removed.by, reason: removed.reason, count: 3 },
      ]);
    });

    it("can empty the map", () => {
      const state = running(after({ ...removedEvent, ids: ["w1", "w2", "p1", "p2", "l1", "l2"] }));
      expect(itemCount(state)).toBe(0);
    });
  });

  describe("wall_opened", () => {
    const opened: WallOpened = {
      ...openedEvent,
      wall_id: "w1",
      pieces: [
        { id: "w3", a: { x: 1, y: 1 }, b: { x: 2, y: 1 }, state: "provisional" },
        { id: "w4", a: { x: 3, y: 1 }, b: { x: 5, y: 1 }, state: "accepted" },
      ],
      portal: { id: "p3", a: { x: 2, y: 1 }, b: { x: 3, y: 1 }, state: "provisional" },
    };

    it("takes the wall off the map and puts its pieces and the portal on it, in one step", () => {
      const state = running(after(opened));
      expect(ids(state)).toEqual({ walls: ["w2", "w3", "w4"], portals: ["p1", "p2", "p3"], lights: ["l1", "l2"] });
      expect(state.walls.slice(1)).toEqual([
        { id: "w3", a: { x: 1, y: 1 }, b: { x: 2, y: 1 }, state: "provisional" },
        { id: "w4", a: { x: 3, y: 1 }, b: { x: 5, y: 1 }, state: "accepted" },
      ]);
      expect(state.portals[2]).toEqual({ id: "p3", a: { x: 2, y: 1 }, b: { x: 3, y: 1 }, state: "provisional" });
      expect(shownCounts(state)).toEqual({ walls: 3, portals: 3, lights: 2 });
    });

    it("may leave no piece of the wall", () => {
      const state = running(after({ ...opened, pieces: [] }));
      expect(ids(state)).toEqual({ walls: ["w2"], portals: ["p1", "p2", "p3"], lights: ["l1", "l2"] });
    });

    it("is one line of the feed about one wall, with who and why", () => {
      expect(running(after(opened)).feed).toEqual([
        { kind: "change", seq: next, what: "opened", by: opened.by, reason: opened.reason, count: 1 },
      ]);
    });
  });

  describe("items_accepted", () => {
    const accepted: ItemsAccepted = { ...acceptedEvent, ids: ["w2", "p1", "l1"] };

    it("makes each named item accepted and leaves the others as they are", () => {
      const before = running(run(placed));
      const state = running(run([event(accepted, next)], before));
      expect(state.walls.map((item) => item.state)).toEqual(["provisional", "accepted"]);
      expect(state.portals.map((item) => item.state)).toEqual(["accepted", "provisional"]);
      expect(state.lights.map((item) => item.state)).toEqual(["accepted", "provisional"]);
      expect(state.walls[1]).toEqual({ ...before.walls[1], state: "accepted" });
      expect(state.walls[0]).toBe(before.walls[0]);
      expect(ids(state)).toEqual(ids(before));
    });

    it("has no line in the feed", () => {
      expect(running(after(accepted)).feed).toEqual([]);
    });

    it("leaves an item that is already accepted as it is", () => {
      const once = running(after(accepted));
      const twice = running(run([event(accepted, next + 1)], once));
      expect(twice.walls[1]).toBe(once.walls[1]);
      expect(twice.lastSeq).toBe(next + 1);
    });
  });

  describe("an event naming an item the screen does not hold (CR-015)", () => {
    const unknown: [string, TraceEvent][] = [
      ["a change", { ...changedEvent, items: [{ id: "w9", a: { x: 0, y: 0 }, b: { x: 1, y: 1 } }] }],
      ["a change of a light", { ...changedEvent, items: [{ id: "l9", position: { x: 1, y: 1 } }] }],
      ["a removal", { ...removedEvent, ids: ["w9"] }],
      ["an opened wall", { ...openedEvent, wall_id: "w9", pieces: [] }],
      ["an acceptance", { ...acceptedEvent, ids: ["w9"] }],
      // The right identifier for another kind of item is not the item either.
      ["a change giving a light two ends", { ...changedEvent, items: [{ id: "l1", a: { x: 0, y: 0 }, b: { x: 1, y: 1 } }] }],
      ["a change giving a wall a position", { ...changedEvent, items: [{ id: "w1", position: { x: 1, y: 1 } }] }],
      ["an opened portal", { ...openedEvent, wall_id: "p1", pieces: [] }],
      // One known item beside the unknown one: nothing of the event is applied.
      ["a removal of a known and an unknown item", { ...removedEvent, ids: ["w1", "w9"] }],
      [
        "a change of a known and an unknown item",
        {
          ...changedEvent,
          items: [
            { id: "w1", a: { x: 0, y: 0 }, b: { x: 1, y: 1 } },
            { id: "w9", a: { x: 0, y: 0 }, b: { x: 1, y: 1 } },
          ],
        },
      ],
      ["an acceptance of a known and an unknown item", { ...acceptedEvent, ids: ["w1", "w9"] }],
      // Removed earlier in the same event: named twice.
      ["a removal naming an item twice", { ...removedEvent, ids: ["w1", "w1"] }],
    ];

    it.each(unknown)("%s ends the trace as a lost stream does, and is not applied", (_name, value) => {
      const before = running(run(placed));
      const lost = ended(after(value));
      expect(lost.status).toBe("failed");
      expect(lost.reason).toEqual({ source: "connection_lost" });
      expect(lost.walls).toEqual(before.walls);
      expect(lost.portals).toEqual(before.portals);
      expect(lost.lights).toEqual(before.lights);
      expect(lost.feed).toEqual(before.feed);
      expect(lost.lastSeq).toBe(next - 1);
      expect(lost.counts).toEqual({ walls: 2, portals: 2, lights: 2 });
      expect(lost.elapsedSeconds).toBeNull();
      expect(lost.cost).toBeNull();
    });

    it("an item removed earlier is no longer held", () => {
      const lost = ended(after({ ...removedEvent, ids: ["w1"] }, { ...acceptedEvent, ids: ["w1"] }));
      expect(lost.reason).toEqual({ source: "connection_lost" });
      expect(lost.counts).toEqual({ walls: 1, portals: 2, lights: 2 });
    });

    it("an opened wall is no longer held, and its pieces are", () => {
      const opened: WallOpened = {
        ...openedEvent,
        wall_id: "w1",
        pieces: [{ id: "w3", a: { x: 1, y: 1 }, b: { x: 2, y: 1 }, state: "provisional" }],
        portal: { id: "p3", a: { x: 2, y: 1 }, b: { x: 5, y: 1 }, state: "provisional" },
      };
      expect(running(after(opened, { ...acceptedEvent, ids: ["w3", "p3"] })).status).toBe("running");
      expect(ended(after(opened, { ...acceptedEvent, ids: ["w1"] })).reason).toEqual({
        source: "connection_lost",
      });
    });
  });

  describe("an item the screen declined to draw (CR-015)", () => {
    const outsideWall: WallPlaced = { ...wall("w7", 1, "provisional"), b: { x: columns + 1, y: 1 } };
    const outsideLight: LightPlaced = { ...light("l7", 1), position: { x: -1, y: 1 } };
    const declined: TraceInput[] = [...placed, event(outsideWall, next), event(outsideLight, next + 1)];
    const then = next + 2;

    it("is remembered by its identifier", () => {
      const state = running(run(declined));
      expect([...state.ignoredIds].sort()).toEqual(["l7", "w7"]);
      expect(itemCount(state)).toBe(6);
    });

    const naming: [string, TraceEvent][] = [
      [
        "a change",
        {
          ...changedEvent,
          items: [
            { id: "w7", a: { x: 1, y: 1 }, b: { x: 2, y: 1 } },
            { id: "l7", position: { x: 1, y: 1 } },
          ],
        },
      ],
      ["a removal", { ...removedEvent, ids: ["w7", "l7"] }],
      ["an acceptance", { ...acceptedEvent, ids: ["w7", "l7"] }],
    ];

    it.each(naming)("%s naming only such items is passed over and the trace continues", (_name, value) => {
      const before = running(run(declined));
      const state = running(run([event(value, then)], before));
      expect(state.walls).toEqual(before.walls);
      expect(state.portals).toEqual(before.portals);
      expect(state.lights).toEqual(before.lights);
      expect(state.lastSeq).toBe(then);
      expect(running(run([event(wall("w8", 5), then + 1)], state)).walls).toHaveLength(3);
    });

    it("the items it does hold are still changed, removed and accepted beside one it declined", () => {
      const state = running(
        run(
          [
            event({ ...changedEvent, items: [{ id: "w7", a: { x: 1, y: 1 }, b: { x: 2, y: 1 } }, { id: "l1", position: { x: 3, y: 3 } }] }, then),
            event({ ...removedEvent, ids: ["l7", "w1"] }, then + 1),
            event({ ...acceptedEvent, ids: ["w7", "w2"] }, then + 2),
          ],
          run(declined),
        ),
      );
      expect(state.lights[0]).toEqual({ id: "l1", position: { x: 3, y: 3 }, state: "provisional" });
      expect(ids(state).walls).toEqual(["w2"]);
      expect(state.walls[0]?.state).toBe("accepted");
      // A change and a removal are said in the feed with the number of items the backend named.
      expect(state.feed.filter((entry) => entry.kind === "change").map((entry) => entry.count)).toEqual([2, 2]);
    });

    it("an opened wall that was declined is passed over, and its pieces and portal are drawn", () => {
      const opened: WallOpened = {
        ...openedEvent,
        wall_id: "w7",
        pieces: [{ id: "w8", a: { x: 1, y: 1 }, b: { x: 2, y: 1 }, state: "provisional" }],
        portal: { id: "p8", a: { x: 2, y: 1 }, b: { x: 3, y: 1 }, state: "provisional" },
      };
      const state = running(run([event(opened, then)], run(declined)));
      expect(ids(state)).toEqual({ walls: ["w1", "w2", "w8"], portals: ["p1", "p2", "p8"], lights: ["l1", "l2"] });
    });

    it("a piece or a portal of an opened wall outside the grid is declined and noted like a placed item", () => {
      const opened: WallOpened = {
        ...openedEvent,
        wall_id: "w1",
        pieces: [
          { id: "w3", a: { x: 1, y: 1 }, b: { x: 2, y: 1 }, state: "provisional" },
          { id: "w4", a: { x: 3, y: 1 }, b: { x: columns + 2, y: 1 }, state: "provisional" },
        ],
        portal: { id: "p3", a: { x: 2, y: -1 }, b: { x: 3, y: 1 }, state: "provisional" },
      };
      const state = running(after(opened));
      expect(ids(state)).toEqual({ walls: ["w2", "w3"], portals: ["p1", "p2"], lights: ["l1", "l2"] });
      expect([...state.ignoredIds].sort()).toEqual(["p3", "w4"]);
      expect(state.feed).toEqual([
        { kind: "change", seq: next, what: "opened", by: opened.by, reason: opened.reason, count: 1 },
        { kind: "item_ignored", seq: next, cause: "outside_grid" },
        { kind: "item_ignored", seq: next, cause: "outside_grid" },
      ]);
      expect(running(run([event({ ...acceptedEvent, ids: ["w3", "w4", "p3"] }, next + 1)], state)).walls[1]?.state).toBe(
        "accepted",
      );
    });

    it("an item changed to a position outside the grid leaves the map, is noted, and is declined from then on", () => {
      const out: ItemsChanged = {
        ...changedEvent,
        items: [
          { id: "w1", a: { x: 1, y: 1 }, b: { x: 1, y: rows + 1 } },
          { id: "l1", position: { x: columns + 1, y: 1 } },
          { id: "w2", a: { x: 0, y: 0 }, b: { x: 1, y: 0 } },
        ],
      };
      const state = running(after(out));
      expect(ids(state)).toEqual({ walls: ["w2"], portals: ["p1", "p2"], lights: ["l2"] });
      expect(state.walls[0]?.a).toEqual({ x: 0, y: 0 });
      expect([...state.ignoredIds].sort()).toEqual(["l1", "w1"]);
      expect(state.feed.map((entry) => entry.kind)).toEqual(["change", "item_ignored", "item_ignored"]);
      const back: ItemsChanged = { ...changedEvent, items: [{ id: "w1", a: { x: 1, y: 1 }, b: { x: 2, y: 1 } }] };
      const later = running(run([event(back, next + 1)], state));
      expect(ids(later).walls).toEqual(["w2"]);
    });
  });

  describe("the recorded sequence of changes (SC-001)", () => {
    function replayChanges(): TraceState[] {
      const states: TraceState[] = [];
      let state = run([changesGrid]);
      for (const value of changesSequence) {
        state = run([event(value)], state);
        states.push(state);
      }
      return states;
    }

    /** The items the events so far leave on the map, worked out here without the machine. */
    function left(events: readonly TraceEvent[]): Record<"walls" | "portals" | "lights", string[]> {
      const on: Record<"walls" | "portals" | "lights", string[]> = { walls: [], portals: [], lights: [] };
      const drop = (id: string): void => {
        for (const list of Object.values(on)) if (list.includes(id)) list.splice(list.indexOf(id), 1);
      };
      for (const value of events) {
        if (value.type === "wall_placed") on.walls.push(value.id);
        if (value.type === "portal_placed") on.portals.push(value.id);
        if (value.type === "light_placed") on.lights.push(value.id);
        if (value.type === "items_removed") value.ids.forEach(drop);
        if (value.type === "wall_opened") {
          drop(value.wall_id);
          on.walls.push(...value.pieces.map((piece) => piece.id));
          on.portals.push(value.portal.id);
        }
      }
      return on;
    }

    it("after every event the items held and the counts are what the events so far leave", () => {
      replayChanges().forEach((state, index) => {
        if (state.status === "idle") throw new Error("the trace was started");
        const expected = left(changesSequence.slice(0, index + 1));
        expect(ids(state)).toEqual(expected);
        expect(shownCounts(state)).toEqual({
          walls: expected.walls.length,
          portals: expected.portals.length,
          lights: expected.lights.length,
        });
      });
    });

    it("ends completed with the backend's counts equal to the map, and every item accepted", () => {
      const state = ended(replayChanges().at(-1) ?? idleTrace);
      expect(state.status).toBe("completed");
      expect(state.counts).toEqual({
        walls: state.walls.length,
        portals: state.portals.length,
        lights: state.lights.length,
      });
      expect([...state.walls, ...state.portals, ...state.lights].every((item) => item.state === "accepted")).toBe(true);
      expect(state.ignoredIds.size).toBe(0);
      expect(state.feed.some((entry) => entry.kind === "item_ignored")).toBe(false);
    });

    it("places every item as provisional", () => {
      const states = replayChanges();
      changesSequence.forEach((value, index) => {
        if (value.type !== "wall_placed" && value.type !== "portal_placed" && value.type !== "light_placed") return;
        const state = running(states[index] ?? idleTrace);
        const held = [...state.walls, ...state.portals, ...state.lights].find((item) => item.id === value.id);
        expect(held?.state).toBe("provisional");
      });
    });

    it("has one line of the feed for each change, removal and opened wall, and none for an acceptance", () => {
      const state = ended(replayChanges().at(-1) ?? idleTrace);
      const lines = state.feed.filter((entry) => entry.kind === "change");
      const said = changesSequence.filter(
        (value) => value.type === "items_changed" || value.type === "items_removed" || value.type === "wall_opened",
      );
      expect(lines.map((line) => [line.seq, line.by, line.reason])).toEqual(
        said.map((value) => [value.seq, value.by, value.reason]),
      );
      expect(lines.map((line) => line.what)).toEqual(["changed", "removed", "opened", "changed", "removed"]);
    });

    it("shows the lines of changes whether or not tool calls are shown", () => {
      const state = replayChanges().at(-1) ?? idleTrace;
      expect(visibleFeed(state, false).filter((entry) => entry.kind === "change")).toHaveLength(5);
      expect(visibleFeed(state, true).filter((entry) => entry.kind === "change")).toHaveLength(5);
    });
  });

  describe("in a batch", () => {
    const cut = 8;
    const head = [changesGrid, ...changesSequence.slice(0, cut).map((value) => event(value))];
    const tail = changesSequence.slice(cut).map((value) => event(value));

    it("gives the state that one input at a time gives", () => {
      expect(reduceTraceBatch(idleTrace, [...head, ...tail])).toEqual(run([...head, ...tail]));
      expect(reduceTraceBatch(run(head), tail)).toEqual(run([...head, ...tail]));
    });

    it("never changes the state it was given, the lists it holds or the items in them", () => {
      // A wall, a portal and a light are held before the batch changes, removes and accepts.
      const before = running(run([...head, ...changesSequence.slice(cut, 31).map((value) => event(value))]));
      expect([before.walls.length, before.portals.length, before.lights.length].every((n) => n > 0)).toBe(true);
      for (const list of [before.feed, before.walls, before.portals, before.lights]) {
        list.forEach((item) => Object.freeze(item));
        Object.freeze(list);
      }
      Object.freeze(before);
      const snapshot = structuredClone(before);

      const rest = changesSequence.slice(31).map((value) => event(value));
      const state = ended(reduceTraceBatch(before, rest));

      expect(before).toEqual(snapshot);
      expect(state).toEqual(run(rest, before));
      expect(state.lights).not.toBe(before.lights);
    });

    it("copies each list once, however many events change it", () => {
      // From a state that holds items of every kind and a feed: the lists are not the batch's.
      const before = running(run([...head, ...changesSequence.slice(cut, 31).map((value) => event(value))]));
      const lists = new Map<unknown, string>([
        [before.feed, "feed"],
        [before.walls, "walls"],
        [before.portals, "portals"],
        [before.lights, "lights"],
      ]);
      const copies: string[] = [];
      // Every way this code could copy a list: iterating it, or a method that returns a new one.
      const methods = [Symbol.iterator, "slice", "filter", "map", "concat", "toSpliced", "with"] as const;
      type Method = (this: unknown[], ...rest: unknown[]) => unknown;
      const prototype = Array.prototype as unknown as Record<string | symbol, Method>;
      // Patched by hand and not with a spy: a spy records its calls in arrays of its own.
      const originals = methods.map((method) => [method, prototype[method]] as const);
      let counting = true;
      for (const [method, original] of originals) {
        if (original === undefined) continue;
        prototype[method] = function (this: unknown[], ...rest: unknown[]): unknown {
          const result = original.apply(this, rest);
          const name = counting ? lists.get(this) : undefined;
          if (name !== undefined) {
            copies.push(name);
            // A copy of a copy is a copy of the same list.
            if (Array.isArray(result)) lists.set(result, name);
          }
          return result;
        };
      }
      let state: TraceState;
      try {
        // A second wall is opened and items of every list are changed, so each list is touched
        // by several events of the batch.
        const more: TraceEvent[] = [
          { ...changedEvent, seq: 32, items: [{ id: "w1", a: { x: 5, y: 5 }, b: { x: 6, y: 5 } }, { id: "p2", a: { x: 1, y: 1 }, b: { x: 2, y: 1 } }, { id: "l1", position: { x: 2, y: 2 } }] },
          { ...removedEvent, seq: 33, ids: ["w2", "l2"] },
          { ...openedEvent, seq: 34, wall_id: "w3", pieces: [{ id: "w20", a: { x: 1, y: 1 }, b: { x: 2, y: 1 }, state: "provisional" }], portal: { id: "p20", a: { x: 2, y: 1 }, b: { x: 3, y: 1 }, state: "provisional" } },
          { ...acceptedEvent, seq: 35, ids: ["w20", "p20", "l1"] },
          { ...removedEvent, seq: 36, ids: ["p3", "l5"] },
          { ...changedEvent, seq: 37, items: [{ id: "w20", a: { x: 3, y: 3 }, b: { x: 4, y: 3 } }] },
        ];
        state = reduceTraceBatch(before, more.map((value) => event(value)));
      } finally {
        counting = false;
        for (const [method, original] of originals) if (original !== undefined) prototype[method] = original;
      }
      expect(running(state).lastSeq).toBe(37);
      expect(copies.sort()).toEqual(["feed", "lights", "portals", "walls"]);
    });

    it("leaves a list no event touched as it was", () => {
      const before = running(run(placed));
      const state = running(
        reduceTraceBatch(before, [
          event({ ...acceptedEvent, ids: ["l1"] }, next),
          event({ ...acceptedEvent, ids: ["l2"] }, next + 1),
        ]),
      );
      expect(state.walls).toBe(before.walls);
      expect(state.portals).toBe(before.portals);
      expect(state.feed).toBe(before.feed);
      expect(state.lights).not.toBe(before.lights);
    });
  });
});
