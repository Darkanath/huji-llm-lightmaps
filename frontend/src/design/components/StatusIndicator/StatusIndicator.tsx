import styles from "./StatusIndicator.module.css";

export type StatusIndicatorProps = {
  /** What the indicator is about, as the caller received it. */
  name: string;
  /** Which of the two states holds. */
  ok: boolean;
  /** The words of the state when `ok` is true. */
  okText: string;
  /** The words of the state when `ok` is false. */
  notOkText: string;
};

/* The two marks, in one 16 by 16 box: a check and a dash. The shape tells the states
   apart without colour; the words beside it say which state it is. */
const CHECK = "M3 8.5l3.25 3.25L13 5";
const DASH = "M4 8h8";

/**
 * A pill that names a thing and states one of two conditions in words, with a mark whose
 * shape differs between them. It is text, not a control: no role and no place in the tab
 * order. Name and words are one text node, so assistive technology reads one phrase.
 */
export function StatusIndicator({ name, ok, okText, notOkText }: StatusIndicatorProps) {
  return (
    <span className={`${styles.indicator} ${ok ? styles.ok : styles.notOk}`} data-state={ok ? "ok" : "not-ok"}>
      <svg
        className={styles.mark}
        viewBox="0 0 16 16"
        fill="none"
        stroke="currentColor"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
        focusable="false"
        data-shape={ok ? "check" : "dash"}
      >
        <path d={ok ? CHECK : DASH} />
      </svg>
      <span className={styles.text}>{`${name} · ${ok ? okText : notOkText}`}</span>
    </span>
  );
}
