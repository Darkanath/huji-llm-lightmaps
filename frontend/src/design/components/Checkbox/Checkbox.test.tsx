import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createRef, useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { Checkbox } from "./Checkbox";

const box = (name: string): HTMLInputElement => screen.getByRole<HTMLInputElement>("checkbox", { name });

describe("Checkbox", () => {
  it("is a native checkbox named by its visible label", () => {
    render(<Checkbox checked={false} onChange={() => {}} label="Show tool calls" />);
    const input = box("Show tool calls");
    expect(input.tagName).toBe("INPUT");
    expect(input.getAttribute("type")).toBe("checkbox");
    expect(screen.getByText("Show tool calls").closest("label")?.contains(input)).toBe(true);
  });

  it("shows the checked and the unchecked state it is given", () => {
    const { rerender } = render(<Checkbox checked={false} onChange={() => {}} label="Show tool calls" />);
    expect(box("Show tool calls").checked).toBe(false);
    rerender(<Checkbox checked onChange={() => {}} label="Show tool calls" />);
    expect(box("Show tool calls").checked).toBe(true);
  });

  it("draws a mark, hidden from assistive technology, so the state is not colour alone", () => {
    const { container } = render(<Checkbox checked onChange={() => {}} label="Show tool calls" />);
    const mark = container.querySelector("svg");
    expect(mark?.getAttribute("aria-hidden")).toBe("true");
    expect(box("Show tool calls").nextElementSibling).toBe(mark);
  });

  it("is reached with Tab and reports the new value on Space", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<Checkbox checked={false} onChange={onChange} label="Show tool calls" />);
    await user.tab();
    expect(document.activeElement).toBe(box("Show tool calls"));
    await user.keyboard(" ");
    expect(onChange.mock.calls).toEqual([[true]]);
  });

  it("is controlled: it keeps its value until the caller changes it", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<Checkbox checked onChange={onChange} label="Show tool calls" />);
    await user.tab();
    await user.keyboard(" ");
    expect(onChange.mock.calls).toEqual([[false]]);
    expect(box("Show tool calls").checked).toBe(true);
  });

  it("turns on and off by keyboard when the caller holds the value", async () => {
    const user = userEvent.setup();
    function Held() {
      const [checked, setChecked] = useState(false);
      return <Checkbox checked={checked} onChange={setChecked} label="Crop the image" />;
    }
    render(<Held />);
    await user.tab();
    await user.keyboard(" ");
    expect(box("Crop the image").checked).toBe(true);
    await user.keyboard(" ");
    expect(box("Crop the image").checked).toBe(false);
  });

  it("takes a click anywhere on its row", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<Checkbox checked={false} onChange={onChange} label="Show tool calls" />);
    await user.click(screen.getByText("Show tool calls"));
    expect(onChange.mock.calls).toEqual([[true]]);
  });

  it("ties the description to the checkbox without adding it to the name", () => {
    render(
      <Checkbox
        checked={false}
        onChange={() => {}}
        label="Crop the image"
        description="Removes 12 pixels from the right edge."
      />,
    );
    const input = box("Crop the image");
    const id = input.getAttribute("aria-describedby");
    expect(id).not.toBeNull();
    expect(document.getElementById(id ?? "")?.textContent).toBe("Removes 12 pixels from the right edge.");
  });

  it("has no description reference when no description is given", () => {
    render(<Checkbox checked={false} onChange={() => {}} label="Show tool calls" />);
    expect(box("Show tool calls").hasAttribute("aria-describedby")).toBe(false);
  });

  it("when disabled stays reachable, says so, and ignores activation", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <Checkbox
        checked={false}
        onChange={onChange}
        label="Show tool calls"
        description="Unavailable while a trace runs."
        disabled
      />,
    );
    const input = box("Show tool calls");
    expect(input.getAttribute("aria-disabled")).toBe("true");
    expect(input.disabled).toBe(false);
    await user.tab();
    expect(document.activeElement).toBe(input);
    await user.keyboard(" ");
    await user.click(screen.getByText("Show tool calls"));
    expect(onChange.mock.calls).toEqual([]);
    expect(input.checked).toBe(false);
    expect(document.getElementById(input.getAttribute("aria-describedby") ?? "")?.textContent).toBe(
      "Unavailable while a trace runs.",
    );
  });

  it("keeps a checked value visible when disabled", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<Checkbox checked onChange={onChange} label="Show tool calls" disabled />);
    await user.tab();
    await user.keyboard(" ");
    expect(box("Show tool calls").checked).toBe(true);
    expect(onChange.mock.calls).toEqual([]);
  });

  it("shows the reason it is unavailable, tied to the input, only while disabled", () => {
    const { rerender } = render(
      <Checkbox
        checked={false}
        onChange={() => {}}
        label="Show tool calls"
        description="Each call is listed."
        disabled
        disabledReason="Unavailable while a trace runs."
      />,
    );
    const ids = (box("Show tool calls").getAttribute("aria-describedby") ?? "").split(" ");
    expect(ids.map((id) => document.getElementById(id)?.textContent)).toEqual([
      "Each call is listed.",
      "Unavailable while a trace runs.",
    ]);
    rerender(
      <Checkbox checked={false} onChange={() => {}} label="Show tool calls" disabledReason="Unavailable while a trace runs." />,
    );
    expect(screen.queryByText("Unavailable while a trace runs.")).toBeNull();
    expect(box("Show tool calls").hasAttribute("aria-describedby")).toBe(false);
  });

  it("is not marked disabled when enabled", () => {
    render(<Checkbox checked={false} onChange={() => {}} label="Show tool calls" />);
    expect(box("Show tool calls").hasAttribute("aria-disabled")).toBe(false);
  });

  it("gives the caller the input through ref", () => {
    const ref = createRef<HTMLInputElement>();
    render(<Checkbox ref={ref} checked={false} onChange={() => {}} label="Show tool calls" />);
    expect(ref.current).toBe(box("Show tool calls"));
  });
});
