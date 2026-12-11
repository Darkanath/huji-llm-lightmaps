import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";

import { ConfirmDialog } from "./ConfirmDialog";

// jsdom has no HTMLDialogElement.showModal/close. This stands in for them: the `open`
// attribute, the `close` event, and Escape raising a cancelable `cancel` event that closes
// the dialog unless prevented. Real focus trapping and the browser's own focus return are
// checked in the end-to-end keyboard test (T113).
const proto = HTMLDialogElement.prototype;
const original = { showModal: proto.showModal, close: proto.close };
const showModal = vi.fn(function (this: HTMLDialogElement) {
  this.setAttribute("open", "");
  if (this.dataset["escape"] === undefined) {
    this.dataset["escape"] = "";
    this.addEventListener("keydown", (event) => {
      if (event.key !== "Escape" || !this.hasAttribute("open")) return;
      if (this.dispatchEvent(new Event("cancel", { cancelable: true }))) this.close();
    });
  }
});

beforeAll(() => {
  proto.showModal = showModal;
  proto.close = function (this: HTMLDialogElement) {
    if (!this.hasAttribute("open")) return;
    this.removeAttribute("open");
    this.dispatchEvent(new Event("close"));
  };
});

afterAll(() => {
  proto.showModal = original.showModal;
  proto.close = original.close;
});

function Harness({ onConfirm, onCancel }: { onConfirm?: () => void; onCancel?: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)}>
        Replace map
      </button>
      <ConfirmDialog
        open={open}
        title="Replace the map?"
        confirmLabel="Replace"
        cancelLabel="Keep the map"
        onConfirm={() => {
          onConfirm?.();
          setOpen(false);
        }}
        onCancel={() => {
          onCancel?.();
          setOpen(false);
        }}
      >
        The result has not been downloaded and will be lost.
      </ConfirmDialog>
    </>
  );
}

const dialog = (): HTMLDialogElement => {
  const found = document.querySelector("dialog");
  if (found === null) throw new Error("no dialog element");
  return found;
};

async function openByKeyboard(user: ReturnType<typeof userEvent.setup>) {
  await user.tab();
  await user.keyboard("{Enter}");
  return screen.getByRole("button", { name: "Replace map" });
}

