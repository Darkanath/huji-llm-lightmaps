import { type KeyboardEvent, type ReactNode, useId, useRef } from "react";

import styles from "./RadioGroup.module.css";

export type RadioGroupProps = {
  /** The one name every radio of the list shares. */
  name: string;
  /** Accessible name of the whole list. */
  label: string;
  groups: {
    id: string;
    legend: string;
    /** When given, the group stays listed, none of it can be selected, and the legend says why. */
    disabledReason?: string | undefined;
    options: {
      value: string;
      label: string;
      /** Between the label and the description: a badge, for example. Read before them. */
      mark?: ReactNode;
      /** A few words at the right of the row; nothing takes their place when absent. */
      description?: string | undefined;
      /** After the description, at the far right: a badge, for example. */
      trailing?: ReactNode;
    }[];
  }[];
  value: string | null;
  onChange: (value: string) => void;
  /** The whole list cannot be changed. The selection stays reachable and readable. */
  locked?: boolean | undefined;
  lockedReason?: string | undefined;
  /**
   * The element that states why the list is locked, when the reason is shown elsewhere:
   * the list is described by it and adds no line of its own, so locking it moves nothing.
   */
  lockedReasonId?: string | undefined;
};

const STEP_BY_KEY: Record<string, 1 | -1> = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 };

/**
 * One single-choice list split into groups. Native radios that share one name, each group
 * in a fieldset with its legend. Tab enters and leaves the list once; the arrow keys move
 * and select across the groups, skipping what cannot be selected, and wrap at the ends.
 */
export function RadioGroup({
  name,
  label,
  groups,
  value,
  onChange,
  locked = false,
  lockedReason,
  lockedReasonId: reasonElsewhereId,
}: RadioGroupProps) {
  const id = useId();
  const listRef = useRef<HTMLDivElement>(null);
  const ownReasonId = locked && lockedReason && reasonElsewhereId === undefined ? `${id}-locked` : undefined;
  const lockedReasonId = locked ? (reasonElsewhereId ?? ownReasonId) : undefined;

  const selectable = groups.flatMap((group) => (group.disabledReason === undefined ? group.options : []));
  // The one Tab stop: the selected option, or the first selectable one when none is.
  const tabStop = (selectable.find((option) => option.value === value) ?? selectable[0])?.value;

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    const step = STEP_BY_KEY[event.key];
    if (step === undefined) return;
    // The browser's own arrow handling would select even in a locked list.
    event.preventDefault();
    const inputs = [...(listRef.current?.querySelectorAll<HTMLInputElement>("input:enabled") ?? [])];
    const next = inputs[(inputs.indexOf(event.currentTarget) + step + inputs.length) % inputs.length];
    if (next === undefined || next === event.currentTarget) return;
    next.focus();
    if (!locked) onChange(next.value);
  }

  return (
    <div
      ref={listRef}
      role="radiogroup"
      aria-label={label}
      aria-disabled={locked ? true : undefined}
      aria-describedby={lockedReasonId}
      data-locked={locked ? "true" : undefined}
      className={styles.list}
    >
      {ownReasonId === undefined ? null : (
        <p id={ownReasonId} className={`unavailable-reason ${styles.lockedReason}`}>
          <svg className={styles.lockIcon} viewBox="0 0 20 20" aria-hidden="true">
            <path
              d="M6 9V6.5a4 4 0 0 1 8 0V9m-9 0h10v8H5z"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.5"
              strokeLinejoin="round"
            />
          </svg>
          {lockedReason}
        </p>
      )}
      {groups.map((group) => {
        const groupDisabled = group.disabledReason !== undefined;
        const reasonId = groupDisabled ? `${id}-${group.id}-reason` : undefined;
        return (
          <fieldset key={group.id} className={styles.group} disabled={groupDisabled}>
            <legend className={styles.legend}>
              {group.legend}
              {groupDisabled ? (
                <>
                  <span aria-hidden="true">{" · "}</span>
                  <span id={reasonId}>{group.disabledReason}</span>
                </>
              ) : null}
            </legend>
            {group.options.map((option, index) => {
              const optionId = `${id}-${group.id}-${index}`;
              const descriptionId = option.description === undefined ? undefined : `${optionId}-description`;
              const hasTrailing = option.trailing !== undefined && option.trailing !== null && option.trailing !== false;
              const trailingId = hasTrailing ? `${optionId}-trailing` : undefined;
              const hasMark = option.mark !== undefined && option.mark !== null && option.mark !== false;
              const markId = hasMark ? `${optionId}-mark` : undefined;
              const describedBy = [markId, descriptionId, trailingId, reasonId, lockedReasonId]
                .filter(Boolean)
                .join(" ");
              return (
                <label key={option.value} className={styles.row}>
                  <input
                    className={styles.input}
                    type="radio"
                    name={name}
                    value={option.value}
                    checked={option.value === value}
                    tabIndex={option.value === tabStop ? 0 : -1}
                    aria-labelledby={`${optionId}-label`}
                    aria-describedby={describedBy === "" ? undefined : describedBy}
                    aria-disabled={locked ? true : undefined}
                    onKeyDown={onKeyDown}
                    onClick={locked ? (event) => event.preventDefault() : undefined}
                    onChange={() => {
                      if (!locked) onChange(option.value);
                    }}
                  />
                  <span id={`${optionId}-label`} className={styles.label}>
                    {option.label}
                  </span>
                  {markId === undefined ? null : (
                    <span id={markId} className={styles.trailing} data-slot="mark">
                      {option.mark}
                    </span>
                  )}
                  {descriptionId === undefined ? null : (
                    <span id={descriptionId} className={styles.description} data-slot="description">
                      {option.description}
                    </span>
                  )}
                  {trailingId === undefined ? null : (
                    <span id={trailingId} className={styles.trailing} data-slot="trailing">
                      {option.trailing}
                    </span>
                  )}
                </label>
              );
            })}
          </fieldset>
        );
      })}
    </div>
  );
}
