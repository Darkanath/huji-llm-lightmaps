import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it, vi } from "vitest";

import type { CancelAccepted, ConfirmedGrid, MapDetails, Problem, Settings, TraceStarted } from "../contract/generated/api";
import type { TraceEvent } from "../contract/generated/events";
import { CONTRACT_VERSION } from "../contract/generated/version";
import { createController, saveWithLink, type ControllerDependencies } from "./controller";
import { downloadNotReceivedMessage, downloadNotSavedMessage, problemMessage } from "./messages";
import { resultNotDownloaded } from "./state";

// The download in the controller (T091): the export is fetched through the client, its
// bytes are saved under the backend's file name through a temporary object URL, and
// "downloaded" is set only when that succeeded, since the confirmations for replacing a
// map, changing a grid and starting again all depend on it (FR-052). The client, the object
// URLs, the saving and "later" are the test's own.

// The client's types, by way of the controller (tests/layering.test.ts).
type WorkspaceClient = NonNullable<ControllerDependencies["client"]>;
type StreamHandlers = Parameters<WorkspaceClient["openEventStream"]>[1];
type Exported = Awaited<ReturnType<WorkspaceClient["exportMap"]>>;
type Result<T> = { outcome: "ok"; body: T } | { outcome: "problem"; problem: Problem } | { outcome: "network_failure" };

const examples = join(import.meta.dirname, "../../../contracts/workspace/v1/examples");

function recorded(name: string): TraceEvent[] {
  return readFileSync(join(examples, `${name}.jsonl`), "utf8")
    .split("\n")
    .filter((line) => line.trim() !== "")
    .map((line) => JSON.parse(line) as TraceEvent);
}

const TRACE_ID = recorded("completed")[0]?.trace_id ?? "";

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
  providers: [{ id: "p-1", name: "Provider one", key_present: true, models: [{ id: "m-1", name: "Model one" }] }],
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

const FILE = new Blob(['{"format":0.3}'], { type: "application/octet-stream" });

const exportedAnswer = (fileName = "cellar.dd2vtt", completeness: "complete" | "partial" = "complete"): Exported => ({
  outcome: "ok",
  body: { file: FILE, fileName, completeness },
});

