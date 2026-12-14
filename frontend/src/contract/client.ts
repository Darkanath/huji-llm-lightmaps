/**
 * The requests of the workspace contract (contracts/workspace/v1) and the stream of a trace.
 *
 * This is the only file of the screen that knows an address (FR-071), and only
 * `workspace/controller.ts` calls it.
 *
 * Every request gives one of three results, and never throws:
 *
 * - `ok`: the request succeeded, with its body.
 * - `problem`: the backend refused, with the `Problem` it gave. Refusals are told apart by
 *   the Problem's `kind`, never by the status code, so the status code is not passed on.
 * - `network_failure`: there is no usable answer from the backend. That is: the request
 *   could not be made or its answer could not be read (fetch rejected); or the answer is a
 *   refusal whose body is not a `Problem` (something between the screen and the backend
 *   answered, such as a proxy with no backend behind it); or the answer is a success that
 *   does not hold what the contract requires the client to read (a body that is not JSON, or
 *   an export without its file name or its completeness). Bodies are otherwise not checked
 *   against the contract here.
 */
import type {
  CancelAccepted,
  ConfirmedGrid,
  GridConfirmation,
  GridProposal,
  MapDetails,
  Problem,
  Settings,
  TraceStart,
  TraceStarted,
} from "./generated/api";

/** Where every request of this version of the contract starts. */
const PREFIX = "/api/v1";

export type Result<T> =
  | { outcome: "ok"; body: T }
  | { outcome: "problem"; problem: Problem }
  | { outcome: "network_failure" };

export type ExportCompleteness = "complete" | "partial";

/** The exported file, with what its headers say about it. */
export interface ExportedFile {
  file: Blob;
  /** The name the backend gave the file. */
  fileName: string;
  /** `partial` after a cancelled, failed or capped trace (CR-005). */
  completeness: ExportCompleteness;
}

/** The part of `fetch` the client uses. */
export type FetchLike = (address: string, init?: RequestInit) => Promise<Response>;

export interface StreamHandlers {
  /**
   * The data of one event, as received: the whole event as JSON text, not yet checked. An
   * event of a type this version of the screen does not know is reported like any other,
   * so the caller can record it as ignored and go on, as the contract requires.
   */
  onData(data: string): void;
  /** The backend refused the stream, with its reason. Called at most once; nothing follows. */
  onRefused(problem: Problem): void;
  /**
   * The stream ended or failed without being closed by the caller: the connection is lost.
   * Called at most once; nothing follows it. The caller closes the stream when it reads an
   * ending event, so an ended trace is never reported as lost.
   */
  onLost(): void;
}

export interface EventStream {
  /** Stops the stream. No handler is called afterwards. */
  close(): void;
}

/** What the client reaches the backend with. Left out, each is the browser's own. */
export interface ClientDependencies {
  fetch?: FetchLike;
}

/**
 * A start of a trace as this screen sends it. The screen applies `items_changed`,
 * `items_removed`, `wall_opened` and `items_accepted` (contract 1.1.0), and a backend that
 * sends them refuses a start that does not say so (CR-014): the statement is part of the
 * type, so no caller can leave it out.
 */
export type StatedTraceStart = TraceStart & { changeable_geometry: true };

export interface WorkspaceClient {
  /** Request 1. */
  getSettings(): Promise<Result<Settings>>;
  /** Request 2. The file's bytes are the body and its name goes in the query (research R7). */
  submitMap(file: File): Promise<Result<MapDetails>>;
  /** Request 3. */
  getGridProposal(mapId: string): Promise<Result<GridProposal>>;
  /** Request 4. */
  confirmGrid(mapId: string, confirmation: GridConfirmation): Promise<Result<ConfirmedGrid>>;
  /** Request 5. */
  startTrace(start: StatedTraceStart): Promise<Result<TraceStarted>>;
  /** Request 6. */
  cancelTrace(traceId: string): Promise<Result<CancelAccepted>>;
  /**
   * Request 7. Reads the stream through `fetch` and reports the data of each event in the
   * order received, whatever its type (research R6). It never connects again: a trace
   * cannot be rejoined (CR-010). Closes on request. Events are not checked here.
   */
  openEventStream(traceId: string, handlers: StreamHandlers): EventStream;
  /** Request 8. */
  exportMap(mapId: string): Promise<Result<ExportedFile>>;
}

