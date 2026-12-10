// What the screen says when something is refused: one sentence builder per refusal kind of
// contracts/workspace/v1/README.md "Refusals", the two kinds the screen decides itself, and
// "connection lost".
//
// Refusals are told apart by `kind` only. Every value in a sentence comes from the Problem
// (its `limit`, its `nearest_columns`) or from an argument; none is written here, so a
// changed configuration changes the sentence with no rebuild (SC-004, SC-015). A kind this
// file does not know is answered with the backend's own `message`.

import type { Limit, Problem } from "../contract/generated/api";
import { formatFileSize, formatList, formatNumber, formatPixels } from "./format";

/** What the screen knows about the refused action and the backend does not repeat. */
export interface MessageContext {
  /** The name of the file that was sent, for the kinds that are about a file (FR-014). */
  readonly fileName?: string | undefined;
}

type Builder = (problem: Problem, context: MessageContext) => string;

/** The file by its name, as the subject of a sentence. */
function theFile(context: MessageContext): string {
  return context.fileName === undefined || context.fileName === ""
    ? "This file"
    : `“${context.fileName}”`;
}

/** The number a limit of this name carries, or null when the problem has no such limit. */
function numberLimit(limit: Limit | undefined, name: string): number | null {
  return limit?.name === name && typeof limit.value === "number" && Number.isFinite(limit.value)
    ? limit.value
    : null;
}

/** The labels a limit of this name carries, or null when the problem has no such limit. */
function listLimit(limit: Limit | undefined, name: string): readonly string[] | null {
  return limit?.name === name && Array.isArray(limit.value) && limit.value.length > 0
    ? limit.value
    : null;
}

const builders = {
  // Submit a map.
  format_not_accepted: (problem, context) => {
    const formats = listLimit(problem.limit, "accepted_formats");
    const reason = `${theFile(context)} is not in an accepted format.`;
    return formats === null ? reason : `${reason} Use ${formatList(formats)}.`;
  },
  file_too_large: (problem, context) => {
    const bytes = numberLimit(problem.limit, "max_file_size_bytes");
    const reason = `${theFile(context)} is too large.`;
    return bytes === null ? reason : `${reason} The largest file accepted is ${formatFileSize(bytes)}.`;
  },
  dimension_too_large: (problem, context) => {
    const pixels = numberLimit(problem.limit, "max_image_dimension_px");
    const reason = `${theFile(context)} has too many pixels on one side.`;
    return pixels === null ? reason : `${reason} The longest side accepted is ${formatPixels(pixels)}.`;
  },
  not_an_image: (_problem, context) => `${theFile(context)} could not be read as an image.`,

  // Confirm a grid.
  columns_out_of_range: (problem) => {
    const columns = numberLimit(problem.limit, "max_columns");
    return columns === null
      ? "Enter a whole number of columns within the range allowed."
      : `Enter a whole number of columns, no more than ${formatNumber(columns)}.`;
  },
  cell_too_small: () =>
    "With this many columns a cell would be smaller than one pixel. Enter fewer columns.",
  no_complete_row: () =>
    "With this many columns a cell is taller than the image, so no complete row fits. Enter more columns.",
  crop_too_large: (problem) => {
    const reason = "This number of columns would cut a whole cell or more off an edge of the image.";
    return typeof problem.nearest_columns === "number"
      ? `${reason} The nearest that fits is ${formatNumber(problem.nearest_columns)} columns.`
      : `${reason} No number of columns close to it fits this image.`;
  },
  crop_consent_required: () =>
    "This grid cuts a strip off the right or bottom edge of the image. Accept the crop to confirm the grid.",

  // Start a trace.
  grid_not_confirmed: () => "Confirm the grid before starting a trace.",
  model_unknown: () => "The chosen model is no longer offered. Choose another model.",
  provider_key_missing: () =>
    "The provider of the chosen model has no key configured. Choose a model of another provider.",

  // The stream.
  stream_already_opened: () =>
    "The progress of this trace was already opened once, and a trace cannot be rejoined.",

  // Export.
  nothing_to_export: () => "There is nothing to download yet. Run a trace first.",
  export_unavailable: () => "The file could not be produced. Try the download again.",

  // Several requests.
  trace_running: () => "A trace is running. Wait for it to end, or cancel it.",
  map_not_found: () => "The backend no longer has this map. Load the map again.",
  trace_not_found: () => "The backend no longer has this trace. Start a new trace.",
  invalid_request: () =>
    "The backend did not accept the request as it was sent. Reload the page and try again.",
  internal_error: () => "Something went wrong in the backend. Try again.",
} satisfies Record<string, Builder>;

/** A refusal kind the screen has its own sentence for. */
export type KnownKind = keyof typeof builders;

/** Every kind the screen has its own sentence for. */
export const KNOWN_KINDS = Object.keys(builders) as readonly KnownKind[];

function isKnown(kind: string): kind is KnownKind {
  return Object.hasOwn(builders, kind);
}

/**
 * The sentence for a refusal. For a kind this screen does not know, the backend's message.
 */
export function problemMessage(problem: Problem, context: MessageContext = {}): string {
  if (!isKnown(problem.kind)) return problem.message;
  const build: Builder = builders[problem.kind];
  return build(problem, context);
}

// The two reasons the screen decides before anything is sent, so they are not kinds of the
// contract.

/** More than one file was dropped or chosen. */
export function tooManyFilesMessage(fileCount: number): string {
  return `Drop one file at a time. ${formatNumber(fileCount)} files were dropped.`;
}

/** What was dropped is not a file (text or a link, for instance). */
export function notAFileMessage(): string {
  return "That is not a file. Drop an image file, or choose one.";
}

/** The stream of a running trace was lost. */
export function connectionLostMessage(): string {
  return "The connection was lost. Everything received until then is kept.";
}
