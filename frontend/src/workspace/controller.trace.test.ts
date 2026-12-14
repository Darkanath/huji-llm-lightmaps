// @vitest-environment node
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import type { CancelAccepted, ConfirmedGrid, MapDetails, Problem, Settings, TraceStart, TraceStarted } from "../contract/generated/api";
import type { TraceEvent } from "../contract/generated/events";
import { CONTRACT_VERSION } from "../contract/generated/version";
import { itemCount, shownCounts } from "../trace/machine";
import { createController, type ControllerDependencies } from "./controller";
import { mapMustBeLoadedAgain, problemMessage, traceNotCancelledProblem } from "./messages";
import { resultNotDownloaded, startTraceAvailability } from "./state";

// The trace in the controller (T083): starting, reading the stream, and what ends it. The
// client is replaced: the test answers the start and plays the stream itself, with the
// sequences recorded in contracts/workspace/v1/examples, which a contract test checks
// against the schema. The frames are the test's too, so "once per frame" is seen exactly.

// The client's types, by way of the controller: only the controller and its own test file
// import the client itself (tests/layering.test.ts).
type WorkspaceClient = NonNullable<ControllerDependencies["client"]>;
type StreamHandlers = Parameters<WorkspaceClient["openEventStream"]>[1];
type EventStream = ReturnType<WorkspaceClient["openEventStream"]>;
type Result<T> = { outcome: "ok"; body: T } | { outcome: "problem"; problem: Problem } | { outcome: "network_failure" };

const examples = join(import.meta.dirname, "../../../contracts/workspace/v1/examples");

function recorded(name: string): TraceEvent[] {
  return readFileSync(join(examples, `${name}.jsonl`), "utf8")
    .split("\n")
    .filter((line) => line.trim() !== "")
    .map((line) => JSON.parse(line) as TraceEvent);
}

const COMPLETED = recorded("completed");
/** The id the recorded sequences were recorded with: the trace is started with it. */
const TRACE_ID = COMPLETED[0]?.trace_id ?? "";

const settings: Settings = {
  contract_version: CONTRACT_VERSION,
  simulated: true,
  accepted_formats: [{ id: "f1", label: "F1", media_type: "image/f1", extensions: [".f1"] }],
  max_image_dimension_px: 8192,
  max_file_size_bytes: 1000,
  max_columns: 60,
  suggestion_count: 4,
  max_zoom_percent: 800,
  default_theme: "dark",
  default_show_tool_calls: true,
  providers: [
    {
      id: "p-1",
      name: "Provider one",
      key_present: true,
      models: [
        { id: "m-1", name: "Model one" },
        { id: "m-2", name: "Model two" },
      ],
    },
    { id: "p-2", name: "Provider two", key_present: false, models: [{ id: "m-3", name: "Model three" }] },
  ],
};

const details: MapDetails = { map_id: "map-1", file_name: "cellar.f1", width_px: 1200, height_px: 800, format: "f1" };
/** 12 by 8 cells: every item of the recorded sequences lies inside it. */
const grid: ConfirmedGrid = {
  columns: 12,
  rows: 8,
  cell_size_px: 100,
  crop_right_px: 0,
  crop_bottom_px: 0,
  working_width_px: 1200,
  working_height_px: 800,
  working_image_url: null,
};

// ---------------------------------------------------------------------------------------
// Fakes
// ---------------------------------------------------------------------------------------

interface Deferred<T> {
  promise: Promise<T>;
  resolve(value: T): void;
  reject(error: Error): void;
}

function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  let reject!: (error: Error) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

interface OpenedStream {
  traceId: string;
  handlers: StreamHandlers;
  closed: boolean;
}

function fakeBackend() {
  const starts: { sent: TraceStart; answer: Deferred<Result<TraceStarted>> }[] = [];
  const streams: OpenedStream[] = [];
  const cancels: string[] = [];
  /** How the next cancels are answered: accepted, unless a test says otherwise. */
  const cancelAnswer: { next(traceId: string): Promise<Result<CancelAccepted>> } = {
    next: (traceId) => Promise.resolve({ outcome: "ok", body: { trace_id: traceId } }),
  };
  const settingsAnswer = deferred<Result<Settings>>();
  const mapAnswers: Deferred<Result<MapDetails>>[] = [];
  const gridAnswers: Deferred<Result<ConfirmedGrid>>[] = [];
  const unused = (): never => {
    throw new Error("not used by these tests");
  };
  const client: WorkspaceClient = {
    getSettings: () => settingsAnswer.promise,
    submitMap: () => {
      const answer = deferred<Result<MapDetails>>();
      mapAnswers.push(answer);
      return answer.promise;
    },
    getGridProposal: () => Promise.resolve({ outcome: "ok", body: { available: false, reason: "none" } }),
    confirmGrid: () => {
      const answer = deferred<Result<ConfirmedGrid>>();
      gridAnswers.push(answer);
      return answer.promise;
    },
    startTrace: (sent) => {
      const answer = deferred<Result<TraceStarted>>();
      starts.push({ sent, answer });
      return answer.promise;
    },
    cancelTrace: (traceId) => {
      cancels.push(traceId);
      return cancelAnswer.next(traceId);
    },
    openEventStream: (traceId, handlers): EventStream => {
      const stream: OpenedStream = { traceId, handlers, closed: false };
      streams.push(stream);
      return {
        close: () => {
          stream.closed = true;
        },
      };
    },
    exportMap: unused,
  };
  return { client, starts, streams, cancels, cancelAnswer, settingsAnswer, mapAnswers, gridAnswers };
}

