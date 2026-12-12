import type { ReactNode } from "react";

import styles from "./Badge.module.css";

export type BadgeProps = {
  /** What the badge says about its subject. "accent" marks a remembered or notable thing. */
  tone: "neutral" | "success" | "info" | "warning" | "error" | "accent";
  /** The text. A badge always has text: the tone alone never carries the meaning. */
  children: ReactNode;
  /** Adds a small mark before the text. Its shape differs for each tone. */
  icon?: boolean | undefined;
};

type Tone = BadgeProps["tone"];

/** The name of each tone's mark, carried by the drawing as `data-shape`. */
const SHAPES: Record<Tone, string> = {
  neutral: "dot",
  success: "check",
  info: "letter",
  warning: "triangle",
  error: "cross",
  accent: "star",
};

/** Each mark is drawn in a box of twelve units, with the colour of the text. */
function shapeOf(tone: Tone): ReactNode {
  switch (tone) {
    case "neutral":
      return <circle cx="6" cy="6" r="3" fill="currentColor" stroke="none" />;
    case "success":
      return <polyline points="2 6.5 4.8 9.2 10 3.2" />;
    case "info":
      return (
        <>
          <circle cx="6" cy="6" r="4.75" />
          <path d="M6 5.6v2.9" />
          <circle cx="6" cy="3.6" r="0.4" fill="currentColor" />
        </>
      );
    case "warning":
      return (
        <>
          <polygon points="6 1.4 11.1 10.4 0.9 10.4" />
          <path d="M6 4.9v2.4" />
          <circle cx="6" cy="8.8" r="0.3" fill="currentColor" />
        </>
      );
    case "error":
      return <path d="M2.6 2.6l6.8 6.8M9.4 2.6l-6.8 6.8" />;
    case "accent":
      return (
        <polygon
          points="6 0.9 7.5 4.3 11.2 4.7 8.4 7.2 9.2 10.9 6 9 2.8 10.9 3.6 7.2 0.8 4.7 4.5 4.3"
          fill="currentColor"
          stroke="none"
        />
      );
  }
}

/**
 * A short label in a pill: an outcome, a source, a marker. Not interactive; its text is
 * read as part of whatever holds it.
 */
export function Badge({ tone, children, icon = false }: BadgeProps) {
  return (
    <span className={`${styles.badge} ${styles[tone]}`} data-tone={tone}>
      {icon ? (
        <svg
          className={styles.icon}
          viewBox="0 0 12 12"
          fill="none"
          stroke="currentColor"
          strokeWidth={1.5}
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
          focusable="false"
          data-shape={SHAPES[tone]}
        >
          {shapeOf(tone)}
        </svg>
      ) : null}
      <span className={styles.text}>{children}</span>
    </span>
  );
}