const NETWORK_FAILURE = { outcome: "network_failure" } as const;

const mapAddress = (mapId: string, rest: string): string =>
  `${PREFIX}/maps/${encodeURIComponent(mapId)}/${rest}`;

const traceAddress = (traceId: string, rest: string): string =>
  `${PREFIX}/traces/${encodeURIComponent(traceId)}/${rest}`;

/**
 * The address of the working image of a confirmed grid, to show in place of the original.
 * The backend gives it with the grid. Null when the grid needed no crop: the working image
 * is then the original, which the screen already holds.
 */
export function workingImageAddress(grid: ConfirmedGrid): string | null {
  return grid.working_image_url;
}

function isProblem(value: unknown): value is Problem {
  if (typeof value !== "object" || value === null) return false;
  const { kind, message } = value as Record<string, unknown>;
  return typeof kind === "string" && typeof message === "string";
}

/** The result of an answer that is not a success: its Problem, or a network failure. */
async function refusal(response: Response): Promise<Result<never>> {
  const body: unknown = await response.json();
  return isProblem(body) ? { outcome: "problem", problem: body } : NETWORK_FAILURE;
}

const DISPOSITION_PARAMETER = /;\s*([^\s=;]+)\s*=\s*("(?:[^"\\]|\\.)*"|[^;]*)/g;
const ENCODED_VALUE = /^utf-8'[^']*'(.*)$/i;

/** The value of `filename*`: a character set, a language and percent-encoded text (RFC 8187). */
function decodeEncodedName(value: string): string | null {
  const encoded = ENCODED_VALUE.exec(value)?.[1];
  if (encoded === undefined) return null;
  try {
    return decodeURIComponent(encoded);
  } catch {
    return null;
  }
}

/**
 * The file name of a `Content-Disposition` header (RFC 6266): `filename*` when it is present
 * and can be decoded, otherwise `filename`, quoted or bare. Null when there is none.
 */
function fileNameOf(disposition: string | null): string | null {
  let plain: string | null = null;
  let encoded: string | null = null;
  for (const [, name = "", raw = ""] of (disposition ?? "").matchAll(DISPOSITION_PARAMETER)) {
    const value = raw.trim();
    const parameter = name.toLowerCase();
    if (parameter === "filename*") {
      encoded ??= decodeEncodedName(value);
    } else if (parameter === "filename") {
      plain ??= value.startsWith('"') ? value.slice(1, -1).replace(/\\(.)/g, "$1") : value;
    }
  }
  return encoded || plain || null;
}

function isCompleteness(value: string | null): value is ExportCompleteness {
  return value === "complete" || value === "partial";
}