/** Frames the test runs itself. */
function fakeFrames() {
  let waiting: (() => void)[] = [];
  return {
    request: (callback: () => void) => {
      waiting.push(callback);
    },
    /** How many frames have been asked for and not yet run. */
    pending: () => waiting.length,
    /** Runs the frames asked for so far. */
    run: () => {
      const due = waiting;
      waiting = [];
      for (const callback of due) callback();
    },
  };
}

/** Lets the promises that are already settled run their continuations. */
const settle = async (): Promise<void> => {
  for (let turn = 0; turn < 5; turn += 1) await Promise.resolve();
};

/** A controller with the settings loaded, a map, its grid confirmed and a model selected. */
async function prepared(model: string | null = "m-1") {
  const backend = fakeBackend();
  const frames = fakeFrames();
  const controller = createController({
    client: backend.client,
    storage: null,
    document: { documentElement: { setAttribute: () => {}, removeAttribute: () => {}, offsetWidth: 0 } },
    objectUrls: { createObjectURL: () => "blob:map", revokeObjectURL: () => {} },
    requestFrame: frames.request,
  });
  const started = controller.start();
  backend.settingsAnswer.resolve({ outcome: "ok", body: settings });
  await started;

  const loaded = controller.loadMap(new File(["map"], details.file_name));
  backend.mapAnswers[0]?.resolve({ outcome: "ok", body: details });
  await loaded;

  controller.setColumns("12");
  const confirmed = controller.confirmGrid();
  backend.gridAnswers[0]?.resolve({ outcome: "ok", body: grid });
  await confirmed;

  if (model !== null) controller.selectModel(model);
  let changes = 0;
  controller.subscribe(() => {
    changes += 1;
  });
  return { backend, frames, controller, changes: () => changes };
}

type Prepared = Awaited<ReturnType<typeof prepared>>;

const startedAnswer = (traceId = TRACE_ID): Result<TraceStarted> => ({
  outcome: "ok",
  body: { trace_id: traceId, events_url: `/somewhere/${traceId}` },
});

/** Starts a trace and answers the start: the trace is running and its stream is open. */
async function running(context: Prepared, traceId = TRACE_ID): Promise<OpenedStream> {
  const done = context.controller.startTrace();
  const start = context.backend.starts.at(-1);
  if (start === undefined) throw new Error("no start was sent");
  start.answer.resolve(startedAnswer(traceId));
  await done;
  const stream = context.backend.streams.at(-1);
  if (stream === undefined) throw new Error("no stream was opened");
  return stream;
}

const send = (stream: OpenedStream, events: readonly unknown[]): void => {
  for (const event of events) stream.handlers.onData(JSON.stringify(event));
};

/** Plays a whole recorded sequence on a running trace and applies it. */
async function played(context: Prepared, name: string): Promise<OpenedStream> {
  const stream = await running(context);
  send(stream, recorded(name));
  context.frames.run();
  return stream;
}

// ---------------------------------------------------------------------------------------

describe("the model and the tool-call setting", () => {
  it("selects a model that is offered and whose provider has a key", async () => {
    const { controller } = await prepared(null);
    controller.selectModel("m-2");
    expect(controller.getState().workspace.selectedModelId).toBe("m-2");
    controller.selectModel("m-3");
    expect(controller.getState().workspace.selectedModelId).toBe("m-2");
    controller.selectModel("no-such-model");
    expect(controller.getState().workspace.selectedModelId).toBe("m-2");
  });

  it("changes whether tool calls are shown, at any time", async () => {
    const context = await prepared();
    context.controller.setShowToolCalls(false);
    expect(context.controller.getState().workspace.showToolCalls).toBe(false);
    await running(context);
    context.controller.setShowToolCalls(true);
    expect(context.controller.getState().workspace.showToolCalls).toBe(true);
  });
});

