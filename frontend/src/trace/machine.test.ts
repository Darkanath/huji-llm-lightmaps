import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import type {
  Completed,
  LightPlaced,
  PhaseStarted,
  PortalPlaced,
  Reasoning,
  ToolCall,
  TraceEvent,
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
    expect(state.walls).toEqual([{ id: wallEvent.id, a: wallEvent.a, b: wallEvent.b }]);
    expect(state.portals).toEqual([{ id: portalEvent.id, a: portalEvent.a, b: portalEvent.b }]);
    expect(state.lights).toEqual([{ id: lightEvent.id, position: lightEvent.position }]);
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
