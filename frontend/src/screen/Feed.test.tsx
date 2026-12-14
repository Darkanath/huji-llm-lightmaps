import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { FeedEntry } from "../trace/machine";
import { Feed } from "./Feed";

// jsdom lays nothing out: sizes and scroll positions are what the test says they are.

const ENTRIES: FeedEntry[] = [
  { kind: "reasoning", seq: 2, text: "A hall with one corridor." },
  {
    kind: "tool_call",
    seq: 3,
    tool: "look_closer",
    requestSummary: "whole map",
    outcome: "succeeded",
    outcomeSummary: "image returned",
  },
  { kind: "reasoning", seq: 4, text: "The outer walls come first." },
  {
    kind: "tool_call",
    seq: 6,
    tool: "move_points",
    requestSummary: "2 points",
    outcome: "failed",
    outcomeSummary: "one point is outside the map",
  },
  { kind: "item_ignored", seq: 7, cause: "outside_grid" },
  { kind: "reasoning", seq: 9, text: "Done." },
];

const lines = (): HTMLElement[] => within(screen.getByRole("list")).queryAllByRole("listitem");
const kinds = (): (string | null)[] => lines().map((line) => line.getAttribute("data-kind"));

/** The box the feed scrolls in, with the sizes a browser would have given it. */
function scroller(sizes: { scrollHeight: number; clientHeight: number; scrollTop?: number }): HTMLElement {
  const box = screen.getByRole("region", { name: "Model thinking" });
  Object.defineProperty(box, "scrollHeight", { configurable: true, value: sizes.scrollHeight });
  Object.defineProperty(box, "clientHeight", { configurable: true, value: sizes.clientHeight });
  if (sizes.scrollTop !== undefined) box.scrollTop = sizes.scrollTop;
  return box;
}

function reasoning(count: number, from = 1): FeedEntry[] {
  return Array.from({ length: count }, (_, index) => ({
    kind: "reasoning",
    seq: from + index,
    text: `Line ${from + index}.`,
  }));
}