describe("starting a trace", () => {
  it("sends the map and the selected model, and says the start is awaited", async () => {
    const { controller, backend } = await prepared("m-2");
    void controller.startTrace();
    // Contract 1.1.0, CR-014: every start states that this screen applies changes to items.
    expect(backend.starts.map((start) => start.sent)).toEqual([
      { map_id: "map-1", model_id: "m-2", segment: false, changeable_geometry: true },
    ]);
    expect(controller.getState().workspace.traceStart).toEqual({ status: "starting" });
    expect(controller.getState().trace.status).toBe("idle");
    expect(backend.streams).toHaveLength(0);
  });

  it("opens the stream at once when the start is answered, and the trace is running", async () => {
    const context = await prepared("m-2");
    const stream = await running(context);
    const { workspace, trace } = context.controller.getState();
    expect(stream.traceId).toBe(TRACE_ID);
    expect(context.backend.streams).toHaveLength(1);
    expect(workspace.traceStart).toEqual({ status: "idle" });
    expect(trace.status).toBe("running");
    if (trace.status !== "running") return;
    expect(trace.traceId).toBe(TRACE_ID);
    // The model by the name the settings give it, and the confirmed grid.
    expect(trace.model).toEqual({ id: "m-2", name: "Model two" });
    expect(trace.grid).toEqual({ columns: 12, rows: 8 });
  });

  it("sends nothing without a confirmed grid or without a selected model (FR-039)", async () => {
    const noModel = await prepared(null);
    await noModel.controller.startTrace();
    expect(noModel.backend.starts).toHaveLength(0);

    const noGrid = await prepared();
    noGrid.controller.setColumns("10");
    await noGrid.controller.startTrace();
    expect(noGrid.backend.starts).toHaveLength(0);
  });

  it("sends one start however often it is asked while the answer is awaited", async () => {
    const { controller, backend } = await prepared();
    void controller.startTrace();
    void controller.startTrace();
    await controller.startTrace();
    expect(backend.starts).toHaveLength(1);
  });

  it("runs one trace at a time (FR-053)", async () => {
    const context = await prepared();
    await running(context);
    await context.controller.startTrace();
    expect(context.backend.starts).toHaveLength(1);
    expect(context.backend.streams).toHaveLength(1);
  });

  it("holds the backend's refusal for the Model step, and can start again", async () => {
    const { controller, backend } = await prepared();
    const problem: Problem = { kind: "provider_key_missing", message: "No key." };
    const done = controller.startTrace();
    backend.starts[0]?.answer.resolve({ outcome: "problem", problem });
    await done;
    expect(controller.getState().workspace.traceStart).toEqual({ status: "refused", problem });
    expect(controller.getState().trace.status).toBe("idle");
    expect(backend.streams).toHaveLength(0);

    void controller.startTrace();
    expect(backend.starts).toHaveLength(2);
    expect(controller.getState().workspace.traceStart).toEqual({ status: "starting" });
  });

  it("holds the refusal of a backend this screen is too old for, and says to reload", async () => {
    const { controller, backend } = await prepared();
    const problem: Problem = { kind: "screen_too_old", message: "TEXT WRITTEN BY THE BACKEND" };
    const done = controller.startTrace();
    backend.starts[0]?.answer.resolve({ outcome: "problem", problem });
    await done;
    const { traceStart } = controller.getState().workspace;
    expect(traceStart).toEqual({ status: "refused", problem });
    expect(controller.getState().trace.status).toBe("idle");
    expect(backend.streams).toHaveLength(0);
    if (traceStart.status !== "refused") throw new Error("the start was refused");
    const shown = problemMessage(traceStart.problem);
    expect(shown).toMatch(/reload the page/i);
    expect(shown).not.toContain("TEXT WRITTEN BY THE BACKEND");
  });

  it.each([
    ["no answer", { outcome: "network_failure" } as Result<TraceStarted>],
    ["an answer that is no trace", { outcome: "ok", body: {} } as Result<TraceStarted>],
  ])("holds a problem of its own for %s", async (_name, result) => {
    const { controller, backend } = await prepared();
    const done = controller.startTrace();
    backend.starts[0]?.answer.resolve(result);
    await done;
    const { traceStart } = controller.getState().workspace;
    expect(traceStart.status).toBe("refused");
    if (traceStart.status === "refused") expect(traceStart.problem.message).toMatch(/did not answer/);
    expect(backend.streams).toHaveLength(0);
  });

  it("never rejects, even when the client does", async () => {
    const { controller, backend } = await prepared();
    const done = controller.startTrace();
    backend.starts[0]?.answer.reject(new Error("rejected"));
    await expect(done).resolves.toBeUndefined();
    expect(controller.getState().workspace.traceStart.status).toBe("refused");
  });

  it("drops an answer that arrives after the grid was changed", async () => {
    const { controller, backend } = await prepared();
    const done = controller.startTrace();
    controller.setColumns("10");
    backend.starts[0]?.answer.resolve(startedAnswer());
    await done;
    expect(controller.getState().trace.status).toBe("idle");
    expect(backend.streams).toHaveLength(0);
    expect(controller.getState().workspace.traceStart).toEqual({ status: "idle" });
  });
});

