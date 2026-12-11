// User Story 1, through nginx with real files (T067): acceptance scenarios 1 to 5 and 7 of
// spec.md and the story's edge cases. A map is loaded by the file picker and by a drop;
// each rejection names the file and the limit the page received in its settings; after a
// rejection nothing else has changed (FR-015); a map with no result is replaced without a
// question. Scenario 6, the confirmation, is in confirmations.spec.ts (T104).
//
// Every limit, label and extension is read from the Settings the page loaded: none is
// written here. Each state the tests reach passes the axe check.
import { readFileSync } from "node:fs";
import { basename, extname } from "node:path";

import type { Locator, Page, Request } from "@playwright/test";

import type { Problem, Settings } from "../../src/contract/generated/api";
import { formatFileSize, formatNumber, formatPixels } from "../../src/workspace/format";
import { expect, plainPng, test, type FixtureImage, type FixtureImages } from "../fixtures/images";
import { expectNoAxeViolations } from "../support/axe";
import { mapArea, openWorkspace } from "../support/workspace";

/** Where a map is submitted, as the page requests it through its own origin. */
const MAPS_PATH = "/api/v1/maps";

/** A file as it is given to the page: its name, the type the browser would say, its bytes. */
type GivenFile = { readonly name: string; readonly mimeType: string; readonly buffer: Buffer };

/** A file that should load, with the size of its image. */
type GivenMap = GivenFile & { readonly width: number; readonly height: number };

/** The type a browser gives a file of the fixtures, by the ending of its name. */
const TYPE_OF_ENDING: Readonly<Record<string, string>> = {
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".webp": "image/webp",
  ".gif": "image/gif",
};

/** A file of the fixtures as it is on the disk, under its own name or another. */
function fileAt(path: string, name = basename(path)): GivenFile {
  return { name, mimeType: TYPE_OF_ENDING[extname(path)] ?? "", buffer: readFileSync(path) };
}

function mapOf(image: FixtureImage, name?: string): GivenMap {
  return { ...fileAt(image.path, name), width: image.width, height: image.height };
}

// ---------------------------------------------------------------------------------------
// The parts of the screen
// ---------------------------------------------------------------------------------------

const dropZone = (page: Page) => page.getByTestId("drop-zone");
const mapHeader = (page: Page) => page.getByRole("region", { name: "Map details" });
const panel = (page: Page) => page.getByRole("complementary", { name: "Steps" });
/** The header button of a step of the panel, by the step's title. */
const stepHeader = (page: Page, title: string) => panel(page).getByRole("button", { name: new RegExp(title) });
const chooseButton = (page: Page) => dropZone(page).getByRole("button", { name: "Choose an image" });
const replaceButton = (page: Page) => panel(page).getByRole("button", { name: "Replace image" });
/** The drawing of the loaded map; its accessible name is the file's name. */
const drawing = (page: Page, name: string) => mapArea(page).getByRole("img", { name, exact: true });

/** A size in pixels as the header and the step's summary write it. */
const pixelSize = (width: number, height: number) => `${formatNumber(width)} × ${formatPixels(height)}`;

// ---------------------------------------------------------------------------------------
// Giving a file
// ---------------------------------------------------------------------------------------

/** Chooses a file in the browser's picker, opened by the button given. */
async function choose(page: Page, button: Locator, file: GivenFile): Promise<void> {
  const chooser = page.waitForEvent("filechooser");
  await button.click();
  await (await chooser).setFiles(file);
}

/**
 * Drops files on the target: a real drop, with a `DataTransfer` made in the page from the
 * files' own bytes, entered, held over and released. `whileOver` runs while it is held.
 */