/** A controller with a map, its grid confirmed and a model selected, and everything it reaches recorded. */
async function prepared() {
  const exports: { mapId: string; answer: Deferred<Exported> }[] = [];
  const streams: StreamHandlers[] = [];
  const starts: Deferred<Result<TraceStarted>>[] = [];
  const maps: Deferred<Result<MapDetails>>[] = [];
  const grids: Deferred<Result<ConfirmedGrid>>[] = [];
  /** What happened outside, in order: an object URL made, a file saved, an object URL revoked. */
  const outside: string[] = [];
  const saved: { address: string; fileName: string }[] = [];
  const blobs: Blob[] = [];
  let later: (() => void)[] = [];
  let frames: (() => void)[] = [];
  const failing = { save: false, createUrl: false };

  const client: WorkspaceClient = {
    getSettings: () => Promise.resolve({ outcome: "ok", body: settings }),
    submitMap: () => {
      const answer = deferred<Result<MapDetails>>();
      maps.push(answer);
      return answer.promise;
    },
    getGridProposal: () => Promise.resolve({ outcome: "ok", body: { available: false, reason: "none" } }),
    confirmGrid: () => {
      const answer = deferred<Result<ConfirmedGrid>>();
      grids.push(answer);
      return answer.promise;
    },
    startTrace: () => {
      const answer = deferred<Result<TraceStarted>>();
      starts.push(answer);
      return answer.promise;
    },
    cancelTrace: (traceId) => Promise.resolve<Result<CancelAccepted>>({ outcome: "ok", body: { trace_id: traceId } }),
    openEventStream: (_traceId, handlers) => {
      streams.push(handlers);
      return { close: () => {} };
    },
    exportMap: (mapId) => {
      const answer = deferred<Exported>();
      exports.push({ mapId, answer });
      return answer.promise;
    },
  };

  let made = 0;
  const controller = createController({
    client,
    storage: null,
    document: { documentElement: { setAttribute: () => {}, removeAttribute: () => {}, offsetWidth: 0 } },
    objectUrls: {
      createObjectURL: (blob) => {
        if (failing.createUrl && !(blob instanceof File)) throw new Error("no room for the file");
        const address = `blob:made-${(made += 1)}`;
        if (!(blob instanceof File)) {
          blobs.push(blob);
          outside.push(`made ${address}`);
        }
        return address;
      },
      revokeObjectURL: (address) => {
        outside.push(`revoked ${address}`);
      },
    },
    requestFrame: (callback) => {
      frames.push(callback);
    },
    saveFile: (address, fileName) => {
      if (failing.save) throw new Error("the browser refused");
      saved.push({ address, fileName });
      outside.push(`saved ${address}`);
    },
    defer: (callback) => {
      later.push(callback);
    },
  });

  await controller.start();
  const loaded = controller.loadMap(new File(["map"], details.file_name));
  maps[0]?.resolve({ outcome: "ok", body: details });
  await loaded;
  controller.setColumns("12");
  const confirmed = controller.confirmGrid();
  grids[0]?.resolve({ outcome: "ok", body: grid });
  await confirmed;
  controller.selectModel("m-1");
  outside.length = 0;

  return {
    controller,
    exports,
    starts,
    maps,
    grids,
    outside,
    saved,
    blobs,
    failing,
    workspace: () => controller.getState().workspace,
    notDownloaded: () => resultNotDownloaded(controller.getState().workspace, controller.getState().trace),
    /** Runs what was put off until later. */
    runLater: () => {
      const due = later;
      later = [];
      for (const callback of due) callback();
    },
    pendingLater: () => later.length,
    /** The stream opened last. */
    lastStream(): StreamHandlers {
      const stream = streams.at(-1);
      if (stream === undefined) throw new Error("no stream was opened");
      return stream;
    },
    /** Starts a trace and answers the start; the stream is open. */
    async start(): Promise<StreamHandlers> {
      const done = controller.startTrace();
      starts.at(-1)?.resolve({ outcome: "ok", body: { trace_id: TRACE_ID, events_url: "/somewhere" } });
      await done;
      const stream = streams.at(-1);
      if (stream === undefined) throw new Error("no stream was opened");
      return stream;
    },
    /** Plays events on a stream and applies them. */
    play(stream: StreamHandlers, events: readonly TraceEvent[]): void {
      for (const event of events) stream.onData(JSON.stringify(event));
      const due = frames;
      frames = [];
      for (const callback of due) callback();
    },
  };
}

type Prepared = Awaited<ReturnType<typeof prepared>>;

/** The same, after a trace that played a whole recorded sequence. */
async function traced(name = "completed"): Promise<Prepared> {
  const context = await prepared();
  context.play(await context.start(), recorded(name));
  expect(context.controller.getState().trace.status).toBe(name);
  return context;
}

/** Asks for the download and answers it. */
async function downloadedWith(context: Prepared, answer: Exported): Promise<void> {
  const done = context.controller.download();
  context.exports.at(-1)?.answer.resolve(answer);
  await done;
}

describe("asking for the download", () => {
  it("fetches the export of the map, and says the download is in progress", async () => {
    const context = await traced();
    void context.controller.download();
    expect(context.exports.map((sent) => sent.mapId)).toEqual(["map-1"]);
    expect(context.workspace().download).toEqual({ status: "in_progress" });
    expect(context.workspace().downloaded).toBe(false);
    expect(context.saved).toEqual([]);
  });

  it("fetches once however often it is asked while the answer is awaited", async () => {
    const context = await traced();
    void context.controller.download();
    void context.controller.download();
    await Promise.race([context.controller.download(), Promise.resolve()]);
    expect(context.exports).toHaveLength(1);
  });

  it("fetches nothing while there is no geometry on the map (FR-056)", async () => {
    const context = await prepared();
    await context.controller.download();
    expect(context.exports).toHaveLength(0);
    expect(context.workspace().download).toEqual({ status: "idle" });
  });

  it("fetches nothing while a trace is running, whatever it has placed", async () => {
    const context = await prepared();
    const stream = await context.start();
    context.play(stream, recorded("completed").slice(0, -1));
    expect(context.controller.getState().trace.status).toBe("running");
    await context.controller.download();
    expect(context.exports).toHaveLength(0);
  });

  it.each(["failed", "capped", "cancelled"])("fetches what a %s trace left (FR-054)", async (name) => {
    const context = await traced(name);
    await downloadedWith(context, exportedAnswer("cellar.dd2vtt", "partial"));
    expect(context.saved).toHaveLength(1);
    expect(context.workspace().downloaded).toBe(true);
  });
});