describe("the events of the stream", () => {
  it("are applied once per frame, however many arrived", async () => {
    const context = await prepared();
    const stream = await running(context);
    const before = context.changes();

    send(stream, COMPLETED.slice(0, 7));

    // Nothing yet, and one frame asked for.
    expect(context.changes()).toBe(before);
    expect(context.frames.pending()).toBe(1);
    const waiting = context.controller.getState().trace;
    expect(waiting.status === "running" && waiting.lastSeq).toBe(0);

    context.frames.run();

    expect(context.changes()).toBe(before + 1);
    const { trace } = context.controller.getState();
    expect(trace.status === "running" && trace.lastSeq).toBe(7);
    expect(itemCount(trace)).toBe(2);
    expect(context.frames.pending()).toBe(0);
  });

  it("are applied in the order received, across frames", async () => {
    const context = await prepared();
    const stream = await running(context);
    send(stream, COMPLETED.slice(0, 4));
    context.frames.run();
    send(stream, COMPLETED.slice(4, 7));
    context.frames.run();
    const { trace } = context.controller.getState();
    if (trace.status !== "running") throw new Error("the trace is not running");
    expect(trace.phase?.name).toBe(COMPLETED[3]?.type === "phase_started" ? COMPLETED[3].name : "");
    expect(trace.feed.map((entry) => entry.seq)).toEqual([2, 3, 6]);
    expect(trace.walls.map((wall) => wall.id)).toEqual(["w1", "w2"]);
  });

  it.each(["completed", "failed", "capped", "cancelled"])(
    "end the trace as %s, with counts equal to the items held (SC-010)",
    async (name) => {
      const context = await prepared();
      await played(context, name);
      const { trace } = context.controller.getState();
      expect(trace.status).toBe(name);
      const counts = shownCounts(trace);
      expect(counts.walls + counts.portals + counts.lights).toBe(itemCount(trace));
    },
  );

  it("close the stream when the ending event is read, before it is even applied", async () => {
    const context = await prepared();
    const stream = await running(context);
    send(stream, COMPLETED);
    expect(stream.closed).toBe(true);
    // The stream ending after its ending event is not a lost connection.
    stream.handlers.onLost();
    context.frames.run();
    expect(context.controller.getState().trace.status).toBe("completed");
  });

  it("on completion open the Export step, in the same change (FR-046)", async () => {
    const context = await prepared();
    context.controller.openStep(3);
    const stream = await running(context);
    send(stream, COMPLETED);
    const before = context.changes();
    context.frames.run();
    expect(context.changes()).toBe(before + 1);
    expect(context.controller.getState().workspace.openStep).toBe(5);
    expect(resultNotDownloaded(context.controller.getState().workspace, context.controller.getState().trace)).toBe(true);
  });

  it.each(["failed", "capped", "cancelled"])("leave the step open as it was after %s", async (name) => {
    const context = await prepared();
    context.controller.openStep(3);
    await played(context, name);
    expect(context.controller.getState().workspace.openStep).toBe(3);
  });

  it("that arrive after the ending change nothing (CR-003)", async () => {
    const context = await prepared();
    const stream = await played(context, "completed");
    const ended = context.controller.getState();
    send(stream, [{ ...COMPLETED[1], seq: 12 }]);
    stream.handlers.onLost();
    context.frames.run();
    expect(context.controller.getState()).toBe(ended);
  });
});

describe("an event that cannot be used", () => {
  const unknown = { type: "something_new", trace_id: TRACE_ID, seq: 2, detail: "from a later version" };

  it("of a type this version does not know is recorded as ignored, and the trace continues", async () => {
    const context = await prepared();
    const stream = await running(context);
    send(stream, [COMPLETED[0], unknown, { ...COMPLETED[1], seq: 3 }]);
    context.frames.run();
    const { trace } = context.controller.getState();
    if (trace.status !== "running") throw new Error(`the trace is ${trace.status}`);
    expect(trace.feed).toEqual([
      { kind: "item_ignored", seq: 2, cause: "invalid_event" },
      { kind: "reasoning", seq: 3, text: COMPLETED[1]?.type === "reasoning" ? COMPLETED[1].text : "" },
    ]);
  });

  it("with a missing field is recorded as ignored at its position", async () => {
    const context = await prepared();
    const stream = await running(context);
    const { text: _text, ...withoutText } = COMPLETED[1] as Extract<TraceEvent, { type: "reasoning" }>;
    send(stream, [COMPLETED[0], withoutText, COMPLETED[2]]);
    context.frames.run();
    const { trace } = context.controller.getState();
    expect(trace.status).toBe("running");
    if (trace.status !== "running") return;
    expect(trace.feed.map((entry) => entry.kind)).toEqual(["item_ignored", "tool_call"]);
    expect(trace.lastSeq).toBe(3);
  });

  it.each([
    ["is not JSON", "{ not json"],
    ["is no object", "7"],
    ["has no position", JSON.stringify({ type: "reasoning", trace_id: TRACE_ID, text: "no seq" })],
  ])("that %s is taken to be the next one, and ignored", async (_name, data) => {
    const context = await prepared();
    const stream = await running(context);
    send(stream, [COMPLETED[0]]);
    stream.handlers.onData(data);
    send(stream, [COMPLETED[2]]);
    context.frames.run();
    const { trace } = context.controller.getState();
    expect(trace.status).toBe("running");
    if (trace.status !== "running") return;
    expect(trace.feed.map((entry) => entry.kind)).toEqual(["item_ignored", "tool_call"]);
  });

  it("outside the grid is recorded as ignored and not drawn", async () => {
    const context = await prepared();
    const stream = await running(context);
    send(stream, [{ type: "wall_placed", trace_id: TRACE_ID, seq: 1, id: "far", a: { x: 0, y: 0 }, b: { x: 13, y: 0 } }]);
    context.frames.run();
    const { trace } = context.controller.getState();
    expect(itemCount(trace)).toBe(0);
    expect(trace.status === "running" && trace.feed).toEqual([{ kind: "item_ignored", seq: 1, cause: "outside_grid" }]);
  });
});

