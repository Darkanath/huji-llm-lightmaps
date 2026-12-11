import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { MapHeader } from "./MapHeader";

// The map header's name and size (T065, FR-008): the file name, in full for assistive
// technology and as a title when it is cut short, the size in pixels with thousands
// separators, and a place at the right for the controls of later tasks.

describe("MapHeader", () => {
  it("shows the file name and the size in pixels", () => {
    render(<MapHeader fileName="cave.png" width={2800} height={2100} />);

    screen.getByText("cave.png");
    screen.getByText("2,800 × 2,100 px");
  });

  it("shows the size it is given, whatever it is", () => {
    const { rerender } = render(<MapHeader fileName="cave.png" width={640} height={480} />);
    screen.getByText("640 × 480 px");

    // After a crop the working size is passed.
    rerender(<MapHeader fileName="cave.png" width={12000} height={1960} />);
    screen.getByText("12,000 × 1,960 px");
  });

  it("keeps the whole of a long name in the text and as a title, though it is shown cut short", () => {
    const long = "the-very-long-name-of-a-dungeon-map-exported-from-somewhere-final-v12.png";
    render(<MapHeader fileName={long} width={10} height={10} />);

    const name = screen.getByText(long);
    expect(name.getAttribute("title")).toBe(long);
  });

  it("holds what it is given at the right, after the name and the size", () => {
    render(
      <MapHeader fileName="cave.png" width={10} height={10}>
        <button type="button">Zoom in</button>
      </MapHeader>,
    );

    const size = screen.getByText("10 × 10 px");
    const control = screen.getByRole("button", { name: "Zoom in" });
    expect(size.compareDocumentPosition(control) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("shows the grid as columns by rows with the cell size, after the name and the size (FR-008)", () => {
    render(
      <MapHeader fileName="cave.png" width={1680} height={1120} grid={{ columns: 12, rows: 8, cell_size_px: 140 }} />,
    );

    const size = screen.getByText("1,680 × 1,120 px");
    const grid = screen.getByText("12 × 8 cells · 140 px");
    expect(size.compareDocumentPosition(grid) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("follows the grid it is given, and says nothing of a grid when there is none", () => {
    const { rerender } = render(
      <MapHeader fileName="cave.png" width={2800} height={2100} grid={{ columns: 40, rows: 30, cell_size_px: 70 }} />,
    );
    screen.getByText("40 × 30 cells · 70 px");

    rerender(
      <MapHeader fileName="cave.png" width={2800} height={2100} grid={{ columns: 28, rows: 21, cell_size_px: 100 }} />,
    );
    screen.getByText("28 × 21 cells · 100 px");
    expect(screen.queryByText("40 × 30 cells · 70 px")).toBeNull();

    rerender(<MapHeader fileName="cave.png" width={2800} height={2100} grid={null} />);
    expect(screen.queryByText(/cells/)).toBeNull();
  });

  it("keeps each detail together with the dot before it, so that neither is ever parted from the other", () => {
    render(
      <MapHeader fileName="cave.png" width={1680} height={1120} grid={{ columns: 12, rows: 8, cell_size_px: 140 }} />,
    );

    for (const text of ["1,680 × 1,120 px", "12 × 8 cells · 140 px"]) {
      const detail = screen.getByText(text).parentElement;
      expect(detail?.textContent).toBe(`·${text}`);
      expect(detail?.firstElementChild?.getAttribute("aria-hidden")).toBe("true");
    }
  });

  it("holds the grid switch at the right, before the other controls, showing what it is given", () => {
    const { rerender } = render(
      <MapHeader fileName="cave.png" width={10} height={10} gridShown onGridShownChange={() => undefined}>
        <button type="button">Zoom in</button>
      </MapHeader>,
    );

    const control = screen.getByRole("switch", { name: "Grid" }) as HTMLInputElement;
    expect(control.checked).toBe(true);
    const size = screen.getByText("10 × 10 px");
    const zoom = screen.getByRole("button", { name: "Zoom in" });
    expect(size.compareDocumentPosition(control) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(control.compareDocumentPosition(zoom) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

    rerender(<MapHeader fileName="cave.png" width={10} height={10} gridShown={false} onGridShownChange={() => undefined} />);
    expect(control.checked).toBe(false);
  });

  it("the grid switch is operated with the keyboard and reports what was asked for", async () => {
    const user = userEvent.setup();
    const onGridShownChange = vi.fn<(shown: boolean) => void>();
    render(<MapHeader fileName="cave.png" width={10} height={10} gridShown onGridShownChange={onGridShownChange} />);

    await user.tab();
    expect(document.activeElement).toBe(screen.getByRole("switch", { name: "Grid" }));
    await user.keyboard(" ");
    expect(onGridShownChange.mock.calls).toEqual([[false]]);
  });

  it("has no grid switch when nothing listens to it", () => {
    render(<MapHeader fileName="cave.png" width={10} height={10} />);
    expect(screen.queryByRole("switch")).toBeNull();
  });

  it("renders no trailing part when it is given nothing", () => {
    const { container } = render(<MapHeader fileName="cave.png" width={10} height={10} />);
    expect(container.querySelectorAll("button")).toHaveLength(0);
  });
});
