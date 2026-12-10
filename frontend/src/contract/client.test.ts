import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { createClient, EVENT_TYPES, workingImageAddress } from "./client";
import type { EventSourceLike, FetchLike, Result } from "./client";
import type { ConfirmedGrid, Problem } from "./generated/api";

interface Call {
  address: string;
  init: RequestInit;
}

/** A replacement for fetch that records each call and answers with what `answer` gives. */
function fakeFetch(answer: () => Response | Promise<Response>): { fetch: FetchLike; calls: Call[] } {
  const calls: Call[] = [];
  const fetch: FetchLike = async (address, init) => {
    calls.push({ address, init: init ?? {} });
    return answer();
  };
  return { fetch, calls };
}

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function onlyCall(calls: Call[]): Call {
  expect(calls).toHaveLength(1);
  return calls[0] as Call;
}

function header(call: Call, name: string): string | null {
  return new Headers(call.init.headers).get(name);
}

const problem: Problem = { kind: "trace_running", message: "A trace is running." };

/** Every JSON request: how it is called, what it must send, and a body it may receive. */
const requests: {
  name: string;
  call: (fetch: FetchLike) => Promise<Result<unknown>>;
  method: string;
  address: string;
  status: number;
  body: unknown;
  sent?: unknown;
}[] = [
  {
    name: "settings",
    call: (fetch) => createClient({ fetch }).getSettings(),
    method: "GET",
    address: "/api/v1/settings",
    status: 200,
    body: { contract_version: "1.0.0", simulated: true },
  },
  {
    name: "grid proposal",
    call: (fetch) => createClient({ fetch }).getGridProposal("map 1/é"),
    method: "GET",
    address: "/api/v1/maps/map%201%2F%C3%A9/grid-proposal",
    status: 200,
    body: { available: false, reason: "No grid lines were found." },
  },
  {
    name: "confirm grid",
    call: (fetch) =>
      createClient({ fetch }).confirmGrid("map 1/é", { columns: 30, crop_consent: true }),
    method: "PUT",
    address: "/api/v1/maps/map%201%2F%C3%A9/grid",
    status: 200,
    body: { columns: 30, rows: 22, working_image_url: null },
    sent: { columns: 30, crop_consent: true },
  },
  {
    name: "start trace",
    call: (fetch) => createClient({ fetch }).startTrace({ map_id: "m1", model_id: "model-a" }),
    method: "POST",
    address: "/api/v1/traces",
    status: 201,
    body: { trace_id: "t1", events_url: "/api/v1/traces/t1/events" },
    sent: { map_id: "m1", model_id: "model-a" },
  },
  {
    name: "cancel trace",
    call: (fetch) => createClient({ fetch }).cancelTrace("trace 1/é"),
    method: "POST",
    address: "/api/v1/traces/trace%201%2F%C3%A9/cancel",
    status: 202,
    body: { trace_id: "trace 1/é" },
  },
];

describe.each(requests)("$name", ({ call, method, address, status, body, sent }) => {
  it("sends the method, address, headers and body of the contract", async () => {
    const { fetch, calls } = fakeFetch(() => json(status, body));
    await call(fetch);
    const made = onlyCall(calls);
    expect(made.init.method).toBe(method);
    expect(made.address).toBe(address);
    expect(header(made, "Accept")).toBe("application/json");
    if (sent === undefined) {
      expect(made.init.body ?? null).toBeNull();
      expect(header(made, "Content-Type")).toBeNull();
    } else {
      expect(header(made, "Content-Type")).toBe("application/json");
      expect(JSON.parse(made.init.body as string)).toEqual(sent);
    }
  });

  it("gives the body on success", async () => {
    const { fetch } = fakeFetch(() => json(status, body));
    expect(await call(fetch)).toEqual({ outcome: "ok", body });
  });

  it("gives the Problem of a refusal", async () => {
    const { fetch } = fakeFetch(() => json(409, problem));
    expect(await call(fetch)).toEqual({ outcome: "problem", problem });
  });

  it("gives a network failure when fetch rejects", async () => {
    const fetch: FetchLike = () => Promise.reject(new TypeError("Failed to fetch"));
    expect(await call(fetch)).toEqual({ outcome: "network_failure" });
  });

  it("gives a network failure for a refusal whose body is not a Problem", async () => {
    const { fetch } = fakeFetch(
      () => new Response("<html>Bad Gateway</html>", { status: 502 }),
    );
    expect(await call(fetch)).toEqual({ outcome: "network_failure" });
  });

  it("gives a network failure for a success whose body is not JSON", async () => {
    const { fetch } = fakeFetch(() => new Response("<html></html>", { status }));
    expect(await call(fetch)).toEqual({ outcome: "network_failure" });
  });
});

