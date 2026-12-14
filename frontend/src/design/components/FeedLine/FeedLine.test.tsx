import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { FeedLine } from "./FeedLine";

const KINDS = ["reasoning", "tool_call_succeeded", "tool_call_failed", "item_ignored", "change"] as const;

describe("FeedLine", () => {
  it("is a list item holding the label and then the text", () => {
    render(
      <ol>
        <FeedLine kind="reasoning" label="Thinking">
          Three rooms joined by two corridors.
        </FeedLine>
      </ol>,
    );
    const item = screen.getByRole("listitem");
    expect(item.tagName).toBe("LI");
    expect(item.parentElement?.tagName).toBe("OL");
    expect(item.textContent).toBe("ThinkingThree rooms joined by two corridors.");
    expect(item.firstElementChild?.textContent).toBe("Thinking");
  });

  it("states its kind on the item, for every kind", () => {
    render(
      <ol>
        {KINDS.map((kind) => (
          <FeedLine key={kind} kind={kind} label="12:00:01">
            {kind} text
          </FeedLine>
        ))}
      </ol>,
    );
    const items = screen.getAllByRole("listitem");
    expect(items.map((item) => item.getAttribute("data-kind"))).toEqual([...KINDS]);
  });

  it("shows a failed tool call with a mark and the word, not by colour alone", () => {
    render(
      <ol>
        <FeedLine kind="tool_call_failed" label="Tool" failedText="failed">
          read_region(whole map)
        </FeedLine>
      </ol>,
    );
    const item = screen.getByRole("listitem");
    expect(within(item).getByText("failed")).toBeTruthy();
    const mark = item.querySelector("svg");
    expect(mark).not.toBeNull();
    expect(mark?.getAttribute("aria-hidden")).toBe("true");
    expect(item.textContent).toContain("read_region(whole map)");
  });

  it("shows the mark on a failed tool call even when no word is passed", () => {
    render(
      <ol>
        <FeedLine kind="tool_call_failed" label="Tool">
          read_region(whole map)
        </FeedLine>
      </ol>,
    );
    expect(screen.getByRole("listitem").querySelector("svg")).not.toBeNull();
  });

  it("shows a change of the map with a mark of its own before the text", () => {
    render(
      <ol>
        <FeedLine kind="change" label="Changed" failedText="failed">
          Reviewer removed 2 items: not walls.
        </FeedLine>
      </ol>,
    );
    const item = screen.getByRole("listitem");
    const mark = item.querySelector("svg");
    expect(mark?.getAttribute("aria-hidden")).toBe("true");
    expect(mark?.getAttribute("data-mark")).toBe("change");
    // The mark is a picture only: the words of the line say what happened.
    expect(item.textContent).toBe("ChangedReviewer removed 2 items: not walls.");
    expect(within(item).queryByText("failed")).toBeNull();
  });

  it("draws the mark of a change and the mark of a failure differently", () => {
    render(
      <ol>
        <FeedLine kind="change" label="Changed">
          text
        </FeedLine>
        <FeedLine kind="tool_call_failed" label="Tool">
          text
        </FeedLine>
      </ol>,
    );
    const [change, failed] = screen.getAllByRole("listitem").map((item) => item.querySelector("path")?.getAttribute("d"));
    expect(change).toBeTruthy();
    expect(change).not.toBe(failed);
  });

  it("shows neither the mark nor the word on any other kind", () => {
    render(
      <ol>
        {KINDS.filter((kind) => kind !== "tool_call_failed" && kind !== "change").map((kind) => (
          <FeedLine key={kind} kind={kind} label="Tool" failedText="failed">
            some text
          </FeedLine>
        ))}
      </ol>,
    );
    for (const item of screen.getAllByRole("listitem")) {
      expect(item.querySelector("svg")).toBeNull();
      expect(item.textContent).toBe("Toolsome text");
    }
  });

  it("is not a live region and takes no focus", () => {
    render(
      <ol>
        <FeedLine kind="item_ignored" label="Ignored">
          a wall outside the grid
        </FeedLine>
      </ol>,
    );
    const item = screen.getByRole("listitem");
    expect(item.getAttribute("aria-live")).toBeNull();
    expect(item.getAttribute("tabindex")).toBeNull();
  });

  it("is memoised, so an unchanged line is not rendered again", () => {
    expect((FeedLine as unknown as { $$typeof: symbol }).$$typeof).toBe(Symbol.for("react.memo"));
  });
});
