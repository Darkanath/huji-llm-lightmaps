/**
 * The trace state machine (specs/002-ui-workspace/data-model.md, section 3 "Trace state
 * machine"): one reducer and its selectors. Components render from its state and hold no
 * trace logic.
 *
 * Pure. It imports the contract's types and nothing else, and touches nothing of the
 * browser. It holds no phase name, tool name or limit: those arrive in the events and are
 * kept as received (FR-042, SC-015).
 *
 * It does not check the shape of an event. The controller does that with the generated
 * validator and sends "invalid event" in the event's place. The machine does check that an
 * event belongs to the trace and that its position in the sequence is the next one.
 */

import type { Counts, ModelRef, Money, Point, TraceEvent } from "../contract/generated/events";

/** The six states. */
export type TraceStatus = "idle" | "running" | "completed" | "cancelled" | "failed" | "capped";

/** The four states a trace ends in. */
export type EndedStatus = Exclude<TraceStatus, "idle" | "running">;

/** The model of the trace: the one chosen at the start, or the one a completed trace reports. */
export interface TraceModel {
  readonly id: string;
  readonly name: string;
}

/** The current phase, shown as received. */
export interface TracePhase {
  readonly name: string;
  readonly position: number;
  readonly total: number;
}

/** A position in grid cells of the confirmed grid (CR-001). */
export interface TracePoint {
  readonly x: number;
  readonly y: number;
}

/** A wall segment or a portal: both are a line between two points. */
export interface TraceSegment {
  readonly id: string;
  readonly a: TracePoint;
  readonly b: TracePoint;
}

export interface TraceLight {
  readonly id: string;
  readonly position: TracePoint;
}

/** One line of model reasoning. */
export interface ReasoningEntry {
  readonly kind: "reasoning";
  readonly seq: number;
  readonly text: string;
}

/** One finished tool call. Always stored; whether it is shown is the reader's choice (FR-038). */
export interface ToolCallEntry {
  readonly kind: "tool_call";
  readonly seq: number;
  readonly tool: string;
  readonly requestSummary: string;
  readonly outcome: "succeeded" | "failed";
  readonly outcomeSummary: string;
}

/** The note that something received was not drawn. */
export interface ItemIgnoredEntry {
  readonly kind: "item_ignored";
  readonly seq: number;
  readonly cause: "outside_grid" | "invalid_event";
}

/** An entry of the feed. `seq` is its event's position in the stream, unique within a trace. */
export type FeedEntry = ReasoningEntry | ToolCallEntry | ItemIgnoredEntry;

export interface TraceCounts {
  readonly walls: number;
  readonly portals: number;
  readonly lights: number;
}

export interface TraceCost {
  readonly amount: number;
  readonly currency: string;
}

/**
 * Why a trace failed or was capped: the backend's own sentence, or the loss of the stream,
 * which the screen words itself.
 */
export type TraceReason =
  | { readonly source: "backend"; readonly text: string }
  | { readonly source: "connection_lost" };

/** What every state but `idle` carries. */
interface TraceData {
  readonly traceId: string;
  readonly model: TraceModel;
  /** The confirmed grid the trace runs on: what "inside the grid" is judged against. */
  readonly grid: { readonly columns: number; readonly rows: number };
  readonly phase: TracePhase | null;
  readonly feed: readonly FeedEntry[];
  readonly walls: readonly TraceSegment[];
  readonly portals: readonly TraceSegment[];
  readonly lights: readonly TraceLight[];
  /** The position of the last event received; zero before the first. */
  readonly lastSeq: number;
  readonly cancelRequested: boolean;
}

export interface IdleTrace {
  readonly status: "idle";
}

export interface RunningTrace extends TraceData {
  readonly status: "running";
}

export interface EndedTrace extends TraceData {
  readonly status: EndedStatus;
  /** The backend's counts; after a lost stream, the number of items received. */
  readonly counts: TraceCounts;
  readonly elapsedSeconds: number | null;
  readonly cost: TraceCost | null;
  /** Set for `failed` and `capped`; null for `completed` and `cancelled`. */
  readonly reason: TraceReason | null;
}

export type TraceState = IdleTrace | RunningTrace | EndedTrace;

