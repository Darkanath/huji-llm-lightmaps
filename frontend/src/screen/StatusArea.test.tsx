import { readFileSync } from "node:fs";
import { join } from "node:path";

import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { TraceEvent } from "../contract/generated/events";
import { idleTrace, itemCount, reduceTraceBatch, type TraceInput, type TraceState } from "../trace/machine";
import { connectionLostMessage, traceCancellingMessage, traceOutcomeLabel } from "../workspace/messages";
import { StatusArea } from "./StatusArea";

// The status area (T081) renders from the trace state alone. The states are made by putting
// the contract's recorded sequences through the trace machine, so nothing here is a state
// the screen could not be in.

const examples = join(import.meta.dirname, "../../../contracts/workspace/v1/examples");

function recorded(name: string): TraceEvent[] {
  return readFileSync(join(examples, `${name}.jsonl`), "utf8")
    .split("\n")
    .filter((line) => line.trim() !== "")
    .map((line) => JSON.parse(line) as TraceEvent);
}

const COMPLETED = recorded("completed");
const TRACE_ID = COMPLETED[0]?.trace_id ?? "";
const CHOSEN = { id: "chosen", name: "The Chosen Model" };

const started: TraceInput = { kind: "started", traceId: TRACE_ID, model: CHOSEN, columns: 12, rows: 8 };

/** The trace after the first `count` events of a recorded sequence, then any other inputs. */
function after(events: readonly TraceEvent[], count = events.length, ...more: TraceInput[]): TraceState {
  const inputs: TraceInput[] = events.slice(0, count).map((event) => ({ kind: "event", event }));
  return reduceTraceBatch(idleTrace, [started, ...inputs, ...more]);
}

const show = (trace: TraceState, showToolCalls = true) =>
  render(<StatusArea trace={trace} showToolCalls={showToolCalls} />);

const status = (): HTMLElement => screen.getByRole("status");
const feedLines = (): HTMLElement[] =>
  within(screen.getByRole("region", { name: "Model thinking" })).queryAllByRole("listitem");

