import { useId } from "react";
import type { ComponentPropsWithRef, MouseEvent } from "react";

import styles from "./Button.module.css";

export type ButtonProps = ComponentPropsWithRef<"button"> & {
  /** primary: the accent-filled action; secondary: the bordered default; outline: the
   *  heavy-edged counterpart of primary; pill: a small rounded suggestion. */
  variant?: "primary" | "secondary" | "outline" | "pill" | undefined;
  /** A square button that holds an icon alone; the caller gives `aria-label`. */
  iconOnly?: boolean | undefined;
  /** Work is under way: shows an activity mark beside the label and ignores activation. */
  busy?: boolean | undefined;
  /** A non-empty reason makes the button unavailable: it stays focusable, ignores
   *  activation, and shows the reason as text that describes it. */
  disabledReason?: string | undefined;
  /** Keeps the reason out of sight: it still describes the button for assistive
   *  technology. Use only where the surroundings already show in view why. */
  reasonHidden?: boolean | undefined;
};

export function Button({
  variant = "secondary",
  iconOnly = false,
  busy = false,
  disabledReason,
  reasonHidden = false,
  type = "button",
  className,
  onClick,
  children,
  "aria-describedby": describedBy,
  ...rest
}: ButtonProps) {
  const reasonId = useId();
  const hasReason = disabledReason !== undefined && disabledReason !== "";
  const inactive = busy || hasReason;

  const handleClick = (event: MouseEvent<HTMLButtonElement>) => {
    if (inactive) {
      // Also keeps a submit button from sending its form.
      event.preventDefault();
      event.stopPropagation();
      return;
    }
    onClick?.(event);
  };

  const classes = [
    styles.button,
    styles[variant],
    iconOnly ? styles.iconOnly : undefined,
    busy ? styles.busy : undefined,
    hasReason ? styles.unavailable : undefined,
    className,
  ]
    .filter(Boolean)
    .join(" ");

  const description = [describedBy, hasReason ? reasonId : undefined].filter(Boolean).join(" ");

  return (
    <>
      <button
        {...rest}
        type={type}
        className={classes}
        data-variant={variant}
        data-icon-only={iconOnly ? "true" : undefined}
        aria-busy={busy ? "true" : undefined}
        aria-disabled={inactive ? "true" : rest["aria-disabled"]}
        aria-describedby={description === "" ? undefined : description}
        onClick={handleClick}
      >
        {busy ? (
          <svg className={styles.activity} aria-hidden="true" viewBox="0 0 20 20" fill="none">
            <path d="M10 3a7 7 0 1 1-7 7" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
          </svg>
        ) : null}
        {busy && iconOnly ? null : children}
      </button>
      {hasReason ? (
        <span id={reasonId} className={reasonHidden ? "visually-hidden" : `unavailable-reason ${styles.reason}`}>
          {disabledReason}
        </span>
      ) : null}
    </>
  );
}
