import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { Badge, type BadgeProps } from "./Badge";

const TONES: BadgeProps["tone"][] = ["neutral", "success", "info", "warning", "error", "accent"];

const badge = (text: string): HTMLElement => {
  const found = screen.getByText(text).closest("[data-tone]");
  if (!(found instanceof HTMLElement)) throw new Error(`no badge holds "${text}"`);
  return found;
};

describe("Badge", () => {
  it("always shows its text, whatever the tone", () => {
    for (const tone of TONES) {
      const { unmount } = render(<Badge tone={tone}>Label of {tone}</Badge>);
      expect(badge(`Label of ${tone}`).textContent).toBe(`Label of ${tone}`);
      unmount();
    }
  });

  it("carries its tone as an attribute, one value per tone", () => {
    render(
      <>
        {TONES.map((tone) => (
          <Badge key={tone} tone={tone}>
            {`Text ${tone}`}
          </Badge>
        ))}
      </>,
    );
    const seen = TONES.map((tone) => badge(`Text ${tone}`).getAttribute("data-tone"));
    expect(seen).toEqual(TONES);
  });

  it("draws no mark unless asked", () => {
    const { container } = render(<Badge tone="success">Trace complete</Badge>);
    expect(container.querySelector("svg")).toBeNull();
  });

  it("draws a mark of a different shape for each tone, so the tone is never colour alone", () => {
    const shapes = new Set<string>();
    const drawings = new Set<string>();
    for (const tone of TONES) {
      const { container, unmount } = render(
        <Badge tone={tone} icon>
          Text
        </Badge>,
      );
      const mark = container.querySelector("svg");
      expect(mark).not.toBeNull();
      shapes.add(mark?.getAttribute("data-shape") ?? "");
      drawings.add(mark?.innerHTML ?? "");
      unmount();
    }
    expect(shapes.has("")).toBe(false);
    expect(shapes.size).toBe(TONES.length);
    expect(drawings.size).toBe(TONES.length);
  });

  it("hides the mark from assistive technology and adds nothing to the text", () => {
    const { container } = render(
      <Badge tone="error" icon>
        Trace failed
      </Badge>,
    );
    const mark = container.querySelector("svg");
    expect(mark?.getAttribute("aria-hidden")).toBe("true");
    expect(mark?.getAttribute("focusable")).toBe("false");
    expect(badge("Trace failed").textContent).toBe("Trace failed");
  });

  it("draws the mark in the colour of the text", () => {
    const { container } = render(
      <Badge tone="warning" icon>
        Estimated
      </Badge>,
    );
    const mark = container.querySelector("svg");
    const paints = [mark, ...(mark?.querySelectorAll("*") ?? [])].flatMap((node) =>
      ["fill", "stroke"].map((name) => node?.getAttribute(name)).filter((value) => value != null),
    );
    expect(paints.length).toBeGreaterThan(0);
    expect(paints.every((value) => value === "currentColor" || value === "none")).toBe(true);
  });

  it("is not interactive: no role, no tab stop, and the keyboard passes over it", async () => {
    const user = userEvent.setup();
    render(
      <>
        <button type="button">Before</button>
        <Badge tone="accent" icon>
          Last used
        </Badge>
        <button type="button">After</button>
      </>,
    );
    const element = badge("Last used");
    expect(element.tagName).toBe("SPAN");
    expect(element.getAttribute("role")).toBeNull();
    expect(element.getAttribute("tabindex")).toBeNull();

    await user.tab();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Before" }));
    await user.tab();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "After" }));
  });

  it("gives its text to the element that holds it", () => {
    render(
      <button type="button">
        Model <Badge tone="accent">Last used</Badge>
      </button>,
    );
    expect(screen.getByRole("button", { name: "Model Last used" })).not.toBeNull();
  });
});
