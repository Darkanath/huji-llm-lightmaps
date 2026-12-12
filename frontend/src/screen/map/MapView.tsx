import {
  useEffect,
  useId,
  useRef,
  useState,
  type DragEvent,
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
} from "react";

import type { MapViewState } from "../../workspace/state";
import styles from "./MapView.module.css";
import {
  canZoomIn,
  canZoomOut,
  moved,
  shownView,
  viewBoxOf,
  wheelZoomFactor,
  zoomedAt,
  zoomedIn,
  zoomedOut,
  type Size,
} from "./view";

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
  /**
   * What the area shows (FR-009): fitted, or a zoom about a centre. Left out, fitted. The
   * caller holds it; the map draws it, held inside the limits for its area as it is now.
   */
  view?: MapViewState | undefined;
  /** The configured largest zoom, where 100 is one image pixel on one screen pixel. Left
   *  out, the map cannot be zoomed in. */
  maxZoomPercent?: number | undefined;
  /** The keys, a drag or the wheel asked for another view. */
  onViewChange?: ((view: MapViewState) => void) | undefined;
  /** The size of the area the map is drawn in, in screen pixels, whenever it changes: what
   *  the zoom controls outside the map need to work out the same limits. */
  onAreaChange?: ((area: Size) => void) | undefined;
};

const FIT: MapViewState = { mode: "fit" };

/** How far one press of an arrow key moves the view, as a share of the area's side. */
const KEY_STEP_OF_AREA = 0.1;

/** What the keys do, said once for assistive technology; the map is named beside it. */
const KEYS_HINT =
  "Plus and minus zoom in and out. While the map is zoomed in, the arrow keys move it.";

/** The arrow keys, as the direction each moves the view in. */
const ARROWS: Readonly<Record<string, readonly [number, number]>> = {
  ArrowLeft: [-1, 0],
  ArrowRight: [1, 0],
  ArrowUp: [0, -1],
  ArrowDown: [0, 1],
};

/** What the drop would do, said in words while something is dragged over the map. */
const INVITATION = "Drop to replace the map";

