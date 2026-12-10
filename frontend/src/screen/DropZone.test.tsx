import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { ImageFormat, Problem, Settings } from "../contract/generated/api";
import { notAFileMessage, problemMessage, tooManyFilesMessage } from "../workspace/messages";
import type { UploadState } from "../workspace/state";
import { DropZone } from "./DropZone";

// The drop zone (T063): what stands in the map area while no map is loaded (FR-012). It
// says what is accepted, in the words and numbers of the settings; offers a file picker
// and takes a dropped file; refuses, itself, anything that is not exactly one file; shows
// the backend's rejection (FR-014) and that a file is being sent (FR-065).

const PNG: ImageFormat = { id: "png", label: "PNG", media_type: "image/png", extensions: [".png"] };
const JPG: ImageFormat = { id: "jpeg", label: "JPG", media_type: "image/jpeg", extensions: [".jpg", ".jpeg"] };
const WEBP: ImageFormat = { id: "webp", label: "WebP", media_type: "image/webp", extensions: [".webp"] };

/** As the committed configuration has them. */
const settings = (changes: Partial<Settings> = {}): Settings => ({
  contract_version: "1.0.0",
  simulated: true,
  accepted_formats: [PNG, JPG, WEBP],
  max_image_dimension_px: 8192,
  max_file_size_bytes: 25 * 1024 * 1024,
  max_columns: 60,
  suggestion_count: 6,
  max_zoom_percent: 800,
  default_theme: "dark",
  default_show_tool_calls: true,
  providers: [],
  ...changes,
});

/** The text of an element, with runs of white space as one space. */
const textOf = (element: Element | null | undefined): string =>
  (element?.textContent ?? "").replace(/\s+/g, " ").trim();

const IDLE: UploadState = { status: "idle" };

const png = (name = "crypt.png"): File => new File(["map"], name, { type: "image/png" });

const tooLarge: Problem = {
  kind: "file_too_large",
  message: "The file is too large.",
  limit: { name: "max_file_size_bytes", value: 25 * 1024 * 1024 },
};

interface Mounted {
  zone: HTMLElement;
  input: HTMLInputElement;
  button: HTMLElement;
  onFile: ReturnType<typeof vi.fn<(file: File) => void>>;
  rerender(upload: UploadState): void;
}

function mount(upload: UploadState = IDLE, using: Settings = settings()): Mounted {
  const onFile = vi.fn<(file: File) => void>();
  const view = render(<DropZone settings={using} upload={upload} onFile={onFile} />);
  const input = view.container.querySelector<HTMLInputElement>('input[type="file"]');
  if (input === null) throw new Error("no file input");
  return {
    zone: screen.getByTestId("drop-zone"),
    input,
    button: screen.getByRole("button", { name: "Choose an image" }),
    onFile,
    rerender: (next) => view.rerender(<DropZone settings={using} upload={next} onFile={onFile} />),
  };
}

/** What a browser hands over when files are dragged. */
function draggedFiles(...files: File[]) {
  return {
    files,
    items: files.map((file) => ({ kind: "file", type: file.type, getAsFile: () => file })),
    types: ["Files"],
  };
}

/** What a browser hands over when text or a link is dragged: items, and no file. */
function draggedText() {
  return {
    files: [],
    items: [
      { kind: "string", type: "text/plain", getAsFile: () => null },
      { kind: "string", type: "text/uri-list", getAsFile: () => null },
    ],
    types: ["text/plain", "text/uri-list"],
  };
}

describe("what is accepted (FR-012)", () => {
  it("names the formats by their labels, the longest side and the largest file", () => {
    const { zone } = mount();
    expect(textOf(within(zone).getByTestId("drop-zone-limits"))).toContain(
      "Use PNG, JPG, or WebP. The longest side may be up to 8,192 px and the file up to 25 MB.",
    );
  });

  it("says something else with other settings (SC-004)", () => {
    const tiff: ImageFormat = { id: "tiff", label: "TIFF", media_type: "image/tiff", extensions: [".tif", ".tiff"] };
    const { zone } = mount(
      IDLE,
      settings({ accepted_formats: [tiff, PNG], max_image_dimension_px: 4096, max_file_size_bytes: 1572864 }),
    );
    expect(textOf(within(zone).getByTestId("drop-zone-limits"))).toContain(
      "Use TIFF or PNG. The longest side may be up to 4,096 px and the file up to 1.5 MB.",
    );
  });

  it("invites both ways of loading a map", () => {
    const { zone, button } = mount();
    expect(textOf(zone)).toContain("Drop a map image here");
    expect(zone.contains(button)).toBe(true);
  });
});