describe("a stream that fails", () => {
  it("lost before an ending is a failed trace with what was received (connection lost)", async () => {
    const context = await prepared();
    const stream = await running(context);
    send(stream, COMPLETED.slice(0, 7));
    stream.handlers.onLost();
    context.frames.run();
    const { trace, workspace } = context.controller.getState();
    expect(trace.status).toBe("failed");
    if (trace.status !== "failed") return;
    expect(trace.reason).toEqual({ source: "connection_lost" });
    expect(trace.counts).toEqual({ walls: 2, portals: 0, lights: 0 });
    expect(trace.feed).toHaveLength(3);
    expect(stream.closed).toBe(true);
    // Start trace is the retry (FR-050), and what was placed is a result not downloaded.
    expect(workspace.traceStart).toEqual({ status: "idle" });
    expect(resultNotDownloaded(workspace, trace)).toBe(true);
  });

  it("with a gap in seq is connection lost, and the stream is closed", async () => {
    const context = await prepared();
    const stream = await running(context);
    send(stream, [COMPLETED[0], COMPLETED[1], COMPLETED[3]]);
    context.frames.run();
    const { trace } = context.controller.getState();
    expect(trace.status).toBe("failed");
    expect(trace.status === "failed" && trace.reason).toEqual({ source: "connection_lost" });
    expect(stream.closed).toBe(true);
    // Whatever still arrives changes nothing.
    const ended = context.controller.getState();
    send(stream, [COMPLETED[2]]);
    context.frames.run();
    expect(context.controller.getState()).toBe(ended);
  });

  it("refused by the backend shows its reason beside the button and ends the trace as failed", async () => {
    const context = await prepared();
    const stream = await running(context);
    const problem: Problem = { kind: "stream_already_opened", message: "Opened before." };
    stream.handlers.onRefused(problem);
    context.frames.run();
    const { trace, workspace } = context.controller.getState();
    expect(trace.status).toBe("failed");
    expect(workspace.traceStart).toEqual({ status: "refused", problem });
    expect(stream.closed).toBe(true);
  });
});

describe("starting again", () => {
  it("replaces the geometry and the feed, when nothing would be lost", async () => {
    const context = await prepared();
    // A trace that placed nothing leaves nothing to lose.
    const first = await running(context);
    send(first, [{ ...COMPLETED[10], seq: 1, counts: { walls: 0, portals: 0, lights: 0 } }]);
    context.frames.run();
    expect(context.controller.getState().trace.status).toBe("completed");

    const second = await running(context, "trace-0002");
    expect(context.controller.getState().workspace.pendingConfirmation).toBeNull();
    expect(second.traceId).toBe("trace-0002");
    const { trace } = context.controller.getState();
    expect(trace.status).toBe("running");
    expect(itemCount(trace)).toBe(0);
    expect(trace.status === "running" && trace.feed).toEqual([]);
  });

  it("asks first when a result is not downloaded, and sends nothing until answered (FR-051)", async () => {
    const context = await prepared();
    await played(context, "completed");
    const before = context.controller.getState().trace;

    await context.controller.startTrace();

    expect(context.backend.starts).toHaveLength(1);
    expect(context.controller.getState().workspace.pendingConfirmation).toEqual({ action: "start_trace" });
    expect(context.controller.getState().trace).toBe(before);
  });

  it("keeps everything when the user declines", async () => {
    const context = await prepared();
    await played(context, "completed");
    const before = context.controller.getState().trace;
    await context.controller.startTrace();

    await context.controller.answerConfirmation(false);

    expect(context.backend.starts).toHaveLength(1);
    expect(context.controller.getState().workspace.pendingConfirmation).toBeNull();
    expect(context.controller.getState().trace).toBe(before);
  });

  it("starts, and replaces geometry and feed, when the user confirms", async () => {
    const context = await prepared();
    await played(context, "completed");
    await context.controller.startTrace();

    const done = context.controller.answerConfirmation(true);
    expect(context.backend.starts).toHaveLength(2);
    // Until the backend has answered, the earlier result is still on the map.
    expect(itemCount(context.controller.getState().trace)).toBe(4);
    context.backend.starts[1]?.answer.resolve(startedAnswer("trace-0002"));
    await done;

    const { trace, workspace } = context.controller.getState();
    expect(trace.status).toBe("running");
    expect(itemCount(trace)).toBe(0);
    expect(workspace.pendingConfirmation).toBeNull();
    expect(context.backend.streams.at(-1)?.traceId).toBe("trace-0002");
  });

  it("is deaf to the stream of the trace before", async () => {
    const context = await prepared();
    const first = await running(context);
    first.handlers.onLost();
    context.frames.run();
    const second = await running(context, "trace-0002");

    // The old stream speaks again: nothing of it reaches the new trace.
    send(first, COMPLETED.slice(0, 3));
    first.handlers.onLost();
    context.frames.run();

    const { trace } = context.controller.getState();
    expect(trace.status).toBe("running");
    expect(trace.status === "running" && trace.lastSeq).toBe(0);
    expect(second.closed).toBe(false);
  });
});

describe("while a trace is running", () => {
  it("the map and the grid cannot change, and no model can be chosen", async () => {
    const context = await prepared();
    await running(context);
    await context.controller.loadMap(new File(["other"], "other.f1"));
    context.controller.setColumns("10");
    context.controller.selectModel("m-2");
    const { workspace, trace } = context.controller.getState();
    expect(context.backend.mapAnswers).toHaveLength(1);
    expect(workspace.grid).toEqual(grid);
    expect(workspace.selectedModelId).toBe("m-1");
    expect(trace.status).toBe("running");
  });
});

