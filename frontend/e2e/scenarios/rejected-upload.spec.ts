// User Story 7, acceptance scenario 3, "a rejected upload" (T108): the stand-in plays
// standin/scenarios/rejected-upload.json. Every image that passes the configured limits, one
// in each accepted format, chosen in the picker and dropped, is rejected by the backend with
// the reason the scenario gives: the notice names the file and states that reason, and
// nothing is loaded (FR-014, FR-015). A file that breaks a real limit is still rejected for
// that limit, not for the scenario's reason (FR-079). After each rejection the drop zone is
// as usable as before.
//
// The kind of the rejection is read from the scenario file; the limits and the formats'
// labels from the Settings the page loaded. The Simulated marker is checked in every state
// the tests pass through (SC-016). The limit on a file's size is User Story 1's
// (stories/us1-load-map.spec.ts): its file is a long upload, and is not repeated here.
import { readFileSync } from "node:fs";
import { extname, join } from "node:path";

import type { Locator, Page, Request } from "@playwright/test";

import { REPO_ROOT } from "../../scripts/stack.mjs";
import type { Problem, Settings } from "../../src/contract/generated/api";
import { formatFileSize, formatPixels } from "../../src/workspace/format";
import { expect, test } from "../fixtures/images";
import { expectNoAxeViolations } from "../support/axe";
import {
  choose,
  chooseButton,
  drop,
  dropZone,
  expectSimulatedMarker,
  fileAt,
  mapArea,
  mapHeader,
  mapOf,
  openWorkspace,
  showPanel,
  stepHeader,
  type GivenFile,
} from "../support/workspace";

/** Where a map is submitted, as the page requests it through its own origin. */
const MAPS_PATH = "/api/v1/maps";

/** The kind every upload that passes the limits is rejected with in a scenario, from its file. */
function rejectionOf(name: string): string {
  const file: { upload: { reject: string | null } } = JSON.parse(
    readFileSync(join(REPO_ROOT, "standin", "scenarios", `${name}.json`), "utf8"),
  );
  return file.upload.reject ?? "";
}

// ---------------------------------------------------------------------------------------
// The rejections of a map, as the contract and the screen give them
// ---------------------------------------------------------------------------------------

type Rejection = {
  /** The status the contract gives the kind. */
  readonly status: number;
  /** What the screen says of the file, after its name. */
  readonly reason: string;
  /** The limit as the Problem must carry it, from the settings; none for no limit. */
  limit(settings: Settings): Problem["limit"];
  /** The limit as the sentence must write it. */
  words(settings: Settings): readonly string[];
};

const REJECTIONS: Readonly<Record<string, Rejection>> = {
  file_too_large: {
    status: 413,
    reason: "is too large.",
    limit: (settings) => ({ name: "max_file_size_bytes", value: settings.max_file_size_bytes }),
    words: (settings) => [formatFileSize(settings.max_file_size_bytes)],
  },
  format_not_accepted: {
    status: 415,
    reason: "is not in an accepted format.",
    limit: (settings) => ({ name: "accepted_formats", value: settings.accepted_formats.map((format) => format.label) }),
    words: (settings) => settings.accepted_formats.map((format) => format.label),
  },
  not_an_image: {
    status: 422,
    reason: "could not be read as an image.",
    limit: () => undefined,
    words: () => [],
  },
  dimension_too_large: {
    status: 422,
    reason: "has too many pixels on one side.",
    limit: (settings) => ({ name: "max_image_dimension_px", value: settings.max_image_dimension_px }),
    words: (settings) => [formatPixels(settings.max_image_dimension_px)],
  },
};

/** The rejection of that kind; the test fails on a kind the contract does not give a map. */
function rejection(kind: string): Rejection {
  const found = REJECTIONS[kind];
  if (found === undefined) throw new Error(`"${kind}" is not a kind a map is rejected with.`);
  return found;
}

// ---------------------------------------------------------------------------------------
// Giving a file, and what is on the screen
// ---------------------------------------------------------------------------------------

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

const notLoadedNotice = (page: Page): Locator =>
  dropZone(page).getByRole("status").filter({ hasText: "This image was not loaded" });

/** No map is loaded: the drop zone with its picker, an empty header, steps 2 to 4 closed. */
async function expectNoMap(page: Page): Promise<void> {
  await expect(dropZone(page)).toBeVisible();
  await expect(chooseButton(page)).toBeEnabled();
  await expect(mapArea(page).getByRole("img")).toHaveCount(0);
  // Only its hidden heading: no name and no size.
  await expect(mapHeader(page)).toHaveText("Map details");
  // The steps are in the panel: where it is a drawer, it is opened to read them.
  await showPanel(page);
  await expect(stepHeader(page, "Map image")).toHaveAttribute("aria-expanded", "true");
  await expect(stepHeader(page, "Map image")).not.toContainText("×");
  for (const title of ["Grid", "Model", "Export"]) {
    await expect(stepHeader(page, title)).toHaveAttribute("aria-disabled", "true");
    await expect(stepHeader(page, title)).toHaveAttribute("aria-expanded", "false");
  }
}

