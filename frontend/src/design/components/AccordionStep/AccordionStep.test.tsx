import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { AccordionStep, type AccordionStepProps } from "./AccordionStep";

function renderStep(props: Partial<AccordionStepProps> = {}) {
  const onToggle = vi.fn();
  const result = render(
    <AccordionStep number={2} title="Grid" state="current" open={false} onToggle={onToggle} {...props}>
      <p>Body text</p>
    </AccordionStep>,
  );
  return { onToggle, ...result };
}

const header = (): HTMLElement => screen.getByRole("button", { name: /Grid/ });

describe("AccordionStep", () => {
  it("shows a summary given in two parts as one text, with the whole of it as its title", () => {
    renderStep({ summary: { start: "crypt-entr", end: "ance.png" } });
    const summary = header().querySelector("[title]");
    expect(summary?.getAttribute("title")).toBe("crypt-entrance.png");
    expect(summary?.textContent).toBe("crypt-entrance.png");
    // Two parts: the first gives way, the ending is kept.
    expect(Array.from(summary?.children ?? [], (part) => part.textContent)).toEqual(["crypt-entr", "ance.png"]);
    expect(header().textContent).toContain("crypt-entrance.png");
  });

  it("shows a summary given as one text in the part that gives way, with no ending", () => {
    renderStep({ summary: "12 × 8 · 140 px" });
    const summary = header().querySelector("[title]");
    expect(Array.from(summary?.children ?? [], (part) => part.textContent)).toEqual(["12 × 8 · 140 px"]);
  });

  it("renders the header as a native button inside a heading, with number, title and summary", () => {
    renderStep({ summary: "12 × 8 · 140 px" });
    const button = header();
    expect(button.tagName).toBe("BUTTON");
    expect(button.getAttribute("type")).toBe("button");
    expect(button.parentElement?.tagName).toBe("H3");
    expect(button.textContent).toContain("2");
    expect(button.textContent).toContain("Grid");
    expect(button.textContent).toContain("12 × 8 · 140 px");
  });

  it("uses the heading level it is given", () => {
    renderStep({ headingLevel: 2 });
    expect(screen.getByRole("heading", { level: 2 }).contains(header())).toBe(true);
  });

  it("when closed: aria-expanded is false and the body is not rendered", () => {
    renderStep({ open: false });
    expect(header().getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByText("Body text")).toBeNull();
    expect(screen.queryByRole("region")).toBeNull();
  });

  it("when open: aria-expanded is true and the body is a region labelled by the header", () => {
    renderStep({ open: true });
    const button = header();
    expect(button.getAttribute("aria-expanded")).toBe("true");
    const region = screen.getByRole("region", { name: "Grid" });
    expect(region.textContent).toBe("Body text");
    expect(button.getAttribute("aria-controls")).toBe(region.id);
  });

  it("aria-controls names an element that exists even while closed", () => {
    renderStep({ open: false });
    const controlled = header().getAttribute("aria-controls");
    expect(controlled).not.toBeNull();
    expect(document.getElementById(controlled as string)).not.toBeNull();
  });

  it("is toggled with the keyboard: Tab reaches it, Enter and Space call onToggle", async () => {
    const user = userEvent.setup();
    const { onToggle } = renderStep();
    await user.tab();
    expect(document.activeElement).toBe(header());
    await user.keyboard("{Enter}");
    expect(onToggle).toHaveBeenCalledTimes(1);
    await user.keyboard(" ");
    expect(onToggle).toHaveBeenCalledTimes(2);
  });

  it("opens and closes under a caller that holds the open state, keeping focus on the header", async () => {
    const user = userEvent.setup();
    function Caller() {
      const [open, setOpen] = useState(false);
      return (
        <AccordionStep number={3} title="Model" state="current" open={open} onToggle={() => setOpen(!open)}>
          <button type="button">Inside</button>
        </AccordionStep>
      );
    }
    render(<Caller />);
    const button = screen.getByRole("button", { name: /Model/ });
    await user.tab();
    await user.keyboard("{Enter}");
    expect(button.getAttribute("aria-expanded")).toBe("true");
    expect(document.activeElement).toBe(button);
    await user.tab();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Inside" }));
    await user.tab({ shift: true });
    await user.keyboard(" ");
    expect(button.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByRole("button", { name: "Inside" })).toBeNull();
  });

  it.each([
    ["done", "done"],
    ["current", "current"],
    ["not_reached", "not reached"],
    ["unavailable", "unavailable"],
  ] as const)("state %s is told in words and by a data-state on the number", (state, words) => {
    const { container } = renderStep({ state });
    expect(header().textContent).toContain(words);
    const marks = container.querySelectorAll("[data-state]");
    expect(marks.length).toBe(1);
    expect(marks[0]?.getAttribute("data-state")).toBe(state);
  });

  it("the four states give four different accessible texts", () => {
    const texts = (["done", "current", "not_reached", "unavailable"] as const).map((state) => {
      const { unmount } = renderStep({ state });
      const text = header().textContent;
      unmount();
      return text;
    });
    expect(new Set(texts).size).toBe(4);
  });

  describe("unavailable", () => {
    const props = { state: "unavailable", unavailableReason: "Load a map first." } as const;

    it("stays focusable, is aria-disabled and not disabled", async () => {
      const user = userEvent.setup();
      renderStep(props);
      await user.tab();
      const button = header();
      expect(document.activeElement).toBe(button);
      expect(button.getAttribute("aria-disabled")).toBe("true");
      expect(button.hasAttribute("disabled")).toBe(false);
    });

    it("ignores Enter, Space and a click", async () => {
      const user = userEvent.setup();
      const { onToggle } = renderStep(props);
      await user.tab();
      await user.keyboard("{Enter}");
      await user.keyboard(" ");
      await user.click(header());
      expect(onToggle).not.toHaveBeenCalled();
    });

    it("shows its reason as visible text tied to the header by aria-describedby", () => {
      renderStep(props);
      const reason = screen.getByText("Load a map first.");
      expect(header().getAttribute("aria-describedby")).toBe(reason.id);
      expect(header().contains(reason)).toBe(false);
    });

    it("does not open even when the caller says open", () => {
      renderStep({ ...props, open: true });
      expect(header().getAttribute("aria-expanded")).toBe("false");
      expect(screen.queryByText("Body text")).toBeNull();
    });
  });

  it("an available step is not aria-disabled, has no description and shows no reason", () => {
    renderStep({ state: "done", unavailableReason: "Load a map first." });
    expect(header().hasAttribute("aria-disabled")).toBe(false);
    expect(header().hasAttribute("aria-describedby")).toBe(false);
    expect(screen.queryByText("Load a map first.")).toBeNull();
  });

  it("passes a ref to the header button", () => {
    let node: HTMLButtonElement | null = null;
    renderStep({
      ref: (element) => {
        node = element;
      },
    });
    expect(node).toBe(header());
  });
});