describe("StatusArea", () => {
  describe("no trace", () => {
    it("says so, and shows no progress and no feed", () => {
      show(idleTrace);
      expect(status().textContent).toMatch(/no trace yet/i);
      expect(screen.queryByRole("progressbar")).toBeNull();
      expect(screen.queryByRole("region", { name: "Model thinking" })).toBeNull();
    });
  });

  describe("while a trace is running (FR-041)", () => {
    it("before the first phase, says the trace is starting, with the model and an active bar", () => {
      show(after(COMPLETED, 0));
      expect(status().textContent).toMatch(/starting the trace/i);
      expect(status().textContent).toContain("The Chosen Model");
      const bar = screen.getByRole("progressbar");
      expect(bar.hasAttribute("value")).toBe(false);
      expect(bar.getAttribute("aria-busy")).toBe("true");
    });

    it("shows the phase by name, its position, the model and a progress bar", () => {
      // Up to the second phase of three.
      show(after(COMPLETED, 4));
      expect(status().textContent).toContain("Tracing walls");
      expect(status().textContent).toContain("Step 2 of 3");
      expect(status().textContent).toContain("The Chosen Model");
      const bar = screen.getByRole("progressbar") as HTMLProgressElement;
      expect(bar.value).toBeGreaterThan(1 / 3);
      expect(bar.value).toBeLessThan(2 / 3);
      // Still active: stated without motion too.
      expect(bar.getAttribute("aria-busy")).toBe("true");
    });

    it("moves the bar on with each phase, and never shows it full while running", () => {
      const values = [1, 4, 8].map((count) => {
        const view = show(after(COMPLETED, count));
        const { value } = screen.getByRole("progressbar") as HTMLProgressElement;
        view.unmount();
        return value;
      });
      expect(values[0]).toBeGreaterThan(0);
      expect(values[1]).toBeGreaterThan(values[0] as number);
      expect(values[2]).toBeGreaterThan(values[1] as number);
      expect(values[2]).toBeLessThan(1);
    });

    it("shows whatever phase name and number of phases the backend sends (FR-042)", () => {
      const phase: TraceEvent = {
        type: "phase_started",
        trace_id: TRACE_ID,
        seq: 1,
        name: "Zxqv a phase never seen before",
        position: 7,
        total: 19,
      };
      show(after([phase]));
      expect(status().textContent).toContain("Zxqv a phase never seen before");
      expect(status().textContent).toContain("Step 7 of 19");
    });

    it("shows no outcome, no counts and no cost yet", () => {
      show(after(COMPLETED, 7));
      expect(status().textContent).not.toMatch(/wall segment|portal|light source|complete/i);
    });

    it("shows the feed beneath, with the lines received so far", () => {
      show(after(COMPLETED, 7));
      expect(feedLines()).toHaveLength(3);
      expect(feedLines()[0]?.textContent).toContain("A stone hall");
    });
  });

  // What assistive technology is given is the region's text, not its layout: the parts must
  // be separate phrases in the text itself (FR-069). Each text is written out whole here.
  describe("the text of the live region, as it is read out", () => {
    const text = (trace: TraceState): string => {
      const view = show(trace);
      const read = status().textContent ?? "";
      view.unmount();
      return read;
    };

    it("before the first phase", () => {
      expect(text(after(COMPLETED, 0))).toBe("Starting the trace. The Chosen Model");
    });

    it("while running", () => {
      expect(text(after(COMPLETED, 4))).toBe("Tracing walls. Step 2 of 3 · The Chosen Model");
    });

    it("while a cancel is awaited", () => {
      expect(text(after(COMPLETED, 4, { kind: "cancel_requested" }))).toBe(
        "Cancelling the trace. Step 2 of 3 · The Chosen Model",
      );
    });

    it("completed", () => {
      expect(text(after(COMPLETED))).toBe(
        "Trace complete. 2 wall segments, 1 portal, 1 light source. Example Model · 28.4 s · $0.42",
      );
    });

    it("failed, with the backend's reason", () => {
      expect(text(after(recorded("failed")))).toBe(
        "Trace failed. 1 wall segment, 0 portals, 0 light sources. The Chosen Model · 11.2 s · $0.17. " +
          "The model provider stopped answering.",
      );
    });

    it("failed, the connection lost", () => {
      expect(text(after(COMPLETED, 7, { kind: "stream_lost" }))).toBe(
        `Trace failed. 2 wall segments, 0 portals, 0 light sources. The Chosen Model. ${connectionLostMessage()}`,
      );
    });

    it("capped", () => {
      expect(text(after(recorded("capped")))).toBe(
        "Stopped at the budget cap. 2 wall segments, 0 portals, 0 light sources. The Chosen Model · 19 s · $2.00. " +
          "The budget for one trace was reached.",
      );
    });

    it("cancelled", () => {
      expect(text(after(recorded("cancelled")))).toBe(
        "Trace cancelled. 1 wall segment, 0 portals, 0 light sources. The Chosen Model",
      );
    });
  });

  describe("on completion (FR-046)", () => {
    it("shows the outcome, the three counts, the model, the elapsed time and the cost", () => {
      show(after(COMPLETED));
      const text = status().textContent ?? "";
      expect(text).toContain("Trace complete");
      expect(text).toContain("2 wall segments");
      expect(text).toContain("1 portal");
      expect(text).not.toContain("1 portals");
      expect(text).toContain("1 light source");
      // The model the backend reports the trace was made with, not only the one chosen.
      expect(text).toContain("Example Model");
      expect(text).toContain("28.4 s");
      expect(text).toContain("$0.42");
    });

    it("shows counts equal to the items held, for every recorded sequence (SC-010)", () => {
      for (const name of ["completed", "failed", "capped", "cancelled"]) {
        const trace = after(recorded(name));
        const view = show(trace);
        const shown = [...(status().textContent ?? "").matchAll(/(\d+) (?:wall segment|portal|light source)/g)].map(
          (match) => Number(match[1]),
        );
        expect(shown).toHaveLength(3);
        expect(shown.reduce((sum, count) => sum + count, 0)).toBe(itemCount(trace));
        view.unmount();
      }
    });

    it("shows zeros for a trace that placed nothing", () => {
      const nothing: TraceEvent = {
        type: "completed",
        trace_id: TRACE_ID,
        seq: 1,
        counts: { walls: 0, portals: 0, lights: 0 },
        elapsed_seconds: 3,
        cost: { amount: 0, currency: "USD" },
        model: CHOSEN,
      };
      show(after([nothing]));
      const text = status().textContent ?? "";
      expect(text).toContain("0 wall segments");
      expect(text).toContain("0 portals");
      expect(text).toContain("0 light sources");
    });

    it("shows no progress bar once the trace has ended", () => {
      show(after(COMPLETED));
      expect(screen.queryByRole("progressbar")).toBeNull();
    });

    it("keeps the feed, complete (FR-044)", () => {
      // One line of reasoning and two tool calls were recorded.
      show(after(COMPLETED));
      expect(feedLines()).toHaveLength(3);
    });

    it("marks the outcome with a badge that has a mark and words, not colour alone", () => {
      show(after(COMPLETED));
      const badge = status().querySelector("[data-tone]");
      expect(badge?.getAttribute("data-tone")).toBe("success");
      expect(badge?.textContent).toBe("Trace complete");
      expect(badge?.querySelector("svg")).not.toBeNull();
    });
  });

  describe("a trace that ended another way", () => {
    it("after a lost connection, says so, with what was received and no time or cost", () => {
      show(after(COMPLETED, 7, { kind: "stream_lost" }));
      const text = status().textContent ?? "";
      expect(text).toContain("Trace failed");
      expect(text).toContain(connectionLostMessage());
      expect(text).toContain("2 wall segments");
      expect(text).toContain("0 portals");
      expect(text).not.toContain("$");
      expect(screen.queryByRole("progressbar")).toBeNull();
      expect(feedLines()).toHaveLength(3);
    });

    it("gives each outcome a badge of its own", () => {
      const tones = ["completed", "failed", "capped", "cancelled"].map((name) => {
        const view = show(after(recorded(name)));
        const badge = status().querySelector("[data-tone]");
        const found = `${badge?.getAttribute("data-tone")}: ${badge?.textContent}`;
        view.unmount();
        return found;
      });
      expect(new Set(tones).size).toBe(4);
    });
  });

  // The three ways a trace stops short, from the contract's recorded sequences (T096).
  describe("a trace that was stopped: cancelled, failed, capped (FR-047 to FR-049)", () => {
    const STOPPED = [
      { name: "cancelled", tone: "neutral", reason: null },
      { name: "failed", tone: "error", reason: "The model provider stopped answering." },
      { name: "capped", tone: "warning", reason: "The budget for one trace was reached." },
    ] as const;

    /** The ending event of a recorded sequence, with some of its fields replaced. */
    function endingWith(name: string, changes: object): TraceEvent[] {
      const events = recorded(name);
      const last = events.at(-1);
      if (last === undefined) throw new Error(`${name}.jsonl is empty`);
      return [...events.slice(0, -1), { ...last, ...changes } as TraceEvent];
    }

    it.each(STOPPED)("$name has its own badge, in words and with a mark, not colour alone", ({ name, tone }) => {
      show(after(recorded(name)));
      const badge = status().querySelector("[data-tone]");
      expect(badge?.getAttribute("data-tone")).toBe(tone);
      expect(badge?.textContent).toBe(traceOutcomeLabel(name));
      expect(badge?.querySelector("svg")).not.toBeNull();
    });

    it.each(STOPPED)("$name shows the reason the backend gave, in its words, or none (FR-048)", ({ name, reason }) => {
      const { container } = show(after(recorded(name)));
      const shown = container.querySelector("output > :not(:first-child):not(.visually-hidden)");
      if (reason === null) {
        expect(shown).toBeNull();
        expect(status().textContent).not.toContain("stopped answering");
      } else {
        expect(shown?.textContent).toBe(reason);
      }
    });

    it("shows whatever reason the backend sends: the screen has none of its own for these", () => {
      show(after(endingWith("failed", { reason_kind: "something_new", reason: "The oracle fell silent." })));
      expect(status().textContent).toContain("The oracle fell silent.");
      expect(status().textContent).not.toContain("something_new");
    });

    it.each(STOPPED)("$name shows the counts of what was placed (FR-049)", ({ name }) => {
      const events = recorded(name);
      const counts = (events.at(-1) as { counts: { walls: number; portals: number; lights: number } }).counts;
      show(after(events));
      const shown = [...(status().textContent ?? "").matchAll(/(\d+) (?:wall segment|portal|light source)/g)].map(
        (match) => Number(match[1]),
      );
      expect(shown).toEqual([counts.walls, counts.portals, counts.lights]);
    });

    it("shows the elapsed time and the cost where the backend reports them", () => {
      show(after(recorded("failed")));
      expect(status().textContent).toContain("The Chosen Model · 11.2 s · $0.17");
    });

    it("shows neither where it reports neither: the recorded cancel", () => {
      show(after(recorded("cancelled")));
      const text = status().textContent ?? "";
      expect(text).toContain("The Chosen Model");
      expect(text).not.toContain("$");
      expect(text).not.toMatch(/\d s\b/);
      expect(text).not.toContain("·");
    });

    it("shows the one that is reported without the other", () => {
      const timed = show(after(endingWith("cancelled", { elapsed_seconds: 7.5 })));
      expect(status().textContent).toContain("The Chosen Model · 7.5 s");
      expect(status().textContent).not.toContain("$");
      timed.unmount();

      show(after(endingWith("failed", { elapsed_seconds: null })));
      expect(status().textContent).toContain("The Chosen Model · $0.17");
    });

    it.each(STOPPED)("$name keeps the feed, and shows no progress bar", ({ name }) => {
      const events = recorded(name);
      const lines = events.filter((event) => event.type === "reasoning" || event.type === "tool_call").length;
      expect(lines).toBeGreaterThan(0);
      show(after(events));
      expect(feedLines()).toHaveLength(lines);
      expect(screen.queryByRole("progressbar")).toBeNull();
    });
  });

  describe("while a cancel is awaited (FR-065)", () => {
    const cancelling = (): TraceState => after(COMPLETED, 6, { kind: "cancel_requested" });

    it("says the trace is being cancelled, where the phase was, with the model", () => {
      show(cancelling());
      const text = status().textContent ?? "";
      expect(text).toContain(traceCancellingMessage());
      expect(text).toContain("The Chosen Model");
      expect(text).not.toContain("Tracing walls");
    });

    it("is still running: the bar is there, the feed is kept, and no outcome is shown", () => {
      show(cancelling());
      expect(screen.getByRole("progressbar", { name: "Trace progress" })).not.toBeNull();
      expect(feedLines().length).toBeGreaterThan(0);
      expect(status().querySelector("[data-tone]")).toBeNull();
      expect(status().textContent).not.toContain(traceOutcomeLabel("cancelled"));
    });

    it("is announced: the sentence is in the live region", () => {
      const view = show(after(COMPLETED, 6));
      const region = status();
      view.rerender(<StatusArea trace={cancelling()} showToolCalls />);
      expect(status()).toBe(region);
      expect(region.textContent).toContain(traceCancellingMessage());
    });

    it("gives way to the outcome when the ending event arrives", () => {
      const events = recorded("cancelled");
      show(after(events.slice(0, -1), undefined, { kind: "cancel_requested" }, { kind: "event", event: events.at(-1) as TraceEvent }));
      expect(status().textContent).toContain(traceOutcomeLabel("cancelled"));
      expect(status().textContent).not.toContain(traceCancellingMessage());
    });
  });

  describe("the tool-call setting", () => {
    it("is passed on to the feed", () => {
      const trace = after(COMPLETED);
      const { rerender } = show(trace, false);
      expect(feedLines()).toHaveLength(1);
      rerender(<StatusArea trace={trace} showToolCalls />);
      expect(feedLines()).toHaveLength(3);
    });
  });

  describe("for assistive technology (FR-069)", () => {
    it("announces the phase, the outcome and the reason through one live region", () => {
      const { rerender } = show(after(COMPLETED, 1));
      const region = status();
      expect(region.textContent).toContain("Reading the map");

      rerender(<StatusArea trace={after(COMPLETED, 4)} showToolCalls />);
      expect(status()).toBe(region);
      expect(region.textContent).toContain("Tracing walls");

      rerender(<StatusArea trace={after(COMPLETED)} showToolCalls />);
      expect(status()).toBe(region);
      expect(region.textContent).toContain("Trace complete");

      rerender(<StatusArea trace={after(COMPLETED, 7, { kind: "stream_lost" })} showToolCalls />);
      expect(region.textContent).toContain(connectionLostMessage());
    });

    it("is there before a trace starts, so that the first phase is announced", () => {
      const { rerender } = show(idleTrace);
      const region = status();
      rerender(<StatusArea trace={after(COMPLETED, 1)} showToolCalls />);
      expect(status()).toBe(region);
    });

    it("does not announce feed lines or the bar: neither is inside the live region", () => {
      show(after(COMPLETED, 7));
      expect(within(status()).queryByRole("listitem")).toBeNull();
      expect(within(status()).queryByRole("progressbar")).toBeNull();
      expect(status().textContent).not.toContain("A stone hall");
    });
  });
});
