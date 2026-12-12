import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import {
  downloadDoneMessage,
  exportContentsMessage,
  exportIncompleteCause,
  exportIncompleteMessage,
  exportIncompleteTitle,
  exportNothingMessage,
  exportRunningMessage,
  exportSampleMessage,
  exportSummaryMessage,
  loadMapAgainLabel,
} from "../../workspace/messages";
import { ExportStep, exportStepSummary, type ExportStepProps } from "./ExportStep";

// The Export step (T090): what the file will contain and the download, whenever geometry is
// on the map and no trace runs (FR-054); "nothing to export" and no download otherwise
// (FR-056); that a simulated download is a fixed sample (FR-058); the download in progress
// (FR-065); a failure with its reason and the button still there (FR-059); and "Trace again
// with another model". After a trace that was stopped (T097): the "incomplete trace" warning
// that lists what the file will contain, with the download still offered (FR-055).

const COUNTS = { walls: 9, portals: 2, lights: 3 };

function setup(props: Partial<ExportStepProps> = {}) {
  const handlers = {
    onDownload: vi.fn<() => void>(),
    onTraceAgain: vi.fn<() => void>(),
    onLoadMapAgain: vi.fn<() => void>(),
  };
  const all: ExportStepProps = {
    state: "complete",
    counts: COUNTS,
    cause: "cancelled",
    simulated: false,
    download: { status: "idle" },
    downloaded: false,
    ...handlers,
    ...props,
  };
  const view = render(<ExportStep {...all} />);
  return { ...view, ...handlers, props: all, user: userEvent.setup() };
}

const downloadButton = (): HTMLElement => screen.getByRole("button", { name: /download universal vtt file/i });
const queryDownload = (): HTMLElement | null => screen.queryByRole("button", { name: /download/i });
const traceAgain = (): HTMLElement => screen.getByRole("button", { name: "Trace again with another model" });

