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
import type { TraceEvent } from "./generated/events";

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

/** The part of an `EventSource` the client uses. */
export interface EventSourceLike {
  addEventListener(type: string, listener: (event: Event) => void): void;
  close(): void;
}

export interface StreamHandlers {
  /** The data of one event, as received: the whole event as JSON text, not yet checked. */
  onData(data: string): void;
  /** The stream failed and was closed. Called at most once; nothing follows it. */
  onError(): void;
}

export interface EventStream {
  /** Stops the stream. No handler is called afterwards. */
  close(): void;
}

/** What the client reaches the backend with. Left out, each is the browser's own. */
export interface ClientDependencies {
  fetch?: FetchLike;
  EventSource?: new (address: string) => EventSourceLike;
}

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
  startTrace(start: TraceStart): Promise<Result<TraceStarted>>;
  /** Request 6. */
  cancelTrace(traceId: string): Promise<Result<CancelAccepted>>;
  /**
   * Request 7. Reports the data of each event in the order received. Closes on the first
   * error, because a trace cannot be rejoined (CR-010) and an `EventSource` left open would
   * connect again by itself; and closes on request. Events are not checked here.
   */
  openEventStream(traceId: string, handlers: StreamHandlers): EventStream;
  /** Request 8. */
  exportMap(mapId: string): Promise<Result<ExportedFile>>;
}

/**
 * Every event type of the contract. A server-sent event that names its type reaches only a
 * listener for that name, so the stream needs the whole list. The compiler refuses this
 * object unless it has exactly the types of the generated `TraceEvent`, and a test compares
 * the list with the contract's event schema.
 */
const eventTypes: Record<TraceEvent["type"], true> = {
  phase_started: true,
  reasoning: true,
  tool_call: true,
  wall_placed: true,
  portal_placed: true,
  light_placed: true,
  completed: true,
  failed: true,
  capped: true,
  cancelled: true,
};

export const EVENT_TYPES: readonly string[] = Object.keys(eventTypes);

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

/** The requests and the stream, over the given `fetch` and `EventSource` or the browser's. */
export function createClient(dependencies: ClientDependencies = {}): WorkspaceClient {
  // Looked up at each use: the browser's fetch must be called as a plain function, and a
  // test environment may have no EventSource when the client is created.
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
      const Source = dependencies.EventSource ?? globalThis.EventSource;
      const source = new Source(traceAddress(traceId, "events"));
      let open = true;
      const close = (): void => {
        if (!open) return;
        open = false;
        source.close();
      };
      for (const type of EVENT_TYPES) {
        source.addEventListener(type, (event) => {
          if (open) handlers.onData(String((event as MessageEvent<unknown>).data));
        });
      }
      source.addEventListener("error", () => {
        if (!open) return;
        close();
        handlers.onError();
      });
      return { close };
    },
  };
}
