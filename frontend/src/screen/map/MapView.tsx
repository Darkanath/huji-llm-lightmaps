import { useId, useRef, useState, type DragEvent, type ReactNode } from "react";

import styles from "./MapView.module.css";

export type MapViewProps = {
  /** An object URL of the file the user chose; the image is never fetched back (R8). */
  imageUrl: string;
  /** The size of the original image, in its pixels: the units of the drawing. */
  width: number;
  height: number;
  /**
   * The part of the image that is shown, from its top-left corner: the working size after
   * a confirmed crop (FR-027). Left out, the whole image. The image itself is never
   * changed: what the crop removed is only not drawn (R8).
   */
  visibleWidth?: number | undefined;
  visibleHeight?: number | undefined;
  /** The accessible name of the drawing, such as the file name. */
  label: string;
  /** The layers drawn over the image in the same units: the grid, then the geometry. */
  children?: ReactNode;
  /** Exactly one file was dropped on the map: it replaces the map (FR-013). */
  onFile(file: File): void;
  /** What was dropped cannot be a map: several files (with how many), or no file at all. */
  onInvalidDrop(problem: "too_many_files" | "not_a_file", count: number): void;
  /**
   * Why a map cannot be replaced now, set while a trace is running (FR-019): the sentence
   * the Map step shows. While it is set a dropped file is not passed on.
   */
  lockedReason?: string | undefined;
};

/** What the drop would do, said in words while something is dragged over the map. */
const INVITATION = "Drop to replace the map";

/**
 * The part of the image that is shown, in its pixels. The one place that decides it: the
 * crop, the zoom and the pan are each a change of this box, and every layer follows (R8).
 */
function viewBoxOf(width: number, height: number): string {
  return `0 0 ${width} ${height}`;
}

/**
 * The map (FR-016): one drawing in pixels of the original image, holding the image and
 * the layers it is given, the visible part of it fitted whole into its area. A file dropped on it replaces the
 * map. It only shows and reports: what happens to a file is the caller's business.
 */
export function MapView({
  imageUrl,
  width,
  height,
  visibleWidth = width,
  visibleHeight = height,
  label,
  children,
  onFile,
  onInvalidDrop,
  lockedReason,
}: MapViewProps) {
  // Entering a child fires before leaving the parent, so the drags are counted.
  const depth = useRef(0);
  const visibleId = useId();
  const [dragging, setDragging] = useState(false);
  // The reason a drop was refused, kept in view after the drop until the next action here.
  const [refusal, setRefusal] = useState<string | null>(null);
  // It speaks of the lock it was refused under: a lock that ended or changed takes it away.
  if (refusal !== null && refusal !== lockedReason) setRefusal(null);

  const locked = lockedReason !== undefined;
  const reason = dragging && locked ? lockedReason : refusal;

  const endDrag = () => {
    depth.current = 0;
    setDragging(false);
  };

  const onDragEnter = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    depth.current += 1;
    setDragging(true);
    setRefusal(null);
  };

  const onDragOver = (event: DragEvent<HTMLDivElement>) => {
    // Without this the browser refuses the drop, and then opens the file itself.
    event.preventDefault();
    event.dataTransfer.dropEffect = locked ? "none" : "copy";
  };

  const onDragLeave = () => {
    depth.current = Math.max(0, depth.current - 1);
    if (depth.current === 0) setDragging(false);
  };

  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    endDrag();
    if (lockedReason !== undefined) {
      setRefusal(lockedReason);
      return;
    }
    const files = event.dataTransfer.files;
    const [file] = files;
    if (files.length === 1 && file !== undefined) onFile(file);
    else if (files.length > 1) onInvalidDrop("too_many_files", files.length);
    else onInvalidDrop("not_a_file", files.length);
  };

  const dismiss = () => setRefusal(null);

  return (
    // Not a control: it only hears what happens inside it. Dropping is the pointer's second
    // route to a new map; the keyboard's is the file picker (FR-067).
    <div
      role="presentation"
      className={styles.map}
      data-dragging={dragging ? "true" : undefined}
      data-locked={locked ? "true" : undefined}
      onDragEnter={onDragEnter}
      onDragOver={onDragOver}
      onDragLeave={onDragLeave}
      onDrop={onDrop}
      onPointerDown={dismiss}
      onKeyDown={dismiss}
    >
      <svg
        className={styles.drawing}
        role="img"
        aria-label={label}
        viewBox={viewBoxOf(visibleWidth, visibleHeight)}
        preserveAspectRatio="xMidYMid meet"
      >
        {/* The viewBox fits the visible part into the area but draws what lies beside it
            too, wherever the area is wider or taller; so everything is clipped to it. */}
        <clipPath id={visibleId}>
          <rect x={0} y={0} width={visibleWidth} height={visibleHeight} />
        </clipPath>
        <g clipPath={`url(#${visibleId})`}>
          <image href={imageUrl} x={0} y={0} width={width} height={height} />
          {children}
        </g>
      </svg>
      <div className={styles.overlay} data-shown={dragging || reason !== null ? "true" : undefined}>
        {dragging && !locked && <p className={styles.words}>{INVITATION}</p>}
        {/* Always in the page, so that its text is announced, politely, when it arrives. */}
        <output className={styles.words}>{reason}</output>
      </div>
    </div>
  );
}
