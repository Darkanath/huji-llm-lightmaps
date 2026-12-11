import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { ConfirmedGrid, Problem, Settings } from "../../contract/generated/api";
import { calculateGrid, exactFitSuggestions } from "../../grid/grid";
import { GridStep, gridStepSummary } from "./GridStep";
import type { GridStepProps } from "./GridStep";

// The Grid step (T071), with the worked examples of User Story 2: 2800 by 2100 at 40
// columns (an exact fit), 2000 by 1500 at 30 (a crop) and 1000 by 800 at 60 (refused). The
// step shows what it is given and calls the grid rule itself; every limit and count it
// states comes from the settings (SC-004).

const settings = (changes: Partial<Settings> = {}): Settings => ({
  contract_version: "1.0.0",
  simulated: true,
  accepted_formats: [{ id: "png", label: "PNG", media_type: "image/png", extensions: [".png"] }],
  max_image_dimension_px: 8192,
  max_file_size_bytes: 20971520,
  max_columns: 200,
  suggestion_count: 4,
  max_zoom_percent: 800,
  default_theme: "dark",
  default_show_tool_calls: true,
  providers: [],
  ...changes,
});

const confirmed = (changes: Partial<ConfirmedGrid> = {}): ConfirmedGrid => ({
  columns: 40,
  rows: 30,
  cell_size_px: 70,
  crop_right_px: 0,
  crop_bottom_px: 0,
  working_width_px: 2800,
  working_height_px: 2100,
  working_image_url: null,
  ...changes,
});

const LOCKED = "The grid cannot be changed while a trace is running.";

type Handlers = Pick<GridStepProps, "onColumnsChange" | "onCropConsentChange" | "onConfirm" | "onLoadMapAgain">;

/** The step on a 2800 by 2100 image with 40 columns typed, unless told otherwise. */
function show(changes: Partial<GridStepProps> = {}) {
  const handlers = {
    onColumnsChange: vi.fn<Handlers["onColumnsChange"]>(),
    onCropConsentChange: vi.fn<Handlers["onCropConsentChange"]>(),
    onConfirm: vi.fn<Handlers["onConfirm"]>(),
    onLoadMapAgain: vi.fn<Handlers["onLoadMapAgain"]>(),
  };
  const props: GridStepProps = {
    settings: settings(),
    width: 2800,
    height: 2100,
    proposal: { status: "none" },
    columnsInput: "40",
    cropConsent: false,
    grid: null,
    confirmation: { status: "idle" },
    ...handlers,
    ...changes,
  };
  render(<GridStep {...props} />);
  return handlers;
}

const columnsField = () => screen.getByRole("textbox", { name: "Columns" });
const confirmButton = () => screen.getByRole("button", { name: "Confirm grid" });
const suggestionGroup = () => screen.queryByRole("group", { name: "Sizes that fit this image exactly" });
const suggestionNames = () => {
  const group = suggestionGroup();
  return group === null ? [] : within(group).getAllByRole("button").map((pill) => pill.textContent);
};
/** The value of a read-only line, by its label. */
const lineValue = (label: string) => {
  const term = screen.queryByText(label, { selector: "dt" });
  return term === null ? null : (term.nextElementSibling?.textContent ?? null);
};
const descriptionOf = (element: HTMLElement) =>
  (element.getAttribute("aria-describedby") ?? "")
    .split(" ")
    .map((id) => document.getElementById(id)?.textContent ?? "")
    .join(" ");

describe("gridStepSummary (FR-003)", () => {
  const limits = { max_columns: 200 };

  it("is the confirmed grid, and that it is confirmed", () => {
    expect(
      gridStepSummary({ width: 2800, height: 2100, columnsInput: "40", grid: confirmed(), settings: limits }),
    ).toBe("40 × 30 · 70 px · confirmed");
  });

  it("is the grid the field gives, not confirmed, while none is confirmed", () => {
    expect(gridStepSummary({ width: 2800, height: 2100, columnsInput: "40", grid: null, settings: limits })).toBe(
      "40 × 30 · 70 px · not confirmed",
    );
    expect(gridStepSummary({ width: 2000, height: 1500, columnsInput: "30", grid: null, settings: limits })).toBe(
      "30 × 22 · 66 px · not confirmed",
    );
  });

  it("says only that no grid is confirmed when the field gives none", () => {
    for (const columnsInput of ["", "abc", "60"]) {
      expect(gridStepSummary({ width: 1000, height: 800, columnsInput, grid: null, settings: limits })).toBe(
        "Not confirmed",
      );
    }
    // Usable with one maximum, out of range with another.
    expect(
      gridStepSummary({ width: 2800, height: 2100, columnsInput: "40", grid: null, settings: { max_columns: 30 } }),
    ).toBe("Not confirmed");
  });

  it("is undefined with no map", () => {
    expect(
      gridStepSummary({ width: null, height: null, columnsInput: "", grid: null, settings: limits }),
    ).toBeUndefined();
  });
});