describe("cancelling", () => {
  it("asks the backend to cancel the running trace, once, and waits for the ending event", async () => {
    const context = await prepared();
    const stream = await running(context);
    send(stream, COMPLETED.slice(0, 5));
    context.frames.run();

    await context.controller.cancelTrace();
    await context.controller.cancelTrace();

    expect(context.backend.cancels).toEqual([TRACE_ID]);
    const { trace } = context.controller.getState();
    // Still running, with everything it had: only the ending event ends it (FR-047).
    expect(trace.status).toBe("running");
    expect(trace.status === "running" && trace.cancelRequested).toBe(true);
    expect(itemCount(trace)).toBe(1);
    expect(stream.closed).toBe(false);
  });

  it("does nothing when no trace is running", async () => {
    const context = await prepared();
    await context.controller.cancelTrace();
    await played(context, "completed");
    await context.controller.cancelTrace();
    expect(context.backend.cancels).toEqual([]);
  });
});

describe("a cancel that fails (FR-066)", () => {
  const NO_ANSWER: Result<CancelAccepted> = { outcome: "network_failure" };
  const refusedWith = (problem: Problem): Result<CancelAccepted> => ({ outcome: "problem", problem });

  /** A running trace with five events applied, and the cancels answered this way from now on. */
  async function cancellingWith(answer: () => Promise<Result<CancelAccepted>>) {
    const context = await prepared();
    const stream = await running(context);
    send(stream, COMPLETED.slice(0, 5));
    context.frames.run();
    context.backend.cancelAnswer.next = answer;
    return { context, stream };
  }

  it.each([
    ["no answer", () => Promise.resolve(NO_ANSWER), traceNotCancelledProblem()],
    ["a client that rejects", () => Promise.reject(new Error("broken")), traceNotCancelledProblem()],
    [
      "a refusal",
      () => Promise.resolve(refusedWith({ kind: "internal_error", message: "Broke." })),
      { kind: "internal_error", message: "Broke." },
    ],
  ] as const)("after %s the trace is still running, the reason is held, and nothing received is lost", async (_name, answer, problem) => {
    const { context, stream } = await cancellingWith(answer);
    const before = context.controller.getState().trace;

    await context.controller.cancelTrace();

    const { trace, workspace } = context.controller.getState();
    expect(trace).toEqual(before);
    expect(trace.status === "running" && trace.cancelRequested).toBe(false);
    expect(workspace.traceCancel).toEqual({ status: "refused", problem });
    expect(stream.closed).toBe(false);
    // The stream still speaks: the trace goes on.
    send(stream, COMPLETED.slice(5, 6));
    context.frames.run();
    expect(context.controller.getState().trace.status).toBe("running");
  });

  it("can be asked for again in place, which forgets the reason while the answer is awaited", async () => {
    const { context } = await cancellingWith(() => Promise.resolve(NO_ANSWER));
    await context.controller.cancelTrace();
    expect(context.controller.getState().workspace.traceCancel.status).toBe("refused");

    const answer = deferred<Result<CancelAccepted>>();
    context.backend.cancelAnswer.next = () => answer.promise;
    const asked = context.controller.cancelTrace();
    expect(context.backend.cancels).toEqual([TRACE_ID, TRACE_ID]);
    const { trace, workspace } = context.controller.getState();
    expect(trace.status === "running" && trace.cancelRequested).toBe(true);
    expect(workspace.traceCancel).toEqual({ status: "idle" });

    answer.resolve({ outcome: "ok", body: { trace_id: TRACE_ID } });
    await asked;
    expect(context.controller.getState().workspace.traceCancel).toEqual({ status: "idle" });
    expect(context.controller.getState().trace.status).toBe("running");
  });

  it("is not held when the trace has ended by the time the answer arrives", async () => {
    const answer = deferred<Result<CancelAccepted>>();
    const { context, stream } = await cancellingWith(() => answer.promise);
    const asked = context.controller.cancelTrace();
    send(stream, [{ ...recorded("cancelled").at(-1), seq: 6 }]);
    context.frames.run();
    expect(context.controller.getState().trace.status).toBe("cancelled");

    answer.resolve(NO_ANSWER);
    await asked;
    expect(context.controller.getState().trace.status).toBe("cancelled");
    expect(context.controller.getState().workspace.traceCancel).toEqual({ status: "idle" });
  });

  it("is not held against the next trace when its answer arrives late", async () => {
    const answer = deferred<Result<CancelAccepted>>();
    const { context, stream } = await cancellingWith(() => answer.promise);
    const asked = context.controller.cancelTrace();
    stream.handlers.onLost();
    context.frames.run();
    // Nothing downloaded of the lost trace: starting again asks first.
    void context.controller.startTrace();
    void context.controller.answerConfirmation(true);
    context.backend.starts.at(-1)?.answer.resolve(startedAnswer("trace-next"));
    await settle();
    expect(context.controller.getState().trace.status).toBe("running");

    answer.resolve(NO_ANSWER);
    await asked;
    const { trace, workspace } = context.controller.getState();
    expect(trace.status === "running" && trace.traceId).toBe("trace-next");
    expect(trace.status === "running" && trace.cancelRequested).toBe(false);
    expect(workspace.traceCancel).toEqual({ status: "idle" });
  });

  it("refused because the backend no longer has the trace ends the trace here: connection lost, everything kept", async () => {
    const lost: Problem = { kind: "trace_not_found", message: "Gone." };
    const { context, stream } = await cancellingWith(() => Promise.resolve(refusedWith(lost)));

    await context.controller.cancelTrace();

    const { trace, workspace } = context.controller.getState();
    expect(trace.status).toBe("failed");
    if (trace.status !== "failed") return;
    expect(trace.reason).toEqual({ source: "connection_lost" });
    // The five events received: one wall, and a line of reasoning and a tool call in the feed.
    expect(trace.walls).toHaveLength(1);
    expect(trace.feed).toHaveLength(2);
    expect(stream.closed).toBe(true);
    // Held for the Model step. Start trace is the recovery: the map is still there.
    expect(workspace.traceCancel).toEqual({ status: "refused", problem: lost });
    // Nothing is stuck: no trace is running, so the map can be loaded and a trace started.
    expect(startTraceAvailability(workspace, false)).toEqual({ available: true });
  });

  it("a stream lost while the cancel is awaited ends the trace as connection lost, and holds no refusal", async () => {
    const { context, stream } = await cancellingWith(() => Promise.resolve({ outcome: "ok", body: { trace_id: TRACE_ID } }));
    await context.controller.cancelTrace();
    stream.handlers.onLost();
    context.frames.run();
    const { trace, workspace } = context.controller.getState();
    expect(trace.status).toBe("failed");
    expect(trace.status === "failed" && trace.reason).toEqual({ source: "connection_lost" });
    expect(workspace.traceCancel).toEqual({ status: "idle" });
  });
});