describe("the file picker", () => {
  it("filters by each format's media type and extensions, in the configured order", () => {
    expect(mount().input.getAttribute("accept")).toBe("image/png,.png,image/jpeg,.jpg,.jpeg,image/webp,.webp");
  });

  it("builds the filter from the settings alone", () => {
    const odd: ImageFormat = {
      id: "x-map",
      label: "Map bundle",
      media_type: "application/x-map",
      extensions: [".map", ".MAP", ".mp1"],
    };
    const { input } = mount(IDLE, settings({ accepted_formats: [odd] }));
    expect(input.getAttribute("accept")).toBe("application/x-map,.map,.MAP,.mp1");
  });

  it("takes one file only", () => {
    expect(mount().input.hasAttribute("multiple")).toBe(false);
  });

  it("is opened with the keyboard, through the button", async () => {
    const user = userEvent.setup();
    const { input, button } = mount();
    const opened = vi.fn<() => void>();
    input.addEventListener("click", opened);

    await user.tab();
    expect(document.activeElement).toBe(button);
    await user.keyboard("{Enter}");
    expect(opened).toHaveBeenCalledTimes(1);
    await user.keyboard(" ");
    expect(opened).toHaveBeenCalledTimes(2);
  });

  it("is not a second stop for the keyboard", async () => {
    const user = userEvent.setup();
    const { button } = mount();
    await user.tab();
    expect(document.activeElement).toBe(button);
    await user.tab();
    expect(document.activeElement).toBe(document.body);
  });

  it("passes the chosen file on", async () => {
    const user = userEvent.setup();
    const { input, onFile } = mount();
    const file = png();
    await user.upload(input, file);
    expect(onFile).toHaveBeenCalledTimes(1);
    expect(onFile).toHaveBeenCalledWith(file);
  });

  it("forgets the choice, so that the same file can be chosen again", async () => {
    const user = userEvent.setup();
    const { input, onFile } = mount();
    const file = png();
    await user.upload(input, file);
    expect(input.value).toBe("");
    expect(input.files).toHaveLength(0);
    await user.upload(input, file);
    expect(onFile).toHaveBeenCalledTimes(2);
  });

  it("passes nothing on when the picker is closed without a file", () => {
    const { input, onFile } = mount();
    fireEvent.change(input, { target: { files: [] } });
    expect(onFile).not.toHaveBeenCalled();
    expect(screen.queryByRole("status")).toBeNull();
  });
});

