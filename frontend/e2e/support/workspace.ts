// What every end-to-end test starts from: the guarded `test`, and opening the workspace.
import { expect, test as base, type Page, type Response } from "@playwright/test";

import type { Settings } from "../../src/contract/generated/api";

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
