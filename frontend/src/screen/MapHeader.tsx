import type { ReactNode } from "react";

import { Switch } from "../design/components/Switch/Switch";
import { formatNumber, formatPixels } from "../workspace/format";
import { gridCellsMessage } from "../workspace/messages";
import styles from "./MapHeader.module.css";

/*
 * The map header (FR-008): at the left the file name, the size of the image and the grid
 * as columns by rows with the cell size; at the right the grid switch, then whatever it is
 * given (the other switch and the zoom controls). It shows what it is passed: after a crop
 * the size is the working size, and the grid is the one drawn on the map.
 */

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
};

export function MapHeader({
  fileName,
  width,
  height,
  grid = null,
  gridShown = true,
  onGridShownChange,
  children,
}: MapHeaderProps) {
  const hasChildren = children !== undefined && children !== null;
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
        </div>
      )}
    </div>
  );
}