describe("what counts as a Problem", () => {
  it("keeps the limit and the nearest columns", async () => {
    const full: Problem = {
      kind: "crop_too_large",
      message: "The crop is too large.",
      limit: { name: "max_columns", value: 200 },
      nearest_columns: 58,
    };
    const { fetch } = fakeFetch(() => json(422, full));
    expect(await createClient({ fetch }).confirmGrid("m1", { columns: 60, crop_consent: false }))
      .toEqual({ outcome: "problem", problem: full });
  });

  it.each([
    ["no kind", { message: "x" }],
    ["no message", { kind: "x" }],
    ["a kind that is not text", { kind: 1, message: "x" }],
    ["a list", [problem]],
    ["null", null],
  ])("refuses JSON with %s as a network failure", async (_name, body) => {
    const { fetch } = fakeFetch(() => json(500, body));
    expect(await createClient({ fetch }).getSettings()).toEqual({ outcome: "network_failure" });
  });

  it("does not tell refusals apart by status code", async () => {
    for (const status of [400, 404, 409, 413, 415, 422, 500, 503]) {
      const { fetch } = fakeFetch(() => json(status, problem));
      expect(await createClient({ fetch }).getSettings()).toEqual({ outcome: "problem", problem });
    }
  });
});

describe("submit map", () => {
  const details = { map_id: "m1", file_name: "cave.png", width_px: 2800, height_px: 2100, format: "png" };

  it("posts the file itself as the body, with its name in the query", async () => {
    const { fetch, calls } = fakeFetch(() => json(201, details));
    const file = new File([new Uint8Array([1, 2, 3])], "cave.png", { type: "image/png" });
    const result = await createClient({ fetch }).submitMap(file);
    const made = onlyCall(calls);
    expect(made.init.method).toBe("POST");
    expect(made.address).toBe("/api/v1/maps?filename=cave.png");
    expect(made.init.body).toBe(file);
    expect(header(made, "Content-Type")).toBe("application/octet-stream");
    expect(header(made, "Accept")).toBe("application/json");
    expect(result).toEqual({ outcome: "ok", body: details });
  });

  it("encodes spaces, non-ASCII characters and query characters of the file name", async () => {
    const { fetch, calls } = fakeFetch(() => json(201, details));
    const name = "Grotte de l'été & co #2 ?=+ 地図.png";
    await createClient({ fetch }).submitMap(new File([], name));
    const made = onlyCall(calls);
    expect(made.address).not.toMatch(/[ #é地]/);
    const query = new URL(made.address, "http://screen.test").searchParams;
    expect([...query.keys()]).toEqual(["filename"]);
    expect(query.get("filename")).toBe(name);
  });

  it("gives the Problem of a rejection", async () => {
    const rejected: Problem = {
      kind: "file_too_large",
      message: "The file is too large.",
      limit: { name: "max_file_size_bytes", value: 1048576 },
    };
    const { fetch } = fakeFetch(() => json(413, rejected));
    expect(await createClient({ fetch }).submitMap(new File([], "a.png")))
      .toEqual({ outcome: "problem", problem: rejected });
  });

  it("gives a network failure when fetch rejects", async () => {
    const fetch: FetchLike = () => Promise.reject(new TypeError("Failed to fetch"));
    expect(await createClient({ fetch }).submitMap(new File([], "a.png")))
      .toEqual({ outcome: "network_failure" });
  });

  it("gives a network failure for a refusal whose body is not a Problem", async () => {
    const { fetch } = fakeFetch(() => new Response("Request Entity Too Large", { status: 413 }));
    expect(await createClient({ fetch }).submitMap(new File([], "a.png")))
      .toEqual({ outcome: "network_failure" });
  });
});

describe("export", () => {
  function file(headers: Record<string, string>, content = '{"format":0.3}'): Response {
    return new Response(content, {
      status: 200,
      headers: { "Content-Type": "application/octet-stream", ...headers },
    });
  }

  it("gets the file of the map", async () => {
    const { fetch, calls } = fakeFetch(() =>
      file({
        "Content-Disposition": 'attachment; filename="cave.dd2vtt"',
        "Lightmaps-Export-Completeness": "complete",
      }),
    );
    const result = await createClient({ fetch }).exportMap("map 1/é");
    const made = onlyCall(calls);
    expect(made.init.method).toBe("GET");
    expect(made.address).toBe("/api/v1/maps/map%201%2F%C3%A9/export");
    expect(made.init.body ?? null).toBeNull();
    if (result.outcome !== "ok") throw new Error(`expected a file, got ${result.outcome}`);
    expect(result.body.fileName).toBe("cave.dd2vtt");
    expect(result.body.completeness).toBe("complete");
    // Not compared with `Blob` by class: the test environment has more than one.
    expect(result.body.file.size).toBe(14);
    expect(await result.body.file.text()).toBe('{"format":0.3}');
  });

  it("reads a partial export", async () => {
    const { fetch } = fakeFetch(() =>
      file({
        "Content-Disposition": "attachment; filename=cave.dd2vtt",
        "Lightmaps-Export-Completeness": "partial",
      }),
    );
    const result = await createClient({ fetch }).exportMap("m1");
    expect(result).toMatchObject({ outcome: "ok", body: { completeness: "partial" } });
  });

  it.each([
    ["a quoted name", 'attachment; filename="cave.dd2vtt"', "cave.dd2vtt"],
    ["a bare name", "attachment; filename=cave.dd2vtt", "cave.dd2vtt"],
    ["a quoted name with spaces", 'attachment; filename="old cave 2.dd2vtt"', "old cave 2.dd2vtt"],
    [
      "a quoted name with escaped characters and a semicolon",
      'attachment; filename="a \\"big\\" cave; part 2.dd2vtt"',
      'a "big" cave; part 2.dd2vtt',
    ],
    [
      "an encoded name",
      "attachment; filename*=UTF-8''Grotte%20de%20l%27%C3%A9t%C3%A9%20%E5%9C%B0%E5%9B%B3.dd2vtt",
      "Grotte de l'été 地図.dd2vtt",
    ],
    [
      "an encoded name after a plain one",
      "attachment; filename=\"Grotte de l'_t_.dd2vtt\"; filename*=UTF-8''Grotte%20de%20l%27%C3%A9t%C3%A9.dd2vtt",
      "Grotte de l'été.dd2vtt",
    ],
    [
      "an encoded name before a plain one",
      "attachment; filename*=utf-8''%C3%A9t%C3%A9.dd2vtt; filename=\"_t_.dd2vtt\"",
      "été.dd2vtt",
    ],
    [
      "an encoded name with a language",
      "attachment; filename*=UTF-8'fr'%C3%A9t%C3%A9.dd2vtt",
      "été.dd2vtt",
    ],
    ["other letter case and spacing", 'Attachment ; FILENAME = "cave.dd2vtt"', "cave.dd2vtt"],
    [
      "the plain name when the encoded one cannot be decoded",
      "attachment; filename=\"cave.dd2vtt\"; filename*=UTF-8''%E0%A4%A",
      "cave.dd2vtt",
    ],
  ])("takes the file name from %s", async (_name, disposition, expected) => {
    const { fetch } = fakeFetch(() =>
      file({ "Content-Disposition": disposition, "Lightmaps-Export-Completeness": "complete" }),
    );
    const result = await createClient({ fetch }).exportMap("m1");
    expect(result).toMatchObject({ outcome: "ok", body: { fileName: expected } });
  });

  it.each([
    ["no file name header", { "Lightmaps-Export-Completeness": "complete" }],
    [
      "a header without a file name",
      { "Content-Disposition": "attachment", "Lightmaps-Export-Completeness": "complete" },
    ],
    [
      "an empty file name",
      { "Content-Disposition": 'attachment; filename=""', "Lightmaps-Export-Completeness": "complete" },
    ],
    ["no completeness header", { "Content-Disposition": 'attachment; filename="a.dd2vtt"' }],
    [
      "an unknown completeness",
      { "Content-Disposition": 'attachment; filename="a.dd2vtt"', "Lightmaps-Export-Completeness": "some" },
    ],
  ])("gives a network failure for a file with %s", async (_name, headers) => {
    const { fetch } = fakeFetch(() => file(headers));
    expect(await createClient({ fetch }).exportMap("m1")).toEqual({ outcome: "network_failure" });
  });

  it("gives the Problem of a refusal", async () => {
    const refused: Problem = { kind: "nothing_to_export", message: "Nothing has been traced." };
    const { fetch } = fakeFetch(() => json(409, refused));
    expect(await createClient({ fetch }).exportMap("m1"))
      .toEqual({ outcome: "problem", problem: refused });
  });

  it("gives a network failure when fetch rejects", async () => {
    const fetch: FetchLike = () => Promise.reject(new TypeError("Failed to fetch"));
    expect(await createClient({ fetch }).exportMap("m1")).toEqual({ outcome: "network_failure" });
  });

  it("gives a network failure for a refusal whose body is not a Problem", async () => {
    const { fetch } = fakeFetch(() => new Response("Service Unavailable", { status: 503 }));
    expect(await createClient({ fetch }).exportMap("m1")).toEqual({ outcome: "network_failure" });
  });
});

describe("the default fetch", () => {
  it("is the browser's, looked up when a request is made", async () => {
    const original = globalThis.fetch;
    const { fetch, calls } = fakeFetch(() => json(200, { simulated: true }));
    const client = createClient();
    globalThis.fetch = fetch as typeof globalThis.fetch;
    try {
      expect(await client.getSettings()).toEqual({ outcome: "ok", body: { simulated: true } });
      expect(onlyCall(calls).address).toBe("/api/v1/settings");
    } finally {
      globalThis.fetch = original;
    }
  });
});

describe("the working image", () => {
  const grid: ConfirmedGrid = {
    columns: 30,
    rows: 22,
    cell_size_px: 66,
    crop_right_px: 20,
    crop_bottom_px: 48,
    working_width_px: 1980,
    working_height_px: 1452,
    working_image_url: "/api/v1/maps/m1/working-image",
  };

  it("is at the address the backend gave with the confirmed grid", () => {
    expect(workingImageAddress(grid)).toBe("/api/v1/maps/m1/working-image");
  });

  it("has no address when the grid needed no crop: it is the original", () => {
    expect(workingImageAddress({ ...grid, working_image_url: null })).toBeNull();
  });
});

/** A replacement for EventSource that the test drives by hand. */
class FakeEventSource implements EventSourceLike {
  static opened: FakeEventSource[] = [];
  readonly listeners = new Map<string, ((event: Event) => void)[]>();
  closed = 0;

  constructor(readonly address: string) {
    FakeEventSource.opened.push(this);
  }

  addEventListener(type: string, listener: (event: Event) => void): void {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener]);
  }

  close(): void {
    this.closed += 1;
  }

  /** Delivers to the listeners whether or not the source was closed, as a late event would be. */
  emit(type: string, data?: string): void {
    const event = data === undefined ? new Event(type) : new MessageEvent(type, { data });
    for (const listener of this.listeners.get(type) ?? []) listener(event);
  }
}