describe("Feed", () => {
  describe("the lines (FR-043)", () => {
    it("shows the entries in the order received", () => {
      render(<Feed entries={ENTRIES} showToolCalls />);
      expect(kinds()).toEqual([
        "reasoning",
        "tool_call_succeeded",
        "reasoning",
        "tool_call_failed",
        "item_ignored",
        "reasoning",
      ]);
      expect(lines()[0]?.textContent).toContain("A hall with one corridor.");
      expect(lines()[5]?.textContent).toContain("Done.");
    });

    it("tells reasoning from tool calls by a label, in words", () => {
      render(<Feed entries={ENTRIES} showToolCalls />);
      expect(lines()[0]?.textContent).toMatch(/^Thinking/);
      expect(lines()[1]?.textContent).toMatch(/^Tool/);
    });

    it("shows a tool call with what it was asked and its outcome", () => {
      render(<Feed entries={ENTRIES} showToolCalls />);
      expect(lines()[1]?.textContent).toContain("look_closer(whole map) → image returned");
    });

    it("tells a failed tool call from a successful one by a mark and the word, not colour alone", () => {
      render(<Feed entries={ENTRIES} showToolCalls />);
      const [, succeeded, , failed] = lines();
      expect(failed?.textContent).toContain("failed");
      expect(failed?.textContent).toContain("move_points(2 points) → one point is outside the map");
      expect(failed?.querySelector("svg")).not.toBeNull();
      expect(succeeded?.textContent).not.toContain("failed");
      expect(succeeded?.querySelector("svg")).toBeNull();
    });

    it("notes an item that was ignored, with why", () => {
      render(<Feed entries={ENTRIES} showToolCalls />);
      expect(lines()[4]?.textContent).toMatch(/^Ignored.*outside the grid/);
      render(<Feed entries={[{ kind: "item_ignored", seq: 1, cause: "invalid_event" }]} showToolCalls />);
      expect(screen.getAllByText(/could not be read/)).toHaveLength(1);
    });

    it("shows the text as received, markup and all", () => {
      render(<Feed entries={[{ kind: "reasoning", seq: 1, text: "<b>bold</b> & more" }]} showToolCalls />);
      expect(lines()[0]?.textContent).toContain("<b>bold</b> & more");
      expect(lines()[0]?.querySelector("b")).toBeNull();
    });
  });

  describe("a change of items on the map (orchestrated trace, FR-034)", () => {
    const CHANGES: FeedEntry[] = [
      { kind: "reasoning", seq: 1, text: "Looking again." },
      { kind: "change", seq: 2, what: "changed", by: "Reviewer, tile 2", reason: "On the line now.", count: 2 },
      {
        kind: "tool_call",
        seq: 3,
        tool: "look_closer",
        requestSummary: "a corner",
        outcome: "succeeded",
        outcomeSummary: "image returned",
      },
      { kind: "change", seq: 4, what: "removed", by: "Reviewer, tile 2", reason: "Not a wall.", count: 1 },
      { kind: "change", seq: 5, what: "opened", by: "Portals", reason: "A door.", count: 1 },
    ];

    it("is one line each, in its place, with who, what happened, how many and why", () => {
      render(<Feed entries={CHANGES} showToolCalls />);
      expect(kinds()).toEqual(["reasoning", "change", "tool_call_succeeded", "change", "change"]);
      expect(lines()[1]?.textContent).toBe("ChangedReviewer, tile 2 changed 2 items. On the line now.");
      expect(lines()[3]?.textContent).toBe("ChangedReviewer, tile 2 removed 1 item. Not a wall.");
      expect(lines()[4]?.textContent).toBe("ChangedPortals opened a wall for a portal. A door.");
    });

    it("is shown whether or not tool calls are shown", () => {
      const { rerender } = render(<Feed entries={CHANGES} showToolCalls={false} />);
      expect(kinds()).toEqual(["reasoning", "change", "change", "change"]);
      rerender(<Feed entries={CHANGES} showToolCalls />);
      expect(kinds()).toEqual(["reasoning", "change", "tool_call_succeeded", "change", "change"]);
    });

    it("carries a mark that is a picture only", () => {
      render(<Feed entries={CHANGES} showToolCalls />);
      const mark = lines()[1]?.querySelector("svg");
      expect(mark?.getAttribute("aria-hidden")).toBe("true");
    });

    it("draws every line of one event: an opened wall and the piece of it that was not drawn", () => {
      const error = vi.spyOn(console, "error").mockImplementation(() => undefined);
      const sameEvent: FeedEntry[] = [
        { kind: "change", seq: 7, what: "opened", by: "Portals", reason: "A door.", count: 1 },
        { kind: "item_ignored", seq: 7, cause: "outside_grid" },
        { kind: "item_ignored", seq: 7, cause: "outside_grid" },
        { kind: "reasoning", seq: 8, text: "Next." },
      ];
      const { rerender } = render(<Feed entries={sameEvent} showToolCalls />);
      expect(kinds()).toEqual(["change", "item_ignored", "item_ignored", "reasoning"]);
      const first = lines();

      // Lines keep their elements as the feed grows, and no two lines share a key.
      rerender(<Feed entries={[...sameEvent, { kind: "reasoning", seq: 9, text: "More." }]} showToolCalls />);
      expect(lines().slice(0, 4)).toEqual(first);
      expect(error).not.toHaveBeenCalled();
      error.mockRestore();
    });
  });

  describe("the tool-call checkbox (FR-038)", () => {
    it("hides tool calls and keeps everything else, in order", () => {
      render(<Feed entries={ENTRIES} showToolCalls={false} />);
      expect(kinds()).toEqual(["reasoning", "reasoning", "item_ignored", "reasoning"]);
    });

    it("shows the tool calls already received in their original positions when turned on", () => {
      const { rerender } = render(<Feed entries={ENTRIES} showToolCalls={false} />);
      rerender(<Feed entries={ENTRIES} showToolCalls />);
      expect(kinds()).toEqual([
        "reasoning",
        "tool_call_succeeded",
        "reasoning",
        "tool_call_failed",
        "item_ignored",
        "reasoning",
      ]);
      rerender(<Feed entries={ENTRIES} showToolCalls={false} />);
      expect(kinds()).toHaveLength(4);
    });
  });

  describe("the box", () => {
    it("has a heading that names it, and can be reached and scrolled by keyboard", () => {
      render(<Feed entries={ENTRIES} showToolCalls />);
      const box = screen.getByRole("region", { name: "Model thinking" });
      expect(screen.getByRole("heading", { name: "Model thinking" })).toBeTruthy();
      expect(box.tabIndex).toBe(0);
      expect(within(box).getByRole("list")).toBeTruthy();
    });

    it("is, as the one stop for the keyboard, a region with a name: the heading's", async () => {
      // What justifies the stop on something that is not a control: whoever lands on it by
      // Tab is told what it is (a region) and which (its name), not left on a nameless box.
      const user = userEvent.setup();
      const { container } = render(<Feed entries={ENTRIES} showToolCalls />);
      await user.tab();
      const stop = document.activeElement as HTMLElement;
      expect(stop).toBe(screen.getByRole("region", { name: "Model thinking" }));
      expect(stop.tagName).toBe("SECTION");
      const heading = screen.getByRole("heading", { name: "Model thinking" });
      expect(heading.id).not.toBe("");
      expect(stop.getAttribute("aria-labelledby")).toBe(heading.id);
      // And the only stop: no line of the feed is one.
      expect(container.querySelectorAll("[tabindex]")).toHaveLength(1);
      await user.tab();
      expect(document.activeElement).toBe(document.body);
    });

    it("announces nothing: feed lines are not read out as they arrive (FR-069)", () => {
      const { container } = render(<Feed entries={ENTRIES} showToolCalls />);
      expect(container.querySelector("[aria-live]:not([aria-live='off']), [role='log'], [role='status']")).toBeNull();
    });

    it("stays, with its heading, when there is no line to show", () => {
      render(<Feed entries={[]} showToolCalls />);
      expect(screen.getByRole("heading", { name: "Model thinking" })).toBeTruthy();
      expect(lines()).toHaveLength(0);
    });
  });

  describe("following new lines", () => {
    it("shows the newest line while the user is at the end", () => {
      const { rerender } = render(<Feed entries={reasoning(3)} showToolCalls />);
      const box = scroller({ scrollHeight: 300, clientHeight: 240, scrollTop: 60 });
      fireEvent.scroll(box);

      scroller({ scrollHeight: 400, clientHeight: 240 });
      rerender(<Feed entries={reasoning(4)} showToolCalls />);

      expect(box.scrollTop).toBe(400);
    });

    it("leaves the feed where it is while the user reads further up", () => {
      const { rerender } = render(<Feed entries={reasoning(30)} showToolCalls />);
      const box = scroller({ scrollHeight: 900, clientHeight: 240, scrollTop: 100 });
      fireEvent.scroll(box);

      scroller({ scrollHeight: 1000, clientHeight: 240 });
      rerender(<Feed entries={reasoning(31)} showToolCalls />);

      expect(box.scrollTop).toBe(100);
    });

    it("follows again once the user has scrolled back to the end", () => {
      const { rerender } = render(<Feed entries={reasoning(30)} showToolCalls />);
      const box = scroller({ scrollHeight: 900, clientHeight: 240, scrollTop: 100 });
      fireEvent.scroll(box);
      box.scrollTop = 660;
      fireEvent.scroll(box);

      scroller({ scrollHeight: 1000, clientHeight: 240 });
      rerender(<Feed entries={reasoning(31)} showToolCalls />);

      expect(box.scrollTop).toBe(1000);
    });

    it("starts at the end again when a new trace empties the feed", () => {
      const { rerender } = render(<Feed entries={reasoning(30)} showToolCalls />);
      const box = scroller({ scrollHeight: 900, clientHeight: 240, scrollTop: 100 });
      fireEvent.scroll(box);

      rerender(<Feed entries={[]} showToolCalls />);
      scroller({ scrollHeight: 500, clientHeight: 240 });
      rerender(<Feed entries={reasoning(20, 100)} showToolCalls />);

      expect(box.scrollTop).toBe(500);
    });
  });

  // A line that is not in view yet is sized by an estimate (FeedLine: content-visibility),
  // and takes its real height, which is greater when its text wraps, only once the feed
  // has scrolled to it. The box then grows under a feed that had just reached its end.
  describe("lines that grow once they are drawn", () => {
    it("stays at the end when its own scroll is reported after the lines it reached grew", () => {
      const { rerender } = render(<Feed entries={reasoning(3)} showToolCalls />);
      const box = scroller({ scrollHeight: 300, clientHeight: 240, scrollTop: 60 });
      fireEvent.scroll(box);
      scroller({ scrollHeight: 400, clientHeight: 240 });
      rerender(<Feed entries={reasoning(4)} showToolCalls />);
      expect(box.scrollTop).toBe(400);

      // The new line is drawn, taller than estimated; then the feed's own scroll is reported.
      scroller({ scrollHeight: 900, clientHeight: 240 });
      fireEvent.scroll(box);
      expect(box.scrollTop).toBe(900);

      // And it is still following.
      scroller({ scrollHeight: 1000, clientHeight: 240 });
      rerender(<Feed entries={reasoning(5)} showToolCalls />);
      expect(box.scrollTop).toBe(1000);
    });

    it("still takes a scroll to anywhere else as the user's, and stops following", () => {
      const { rerender } = render(<Feed entries={reasoning(3)} showToolCalls />);
      const box = scroller({ scrollHeight: 300, clientHeight: 240, scrollTop: 60 });
      fireEvent.scroll(box);
      scroller({ scrollHeight: 400, clientHeight: 240 });
      rerender(<Feed entries={reasoning(4)} showToolCalls />);

      scroller({ scrollHeight: 900, clientHeight: 240, scrollTop: 100 });
      fireEvent.scroll(box);
      scroller({ scrollHeight: 1000, clientHeight: 240 });
      rerender(<Feed entries={reasoning(5)} showToolCalls />);

      expect(box.scrollTop).toBe(100);
    });

    describe("where the browser reports sizes", () => {
      let resized: (() => void) | null = null;
      let observed: Element[] = [];

      beforeEach(() => {
        resized = null;
        observed = [];
        vi.stubGlobal(
          "ResizeObserver",
          class {
            constructor(callback: () => void) {
              resized = callback;
            }
            observe(element: Element): void {
              observed.push(element);
            }
            disconnect(): void {
              observed = [];
            }
          },
        );
      });
      afterEach(() => {
        vi.unstubAllGlobals();
      });

      it("watches the list of lines, and stops when the feed goes", () => {
        const { unmount } = render(<Feed entries={reasoning(3)} showToolCalls />);
        expect(observed).toEqual([screen.getByRole("list")]);

        unmount();
        expect(observed).toEqual([]);
      });

      it("returns to the end when the lines grow under a feed that is at its end", () => {
        render(<Feed entries={reasoning(3)} showToolCalls />);
        const box = scroller({ scrollHeight: 300, clientHeight: 240, scrollTop: 60 });
        fireEvent.scroll(box);

        scroller({ scrollHeight: 520, clientHeight: 240 });
        resized?.();

        expect(box.scrollTop).toBe(520);
      });

      it("leaves the feed where it is when the lines grow while the user reads further up", () => {
        render(<Feed entries={reasoning(30)} showToolCalls />);
        const box = scroller({ scrollHeight: 900, clientHeight: 240, scrollTop: 100 });
        fireEvent.scroll(box);

        scroller({ scrollHeight: 1200, clientHeight: 240 });
        resized?.();

        expect(box.scrollTop).toBe(100);
      });
    });
  });

  describe("a long feed (SC-007)", () => {
    // A few hundred lines here: that every line is rendered and none is ever taken out. The
    // 5,000 lines of SC-007 are loaded in a browser, where their cost is real, by the
    // end-to-end performance test (T116).
    const MANY = 300;

    it("renders every line of a few hundred and keeps every one in the document", () => {
      const { rerender } = render(<Feed entries={reasoning(MANY)} showToolCalls />);
      expect(lines()).toHaveLength(MANY);
      expect(lines().map((line, index) => line.textContent.includes(`Line ${index + 1}.`))).not.toContain(false);
      const before = lines();

      // One more line adds one element and leaves every other as it is.
      rerender(<Feed entries={reasoning(MANY + 1)} showToolCalls />);
      expect(lines()).toHaveLength(MANY + 1);
      expect(lines().slice(0, MANY)).toEqual(before);
      expect(lines().every((line, index) => index === MANY || line === before[index])).toBe(true);
      expect(lines().every((line) => line.isConnected)).toBe(true);
      expect(lines()[MANY]?.textContent).toContain(`Line ${MANY + 1}.`);
    });
  });
});
