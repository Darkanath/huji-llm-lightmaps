import { useId, type ChangeEvent, type ReactNode, type Ref } from "react";

import styles from "./Switch.module.css";

export type SwitchProps = {
  /** Whether the switch is on. The caller holds the state. */
  checked: boolean;
  /** Called with the state the user asked for. Never called while disabled. */
  onChange: (checked: boolean) => void;
  /** The name of the switch: visible text beside it. */
  label: string;
  /** Hides the label from sight; it stays the accessible name. Use only where the
   *  surroundings already say in view what the switch does. */
  labelHidden?: boolean | undefined;
  /** A small picture beside the track that shows what the switch is for, as where the
   *  label is hidden. Decoration: it is kept out of the name, which stays the label. */
  icon?: ReactNode | undefined;
  /** Unavailable: still reachable by keyboard and announced, activation ignored. */
  disabled?: boolean | undefined;
  /** Why it is unavailable; shown beside the switch and tied to it, only while disabled. */
  disabledReason?: string | undefined;
  /** The identifier of a text of the caller's that describes the switch, such as a line
   *  of help beneath it. Read before the reason. */
  describedBy?: string | undefined;
  ref?: Ref<HTMLInputElement> | undefined;
};

/**
 * An on/off control: a native checkbox with the switch role, so Space toggles it and a
 * click on its label does too. On and off differ by the place of the thumb and by a mark
 * on the track, not by colour alone.
 */
export function Switch({
  checked,
  onChange,
  label,
  labelHidden = false,
  icon,
  disabled = false,
  disabledReason,
  describedBy,
  ref,
}: SwitchProps) {
  const reasonId = useId();
  const reason = disabled && disabledReason ? disabledReason : undefined;
  const described = [describedBy, reason ? reasonId : undefined].filter((id) => id !== undefined);

  // While disabled the change is dropped; `checked` is unchanged, so React puts the
  // input back in its state.
  const handleChange = (event: ChangeEvent<HTMLInputElement>) => {
    if (disabled) return;
    onChange(event.target.checked);
  };

  return (
    <span className={styles.root} data-disabled={disabled ? "true" : undefined}>
      <label className={styles.control}>
        <span className={styles.track}>
          <input
            ref={ref}
            className={styles.input}
            type="checkbox"
            role="switch"
            checked={checked}
            aria-checked={checked}
            onChange={handleChange}
            aria-label={labelHidden ? label : undefined}
            aria-disabled={disabled ? "true" : undefined}
            aria-describedby={described.length === 0 ? undefined : described.join(" ")}
          />
          <svg className={styles.mark} viewBox="0 0 12 12" aria-hidden="true" focusable="false">
            <path
              d="M2.5 6.2 5 8.7 9.5 3.6"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
          <span className={styles.thumb} />
        </span>
        {icon === undefined || icon === null ? null : (
          <span className={styles.icon} aria-hidden="true">
            {icon}
          </span>
        )}
        {labelHidden ? null : <span className={styles.label}>{label}</span>}
      </label>
      {reason ? (
        <span id={reasonId} className="unavailable-reason">
          {reason}
        </span>
      ) : null}
    </span>
  );
}
