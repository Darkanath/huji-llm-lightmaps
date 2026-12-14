import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { Switch } from "./Switch";

function Held(props: { initial: boolean; onChange?: (checked: boolean) => void }) {
  const [checked, setChecked] = useState(props.initial);
  return (
    <Switch
      label="Grid"
      checked={checked}
      onChange={(next) => {
        setChecked(next);
        props.onChange?.(next);
      }}
    />
  );
}

describe("Switch", () => {
  it("is a native checkbox with the switch role, named by its visible label", () => {
    render(<Switch label="Grid" checked={false} onChange={() => {}} />);
    const control = screen.getByRole("switch", { name: "Grid" }) as HTMLInputElement;
    expect(control.tagName).toBe("INPUT");
    expect(control.getAttribute("type")).toBe("checkbox");
    expect(screen.getByText("Grid").closest("label")?.contains(control)).toBe(true);
  });

  it("shows the off and the on state from the checked prop", () => {
    const { rerender } = render(<Switch label="Grid" checked={false} onChange={() => {}} />);
    const control = screen.getByRole("switch", { name: "Grid" }) as HTMLInputElement;
    expect(control.checked).toBe(false);
    rerender(<Switch label="Grid" checked onChange={() => {}} />);
    expect(control.checked).toBe(true);
  });

  it("is reached with Tab and toggled with Space", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<Held initial={false} onChange={onChange} />);
    const control = screen.getByRole("switch", { name: "Grid" }) as HTMLInputElement;

    await user.tab();
    expect(document.activeElement).toBe(control);

    await user.keyboard(" ");
    expect(onChange.mock.calls).toEqual([[true]]);
    expect(control.checked).toBe(true);

    await user.keyboard(" ");
    expect(onChange.mock.calls).toEqual([[true], [false]]);
    expect(control.checked).toBe(false);
  });

  it("toggles when its label is clicked", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<Held initial onChange={onChange} />);
    await user.click(screen.getByText("Grid"));
    expect(onChange.mock.calls).toEqual([[false]]);
  });

  it("is controlled: it keeps its state when the caller does not change it", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<Switch label="Grid" checked={false} onChange={onChange} />);
    const control = screen.getByRole("switch", { name: "Grid" }) as HTMLInputElement;
    await user.tab();
    await user.keyboard(" ");
    expect(onChange.mock.calls).toEqual([[true]]);
    expect(control.checked).toBe(false);
  });

  it("when disabled stays focusable, ignores activation and keeps its state", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<Switch label="Geometry" checked onChange={onChange} disabled />);
    const control = screen.getByRole("switch", { name: "Geometry" }) as HTMLInputElement;
    expect(control.getAttribute("aria-disabled")).toBe("true");
    expect(control.disabled).toBe(false);

    await user.tab();
    expect(document.activeElement).toBe(control);
    await user.keyboard(" ");
    await user.click(screen.getByText("Geometry"));
    expect(onChange.mock.calls.length).toBe(0);
    expect(control.checked).toBe(true);
  });

  it("ties the reason it is disabled to the control as visible text", () => {
    render(
      <Switch
        label="Geometry"
        checked={false}
        onChange={() => {}}
        disabled
        disabledReason="Nothing traced yet"
      />,
    );
    const control = screen.getByRole("switch", { name: "Geometry" });
    const reason = screen.getByText("Nothing traced yet");
    expect(control.getAttribute("aria-describedby")).toBe(reason.id);
  });

  it("shows no reason and no description while enabled", () => {
    render(
      <Switch label="Geometry" checked={false} onChange={() => {}} disabledReason="Nothing traced yet" />,
    );
    const control = screen.getByRole("switch", { name: "Geometry" });
    expect(control.getAttribute("aria-disabled")).toBe(null);
    expect(control.getAttribute("aria-describedby")).toBe(null);
    expect(screen.queryByText("Nothing traced yet")).toBe(null);
  });

  it("hides the label from sight only when asked, and keeps the name", () => {
    render(<Switch label="Light theme" labelHidden checked={false} onChange={() => {}} />);
    const control = screen.getByRole("switch", { name: "Light theme" });
    expect(control.getAttribute("aria-label")).toBe("Light theme");
    expect(screen.queryByText("Light theme")).toBe(null);
  });

  it("shows a picture beside the track when given one: out of the name, and part of the pointer target", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    const { container } = render(
      <Switch
        label="Light theme"
        labelHidden
        icon={<svg data-testid="picture" />}
        checked={false}
        onChange={onChange}
      />,
    );
    const picture = screen.getByTestId("picture");
    expect(picture.closest("[aria-hidden=true]")).not.toBeNull();
    expect(picture.closest("label")).toBe(container.querySelector("label"));
    expect(screen.getByRole("switch", { name: "Light theme" })).not.toBeNull();
    await user.click(picture);
    expect(onChange).toHaveBeenCalledExactlyOnceWith(true);
  });

  it("holds no place for a picture when none is given", () => {
    const { container } = render(<Switch label="Light theme" checked={false} onChange={() => {}} />);
    expect(container.querySelector("[aria-hidden=true]:not(svg)")).toBeNull();
  });

  it("hands its input to a ref so a caller can move focus to it", () => {
    let node: HTMLInputElement | null = null;
    render(
      <Switch
        label="Grid"
        checked={false}
        onChange={() => {}}
        ref={(element) => {
          node = element;
        }}
      />,
    );
    expect(node).toBe(screen.getByRole("switch", { name: "Grid" }));
  });
});

describe("a description of the caller's own (orchestrated trace, T040)", () => {
  it("ties the switch to the text with the identifier given", () => {
    render(
      <>
        <Switch checked={false} onChange={() => {}} label="Cut it" describedBy="help" />
        <p id="help">What cutting does.</p>
      </>,
    );
    expect(screen.getByRole("switch").getAttribute("aria-describedby")).toBe("help");
  });

  it("keeps the caller's description beside the reason while disabled", () => {
    render(
      <>
        <Switch checked onChange={() => {}} label="Cut it" describedBy="help" disabled disabledReason="Not now." />
        <p id="help">What cutting does.</p>
      </>,
    );
    const described = (screen.getByRole("switch").getAttribute("aria-describedby") ?? "").split(" ");
    expect(described[0]).toBe("help");
    expect(described.map((id) => document.getElementById(id)?.textContent)).toEqual([
      "What cutting does.",
      "Not now.",
    ]);
  });

  it("has no description when none is given and it is available", () => {
    render(<Switch checked={false} onChange={() => {}} label="Cut it" />);
    expect(screen.getByRole("switch").hasAttribute("aria-describedby")).toBe(false);
  });
});
