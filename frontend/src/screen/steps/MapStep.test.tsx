import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { MapDetails, Problem, Settings } from "../../contract/generated/api";
import type { LoadedMap, UploadState } from "../../workspace/state";
import { MapStep, mapStepSummary } from "./MapStep";

// The Map step (T065): what it says with no map and with one (FR-003, FR-012), Replace
// image through a real file picker, a rejection shown in the step while a map is loaded
// (FR-014, FR-015), and Replace image unavailable with the reason while a trace runs
// (FR-019). Every limit and format shown comes from the settings (SC-004).

const settings = (changes: Partial<Settings> = {}): Settings => ({
  contract_version: "1.0.0",
  simulated: true,
  accepted_formats: [
    { id: "png", label: "PNG", media_type: "image/png", extensions: [".png"] },
    { id: "jpeg", label: "JPG", media_type: "image/jpeg", extensions: [".jpg", ".jpeg"] },
  ],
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

const loaded = (details: Partial<MapDetails> = {}, bytes = 2202010): LoadedMap => ({
  file: new File([new Uint8Array(bytes)], "cave.png", { type: "image/png" }),
  objectUrl: "blob:cave",
  details: { map_id: "m1", file_name: "cave.png", width_px: 2800, height_px: 2100, format: "png", ...details },
});

const idle: UploadState = { status: "idle" };

const tooLarge: Problem = {
  kind: "file_too_large",
  message: "The file is too large.",
  limit: { name: "max_file_size_bytes", value: 20971520 },
};

afterEach(() => {
  vi.restoreAllMocks();
});

describe("mapStepSummary", () => {
  it("is the file name alone, in two parts so that its ending can stay in view (FR-003)", () => {
    expect(mapStepSummary(loaded({ file_name: "crypt-entrance.png" }))).toEqual({
      start: "crypt-entr",
      end: "ance.png",
    });
    expect(mapStepSummary(loaded({ file_name: "inn.jpg", width_px: 640, height_px: 480 }))).toEqual({
      start: "",
      end: "inn.jpg",
    });
  });

  it("is undefined with no map", () => {
    expect(mapStepSummary(null)).toBeUndefined();
  });
});

describe("MapStep with no map", () => {
  it("says to drop or choose an image in the map area, and states the limits", () => {
    render(<MapStep settings={settings()} map={null} upload={idle} onFile={vi.fn()} />);

    screen.getByText(/drop an image on the map area, or choose one there/i);
    screen.getByText("Use PNG or JPG. The longest side may be up to 8,192 px and the file up to 20 MB.");
    expect(screen.queryByRole("button", { name: "Replace image" })).toBeNull();
  });

  it("states other limits with other settings (SC-004)", () => {
    render(
      <MapStep
        settings={settings({
          accepted_formats: [
            { id: "a", label: "TIFF", media_type: "image/tiff", extensions: [".tif"] },
            { id: "b", label: "BMP", media_type: "image/bmp", extensions: [".bmp"] },
            { id: "c", label: "GIF", media_type: "image/gif", extensions: [".gif"] },
          ],
          max_image_dimension_px: 1000,
          max_file_size_bytes: 1572864,
        })}
        map={null}
        upload={idle}
        onFile={vi.fn()}
      />,
    );

    screen.getByText("Use TIFF, BMP, or GIF. The longest side may be up to 1,000 px and the file up to 1.5 MB.");
  });

  it("leaves a rejection to the drop zone", () => {
    render(
      <MapStep
        settings={settings()}
        map={null}
        upload={{ status: "rejected", fileName: "huge.png", problem: tooLarge }}
        onFile={vi.fn()}
      />,
    );

    expect(screen.queryByText(/huge\.png/)).toBeNull();
  });
});

describe("MapStep with a map", () => {
  it("shows the file name, the format's configured label, the sizes and the limits", () => {
    render(<MapStep settings={settings()} map={loaded()} upload={idle} onFile={vi.fn()} />);

    screen.getByText("cave.png");
    screen.getByText("PNG · 2,800 × 2,100 px · 2.1 MB");
    screen.getByText("Use PNG or JPG. The longest side may be up to 8,192 px and the file up to 20 MB.");
    screen.getByRole("button", { name: "Replace image" });
  });

  it("shows the label the configuration gives the format, and none for a format it does not list", () => {
    const renamed = settings({
      accepted_formats: [{ id: "png", label: "Portable", media_type: "image/png", extensions: [".png"] }],
    });
    const { rerender } = render(<MapStep settings={renamed} map={loaded()} upload={idle} onFile={vi.fn()} />);
    screen.getByText("Portable · 2,800 × 2,100 px · 2.1 MB");

    rerender(<MapStep settings={renamed} map={loaded({ format: "other" })} upload={idle} onFile={vi.fn()} />);
    screen.getByText("2,800 × 2,100 px · 2.1 MB");
  });

  it("builds the picker's filter from each format's media type and extensions", () => {
    const { container, rerender } = render(
      <MapStep settings={settings()} map={loaded()} upload={idle} onFile={vi.fn()} />,
    );
    const input = container.querySelector('input[type="file"]');
    expect(input?.getAttribute("accept")).toBe("image/png,.png,image/jpeg,.jpg,.jpeg");
    expect(input?.hasAttribute("multiple")).toBe(false);

    rerender(
      <MapStep
        settings={settings({
          accepted_formats: [{ id: "a", label: "TIFF", media_type: "image/tiff", extensions: [".tif", ".tiff"] }],
        })}
        map={loaded()}
        upload={idle}
        onFile={vi.fn()}
      />,
    );
    expect(container.querySelector('input[type="file"]')?.getAttribute("accept")).toBe("image/tiff,.tif,.tiff");
  });

  it("opens the file picker from the keyboard: Tab to Replace image, then Enter", async () => {
    const user = userEvent.setup();
    const open = vi.spyOn(HTMLInputElement.prototype, "click").mockImplementation(() => undefined);
    render(<MapStep settings={settings()} map={loaded()} upload={idle} onFile={vi.fn()} />);

    await user.tab();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Replace image" }));
    await user.keyboard("{Enter}");

    expect(open).toHaveBeenCalledTimes(1);
    // The picker itself is not a second stop: the button is the control.
    await user.tab();
    expect(document.activeElement).toBe(document.body);
  });

  it("passes the chosen file on, and the same file again when it is chosen twice", async () => {
    const user = userEvent.setup();
    const onFile = vi.fn();
    const { container } = render(<MapStep settings={settings()} map={loaded()} upload={idle} onFile={onFile} />);
    const input = container.querySelector<HTMLInputElement>('input[type="file"]');
    if (input === null) throw new Error("no file input");
    const file = new File(["x"], "next.png", { type: "image/png" });

    await user.upload(input, file);
    expect(onFile).toHaveBeenCalledTimes(1);
    expect(onFile).toHaveBeenLastCalledWith(file);
    // Emptied after each choice, so that choosing the same file again is a change.
    expect(input.value).toBe("");

    await user.upload(input, file);
    expect(onFile).toHaveBeenCalledTimes(2);
    expect(onFile).toHaveBeenLastCalledWith(file);
  });

  it("shows a rejection in the step, naming the file and the limit, with the map kept", () => {
    render(
      <MapStep
        settings={settings()}
        map={loaded()}
        upload={{ status: "rejected", fileName: "huge.png", problem: tooLarge }}
        onFile={vi.fn()}
      />,
    );

    const alert = screen.getByRole("alert");
    expect(alert.textContent).toContain("“huge.png” is too large. The largest file accepted is 20 MB.");
    expect(alert.textContent).toContain("cave.png");
    // The loaded map is still described, and can still be replaced.
    screen.getByText("PNG · 2,800 × 2,100 px · 2.1 MB");
    expect(screen.getByRole("button", { name: "Replace image" }).hasAttribute("aria-disabled")).toBe(false);
  });

  it("shows the backend's own message for a refusal of a kind it does not know", () => {
    render(
      <MapStep
        settings={settings()}
        map={loaded()}
        upload={{ status: "rejected", fileName: "odd.png", problem: { kind: "new_kind", message: "Said by the backend." } }}
        onFile={vi.fn()}
      />,
    );

    expect(screen.getByRole("alert").textContent).toContain("Said by the backend.");
  });

  it("shows progress and a busy button while a file is being sent, and opens no picker", async () => {
    const user = userEvent.setup();
    const open = vi.spyOn(HTMLInputElement.prototype, "click").mockImplementation(() => undefined);
    render(
      <MapStep
        settings={settings()}
        map={loaded()}
        upload={{ status: "sending", fileName: "next.png" }}
        onFile={vi.fn()}
      />,
    );

    screen.getByRole("progressbar", { name: "Sending next.png" });
    const button = screen.getByRole("button", { name: "Replace image" });
    expect(button.getAttribute("aria-busy")).toBe("true");

    await user.tab();
    await user.keyboard("{Enter}");
    expect(open).not.toHaveBeenCalled();
  });

  it("makes Replace image unavailable with the reason while a trace runs (FR-019)", async () => {
    const user = userEvent.setup();
    const open = vi.spyOn(HTMLInputElement.prototype, "click").mockImplementation(() => undefined);
    const onFile = vi.fn();
    const { container } = render(
      <MapStep
        settings={settings()}
        map={loaded()}
        upload={idle}
        onFile={onFile}
        lockedReason="A trace is running. Cancel it to replace the image."
      />,
    );

    const button = screen.getByRole("button", { name: "Replace image" });
    expect(button.getAttribute("aria-disabled")).toBe("true");
    const reason = screen.getByText("A trace is running. Cancel it to replace the image.");
    expect(button.getAttribute("aria-describedby")).toBe(reason.id);

    // Still reachable, so the reason can be read; activating it opens nothing.
    await user.tab();
    expect(document.activeElement).toBe(button);
    await user.keyboard("{Enter}");
    await user.keyboard(" ");
    expect(open).not.toHaveBeenCalled();
    expect(container.querySelector<HTMLInputElement>('input[type="file"]')?.disabled).toBe(true);
    expect(onFile).not.toHaveBeenCalled();
  });
});
