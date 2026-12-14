import { memo, type ReactNode } from "react";

import styles from "./FeedLine.module.css";

export type FeedLineProps = {
  /**
   * What the line reports. A failed tool call carries a mark and a word as well. A change
   * says that items already on the map were changed, removed or opened: it carries a mark of
   * its own, and its words are the caller's.
   */
  kind: "reasoning" | "tool_call_succeeded" | "tool_call_failed" | "item_ignored" | "change";
  /** The faint left column: a time or a short tag. */
  label: string;
  /** The text of the line, set in the monospace face. Pass a string to keep the line cheap. */
  children: ReactNode;
  /** The word shown beside the failure mark. Used by a failed tool call only. */
  failedText?: string | undefined;
};

/**
 * One line of the feed, as a list item; the caller provides the list. It holds no state
 * and runs no effect, and it is memoised: a feed of thousands of lines renders only the
 * lines that are new. Lines off screen are skipped by the browser (content-visibility).
 */
export const FeedLine = memo(function FeedLine({ kind, label, children, failedText }: FeedLineProps) {
  return (
    <li className={styles.line} data-kind={kind}>
      <span className={styles.label}>{label}</span>
      <span className={styles.text}>
        {kind === "tool_call_failed" ? (
          <span className={styles.failed}>
            <svg className={styles.mark} viewBox="0 0 16 16" aria-hidden="true" focusable="false">
              <path
                d="M8 1.5 14.5 8 8 14.5 1.5 8Z M5.75 5.75l4.5 4.5 M10.25 5.75l-4.5 4.5"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.5"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
            {failedText}
          </span>
        ) : null}
        {kind === "change" ? (
          <span className={styles.change}>
            {/* Two arrows, one each way: something on the map was exchanged for something else. */}
            <svg
              className={styles.mark}
              data-mark="change"
              viewBox="0 0 16 16"
              aria-hidden="true"
              focusable="false"
            >
              <path
                d="M2 5.5h10.5 M9.5 2.5l3 3-3 3 M14 10.5H3.5 M6.5 7.5l-3 3 3 3"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.5"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </span>
        ) : null}
        {children}
      </span>
    </li>
  );
});
