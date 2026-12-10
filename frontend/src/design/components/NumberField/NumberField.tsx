import { useId } from "react";
import type { ChangeEvent, ReactElement, Ref } from "react";

import styles from "./NumberField.module.css";

export type NumberFieldProps = {
  /** Visible label; it is also the accessible name of the field. */
  label: string;
  /** The text in the field, exactly as typed. The caller parses it. */
  value: string;
  /** Called with the whole text after every change. No keystroke is refused here. */
  onChange: (text: string) => void;
  /** Why the value is refused. Shown under the field and tied to it; absent or empty
   *  means no error state, whatever the value (an empty field is not an error). */
  error?: string | undefined;
  /** Lasting help under the field, tied to it. */
  hint?: string | undefined;
  /** The field cannot be changed now. It stays focusable and readable. */
  disabled?: boolean | undefined;
  /** Why the field cannot be changed; shown under it only while `disabled`. */
  disabledReason?: string | undefined;
  ref?: Ref<HTMLInputElement> | undefined;
};

/**
 * A labelled field for a number, held as text.
 *
 * The input is `type="text"` with `inputMode="numeric"`, not `type="number"`: a number
 * input reports an empty string for any text it cannot read ("1x", "1e", "-"), so the
 * caller could not tell an invalid entry from an empty field, nor say why it is refused.
 * As text, the caller sees exactly what was typed and decides. `inputMode` still brings up
 * the digit keypad on a touch keyboard.
 *
 * Unavailable is `aria-disabled` with `readOnly`, not the `disabled` attribute: the field
 * stays in the tab order, its value and the reason can still be read, and it cannot change.
 */
export function NumberField({
  label,
  value,
  onChange,
  error,
  hint,
  disabled = false,
  disabledReason,
  ref,
}: NumberFieldProps): ReactElement {
  const id = useId();
  const hintId = `${id}-hint`;
  const reasonId = `${id}-reason`;
  const errorId = `${id}-error`;

  const hasHint = hint !== undefined && hint !== "";
  const hasReason = disabled && disabledReason !== undefined && disabledReason !== "";
  const hasError = error !== undefined && error !== "";

  const describedBy = [hasHint ? hintId : "", hasReason ? reasonId : "", hasError ? errorId : ""]
    .filter((part) => part !== "")
    .join(" ");

  const handleChange = (event: ChangeEvent<HTMLInputElement>): void => {
    if (disabled) return;
    onChange(event.target.value);
  };

  return (
    <div className={styles.field}>
      <label className={styles.label} htmlFor={id}>
        {label}
      </label>
      <input
        ref={ref}
        id={id}
        className={styles.input}
        type="text"
        inputMode="numeric"
        autoComplete="off"
        spellCheck={false}
        value={value}
        onChange={handleChange}
        readOnly={disabled}
        aria-disabled={disabled ? true : undefined}
        aria-invalid={hasError ? true : undefined}
        aria-describedby={describedBy === "" ? undefined : describedBy}
      />
      {hasHint ? (
        <p id={hintId} className={styles.hint}>
          {hint}
        </p>
      ) : null}
      {hasReason ? (
        <p id={reasonId} className="unavailable-reason">
          {disabledReason}
        </p>
      ) : null}
      {/* Always present, so that an error arriving while the user types is announced. */}
      <div className={styles.live} aria-live="polite">
        {hasError ? (
          <p id={errorId} className={styles.error}>
            <svg className={styles.errorIcon} viewBox="0 0 20 20" aria-hidden="true" focusable="false">
              <circle cx="10" cy="10" r="8" fill="none" stroke="currentColor" strokeWidth="2" />
              <path d="M10 5.5v5.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
              <circle cx="10" cy="14" r="1.25" fill="currentColor" />
            </svg>
            <span>{error}</span>
          </p>
        ) : null}
      </div>
    </div>
  );
}
