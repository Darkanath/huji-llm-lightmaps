import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { Problem, Settings } from "../../contract/generated/api";
import {
  loadMapAgainLabel,
  modelsLockedMessage,
  problemMessage,
  startUnavailableMessage,
  traceNotCancelledProblem,
  traceNotCancelledTitle,
} from "../../workspace/messages";
import type { StartTraceAvailability } from "../../workspace/state";
import { ModelStep, modelStepSummary, type ModelStepProps } from "./ModelStep";

// The Model step (T082): the list exactly as the backend gives it (FR-035), the tool-call
// checkbox (FR-038), Start trace with its reason when unavailable (FR-039), Cancel trace in
// the same place with the list locked while a trace runs (FR-040), and a start refusal shown
// beside the button. Providers, models and descriptions here are this test's own: the step
// has none.

const settings = (changes: Partial<Settings> = {}): Settings => ({
  contract_version: "1.0.0",
  simulated: true,
  accepted_formats: [{ id: "f1", label: "F1", media_type: "image/f1", extensions: [".f1"] }],
  max_image_dimension_px: 8192,
  max_file_size_bytes: 20971520,
  max_columns: 200,
  suggestion_count: 4,
  max_zoom_percent: 800,
  default_theme: "dark",
  default_show_tool_calls: true,
  providers: [
    {
      id: "second-house",
      name: "Second House",
      key_present: true,
      models: [
        { id: "sh-swift", name: "Swift", description: "Quickest" },
        { id: "sh-plain", name: "Plain" },
      ],
    },
    {
      id: "first-house",
      name: "First House",
      key_present: true,
      models: [{ id: "fh-deep", name: "Deep", description: "Most careful" }],
    },
  ],
  ...changes,
});

const AVAILABLE: StartTraceAvailability = { available: true };
const unavailable = (reason: "grid_not_confirmed" | "no_model_selected" | "start_in_flight"): StartTraceAvailability => ({
  available: false,
  reason,
});

function setup(props: Partial<ModelStepProps> = {}) {
  const handlers = {
    onSelectModel: vi.fn<(modelId: string) => void>(),
    onShowToolCallsChange: vi.fn<(show: boolean) => void>(),
    onStart: vi.fn<() => void>(),
    onCancel: vi.fn<() => void>(),
    onLoadMapAgain: vi.fn<() => void>(),
  };
  const all: ModelStepProps = {
    settings: settings(),
    selectedModelId: null,
    showToolCalls: true,
    running: false,
    cancelling: false,
    start: AVAILABLE,
    startProblem: null,
    cancelProblem: null,
    ...handlers,
    ...props,
  };
  const view = render(<ModelStep {...all} />);
  return { ...view, ...handlers, props: all, user: userEvent.setup() };
}

const radios = (): HTMLInputElement[] => screen.getAllByRole<HTMLInputElement>("radio");
const row = (radio: HTMLElement): HTMLElement => radio.closest("label") as HTMLElement;
const startButton = (): HTMLElement => screen.getByRole("button", { name: /start trace/i });
const describedBy = (element: HTMLElement): string =>
  (element.getAttribute("aria-describedby") ?? "")
    .split(" ")
    .map((id) => document.getElementById(id)?.textContent ?? "")
    .join(" ");

