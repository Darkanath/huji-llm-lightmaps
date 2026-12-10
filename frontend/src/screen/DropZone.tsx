import { useRef, useState, type ChangeEvent, type DragEvent } from "react";

import type { Settings } from "../contract/generated/api";
import { Button } from "../design/components/Button/Button";
import { Message } from "../design/components/Message/Message";
import { Progress } from "../design/components/Progress/Progress";
import { formatFileSize, formatList, formatPixels } from "../workspace/format";
import { notAFileMessage, problemMessage, tooManyFilesMessage } from "../workspace/messages";
import type { UploadState } from "../workspace/state";
import styles from "./DropZone.module.css";

/*
 * The drop zone: what the map area is while no map is loaded (FR-012). It says what is
 * accepted in the words and numbers of the settings, and offers the only two ways to load
 * a map (FR-013): the file picker and a drop.
 *
 * It sends nothing. Exactly one file is passed to `onFile`; what the backend answers comes
 * back in `upload` (sending, or rejected with the file's name and the problem, FR-014).
 *
 * The two refusals the screen decides itself, more than one file and something that is not
 * a file, are kept here: nothing was sent, so nothing outside the zone has anything to
 * know. Such a notice is the latest thing said until `upload` changes or one file is given.
 */

export type DropZoneProps = {
  /** The accepted formats and the two limits stated, and the picker's filter. */
  settings: Settings;
  /** Whether a file is being sent, or was rejected and why. */
  upload: UploadState;
  /** Exactly one file was chosen or dropped. */
  onFile: (file: File) => void;
};

/** A refusal decided here, with the `upload` it was said after. */
interface OwnRefusal {
  readonly text: string;
  readonly after: UploadState;
}

/** The picker's filter: each format's media type, then its extensions, in the order given. */
function acceptedTypes(settings: Settings): string {
  return settings.accepted_formats.flatMap((format) => [format.media_type, ...format.extensions]).join(",");
}

/** Whether what is dragged holds files, as far as the browser tells before the drop. */
function holdsFiles(event: DragEvent<HTMLElement>): boolean {
  return Array.from(event.dataTransfer.types).includes("Files");
}

/** Whether the one thing dropped is a folder, which comes as a file and is not one. */
function isFolder(event: DragEvent<HTMLElement>): boolean {
  const item = event.dataTransfer.items?.[0];
  return typeof item?.webkitGetAsEntry === "function" && item.webkitGetAsEntry()?.isDirectory === true;
}

export function DropZone({ settings, upload, onFile }: DropZoneProps) {
  const input = useRef<HTMLInputElement>(null);
  /** How many elements of the zone the dragged thing has entered and not yet left. */
  const entered = useRef(0);
  const [dragging, setDragging] = useState(false);
  const [ownRefusal, setOwnRefusal] = useState<OwnRefusal | null>(null);

  const sending = upload.status === "sending";
  // Said after this very `upload`: once it changes, what it says is the later news.
  const refusal = ownRefusal !== null && ownRefusal.after === upload && !sending ? ownRefusal.text : null;

  /** One file goes on; anything else loads nothing and is answered here. */
  const take = (files: readonly File[], folder = false) => {
    const [file] = files;
    if (file !== undefined && files.length === 1 && !folder) {
      setOwnRefusal(null);
      onFile(file);
      return;
    }
    setOwnRefusal({ text: files.length > 1 ? tooManyFilesMessage(files.length) : notAFileMessage(), after: upload });
  };

  const handleChange = (event: ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(event.currentTarget.files ?? []);
    // Emptied, so that choosing the same file again is a change again.
    event.currentTarget.value = "";
    // The picker was closed without a file: nothing happened.
    if (files.length === 0 || sending) return;
    take(files);
  };

  // Prevented in every state, or the browser would leave the page to open the file.
  const handleDragOver = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    const takes = !sending && holdsFiles(event);
    event.dataTransfer.dropEffect = takes ? "copy" : "none";
    if (takes !== dragging) setDragging(takes);
  };

  // Entering something inside the zone comes before leaving what was under the pointer, and
  // both reach the zone: it is left only when as many have been left as were entered.
  const handleDragEnter = (event: DragEvent<HTMLDivElement>) => {
    entered.current += 1;
    handleDragOver(event);
  };

  const handleDragLeave = () => {
    entered.current = Math.max(0, entered.current - 1);
    if (entered.current === 0) setDragging(false);
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    entered.current = 0;
    setDragging(false);
    if (sending) return;
    take(Array.from(event.dataTransfer.files), isFolder(event));
  };

  return (
    <div
      className={styles.zone}
      data-testid="drop-zone"
      data-dragging={dragging ? "true" : undefined}
      data-sending={sending ? "true" : undefined}
      onDragEnter={handleDragEnter}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
    >
      <svg
        className={styles.icon}
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
        focusable="false"
      >
        {dragging ? <path d="M12 4v11M7 10l5 5l5-5M4 20h16" /> : <path d="M12 16V5M7 10l5-5l5 5M4 20h16" />}
      </svg>

      <p className={styles.title}>{dragging ? "Release to load this image" : "Drop a map image here, or choose one"}</p>
      <p className={styles.limits} data-testid="drop-zone-limits">
        Use {formatList(settings.accepted_formats.map((format) => format.label))}. The longest side may be up to{" "}
        {formatPixels(settings.max_image_dimension_px)} and the file up to{" "}
        {formatFileSize(settings.max_file_size_bytes)}.
      </p>

      <div className={styles.picker}>
        {/* The button is the control; the input only opens the browser's own picker. */}
        <input
          ref={input}
          type="file"
          hidden
          tabIndex={-1}
          accept={acceptedTypes(settings)}
          disabled={sending}
          onChange={handleChange}
        />
        <Button
          variant="primary"
          disabledReason={sending ? "Wait until this image has been sent." : undefined}
          onClick={() => input.current?.click()}
        >
          Choose an image
        </Button>
      </div>

      {sending && (
        <div className={styles.below}>
          <Progress label={`Sending “${upload.fileName}”`} />
        </div>
      )}

      {refusal !== null && (
        <div className={styles.below}>
          <Message tone="error" title="Exactly one image is needed" announce="polite">
            {refusal}
          </Message>
        </div>
      )}

      {refusal === null && upload.status === "rejected" && (
        <div className={styles.below}>
          <Message tone="error" title="This image was not loaded" announce="polite">
            {problemMessage(upload.problem, { fileName: upload.fileName })}
          </Message>
        </div>
      )}
    </div>
  );
}