describe("recovering with no reload (FR-066)", () => {
  it("after a lost stream a new trace starts on the same map and grid, with a stream of its own", async () => {
    const context = await prepared();
    const first = await running(context);
    send(first, COMPLETED.slice(0, 3));
    first.handlers.onLost();
    context.frames.run();
    expect(context.controller.getState().trace.status).toBe("failed");

    // Nothing was placed, so nothing is asked.
    const second = await running(context, "trace-second");
    expect(second).not.toBe(first);
    expect(context.backend.starts.map((start) => start.sent)).toEqual([
      { map_id: "map-1", model_id: "m-1", segment: false, changeable_geometry: true },
      { map_id: "map-1", model_id: "m-1", segment: false, changeable_geometry: true },
    ]);
    const { trace } = context.controller.getState();
    expect(trace.status === "running" && trace.traceId).toBe("trace-second");
    expect(trace.status === "running" && trace.feed).toEqual([]);
  });

  it("loading the map again sends nothing when no map is held", async () => {
    const backend = fakeBackend();
    const controller = createController({
      client: backend.client,
      storage: null,
      document: { documentElement: { setAttribute: () => {}, removeAttribute: () => {}, offsetWidth: 0 } },
      objectUrls: { createObjectURL: () => "blob:map", revokeObjectURL: () => {} },
    });
    const started = controller.start();
    backend.settingsAnswer.resolve({ outcome: "ok", body: settings });
    await started;
    await controller.loadMapAgain();
    expect(backend.mapAnswers).toEqual([]);
  });

  it("loading the map again sends nothing while a trace is running (FR-019)", async () => {
    const context = await prepared();
    await running(context);
    await context.controller.loadMapAgain();
    expect(context.backend.mapAnswers).toHaveLength(1);
  });

  it("loading the map again does not ask first, even over a result that was not downloaded: the backend cannot give it any more", async () => {
    const context = await prepared();
    await played(context, "completed");
    const before = context.controller.getState();
    expect(before.trace.status).toBe("completed");
    expect(before.workspace.downloaded).toBe(false);
    const held = before.workspace.map?.file;

    const loading = context.controller.loadMapAgain();
    expect(context.controller.getState().workspace.pendingConfirmation).toBeNull();
    expect(context.backend.mapAnswers).toHaveLength(2);
    context.backend.mapAnswers[1]?.resolve({ outcome: "ok", body: { ...details, map_id: "map-2" } });
    await loading;

    const { workspace, trace } = context.controller.getState();
    expect(workspace.map?.details.map_id).toBe("map-2");
    expect(workspace.map?.file).toBe(held);
    expect(trace.status).toBe("idle");
    // Choosing a file is another matter: that still asks (FR-018). Here nothing is left to lose.
    expect(workspace.pendingConfirmation).toBeNull();
  });

  it("a file the user chooses over a result that was not downloaded still asks first (FR-018)", async () => {
    const context = await prepared();
    await played(context, "completed");
    const held = context.controller.getState().workspace.map?.file;
    if (held === undefined) throw new Error("no map is held");
    await context.controller.loadMap(held);
    expect(context.controller.getState().workspace.pendingConfirmation).toEqual({ action: "replace_map", file: held });
    expect(context.backend.mapAnswers).toHaveLength(1);
  });

  it("after a start refused with map_not_found, loading the map again sends the file the screen holds and clears the refusal",
    async () => {
      const kind = "map_not_found";
      const context = await prepared();
      const problem: Problem = { kind, message: "Gone." };
      const asked = context.controller.startTrace();
      context.backend.starts.at(-1)?.answer.resolve({ outcome: "problem", problem });
      await asked;
      expect(context.controller.getState().workspace.traceStart).toEqual({ status: "refused", problem });
      expect(mapMustBeLoadedAgain(problem)).toBe(true);

      const held = context.controller.getState().workspace.map?.file;
      const loading = context.controller.loadMapAgain();
      expect(context.backend.mapAnswers).toHaveLength(2);
      context.backend.mapAnswers[1]?.resolve({ outcome: "ok", body: { ...details, map_id: "map-2" } });
      await loading;

      const { workspace, trace } = context.controller.getState();
      expect(workspace.map?.details.map_id).toBe("map-2");
      expect(workspace.map?.file).toBe(held);
      expect(workspace.traceStart).toEqual({ status: "idle" });
      expect(workspace.grid).toBeNull();
      expect(trace.status).toBe("idle");
      // The model chosen is still chosen.
      expect(workspace.selectedModelId).toBe("m-1");
    },
  );
});

