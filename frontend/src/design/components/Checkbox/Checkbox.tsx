import { useId } from "react";
import type { ChangeEvent, ReactNode, Ref } from "react";

import styles from "./Checkbox.module.css";

export type CheckboxProps = {
  /** The value; the caller holds it. */
  checked: boolean;
  /** Called with the value the user asked for. Never called while `disabled`. */
  onChange: (checked: boolean) => void;
  /** The visible text; it is also the accessible name. */
  label: ReactNode;
  /** Further visible text beneath the label, tied to the checkbox with `aria-describedby`.
   *  When `disabled`, state the reason here. */
  description?: ReactNode | undefined;
  /** Unavailable: still reachable by keyboard and announced as disabled; activation is
   *  ignored and the value shown does not change. */
  disabled?: boolean | undefined;
  ref?: Ref<HTMLInputElement> | undefined;
};

/** A labelled checkbox on the native input. The whole row is the click target. */
export function Checkbox({ checked, onChange, label, description, disabled = false, ref }: CheckboxProps) {
  const descriptionId = useId();
  const hasDescription = description !== undefined && description !== null && description !== false;

  function handleChange(event: ChangeEvent<HTMLInputElement>) {
    // A controlled input: when the caller is not told, React puts the old value back.
    if (disabled) return;
    onChange(event.currentTarget.checked);
  }

  return (
    <div className={styles.root} data-disabled={disabled ? "true" : undefined}>
      <label className={styles.row}>
        <span className={styles.box}>
          <input
            ref={ref}
            type="checkbox"
            className={styles.input}
            checked={checked}
            onChange={handleChange}
            aria-disabled={disabled ? "true" : undefined}
            aria-describedby={hasDescription ? descriptionId : undefined}
          />
          <svg className={styles.mark} viewBox="0 0 16 16" aria-hidden="true" focusable="false">
            <path
              d="M3.5 8.5l3 3 6-7"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </span>
        <span className={styles.label}>{label}</span>
      </label>
      {hasDescription ? (
        <p id={descriptionId} className={styles.description}>
          {description}
        </p>
      ) : null}
    </div>
  );
}
