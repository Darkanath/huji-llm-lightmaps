import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { Message } from "./Message";

const tones = ["info", "warning", "error"] as const;

describe("Message", () => {
  it("shows the title and the text", () => {
    render(
      <Message tone="info" title="A smaller map fits">
        Crop the map to continue.
      </Message>,
    );
    expect(screen.getByText("A smaller map fits").tagName).toBe("P");
    expect(screen.getByText("Crop the map to continue.")).not.toBeNull();
  });

  it.each(tones)("carries the %s tone as an attribute", (tone) => {
    const { container } = render(
      <Message tone={tone} title="Title">
        Text
      </Message>,
    );
    expect(container.firstElementChild?.getAttribute("data-tone")).toBe(tone);
  });

  it("draws a different icon shape for each tone, hidden from assistive technology", () => {
    const shapes = tones.map((tone) => {
      const { container, unmount } = render(
        <Message tone={tone} title="Title">
          Text
        </Message>,
      );
      const icons = container.querySelectorAll("svg");
      expect(icons.length).toBe(1);
      const icon = icons[0] as SVGSVGElement;
      expect(icon.getAttribute("aria-hidden")).toBe("true");
      expect(icon.getAttribute("data-shape")).not.toBeNull();
      const drawn = `${icon.getAttribute("data-shape")}|${icon.innerHTML}`;
      unmount();
      return drawn;
    });
    expect(new Set(shapes).size).toBe(3);
    expect(new Set(shapes.map((shape) => shape.split("|")[0])).size).toBe(3);
  });

  it.each([
    ["info", "Information"],
    ["warning", "Warning"],
    ["error", "Error"],
  ] as const)("names the %s tone in words before the title", (tone, word) => {
    const { container } = render(
      <Message tone={tone} title="Title">
        Text
      </Message>,
    );
    expect(container.textContent?.startsWith(`${word}: Title`)).toBe(true);
  });

  it("is not announced unless the caller gives a role", () => {
    const { container } = render(
      <Message tone="error" title="Title">
        Text
      </Message>,
    );
    expect(container.firstElementChild?.hasAttribute("role")).toBe(false);
    expect(container.firstElementChild?.hasAttribute("aria-live")).toBe(false);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("is an alert when the caller asks for one", () => {
    render(
      <Message tone="error" title="The file is too large" role="alert">
        Choose a smaller file.
      </Message>,
    );
    const alert = screen.getByRole("alert");
    expect(alert.textContent).toContain("The file is too large");
    expect(alert.textContent).toContain("Choose a smaller file.");
  });

  it("is a status when the caller asks for one", () => {
    render(
      // The rule reads the prop of a component as the attribute of an element; the notice
      // has a title, text and a control, which the output element is not meant to hold.
      // oxlint-disable-next-line jsx-a11y/prefer-tag-over-role
      <Message tone="warning" title="The trace is incomplete" role="status">
        Some items are missing.
      </Message>,
    );
    expect(screen.getByRole("status").textContent).toContain("The trace is incomplete");
  });

  it("puts the id on its outer element", () => {
    const { container } = render(
      <Message tone="info" title="Title" id="crop-offer">
        Text
      </Message>,
    );
    expect(container.firstElementChild?.getAttribute("id")).toBe("crop-offer");
  });

  it("renders no action area without an action", () => {
    render(
      <Message tone="info" title="Title">
        Text
      </Message>,
    );
    expect(screen.queryByRole("button")).toBeNull();
    expect(document.querySelector("[data-part='action']")).toBeNull();
  });

  it("renders the action inside the message, reachable and operable by keyboard", async () => {
    const user = userEvent.setup();
    const retry = vi.fn();
    render(
      <Message
        tone="error"
        title="The settings could not be loaded"
        role="alert"
        action={
          <button type="button" onClick={retry}>
            Retry
          </button>
        }
      >
        Check the connection.
      </Message>,
    );
    const button = screen.getByRole("button", { name: "Retry" });
    expect(screen.getByRole("alert").contains(button)).toBe(true);
    await user.tab();
    expect(document.activeElement).toBe(button);
    await user.keyboard("{Enter}");
    expect(retry).toHaveBeenCalledTimes(1);
  });

  it("takes no focus itself", async () => {
    const user = userEvent.setup();
    const { container } = render(
      <Message tone="warning" title="Title">
        Text
      </Message>,
    );
    await user.tab();
    expect(container.contains(document.activeElement)).toBe(false);
  });
});
