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
 * event belongs to the trace and that its position in the sequence is the next one, and
 * that an event which changes, removes, opens or accepts names only items it holds (contract
 * 1.1.0, CR-015).
 */

import type {
  Counts,
  ItemsAccepted,
  ItemsChanged,
  ItemsRemoved,
  ModelRef,
  Money,
  PlacedPiece,
  Point,
  TraceEvent,
  WallOpened,
} from "../contract/generated/events";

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

/** Whether an item can still change: provisional until the backend accepts it (CR-011). */
export type ItemState = "provisional" | "accepted";

/** A wall segment or a portal: both are a line between two points. */
export interface TraceSegment {
  readonly id: string;
  readonly a: TracePoint;
  readonly b: TracePoint;
  readonly state: ItemState;
}

export interface TraceLight {
  readonly id: string;
  readonly position: TracePoint;
  readonly state: ItemState;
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

/**
 * Items already on the map were changed, removed, or a wall was opened: one line for one
 * event, whatever number of items it names. `by` and `reason` are the backend's words, kept
 * as received. Always shown, whatever the tool-call checkbox.
 */
export interface ChangeEntry {
  readonly kind: "change";
  readonly seq: number;
  readonly what: "changed" | "removed" | "opened";
  readonly by: string;
  readonly reason: string;
  /** How many items the event names; one for an opened wall. */
  readonly count: number;
}

/**
 * An entry of the feed. `seq` is its event's position in the stream. An opened wall whose
 * piece is not drawn gives a `change` and an `item_ignored` with the same `seq`.
 */
export type FeedEntry = ReasoningEntry | ToolCallEntry | ItemIgnoredEntry | ChangeEntry;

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
  /**
   * The identifiers of items the screen declined to draw (outside the grid). A later event
   * naming one is passed over for that item, where an unknown identifier ends the trace.
   */
  readonly ignoredIds: ReadonlySet<string>;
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

/** The lists of a state that this batch has already copied, and may therefore change in place. */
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

/**
 * The list as one this batch may change in place: copied into `draft` the first time the
 * batch touches it, the same array after that. The state the caller passed in is never
 * changed, and a batch of many events copies each list once.
 */
function mutable<K extends ListName>(draft: Draft, owned: Owned, list: K): Entry<K>[] {
  if (!owned[list]) {
    owned[list] = true;
    const copy = [...(draft[list] as readonly Entry<K>[])];
    (draft as Record<ListName, readonly unknown[]>)[list] = copy;
    return copy;
  }
  return draft[list] as Entry<K>[];
}

type Draft = { -readonly [K in keyof RunningTrace]: RunningTrace[K] };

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

/** The state with one more identifier the screen declined to draw, and the note of it. */
function declined(state: RunningTrace, owned: Owned, seq: number, id: string): RunningTrace {
  const noted = ignored(state, owned, seq, "outside_grid");
  return { ...noted, ignoredIds: new Set(noted.ignoredIds).add(id) };
}

function segment(
  state: RunningTrace,
  owned: Owned,
  list: "walls" | "portals",
  event: { seq: number; id: string; a: Point; b: Point; state?: ItemState },
): RunningTrace {
  const item: TraceSegment = {
    id: event.id,
    a: point(event.a),
    b: point(event.b),
    state: event.state ?? "accepted",
  };
  return insideGrid(state, [item.a, item.b])
    ? append(state, owned, list, item)
    : declined(state, owned, event.seq, item.id);
}

// The four events of contract 1.1.0. Each first finds every item it names and changes
// nothing when one is not held (CR-015); only then is the state changed.

type ItemList = "walls" | "portals" | "lights";

/** Where an item is held: the list and its place in it. */
interface Held {
  readonly list: ItemList;
  readonly index: number;
}

/**
 * Where the item of this identifier is held among these lists; `"declined"` when the screen
 * declined to draw it; null when the screen does not hold it at all.
 */
function find(
  state: RunningTrace,
  id: string,
  lists: readonly ItemList[],
): Held | "declined" | null {
  for (const list of lists) {
    const index = state[list].findIndex((item) => item.id === id);
    if (index !== -1) return { list, index };
  }
  return state.ignoredIds.has(id) ? "declined" : null;
}

const allLists: readonly ItemList[] = ["walls", "portals", "lights"];
const segmentLists: readonly ItemList[] = ["walls", "portals"];
const lightList: readonly ItemList[] = ["lights"];

/** Takes the items at these places out of the draft's lists, each list changed in place. */
function takeOut(draft: Draft, owned: Owned, found: readonly Held[]): void {
  // From the end of each list, so that a place found earlier is still the item's place.
  for (const { list, index } of [...found].sort((one, other) => other.index - one.index)) {
    mutable(draft, owned, list).splice(index, 1);
  }
}

function change(
  what: ChangeEntry["what"],
  event: { seq: number; by: string; reason: string },
  count: number,
): ChangeEntry {
  return { kind: "change", seq: event.seq, what, by: event.by, reason: event.reason, count };
}

function itemsChanged(
  before: RunningTrace,
  state: RunningTrace,
  event: ItemsChanged,
  owned: Owned,
): TraceState {
  // The validator has checked that an item holds two ends or a position, and not both.
  const items = event.items as readonly { id: string; a?: Point; b?: Point; position?: Point }[];
  const found: (Held | "declined")[] = [];
  for (const item of items) {
    const held = find(state, item.id, item.position === undefined ? segmentLists : lightList);
    if (held === null) return connectionLost(before);
    found.push(held);
  }

  const draft: Draft = { ...state };
  mutable(draft, owned, "feed").push(change("changed", event, items.length));
  const outside: Held[] = [];
  items.forEach((item, index) => {
    const held = found[index];
    if (held === undefined || held === "declined") return;
    if (held.list === "lights") {
      if (item.position === undefined) return;
      const lights = mutable(draft, owned, "lights");
      const light = lights[held.index];
      if (light === undefined) return;
      lights[held.index] = { ...light, position: point(item.position) };
      if (!insideGrid(state, [point(item.position)])) outside.push(held);
    } else {
      if (item.a === undefined || item.b === undefined) return;
      const segments = mutable(draft, owned, held.list);
      const current = segments[held.index];
      if (current === undefined) return;
      segments[held.index] = { ...current, a: point(item.a), b: point(item.b) };
      if (!insideGrid(state, [point(item.a), point(item.b)])) outside.push(held);
    }
  });
  // An item moved outside the grid is not drawn there: it leaves the map as an item placed
  // outside the grid never arrives on it, with the same note, and is declined from then on.
  if (outside.length > 0) {
    const ignoredIds = new Set(draft.ignoredIds);
    for (const { list, index } of outside) {
      const item = draft[list][index];
      if (item !== undefined) ignoredIds.add(item.id);
      mutable(draft, owned, "feed").push({ kind: "item_ignored", seq: event.seq, cause: "outside_grid" });
    }
    takeOut(draft, owned, outside);
    draft.ignoredIds = ignoredIds;
  }
  return draft;
}

function itemsRemoved(
  before: RunningTrace,
  state: RunningTrace,
  event: ItemsRemoved,
  owned: Owned,
): TraceState {
  const found: Held[] = [];
  const named = new Set<string>();
  for (const id of event.ids) {
    // Named a second time, the item is one the first naming has removed.
    const held = named.has(id) && !state.ignoredIds.has(id) ? null : find(state, id, allLists);
    if (held === null) return connectionLost(before);
    named.add(id);
    if (held !== "declined") found.push(held);
  }
  const draft: Draft = { ...state };
  mutable(draft, owned, "feed").push(change("removed", event, event.ids.length));
  takeOut(draft, owned, found);
  return draft;
}

function wallOpened(
  before: RunningTrace,
  state: RunningTrace,
  event: WallOpened,
  owned: Owned,
): TraceState {
  const wall = find(state, event.wall_id, ["walls"]);
  if (wall === null) return connectionLost(before);

  const draft: Draft = { ...state };
  mutable(draft, owned, "feed").push(change("opened", event, 1));
  if (wall !== "declined") takeOut(draft, owned, [wall]);
  let ignoredIds: Set<string> | null = null;
  const arrive = (list: "walls" | "portals", piece: PlacedPiece): void => {
    const item: TraceSegment = {
      id: piece.id,
      a: point(piece.a),
      b: point(piece.b),
      state: piece.state,
    };
    if (insideGrid(state, [item.a, item.b])) {
      mutable(draft, owned, list).push(item);
      return;
    }
    ignoredIds ??= new Set(draft.ignoredIds);
    ignoredIds.add(item.id);
    mutable(draft, owned, "feed").push({ kind: "item_ignored", seq: event.seq, cause: "outside_grid" });
  };
  for (const piece of event.pieces) arrive("walls", piece);
  arrive("portals", event.portal);
  if (ignoredIds !== null) draft.ignoredIds = ignoredIds;
  return draft;
}

function itemsAccepted(
  before: RunningTrace,
  state: RunningTrace,
  event: ItemsAccepted,
  owned: Owned,
): TraceState {
  const found: Held[] = [];
  for (const id of event.ids) {
    const held = find(state, id, allLists);
    if (held === null) return connectionLost(before);
    if (held !== "declined") found.push(held);
  }
  const draft: Draft = { ...state };
  for (const { list, index } of found) {
    const item = draft[list][index];
    // An item that is already accepted stays the same object, and its list is not copied.
    if (item === undefined || item.state === "accepted") continue;
    if (list === "lights") {
      mutable(draft, owned, list)[index] = { ...(item as TraceLight), state: "accepted" };
    } else {
      mutable(draft, owned, list)[index] = { ...(item as TraceSegment), state: "accepted" };
    }
  }
  return draft;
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
      const light: TraceLight = {
        id: event.id,
        position: point(event.position),
        state: event.state ?? "accepted",
      };
      return insideGrid(state, [light.position])
        ? append(state, owned, "lights", light)
        : declined(state, owned, event.seq, light.id);
    }
    case "completed":
      return { ...ending(state, event.type, event, null), model: model(event.model) };
    case "cancelled":
      return ending(state, event.type, event, null);
    case "failed":
    case "capped":
      return ending(state, event.type, event, event.reason);
    case "items_changed":
      return itemsChanged(before, state, event, owned);
    case "items_removed":
      return itemsRemoved(before, state, event, owned);
    case "wall_opened":
      return wallOpened(before, state, event, owned);
    case "items_accepted":
      return itemsAccepted(before, state, event, owned);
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
      ignoredIds: new Set(),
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

/**
 * The counts to show: the backend's after an ending, the items held until then, which are
 * the items on the map, provisional and accepted together (FR-035 of the orchestrated trace).
 */
export function shownCounts(state: TraceState): TraceCounts {
  if (state.status === "idle") return noCounts;
  return state.status === "running" ? received(state) : state.counts;
}

const noFeed: readonly FeedEntry[] = [];

/**
 * The feed as the checkbox asks for it (FR-038). The checkbox hides tool calls and nothing
 * else: a change, a removal and an opened wall are always there. With tool calls it is the
 * stored list itself; without, a filtered copy, which the caller should keep for as long as the feed
 * and the setting are the same.
 */
export function visibleFeed(state: TraceState, showToolCalls: boolean): readonly FeedEntry[] {
  if (state.status === "idle") return noFeed;
  return showToolCalls ? state.feed : state.feed.filter((entry) => entry.kind !== "tool_call");
}