export type TraceInput =
  /** The answer to "start a trace", with the chosen model and the confirmed grid. */
  | {
      readonly kind: "started";
      readonly traceId: string;
      readonly model: TraceModel;
      readonly columns: number;
      readonly rows: number;
    }
  /** An event of the stream that passed the generated validator. */
  | { readonly kind: "event"; readonly event: TraceEvent }
  /**
   * An event of the stream that did not pass it, which includes an event of a type this
   * screen does not know. `seq` is its position when that much could be read, so that the
   * sequence stays checked; null when not, and it is then taken to be the next one.
   */
  | { readonly kind: "invalid_event"; readonly seq: number | null }
  /** Local: the user asked to cancel. */
  | { readonly kind: "cancel_requested" }
  /** Local: the cancel got no answer or was refused. The trace runs on, and can be cancelled again. */
  | { readonly kind: "cancel_failed" }
  /** Local: the stream closed or failed before an ending event. */
  | { readonly kind: "stream_lost" }
  /** Local: the map was replaced or the grid changed. */
  | { readonly kind: "reset" };

export const idleTrace: TraceState = { status: "idle" };

/** The lists of a state that this batch has already copied, and may therefore append to. */
interface Owned {
  feed: boolean;
  walls: boolean;
  portals: boolean;
  lights: boolean;
}

type ListName = keyof Owned;
type Entry<K extends ListName> = RunningTrace[K][number];

/**
 * The state with one more entry in one of its lists. The list is copied the first time a
 * batch appends to it and appended to in place after that, so a batch of many events
 * copies each list once and the state the caller passed in is never changed.
 */
function append<K extends ListName>(
  state: RunningTrace,
  owned: Owned,
  list: K,
  entry: Entry<K>,
): RunningTrace {
  const current: readonly Entry<K>[] = state[list];
  if (owned[list]) {
    (current as Entry<K>[]).push(entry);
    // A new object all the same, so that the caller's comparison by identity sees a change.
    return { ...state };
  }
  owned[list] = true;
  return { ...state, [list]: [...current, entry] };
}

function point(value: Point): TracePoint {
  return { x: value.x, y: value.y };
}

function counts(value: Counts): TraceCounts {
  return { walls: value.walls, portals: value.portals, lights: value.lights };
}

function cost(value: Money | null | undefined): TraceCost | null {
  return value == null ? null : { amount: value.amount, currency: value.currency };
}

function model(value: ModelRef): TraceModel {
  return { id: value.id, name: value.name };
}

function received(state: TraceData): TraceCounts {
  return {
    walls: state.walls.length,
    portals: state.portals.length,
    lights: state.lights.length,
  };
}

/** Every `x` from 0 to the columns and every `y` from 0 to the rows, both ends included. */
function insideGrid(state: RunningTrace, points: readonly TracePoint[]): boolean {
  const { columns, rows } = state.grid;
  return points.every(({ x, y }) => x >= 0 && x <= columns && y >= 0 && y <= rows);
}

function connectionLost(state: RunningTrace): EndedTrace {
  return {
    ...state,
    status: "failed",
    counts: received(state),
    elapsedSeconds: null,
    cost: null,
    reason: { source: "connection_lost" },
  };
}

function ignored(
  state: RunningTrace,
  owned: Owned,
  seq: number,
  cause: ItemIgnoredEntry["cause"],
): RunningTrace {
  return append(state, owned, "feed", { kind: "item_ignored", seq, cause });
}

function segment(
  state: RunningTrace,
  owned: Owned,
  list: "walls" | "portals",
  event: { seq: number; id: string; a: Point; b: Point },
): RunningTrace {
  const item: TraceSegment = { id: event.id, a: point(event.a), b: point(event.b) };
  return insideGrid(state, [item.a, item.b])
    ? append(state, owned, list, item)
    : ignored(state, owned, event.seq, "outside_grid");
}

function ending(
  state: RunningTrace,
  status: EndedStatus,
  event: { counts: Counts; elapsed_seconds?: number | null; cost?: Money | null },
  reason: string | null,
): EndedTrace {
  return {
    ...state,
    status,
    counts: counts(event.counts),
    elapsedSeconds: event.elapsed_seconds ?? null,
    cost: cost(event.cost),
    reason: reason === null ? null : { source: "backend", text: reason },
  };
}

