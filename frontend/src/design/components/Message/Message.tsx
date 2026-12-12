import type { ReactNode, Ref } from "react";

import styles from "./Message.module.css";

export type MessageProps = {
  /** What kind of notice this is. Each tone has its own icon shape and its own word. */
  tone: "info" | "warning" | "error";
  /** The short statement of what happened. */
  title: string;
  /** The explanation, in plain language. */
  children: ReactNode;
  /** One control that recovers in place, such as a Retry button. */
  action?: ReactNode | undefined;
  /**
   * Whether assistive technology announces the notice when it appears: "polite" waits for
   * a pause (role status), "assertive" interrupts (role alert). Not announced by default:
   * the caller decides, since a notice inside a region that is already live would be
   * announced twice.
   */
  announce?: "polite" | "assertive" | undefined;
  id?: string | undefined;
  ref?: Ref<HTMLDivElement> | undefined;
};

/** The tone in words, read before the title: the icon itself is hidden from readers. */
const TONE_WORD = { info: "Information", warning: "Warning", error: "Error" } as const;

/** The role that makes a notice announced in each manner. */
const ANNOUNCE_ROLE = { polite: "status", assertive: "alert" } as const;

/** A circle for information, a triangle for a warning, an octagon for an error. */
const TONE_SHAPE = { info: "circle", warning: "triangle", error: "octagon" } as const;

function ToneIcon({ tone }: { tone: MessageProps["tone"] }) {
  return (
    <svg
      className={styles.icon}
      data-shape={TONE_SHAPE[tone]}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {tone === "info" && <path d="M12 3a9 9 0 1 0 0 18a9 9 0 0 0 0-18zM12 11v6M12 7.5v.01" />}
      {tone === "warning" && <path d="M12 3.5L22 20.5H2zM12 10v5M12 17.75v.01" />}
      {tone === "error" && <path d="M8.3 3h7.4L21 8.3v7.4L15.7 21H8.3L3 15.7V8.3zM9 9l6 6M15 9l-6 6" />}
    </svg>
  );
}

/**
 * An inline notice, shown where the thing it speaks of happened. It takes no focus; the
 * only stop inside it is the action the caller passes.
 */
export function Message({ tone, title, children, action, announce, id, ref }: MessageProps) {
  const role = announce === undefined ? undefined : ANNOUNCE_ROLE[announce];
  return (
    <div ref={ref} id={id} role={role} className={styles.message} data-tone={tone}>
      <ToneIcon tone={tone} />
      <div className={styles.content}>
        <p className={styles.title}>
          <span className="visually-hidden">{TONE_WORD[tone]}: </span>
          {title}
        </p>
        <div className={styles.text}>{children}</div>
        {action !== undefined && action !== null && action !== false && (
          <div className={styles.action} data-part="action">
            {action}
          </div>
        )}
      </div>
    </div>
  );
}
