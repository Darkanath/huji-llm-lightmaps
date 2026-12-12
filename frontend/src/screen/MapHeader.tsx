import type { ReactNode } from "react";

import { Button } from "../design/components/Button/Button";
import { Switch } from "../design/components/Switch/Switch";
import { formatNumber, formatPixels, formatZoom } from "../workspace/format";
import { gridCellsMessage } from "../workspace/messages";
import styles from "./MapHeader.module.css";

/*
 * The map header (FR-008): at the left the file name, the size of the image and the grid
 * as columns by rows with the cell size; at the right the grid switch, then whatever it is
 * given (the other switch), then the zoom controls (FR-009): zoom out, a button that shows
 * the zoom and returns to the fitted view, zoom in. It shows what it is passed: after a
 * crop the size is the working size, and the grid is the one drawn on the map. The zoom
 * and its limits are worked out where the size of the map area is known.
 */

/** The zoom of the map, as the three controls need it. */
export type MapHeaderZoom = {
  /** The zoom shown, where 100 is one image pixel on one screen pixel; null while it
   *  cannot be worked out. */
  percent: number | null;
  /** The whole map is in view. */
  fitted: boolean;
  /** False at the largest zoom. */
  canZoomIn: boolean;
  /** False while the whole map is in view. */
  canZoomOut: boolean;
  onZoomIn: () => void;
  onZoomOut: () => void;
  onFit: () => void;
};

/** The marks of the two zoom buttons, in a 20 by 20 box. */
const MINUS = "M5 10h10";
const PLUS = "M5 10h10M10 5v10";

function ZoomMark({ d }: { d: string }) {
  return (
    <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true" focusable="false">
      <path d={d} />
    </svg>
  );
}

/**
 * What the middle button is called: what it does, and the zoom as it is. The zoom is part
 * of the name itself and not an aside in brackets: while zoomed in it is the text the
 * button shows, and a name must hold the text that is seen (speech input says what it reads).
 */
function fitName({ percent, fitted }: MapHeaderZoom): string {
  if (percent === null) return "Fit the whole map";
  return `Fit the whole map, ${fitted ? "shown" : "now"} at ${formatZoom(percent)}`;
}

function ZoomControls({ zoom }: { zoom: MapHeaderZoom }) {
  const { percent, fitted } = zoom;
  return (
    <div className={styles.zoom}>
      <Button
        iconOnly
        aria-label="Zoom out"
        disabledReason={zoom.canZoomOut ? undefined : "The whole map is shown."}
        reasonHidden
        onClick={zoom.onZoomOut}
      >
        <ZoomMark d={MINUS} />
      </Button>
      <Button className={styles.fit} aria-label={fitName(zoom)} onClick={zoom.onFit}>
        {fitted || percent === null ? "Fit" : formatZoom(percent)}
      </Button>
      <Button
        iconOnly
        aria-label="Zoom in"
        disabledReason={zoom.canZoomIn ? undefined : "The map is at its largest zoom."}
        reasonHidden
        onClick={zoom.onZoomIn}
      >
        <ZoomMark d={PLUS} />
      </Button>
    </div>
  );
}

export type MapHeaderProps = {
  fileName: string;
  /** The size shown, in pixels. */
  width: number;
  height: number;
  /** The grid drawn on the map; null or left out while there is none. */
  grid?: { readonly columns: number; readonly rows: number; readonly cell_size_px: number } | null | undefined;
  /** Whether the grid is shown on the map: the state of the switch. */
  gridShown?: boolean | undefined;
  /** The user asked to show or hide the grid. Left out, there is no switch. */
  onGridShownChange?: ((shown: boolean) => void) | undefined;
  /** The controls at the right, after the grid switch. */
  children?: ReactNode;
  /** The zoom of the map. Left out, there are no zoom controls. */
  zoom?: MapHeaderZoom | undefined;
};

export function MapHeader({
  fileName,
  width,
  height,
  grid = null,
  gridShown = true,
  onGridShownChange,
  children,
  zoom,
}: MapHeaderProps) {
  const hasChildren = (children !== undefined && children !== null) || zoom !== undefined;
  return (
    <div className={styles.header}>
      <p className={styles.details}>
        {/* Cut short when long; the whole name stays in the text and is the title. */}
        <span className={styles.name} title={fileName}>
          {fileName}
        </span>
        <span className={styles.detail}>
          <span className={styles.separator} aria-hidden="true">
            ·
          </span>
          <span className={styles.size}>{`${formatNumber(width)} × ${formatPixels(height)}`}</span>
        </span>
        {grid === null ? null : (
          <span className={styles.detail}>
            <span className={styles.separator} aria-hidden="true">
              ·
            </span>
            <span className={styles.size}>{gridCellsMessage(grid)}</span>
          </span>
        )}
      </p>
      {onGridShownChange === undefined && !hasChildren ? null : (
        <div className={styles.controls}>
          {onGridShownChange === undefined ? null : (
            <Switch label="Grid" checked={gridShown} onChange={onGridShownChange} />
          )}
          {children}
          {zoom === undefined ? null : <ZoomControls zoom={zoom} />}
        </div>
      )}
    </div>
  );
}
