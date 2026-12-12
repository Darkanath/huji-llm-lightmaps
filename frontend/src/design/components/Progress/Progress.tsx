import { useId, type CSSProperties } from "react";

import styles from "./Progress.module.css";

export type ProgressProps = {
  /** How far the work has come, from 0 to 1; out-of-range values are clamped. Without a
   *  value the bar is indeterminate: it says "working" and no more. */
  value?: number | undefined;
  /** The accessible name of the bar; shown above it unless `labelHidden`. */
  label: string;
  /** Keep the name for assistive technology and show no label. */
  labelHidden?: boolean | undefined;
  /** The work is going on. Shown by motion, which stops under reduced motion, and stated
   *  without motion by `aria-busy`; the caller's own text should say it too. An
   *  indeterminate bar is active unless told otherwise. */
  active?: boolean | undefined;
};

function clamp(value: number): number {
  if (Number.isNaN(value)) return 0;
  return Math.min(1, Math.max(0, value));
}

export function Progress({ value, label, labelHidden = false, active }: ProgressProps) {
  const id = useId();
  const fraction = value === undefined ? undefined : clamp(value);
  const isActive = active ?? fraction === undefined;
  // The fraction reaches the style sheet as a plain number; the sheet turns it into a width.
  const style = fraction === undefined ? undefined : ({ "--progress-fraction": fraction } as CSSProperties);

  return (
    <div
      className={styles.progress}
      data-form={fraction === undefined ? "indeterminate" : "determinate"}
      data-active={isActive ? "true" : undefined}
      style={style}
    >
      {labelHidden ? null : (
        <label className={styles.label} htmlFor={id}>
          {label}
        </label>
      )}
      <span className={styles.track}>
        {/* The native element carries the role, the name and the value; it lies over the
            drawn bar, unseen. */}
        <progress
          className={styles.native}
          id={id}
          max={1}
          value={fraction}
          aria-label={labelHidden ? label : undefined}
          aria-busy={isActive ? true : undefined}
        />
        <span className={styles.fill} aria-hidden="true" />
      </span>
    </div>
  );
}
