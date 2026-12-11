import { render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { StatusIndicator } from "./StatusIndicator";

const words = { okText: "key set", notOkText: "no key" };

function pill(container: HTMLElement): HTMLElement {
  const element = container.firstElementChild;
  if (!(element instanceof HTMLElement)) throw new Error("the indicator rendered nothing");
  return element;
}

function mark(container: HTMLElement): SVGElement {
  const svg = container.querySelector("svg");
  if (svg === null) throw new Error("the indicator has no mark");
  return svg;
}

describe("StatusIndicator", () => {
  it("states the name and the words of the present state as one phrase", () => {
    const { container } = render(<StatusIndicator name="Provider A" ok {...words} />);
    expect(pill(container).textContent).toBe("Provider A · key set");
    expect(pill(container).getAttribute("data-state")).toBe("ok");
  });

  it("states the name and the words of the missing state as one phrase", () => {
    const { container } = render(<StatusIndicator name="Provider B" ok={false} {...words} />);
    expect(pill(container).textContent).toBe("Provider B · no key");
    expect(pill(container).getAttribute("data-state")).toBe("not-ok");
  });

  it("keeps the phrase in a single text node, so it is read in one piece", () => {
    const { container } = render(<StatusIndicator name="Provider A" ok {...words} />);
    const texts: string[] = [];
    const walker = document.createTreeWalker(pill(container), NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) texts.push(walker.currentNode.textContent ?? "");
    expect(texts).toEqual(["Provider A · key set"]);
  });

  it("draws a mark whose shape differs between the two states", () => {
    const present = render(<StatusIndicator name="Provider A" ok {...words} />);
    const missing = render(<StatusIndicator name="Provider B" ok={false} {...words} />);
    const presentMark = mark(present.container);
    const missingMark = mark(missing.container);
    expect(presentMark.getAttribute("data-shape")).toBe("check");
    expect(missingMark.getAttribute("data-shape")).toBe("dash");
    expect(presentMark.querySelector("path")?.getAttribute("d")).not.toBe(
      missingMark.querySelector("path")?.getAttribute("d"),
    );
  });

  it("hides the mark from assistive technology: the words carry the state", () => {
    const { container } = render(<StatusIndicator name="Provider A" ok {...words} />);
    expect(mark(container).getAttribute("aria-hidden")).toBe("true");
    expect(mark(container).textContent).toBe("");
  });

  it("is not a control: no role, not focusable, skipped by the Tab key", async () => {
    const user = userEvent.setup();
    const { container } = render(
      <>
        <StatusIndicator name="Provider A" ok {...words} />
        <button type="button">After</button>
      </>,
    );
    const element = pill(container);
    expect(element.tagName).toBe("SPAN");
    expect(element.hasAttribute("role")).toBe(false);
    expect(element.hasAttribute("tabindex")).toBe(false);
    expect(element.tabIndex).toBe(-1);
    expect(container.querySelector("button, a, input, [tabindex]")).toBe(container.querySelector("button"));
    await user.tab();
    expect(document.activeElement?.textContent).toBe("After");
  });
});

describe("StatusIndicator, compact", () => {
  it("shows the name alone and keeps the words of the state out of sight, in the same phrase", () => {
    const { container } = render(<StatusIndicator name="Provider A" ok compact {...words} />);
    expect(pill(container).textContent).toBe("Provider A · key set");
    expect(pill(container).getAttribute("data-compact")).toBe("true");
    const hidden = pill(container).querySelector(".visually-hidden");
    expect(hidden?.textContent).toBe(" · key set");
    // What is seen is the name, whole, and nothing else.
    const seen = [...pill(container).querySelectorAll("span")].filter(
      (span) => !span.classList.contains("visually-hidden") && span.children.length === 0,
    );
    expect(seen.map((span) => span.textContent)).toEqual(["Provider A"]);
  });

  it("still tells the two states apart by the shape of the mark", () => {
    const ok = render(<StatusIndicator name="Provider A" ok compact {...words} />);
    expect(mark(ok.container).getAttribute("data-shape")).toBe("check");
    ok.unmount();
    const missing = render(<StatusIndicator name="Provider B" ok={false} compact {...words} />);
    expect(mark(missing.container).getAttribute("data-shape")).toBe("dash");
    expect(pill(missing.container).textContent).toBe("Provider B · no key");
  });

  it("is not compact unless asked", () => {
    const { container } = render(<StatusIndicator name="Provider A" ok {...words} />);
    expect(pill(container).hasAttribute("data-compact")).toBe(false);
    expect(pill(container).querySelector(".visually-hidden")).toBeNull();
  });
});
