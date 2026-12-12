import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Progress } from "./Progress";

const bar = (name: string): HTMLProgressElement => screen.getByRole<HTMLProgressElement>("progressbar", { name });

describe("Progress", () => {
  it("is a native progress element named by its visible label", () => {
    render(<Progress label="Reading the file" value={0.4} />);
    const element = bar("Reading the file");
    expect(element.tagName).toBe("PROGRESS");
    expect(screen.getByText("Reading the file").tagName).toBe("LABEL");
    expect(element.getAttribute("aria-label")).toBeNull();
  });

  it("shows a fraction from 0 to 1 on the element and on the drawn bar", () => {
    const { container } = render(<Progress label="Work" value={0.4} />);
    const element = bar("Work");
    expect(element.getAttribute("max")).toBe("1");
    expect(element.getAttribute("value")).toBe("0.4");
    expect(element.position).toBeCloseTo(0.4);
    const root = container.firstElementChild as HTMLElement;
    expect(root.getAttribute("data-form")).toBe("determinate");
    expect(root.style.getPropertyValue("--progress-fraction")).toBe("0.4");
  });

  it("hides the label from sight and keeps the name", () => {
    render(<Progress label="Work" labelHidden value={0.5} />);
    expect(bar("Work").getAttribute("aria-label")).toBe("Work");
    expect(screen.queryByText("Work")).toBeNull();
  });

  it.each([
    [-0.5, "0"],
    [0, "0"],
    [1, "1"],
    [1.7, "1"],
    [Number.POSITIVE_INFINITY, "1"],
    [Number.NEGATIVE_INFINITY, "0"],
    [Number.NaN, "0"],
  ])("clamps %s to %s", (value, shown) => {
    const { container } = render(<Progress label="Work" value={value} />);
    expect(bar("Work").getAttribute("value")).toBe(shown);
    const root = container.firstElementChild as HTMLElement;
    expect(root.style.getPropertyValue("--progress-fraction")).toBe(shown);
  });

  it("is indeterminate without a value: no value on the element, another shape, and busy", () => {
    const { container } = render(<Progress label="Waiting" />);
    const element = bar("Waiting");
    expect(element.hasAttribute("value")).toBe(false);
    expect(element.position).toBe(-1);
    const root = container.firstElementChild as HTMLElement;
    expect(root.getAttribute("data-form")).toBe("indeterminate");
    expect(root.style.getPropertyValue("--progress-fraction")).toBe("");
    expect(root.hasAttribute("data-active")).toBe(true);
    expect(element.getAttribute("aria-busy")).toBe("true");
  });

  it("treats an explicit undefined value as indeterminate", () => {
    render(<Progress label="Waiting" value={undefined} />);
    expect(bar("Waiting").hasAttribute("value")).toBe(false);
  });

  it("states activity without motion: aria-busy on the element and a mark on the root", () => {
    const { container, rerender } = render(<Progress label="Work" value={0.3} active />);
    const root = container.firstElementChild as HTMLElement;
    expect(bar("Work").getAttribute("aria-busy")).toBe("true");
    expect(root.hasAttribute("data-active")).toBe(true);

    rerender(<Progress label="Work" value={0.3} />);
    expect(bar("Work").hasAttribute("aria-busy")).toBe(false);
    expect(root.hasAttribute("data-active")).toBe(false);
  });

  it("can be indeterminate and not active", () => {
    const { container } = render(<Progress label="Waiting" active={false} />);
    expect(bar("Waiting").hasAttribute("aria-busy")).toBe(false);
    expect((container.firstElementChild as HTMLElement).hasAttribute("data-active")).toBe(false);
  });

  it("keeps the drawn bar out of the accessibility tree and takes no focus", () => {
    const { container } = render(<Progress label="Work" value={0.3} active />);
    expect(screen.getAllByRole("progressbar").length).toBe(1);
    expect(container.querySelector("[aria-hidden='true']")).not.toBeNull();
    expect(container.querySelector("[tabindex]")).toBeNull();
  });

  it("gives two bars on one page their own names", () => {
    render(
      <>
        <Progress label="First" value={0.1} />
        <Progress label="Second" value={0.9} />
      </>,
    );
    expect(bar("First").getAttribute("value")).toBe("0.1");
    expect(bar("Second").getAttribute("value")).toBe("0.9");
  });
});
