import { describe, expect, it } from "vitest";

import { createClient, workingImageAddress } from "./client";
import type { FetchLike, Result } from "./client";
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
    call: (fetch) =>
      createClient({ fetch }).startTrace({ map_id: "m1", model_id: "model-a", changeable_geometry: true }),
    method: "POST",
    address: "/api/v1/traces",
    status: 201,
    body: { trace_id: "t1", events_url: "/api/v1/traces/t1/events" },
    // Contract 1.1.0: the start states that this screen applies changes to placed items.
    sent: { map_id: "m1", model_id: "model-a", changeable_geometry: true },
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

/** A stream of bytes the test writes to by hand, as the backend's answer body. */
function streamBody() {
  let controller!: ReadableStreamDefaultController<Uint8Array>;
  const stream = new ReadableStream<Uint8Array>({
    start(given) {
      controller = given;
    },
  });
  const encoder = new TextEncoder();
  return {
    stream,
    write: (text: string) => controller.enqueue(encoder.encode(text)),
    writeBytes: (bytes: Uint8Array) => controller.enqueue(bytes),
    end: () => controller.close(),
    fail: () => controller.error(new Error("connection reset")),
  };
}

/** Lets the client's reading of the stream catch up with what the test wrote. */
const settle = async (): Promise<void> => {
  for (let turn = 0; turn < 20; turn += 1) await Promise.resolve();
  await new Promise((resolve) => setTimeout(resolve, 0));
};

const event = (type: string, data: string, id = "1"): string =>
  `event: ${type}\nid: ${id}\ndata: ${data}\n\n`;

function openStream(traceId = "t1", answer?: () => Response | Promise<Response>) {
  const source = streamBody();
  const { fetch, calls } = fakeFetch(
    answer ??
      (() => new Response(source.stream, { status: 200, headers: { "Content-Type": "text/event-stream" } })),
  );
  const received: string[] = [];
  const refusals: Problem[] = [];
  let lost = 0;
  const stream = createClient({ fetch }).openEventStream(traceId, {
    onData: (data) => received.push(data),
    onRefused: (refused) => refusals.push(refused),
    onLost: () => {
      lost += 1;
    },
  });
  return { stream, source, calls, received, refusals, lost: () => lost };
}