describe("ModelStep", () => {
  describe("the list of models (FR-035)", () => {
    it("is one single-choice list, grouped by provider, in the order received", () => {
      setup();
      const list = screen.getByRole("radiogroup");
      expect(within(list).getAllByRole("group").map((group) => group.querySelector("legend")?.textContent)).toEqual([
        "Second House",
        "First House",
      ]);
      expect(radios().map((radio) => radio.value)).toEqual(["sh-swift", "sh-plain", "fh-deep"]);
      expect(radios().map((radio) => screen.getByLabelText(row(radio).querySelector("span")?.textContent ?? ""))).toEqual(
        radios(),
      );
      expect(new Set(radios().map((radio) => radio.name)).size).toBe(1);
    });

    it("shows the names as received", () => {
      setup();
      expect(radios().map((radio) => row(radio).querySelector("span")?.textContent)).toEqual(["Swift", "Plain", "Deep"]);
    });

    it("shows a model's description at the right of its row, and nothing where there is none", () => {
      setup();
      const [swift, plain, deep] = radios().map(row);
      expect(swift?.querySelector('[data-slot="description"]')?.textContent).toBe("Quickest");
      expect(deep?.querySelector('[data-slot="description"]')?.textContent).toBe("Most careful");
      expect(plain?.querySelector('[data-slot="description"]')).toBeNull();
      expect(plain?.textContent).toBe("Plain");
    });

    it("follows the settings: another list, other names, another order", () => {
      setup({
        settings: settings({
          providers: [
            { id: "p", name: "Only House", key_present: true, models: [{ id: "only", name: "The Only One" }] },
          ],
        }),
      });
      expect(radios().map((radio) => radio.value)).toEqual(["only"]);
      expect(screen.getByRole("group").querySelector("legend")?.textContent).toBe("Only House");
    });

    it("shows the selected model as selected, and no model when none is", () => {
      const { rerender, props } = setup();
      expect(radios().filter((radio) => radio.checked)).toHaveLength(0);
      rerender(<ModelStep {...props} selectedModelId="fh-deep" />);
      expect(radios().filter((radio) => radio.checked).map((radio) => radio.value)).toEqual(["fh-deep"]);
    });

    it("reports the model the user chooses, by pointer and by keyboard", async () => {
      const { user, onSelectModel } = setup({ selectedModelId: "sh-swift" });
      await user.click(screen.getByRole("radio", { name: "Deep" }));
      expect(onSelectModel).toHaveBeenLastCalledWith("fh-deep");

      radios()[0]?.focus();
      await user.keyboard("{ArrowDown}");
      expect(onSelectModel).toHaveBeenLastCalledWith("sh-plain");
    });

    it("keeps the models of a provider without a key listed, with the reason, and not selectable", async () => {
      const keyless = settings();
      (keyless.providers[1] as { key_present: boolean }).key_present = false;
      const { user, onSelectModel } = setup({ settings: keyless });
      const deep = screen.getByRole<HTMLInputElement>("radio", { name: "Deep" });
      expect(deep.matches(":disabled")).toBe(true);
      expect(deep.closest("fieldset")?.querySelector("legend")?.textContent).toMatch(/First House.*no API key/i);
      await user.click(deep);
      expect(onSelectModel).not.toHaveBeenCalled();
    });
  });

  describe("the tool-call checkbox (FR-038)", () => {
    it("shows the setting and reports a change", async () => {
      const { user, onShowToolCallsChange, rerender, props } = setup({ showToolCalls: true });
      const box = screen.getByRole<HTMLInputElement>("checkbox", { name: /tool calls/i });
      expect(box.checked).toBe(true);
      await user.click(box);
      expect(onShowToolCallsChange).toHaveBeenLastCalledWith(false);

      rerender(<ModelStep {...props} showToolCalls={false} />);
      expect(box.checked).toBe(false);
      box.focus();
      await user.keyboard(" ");
      expect(onShowToolCallsChange).toHaveBeenLastCalledWith(true);
    });

    it("can be changed while a trace is running", async () => {
      const { user, onShowToolCallsChange } = setup({ running: true, selectedModelId: "sh-swift" });
      await user.click(screen.getByRole("checkbox", { name: /tool calls/i }));
      expect(onShowToolCallsChange).toHaveBeenCalledWith(false);
    });
  });

  describe("Start trace (FR-039)", () => {
    it("starts the trace when it is available", async () => {
      const { user, onStart } = setup({ selectedModelId: "sh-swift" });
      expect(startButton().getAttribute("aria-disabled")).toBeNull();
      await user.click(startButton());
      expect(onStart).toHaveBeenCalledTimes(1);
    });

    it("is the primary action of the step", () => {
      setup({ selectedModelId: "sh-swift" });
      expect(startButton().getAttribute("data-variant")).toBe("primary");
    });

    it.each(["grid_not_confirmed", "no_model_selected"] as const)(
      "is unavailable, with the reason shown and tied to it: %s",
      async (reason) => {
        const { user, onStart } = setup({ start: unavailable(reason) });
        const button = startButton();
        expect(button.getAttribute("aria-disabled")).toBe("true");
        expect(describedBy(button)).toContain(startUnavailableMessage(reason));
        expect(screen.getByText(startUnavailableMessage(reason))).toBeTruthy();
        // Still a stop for the keyboard, so the reason can be found.
        button.focus();
        expect(document.activeElement).toBe(button);
        await user.keyboard("{Enter}");
        await user.click(button);
        expect(onStart).not.toHaveBeenCalled();
      },
    );

    it("is busy, and starts nothing more, while the start is awaited", async () => {
      const { user, onStart } = setup({ selectedModelId: "sh-swift", start: unavailable("start_in_flight") });
      expect(startButton().getAttribute("aria-busy")).toBe("true");
      await user.click(startButton());
      expect(onStart).not.toHaveBeenCalled();
    });

    it("shows a refusal of the start beside the button, in the screen's own words", () => {
      const problem: Problem = { kind: "model_unknown", message: "TEXT WRITTEN BY THE BACKEND" };
      setup({ selectedModelId: "sh-swift", startProblem: problem });
      const alert = screen.getByRole("alert");
      expect(alert.textContent).toContain(problemMessage(problem));
      expect(alert.textContent).not.toContain("TEXT WRITTEN BY THE BACKEND");
      expect(alert.parentElement).toBe(startButton().parentElement);
      // Starting again is the way out: the button stays available.
      expect(startButton().getAttribute("aria-disabled")).toBeNull();
    });

    it("shows the backend's own reason for a refusal of a kind it does not know", () => {
      setup({ startProblem: { kind: "something_new", message: "A reason only the backend knows." } });
      expect(screen.getByRole("alert").textContent).toContain("A reason only the backend knows.");
    });

    it("shows no refusal when there is none", () => {
      setup();
      expect(screen.queryByRole("alert")).toBeNull();
    });
  });

  describe("while a trace is running (FR-040)", () => {
    it("has Cancel trace where Start trace was: the same button, so focus stays on it", async () => {
      const { rerender, props, user, onCancel, onStart } = setup({ selectedModelId: "sh-swift" });
      const button = startButton();
      button.focus();

      rerender(<ModelStep {...props} running />);

      expect(screen.queryByRole("button", { name: /start trace/i })).toBeNull();
      const cancel = screen.getByRole("button", { name: "Cancel trace" });
      expect(cancel).toBe(button);
      expect(document.activeElement).toBe(cancel);
      // The outline form: it stops work, it does not begin it.
      expect(cancel.getAttribute("data-variant")).toBe("outline");

      await user.keyboard("{Enter}");
      expect(onCancel).toHaveBeenCalledTimes(1);
      expect(onStart).not.toHaveBeenCalled();
    });

    it("locks the list, with the reason, and the selection stays readable", async () => {
      const { user, onSelectModel } = setup({ running: true, selectedModelId: "sh-swift" });
      const list = screen.getByRole("radiogroup");
      expect(list.getAttribute("aria-disabled")).toBe("true");
      expect(describedBy(list)).toContain(modelsLockedMessage());
      expect(screen.getByRole<HTMLInputElement>("radio", { name: "Swift" }).checked).toBe(true);

      await user.click(screen.getByRole("radio", { name: "Deep" }));
      radios()[0]?.focus();
      await user.keyboard("{ArrowDown}");
      expect(onSelectModel).not.toHaveBeenCalled();
    });

    it("states the reason beneath the button, so that locking the list does not move the button", () => {
      setup({ running: true, selectedModelId: "sh-swift" });
      const cancel = screen.getByRole("button", { name: "Cancel trace" });
      const reason = screen.getByText(modelsLockedMessage());
      expect(screen.getAllByText(modelsLockedMessage())).toHaveLength(1);
      expect(screen.getByRole("radiogroup").contains(reason)).toBe(false);
      expect(cancel.compareDocumentPosition(reason) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    });

    it("returns to Start trace, with the list unlocked, when the trace has ended", () => {
      const { rerender, props } = setup({ running: true, selectedModelId: "sh-swift" });
      rerender(<ModelStep {...props} running={false} selectedModelId="sh-swift" />);
      expect(startButton()).toBeTruthy();
      expect(screen.getByRole("radiogroup").getAttribute("aria-disabled")).toBeNull();
    });

    it("shows no refusal of an earlier start", () => {
      setup({ running: true, startProblem: { kind: "model_unknown", message: "m" } });
      expect(screen.queryByRole("alert")).toBeNull();
    });
  });

  describe("while a cancel is awaited (FR-047, FR-065)", () => {
    it("shows Cancel trace as busy: the request was sent, and the trace ends when the backend says so", () => {
      setup({ running: true, cancelling: true, selectedModelId: "sh-swift" });
      const cancel = screen.getByRole("button", { name: "Cancel trace" });
      expect(cancel.getAttribute("aria-busy")).toBe("true");
      expect(screen.queryByRole("button", { name: /start trace/i })).toBeNull();
    });

    it("asks for nothing more, however often the button is pressed", async () => {
      const { user, onCancel, onStart } = setup({ running: true, cancelling: true, selectedModelId: "sh-swift" });
      await user.click(screen.getByRole("button", { name: "Cancel trace" }));
      screen.getByRole("button", { name: "Cancel trace" }).focus();
      await user.keyboard("{Enter}");
      await user.keyboard(" ");
      expect(onCancel).not.toHaveBeenCalled();
      expect(onStart).not.toHaveBeenCalled();
    });

    it("is the same button throughout, so focus stays on it from Cancel trace to Start trace", () => {
      const { rerender, props } = setup({ running: true, selectedModelId: "sh-swift" });
      const button = screen.getByRole("button", { name: "Cancel trace" });
      button.focus();

      rerender(<ModelStep {...props} cancelling />);
      expect(screen.getByRole("button", { name: "Cancel trace" })).toBe(button);
      expect(document.activeElement).toBe(button);

      // The ending event arrived: the trace is over, and the button starts the next one.
      rerender(<ModelStep {...props} running={false} cancelling={false} />);
      expect(startButton()).toBe(button);
      expect(document.activeElement).toBe(button);
      expect(button.getAttribute("aria-busy")).toBeNull();
      expect(button.getAttribute("aria-disabled")).toBeNull();
    });

    it("keeps the list locked, and the tool-call checkbox usable", async () => {
      const { user, onShowToolCallsChange } = setup({ running: true, cancelling: true, selectedModelId: "sh-swift" });
      expect(screen.getByRole("radiogroup").getAttribute("aria-disabled")).toBe("true");
      await user.click(screen.getByRole("checkbox"));
      expect(onShowToolCallsChange).toHaveBeenCalledTimes(1);
    });

    it("is not busy when no trace is running, whatever it is told", () => {
      setup({ running: false, cancelling: true, selectedModelId: "sh-swift" });
      expect(startButton().getAttribute("aria-busy")).toBeNull();
    });
  });

  describe("a cancel that failed (FR-066)", () => {
    const problem = traceNotCancelledProblem();

    it("is said beside the button, as an error that is announced, in the screen's words", () => {
      setup({ running: true, cancelProblem: problem, selectedModelId: "sh-swift" });
      const alert = screen.getByRole("alert");
      expect(alert.getAttribute("data-tone")).toBe("error");
      expect(alert.textContent).toContain(traceNotCancelledTitle());
      expect(alert.textContent).toContain(problem.message);
      const cancel = screen.getByRole("button", { name: "Cancel trace" });
      expect(cancel.compareDocumentPosition(alert) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    });

    it("shows a refusal of the backend in the screen's words, or the backend's for a kind not known", () => {
      const known: Problem = { kind: "internal_error", message: "TEXT OF THE BACKEND" };
      const first = setup({ running: true, cancelProblem: known });
      expect(screen.getByRole("alert").textContent).toContain(problemMessage(known));
      expect(screen.getByRole("alert").textContent).not.toContain("TEXT OF THE BACKEND");
      first.unmount();
      setup({ running: true, cancelProblem: { kind: "something_new", message: "Not now." } });
      expect(screen.getByRole("alert").textContent).toContain("Not now.");
    });

    it("leaves Cancel trace ready: the cancel is asked for again in one action", async () => {
      const { user, onCancel } = setup({ running: true, cancelProblem: problem });
      const cancel = screen.getByRole("button", { name: "Cancel trace" });
      expect(cancel.getAttribute("aria-busy")).toBeNull();
      expect(cancel.getAttribute("aria-disabled")).toBeNull();
      await user.click(cancel);
      expect(onCancel).toHaveBeenCalledTimes(1);
    });

    it("offers no other map while the trace is running: the map is locked then", () => {
      setup({ running: true, cancelProblem: { kind: "trace_not_found", message: "Gone." } });
      expect(screen.queryByRole("button", { name: loadMapAgainLabel() })).toBeNull();
    });

    it("says nothing when there is none", () => {
      setup({ running: true });
      expect(screen.queryByRole("alert")).toBeNull();
    });
  });

  describe("when the backend no longer has the map (plan.md, \"Failures\")", () => {
    const again = (): HTMLElement | null => screen.queryByRole("button", { name: loadMapAgainLabel() });

    it.each(["map_not_found"])(
      "a start refused with %s offers to load the map again, in the refusal itself",
      async (kind) => {
        const { user, onLoadMapAgain, onStart } = setup({
          selectedModelId: "sh-swift",
          startProblem: { kind, message: "Gone." },
        });
        const alert = screen.getByRole("alert");
        expect(alert.textContent).toContain(problemMessage({ kind, message: "Gone." }));
        const button = again();
        expect(button).not.toBeNull();
        expect(alert.contains(button)).toBe(true);
        await user.click(button as HTMLElement);
        expect(onLoadMapAgain).toHaveBeenCalledTimes(1);
        expect(onStart).not.toHaveBeenCalled();
      },
    );

    it("is offered by keyboard", async () => {
      const { user, onLoadMapAgain } = setup({ startProblem: { kind: "map_not_found", message: "Gone." } });
      again()?.focus();
      await user.keyboard("{Enter}");
      expect(onLoadMapAgain).toHaveBeenCalledTimes(1);
    });

    it("a cancel refused because the trace is gone offers only a new trace, once the trace is over", () => {
      const lost: Problem = { kind: "trace_not_found", message: "Gone." };
      setup({ running: false, cancelProblem: lost, selectedModelId: "sh-swift" });
      const alert = screen.getByRole("alert");
      expect(alert.textContent).toContain(traceNotCancelledTitle());
      expect(alert.textContent).toContain(problemMessage(lost));
      expect(alert.textContent).toContain("Start a new trace");
      // The map is still there: Start trace is the recovery, and no other map is offered.
      expect(again()).toBeNull();
      expect(startButton().getAttribute("aria-disabled")).toBeNull();
    });

    it("a start refused because the trace is gone offers no other map either", () => {
      setup({ selectedModelId: "sh-swift", startProblem: { kind: "trace_not_found", message: "Gone." } });
      expect(screen.getByRole("alert")).not.toBeNull();
      expect(again()).toBeNull();
    });

    it.each(["provider_key_missing", "grid_not_confirmed", "trace_running", "something_new"])(
      "a refusal with %s offers no other map",
      (kind) => {
        setup({ startProblem: { kind, message: "No." } });
        expect(screen.getByRole("alert")).not.toBeNull();
        expect(again()).toBeNull();
      },
    );

    it("shows one refusal at a time: the start's, once there is one", () => {
      setup({
        startProblem: { kind: "map_not_found", message: "Gone." },
        cancelProblem: { kind: "trace_not_found", message: "Gone." },
      });
      expect(screen.getAllByRole("alert")).toHaveLength(1);
      expect(screen.getByRole("alert").textContent).not.toContain(traceNotCancelledTitle());
    });
  });

  describe("the step's summary", () => {
    it("is the selected model's name, as received", () => {
      expect(modelStepSummary(settings(), "fh-deep")).toBe("Deep");
      expect(modelStepSummary(settings(), "sh-plain")).toBe("Plain");
    });

    it("is nothing while no model is selected, or the selected one is not offered", () => {
      expect(modelStepSummary(settings(), null)).toBeUndefined();
      expect(modelStepSummary(settings(), "gone")).toBeUndefined();
    });
  });

  it("holds nothing of progress or outcome: those are the status area's (FR-005)", () => {
    const { container } = setup({ running: true, selectedModelId: "sh-swift" });
    expect(container.querySelector("progress, [role='status'], output")).toBeNull();
  });
});