describe("a download that succeeds", () => {
  it("saves the bytes received under the backend's file name, through an object URL of them", async () => {
    const context = await traced();
    await downloadedWith(context, exportedAnswer("The cellar, level 2.dd2vtt"));
    expect(context.blobs).toEqual([FILE]);
    expect(context.blobs[0]).toBe(FILE);
    expect(context.saved).toEqual([{ address: "blob:made-2", fileName: "The cellar, level 2.dd2vtt" }]);
  });

  it("counts the result as downloaded, and the download is over", async () => {
    const context = await traced();
    expect(context.notDownloaded()).toBe(true);
    await downloadedWith(context, exportedAnswer());
    expect(context.workspace().downloaded).toBe(true);
    expect(context.workspace().download).toEqual({ status: "idle" });
    expect(context.notDownloaded()).toBe(false);
  });

  it("revokes the object URL later, never before the file is saved", async () => {
    const context = await traced();
    await downloadedWith(context, exportedAnswer());
    expect(context.outside).toEqual(["made blob:made-2", "saved blob:made-2"]);
    expect(context.pendingLater()).toBe(1);
    context.runLater();
    expect(context.outside).toEqual(["made blob:made-2", "saved blob:made-2", "revoked blob:made-2"]);
  });

  it("can be repeated, each time fetched and saved anew (the specification's edge cases)", async () => {
    const context = await traced();
    await downloadedWith(context, exportedAnswer());
    void context.controller.download();
    expect(context.exports).toHaveLength(2);
    expect(context.workspace().download).toEqual({ status: "in_progress" });
    // A download succeeded since the trace ended: that stays so while another is fetched.
    expect(context.workspace().downloaded).toBe(true);
    context.exports[1]?.answer.resolve(exportedAnswer());
    await Promise.resolve();
    await Promise.resolve();
    expect(context.saved).toHaveLength(2);
    expect(context.saved[1]?.address).not.toBe(context.saved[0]?.address);
  });

  it("stays downloaded when a repeated download fails", async () => {
    const context = await traced();
    await downloadedWith(context, exportedAnswer());
    await downloadedWith(context, { outcome: "network_failure" });
    expect(context.workspace().download.status).toBe("failed");
    expect(context.workspace().downloaded).toBe(true);
  });
});