describe("ConfirmDialog", () => {
  it("stays closed until open is true", () => {
    render(<Harness />);
    expect(dialog().hasAttribute("open")).toBe(false);
    expect(screen.queryByRole("dialog")).toBe(null);
  });

  it("opens as a modal, named by its title and described by its text", async () => {
    const user = userEvent.setup();
    showModal.mockClear();
    render(<Harness />);
    await openByKeyboard(user);

    expect(showModal).toHaveBeenCalledTimes(1);
    const shown = screen.getByRole("dialog", { name: "Replace the map?" });
    expect(shown.tagName).toBe("DIALOG");
    expect(shown.hasAttribute("open")).toBe(true);
    expect(screen.getByRole("heading", { name: "Replace the map?" })).not.toBe(null);
    const describedBy = shown.getAttribute("aria-describedby");
    expect(describedBy).not.toBe(null);
    expect(document.getElementById(describedBy ?? "")?.textContent).toBe(
      "The result has not been downloaded and will be lost.",
    );
  });

  it("puts the first focus on the cancel button", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    await openByKeyboard(user);
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Keep the map" }));
  });

  it("keeps Tab and Shift+Tab between the two answers", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    await openByKeyboard(user);
    const cancel = screen.getByRole("button", { name: "Keep the map" });
    const confirm = screen.getByRole("button", { name: "Replace" });
    await user.tab();
    expect(document.activeElement).toBe(confirm);
    await user.tab();
    expect(document.activeElement).toBe(cancel);
    await user.tab({ shift: true });
    expect(document.activeElement).toBe(confirm);
  });

  it("is dismissed by Enter on the cancel button, and focus returns to the opener", async () => {
    const user = userEvent.setup();
    const onConfirm = vi.fn();
    const onCancel = vi.fn();
    render(<Harness onConfirm={onConfirm} onCancel={onCancel} />);
    const opener = await openByKeyboard(user);

    await user.keyboard("{Enter}");
    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onConfirm).not.toHaveBeenCalled();
    expect(dialog().hasAttribute("open")).toBe(false);
    expect(document.activeElement).toBe(opener);
  });

  it("is answered by Tab then Enter on the confirm button, and focus returns", async () => {
    const user = userEvent.setup();
    const onConfirm = vi.fn();
    const onCancel = vi.fn();
    render(<Harness onConfirm={onConfirm} onCancel={onCancel} />);
    const opener = await openByKeyboard(user);

    await user.tab();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Replace" }));
    await user.keyboard("{Enter}");
    expect(onConfirm).toHaveBeenCalledTimes(1);
    expect(onCancel).not.toHaveBeenCalled();
    expect(dialog().hasAttribute("open")).toBe(false);
    expect(document.activeElement).toBe(opener);
  });

  it("is answered by Space as well", async () => {
    const user = userEvent.setup();
    const onConfirm = vi.fn();
    render(<Harness onConfirm={onConfirm} />);
    await openByKeyboard(user);
    await user.tab();
    await user.keyboard(" ");
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it("Escape cancels, once, and focus returns to the opener", async () => {
    const user = userEvent.setup();
    const onConfirm = vi.fn();
    const onCancel = vi.fn();
    render(<Harness onConfirm={onConfirm} onCancel={onCancel} />);
    const opener = await openByKeyboard(user);

    await user.keyboard("{Escape}");
    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onConfirm).not.toHaveBeenCalled();
    expect(dialog().hasAttribute("open")).toBe(false);
    expect(document.activeElement).toBe(opener);
  });

  it("returned to a text field, puts the caret after its text, so that typing goes on from there", () => {
    const field = document.createElement("input");
    field.type = "text";
    field.value = "20";
    document.body.append(field);
    field.focus();
    const props = { title: "Change the grid?", confirmLabel: "Change", cancelLabel: "Keep", onConfirm: () => {}, onCancel: () => {} };
    const { rerender } = render(<ConfirmDialog {...props} open>Text</ConfirmDialog>);
    // As a browser leaves a field whose text was replaced while the question was open.
    field.value = "2";
    field.setSelectionRange(0, 0);
    rerender(<ConfirmDialog {...props} open={false}>Text</ConfirmDialog>);
    expect(document.activeElement).toBe(field);
    expect([field.selectionStart, field.selectionEnd]).toEqual([1, 1]);
    field.remove();
  });

  it("returned to a control that holds no text, leaves it as it is", () => {
    const box = document.createElement("input");
    box.type = "checkbox";
    document.body.append(box);
    box.focus();
    const props = { title: "Sure?", confirmLabel: "Yes", cancelLabel: "No", onConfirm: () => {}, onCancel: () => {} };
    const { rerender } = render(<ConfirmDialog {...props} open>Text</ConfirmDialog>);
    expect(() => rerender(<ConfirmDialog {...props} open={false}>Text</ConfirmDialog>)).not.toThrow();
    expect(document.activeElement).toBe(box);
    box.remove();
  });

  it("stays open after Escape while the caller keeps open true", async () => {
    const user = userEvent.setup();
    const onCancel = vi.fn();
    render(
      <ConfirmDialog
        open
        title="Start a new trace?"
        confirmLabel="Start"
        cancelLabel="Cancel"
        onConfirm={() => {}}
        onCancel={onCancel}
      >
        The geometry will be replaced.
      </ConfirmDialog>,
    );
    await user.keyboard("{Escape}");
    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(dialog().hasAttribute("open")).toBe(true);
  });

  it("reports a close it did not ask for as a cancel", () => {
    const onCancel = vi.fn();
    render(
      <ConfirmDialog
        open
        title="Change the grid?"
        confirmLabel="Change"
        cancelLabel="Cancel"
        onConfirm={() => {}}
        onCancel={onCancel}
      >
        The geometry will be cleared.
      </ConfirmDialog>,
    );
    dialog().close();
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it("can be opened again after it was closed", async () => {
    const user = userEvent.setup();
    const onCancel = vi.fn();
    render(<Harness onCancel={onCancel} />);
    await openByKeyboard(user);
    await user.keyboard("{Escape}");
    await user.keyboard("{Enter}");
    expect(dialog().hasAttribute("open")).toBe(true);
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Keep the map" }));
    await user.keyboard("{Enter}");
    expect(onCancel).toHaveBeenCalledTimes(2);
  });

  it("closes the dialog when it is removed while open", () => {
    const { unmount } = render(
      <ConfirmDialog
        open
        title="Replace the map?"
        confirmLabel="Replace"
        cancelLabel="Cancel"
        onConfirm={() => {}}
        onCancel={() => {}}
      >
        Text.
      </ConfirmDialog>,
    );
    const element = dialog();
    unmount();
    expect(element.hasAttribute("open")).toBe(false);
  });
});