describe("the proposal (FR-020)", () => {
  it("shows Detected with what it means", () => {
    show({ proposal: { status: "available", source: "detected", columns: 40 } });
    screen.getByText("Detected");
    screen.getByText("from visible grid lines");
    expect(screen.queryByText("Estimated")).toBeNull();
  });

  it("shows Estimated with what it means", () => {
    show({ proposal: { status: "available", source: "estimated", columns: 40 } });
    screen.getByText("Estimated");
    screen.getByText("the image shows no grid, so this is a guess to check");
    expect(screen.queryByText("Detected")).toBeNull();
  });

  it("says plainly that there is no proposal, with the reason given, and leaves the field usable", () => {
    show({ proposal: { status: "not_available", reason: "The image is too dark to read." }, columnsInput: "" });
    screen.getByText("No proposal available. Enter the number of columns yourself.");
    screen.getByText("The image is too dark to read.");
    expect(columnsField().getAttribute("aria-disabled")).toBeNull();
  });

  it("shows progress while the proposal is awaited (FR-065), with the field usable", async () => {
    const user = userEvent.setup();
    const { onColumnsChange } = show({ proposal: { status: "waiting" }, columnsInput: "" });
    screen.getByRole("progressbar", { name: "Looking for a grid in the image" });
    await user.type(columnsField(), "4");
    expect(onColumnsChange).toHaveBeenCalledWith("4");
  });

  it("offers to load the map again when the proposal failed because the backend no longer has the map", async () => {
    const user = userEvent.setup();
    const { onLoadMapAgain, onConfirm } = show({ proposal: { status: "failed", loadMapAgain: true }, columnsInput: "" });
    screen.getByText("The backend no longer has this map. Load the map again.");
    // In place of the generic failure, which would send the user to a field that cannot help.
    expect(screen.queryByText(/could not be fetched/)).toBeNull();
    const again = screen.getAllByRole("button", { name: "Load the map again" });
    expect(again).toHaveLength(1);
    await user.click(again[0] as HTMLElement);
    expect(onLoadMapAgain).toHaveBeenCalledTimes(1);
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it("offers it by keyboard", async () => {
    const user = userEvent.setup();
    const { onLoadMapAgain } = show({ proposal: { status: "failed", loadMapAgain: true }, columnsInput: "" });
    screen.getByRole("button", { name: "Load the map again" }).focus();
    await user.keyboard("{Enter}");
    expect(onLoadMapAgain).toHaveBeenCalledTimes(1);
  });

  it("offers it once when the confirmation was then refused for the same reason", () => {
    show({
      proposal: { status: "failed", loadMapAgain: true },
      confirmation: { status: "refused", problem: { kind: "map_not_found", message: "Gone." } },
    });
    expect(screen.getAllByRole("button", { name: "Load the map again" })).toHaveLength(1);
  });

  it("states a proposal that failed without blocking the field", async () => {
    const user = userEvent.setup();
    const { onColumnsChange } = show({ proposal: { status: "failed" }, columnsInput: "" });
    screen.getByText("The grid proposal could not be fetched. Enter the number of columns yourself.");
    expect(screen.queryByRole("button", { name: "Load the map again" })).toBeNull();
    await user.type(columnsField(), "7");
    expect(onColumnsChange).toHaveBeenCalledWith("7");
  });

  it("shows nothing about a proposal when none was asked for", () => {
    show({ proposal: { status: "none" } });
    expect(screen.queryByText("Detected")).toBeNull();
    expect(screen.queryByRole("progressbar")).toBeNull();
    expect(screen.queryByText(/proposal/i)).toBeNull();
  });
});

describe("the columns field (FR-021, FR-031)", () => {
  it("shows the text it is given and offers no control for rows, cell size or offset", () => {
    show({ columnsInput: "35", proposal: { status: "available", source: "detected", columns: 40 } });
    expect(columnsField()).toHaveProperty("value", "35");
    expect(screen.getAllByRole("textbox")).toHaveLength(1);
  });

  it("reports every change as the whole text", async () => {
    const user = userEvent.setup();
    const { onColumnsChange } = show({ columnsInput: "4" });
    await user.type(columnsField(), "0");
    expect(onColumnsChange).toHaveBeenCalledExactlyOnceWith("40");
  });
});

describe("2800 by 2100 at 40 columns (acceptance cases 2 and 3)", () => {
  it("shows 30 rows and a cell of 70 pixels as read-only lines, and that the grid fills the image", () => {
    show();
    expect(lineValue("Rows")).toBe("30");
    expect(lineValue("Cell size")).toBe("70 px");
    screen.getByText("This grid fills the image exactly. No cropping is needed.");
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("offers the exact fits the grid rule gives, nearest first, never the current value", () => {
    show();
    const expected = exactFitSuggestions(2800, 2100, 40, 200, 4).map((fit) => `${fit.columns} × ${fit.rows}`);
    expect(expected).toEqual(["28 × 21", "56 × 42", "20 × 15", "16 × 12"]);
    expect(suggestionNames()).toEqual(expected);
    expect(suggestionNames()).not.toContain("40 × 30");
  });

  it("offers 40 by 30 and 28 by 21 when another value is in the field", () => {
    show({ columnsInput: "35" });
    expect(suggestionNames()).toContain("40 × 30");
    expect(suggestionNames()).toContain("28 × 21");
  });

  it("offers the smallest first while the field holds no number", () => {
    show({ columnsInput: "" });
    expect(suggestionNames()).toEqual(["4 × 3", "8 × 6", "16 × 12", "20 × 15"]);
  });

  it("sets the field from a suggestion, by keyboard, and moves to the field", async () => {
    const user = userEvent.setup();
    const { onColumnsChange } = show();
    const pill = screen.getByRole("button", { name: "28 × 21" });
    pill.focus();
    await user.keyboard("{Enter}");
    expect(onColumnsChange).toHaveBeenCalledExactlyOnceWith("28");
    expect(document.activeElement).toBe(columnsField());
  });

  it("offers as many as the settings say, within the configured maximum (SC-004)", () => {
    show({ settings: settings({ suggestion_count: 2 }) });
    expect(suggestionNames()).toEqual(["28 × 21", "56 × 42"]);
  });

  it("offers others with another maximum", () => {
    show({ settings: settings({ max_columns: 50, suggestion_count: 6 }) });
    expect(suggestionNames()).toEqual(
      exactFitSuggestions(2800, 2100, 40, 50, 6).map((fit) => `${fit.columns} × ${fit.rows}`),
    );
    expect(suggestionNames()).not.toContain("56 × 42");
  });

  it("shows no suggestions row when there are none", () => {
    show({ width: 1009, height: 997, columnsInput: "" });
    expect(exactFitSuggestions(1009, 997, 0, 200, 4)).toEqual([]);
    expect(suggestionGroup()).toBeNull();
    expect(screen.queryByText("Sizes that fit this image exactly")).toBeNull();
  });

  it("confirms by keyboard", async () => {
    const user = userEvent.setup();
    const { onConfirm } = show();
    expect(confirmButton().getAttribute("aria-disabled")).toBeNull();
    confirmButton().focus();
    await user.keyboard("{Enter}");
    expect(onConfirm).toHaveBeenCalledOnce();
  });
});

describe("2000 by 1500 at 30 columns (acceptance cases 4 to 6)", () => {
  const crop = { width: 2000, height: 1500, columnsInput: "30" };

  it("shows a cell of 66 pixels and 22 rows, and offers the crop in the specification's words", () => {
    show(crop);
    expect(lineValue("Cell size")).toBe("66 px");
    expect(lineValue("Rows")).toBe("22");
    screen.getByText(/20 pixels from the right edge and 48 pixels from the bottom edge/);
    screen.getByText(
      "This grid does not fill the image. Confirming it removes 20 pixels from the right edge and 48 pixels from the bottom edge, leaving an image of 1,980 × 1,452 px. Your file is not changed.",
    );
    expect(screen.queryByText(/fills the image exactly/)).toBeNull();
  });

  it("names only the edge that loses pixels", () => {
    // 1000 by 800 at 62 columns: a cell of 16, 8 pixels left on the right, none at the bottom.
    show({ width: 1000, height: 800, columnsInput: "62" });
    expect(calculateGrid(1000, 800, 62, 200)).toMatchObject({ crop_right_px: 8, crop_bottom_px: 0 });
    screen.getByText(/Confirming it removes 8 pixels from the right edge, leaving an image of 992 × 800 px/);
    expect(screen.queryByText(/bottom edge/)).toBeNull();
  });

  it("cannot be confirmed without consent, and says why", async () => {
    const user = userEvent.setup();
    const { onConfirm } = show(crop);
    const consent = screen.getByRole("checkbox", { name: "Crop the image to fit this grid" });
    expect(consent).toHaveProperty("checked", false);
    expect(confirmButton().getAttribute("aria-disabled")).toBe("true");
    expect(descriptionOf(confirmButton())).toContain("Tick the box above to accept the crop first.");
    await user.click(confirmButton());
    confirmButton().focus();
    await user.keyboard("{Enter}");
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it("reports consent given and withdrawn, by keyboard", async () => {
    const user = userEvent.setup();
    const given = show(crop);
    screen.getByRole("checkbox").focus();
    await user.keyboard(" ");
    expect(given.onCropConsentChange).toHaveBeenCalledExactlyOnceWith(true);
  });

  it("reports consent withdrawn", async () => {
    const user = userEvent.setup();
    const withdrawn = show({ ...crop, cropConsent: true });
    expect(screen.getByRole("checkbox")).toHaveProperty("checked", true);
    await user.click(screen.getByRole("checkbox"));
    expect(withdrawn.onCropConsentChange).toHaveBeenCalledExactlyOnceWith(false);
  });

  it("can be confirmed once the crop is consented", async () => {
    const user = userEvent.setup();
    const { onConfirm } = show({ ...crop, cropConsent: true });
    expect(confirmButton().getAttribute("aria-disabled")).toBeNull();
    await user.click(confirmButton());
    expect(onConfirm).toHaveBeenCalledOnce();
  });
});

describe("1000 by 800 at 60 columns (acceptance case 7)", () => {
  const refused = { width: 1000, height: 800, columnsInput: "60" };

  it("refuses the value with the reason and no rows, cell size, crop offer or fit", () => {
    show(refused);
    expect(calculateGrid(1000, 800, 60, 200)).toEqual({ usable: false, kind: "crop_too_large", nearest_columns: 58 });
    const message = screen.getByRole("status");
    within(message).getByText("This number of columns cannot be used");
    within(message).getByText(
      "This number of columns would cut a whole cell or more off an edge of the image. The nearest that fits is 58 columns.",
    );
    expect(message.getAttribute("data-tone")).toBe("error");
    expect(lineValue("Rows")).toBeNull();
    expect(lineValue("Cell size")).toBeNull();
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(screen.queryByText(/fills the image exactly/)).toBeNull();
  });

  it("offers the nearest usable value in one click, which sets the field", async () => {
    const user = userEvent.setup();
    const { onColumnsChange } = show(refused);
    const use = screen.getByRole("button", { name: "Use 58" });
    use.focus();
    await user.keyboard("{Enter}");
    expect(onColumnsChange).toHaveBeenCalledExactlyOnceWith("58");
    expect(document.activeElement).toBe(columnsField());
  });

  it("cannot be confirmed, and says why", async () => {
    const user = userEvent.setup();
    const { onConfirm } = show(refused);
    expect(confirmButton().getAttribute("aria-disabled")).toBe("true");
    expect(descriptionOf(confirmButton())).toContain("Enter a number of columns that can be used first.");
    await user.click(confirmButton());
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it("offers no value when none is usable", () => {
    // Seven pixels by one, at most five columns: none leaves a complete row and a small crop.
    show({ width: 7, height: 1, columnsInput: "5", settings: settings({ max_columns: 5 }) });
    expect(calculateGrid(7, 1, 5, 5)).toEqual({ usable: false, kind: "crop_too_large", nearest_columns: null });
    within(screen.getByRole("status")).getByText(/No number of columns close to it fits this image\./);
    expect(screen.queryByRole("button", { name: /^Use / })).toBeNull();
  });
});

describe("a value outside the permitted range (acceptance case 11)", () => {
  it.each(["abc", "2.5", "0", "-3", "201"])("refuses “%s” and states the range from the settings", (text) => {
    const { onConfirm } = show({ columnsInput: text });
    within(screen.getByRole("status")).getByText("Enter a whole number of columns from 1 to 200.");
    expect(screen.queryByRole("button", { name: /^Use / })).toBeNull();
    expect(lineValue("Rows")).toBeNull();
    expect(confirmButton().getAttribute("aria-disabled")).toBe("true");
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it("states another range with other settings (SC-004)", () => {
    show({ columnsInput: "61", settings: settings({ max_columns: 60 }) });
    within(screen.getByRole("status")).getByText("Enter a whole number of columns from 1 to 60.");
  });

  it("accepts with a larger maximum what a smaller one refuses", () => {
    show({ columnsInput: "400", settings: settings({ max_columns: 1200 }) });
    expect(screen.queryByRole("status")).toBeNull();
    expect(lineValue("Rows")).toBe("300");
    expect(lineValue("Cell size")).toBe("7 px");
  });

  it("says the other reasons of the rule", () => {
    show({ width: 100, height: 80, columnsInput: "150" });
    within(screen.getByRole("status")).getByText(
      "With this many columns a cell would be smaller than one pixel. Enter fewer columns.",
    );
  });

  it("treats an empty field as no value and no error", () => {
    show({ columnsInput: "" });
    expect(screen.queryByRole("status")).toBeNull();
    expect(lineValue("Rows")).toBeNull();
    expect(confirmButton().getAttribute("aria-disabled")).toBe("true");
    expect(descriptionOf(confirmButton())).toContain("Enter a number of columns first.");
  });
});

describe("confirming (FR-030, FR-065)", () => {
  it("is busy while the answer is awaited, and does not confirm twice", async () => {
    const user = userEvent.setup();
    const { onConfirm } = show({ confirmation: { status: "confirming" } });
    expect(confirmButton().getAttribute("aria-busy")).toBe("true");
    await user.click(confirmButton());
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it("shows a refusal of the backend under the field, in the screen's own words", () => {
    const problem: Problem = {
      kind: "columns_out_of_range",
      message: "TEXT WRITTEN BY THE BACKEND",
      limit: { name: "max_columns", value: 30 },
    };
    show({ confirmation: { status: "refused", problem } });
    expect(columnsField().getAttribute("aria-invalid")).toBe("true");
    expect(descriptionOf(columnsField())).toContain("Enter a whole number of columns, no more than 30.");
    expect(screen.queryByText("TEXT WRITTEN BY THE BACKEND")).toBeNull();
    expect(screen.queryByRole("button", { name: /^Use / })).toBeNull();
  });

  it("offers the nearest value a refusal of the backend carries, in one click", async () => {
    const user = userEvent.setup();
    const problem: Problem = { kind: "crop_too_large", message: "No.", nearest_columns: 35 };
    const { onColumnsChange } = show({ confirmation: { status: "refused", problem } });
    expect(descriptionOf(columnsField())).toContain("The nearest that fits is 35 columns.");
    await user.click(screen.getByRole("button", { name: "Use 35" }));
    expect(onColumnsChange).toHaveBeenCalledExactlyOnceWith("35");
  });

  it("offers to load the map again when the backend no longer has it, in one click (plan.md, \"Failures\")", async () => {
    const user = userEvent.setup();
    const problem: Problem = { kind: "map_not_found", message: "Gone." };
    const { onLoadMapAgain, onConfirm } = show({ confirmation: { status: "refused", problem } });
    expect(descriptionOf(columnsField())).toContain("The backend no longer has this map. Load the map again.");
    await user.click(screen.getByRole("button", { name: "Load the map again" }));
    expect(onLoadMapAgain).toHaveBeenCalledTimes(1);
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it("offers no other map for any other refusal, or with none", () => {
    show({ confirmation: { status: "refused", problem: { kind: "crop_too_large", message: "No.", nearest_columns: 35 } } });
    expect(screen.queryByRole("button", { name: "Load the map again" })).toBeNull();
  });

  it("shows the backend's own words for a kind the screen does not know", () => {
    show({ confirmation: { status: "refused", problem: { kind: "something_new", message: "Not today." } } });
    expect(descriptionOf(columnsField())).toContain("Not today.");
  });
});

describe("a confirmed grid (FR-030, FR-033)", () => {
  it("says so with a mark and words, states the grid, and offers nothing left to confirm", () => {
    show({ grid: confirmed() });
    const state = screen.getByTestId("grid-confirmed");
    within(state).getByText("Confirmed");
    expect(state.querySelector("svg[data-shape='check']")).not.toBeNull();
    within(state).getByText("40 × 30 cells of 70 px.");
    expect(screen.queryByRole("button", { name: "Confirm grid" })).toBeNull();
    expect(lineValue("Rows")).toBe("30");
    expect(lineValue("Cell size")).toBe("70 px");
  });

  it("states the cropped size, with the backend's numbers, and asks for no consent again", () => {
    show({
      width: 2000,
      height: 1500,
      columnsInput: "30",
      cropConsent: true,
      grid: confirmed({
        columns: 30,
        rows: 22,
        cell_size_px: 66,
        crop_right_px: 20,
        crop_bottom_px: 48,
        working_width_px: 1980,
        working_height_px: 1452,
        working_image_url: "/working.png",
      }),
    });
    screen.getByText("30 × 22 cells of 66 px. The image was cropped to 1,980 × 1,452 px; your file is not changed.");
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(lineValue("Rows")).toBe("22");
  });

  it("is shown as not confirmed again once the grid is no longer given", () => {
    show({ grid: null });
    expect(screen.queryByTestId("grid-confirmed")).toBeNull();
    confirmButton();
  });

  it("still lets the field and the suggestions change the grid, and says what that does", async () => {
    const user = userEvent.setup();
    const { onColumnsChange } = show({ grid: confirmed() });
    screen.getByText("Changing a confirmed grid clears the trace, since wall positions depend on it.");
    await user.click(screen.getByRole("button", { name: "28 × 21" }));
    expect(onColumnsChange).toHaveBeenCalledExactlyOnceWith("28");
  });
});

describe("while a trace runs (FR-034)", () => {
  it("makes the field and the suggestions unavailable, with the reason", async () => {
    const user = userEvent.setup();
    const { onColumnsChange } = show({ grid: confirmed(), lockedReason: LOCKED });

    expect(columnsField().getAttribute("aria-disabled")).toBe("true");
    expect(descriptionOf(columnsField())).toContain(LOCKED);
    await user.type(columnsField(), "1");

    const pill = screen.getByRole("button", { name: "28 × 21" });
    expect(pill.getAttribute("aria-disabled")).toBe("true");
    expect(descriptionOf(pill)).toContain(LOCKED);
    await user.click(pill);
    pill.focus();
    await user.keyboard("{Enter}");

    expect(onColumnsChange).not.toHaveBeenCalled();
  });

  it("makes the consent and Confirm grid unavailable, with the reason", async () => {
    const user = userEvent.setup();
    const handlers = show({ width: 2000, height: 1500, columnsInput: "30", cropConsent: true, lockedReason: LOCKED });

    const consent = screen.getByRole("checkbox");
    expect(consent.getAttribute("aria-disabled")).toBe("true");
    expect(descriptionOf(consent)).toContain(LOCKED);
    await user.click(consent);
    expect(handlers.onCropConsentChange).not.toHaveBeenCalled();

    expect(confirmButton().getAttribute("aria-disabled")).toBe("true");
    expect(descriptionOf(confirmButton())).toContain(LOCKED);
    await user.click(confirmButton());
    expect(handlers.onConfirm).not.toHaveBeenCalled();
  });

  it("makes the one-click nearest value unavailable too", async () => {
    const user = userEvent.setup();
    const { onColumnsChange } = show({ width: 1000, height: 800, columnsInput: "60", lockedReason: LOCKED });
    const use = screen.getByRole("button", { name: "Use 58" });
    expect(use.getAttribute("aria-disabled")).toBe("true");
    await user.click(use);
    expect(onColumnsChange).not.toHaveBeenCalled();
  });
});