describe("a download that fails (FR-059)", () => {
  const refused: Problem = { kind: "export_unavailable", message: "No file." };

  it("refused because the backend no longer has the map says so, for the step to offer loading it again", async () => {
    const lost: Problem = { kind: "map_not_found", message: "Gone." };
    const context = await traced();
    await downloadedWith(context, { outcome: "problem", problem: lost });
    expect(context.workspace().download).toEqual({
      status: "failed",
      reason: problemMessage(lost),
      loadMapAgain: true,
    });
    expect(context.workspace().downloaded).toBe(false);
    expect(context.saved).toEqual([]);
  });

  it.each([
    ["the backend's refusal, in the screen's words", { outcome: "problem", problem: refused } as Exported, problemMessage(refused)],
    [
      "a refusal of a kind the screen does not know, in the backend's words",
      { outcome: "problem", problem: { kind: "new_kind", message: "Something new." } } as Exported,
      "Something new.",
    ],
    ["no answer", { outcome: "network_failure" } as Exported, downloadNotReceivedMessage()],
  ])("holds the reason for %s, and the result is not downloaded", async (_name, answer, reason) => {
    const context = await traced();
    await downloadedWith(context, answer);
    expect(context.workspace().download).toEqual({ status: "failed", reason });
    expect(context.workspace().downloaded).toBe(false);
    expect(context.notDownloaded()).toBe(true);
    expect(context.saved).toEqual([]);
    expect(context.outside).toEqual([]);
  });

  it("holds the same reason when the client itself fails", async () => {
    const context = await traced();
    const done = context.controller.download();
    context.exports[0]?.answer.reject(new Error("broken"));
    await done;
    expect(context.workspace().download).toEqual({ status: "failed", reason: downloadNotReceivedMessage() });
    expect(context.workspace().downloaded).toBe(false);
  });

  it("is not downloaded when the browser does not take the file, and the object URL is still revoked", async () => {
    const context = await traced();
    context.failing.save = true;
    await downloadedWith(context, exportedAnswer());
    expect(context.workspace().download).toEqual({ status: "failed", reason: downloadNotSavedMessage() });
    expect(context.workspace().downloaded).toBe(false);
    context.runLater();
    expect(context.outside).toEqual(["made blob:made-2", "revoked blob:made-2"]);
  });

  it("is not downloaded when no object URL can be made of the file", async () => {
    const context = await traced();
    context.failing.createUrl = true;
    await downloadedWith(context, exportedAnswer());
    expect(context.workspace().download).toEqual({ status: "failed", reason: downloadNotSavedMessage() });
    expect(context.workspace().downloaded).toBe(false);
    expect(context.saved).toEqual([]);
  });

  it("can be tried again, and then succeeds", async () => {
    const context = await traced();
    await downloadedWith(context, { outcome: "network_failure" });
    void context.controller.download();
    expect(context.exports).toHaveLength(2);
    expect(context.workspace().download).toEqual({ status: "in_progress" });
    context.exports[1]?.answer.resolve(exportedAnswer());
    await Promise.resolve();
    await Promise.resolve();
    expect(context.workspace().download).toEqual({ status: "idle" });
    expect(context.workspace().downloaded).toBe(true);
  });
});

describe("what depends on \"downloaded\" (FR-052)", () => {
  const anotherMap = (): File => new File(["other"], "other.f1");

  it("asks before each of the three while the result is not downloaded", async () => {
    const context = await traced();
    await context.controller.startTrace();
    expect(context.workspace().pendingConfirmation).toEqual({ action: "start_trace" });
    await context.controller.answerConfirmation(false);
    context.controller.setColumns("10");
    expect(context.workspace().pendingConfirmation?.action).toBe("change_grid");
    await context.controller.answerConfirmation(false);
    await context.controller.loadMap(anotherMap());
    expect(context.workspace().pendingConfirmation?.action).toBe("replace_map");
    expect(context.starts).toHaveLength(1);
    expect(context.maps).toHaveLength(1);
  });

  it("still asks after a download that failed", async () => {
    const context = await traced();
    await downloadedWith(context, { outcome: "network_failure" });
    await context.controller.startTrace();
    expect(context.workspace().pendingConfirmation).toEqual({ action: "start_trace" });
    expect(context.starts).toHaveLength(1);
  });

  it("still asks while the download is in progress: it has not succeeded yet", async () => {
    const context = await traced();
    void context.controller.download();
    await context.controller.startTrace();
    expect(context.workspace().pendingConfirmation).toEqual({ action: "start_trace" });
  });

  it("starts a new trace without asking once the result is downloaded", async () => {
    const context = await traced();
    await downloadedWith(context, exportedAnswer());
    void context.controller.startTrace();
    expect(context.workspace().pendingConfirmation).toBeNull();
    expect(context.starts).toHaveLength(2);
  });

  it("changes the grid without asking once the result is downloaded", async () => {
    const context = await traced();
    await downloadedWith(context, exportedAnswer());
    context.controller.setColumns("10");
    expect(context.workspace().pendingConfirmation).toBeNull();
    expect(context.workspace().grid).toBeNull();
    expect(context.workspace().columnsInput).toBe("10");
  });

  it("replaces the map without asking once the result is downloaded", async () => {
    const context = await traced();
    await downloadedWith(context, exportedAnswer());
    void context.controller.loadMap(anotherMap());
    expect(context.workspace().pendingConfirmation).toBeNull();
    expect(context.maps).toHaveLength(2);
  });

  it("asks again for the result of the next trace: the download was of the one before", async () => {
    const context = await traced();
    await downloadedWith(context, exportedAnswer());
    context.play(await context.start(), recorded("completed"));
    expect(context.workspace().downloaded).toBe(false);
    expect(context.notDownloaded()).toBe(true);
    await context.controller.startTrace();
    expect(context.workspace().pendingConfirmation).toEqual({ action: "start_trace" });
  });
});