async function drop(
  page: Page,
  target: Locator,
  files: readonly GivenFile[],
  whileOver?: () => Promise<void>,
): Promise<void> {
  const dataTransfer = await page.evaluateHandle(
    (given) => {
      const transfer = new DataTransfer();
      for (const { name, mimeType, base64 } of given) {
        const bytes = Uint8Array.from(atob(base64), (character) => character.charCodeAt(0));
        transfer.items.add(new File([bytes], name, { type: mimeType }));
      }
      return transfer;
    },
    files.map(({ name, mimeType, buffer }) => ({ name, mimeType, base64: buffer.toString("base64") })),
  );
  await target.dispatchEvent("dragenter", { dataTransfer });
  await target.dispatchEvent("dragover", { dataTransfer });
  await whileOver?.();
  await target.dispatchEvent("drop", { dataTransfer });
  await dataTransfer.dispose();
}

/** Drops something that is no file: a piece of text dragged from elsewhere. */
async function dropText(page: Page, target: Locator): Promise<void> {
  const dataTransfer = await page.evaluateHandle(() => {
    const transfer = new DataTransfer();
    transfer.setData("text/plain", "a line of text, dragged");
    return transfer;
  });
  await target.dispatchEvent("dragenter", { dataTransfer });
  await target.dispatchEvent("dragover", { dataTransfer });
  await target.dispatchEvent("drop", { dataTransfer });
  await dataTransfer.dispose();
}

const isSubmission = (request: Request): boolean =>
  request.method() === "POST" && new URL(request.url()).pathname === MAPS_PATH;

/** Every map the page submits from now on, as the test goes. */
function submissions(page: Page): readonly Request[] {
  const seen: Request[] = [];
  page.on("request", (request) => {
    if (isSubmission(request)) seen.push(request);
  });
  return seen;
}

/** Loads a map through the drop zone's picker and waits until it is on the screen. */
async function loadByPicker(page: Page, map: GivenMap): Promise<void> {
  await choose(page, chooseButton(page), map);
  await expect(drawing(page, map.name)).toBeVisible();
}

// ---------------------------------------------------------------------------------------
// What is on the screen
// ---------------------------------------------------------------------------------------

/** The address of the image drawn: the object URL of the file the page holds. */
async function shownAddress(page: Page, name: string): Promise<string> {
  const address = await drawing(page, name).locator("image").getAttribute("href");
  expect(address, "the address of the image drawn").toMatch(/^blob:/);
  return address ?? "";
}

/**
 * The map is the one loaded: drawn whole inside the map area; named with its size in the
 * header and in the summary of step 1; and the image on the screen is the file's, of the
 * same size in pixels.
 */
async function expectLoaded(page: Page, map: GivenMap): Promise<void> {
  const svg = drawing(page, map.name);
  await expect(svg).toBeVisible();
  await expect(dropZone(page)).toHaveCount(0);

  // Fitted: the whole image inside the drawing, in its own proportion, touching two sides.
  const image = svg.locator("image");
  await expect(image).toBeVisible();
  const area = await mapArea(page).boundingBox();
  const frame = await svg.boundingBox();
  const shown = await image.boundingBox();
  if (area === null || frame === null || shown === null) throw new Error("The map has no place on the screen.");
  const SLACK = 1.5;
  for (const outer of [area, frame]) {
    expect(shown.x).toBeGreaterThanOrEqual(outer.x - SLACK);
    expect(shown.y).toBeGreaterThanOrEqual(outer.y - SLACK);
    expect(shown.x + shown.width).toBeLessThanOrEqual(outer.x + outer.width + SLACK);
    expect(shown.y + shown.height).toBeLessThanOrEqual(outer.y + outer.height + SLACK);
  }
  expect(shown.width / shown.height).toBeCloseTo(map.width / map.height, 1);
  expect(
    Math.min(Math.abs(frame.width - shown.width), Math.abs(frame.height - shown.height)),
    "the image fills the drawing in one direction",
  ).toBeLessThanOrEqual(2 * SLACK);

  // The name unchanged and the size in pixels in the header; the name alone in the step's
  // summary (FR-003).
  const size = pixelSize(map.width, map.height);
  await expect(mapHeader(page).getByText(map.name, { exact: true })).toBeVisible();
  await expect(mapHeader(page)).toContainText(size);
  await expect(stepHeader(page, "Map image")).toContainText(map.name);
  await expect(stepHeader(page, "Map image")).not.toContainText("×");

  // The image shown is the file chosen: what the page holds at that address decodes to the
  // file's own size in pixels. (The page's policy lets a blob address be drawn, not fetched.)
  const held = await page.evaluate(async (address) => {
    const picture = new Image();
    picture.src = address;
    await picture.decode();
    return { width: picture.naturalWidth, height: picture.naturalHeight };
  }, await shownAddress(page, map.name));
  expect(held).toEqual({ width: map.width, height: map.height });
}