/** One event of this trace, at the next position, applied to a running trace. */
function applyEvent(before: RunningTrace, event: TraceEvent, owned: Owned): TraceState {
  const state: RunningTrace = { ...before, lastSeq: event.seq };
  switch (event.type) {
    case "phase_started":
      return {
        ...state,
        phase: { name: event.name, position: event.position, total: event.total },
      };
    case "reasoning":
      return append(state, owned, "feed", { kind: "reasoning", seq: event.seq, text: event.text });
    case "tool_call":
      return append(state, owned, "feed", {
        kind: "tool_call",
        seq: event.seq,
        tool: event.tool,
        requestSummary: event.request_summary,
        outcome: event.outcome,
        outcomeSummary: event.outcome_summary,
      });
    case "wall_placed":
      return segment(state, owned, "walls", event);
    case "portal_placed":
      return segment(state, owned, "portals", event);
    case "light_placed": {
      const light: TraceLight = { id: event.id, position: point(event.position) };
      return insideGrid(state, [light.position])
        ? append(state, owned, "lights", light)
        : ignored(state, owned, event.seq, "outside_grid");
    }
    case "completed":
      return { ...ending(state, event.type, event, null), model: model(event.model) };
    case "cancelled":
      return ending(state, event.type, event, null);
    case "failed":
    case "capped":
      return ending(state, event.type, event, event.reason);
  }
}

function apply(state: TraceState, input: TraceInput, owned: Owned): TraceState {
  if (input.kind === "reset") return idleTrace;

  if (input.kind === "started") {
    // One trace at a time (FR-053): a start is taken from idle or from an ended state.
    if (state.status === "running") return state;
    owned.feed = owned.walls = owned.portals = owned.lights = true;
    return {
      status: "running",
      traceId: input.traceId,
      model: { id: input.model.id, name: input.model.name },
      grid: { columns: input.columns, rows: input.rows },
      phase: null,
      feed: [],
      walls: [],
      portals: [],
      lights: [],
      lastSeq: 0,
      cancelRequested: false,
    };
  }

  // Nothing else reaches a trace that has not started or has ended: one outcome per trace
  // (CR-003).
  if (state.status !== "running") return state;

  switch (input.kind) {
    case "cancel_requested":
      return state.cancelRequested ? state : { ...state, cancelRequested: true };
    case "cancel_failed":
      return state.cancelRequested ? { ...state, cancelRequested: false } : state;
    case "stream_lost":
      return connectionLost(state);
    case "invalid_event": {
      const seq = input.seq ?? state.lastSeq + 1;
      if (seq !== state.lastSeq + 1) return connectionLost(state);
      return ignored({ ...state, lastSeq: seq }, owned, seq, "invalid_event");
    }
    case "event":
      if (input.event.trace_id !== state.traceId) return state;
      // Any position but the next one means events were lost (contract, "The event stream").
      if (input.event.seq !== state.lastSeq + 1) return connectionLost(state);
      return applyEvent(state, input.event, owned);
  }
}

/**
 * The reducer over several inputs at once, in order. It gives exactly the state that
 * `reduceTrace` gives one input at a time, and copies each list at most once however many
 * inputs append to it, which is what the controller needs when it applies a frame's events
 * together. The state passed in is not changed.
 */
export function reduceTraceBatch(state: TraceState, inputs: readonly TraceInput[]): TraceState {
  const owned: Owned = { feed: false, walls: false, portals: false, lights: false };
  let current = state;
  for (const input of inputs) current = apply(current, input, owned);
  return current;
}

/** The reducer. An input that changes nothing returns the same state. */
export function reduceTrace(state: TraceState, input: TraceInput): TraceState {
  return apply(state, input, { feed: false, walls: false, portals: false, lights: false });
}

// Selectors.

export function isRunning(state: TraceState): state is RunningTrace {
  return state.status === "running";
}

export function isEnded(state: TraceState): state is EndedTrace {
  return state.status !== "idle" && state.status !== "running";
}

/** How many items the trace holds: what is drawn on the map. */
export function itemCount(state: TraceState): number {
  return state.status === "idle"
    ? 0
    : state.walls.length + state.portals.length + state.lights.length;
}

const noCounts: TraceCounts = { walls: 0, portals: 0, lights: 0 };

/** The counts to show: the backend's after an ending, the items received until then. */
export function shownCounts(state: TraceState): TraceCounts {
  if (state.status === "idle") return noCounts;
  return state.status === "running" ? received(state) : state.counts;
}

const noFeed: readonly FeedEntry[] = [];

/**
 * The feed as the checkbox asks for it (FR-038). With tool calls it is the stored list
 * itself; without, a filtered copy, which the caller should keep for as long as the feed
 * and the setting are the same.
 */
export function visibleFeed(state: TraceState, showToolCalls: boolean): readonly FeedEntry[] {
  if (state.status === "idle") return noFeed;
  return showToolCalls ? state.feed : state.feed.filter((entry) => entry.kind !== "tool_call");
}
