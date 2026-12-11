import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createRef } from "react";
import { describe, expect, it, vi } from "vitest";

import { Button } from "./Button";

const variants = ["primary", "secondary", "outline", "pill"] as const;

describe("Button", () => {
  it("is a native button of type button, named by its text", () => {
    render(<Button>Start trace</Button>);
    const button = screen.getByRole("button", { name: "Start trace" });
    expect(button.tagName).toBe("BUTTON");
    expect(button.getAttribute("type")).toBe("button");
    expect(button.getAttribute("aria-disabled")).toBeNull();
    expect(button.getAttribute("aria-busy")).toBeNull();
  });

  it("keeps a type the caller gives", () => {
    render(<Button type="submit">Send</Button>);
    expect(screen.getByRole("button", { name: "Send" }).getAttribute("type")).toBe("submit");
  });

  it("is secondary unless told otherwise", () => {
    render(<Button>Choose a file</Button>);
    expect(screen.getByRole("button", { name: "Choose a file" }).getAttribute("data-variant")).toBe("secondary");
  });

  it.each(variants)("the %s variant is activated with Enter and with Space", async (variant) => {
    const user = userEvent.setup();
    const onClick = vi.fn();
    render(
      <Button variant={variant} onClick={onClick}>
        Go
      </Button>,
    );
    const button = screen.getByRole("button", { name: "Go" });
    expect(button.getAttribute("data-variant")).toBe(variant);

    await user.tab();
    expect(document.activeElement).toBe(button);
    await user.keyboard("{Enter}");
    await user.keyboard(" ");
    expect(onClick).toHaveBeenCalledTimes(2);
  });

  it("the variants differ in class", () => {
    const classes = variants.map((variant) => {
      const { unmount } = render(<Button variant={variant}>Go</Button>);
      const name = screen.getByRole("button", { name: "Go" }).className;
      unmount();
      return name;
    });
    expect(new Set(classes).size).toBe(variants.length);
  });

  it("icon only: named by aria-label, with a hidden icon", async () => {
    const user = userEvent.setup();
    const onClick = vi.fn();
    render(
      <Button iconOnly aria-label="Zoom in" onClick={onClick}>
        <svg aria-hidden="true" viewBox="0 0 20 20">
          <path d="M10 4v12M4 10h12" stroke="currentColor" />
        </svg>
      </Button>,
    );
    const button = screen.getByRole("button", { name: "Zoom in" });
    expect(button.getAttribute("data-icon-only")).toBe("true");
    await user.tab();
    await user.keyboard("{Enter}");
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it("busy: says so, keeps its label and its place in the tab order, ignores activation", async () => {
    const user = userEvent.setup();
    const onClick = vi.fn();
    render(
      <Button variant="primary" busy onClick={onClick}>
        Start trace
      </Button>,
    );
    const button = screen.getByRole("button", { name: "Start trace" });
    expect(button.getAttribute("aria-busy")).toBe("true");
    expect(button.hasAttribute("disabled")).toBe(false);
    expect(button.querySelector("svg")?.getAttribute("aria-hidden")).toBe("true");

    await user.tab();
    expect(document.activeElement).toBe(button);
    await user.keyboard("{Enter}");
    await user.keyboard(" ");
    await user.click(button);
    expect(onClick).not.toHaveBeenCalled();
  });

  it("not busy: shows no activity mark", () => {
    render(<Button>Start trace</Button>);
    expect(screen.getByRole("button", { name: "Start trace" }).querySelector("svg")).toBeNull();
  });

  it("disabled with a reason: focusable, described by the visible reason, ignores activation", async () => {
    const user = userEvent.setup();
    const onClick = vi.fn();
    render(
      <Button variant="primary" disabledReason="Confirm the grid first." onClick={onClick}>
        Start trace
      </Button>,
    );
    const button = screen.getByRole("button", { name: "Start trace" });
    expect(button.getAttribute("aria-disabled")).toBe("true");
    expect(button.hasAttribute("disabled")).toBe(false);

    const reason = screen.getByText("Confirm the grid first.");
    expect(button.contains(reason)).toBe(false);
    expect(reason.id).not.toBe("");
    expect(button.getAttribute("aria-describedby")).toBe(reason.id);

    await user.tab();
    expect(document.activeElement).toBe(button);
    await user.keyboard("{Enter}");
    await user.keyboard(" ");
    await user.click(button);
    expect(onClick).not.toHaveBeenCalled();
  });

  it("disabled with a reason: keeps a description the caller gave", () => {
    render(
      <>
        <p id="hint">Uses the chosen model.</p>
        <Button aria-describedby="hint" disabledReason="No model chosen.">
          Start trace
        </Button>
      </>,
    );
    const button = screen.getByRole("button", { name: "Start trace" });
    const reason = screen.getByText("No model chosen.");
    expect(button.getAttribute("aria-describedby")).toBe(`hint ${reason.id}`);
  });

  it("disabled with a reason: does not submit a form", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn((event: { preventDefault: () => void }) => event.preventDefault());
    render(
      <form onSubmit={onSubmit}>
        <Button type="submit" disabledReason="Nothing to send.">
          Send
        </Button>
      </form>,
    );
    await user.tab();
    await user.keyboard("{Enter}");
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it.each([undefined, ""])("a reason of %j leaves the button available", async (reason) => {
    const user = userEvent.setup();
    const onClick = vi.fn();
    render(
      <Button disabledReason={reason} onClick={onClick}>
        Download
      </Button>,
    );
    const button = screen.getByRole("button", { name: "Download" });
    expect(button.getAttribute("aria-disabled")).toBeNull();
    expect(button.getAttribute("aria-describedby")).toBeNull();
    await user.tab();
    await user.keyboard("{Enter}");
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it("passes native attributes and the ref to the button", () => {
    const ref = createRef<HTMLButtonElement>();
    render(
      <Button ref={ref} className="wide" data-testid="x" aria-pressed="true">
        Grid
      </Button>,
    );
    const button = screen.getByRole("button", { name: "Grid" });
    expect(ref.current).toBe(button);
    expect(button.classList.contains("wide")).toBe(true);
    expect(button.getAttribute("aria-pressed")).toBe("true");
    ref.current?.focus();
    expect(document.activeElement).toBe(button);
  });

  it("the native disabled attribute still works", async () => {
    const user = userEvent.setup();
    const onClick = vi.fn();
    render(
      <Button disabled onClick={onClick}>
        Download
      </Button>,
    );
    const button = screen.getByRole("button", { name: "Download" });
    expect(button.hasAttribute("disabled")).toBe(true);
    await user.click(button);
    expect(onClick).not.toHaveBeenCalled();
  });

  it("disabled with a reason kept out of sight: the same, and the reason is not shown", async () => {
    const user = userEvent.setup();
    const onClick = vi.fn();
    render(
      <Button iconOnly aria-label="Closer" disabledReason="As close as it goes." reasonHidden onClick={onClick}>
        <svg aria-hidden="true" />
      </Button>,
    );
    const button = screen.getByRole("button", { name: "Closer" });
    expect(button.getAttribute("aria-disabled")).toBe("true");
    expect(button.hasAttribute("disabled")).toBe(false);

    const reason = screen.getByText("As close as it goes.");
    expect(button.getAttribute("aria-describedby")).toBe(reason.id);
    expect(reason.classList.contains("visually-hidden")).toBe(true);
    expect(reason.classList.contains("unavailable-reason")).toBe(false);

    await user.tab();
    expect(document.activeElement).toBe(button);
    await user.keyboard("{Enter}");
    await user.click(button);
    expect(onClick).not.toHaveBeenCalled();
  });

  it("a reason is shown unless it is asked out of sight, and none is made up", () => {
    const { rerender } = render(<Button disabledReason="Not yet.">Go</Button>);
    expect(screen.getByText("Not yet.").classList.contains("unavailable-reason")).toBe(true);
    expect(screen.getByText("Not yet.").classList.contains("visually-hidden")).toBe(false);
    rerender(<Button reasonHidden>Go</Button>);
    const button = screen.getByRole("button", { name: "Go" });
    expect(button.hasAttribute("aria-disabled")).toBe(false);
    expect(button.hasAttribute("aria-describedby")).toBe(false);
    expect(document.querySelector(".visually-hidden")).toBeNull();
  });
});