/** No map is loaded: the drop zone with its picker, an empty header, steps 2 to 4 closed. */
async function expectNoMap(page: Page): Promise<void> {
  await expect(dropZone(page)).toBeVisible();
  await expect(chooseButton(page)).toBeEnabled();
  await expect(mapArea(page).getByRole("img")).toHaveCount(0);
  // Only its hidden heading: no name and no size.
  await expect(mapHeader(page)).toHaveText("Map details");
  await expect(stepHeader(page, "Map image")).not.toContainText("×");
  for (const title of ["Grid", "Model", "Export"]) {
    await expect(stepHeader(page, title)).toHaveAttribute("aria-disabled", "true");
    await expect(stepHeader(page, title)).toHaveAttribute("aria-expanded", "false");
  }
}

// ---------------------------------------------------------------------------------------
// The rejections
// ---------------------------------------------------------------------------------------

type RejectionKind = "file_too_large" | "format_not_accepted" | "not_an_image" | "dimension_too_large";

type Rejection = {
  readonly kind: RejectionKind;
  /** The status the contract gives the kind. */
  readonly status: number;
  /** The title of the test: what the file is. */
  readonly what: string;
  /** The file, made for the limits of the settings the page loaded. */
  file(settings: Settings, images: FixtureImages): GivenFile;
  /** The limit as the Problem must carry it, from the same settings; none for no limit. */
  limit(settings: Settings): Problem["limit"];
  /** The limit as the sentence must write it. */
  words(settings: Settings): readonly string[];
};

const REJECTIONS: readonly Rejection[] = [
  {
    kind: "file_too_large",
    status: 413,
    what: "a file one byte larger than the largest accepted",
    // A small image, then nothing but length: the size is what is refused.
    file: (settings) => {
      const image = plainPng(8, 8);
      return {
        name: "too-heavy.png",
        mimeType: "image/png",
        buffer: Buffer.concat([image, Buffer.alloc(settings.max_file_size_bytes + 1 - image.length)]),
      };
    },
    limit: (settings) => ({ name: "max_file_size_bytes", value: settings.max_file_size_bytes }),
    words: (settings) => [formatFileSize(settings.max_file_size_bytes)],
  },
  {
    kind: "format_not_accepted",
    status: 415,
    what: "an image in a format that is not accepted",
    file: (settings, images) => {
      const ending = extname(images.gif.path);
      expect(
        settings.accepted_formats.flatMap((format) => format.extensions),
        "the fixture must be in a format the configuration does not accept",
      ).not.toContain(ending);
      return fileAt(images.gif.path);
    },
    limit: (settings) => ({ name: "accepted_formats", value: settings.accepted_formats.map((format) => format.label) }),
    words: (settings) => settings.accepted_formats.map((format) => format.label),
  },
  {
    kind: "not_an_image",
    status: 422,
    what: "a file named as an image that is not one",
    file: (_settings, images) => fileAt(images.textNamedPng.path),
    limit: () => undefined,
    words: () => [],
  },
  {
    kind: "dimension_too_large",
    status: 422,
    what: "an image one pixel longer than the longest side accepted",
    file: (settings, images) => fileAt(images.tooLarge(settings.max_image_dimension_px).path),
    limit: (settings) => ({ name: "max_image_dimension_px", value: settings.max_image_dimension_px }),
    words: (settings) => [formatPixels(settings.max_image_dimension_px)],
  },
];

