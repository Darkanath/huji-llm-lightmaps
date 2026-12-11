// What every end-to-end test starts from: the guarded `test`, and opening the workspace.
import { readFileSync } from "node:fs";
import { basename, extname } from "node:path";

import { expect, test as base, type Locator, type Page, type Response } from "@playwright/test";

import type { Settings } from "../../src/contract/generated/api";
// A type only: the fixtures import this file, and nothing of them is needed here at run time.
import type { FixtureImage } from "../fixtures/images";

/** The address of the settings, as the page requests it through its own origin. */
const SETTINGS_PATH = "/api/v1/settings";

/** Addresses that are not requests to anywhere: content the page already holds. */
const HELD_SCHEMES = ["blob:", "data:", "about:"];

type Guard = {
  /** Every address requested outside the local one, as the test went. */
  readonly outside: readonly string[];
};

/**
 * `test` with the guard on (research.md R14): a request to anywhere but the address the
 * screen is served from is blocked, and the test that made it fails. Story tests import
 * `test` and `expect` from here, never from Playwright directly.
 */
export const test = base.extend<{ guard: Guard }>({
  guard: [
    async ({ context, baseURL }, use) => {
      if (baseURL === undefined) throw new Error("The configuration has no baseURL.");
      const local = new URL(baseURL).origin;
      const isOutside = (address: string): boolean =>
        !HELD_SCHEMES.some((scheme) => address.startsWith(scheme)) && new URL(address).origin !== local;

      const outside: string[] = [];
      // Seen: whatever the page asks for, however it asks.
      context.on("request", (request) => {
        if (isOutside(request.url())) outside.push(request.url());
      });
      // Blocked: nothing leaves the machine even while the test is failing for it.
      await context.route(
        (address) => isOutside(address.href),
        (route) => route.abort("blockedbyclient"),
      );

      await use({ outside });

      expect(outside, "requests to anywhere but the local address").toEqual([]);
    },
    { auto: true },
  ],
});

export { expect };

const isSettings = (response: Response): boolean => new URL(response.url()).pathname === SETTINGS_PATH;

/** The list of provider indicators in the top bar; it is there only with the settings loaded. */
export const providerIndicators = (page: Page) => page.getByRole("list", { name: "Provider keys" });

/** The region of the map: the drop zone, and the map once one is loaded. */
export const mapArea = (page: Page) => page.getByRole("region", { name: "Map", exact: true });

/** The notice shown in place of the drop zone when the settings could not be loaded. */
export const settingsError = (page: Page) => page.getByRole("alert").filter({ hasText: "settings could not be loaded" });

/**
 * The settings the page receives from the request it makes itself while `action` runs
 * (opening, reloading, Retry). Tests take every limit and name from here, never from
 * their own text.
 */
export async function settingsDuring(page: Page, action: () => Promise<unknown>): Promise<Settings> {
  const answered = page.waitForResponse((response) => isSettings(response) && response.ok());
  await action();
  const settings = (await (await answered).json()) as Settings;
  // Loaded on the screen too, not only received.
  await expect(providerIndicators(page)).toBeVisible();
  return settings;
}

/** Opens the workspace and waits until the settings are loaded. Returns those settings. */
export function openWorkspace(page: Page): Promise<Settings> {
  return settingsDuring(page, () => page.goto("/"));
}

// ---------------------------------------------------------------------------------------
// Loading a map: what the story tests share
// ---------------------------------------------------------------------------------------

/** A file as it is given to the page: its name, the type the browser would say, its bytes. */
export type GivenFile = { readonly name: string; readonly mimeType: string; readonly buffer: Buffer };

/** A file that should load, with the size of its image. */
export type GivenMap = GivenFile & { readonly width: number; readonly height: number };

/** The type a browser gives a file of the fixtures, by the ending of its name. */
const TYPE_OF_ENDING: Readonly<Record<string, string>> = {
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".webp": "image/webp",
  ".gif": "image/gif",
};

/** A file of the fixtures as it is on the disk, under its own name or another. */
export function fileAt(path: string, name = basename(path)): GivenFile {
  return { name, mimeType: TYPE_OF_ENDING[extname(path)] ?? "", buffer: readFileSync(path) };
}

export function mapOf(image: FixtureImage, name?: string): GivenMap {
  return { ...fileAt(image.path, name), width: image.width, height: image.height };
}

export const dropZone = (page: Page) => page.getByTestId("drop-zone");
export const mapHeader = (page: Page) => page.getByRole("region", { name: "Map details" });
export const panel = (page: Page) => page.getByRole("complementary", { name: "Steps" });
/** The header button of a step of the panel, by the step's title. */
export const stepHeader = (page: Page, title: string) =>
  panel(page).getByRole("button", { name: new RegExp(title) });
export const chooseButton = (page: Page) => dropZone(page).getByRole("button", { name: "Choose an image" });
/** The drawing of the loaded map; its accessible name is the file's name. */
export const drawing = (page: Page, name: string) => mapArea(page).getByRole("img", { name, exact: true });

/** Chooses a file in the browser's picker, opened by the button given. */
export async function choose(page: Page, button: Locator, file: GivenFile): Promise<void> {
  const chooser = page.waitForEvent("filechooser");
  await button.click();
  await (await chooser).setFiles(file);
}

/** Loads a map through the drop zone's picker and waits until it is on the screen. */
export async function loadByPicker(page: Page, map: GivenMap): Promise<void> {
  await choose(page, chooseButton(page), map);
  await expect(drawing(page, map.name)).toBeVisible();
}

/** The address of the image drawn: the object URL of the file the page holds. */
export async function shownAddress(page: Page, name: string): Promise<string> {
  const address = await drawing(page, name).locator("image").getAttribute("href");
  expect(address, "the address of the image drawn").toMatch(/^blob:/);
  return address ?? "";
}
