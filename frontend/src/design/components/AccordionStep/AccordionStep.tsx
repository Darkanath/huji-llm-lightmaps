import { useId, type ReactNode, type Ref } from "react";

import styles from "./AccordionStep.module.css";

export type AccordionStepState = "done" | "current" | "not_reached" | "unavailable";

export type AccordionStepProps = {
  /** The step's number, shown in the badge. */
  number: number;
  title: string;
  /** One line shown at the right of the header: the step's current value. */
  /**
   * The step's current value in one line. Given in two parts, the start gives way where
   * there is no room and the ending stays in view; given as one text, its end is cut.
   */
  summary?: string | { readonly start: string; readonly end: string } | undefined;
  state: AccordionStepState;
  /** Why the step cannot be opened; shown beneath the header while it is unavailable. */
  unavailableReason?: string | undefined;
  /** Whether the body is shown. "One open at a time" is the caller's rule. */
  open: boolean;
  onToggle: () => void;
  /** The body; rendered only while the step is open. */
  children?: ReactNode;
  /** Level of the heading that wraps the header button. Default 3. */
  headingLevel?: 2 | 3 | 4 | 5 | 6 | undefined;
  /** The header button, for a caller that moves focus to the step. */
  ref?: Ref<HTMLButtonElement> | undefined;
};

/** The state in words, for assistive technology; the badge's shape says it to the eye. */
const STATE_WORDS: Record<AccordionStepState, string> = {
  done: "done",
  current: "current",
  not_reached: "not reached",
  unavailable: "unavailable",
};

export function AccordionStep({
  number,
  title,
  summary,
  state,
  unavailableReason,
  open,
  onToggle,
  children,
  headingLevel = 3,
  ref,
}: AccordionStepProps) {
  const id = useId();
  const titleId = `${id}-title`;
  const bodyId = `${id}-body`;
  const reasonId = `${id}-reason`;

  const unavailable = state === "unavailable";
  const expanded = open && !unavailable;
  const reason = unavailable && unavailableReason ? unavailableReason : undefined;
  const Heading = `h${headingLevel}` as const;

  return (
    <div className={styles.step} data-open={expanded ? "true" : undefined}>
      <Heading className={styles.heading}>
        <button
          ref={ref}
          type="button"
          className={styles.header}
          aria-expanded={expanded}
          aria-controls={bodyId}
          aria-disabled={unavailable ? "true" : undefined}
          aria-describedby={reason === undefined ? undefined : reasonId}
          onClick={unavailable ? undefined : onToggle}
        >
          <span className={styles.number} data-state={state}>
            {number}
          </span>
          <span id={titleId} className={styles.title}>
            {title}
          </span>
          <span className="visually-hidden"> ({STATE_WORDS[state]}) </span>
          {summary === undefined ? null : typeof summary === "string" ? (
            <span className={styles.summary} title={summary}>
              <span className={styles.summaryStart}>{summary}</span>
            </span>
          ) : (
            <span className={styles.summary} title={summary.start + summary.end}>
              <span className={styles.summaryStart}>{summary.start}</span>
              <span className={styles.summaryEnd}>{summary.end}</span>
            </span>
          )}
        </button>
      </Heading>
      {reason === undefined ? null : (
        <p id={reasonId} className={`unavailable-reason ${styles.reason}`}>
          {reason}
        </p>
      )}
      <section id={bodyId} aria-labelledby={titleId} className={styles.body} hidden={!expanded}>
        {expanded ? children : null}
      </section>
    </div>
  );
}