describe("an answer that arrives too late", () => {
  it("is dropped when a new trace has started: nothing is saved and nothing is downloaded", async () => {
    const context = await traced();
    const asked = context.controller.download();
    // The user starts again, and confirms: the result the download was of is replaced.
    await context.controller.startTrace();
    const confirmed = context.controller.answerConfirmation(true);
    context.starts.at(-1)?.resolve({ outcome: "ok", body: { trace_id: TRACE_ID, events_url: "/somewhere" } });
    await confirmed;
    expect(context.workspace().download).toEqual({ status: "idle" });

    context.exports[0]?.answer.resolve(exportedAnswer());
    await asked;
    expect(context.saved).toEqual([]);
    expect(context.outside).toEqual([]);
    expect(context.workspace().downloaded).toBe(false);
    expect(context.workspace().download).toEqual({ status: "idle" });
  });

  it("is not taken for the answer to a later download", async () => {
    const context = await traced();
    const first = context.controller.download();
    await context.controller.startTrace();
    const confirmed = context.controller.answerConfirmation(true);
    context.starts.at(-1)?.resolve({ outcome: "ok", body: { trace_id: TRACE_ID, events_url: "/somewhere" } });
    await confirmed;
    // The new trace ends, and its result is asked for while the old answer is still out.
    context.play(context.lastStream(), recorded("completed"));
    const second = context.controller.download();
    expect(context.exports).toHaveLength(2);

    context.exports[0]?.answer.resolve(exportedAnswer("old.dd2vtt"));
    await first;
    expect(context.saved).toEqual([]);
    expect(context.workspace().download).toEqual({ status: "in_progress" });
    expect(context.workspace().downloaded).toBe(false);

    context.exports[1]?.answer.resolve(exportedAnswer("new.dd2vtt"));
    await second;
    expect(context.saved.map((file) => file.fileName)).toEqual(["new.dd2vtt"]);
    expect(context.workspace().downloaded).toBe(true);
  });
});

describe("saving a file with a link", () => {
  it("clicks a link to the address that downloads under the name, and leaves nothing behind", () => {
    const clicked: { href: string; download: string; inPage: boolean; hidden: boolean }[] = [];
    const onClick = (event: MouseEvent): void => {
      const link = event.target as HTMLAnchorElement;
      clicked.push({
        href: link.getAttribute("href") ?? "",
        download: link.download,
        inPage: link.isConnected,
        hidden: link.hidden === true,
      });
      // Nothing is fetched here: the link is only seen to be clicked.
      event.preventDefault();
    };
    document.addEventListener("click", onClick);
    try {
      saveWithLink("blob:file", "cellar.dd2vtt");
    } finally {
      document.removeEventListener("click", onClick);
    }
    expect(clicked).toEqual([{ href: "blob:file", download: "cellar.dd2vtt", inPage: true, hidden: true }]);
    expect(document.querySelector("a")).toBeNull();
  });

  it("leaves nothing behind when the click fails", () => {
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {
      throw new Error("refused");
    });
    try {
      expect(() => saveWithLink("blob:file", "cellar.dd2vtt")).toThrow("refused");
    } finally {
      click.mockRestore();
    }
    expect(document.querySelector("a")).toBeNull();
  });
});
