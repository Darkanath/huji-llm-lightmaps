import { useId } from "react";

import { Button } from "../../design/components/Button/Button";
import { Message } from "../../design/components/Message/Message";
import type { TraceCounts } from "../../trace/machine";
import {
  downloadDoneMessage,
  downloadFailedTitle,
  exportContentsMessage,
  exportIncompleteMessage,
  type IncompleteCause,
  exportIncompleteTitle,
  exportNothingMessage,
  exportRunningMessage,
  exportSampleMessage,
  exportSampleTitle,
  exportSummaryMessage,
  loadMapAgainLabel,
} from "../../workspace/messages";
import type { DownloadState, ExportState } from "../../workspace/state";
import styles from "./ExportStep.module.css";

/*
 * The body of the Export step (FR-054 to FR-059): what the file will contain and the
 * download, whenever geometry is on the map and no trace is running; otherwise why there is
 * no download. It shows what it is given and holds no state: the file comes from the
 * backend through the controller (FR-057), and whether it was downloaded is the
 * controller's to say.
 *
 * After a trace that was cancelled, failed or was capped, what the file will contain is
 * said as an "incomplete trace" warning, and the download is still offered (FR-055).
 *
 * While the backend is simulated the step says, in every state and before the button, that
 * the download is a fixed sample (FR-058): as information, beneath the warning when there
 * is one. The warning tone in this step is the incomplete trace's alone.
 */

export type ExportStepProps = {
  /** What the step is about: nothing on the map, a trace running, or a result. */
  state: ExportState;
  /** What is on the map, and so what the file will contain. */
  counts: TraceCounts;
  /**
   * How the trace ended, when it was stopped; null otherwise. The warning names it, and
   * with nothing placed it is why "Trace again" is offered.
   */
  cause: IncompleteCause | null;
  /** The backend is simulated: its file is a fixed sample (FR-058). */
  simulated: boolean;
  /** Where the download stands. */
  download: DownloadState;
  /** A download has succeeded since the trace ended. */
  downloaded: boolean;
  onDownload(): void;
  /** "Trace again with another model": the caller opens the Model step. */
  onTraceAgain(): void;
  /** Sends the map the screen holds to the backend once more. */
  onLoadMapAgain(): void;
};

/**
 * The one-line summary of the step's header: the export state, or that a download failed
 * for as long as the step shows its error.
 */
export function exportStepSummary(state: ExportState, downloaded: boolean, download: DownloadState): string {
  return exportSummaryMessage(state, downloaded, download.status === "failed");
}

export function ExportStep({
  state,
  counts,
  cause,
  simulated,
  download,
  downloaded,
  onDownload,
  onTraceAgain,
  onLoadMapAgain,
}: ExportStepProps) {
  const sampleId = useId();
  const incompleteId = useId();
  const offered = state === "complete" || state === "incomplete";
  // The warning is of a trace that was stopped, and names how.
  const stoppedBy = state === "incomplete" ? cause : null;
  // What the button is described by, in the order it is read: whoever reaches the button
  // hears what the file is.
  const describedBy = [stoppedBy === null ? null : incompleteId, simulated ? sampleId : null]
    .filter((id) => id !== null)
    .join(" ");

  const again = (
    <Button className={styles.button} onClick={onTraceAgain}>
      Trace again with another model
    </Button>
  );

  return (
    <>
      {stoppedBy !== null ? (
        // In place of the plain sentence: the counts are said once. Not announced: it is
        // there when the step is opened, and the status area has announced the outcome.
        <Message id={incompleteId} tone="warning" title={exportIncompleteTitle()}>
          {exportIncompleteMessage(counts, stoppedBy)}
        </Message>
      ) : offered ? (
        <p className={styles.text}>{exportContentsMessage(counts)}</p>
      ) : (
        <p className={styles.text}>{state === "running" ? exportRunningMessage() : exportNothingMessage()}</p>
      )}

      {simulated ? (
        // Information, in every state. Not announced: it is there when the step opens, and
        // the button is described by it.
        <Message id={sampleId} tone="info" title={exportSampleTitle()}>
          {exportSampleMessage()}
        </Message>
      ) : null}

      {offered ? (
        <div className={styles.actions}>
          {/* One button in one place, whatever becomes of the download: focus stays on it. */}
          <Button
            variant="primary"
            className={styles.button}
            busy={download.status === "in_progress"}
            aria-describedby={describedBy === "" ? undefined : describedBy}
            onClick={onDownload}
          >
            Download Universal VTT file
          </Button>
          {download.status === "failed" ? (
            <Message
              tone="error"
              title={downloadFailedTitle()}
              announce="assertive"
              // The backend no longer has the map: downloading again cannot help, the map can.
              action={
                download.loadMapAgain === true ? (
                  <Button onClick={onLoadMapAgain}>{loadMapAgainLabel()}</Button>
                ) : undefined
              }
            >
              {download.reason}
            </Message>
          ) : null}
          {/* A live region of itself, there from the start, so the sentence is announced when it arrives. */}
          <output className={styles.done}>
            {downloaded && download.status === "idle" ? downloadDoneMessage() : null}
          </output>
          {again}
        </div>
      ) : state === "nothing_to_export" && cause !== null ? (
        // A trace was stopped before it placed anything: there is no file, but there is a
        // way on from here, the same as beside a result.
        <div className={styles.actions}>{again}</div>
      ) : null}
    </>
  );
}
