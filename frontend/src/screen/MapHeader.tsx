import type { ReactNode } from "react";

import { formatNumber, formatPixels } from "../workspace/format";
import styles from "./MapHeader.module.css";

/*
 * The map header (FR-008): at the left the file name and the size of the image; at the
 * right whatever it is given (the layer switches and the zoom controls). It shows what it
 * is passed: after a crop that is the working size.
 */

export type MapHeaderProps = {
  fileName: string;
  /** The size shown, in pixels. */
  width: number;
  height: number;
  /** The controls at the right. */
  children?: ReactNode;
};

export function MapHeader({ fileName, width, height, children }: MapHeaderProps) {
  return (
    <div className={styles.header}>
      <p className={styles.details}>
        {/* Cut short when long; the whole name stays in the text and is the title. */}
        <span className={styles.name} title={fileName}>
          {fileName}
        </span>
        <span className={styles.separator} aria-hidden="true">
          ·
        </span>
        <span className={styles.size}>{`${formatNumber(width)} × ${formatPixels(height)}`}</span>
      </p>
      {children === undefined || children === null ? null : <div className={styles.controls}>{children}</div>}
    </div>
  );
}
