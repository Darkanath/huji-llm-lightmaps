import { useId } from "react";

import { Button } from "../../design/components/Button/Button";
import { Message } from "../../design/components/Message/Message";
import type { TraceCounts } from "../../trace/machine";
import {
  downloadDoneMessage,
  downloadFailedTitle,
  exportContentsMessage,
  exportNothingMessage,
  exportRunningMessage,
  exportSampleMessage,
  exportSampleTitle,
  exportSummaryMessage,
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
 * While the backend is simulated the step says, in every state and before the button, that
 * the download is a fixed sample (FR-058).
 */

export type ExportStepProps = {
  /** What the step is about: nothing on the map, a trace running, or a result. */
  state: ExportState;
  /** What is on the map, and so what the file will contain. */
  counts: TraceCounts;
  /** The backend is simulated: its file is a fixed sample (FR-058). */
  simulated: boolean;
  /** Where the download stands. */
  download: DownloadState;
  /** A download has succeeded since the trace ended. */
  downloaded: boolean;
  onDownload(): void;
  /** "Trace again with another model": the caller opens the Model step. */
  onTraceAgain(): void;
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
  simulated,
  download,
  downloaded,
  onDownload,
  onTraceAgain,
}: ExportStepProps) {
  const sampleId = useId();
  const offered = state === "complete" || state === "incomplete";

  return (
    <>
      {offered ? (
        <p className={styles.text}>{exportContentsMessage(counts)}</p>
      ) : (
        <p className={styles.text}>{state === "running" ? exportRunningMessage() : exportNothingMessage()}</p>
      )}

      {simulated ? (
        // Information, in every state: the warning tone of this step is the incomplete trace's.
        // Not announced: it is there when the step opens, and the button is described by it.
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
            aria-describedby={simulated ? sampleId : undefined}
            onClick={onDownload}
          >
            Download Universal VTT file
          </Button>
          {download.status === "failed" ? (
            <Message tone="error" title={downloadFailedTitle()} announce="assertive">
              {download.reason}
            </Message>
          ) : null}
          {/* A live region of itself, there from the start, so the sentence is announced when it arrives. */}
          <output className={styles.done}>
            {downloaded && download.status === "idle" ? downloadDoneMessage() : null}
          </output>
          <Button className={styles.button} onClick={onTraceAgain}>
            Trace again with another model
          </Button>
        </div>
      ) : null}
    </>
  );
}