/** The rejections that cost no long upload: used where each is given more than once. */
const LIGHT_REJECTIONS = REJECTIONS.filter((rejection) => rejection.kind !== "file_too_large");

/**
 * Gives the file by `give` and checks the backend's answer to it: the status and the kind
 * of the rejection, carrying the limit of the settings the page loaded.
 */
async function expectRefusedByBackend(
  page: Page,
  rejection: Rejection,
  settings: Settings,
  give: () => Promise<void>,
): Promise<void> {
  const answered = page.waitForResponse((response) => isSubmission(response.request()));
  await give();
  const response = await answered;
  expect(response.status()).toBe(rejection.status);
  // After so large a request the browser no longer hands the answer's body to the test.
  // The sentence on the screen still shows it: the limit is written only from the Problem.
  if (rejection.kind === "file_too_large") return;
  const problem = (await response.json()) as Problem;
  expect(problem.kind).toBe(rejection.kind);
  expect(problem.limit).toEqual(rejection.limit(settings));
}

/** The notice names the file and gives the limit in the words of the settings. */
async function expectNames(notice: Locator, file: GivenFile, rejection: Rejection, settings: Settings): Promise<void> {
  await expect(notice).toBeVisible();
  await expect(notice).toContainText(file.name);
  for (const words of rejection.words(settings)) await expect(notice).toContainText(words);
}

// ---------------------------------------------------------------------------------------
// Scenario 1: the empty workspace
// ---------------------------------------------------------------------------------------

