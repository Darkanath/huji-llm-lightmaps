import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { MapView, type MapViewProps } from "./MapView";

// jsdom lays nothing out, so these check attributes, callbacks and words, never pixels.

const URL_OF_MAP = "blob:http://test/3f6c";
const REASON = "A trace is running. Cancel it to load another map.";
const INVITATION = "Drop to replace the map";

const file = (name: string): File => new File(["x"], name, { type: "image/webp" });

function setup(props: Partial<MapViewProps> = {}) {
  const onFile = vi.fn<(file: File) => void>();
  const onInvalidDrop = vi.fn<(problem: "too_many_files" | "not_a_file", count: number) => void>();
  const all: MapViewProps = {
    imageUrl: URL_OF_MAP,
    width: 1680,
    height: 1120,
    label: "crypt-entrance.webp",
    onFile,
    onInvalidDrop,
    ...props,
  };
  const view = render(<MapView {...all} />);
  const svg = screen.getByRole("img");
  const area = view.container.firstElementChild as HTMLElement;
  return { ...view, all, svg, area, onFile, onInvalidDrop };
}

/** Whether the handler called `preventDefault`: `fireEvent` answers false when it did. */
const prevented = (dispatched: boolean): boolean => !dispatched;

describe("MapView", () => {
  describe("the drawing", () => {
    it("is one svg in pixels of the original image, named by the label", () => {
      const { container, svg } = setup();
      expect(container.querySelectorAll("svg")).toHaveLength(1);
      expect(svg.tagName.toLowerCase()).toBe("svg");
      expect(svg.getAttribute("viewBox")).toBe("0 0 1680 1120");
      expect(svg.getAttribute("aria-label")).toBe("crypt-entrance.webp");
    });

    it("takes the viewBox from the size it is given", () => {
      const { svg } = setup({ width: 300, height: 900 });
      expect(svg.getAttribute("viewBox")).toBe("0 0 300 900");
    });

    it("is fitted whole into its area, keeping its proportions", () => {
      const { svg } = setup();
      expect(svg.getAttribute("preserveAspectRatio")).toBe("xMidYMid meet");
    });

    it("holds one image of the object URL at the full size", () => {
      const { svg } = setup();
      const images = svg.querySelectorAll("image");
      expect(images).toHaveLength(1);
      const image = images[0];
      expect(image?.getAttribute("href")).toBe(URL_OF_MAP);
      expect(image?.getAttribute("x")).toBe("0");
      expect(image?.getAttribute("y")).toBe("0");
      expect(image?.getAttribute("width")).toBe("1680");
      expect(image?.getAttribute("height")).toBe("1120");
    });

    it("after a crop shows the visible size, and the image keeps the size of the original (FR-027)", () => {
      const { svg } = setup({ width: 2000, height: 1500, visibleWidth: 1980, visibleHeight: 1452 });
      expect(svg.getAttribute("viewBox")).toBe("0 0 1980 1452");
      const image = svg.querySelector("image");
      expect(image?.getAttribute("href")).toBe(URL_OF_MAP);
      expect(image?.getAttribute("width")).toBe("2000");
      expect(image?.getAttribute("height")).toBe("1500");
    });

    it("draws nothing outside the visible area: the image and the layers are clipped to it", () => {
      const { svg } = setup({
        width: 2000,
        height: 1500,
        visibleWidth: 1980,
        visibleHeight: 1452,
        children: <rect data-testid="layer" />,
      });
      const clip = svg.querySelector("clipPath");
      const edge = clip?.querySelector("rect");
      expect(["x", "y", "width", "height"].map((name) => edge?.getAttribute(name))).toEqual([
        "0",
        "0",
        "1980",
        "1452",
      ]);
      const clipped = svg.querySelector("g[clip-path]");
      expect(clipped?.getAttribute("clip-path")).toBe(`url(#${clip?.id})`);
      expect(clipped?.contains(svg.querySelector("image"))).toBe(true);
      expect(clipped?.contains(screen.getByTestId("layer"))).toBe(true);
    });

    it("with no visible size given shows the whole image", () => {
      const { svg } = setup({ width: 300, height: 900 });
      expect(svg.getAttribute("viewBox")).toBe("0 0 300 900");
      const edge = svg.querySelector("clipPath rect");
      expect(edge?.getAttribute("width")).toBe("300");
      expect(edge?.getAttribute("height")).toBe("900");
    });

    it("draws the layers it is given inside the same svg, after the image", () => {
      const { svg } = setup({ children: <rect data-testid="layer" /> });
      const layer = screen.getByTestId("layer");
      expect(layer.closest("svg")).toBe(svg);
      const image = svg.querySelector("image");
      expect(image?.compareDocumentPosition(layer)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    });

    it("says nothing about dropping while nothing is dragged over it", () => {
      setup();
      expect(screen.queryByText(INVITATION)).toBeNull();
      expect(screen.getByRole("status").textContent).toBe("");
    });
  });

  describe("dropping a file", () => {
    it("passes exactly one file on", () => {
      const { area, onFile, onInvalidDrop } = setup();
      const dropped = file("other.webp");
      fireEvent.drop(area, { dataTransfer: { files: [dropped] } });
      expect(onFile).toHaveBeenCalledTimes(1);
      expect(onFile).toHaveBeenCalledWith(dropped);
      expect(onInvalidDrop).not.toHaveBeenCalled();
    });

    it("reports more than one file, with how many, and passes none on", () => {
      const { area, onFile, onInvalidDrop } = setup();
      fireEvent.drop(area, { dataTransfer: { files: [file("a.webp"), file("b.webp"), file("c.webp")] } });
      expect(onInvalidDrop).toHaveBeenCalledTimes(1);
      expect(onInvalidDrop).toHaveBeenCalledWith("too_many_files", 3);
      expect(onFile).not.toHaveBeenCalled();
    });

    it("reports a drop that is not a file", () => {
      const { area, onFile, onInvalidDrop } = setup();
      fireEvent.drop(area, { dataTransfer: { files: [], types: ["text/plain"] } });
      expect(onInvalidDrop).toHaveBeenCalledTimes(1);
      expect(onInvalidDrop).toHaveBeenCalledWith("not_a_file", 0);
      expect(onFile).not.toHaveBeenCalled();
    });

    it("keeps the browser from opening what is dragged or dropped", () => {
      const { area } = setup();
      expect(prevented(fireEvent.dragOver(area, { dataTransfer: { files: [] } }))).toBe(true);
      expect(prevented(fireEvent.drop(area, { dataTransfer: { files: [file("a.webp")] } }))).toBe(true);
    });

    it("says in words that a drop replaces the map, while something is dragged over it", () => {
      const { area } = setup();
      fireEvent.dragEnter(area, { dataTransfer: { types: ["Files"] } });
      expect(screen.getByText(INVITATION)).not.toBeNull();
      expect(area.getAttribute("data-dragging")).toBe("true");

      fireEvent.dragLeave(area);
      expect(screen.queryByText(INVITATION)).toBeNull();
      expect(area.hasAttribute("data-dragging")).toBe(false);
    });

    it("keeps the words while the drag moves over what is inside it", () => {
      const { area, svg } = setup();
      fireEvent.dragEnter(area, { dataTransfer: { types: ["Files"] } });
      fireEvent.dragEnter(svg, { dataTransfer: { types: ["Files"] } });
      fireEvent.dragLeave(area);
      expect(screen.getByText(INVITATION)).not.toBeNull();
    });

    it("takes the words away after the drop", () => {
      const { area } = setup();
      fireEvent.dragEnter(area, { dataTransfer: { types: ["Files"] } });
      fireEvent.drop(area, { dataTransfer: { files: [file("a.webp")] } });
      expect(screen.queryByText(INVITATION)).toBeNull();
    });
  });

  describe("while a trace is running", () => {
    it("passes no dropped file on, and shows the reason", () => {
      const { area, onFile, onInvalidDrop } = setup({ lockedReason: REASON });
      expect(screen.queryByText(REASON)).toBeNull();

      const dispatched = fireEvent.drop(area, { dataTransfer: { files: [file("other.webp")] } });

      expect(onFile).not.toHaveBeenCalled();
      expect(onInvalidDrop).not.toHaveBeenCalled();
      expect(prevented(dispatched)).toBe(true);
      expect(screen.getByText(REASON)).not.toBeNull();
    });

    it("reports nothing either when what is dropped is no file or several", () => {
      const { area, onFile, onInvalidDrop } = setup({ lockedReason: REASON });
      fireEvent.drop(area, { dataTransfer: { files: [] } });
      fireEvent.drop(area, { dataTransfer: { files: [file("a.webp"), file("b.webp")] } });
      expect(onFile).not.toHaveBeenCalled();
      expect(onInvalidDrop).not.toHaveBeenCalled();
      expect(screen.getByText(REASON)).not.toBeNull();
    });

    it("announces the reason politely", () => {
      const { area } = setup({ lockedReason: REASON });
      fireEvent.drop(area, { dataTransfer: { files: [file("other.webp")] } });
      expect(screen.getByRole("status").textContent).toBe(REASON);
    });

    it("shows the reason in place of the invitation while something is dragged over it", () => {
      const { area } = setup({ lockedReason: REASON });
      fireEvent.dragEnter(area, { dataTransfer: { types: ["Files"] } });
      expect(screen.getByText(REASON)).not.toBeNull();
      expect(screen.queryByText(INVITATION)).toBeNull();

      fireEvent.dragLeave(area);
      expect(screen.queryByText(REASON)).toBeNull();
    });

    it("keeps the reason after the drop until the next pointer action on the map area", () => {
      const { area, svg } = setup({ lockedReason: REASON });
      fireEvent.dragEnter(area, { dataTransfer: { types: ["Files"] } });
      fireEvent.drop(area, { dataTransfer: { files: [file("other.webp")] } });
      expect(screen.getByText(REASON)).not.toBeNull();

      fireEvent.pointerDown(svg);
      expect(screen.queryByText(REASON)).toBeNull();
    });

    it("keeps the reason after the drop until the next keyboard action on the map area", () => {
      const { area, svg } = setup({ lockedReason: REASON });
      fireEvent.drop(area, { dataTransfer: { files: [file("other.webp")] } });
      fireEvent.keyDown(svg, { key: "ArrowLeft" });
      expect(screen.queryByText(REASON)).toBeNull();
    });

    it("takes the reason away when the trace ends, and does not bring it back", () => {
      const { area, all, rerender, onFile } = setup({ lockedReason: REASON });
      fireEvent.drop(area, { dataTransfer: { files: [file("other.webp")] } });
      expect(screen.getByText(REASON)).not.toBeNull();

      rerender(<MapView {...all} lockedReason={undefined} />);
      expect(screen.queryByText(REASON)).toBeNull();

      rerender(<MapView {...all} lockedReason={REASON} />);
      expect(screen.queryByText(REASON)).toBeNull();
      expect(onFile).not.toHaveBeenCalled();
    });

    it("shows the new reason's absence when the reason changes", () => {
      const { area, all, rerender } = setup({ lockedReason: REASON });
      fireEvent.drop(area, { dataTransfer: { files: [file("other.webp")] } });
      rerender(<MapView {...all} lockedReason="Another reason." />);
      expect(screen.queryByText(REASON)).toBeNull();
      expect(screen.queryByText("Another reason.")).toBeNull();
    });

    it("passes a dropped file on again once it is no longer locked", () => {
      const { area, all, rerender, onFile } = setup({ lockedReason: REASON });
      rerender(<MapView {...all} lockedReason={undefined} />);
      const dropped = file("other.webp");
      fireEvent.drop(area, { dataTransfer: { files: [dropped] } });
      expect(onFile).toHaveBeenCalledWith(dropped);
    });
  });
});