function openStream(traceId = "t1") {
  FakeEventSource.opened = [];
  const received: string[] = [];
  let errors = 0;
  const stream = createClient({ EventSource: FakeEventSource }).openEventStream(traceId, {
    onData: (data) => received.push(data),
    onError: () => {
      errors += 1;
    },
  });
  expect(FakeEventSource.opened).toHaveLength(1);
  const source = FakeEventSource.opened[0] as FakeEventSource;
  return { stream, source, received, errors: () => errors };
}

describe("the event stream", () => {
  it("listens for exactly the event types of the contract", () => {
    const schema = JSON.parse(
      readFileSync(
        resolve(import.meta.dirname, "../../../contracts/workspace/v1/schemas/events.schema.json"),
        "utf8",
      ),
    ) as { oneOf: { $ref: string }[]; $defs: Record<string, { properties: { type: { const: string } } }> };
    const inContract = schema.oneOf.map(({ $ref }) => {
      const definition = schema.$defs[$ref.replace("#/$defs/", "")];
      if (definition === undefined) throw new Error(`no definition for ${$ref}`);
      return definition.properties.type.const;
    });
    expect(inContract.length).toBeGreaterThan(0);
    expect([...EVENT_TYPES].sort()).toEqual([...inContract].sort());
  });

  it("opens the stream of the trace", () => {
    const { source } = openStream("trace 1/é");
    expect(source.address).toBe("/api/v1/traces/trace%201%2F%C3%A9/events");
    expect(source.closed).toBe(0);
  });

  it("reports the data of every event type, in order", () => {
    const { source, received, errors } = openStream();
    const sent = EVENT_TYPES.map((type, index) => JSON.stringify({ type, seq: index + 1 }));
    EVENT_TYPES.forEach((type, index) => source.emit(type, sent[index]));
    expect(received).toEqual(sent);
    expect(errors()).toBe(0);
    expect(source.closed).toBe(0);
  });

  it("reports the data unchanged, without reading it", () => {
    const { source, received } = openStream();
    source.emit(EVENT_TYPES[0] as string, "not json {");
    expect(received).toEqual(["not json {"]);
  });

  it("closes on the first error and reports it once", () => {
    const { source, received, errors } = openStream();
    const type = EVENT_TYPES[0] as string;
    source.emit(type, "1");
    source.emit("error");
    expect(source.closed).toBe(1);
    expect(errors()).toBe(1);
    source.emit("error");
    source.emit(type, "2");
    expect(errors()).toBe(1);
    expect(received).toEqual(["1"]);
    expect(source.closed).toBe(1);
  });

  it("closes on request, and reports nothing afterwards", () => {
    const { stream, source, received, errors } = openStream();
    const type = EVENT_TYPES[0] as string;
    source.emit(type, "1");
    stream.close();
    expect(source.closed).toBe(1);
    source.emit(type, "2");
    source.emit("error");
    expect(received).toEqual(["1"]);
    expect(errors()).toBe(0);
    stream.close();
    expect(source.closed).toBe(1);
  });

  it("can be closed from inside a callback", () => {
    FakeEventSource.opened = [];
    const received: string[] = [];
    const stream = createClient({ EventSource: FakeEventSource }).openEventStream("t1", {
      onData: (data) => {
        received.push(data);
        stream.close();
      },
      onError: () => {
        throw new Error("no error was expected");
      },
    });
    const source = FakeEventSource.opened[0] as FakeEventSource;
    const type = EVENT_TYPES[0] as string;
    source.emit(type, "1");
    source.emit(type, "2");
    source.emit("error");
    expect(received).toEqual(["1"]);
    expect(source.closed).toBe(1);
  });

  it("uses the browser's EventSource when none is given", () => {
    FakeEventSource.opened = [];
    const holder = globalThis as { EventSource?: unknown };
    const original = holder.EventSource;
    const client = createClient();
    holder.EventSource = FakeEventSource;
    try {
      client.openEventStream("t1", { onData: () => {}, onError: () => {} });
      expect(FakeEventSource.opened).toHaveLength(1);
    } finally {
      holder.EventSource = original;
    }
  });
});