it("needs no frame source of its own in a test: events wait for the frame given", async () => {
  const context = await prepared();
  const stream = await running(context);
  send(stream, COMPLETED.slice(0, 2));
  send(stream, COMPLETED.slice(2, 4));
  expect(context.frames.pending()).toBe(1);
  await settle();
  expect(context.controller.getState().trace.status === "running" && context.controller.getState().trace).toMatchObject({
    lastSeq: 0,
  });
});

// Contract 1.1.0: items change, leave the map and are accepted (orchestrated trace, FR-035).
describe("geometry that changes", () => {
  /** The recorded sequence, brought from the 40 by 30 grid it was recorded on into this one. */
  const scaled = (value: unknown): unknown => {
    if (Array.isArray(value)) return value.map(scaled);
    if (typeof value !== "object" || value === null) return value;
    const record = value as Record<string, unknown>;
    if (typeof record["x"] === "number" && typeof record["y"] === "number") {
      return { x: (record["x"] * grid.columns) / 40, y: (record["y"] * grid.rows) / 30 };
    }
    return Object.fromEntries(Object.entries(record).map(([name, inner]) => [name, scaled(inner)]));
  };
  const CHANGES = recorded("changes").map((value) => scaled(value) as TraceEvent);

  /** The items the events so far leave on the map, counted here without the trace machine. */
  function left(events: readonly TraceEvent[]): { walls: number; portals: number; lights: number } {
    const on = new Map<string, "walls" | "portals" | "lights">();
    for (const value of events) {
      if (value.type === "wall_placed") on.set(value.id, "walls");
      if (value.type === "portal_placed") on.set(value.id, "portals");
      if (value.type === "light_placed") on.set(value.id, "lights");
      if (value.type === "items_removed") value.ids.forEach((id) => on.delete(id));
      if (value.type === "wall_opened") {
        on.delete(value.wall_id);
        value.pieces.forEach((piece) => on.set(piece.id, "walls"));
        on.set(value.portal.id, "portals");
      }
    }
    const kinds = [...on.values()];
    const count = (kind: string): number => kinds.filter((held) => held === kind).length;
    return { walls: count("walls"), portals: count("portals"), lights: count("lights") };
  }

  it("counts, after every event, exactly the items on the map", async () => {
    const context = await prepared();
    const stream = await running(context);
    for (const [index, value] of CHANGES.entries()) {
      send(stream, [value]);
      context.frames.run();
      const { trace } = context.controller.getState();
      if (trace.status === "idle") throw new Error("the trace was started");
      const expected = left(CHANGES.slice(0, index + 1));
      expect(shownCounts(trace), `after event ${value.seq}`).toEqual(expected);
      expect({ walls: trace.walls.length, portals: trace.portals.length, lights: trace.lights.length }).toEqual(expected);
      expect(itemCount(trace)).toBe(expected.walls + expected.portals + expected.lights);
    }
    const { trace } = context.controller.getState();
    expect(trace.status).toBe("completed");
    // Nothing of the sequence was turned away by the validator or left out of the map.
    expect(trace.status !== "idle" && trace.feed.some((entry) => entry.kind === "item_ignored")).toBe(false);
    expect(trace.status !== "idle" && trace.feed.filter((entry) => entry.kind === "change")).toHaveLength(5);
  });

  it("gives the same map when the whole sequence arrives in one frame", async () => {
    const one = await prepared();
    const streamOne = await running(one);
    for (const value of CHANGES) {
      send(streamOne, [value]);
      one.frames.run();
    }
    const all = await prepared();
    await (async () => {
      const stream = await running(all);
      send(stream, CHANGES);
      all.frames.run();
    })();
    expect(all.controller.getState().trace).toEqual(one.controller.getState().trace);
  });

  it("ends the trace as a lost stream when an event names an item the screen does not hold (CR-015)", async () => {
    const context = await prepared();
    const stream = await running(context);
    const accepted = CHANGES.find((value) => value.type === "items_accepted");
    if (accepted === undefined) throw new Error("changes.jsonl holds no items_accepted");
    send(stream, [...CHANGES.slice(0, 5), { ...accepted, seq: 6, ids: ["never-placed"] }]);
    context.frames.run();
    const { trace } = context.controller.getState();
    expect(trace.status).toBe("failed");
    expect(trace.status === "failed" && trace.reason).toEqual({ source: "connection_lost" });
    expect(shownCounts(trace)).toEqual(left(CHANGES.slice(0, 5)));
  });
});