test("with no map the map area is a drop zone stating the configured formats and limits, and steps 2 to 4 are unavailable", async ({
  page,
}) => {
  const settings = await openWorkspace(page);
  expect(settings.accepted_formats.length).toBeGreaterThan(0);

  // What is accepted, as configured: every label and the two limits.
  const limits = dropZone(page).getByTestId("drop-zone-limits");
  for (const format of settings.accepted_formats) await expect(limits).toContainText(format.label);
  await expect(limits).toContainText(formatPixels(settings.max_image_dimension_px));
  await expect(limits).toContainText(formatFileSize(settings.max_file_size_bytes));

  // The picker, filtered by the configured media types and extensions.
  const accept = (await dropZone(page).locator("input[type=file]").getAttribute("accept")) ?? "";
  for (const format of settings.accepted_formats) {
    for (const entry of [format.media_type, ...format.extensions]) expect(accept.split(",")).toContain(entry);
  }

  await expectNoMap(page);
  await expect(stepHeader(page, "Map image")).toHaveAttribute("aria-expanded", "true");
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// Scenarios 2 and 3: loading
// ---------------------------------------------------------------------------------------

/** After a first map: step 1 is closed with its summary, and step 2 is available and open. */
async function expectMovedToGrid(page: Page): Promise<void> {
  await expect(stepHeader(page, "Map image")).toHaveAttribute("aria-expanded", "false");
  const grid = stepHeader(page, "Grid");
  await expect(grid).not.toHaveAttribute("aria-disabled", "true");
  await expect(grid).toHaveAttribute("aria-expanded", "true");
}

test("an image chosen in the file picker is shown, named with its size, and the Grid step opens", async ({
  page,
  images,
}) => {
  await openWorkspace(page);
  const sent = submissions(page);
  const map = mapOf(images.map2800x2100);

  await choose(page, chooseButton(page), map);

  await expectLoaded(page, map);
  await expectMovedToGrid(page);
  expect(sent).toHaveLength(1);
  await expectNoAxeViolations(page);
});

test("an image dropped on the drop zone gives the same result as one chosen", async ({ page, images }) => {
  await openWorkspace(page);
  const sent = submissions(page);
  const map = mapOf(images.map2000x1500);

  await drop(page, dropZone(page), [map], async () => {
    // Held over the zone: it says in words what releasing does.
    await expect(dropZone(page)).toHaveAttribute("data-dragging", "true");
    await expect(dropZone(page)).toContainText("Release to load this image");
  });

  await expectLoaded(page, map);
  await expectMovedToGrid(page);
  expect(sent).toHaveLength(1);
  await expectNoAxeViolations(page);
});

for (const fixture of ["map1000x800", "jpeg", "webp"] as const) {
  test(`an image in an accepted format loads and is described by the format's configured label (${fixture})`, async ({
    page,
    images,
  }) => {
    const settings = await openWorkspace(page);
    const map = mapOf(images[fixture]);
    const format = settings.accepted_formats.find((accepted) => accepted.extensions.includes(extname(map.name)));
    if (format === undefined) throw new Error(`The settings accept no file ending in ${extname(map.name)}.`);

    await choose(page, chooseButton(page), map);
    await expectLoaded(page, map);

    // The Map step describes the image: its format by the label, its size, the file's size.
    await stepHeader(page, "Map image").click();
    const body = panel(page).getByRole("region", { name: "Map image" });
    await expect(body).toContainText(
      [format.label, pixelSize(map.width, map.height), formatFileSize(map.buffer.length)].join(" · "),
    );
  });
}

test("the fixtures cover every format the settings accept", async ({ page, images }) => {
  const settings = await openWorkspace(page);
  const endings = [images.map1000x800, images.jpeg, images.webp].map((image) => extname(image.path));
  for (const format of settings.accepted_formats) {
    expect(
      format.extensions.some((extension) => endings.includes(extension)),
      `a fixture in the format ${format.label}`,
    ).toBe(true);
  }
});

test("an image whose longer side is exactly the largest accepted is loaded", async ({ page }) => {
  const settings = await openWorkspace(page);
  const [width, height] = [settings.max_image_dimension_px, 16];
  const map: GivenMap = { name: "at-the-limit.png", mimeType: "image/png", buffer: plainPng(width, height), width, height };

  await choose(page, chooseButton(page), map);

  await expectLoaded(page, map);
});

test("a file name with spaces and letters outside ASCII is shown unchanged", async ({ page, images }) => {
  await openWorkspace(page);
  const sent = submissions(page);
  const map = mapOf(images.map1000x800, "Крипта – entrée du 2ᵉ niveau (地下 ñ).png");

  await choose(page, chooseButton(page), map);

  await expectLoaded(page, map);
  expect(new URL(sent[0]?.url() ?? "").searchParams.get("filename")).toBe(map.name);
  // In the Map step too.
  await stepHeader(page, "Map image").click();
  await expect(panel(page).getByRole("region", { name: "Map image" }).getByText(map.name, { exact: true })).toBeVisible();
});

test("a name too long for the step's summary is shortened in the middle, and its ending and extension stay in view", async ({
  page,
  images,
}) => {
  await openWorkspace(page);
  const ending = "north wing.png";
  const map = mapOf(images.map1000x800, `The sunken temple of the tide mother, lower crypt and flooded vaults, ${ending}`);

  await choose(page, chooseButton(page), map);
  await expectLoaded(page, map);

  const header = stepHeader(page, "Map image");
  const summary = header.locator(`[title="${map.name}"]`);
  // The whole name is there for whoever reads it or points at it.
  await expect(summary).toHaveText(map.name);
  const [start, end] = [summary.locator("span").first(), summary.locator("span").last()];
  const shape = await summary.evaluate((whole) => {
    const [first, last] = Array.from(whole.children) as HTMLElement[];
    const box = (element: Element) => element.getBoundingClientRect();
    return {
      startCut: first !== undefined && first.scrollWidth > first.clientWidth,
      endCut: last !== undefined && last.scrollWidth > last.clientWidth,
      endInside: last !== undefined && box(last).right <= box(whole).right + 1 && box(last).left >= box(whole).left,
      insideHeader: box(whole).right <= box(whole.closest("button") as Element).right,
      oneLine: box(whole).height < 2 * parseFloat(getComputedStyle(whole).fontSize),
    };
  });
  expect(shape).toEqual({ startCut: true, endCut: false, endInside: true, insideHeader: true, oneLine: true });
  await expect(start).toHaveCSS("text-overflow", "ellipsis");
  expect((await end.textContent())?.endsWith(".png")).toBe(true);
  expect(ending.endsWith((await end.textContent()) ?? "?")).toBe(true);
});

// ---------------------------------------------------------------------------------------
// Scenario 4 and the edge cases: a rejection with no map
// ---------------------------------------------------------------------------------------

for (const rejection of REJECTIONS) {
  test(`with no map, ${rejection.what} is rejected by name with the configured limit, and the drop zone stays usable`, async ({
    page,
    images,
  }) => {
    const settings = await openWorkspace(page);
    const file = rejection.file(settings, images);

    // By the picker and by a drop in turn; the large file by the picker, which takes bytes.
    const dropped = rejection.kind === "not_an_image" || rejection.kind === "dimension_too_large";
    await expectRefusedByBackend(page, rejection, settings, () =>
      dropped ? drop(page, dropZone(page), [file]) : choose(page, chooseButton(page), file),
    );

    const notice = dropZone(page).getByRole("status").filter({ hasText: "This image was not loaded" });
    await expectNames(notice, file, rejection, settings);
    await expectNoMap(page);
    if (rejection.kind === "not_an_image") await expectNoAxeViolations(page);

    // Still usable: an accepted image loads, and the notice goes with the zone.
    const map = mapOf(images.map1000x800);
    await loadByPicker(page, map);
    await expectLoaded(page, map);
    await expect(page.getByText("This image was not loaded")).toHaveCount(0);
  });
}

test("with no map, two files at once or something that is not a file send nothing, and the drop zone says one image is needed", async ({
  page,
  images,
}) => {
  await openWorkspace(page);
  const sent = submissions(page);
  const files = [mapOf(images.map1000x800), mapOf(images.map2000x1500)];

  await drop(page, dropZone(page), files);

  const notice = dropZone(page).getByRole("status").filter({ hasText: "Exactly one image is needed" });
  await expect(notice).toBeVisible();
  await expect(notice).toContainText(formatNumber(files.length));
  await expectNoMap(page);
  await expectNoAxeViolations(page);

  await dropText(page, dropZone(page));
  await expect(notice).toContainText("not a file");
  await expectNoMap(page);
  expect(sent, "nothing was sent").toHaveLength(0);

  // Still usable, by a drop of one file.
  const [map] = files;
  if (map === undefined) throw new Error("no file");
  await drop(page, dropZone(page), [map]);
  await expectLoaded(page, map);
  expect(sent).toHaveLength(1);
});

// ---------------------------------------------------------------------------------------
// Scenario 5: a rejection with a map loaded (FR-015)
// ---------------------------------------------------------------------------------------

test("with a map loaded, a file rejected through Replace image is named with its limit and the map, header and summary stay", async ({
  page,
  images,
}) => {
  const settings = await openWorkspace(page);
  const map = mapOf(images.map2800x2100);
  await loadByPicker(page, map);
  const address = await shownAddress(page, map.name);
  await stepHeader(page, "Map image").click();

  for (const rejection of LIGHT_REJECTIONS) {
    const file = rejection.file(settings, images);
    await expectRefusedByBackend(page, rejection, settings, () => choose(page, replaceButton(page), file));

    const notice = panel(page).getByRole("alert").filter({ hasText: "The image was not replaced" });
    await expectNames(notice, file, rejection, settings);
    await expect(notice).toContainText(`${map.name} is still loaded`);
    // Said once: the step is open, so the map area does not repeat it.
    await expect(mapArea(page).getByRole("alert")).toHaveCount(0);

    await expectLoaded(page, map);
    expect(await shownAddress(page, map.name), "the same image is drawn").toBe(address);
    await expect(stepHeader(page, "Map image")).toHaveAttribute("aria-expanded", "true");
    await expect(stepHeader(page, "Grid")).not.toHaveAttribute("aria-disabled", "true");
  }
  await expectNoAxeViolations(page);
});

test("with a map loaded, a rejected file or two files dropped on the map leave the map, header and summary as they were", async ({
  page,
  images,
}) => {
  const settings = await openWorkspace(page);
  const map = mapOf(images.map2000x1500);
  await loadByPicker(page, map);
  const address = await shownAddress(page, map.name);
  const sent = submissions(page);

  const unchanged = async () => {
    await expectLoaded(page, map);
    expect(await shownAddress(page, map.name), "the same image is drawn").toBe(address);
    await expectMovedToGrid(page);
  };

  // The Grid step is open, so the reason is given beside the map.
  for (const rejection of LIGHT_REJECTIONS) {
    const file = rejection.file(settings, images);
    await expectRefusedByBackend(page, rejection, settings, () => drop(page, drawing(page, map.name), [file]));

    const notice = mapArea(page).getByRole("alert").filter({ hasText: "The image was not replaced" });
    await expectNames(notice, file, rejection, settings);
    await expect(notice).toContainText(`${map.name} is still loaded`);
    await unchanged();
  }
  await expectNoAxeViolations(page);

  // Two files: nothing is sent.
  const before = sent.length;
  const files = [mapOf(images.map1000x800), mapOf(images.jpeg)];
  await drop(page, drawing(page, map.name), files);
  const notice = mapArea(page).getByRole("alert").filter({ hasText: "Exactly one image is needed" });
  await expect(notice).toBeVisible();
  await expect(notice).toContainText(formatNumber(files.length));
  expect(sent, "nothing was sent").toHaveLength(before);
  await unchanged();
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// Scenario 7: replacing a map that has no result
// ---------------------------------------------------------------------------------------

/** Every question the page asks from now on: its own dialog, or one of the browser's. */
function questions(page: Page): { expectNone(): Promise<void> } {
  let native = 0;
  page.on("dialog", (dialog) => {
    native += 1;
    void dialog.dismiss();
  });
  return {
    async expectNone() {
      await expect(page.getByRole("dialog")).toHaveCount(0);
      await expect(page.getByRole("alertdialog")).toHaveCount(0);
      expect(native, "dialogs of the browser").toBe(0);
    },
  };
}

test("with no result yet, Replace image in the Map step replaces the map without a confirmation", async ({
  page,
  images,
}) => {
  await openWorkspace(page);
  const first = mapOf(images.map2800x2100);
  const second = mapOf(images.map2000x1500);
  await loadByPicker(page, first);
  const asked = questions(page);

  await stepHeader(page, "Map image").click();
  await choose(page, replaceButton(page), second);

  await expectLoaded(page, second);
  await asked.expectNone();
  // The first map is gone from the header, the summary and the map area.
  await expect(drawing(page, first.name)).toHaveCount(0);
  await expect(mapHeader(page)).not.toContainText(first.name);
  await expect(mapHeader(page)).not.toContainText(pixelSize(first.width, first.height));
  await expect(stepHeader(page, "Map image")).not.toContainText(first.name);
});

test("with no result yet, an image dropped on the map replaces it without a confirmation", async ({ page, images }) => {
  await openWorkspace(page);
  const first = mapOf(images.map2000x1500);
  const second = mapOf(images.map1000x800);
  await loadByPicker(page, first);
  const asked = questions(page);

  await drop(page, drawing(page, first.name), [second], async () => {
    await expect(mapArea(page)).toContainText("Drop to replace the map");
  });

  await expectLoaded(page, second);
  await asked.expectNone();
  await expect(drawing(page, first.name)).toHaveCount(0);
  await expect(mapHeader(page)).not.toContainText(first.name);
  await expect(mapHeader(page)).not.toContainText(pixelSize(first.width, first.height));
  await expect(stepHeader(page, "Map image")).not.toContainText(first.name);
  await expectNoAxeViolations(page);
});
