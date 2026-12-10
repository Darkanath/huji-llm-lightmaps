import { useEffect, useId, useRef } from "react";
import type { ReactNode, SyntheticEvent } from "react";

import { Button } from "../Button/Button";
import styles from "./ConfirmDialog.module.css";

export type ConfirmDialogProps = {
  /** Shown as a modal while true. The caller owns this: both answers only ask. */
  open: boolean;
  /** The question; it names the dialog. */
  title: string;
  /** What will be lost; it describes the dialog. */
  children: ReactNode;
  confirmLabel: string;
  cancelLabel: string;
  onConfirm: () => void;
  /** Also called for Escape and for any close the caller did not ask for. */
  onCancel: () => void;
};

/**
 * A question with two answers, on the native `dialog` opened with `showModal()`: the
 * browser keeps focus inside it and makes the rest of the page inert. Focus starts on the
 * cancel button, the answer that loses nothing, and goes back to the control that had it
 * before the dialog opened.
 */
export function ConfirmDialog({
  open,
  title,
  children,
  confirmLabel,
  cancelLabel,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const actionsRef = useRef<HTMLDivElement>(null);
  /** True from the moment this component closes the dialog itself until it reopens. */
  const closedHere = useRef(false);
  const titleId = useId();
  const textId = useId();

  useEffect(() => {
    const dialog = dialogRef.current;
    if (dialog === null || !open) return;

    const opener = document.activeElement;
    closedHere.current = false;
    if (!dialog.open) dialog.showModal();
    // The cancel button is the first button of the actions.
    actionsRef.current?.querySelector("button")?.focus();

    return () => {
      closedHere.current = true;
      if (dialog.open) dialog.close();
      // The browser returns focus when a modal dialog closes. This covers what is left:
      // focus still inside the closed dialog, or dropped on the page.
      const active = document.activeElement;
      const lost = active === null || active === document.body || dialog.contains(active);
      if (lost && opener instanceof HTMLElement && opener.isConnected) opener.focus();
    };
  }, [open]);

  // Escape. The dialog stays open until the caller sets `open` to false.
  function handleCancel(event: SyntheticEvent<HTMLDialogElement>) {
    if (event.target !== event.currentTarget) return;
    event.preventDefault();
    onCancel();
  }

  // A close this component did not make (the browser may close on a repeated Escape).
  function handleClose(event: SyntheticEvent<HTMLDialogElement>) {
    if (event.target !== event.currentTarget) return;
    if (closedHere.current || event.currentTarget.open) return;
    onCancel();
  }

  return (
    <dialog
      ref={dialogRef}
      className={styles.dialog}
      aria-labelledby={titleId}
      aria-describedby={textId}
      onCancel={handleCancel}
      onClose={handleClose}
    >
      <div className={styles.content}>
        <h2 id={titleId} className={styles.title}>
          {title}
        </h2>
        <div id={textId} className={styles.text}>
          {children}
        </div>
        <div ref={actionsRef} className={styles.actions}>
          <Button type="button" variant="outline" onClick={onCancel}>
            {cancelLabel}
          </Button>
          <Button type="button" variant="primary" onClick={onConfirm}>
            {confirmLabel}
          </Button>
        </div>
      </div>
    </dialog>
  );
}