describe("dropping", () => {
  it("shows that a file is over the zone by more than colour, and stops showing it", () => {
    const { zone } = mount();
    expect(zone.hasAttribute("data-dragging")).toBe(false);
    expect(textOf(zone)).toContain("Drop a map image here");

    fireEvent.dragOver(zone, { dataTransfer: draggedFiles(png()) });
    expect(zone.getAttribute("data-dragging")).toBe("true");
    expect(textOf(zone)).toContain("Release to load this image");
    expect(textOf(zone)).not.toContain("Drop a map image here");

    fireEvent.dragLeave(zone, { dataTransfer: draggedFiles(png()) });
    expect(zone.hasAttribute("data-dragging")).toBe(false);
    expect(textOf(zone)).toContain("Drop a map image here");
  });

  it("keeps showing it while the pointer moves over what is inside the zone", () => {
    const { zone, button } = mount();
    const dataTransfer = draggedFiles(png());
    fireEvent.dragEnter(zone, { dataTransfer });
    // As a browser does it: the button is entered, then the zone itself is left.
    fireEvent.dragEnter(button, { dataTransfer });
    fireEvent.dragLeave(zone, { dataTransfer });
    expect(zone.getAttribute("data-dragging")).toBe("true");
    fireEvent.dragLeave(button, { dataTransfer });
    expect(zone.hasAttribute("data-dragging")).toBe(false);
  });

  it("keeps the browser from opening the file", () => {
    const { zone } = mount();
    // fireEvent returns false when the default action was prevented.
    expect(fireEvent.dragOver(zone, { dataTransfer: draggedFiles(png()) })).toBe(false);
    expect(fireEvent.drop(zone, { dataTransfer: draggedFiles(png()) })).toBe(false);
    expect(fireEvent.drop(zone, { dataTransfer: draggedText() })).toBe(false);
  });

  it("passes one dropped file on", () => {
    const { zone, onFile } = mount();
    const file = png();
    fireEvent.dragOver(zone, { dataTransfer: draggedFiles(file) });
    fireEvent.drop(zone, { dataTransfer: draggedFiles(file) });
    expect(onFile).toHaveBeenCalledTimes(1);
    expect(onFile).toHaveBeenCalledWith(file);
    expect(zone.hasAttribute("data-dragging")).toBe(false);
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("loads nothing from several files, and says that exactly one image is needed", () => {
    const { zone, onFile } = mount();
    fireEvent.drop(zone, { dataTransfer: draggedFiles(png("a.png"), png("b.png"), png("c.png")) });
    expect(onFile).not.toHaveBeenCalled();
    const notice = within(zone).getByRole("status");
    expect(notice.getAttribute("data-tone")).toBe("error");
    expect(textOf(notice)).toContain("Exactly one image is needed");
    expect(textOf(notice)).toContain(tooManyFilesMessage(3));
    expect(zone.hasAttribute("data-dragging")).toBe(false);
  });

  it("loads nothing from text or a link, and says that exactly one image is needed", () => {
    const { zone, onFile } = mount();
    fireEvent.drop(zone, { dataTransfer: draggedText() });
    expect(onFile).not.toHaveBeenCalled();
    const notice = within(zone).getByRole("status");
    expect(notice.getAttribute("data-tone")).toBe("error");
    expect(textOf(notice)).toContain("Exactly one image is needed");
    expect(textOf(notice)).toContain(notAFileMessage());
  });

  it("does not take a folder for a file", () => {
    const { zone, onFile } = mount();
    const folder = new File([], "maps");
    fireEvent.drop(zone, {
      dataTransfer: {
        files: [folder],
        items: [{ kind: "file", type: "", getAsFile: () => folder, webkitGetAsEntry: () => ({ isDirectory: true }) }],
        types: ["Files"],
      },
    });
    expect(onFile).not.toHaveBeenCalled();
    expect(textOf(within(zone).getByRole("status"))).toContain(notAFileMessage());
  });

  it("drops the notice once one file is given", async () => {
    const user = userEvent.setup();
    const { zone, input, onFile } = mount();
    fireEvent.drop(zone, { dataTransfer: draggedText() });
    expect(within(zone).getByRole("status")).not.toBeNull();
    await user.upload(input, png());
    expect(onFile).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("status")).toBeNull();
  });
});

describe("a rejected file (FR-014)", () => {
  const rejected: UploadState = { status: "rejected", fileName: "huge-cavern.png", problem: tooLarge };

  it("is shown as an error, announced politely, naming the file and the limit", () => {
    const { zone } = mount(rejected);
    const notice = within(zone).getByRole("status");
    expect(notice.getAttribute("data-tone")).toBe("error");
    expect(textOf(notice)).toContain(problemMessage(tooLarge, { fileName: "huge-cavern.png" }));
    expect(textOf(notice)).toContain("huge-cavern.png");
    expect(textOf(notice)).toContain("25 MB");
  });

  it("shows the backend's own words for a reason the screen does not know", () => {
    const problem: Problem = { kind: "some_new_reason", message: "The moon is in the wrong phase." };
    mount({ status: "rejected", fileName: "a.png", problem });
    expect(textOf(screen.getByRole("status"))).toContain("The moon is in the wrong phase.");
  });

  it("leaves the picker, the drop and the stated limits usable", async () => {
    const user = userEvent.setup();
    const { zone, input, button, onFile } = mount(rejected);
    expect(textOf(within(zone).getByTestId("drop-zone-limits"))).toContain("Use PNG, JPG, or WebP.");
    expect(button.hasAttribute("aria-disabled")).toBe(false);
    await user.upload(input, png("first.png"));
    fireEvent.drop(zone, { dataTransfer: draggedFiles(png("second.png")) });
    expect(onFile).toHaveBeenCalledTimes(2);
  });

  it("gives way to a later drop that is not one file, and comes back with the next rejection", () => {
    const { zone, rerender } = mount(rejected);
    fireEvent.drop(zone, { dataTransfer: draggedFiles(png("a.png"), png("b.png")) });
    const notices = within(zone).getAllByRole("status");
    expect(notices).toHaveLength(1);
    expect(textOf(notices[0])).toContain(tooManyFilesMessage(2));
    expect(textOf(notices[0])).not.toContain("huge-cavern.png");

    // A file sent by another control is rejected: that is now the latest thing to say.
    const next: Problem = { kind: "not_an_image", message: "Not an image." };
    rerender({ status: "rejected", fileName: "notes.png", problem: next });
    const after = within(zone).getAllByRole("status");
    expect(after).toHaveLength(1);
    expect(textOf(after[0])).toContain(problemMessage(next, { fileName: "notes.png" }));
  });
});

describe("while a file is being sent (FR-065)", () => {
  const sending: UploadState = { status: "sending", fileName: "crypt-entrance.webp" };

  it("shows progress without an amount, and the file's name", () => {
    const { zone } = mount(sending);
    const bar = within(zone).getByRole("progressbar");
    expect(bar.hasAttribute("value")).toBe(false);
    expect(within(zone).getByRole("progressbar", { name: "Sending “crypt-entrance.webp”" })).toBe(bar);
    expect(textOf(zone)).toContain("crypt-entrance.webp");
    expect(zone.getAttribute("data-sending")).toBe("true");
  });

  it("shows no progress otherwise", () => {
    mount();
    expect(screen.queryByRole("progressbar")).toBeNull();
  });

  it("keeps the picker in place and reachable, unavailable with the reason in words", async () => {
    const user = userEvent.setup();
    const { input, button, onFile } = mount(sending);
    const opened = vi.fn<() => void>();
    input.addEventListener("click", opened);

    expect(button.getAttribute("aria-disabled")).toBe("true");
    const reason = "Wait until this image has been sent.";
    expect(screen.getByRole("button", { name: "Choose an image", description: reason })).toBe(button);
    // In words on the screen, not only for assistive technology.
    expect(screen.getByText(reason).closest("[hidden], .visually-hidden")).toBeNull();
    expect(input.disabled).toBe(true);

    await user.tab();
    expect(document.activeElement).toBe(button);
    await user.keyboard("{Enter}");
    expect(opened).not.toHaveBeenCalled();
    expect(onFile).not.toHaveBeenCalled();
  });

  it("takes no dropped file, shows no drag-over state, and still keeps the browser from opening the file", () => {
    const { zone, onFile } = mount(sending);
    expect(fireEvent.dragOver(zone, { dataTransfer: draggedFiles(png()) })).toBe(false);
    expect(zone.hasAttribute("data-dragging")).toBe(false);
    expect(textOf(zone)).not.toContain("Release to load this image");
    expect(fireEvent.drop(zone, { dataTransfer: draggedFiles(png()) })).toBe(false);
    expect(fireEvent.drop(zone, { dataTransfer: draggedText() })).toBe(false);
    expect(onFile).not.toHaveBeenCalled();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("shows no earlier notice", () => {
    const { zone, rerender } = mount();
    fireEvent.drop(zone, { dataTransfer: draggedText() });
    expect(within(zone).getByRole("status")).not.toBeNull();
    rerender(sending);
    expect(screen.queryByRole("status")).toBeNull();
  });
});