/** The requests and the stream, over the given `fetch` or the browser's. */
export function createClient(dependencies: ClientDependencies = {}): WorkspaceClient {
  // Looked up at each use: the browser's fetch must be called as a plain function.
  const send: FetchLike = (address, init) =>
    dependencies.fetch ? dependencies.fetch(address, init) : globalThis.fetch(address, init);

  /** One request, and what to make of a success. Never rejects. */
  async function request<T>(
    address: string,
    init: RequestInit,
    onSuccess: (response: Response) => Promise<Result<T>>,
  ): Promise<Result<T>> {
    try {
      const response = await send(address, init);
      return await (response.ok ? onSuccess(response) : refusal(response));
    } catch {
      // fetch rejected, or a body could not be read or was not JSON.
      return NETWORK_FAILURE;
    }
  }

  /** A request whose answer is JSON, and whose body, when it has one, is JSON too. */
  function requestJson<T>(method: string, address: string, body?: unknown): Promise<Result<T>> {
    const init: RequestInit =
      body === undefined
        ? { method, headers: { Accept: "application/json" } }
        : {
            method,
            headers: { Accept: "application/json", "Content-Type": "application/json" },
            body: JSON.stringify(body),
          };
    return request<T>(address, init, async (response) => ({
      outcome: "ok",
      body: (await response.json()) as T,
    }));
  }

  return {
    getSettings: () => requestJson("GET", `${PREFIX}/settings`),

    submitMap: (file) =>
      request<MapDetails>(
        `${PREFIX}/maps?filename=${encodeURIComponent(file.name)}`,
        {
          method: "POST",
          // Stated, so that the browser does not send the type it guessed from the name: the
          // backend decides everything about the file from its content.
          headers: { Accept: "application/json", "Content-Type": "application/octet-stream" },
          body: file,
        },
        async (response) => ({ outcome: "ok", body: (await response.json()) as MapDetails }),
      ),

    getGridProposal: (mapId) => requestJson("GET", mapAddress(mapId, "grid-proposal")),

    confirmGrid: (mapId, confirmation) => requestJson("PUT", mapAddress(mapId, "grid"), confirmation),

    startTrace: (start) => requestJson("POST", `${PREFIX}/traces`, start),

    cancelTrace: (traceId) => requestJson("POST", traceAddress(traceId, "cancel")),

    exportMap: (mapId) =>
      request<ExportedFile>(mapAddress(mapId, "export"), { method: "GET" }, async (response) => {
        const fileName = fileNameOf(response.headers.get("Content-Disposition"));
        const completeness = response.headers.get("Lightmaps-Export-Completeness");
        if (fileName === null || !isCompleteness(completeness)) return NETWORK_FAILURE;
        return { outcome: "ok", body: { file: await response.blob(), fileName, completeness } };
      }),

    openEventStream(traceId, handlers) {
      const abort = new AbortController();
      let open = true;
      const close = (): void => {
        if (!open) return;
        open = false;
        abort.abort();
      };
      const lost = (): void => {
        if (!open) return;
        close();
        handlers.onLost();
      };

      const read = async (): Promise<void> => {
        const response = await send(traceAddress(traceId, "events"), {
          method: "GET",
          headers: { Accept: "text/event-stream" },
          signal: abort.signal,
        });
        if (!open) return;
        if (!response.ok) {
          const answer = await refusal(response);
          if (!open) return;
          if (answer.outcome !== "problem") return lost();
          close();
          handlers.onRefused(answer.problem);
          return;
        }
        if (response.body === null) return lost();
        const reader = response.body.getReader();
        const parser = eventDataParser((data) => {
          if (open) handlers.onData(data);
        });
        const decoder = new TextDecoder();
        for (;;) {
          const { done, value } = await reader.read();
          if (!open) return;
          if (done) return lost();
          parser.push(decoder.decode(value, { stream: true }));
        }
      };
      // A request that cannot be made and a stream that breaks while read are both "lost".
      read().catch(lost);
      return { close };
    },
  };
}

/**
 * Reads server-sent events from text as it arrives and reports the data of each event that
 * has any. Lines end with CR LF, LF or CR; several `data:` lines of one event are joined by
 * a line feed; an empty line ends the event. The `event:` and `id:` lines repeat what the
 * data holds (its `type` and `seq`), so they are not read, and comment lines are skipped.
 * An event still unfinished when the text stops is never reported.
 */
function eventDataParser(report: (data: string) => void): { push(text: string): void } {
  let rest = "";
  let data: string[] = [];
  const line = (text: string): void => {
    if (text === "") {
      if (data.length > 0) report(data.join("\n"));
      data = [];
    } else if (text.startsWith("data:")) {
      const value = text.slice("data:".length);
      data.push(value.startsWith(" ") ? value.slice(1) : value);
    }
  };
  return {
    push(text) {
      rest += text;
      for (;;) {
        const end = rest.search(/[\r\n]/);
        if (end === -1) return;
        // A CR at the very end may be the first half of a CR LF still to arrive.
        if (rest[end] === "\r" && end === rest.length - 1) return;
        const next = rest[end] === "\r" && rest[end + 1] === "\n" ? end + 2 : end + 1;
        line(rest.slice(0, end));
        rest = rest.slice(next);
      }
    },
  };
}