/**
 * The map (FR-016): one drawing in pixels of the original image, holding the image and
 * the layers it is given. The part of the image that is shown is the drawing's `viewBox`
 * and nothing else: the crop, the zoom and the pan are each a change of that box, so the
 * image and every layer move together (R8, FR-009). Fitted, the visible part is whole in
 * the area; zoomed in, the map is moved by dragging, by scrolling and by the arrow keys.
 * It is zoomed by the plus and minus keys while it has the focus, and at the pointer by
 * the wheel with Control held, which is also what a pinch on a trackpad sends.
 *
 * A file dropped on it replaces the map. It only shows and reports: what happens to a
 * file, and what view is held, is the caller's business.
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
  view = FIT,
  maxZoomPercent = 0,
  onViewChange,
  onAreaChange,
}: MapViewProps) {
  // Entering a child fires before leaving the parent, so the drags are counted.
  const depth = useRef(0);
  const visibleId = useId();
  const hintId = useId();
  const mapElement = useRef<HTMLDivElement>(null);
  // The size of the area, in screen pixels; null until it has been measured.
  const [area, setArea] = useState<Size | null>(null);
  // The pointer that is dragging the map, and where it last was.
  const drag = useRef<{ pointerId: number; x: number; y: number } | null>(null);
  const [panning, setPanning] = useState(false);

  const image: Size = { width: visibleWidth, height: visibleHeight };
  const shown = shownView(view, image, area, maxZoomPercent);
  const zoomed = shown !== null && !shown.fitted;

  // The area is measured by the browser and followed as it changes. Where the browser
  // cannot say, the size stays unknown and the whole image is drawn.
  const reportArea = useRef(onAreaChange);
  useEffect(() => {
    reportArea.current = onAreaChange;
  }, [onAreaChange]);
  useEffect(() => {
    const element = mapElement.current;
    if (element === null || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver((entries) => {
      const rect = entries[entries.length - 1]?.contentRect;
      if (rect === undefined) return;
      const next: Size = { width: rect.width, height: rect.height };
      setArea(next);
      reportArea.current?.(next);
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  /** Moves the view by a distance on the screen. False when nothing moved. */
  const moveBy = (dx: number, dy: number): boolean => {
    const next = moved(shown, dx, dy, image, area);
    if (next === null) return false;
    onViewChange?.(next);
    return true;
  };

  // The wheel moves a zoomed map and is otherwise the page's. The page is kept from
  // scrolling only when the map moved, which a listener of React's cannot do: its wheel
  // listeners are passive. The handler is kept current without listening again.
  //
  // With Control held the wheel zooms at the pointer; a pinch on a trackpad reaches the
  // page as exactly that. The browser's own zoom of the page is then kept away from the
  // map, also at either end of the range, where nothing changes.
  const onWheel = useRef<(event: WheelEvent) => void>(() => undefined);
  useEffect(() => {
    onWheel.current = (event) => {
      if (event.metaKey) return;
      if (!event.ctrlKey) {
        if (moveBy(event.deltaX, event.deltaY)) event.preventDefault();
        return;
      }
      if (shown === null) return;
      event.preventDefault();
      const corner = event.currentTarget instanceof Element ? event.currentTarget.getBoundingClientRect() : null;
      const point = { x: event.clientX - (corner?.left ?? 0), y: event.clientY - (corner?.top ?? 0) };
      const factor = wheelZoomFactor(event.deltaY, event.deltaMode);
      const next = zoomedAt(shown, factor, point, image, area, maxZoomPercent);
      if (next !== null) onViewChange?.(next);
    };
  });
  useEffect(() => {
    const element = mapElement.current;
    if (element === null) return;
    const listener = (event: WheelEvent) => onWheel.current(event);
    element.addEventListener("wheel", listener, { passive: false });
    return () => element.removeEventListener("wheel", listener);
  }, []);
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

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    dismiss();
    // With one of these held the key is the browser's or the system's.
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    const { key } = event;
    if (key === "+" || key === "=") {
      event.preventDefault();
      if (shown !== null && area !== null && canZoomIn(shown, image, area, maxZoomPercent)) {
        onViewChange?.(zoomedIn(shown, image, area, maxZoomPercent));
      }
      return;
    }
    if (key === "-" || key === "_") {
      event.preventDefault();
      if (shown !== null && area !== null && canZoomOut(shown)) {
        onViewChange?.(zoomedOut(shown, image, area, maxZoomPercent));
      }
      return;
    }
    const arrow = ARROWS[key];
    if (arrow === undefined || area === null) return;
    const [right, down] = arrow;
    // An arrow that moves nothing scrolls the page, as it does anywhere else.
    if (moveBy(right * area.width * KEY_STEP_OF_AREA, down * area.height * KEY_STEP_OF_AREA)) {
      event.preventDefault();
    }
  };

  const onPointerDown = (event: PointerEvent<HTMLDivElement>) => {
    dismiss();
    if (!zoomed || event.button !== 0) return;
    drag.current = { pointerId: event.pointerId, x: event.clientX, y: event.clientY };
    setPanning(true);
    // The drag goes on when the pointer leaves the map. Not every pointer can be held.
    try {
      event.currentTarget.setPointerCapture(event.pointerId);
    } catch {
      // The drag then ends where the pointer leaves, and nothing else is lost.
    }
  };

  const onPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    const last = drag.current;
    if (last === null || last.pointerId !== event.pointerId) return;
    drag.current = { pointerId: last.pointerId, x: event.clientX, y: event.clientY };
    // The image follows the pointer, so the view moves the other way.
    moveBy(last.x - event.clientX, last.y - event.clientY);
  };

  const endPan = () => {
    drag.current = null;
    setPanning(false);
  };

  return (
    // One stop of the Tab order, for the keys that zoom and move the map (FR-009, FR-067).
    // Dropping is the pointer's second route to a new map; the keyboard's is the file picker.
    // No element and no role is a view that is zoomed and moved; a named group that takes
    // the focus is the nearest, and says its keys in its description.
    // oxlint-disable-next-line jsx-a11y/no-noninteractive-element-interactions -- see above
    <div
      ref={mapElement}
      // oxlint-disable-next-line jsx-a11y/prefer-tag-over-role -- none of the elements with this role is a view of a picture
      role="group"
      aria-label="Map view"
      aria-describedby={hintId}
      // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- the keys that zoom and move the map need a keyboard stop (FR-067)
      tabIndex={0}
      className={styles.map}
      data-dragging={dragging ? "true" : undefined}
      data-locked={locked ? "true" : undefined}
      data-zoomed={zoomed ? "true" : undefined}
      data-panning={panning ? "true" : undefined}
      onDragEnter={onDragEnter}
      onDragOver={onDragOver}
      onDragLeave={onDragLeave}
      onDrop={onDrop}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={endPan}
      onPointerCancel={endPan}
      onKeyDown={onKeyDown}
    >
      <span id={hintId} className="visually-hidden">
        {KEYS_HINT}
      </span>
      <svg
        className={styles.drawing}
        role="img"
        aria-label={label}
        viewBox={viewBoxOf(shown, image, area)}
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
