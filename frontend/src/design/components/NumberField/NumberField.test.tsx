import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createRef, useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { NumberField } from "./NumberField";

const noop = (): void => {};

/** The ids listed in aria-describedby, resolved to the text of the elements they name. */
function descriptions(field: HTMLElement): string[] {
  const ids = (field.getAttribute("aria-describedby") ?? "").split(" ").filter((id) => id !== "");
  return ids.map((id) => document.getElementById(id)?.textContent ?? `missing:${id}`);
}

function Controlled({ onChange }: { onChange?: (text: string) => void }) {
  const [text, setText] = useState("");
  return (
    <NumberField
      label="Columns"
      value={text}
      onChange={(next) => {
        setText(next);
        onChange?.(next);
      }}
    />
  );
}

describe("NumberField", () => {
  it("is a text box named by its visible label and shows the value it is given", () => {
    render(<NumberField label="Columns (cells across)" value="12" onChange={noop} />);

    const field = screen.getByRole<HTMLInputElement>("textbox", { name: "Columns (cells across)" });
    expect(field.value).toBe("12");
    expect(screen.getByText("Columns (cells across)").tagName).toBe("LABEL");
  });

  it("is a text input with a numeric keypad, not a number input", () => {
    render(<NumberField label="Columns" value="" onChange={noop} />);

    const field = screen.getByRole("textbox", { name: "Columns" });
    expect(field.getAttribute("type")).toBe("text");
    expect(field.getAttribute("inputmode")).toBe("numeric");
  });

  it("hands every keystroke to the caller as text, and refuses none", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn<(text: string) => void>();
    render(<Controlled onChange={onChange} />);

    await user.tab();
    const field = screen.getByRole<HTMLInputElement>("textbox", { name: "Columns" });
    expect(document.activeElement).toBe(field);

    await user.keyboard("1x.5 -");
    expect(field.value).toBe("1x.5 -");
    expect(onChange.mock.calls.map(([text]) => text)).toEqual(["1", "1x", "1x.", "1x.5", "1x.5 ", "1x.5 -"]);

    await user.clear(field);
    expect(field.value).toBe("");
    expect(onChange).toHaveBeenLastCalledWith("");
  });

  it("shows no error state when the value is empty and no error is given", () => {
    render(<NumberField label="Columns" value="" onChange={noop} />);

    const field = screen.getByRole("textbox", { name: "Columns" });
    expect(field.hasAttribute("aria-invalid")).toBe(false);
    expect(field.hasAttribute("aria-describedby")).toBe(false);
    expect(field.hasAttribute("data-invalid")).toBe(false);
  });

  it("shows the error under the field and ties it to the field", () => {
    render(<NumberField label="Columns" value="0" error="Enter a whole number of at least 1." onChange={noop} />);

    const field = screen.getByRole("textbox", { name: "Columns" });
    expect(field.getAttribute("aria-invalid")).toBe("true");
    expect(descriptions(field)).toEqual(["Enter a whole number of at least 1."]);

    const message = screen.getByText("Enter a whole number of at least 1.");
    expect(field.compareDocumentPosition(message) & Node.DOCUMENT_POSITION_FOLLOWING).not.toBe(0);
    // Never by colour alone: the message carries a mark as well as its words.
    expect(message.closest("p")?.querySelector("svg[aria-hidden='true']")).not.toBeNull();
  });

  it("announces an error that appears while the user types", () => {
    const { rerender } = render(<NumberField label="Columns" value="1" onChange={noop} />);
    const region = document.querySelector("[aria-live='polite']");
    expect(region).not.toBeNull();
    expect(region?.textContent).toBe("");

    rerender(<NumberField label="Columns" value="1x" error="Not a whole number." onChange={noop} />);
    expect(document.querySelector("[aria-live='polite']")).toBe(region);
    expect(region?.textContent).toBe("Not a whole number.");
  });

  it("removes the error state when the error is taken away", () => {
    const { rerender } = render(<NumberField label="Columns" value="0" error="Too small." onChange={noop} />);
    rerender(<NumberField label="Columns" value="12" error={undefined} onChange={noop} />);

    const field = screen.getByRole("textbox", { name: "Columns" });
    expect(field.hasAttribute("aria-invalid")).toBe(false);
    expect(field.hasAttribute("aria-describedby")).toBe(false);
    expect(screen.queryByText("Too small.")).toBeNull();
  });

  it("treats an empty error text as no error", () => {
    render(<NumberField label="Columns" value="" error="" onChange={noop} />);

    expect(screen.getByRole("textbox", { name: "Columns" }).hasAttribute("aria-invalid")).toBe(false);
  });

  it("ties a hint to the field, and names it before the error", () => {
    const { rerender } = render(<NumberField label="Columns" value="" hint="From 1 to 200." onChange={noop} />);
    const field = screen.getByRole("textbox", { name: "Columns" });
    expect(descriptions(field)).toEqual(["From 1 to 200."]);
    expect(field.hasAttribute("aria-invalid")).toBe(false);

    rerender(<NumberField label="Columns" value="900" hint="From 1 to 200." error="Too many." onChange={noop} />);
    expect(descriptions(field)).toEqual(["From 1 to 200.", "Too many."]);
  });

  it("when unavailable, stays reachable by keyboard, says why, and changes nothing", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn<(text: string) => void>();
    render(
      <NumberField
        label="Columns"
        value="12"
        disabled
        disabledReason="Locked while a trace is running."
        onChange={onChange}
      />,
    );

    await user.tab();
    const field = screen.getByRole<HTMLInputElement>("textbox", { name: "Columns" });
    expect(document.activeElement).toBe(field);
    expect(field.getAttribute("aria-disabled")).toBe("true");
    expect(field.readOnly).toBe(true);
    expect(field.disabled).toBe(false);
    expect(descriptions(field)).toEqual(["Locked while a trace is running."]);

    await user.keyboard("3{Backspace}");
    expect(onChange).not.toHaveBeenCalled();
    expect(field.value).toBe("12");
  });

  it("when unavailable without a reason, has no description", () => {
    render(<NumberField label="Columns" value="12" disabled onChange={noop} />);

    const field = screen.getByRole("textbox", { name: "Columns" });
    expect(field.getAttribute("aria-disabled")).toBe("true");
    expect(field.hasAttribute("aria-describedby")).toBe(false);
  });

  it("does not show a reason while the field is available", () => {
    render(<NumberField label="Columns" value="12" disabledReason="Locked." onChange={noop} />);

    expect(screen.queryByText("Locked.")).toBeNull();
    expect(screen.getByRole("textbox", { name: "Columns" }).hasAttribute("aria-disabled")).toBe(false);
  });

  it("gives the caller the input through ref, so it can be focused", () => {
    const ref = createRef<HTMLInputElement>();
    render(<NumberField label="Columns" value="" onChange={noop} ref={ref} />);

    ref.current?.focus();
    expect(document.activeElement).toBe(screen.getByRole("textbox", { name: "Columns" }));
  });

  it("keeps two fields apart: each label and each message names its own field", () => {
    render(
      <>
        <NumberField label="First" value="" error="First is wrong." onChange={noop} />
        <NumberField label="Second" value="" error="Second is wrong." onChange={noop} />
      </>,
    );

    expect(descriptions(screen.getByRole("textbox", { name: "First" }))).toEqual(["First is wrong."]);
    expect(descriptions(screen.getByRole("textbox", { name: "Second" }))).toEqual(["Second is wrong."]);
  });
});
