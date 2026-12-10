import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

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

  it("renders no trailing part when it is given nothing", () => {
    const { container } = render(<MapHeader fileName="cave.png" width={10} height={10} />);
    expect(container.querySelectorAll("button")).toHaveLength(0);
  });
});
