import { useRef } from "react";
import type { ChangeEvent } from "react";

import type { Settings } from "../../contract/generated/api";
import { Button } from "../../design/components/Button/Button";
import { Message } from "../../design/components/Message/Message";
import { Progress } from "../../design/components/Progress/Progress";
import { formatFileSize, formatList, formatNumber, formatPixels } from "../../workspace/format";
import { problemMessage } from "../../workspace/messages";
import type { LoadedMap, UploadState } from "../../workspace/state";
import styles from "./MapStep.module.css";

/*
 * The body of the Map step (FR-002, FR-012 to FR-019). With no map it points at the map
 * area, where the image is dropped or chosen; with one it describes the image and offers
 * Replace image through a file picker. It shows what it is given and holds no state: the
 * chosen file goes to `onFile`, and whether it may be sent is decided there.
 *
 * Every format, extension and limit named here comes from the settings (SC-004, SC-015).
 */

export type MapStepProps = {
  settings: Settings;
  /** The loaded map, or null while there is none. */
  map: LoadedMap | null;
  upload: UploadState;
  /** The file chosen in the picker. */
  onFile(file: File): void;
  /** Why the image cannot be replaced now (a trace is running, FR-019). */
  lockedReason?: string | undefined;
};

/** A size in pixels as width by height: "2,800 × 2,100 px". */
function pixelSize(width: number, height: number): string {
  return `${formatNumber(width)} × ${formatPixels(height)}`;
}

/** The one-line summary of the step's header: the file name and its size (FR-003). */
export function mapStepSummary(map: LoadedMap | null): string | undefined {
  if (map === null) return undefined;
  const { file_name, width_px, height_px } = map.details;
  return `${file_name} · ${pixelSize(width_px, height_px)}`;
}

/** What is accepted: the same facts as the drop zone states (FR-012). */
function limitsText(settings: Settings): string {
  const labels = settings.accepted_formats.map((format) => format.label);
  const verb = labels.length === 1 ? "is" : "are";
  return `${formatList(labels, "and")} ${verb} accepted, up to ${formatPixels(
    settings.max_image_dimension_px,
  )} on the longer side and ${formatFileSize(settings.max_file_size_bytes)}.`;
}

/** The picker's filter: each format's media type, then its extensions. */
function acceptedTypes(settings: Settings): string {
  return settings.accepted_formats.flatMap((format) => [format.media_type, ...format.extensions]).join(",");
}

/** The image in one line: its format by the configured label, its size, the file's size. */
function imageFacts(settings: Settings, map: LoadedMap): string {
  const { format, width_px, height_px } = map.details;
  // A format the configuration no longer lists has no label to show.
  const label = settings.accepted_formats.find((accepted) => accepted.id === format)?.label;
  return [label, pixelSize(width_px, height_px), formatFileSize(map.file.size)]
    .filter((fact) => fact !== undefined)
    .join(" · ");
}

export function MapStep({ settings, map, upload, onFile, lockedReason }: MapStepProps) {
  const picker = useRef<HTMLInputElement>(null);
  const limits = limitsText(settings);

  if (map === null) {
    return (
      <div className={styles.image}>
        <p className={styles.text}>Drop an image on the map area, or choose one there.</p>
        <p className={styles.text}>{limits}</p>
      </div>
    );
  }

  const locked = lockedReason !== undefined && lockedReason !== "";
  const sending = upload.status === "sending";

  const choose = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.currentTarget.files?.[0];
    // Emptied, so that choosing the same file again is a change.
    event.currentTarget.value = "";
    if (file !== undefined && !locked) onFile(file);
  };

  return (
    <>
      <div className={styles.image}>
        <p className={styles.name} title={map.details.file_name}>
          {map.details.file_name}
        </p>
        <p className={styles.text}>{imageFacts(settings, map)}</p>
        <p className={styles.text}>{limits}</p>
      </div>

      {upload.status === "rejected" ? (
        <Message tone="error" title="The image was not replaced" announce="assertive">
          {problemMessage(upload.problem, { fileName: upload.fileName })} {map.details.file_name} is still loaded.
        </Message>
      ) : null}

      {sending ? <Progress label={`Sending ${upload.fileName}`} /> : null}

      <div className={styles.replace}>
        <Button busy={sending} disabledReason={lockedReason} onClick={() => picker.current?.click()}>
          Replace image
        </Button>
        {/* The button is the control; the picker is opened by it and is not a stop of its own. */}
        <input
          ref={picker}
          type="file"
          hidden
          tabIndex={-1}
          accept={acceptedTypes(settings)}
          disabled={locked || sending}
          onChange={choose}
        />
      </div>

      <p className={styles.note}>Replacing the image clears the grid and any trace.</p>
    </>
  );
}
