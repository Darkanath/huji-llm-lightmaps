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

/**
 * Drops files on the target: a real drop, with a `DataTransfer` made in the page from the
 * files' own bytes, entered, held over and released. `whileOver` runs while it is held.
 */
export async function drop(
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

// ---------------------------------------------------------------------------------------
// The two layouts (FR-095, FR-096)
// ---------------------------------------------------------------------------------------

/** The button of the top bar that opens and closes the drawer; there only below the switch width. */
export const drawerButton = (page: Page) => page.getByRole("banner").getByRole("button", { name: "Steps" });

/**
 * Whether the panel is a drawer in this window. The page says which layout it is in; the
 * width at which it switches is a token of the design system, never a number of a test.
 */
export async function hasDrawer(page: Page): Promise<boolean> {
  return (await page.locator('[data-layout="drawer"]').count()) > 0;
}

/** Whether the drawer is open. False where the panel is fixed beside the map. */
export async function drawerOpen(page: Page): Promise<boolean> {
  return (await hasDrawer(page)) && (await drawerButton(page).getAttribute("aria-expanded")) === "true";
}

/**
 * Brings the panel within reach, as a user does before using it: where it is a drawer and
 * closed, its button is pressed. Beside a fixed panel, and with the drawer open, nothing.
 */
export async function showPanel(page: Page): Promise<void> {
  if (!(await hasDrawer(page))) return;
  if (!(await drawerOpen(page))) await drawerButton(page).click();
  await expect(drawerButton(page)).toHaveAttribute("aria-expanded", "true");
  await drawerAtRest(page);
  await expect(panel(page)).toBeVisible();
}

/** The drawer has finished sliding: what is in it is where it stays, or is out of sight. */
async function drawerAtRest(page: Page): Promise<void> {
  await page
    .locator('[data-layout="drawer"] aside')
    .evaluate((drawer) => Promise.all(drawer.getAnimations().map((motion) => motion.finished.catch(() => undefined))));
}

/**
 * Brings the map column (the map header, the map, the legend, the status area) within
 * reach: where the panel is a drawer and open, it is closed with its button.
 */
export async function showMapColumn(page: Page): Promise<void> {
  if (!(await hasDrawer(page))) return;
  if (await drawerOpen(page)) await drawerButton(page).click();
  await expect(drawerButton(page)).toHaveAttribute("aria-expanded", "false");
  await drawerAtRest(page);
  await expect(panel(page)).toBeHidden();
}

// ---------------------------------------------------------------------------------------
// The Simulated marker
// ---------------------------------------------------------------------------------------

/** The marker of the top bar that says the backend is simulated (FR-011). */
export const simulatedMarker = (page: Page) => page.getByRole("banner").getByText("Simulated", { exact: true });

/**
 * The marker is on the screen in the page's present state, in view without scrolling, and
 * nothing in it dismisses it (FR-011, SC-016). The scenario tests call this in every state
 * they pass through.
 */
export async function expectSimulatedMarker(page: Page): Promise<void> {
  const marker = simulatedMarker(page);
  await expect(marker).toBeVisible();
  await expect(marker).toBeInViewport({ ratio: 1 });
  // A marker, not a control: it holds nothing to press, and is inside nothing that is pressed.
  await expect(marker.locator("button, a, [role=button]")).toHaveCount(0);
  await expect(marker.locator("xpath=ancestor::*[self::button or self::a or @role='button']")).toHaveCount(0);
}