describe("ExportStep", () => {
  describe("with geometry on the map and no trace running (FR-054)", () => {
    it("states what the file will contain, from the counts given", () => {
      setup();
      expect(screen.getByText(exportContentsMessage(COUNTS))).not.toBeNull();
    });

    it("states other counts when given others", () => {
      const counts = { walls: 1, portals: 0, lights: 14 };
      setup({ counts });
      expect(screen.getByText(exportContentsMessage(counts))).not.toBeNull();
    });

    it("offers the download, which is asked for once per press", async () => {
      const { user, onDownload } = setup();
      await user.click(downloadButton());
      expect(onDownload).toHaveBeenCalledTimes(1);
    });

    it("offers it by keyboard", async () => {
      const { user, onDownload } = setup();
      downloadButton().focus();
      await user.keyboard("{Enter}");
      expect(onDownload).toHaveBeenCalledTimes(1);
    });

    it("says nothing of an incomplete trace: the trace completed", () => {
      const { container } = setup();
      expect(container.querySelector('[data-tone="warning"]')).toBeNull();
      expect(screen.queryByText(exportIncompleteTitle())).toBeNull();
    });

    it("the download is the step's primary action, and the first control of the step", () => {
      setup();
      expect(downloadButton().getAttribute("data-variant")).toBe("primary");
      expect(screen.getAllByRole("button")[0]).toBe(downloadButton());
    });
  });

  describe("after a trace that was stopped, with geometry on the map (FR-055)", () => {
    const describedBy = (element: HTMLElement): string =>
      (element.getAttribute("aria-describedby") ?? "")
        .split(" ")
        .map((id) => document.getElementById(id)?.textContent ?? "")
        .join(" ");
    const warning = (): HTMLElement => {
      const found = screen.getByText(exportIncompleteTitle()).closest<HTMLElement>("[data-tone]");
      if (found === null) throw new Error("the incomplete-trace notice is not a Message");
      return found;
    };

    it("shows an \"incomplete trace\" warning, in words and not by colour alone", () => {
      setup({ state: "incomplete", cause: "cancelled" });
      expect(warning().getAttribute("data-tone")).toBe("warning");
      expect(warning().textContent).toMatch(/^Warning: Incomplete trace/);
    });

    it.each(["cancelled", "failed", "capped"] as const)("names the cause in the warning: %s", (cause) => {
      setup({ state: "incomplete", cause });
      expect(warning().textContent).toContain(exportIncompleteMessage(COUNTS, cause));
      for (const other of (["cancelled", "failed", "capped"] as const).filter((name) => name !== cause)) {
        expect(warning().textContent).not.toContain(exportIncompleteCause(other));
      }
    });

    it("lists in the warning what the file will contain, from the counts given", () => {
      setup({ state: "incomplete", cause: "cancelled" });
      expect(warning().textContent).toContain(exportIncompleteMessage(COUNTS, "cancelled"));
      expect(warning().textContent).toContain("9 wall segments, 2 portals, and 3 light sources");
    });

    it("lists other counts when given others, a kind with none included", () => {
      const counts = { walls: 5, portals: 0, lights: 0 };
      setup({ state: "incomplete", counts });
      expect(warning().textContent).toContain("5 wall segments, 0 portals, and 0 light sources");
    });

    it("states the counts once: the warning stands where the plain sentence would", () => {
      setup({ state: "incomplete", cause: "cancelled" });
      expect(screen.queryByText(exportContentsMessage(COUNTS))).toBeNull();
      expect(screen.getAllByText(/9 wall segments/)).toHaveLength(1);
    });

    it("still offers the download, which is asked for once per press", async () => {
      const { user, onDownload } = setup({ state: "incomplete", cause: "cancelled" });
      expect(downloadButton().getAttribute("aria-disabled")).toBeNull();
      expect(downloadButton().getAttribute("data-variant")).toBe("primary");
      await user.click(downloadButton());
      expect(onDownload).toHaveBeenCalledTimes(1);
    });

    it("still offers another trace", async () => {
      const { user, onTraceAgain } = setup({ state: "incomplete", cause: "cancelled" });
      await user.click(traceAgain());
      expect(onTraceAgain).toHaveBeenCalledTimes(1);
    });

    it("stands before the download button, which is described by it", () => {
      setup({ state: "incomplete", cause: "cancelled" });
      expect(warning().compareDocumentPosition(downloadButton()) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      expect(describedBy(downloadButton())).toContain(exportIncompleteMessage(COUNTS, "cancelled"));
    });

    it("is not announced as it appears: it is there when the step is opened", () => {
      setup({ state: "incomplete", cause: "cancelled" });
      expect(warning().getAttribute("role")).toBeNull();
      expect(screen.queryByRole("alert")).toBeNull();
    });

    it("stands above the sample notice, the one a warning and the other information", () => {
      setup({ state: "incomplete", simulated: true });
      const sample = screen.getByText(exportSampleMessage()).closest<HTMLElement>("[data-tone]");
      expect(sample?.getAttribute("data-tone")).toBe("info");
      expect(warning().getAttribute("data-tone")).toBe("warning");
      expect(warning().compareDocumentPosition(sample as HTMLElement) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      expect((sample as HTMLElement).compareDocumentPosition(downloadButton()) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      // The button is described by both, in the order they are read.
      const described = describedBy(downloadButton());
      expect(described).toContain(exportIncompleteMessage(COUNTS, "cancelled"));
      expect(described.indexOf(exportIncompleteMessage(COUNTS, "cancelled"))).toBeLessThan(described.indexOf(exportSampleMessage()));
    });

    it("stays while the file is downloaded, after it was, and after a download failed", () => {
      const { rerender, props } = setup({ state: "incomplete", cause: "cancelled" });
      for (const changes of [
        { download: { status: "in_progress" } },
        { download: { status: "idle" }, downloaded: true },
        { download: { status: "failed", reason: "No." } },
      ] as const) {
        rerender(<ExportStep {...props} {...changes} />);
        expect(warning().textContent).toContain(exportIncompleteMessage(COUNTS, "cancelled"));
      }
    });
  });

  describe("after a trace that was stopped before it placed anything (FR-056)", () => {
    const nothing = { walls: 0, portals: 0, lights: 0 };

    it.each(["cancelled", "failed", "capped"] as const)(
      "after %s: says there is nothing to export, with no warning and no download",
      (cause) => {
        const { container } = setup({ state: "nothing_to_export", counts: nothing, cause });
        expect(screen.getByText(exportNothingMessage())).not.toBeNull();
        expect(container.querySelector('[data-tone="warning"]')).toBeNull();
        expect(screen.queryByText(exportIncompleteTitle())).toBeNull();
        expect(queryDownload()).toBeNull();
      },
    );

    it.each(["cancelled", "failed", "capped"] as const)(
      "after %s: offers \"Trace again\", the one action of the step, as beside a result",
      async (cause) => {
        const { user, onTraceAgain, onDownload } = setup({ state: "nothing_to_export", counts: nothing, cause });
        expect(screen.getAllByRole("button")).toHaveLength(1);
        expect(traceAgain().getAttribute("data-variant")).toBe("secondary");
        await user.click(traceAgain());
        expect(onTraceAgain).toHaveBeenCalledTimes(1);
        expect(onDownload).not.toHaveBeenCalled();
      },
    );

    it("offers it by keyboard, after the sentence", async () => {
      const { user, onTraceAgain } = setup({ state: "nothing_to_export", counts: nothing, cause: "failed" });
      const sentence = screen.getByText(exportNothingMessage());
      expect(sentence.compareDocumentPosition(traceAgain()) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      traceAgain().focus();
      await user.keyboard("{Enter}");
      expect(onTraceAgain).toHaveBeenCalledTimes(1);
    });
  });

  describe("with no geometry on the map (FR-056)", () => {
    it("says there is nothing to export and offers no download", () => {
      setup({ state: "nothing_to_export", counts: { walls: 0, portals: 0, lights: 0 }, cause: null });
      expect(screen.getByText(exportNothingMessage())).not.toBeNull();
      expect(queryDownload()).toBeNull();
    });

    it("states no counts", () => {
      const counts = { walls: 0, portals: 0, lights: 0 };
      setup({ state: "nothing_to_export", counts });
      expect(screen.queryByText(exportContentsMessage(counts))).toBeNull();
    });

    it("offers no other trace when none was stopped: there has been none to do again", () => {
      setup({ state: "nothing_to_export", cause: null });
      expect(screen.queryByRole("button")).toBeNull();
    });

    it("offers none while a trace is running, whatever the one before was", () => {
      setup({ state: "running", cause: null });
      expect(screen.queryByRole("button")).toBeNull();
    });
  });

  describe("while a trace is running", () => {
    it("shows no warning of an incomplete trace: the trace has not ended", () => {
      const { container } = setup({ state: "running" });
      expect(container.querySelector('[data-tone="warning"]')).toBeNull();
    });

    it("says the download appears when the trace ends, and offers none", () => {
      setup({ state: "running" });
      expect(screen.getByText(exportRunningMessage())).not.toBeNull();
      expect(queryDownload()).toBeNull();
      expect(screen.queryByText(exportContentsMessage(COUNTS))).toBeNull();
    });

    it("offers no other trace while this one runs", () => {
      setup({ state: "running" });
      expect(screen.queryByRole("button")).toBeNull();
    });
  });

  describe("while the backend is simulated (FR-058)", () => {
    it.each(["complete", "incomplete", "nothing_to_export", "running"] as const)(
      "says in the %s state that the download is a fixed sample without the map's geometry",
      (state) => {
        setup({ simulated: true, state });
        expect(screen.getByText(exportSampleMessage())).not.toBeNull();
      },
    );

    it("says so before the download button, so that it is read first", () => {
      setup({ simulated: true });
      const note = screen.getByText(exportSampleMessage());
      expect(note.compareDocumentPosition(downloadButton()) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    });

    it.each(["complete", "incomplete", "nothing_to_export", "running"] as const)(
      "says so as information in the %s state, in words and not by colour alone",
      (state) => {
        setup({ simulated: true, state });
        const notice = screen.getByText(exportSampleMessage()).closest("[data-tone]");
        expect(notice?.getAttribute("data-tone")).toBe("info");
        expect(notice?.textContent).toMatch(/^Information: /);
      },
    );

    it("leaves the warning tone to the incomplete trace: nothing else here is a warning", () => {
      const { container } = setup({ simulated: true, download: { status: "failed", reason: "No." } });
      expect(container.querySelector('[data-tone="warning"]')).toBeNull();
    });

    it("the incomplete trace's is the only warning", () => {
      const { container } = setup({ simulated: true, state: "incomplete", download: { status: "failed", reason: "No." } });
      expect(container.querySelectorAll('[data-tone="warning"]')).toHaveLength(1);
    });

    it("the button is described by it: whoever reaches the button hears what the file is", () => {
      setup({ simulated: true });
      const described = (downloadButton().getAttribute("aria-describedby") ?? "")
        .split(" ")
        .map((id) => document.getElementById(id)?.textContent ?? "")
        .join(" ");
      expect(described).toContain(exportSampleMessage());
    });

    it("says nothing of a sample when the backend is not simulated", () => {
      setup({ simulated: false });
      expect(screen.queryByText(exportSampleMessage())).toBeNull();
      expect(downloadButton().hasAttribute("aria-describedby")).toBe(false);
    });
  });

  describe("while the file is being downloaded (FR-065)", () => {
    it("shows the button busy, and a second press asks for nothing", async () => {
      const { user, onDownload } = setup({ download: { status: "in_progress" } });
      expect(downloadButton().getAttribute("aria-busy")).toBe("true");
      await user.click(downloadButton());
      expect(onDownload).not.toHaveBeenCalled();
    });

    it("keeps the button in place, with the same name", () => {
      const { rerender, props } = setup();
      const before = downloadButton();
      rerender(<ExportStep {...props} download={{ status: "in_progress" }} />);
      expect(downloadButton()).toBe(before);
      rerender(<ExportStep {...props} download={{ status: "idle" }} downloaded />);
      expect(downloadButton()).toBe(before);
      expect(downloadButton().hasAttribute("aria-busy")).toBe(false);
    });
  });

  describe("after a failed download (FR-059)", () => {
    const failed = { status: "failed", reason: "The file went astray on its way." } as const;

    it("shows the reason as an error that is announced", () => {
      setup({ download: failed });
      const alert = screen.getByRole("alert");
      expect(alert.textContent).toContain("The file went astray on its way.");
      expect(alert.getAttribute("data-tone")).toBe("error");
    });

    it("offers to load the map again, in the error itself, when the backend no longer has the map", async () => {
      const { user, onLoadMapAgain, onDownload } = setup({ download: { ...failed, loadMapAgain: true } });
      const again = screen.getByRole("button", { name: loadMapAgainLabel() });
      expect(screen.getByRole("alert").contains(again)).toBe(true);
      await user.click(again);
      expect(onLoadMapAgain).toHaveBeenCalledTimes(1);
      expect(onDownload).not.toHaveBeenCalled();
    });

    it("offers no other map for any other failure: the download is tried again", () => {
      setup({ download: failed });
      expect(screen.queryByRole("button", { name: loadMapAgainLabel() })).toBeNull();
    });

    it("leaves the button there, and it asks again", async () => {
      const { user, onDownload } = setup({ download: failed });
      await user.click(downloadButton());
      expect(onDownload).toHaveBeenCalledTimes(1);
    });

    it("does not say the file was downloaded", () => {
      setup({ download: failed });
      expect(screen.queryByText(downloadDoneMessage())).toBeNull();
    });

    it("says no more of it once the next attempt is under way", () => {
      const { rerender, props } = setup({ download: failed });
      rerender(<ExportStep {...props} download={{ status: "in_progress" }} />);
      expect(screen.queryByRole("alert")).toBeNull();
    });
  });

  describe("after a download that succeeded", () => {
    it("says so, politely, and the download can be repeated", async () => {
      const { user, onDownload } = setup({ downloaded: true });
      expect(screen.getByRole("status").textContent).toContain(downloadDoneMessage());
      await user.click(downloadButton());
      expect(onDownload).toHaveBeenCalledTimes(1);
    });

    it("has the place of that sentence there from the start, so that it is announced when it comes", () => {
      setup({ downloaded: false });
      expect(screen.getByRole("status").textContent).toBe("");
    });

    it("does not say so while another download is under way or has failed", () => {
      const { rerender, props } = setup({ downloaded: true, download: { status: "in_progress" } });
      expect(screen.getByRole("status").textContent).toBe("");
      rerender(<ExportStep {...props} download={{ status: "failed", reason: "No." }} />);
      expect(screen.getByRole("status").textContent).toBe("");
    });
  });

  describe("Trace again with another model", () => {
    it.each(["complete", "incomplete"] as const)("is offered after a %s trace, and asks once per press", async (state) => {
      const { user, onTraceAgain, onDownload } = setup({ state });
      await user.click(traceAgain());
      expect(onTraceAgain).toHaveBeenCalledTimes(1);
      expect(onDownload).not.toHaveBeenCalled();
    });

    it("is a secondary action, after the download", () => {
      setup();
      expect(traceAgain().getAttribute("data-variant")).toBe("secondary");
      expect(downloadButton().compareDocumentPosition(traceAgain()) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    });

    it("stays available while the file is being downloaded", async () => {
      const { user, onTraceAgain } = setup({ download: { status: "in_progress" } });
      await user.click(traceAgain());
      expect(onTraceAgain).toHaveBeenCalledTimes(1);
    });
  });

  describe("the step's summary (FR-003)", () => {
    it.each([
      ["nothing_to_export", false],
      ["running", false],
      ["complete", false],
      ["complete", true],
      ["incomplete", false],
      ["incomplete", true],
    ] as const)("is the export state in one line: %s, downloaded %s", (state, downloaded) => {
      expect(exportStepSummary(state, downloaded, { status: "idle" })).toBe(exportSummaryMessage(state, downloaded));
    });

    it.each([false, true])("reads \"Download failed\" while the error is shown, downloaded %s before or not", (downloaded) => {
      expect(exportStepSummary("complete", downloaded, { status: "failed", reason: "No." })).toBe("Download failed");
    });

    it("returns to what it read before once the error clears: the next attempt is under way, or it succeeded", () => {
      expect(exportStepSummary("complete", true, { status: "in_progress" })).toBe("Downloaded");
      expect(exportStepSummary("complete", true, { status: "idle" })).toBe("Downloaded");
      expect(exportStepSummary("complete", false, { status: "in_progress" })).toBe("Ready");
    });
  });
});
