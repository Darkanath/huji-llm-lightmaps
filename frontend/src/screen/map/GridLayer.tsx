import { useId } from "react";

import type { UsableGrid } from "../../grid/grid";
import styles from "./GridLayer.module.css";

export type GridLayerProps = {
  /** The grid to draw; null while the columns field is empty or its value is refused. */
  grid: UsableGrid | null;
  /** The grid switch of the map header. */
  visible: boolean;
};

/** Keeps a line's width on the screen the same at any zoom (R8). */
const THIN = "non-scaling-stroke";

/**
 * The grid over the map (FR-029, R8): a group for the map's drawing, in pixels of the
 * original image, from its top-left corner. One pattern of one cell on one rectangle, so
 * the cost does not grow with the number of cells (SC-006). What a crop would remove, at
 * the right and at the bottom, is dimmed and hatched. Every number comes from the grid.
 *
 * It says nothing: the Grid step and the map header state the numbers, so the layer is
 * hidden from assistive technology.
 */
export function GridLayer({ grid, visible }: GridLayerProps) {
  const id = useId();
  if (grid === null || !visible) return null;

  const cell = grid.cell_size_px;
  const workingWidth = grid.columns * cell;
  const workingHeight = grid.rows * cell;
  const cropRight = grid.crop_right_px;
  const cropBottom = grid.crop_bottom_px;
  const cropped = cropRight > 0 || cropBottom > 0;
  const cellsId = `${id}-cells`;
  const hatchId = `${id}-hatch`;
  // The edge of one cell. Each tile shows the inner half of its lines, and its
  // neighbours the other half.
  const square = `M0 0H${cell}V${cell}H0Z`;

  return (
    <g className={styles.layer} aria-hidden="true">
      <defs>
        <pattern id={cellsId} patternUnits="userSpaceOnUse" x={0} y={0} width={cell} height={cell}>
          <path className={styles.line} d={square} vectorEffect={THIN} />
        </pattern>
        {cropped && (
          <pattern id={hatchId} patternUnits="userSpaceOnUse" x={0} y={0} width={cell} height={cell}>
            <path className={styles.dim} d={square} />
            {/* Corner to corner, so the hatch runs on from one tile to the next. */}
            <path className={styles.hatch} d={`M0 ${cell}L${cell} 0`} vectorEffect={THIN} />
          </pattern>
        )}
      </defs>
      {/* The right strip runs down the whole image; the bottom one stops where it begins,
          so the corner is not dimmed twice. */}
      {cropRight > 0 && (
        <rect
          fill={`url(#${hatchId})`}
          x={workingWidth}
          y={0}
          width={cropRight}
          height={workingHeight + cropBottom}
        />
      )}
      {cropBottom > 0 && (
        <rect fill={`url(#${hatchId})`} x={0} y={workingHeight} width={workingWidth} height={cropBottom} />
      )}
      {/* Last, so that its own stroke, the outer edge of the working area, is above the
          strips: the pattern alone cuts the last column's and the last row's line in half. */}
      <rect
        className={styles.area}
        fill={`url(#${cellsId})`}
        x={0}
        y={0}
        width={workingWidth}
        height={workingHeight}
        vectorEffect={THIN}
      />
    </g>
  );
}