/**
 * Gives the file by `give`, and checks that it is the backend that rejects it, with this
 * kind and the limit of the settings; that the notice names the file and states the reason
 * of this kind, and of no other; and that nothing is loaded.
 */
async function expectRejected(
  page: Page,
  settings: Settings,
  file: GivenFile,
  kind: string,
  give: () => Promise<void>,
): Promise<void> {
  const expected = rejection(kind);
  const answered = page.waitForResponse((response) => isSubmission(response.request()));
  await give();
  const response = await answered;
  expect(new URL(response.url()).searchParams.get("filename")).toBe(file.name);
  expect(response.status()).toBe(expected.status);
  const problem = (await response.json()) as Problem;
  expect(problem.kind).toBe(kind);
  expect(problem.limit).toEqual(expected.limit(settings));

  const notice = notLoadedNotice(page);
  await expect(notice).toHaveCount(1);
  await expect(notice).toBeVisible();
  await expect(notice).toContainText(`“${file.name}” ${expected.reason}`);
  for (const words of expected.words(settings)) await expect(notice).toContainText(words);
  for (const [other, { reason }] of Object.entries(REJECTIONS)) {
    if (other !== kind) await expect(notice).not.toContainText(reason);
  }
  await expectNoMap(page);
  await expectSimulatedMarker(page);
}

// ---------------------------------------------------------------------------------------
// The scenario
// ---------------------------------------------------------------------------------------

test.describe("the stand-in's scenario of a rejected upload", { tag: "@scenario:rejected-upload" }, () => {
  const kind = rejectionOf("rejected-upload");

  test("an image in each accepted format, chosen or dropped, is rejected by name with the scenario's reason, and nothing is loaded", async ({
    page,
    images,
  }) => {
    const settings = await openWorkspace(page);
    const sent = submissions(page);
    expect(kind, "the scenario rejects every upload").not.toBe("");
    const accepted = [images.map1000x800, images.jpeg, images.webp];

    // One image for each format the settings accept, and each within the limits.
    for (const format of settings.accepted_formats) {
      expect(
        accepted.some((image) => format.extensions.includes(extname(image.path))),
        `a fixture in the format ${format.label}`,
      ).toBe(true);
    }
    for (const image of accepted) {
      expect(Math.max(image.width, image.height)).toBeLessThanOrEqual(settings.max_image_dimension_px);
      expect(readFileSync(image.path).length).toBeLessThanOrEqual(settings.max_file_size_bytes);
    }
    await expectNoMap(page);
    await expectSimulatedMarker(page);
    await expectNoAxeViolations(page);

    // Each by the picker and then by a drop, under a name of its own, one after another:
    // the drop zone is still usable after every rejection.
    let attempts = 0;
    for (const image of accepted) {
      const ending = extname(image.path);
      const chosen = mapOf(image, `chosen${ending}`);
      await expectRejected(page, settings, chosen, kind, () => choose(page, chooseButton(page), chosen));
      expect(sent, "one submission for the file chosen").toHaveLength((attempts += 1));

      const dropped = mapOf(image, `dropped${ending}`);
      await expectRejected(page, settings, dropped, kind, () => drop(page, dropZone(page), [dropped]));
      expect(sent, "one submission for the file dropped").toHaveLength((attempts += 1));
      // The notice is about the last file given, and no longer about the one before.
      await expect(notLoadedNotice(page)).not.toContainText(chosen.name);
    }
    await expectNoAxeViolations(page);
  });

  test("a file that breaks a configured limit is rejected for that limit, not with the scenario's reason, and the drop zone stays usable", async ({
    page,
    images,
  }) => {
    const settings = await openWorkspace(page);
    const sent = submissions(page);
    await expectSimulatedMarker(page);

    // An image one pixel longer than the longest side accepted: the limit is the reason.
    const tooLarge = fileAt(images.tooLarge(settings.max_image_dimension_px).path);
    expect(kind, "the scenario's reason is not this limit").not.toBe("dimension_too_large");
    await expectRejected(page, settings, tooLarge, "dimension_too_large", () =>
      drop(page, dropZone(page), [tooLarge]),
    );
    await expectNoAxeViolations(page);

    // An image in a format the settings do not accept: the accepted formats are the reason.
    const gif = fileAt(images.gif.path);
    expect(
      settings.accepted_formats.flatMap((format) => format.extensions),
      "the fixture must be in a format the configuration does not accept",
    ).not.toContain(extname(gif.name));
    expect(kind, "the scenario's reason is not this limit").not.toBe("format_not_accepted");
    await expectRejected(page, settings, gif, "format_not_accepted", () => choose(page, chooseButton(page), gif));
    await expectNoAxeViolations(page);

    // An image within the limits, given next, gets the scenario's reason; and a file over a
    // limit after it gets the limit's again.
    const map = mapOf(images.map1000x800);
    await expectRejected(page, settings, map, kind, () => choose(page, chooseButton(page), map));
    await expectNoAxeViolations(page);
    await expectRejected(page, settings, tooLarge, "dimension_too_large", () =>
      choose(page, chooseButton(page), tooLarge),
    );
    expect(sent, "every file was sent to the backend, which rejected it").toHaveLength(4);
    await expectNoAxeViolations(page);
  });
});
