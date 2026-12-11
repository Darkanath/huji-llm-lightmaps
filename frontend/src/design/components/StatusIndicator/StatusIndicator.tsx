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
  /**
   * Shows the mark and the name alone, where there is no room for the words: they stay in
   * the text, out of sight, so the phrase read out is the same.
   */
  compact?: boolean | undefined;
};

/* The two marks, in one 16 by 16 box: a check and a dash. The shape tells the states
   apart without colour; the words beside it say which state it is. */
const CHECK = "M3 8.5l3.25 3.25L13 5";
const DASH = "M4 8h8";

/**
 * A pill that names a thing and states one of two conditions in words, with a mark whose
 * shape differs between them. It is text, not a control: no role and no place in the tab
 * order. Name and words are one text node, so assistive technology reads one phrase;
 * compact, the words are a second node that is not seen, and the mark alone shows the state.
 */
export function StatusIndicator({ name, ok, okText, notOkText, compact = false }: StatusIndicatorProps) {
  const words = ok ? okText : notOkText;
  return (
    <span
      className={`${styles.indicator} ${ok ? styles.ok : styles.notOk}`}
      data-state={ok ? "ok" : "not-ok"}
      data-compact={compact ? "true" : undefined}
    >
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
      {compact ? (
        <>
          <span className={styles.text}>{name}</span>
          <span className="visually-hidden">{` · ${words}`}</span>
        </>
      ) : (
        <span className={styles.text}>{`${name} · ${words}`}</span>
      )}
    </span>
  );
}