describe("the event stream", () => {
  it("asks for the stream of the trace, as an event stream", async () => {
    const { calls } = openStream("trace 1/é");
    await settle();
    const call = onlyCall(calls);
    expect(call.address).toBe("/api/v1/traces/trace%201%2F%C3%A9/events");
    expect(call.init.method ?? "GET").toBe("GET");
    expect(header(call, "Accept")).toBe("text/event-stream");
    expect(call.init.signal).toBeInstanceOf(AbortSignal);
  });

  it("reports the data of each event in order, whatever its type", async () => {
    const { source, received, lost, refusals } = openStream();
    source.write(event("phase_started", '{"seq":1}', "1"));
    source.write(event("wall_placed", '{"seq":2}', "2") + event("completed", '{"seq":3}', "3"));
    await settle();
    expect(received).toEqual(['{"seq":1}', '{"seq":2}', '{"seq":3}']);
    expect(lost()).toBe(0);
    expect(refusals).toEqual([]);
  });

  it("reports an event of a type this version does not know, so the caller can ignore it and go on", async () => {
    const { source, received, lost } = openStream();
    source.write(event("something_added_later", '{"type":"something_added_later","seq":1}'));
    source.write(event("reasoning", '{"seq":2}', "2"));
    await settle();
    expect(received).toEqual(['{"type":"something_added_later","seq":1}', '{"seq":2}']);
    expect(lost()).toBe(0);
  });

  it("reports the data unchanged, without reading it", async () => {
    const { source, received } = openStream();
    source.write(event("reasoning", "not json {"));
    await settle();
    expect(received).toEqual(["not json {"]);
  });

  it("puts together an event that arrives in pieces, even inside a character", async () => {
    const { source, received } = openStream();
    const bytes = new TextEncoder().encode(event("reasoning", '{"text":"é–ok"}'));
    const cut = bytes.indexOf(0xc3) + 1; // between the two bytes of "é"
    source.writeBytes(bytes.slice(0, 9));
    await settle();
    source.writeBytes(bytes.slice(9, cut));
    await settle();
    expect(received).toEqual([]);
    source.writeBytes(bytes.slice(cut));
    await settle();
    expect(received).toEqual(['{"text":"é–ok"}']);
  });

  it("reads the three line endings, joins data lines, and skips comments and empty events", async () => {
    const { source, received } = openStream();
    source.write("event: a\r\ndata: one\r\n\r\n");
    source.write("event: b\rdata: two\r\r");
    source.write(": keep-alive\n\n");
    source.write("event: c\ndata: first\ndata: second\n\n");
    source.write("event: d\ndata:no space\n\n");
    source.write("event: e\nid: 9\n\n");
    await settle();
    expect(received).toEqual(["one", "two", "first\nsecond", "no space"]);
  });

  it("is lost, once, when the stream ends without being closed", async () => {
    const { source, received, lost } = openStream();
    source.write(event("reasoning", "1"));
    source.end();
    await settle();
    expect(received).toEqual(["1"]);
    expect(lost()).toBe(1);
  });

  it("does not report an event that was cut off when the stream ended", async () => {
    const { source, received, lost } = openStream();
    source.write("event: reasoning\ndata: half");
    source.end();
    await settle();
    expect(received).toEqual([]);
    expect(lost()).toBe(1);
  });

  it("is lost, once, when reading fails, and reports nothing afterwards", async () => {
    const { source, received, lost } = openStream();
    source.write(event("reasoning", "1"));
    await settle();
    source.fail();
    await settle();
    expect(received).toEqual(["1"]);
    expect(lost()).toBe(1);
  });

  it("is lost when the request cannot be made", async () => {
    const { received, lost, refusals } = openStream("t1", () => Promise.reject(new TypeError("offline")));
    await settle();
    expect(received).toEqual([]);
    expect(refusals).toEqual([]);
    expect(lost()).toBe(1);
  });

  it("is lost when a success has no body to read", async () => {
    const { lost } = openStream("t1", () => new Response(null, { status: 200 }));
    await settle();
    expect(lost()).toBe(1);
  });

  it("gives the backend's reason when the stream is refused", async () => {
    const reason: Problem = { kind: "stream_already_opened", message: "This trace is already being read." };
    const { received, lost, refusals } = openStream("t1", () => json(409, reason));
    await settle();
    expect(refusals).toEqual([reason]);
    expect(lost()).toBe(0);
    expect(received).toEqual([]);
  });

  it("is lost when a refusal is not a Problem, as from a proxy with no backend", async () => {
    const { lost, refusals } = openStream("t1", () => new Response("<html>502</html>", { status: 502 }));
    await settle();
    expect(refusals).toEqual([]);
    expect(lost()).toBe(1);
  });

  it("closes on request: the request is abandoned and nothing is reported afterwards", async () => {
    const { stream, source, calls, received, lost } = openStream();
    source.write(event("reasoning", "1"));
    await settle();
    stream.close();
    expect((onlyCall(calls).init.signal as AbortSignal).aborted).toBe(true);
    source.write(event("reasoning", "2"));
    source.end();
    await settle();
    expect(received).toEqual(["1"]);
    expect(lost()).toBe(0);
    stream.close();
  });

  it("can be closed from inside a callback, between two events of one piece", async () => {
    const source = streamBody();
    const { fetch } = fakeFetch(() => new Response(source.stream, { status: 200 }));
    const received: string[] = [];
    const stream = createClient({ fetch }).openEventStream("t1", {
      onData: (data) => {
        received.push(data);
        stream.close();
      },
      onRefused: () => {
        throw new Error("no refusal was expected");
      },
      onLost: () => {
        throw new Error("the stream was closed, not lost");
      },
    });
    source.write(event("completed", "1") + event("reasoning", "2"));
    source.end();
    await settle();
    expect(received).toEqual(["1"]);
  });

  it("can be closed before the answer arrives", async () => {
    let answer!: (response: Response) => void;
    const source = streamBody();
    const { stream, received, lost, refusals } = openStream(
      "t1",
      () => new Promise<Response>((resolve) => (answer = resolve)),
    );
    stream.close();
    answer(new Response(source.stream, { status: 200 }));
    source.write(event("reasoning", "1"));
    await settle();
    expect(received).toEqual([]);
    expect(lost()).toBe(0);
    expect(refusals).toEqual([]);
  });
});
