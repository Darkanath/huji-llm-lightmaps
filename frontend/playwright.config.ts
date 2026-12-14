// The end-to-end tests (specs/002-ui-workspace/research.md R14): Chromium against the
// running containers, each test at the laptop width, 1280 pixels, in both themes (tablet and other widths are out of scope from 2026-12-12). Run them with
// `npm run e2e` (scripts/e2e.mjs), which sets the stand-in's scenario and starts what is
// needed; nothing is started from here.
import { defineConfig, devices, type Project } from "@playwright/test";

import { PREFERENCES_KEY, type Preferences, type Theme } from "./src/preferences/preferences";

/** Where the screen is served. Only this origin may be requested by a test. */
const baseURL = process.env["E2E_BASE_URL"] ?? "http://localhost:8080";

/** The scenario the runner started the stand-in with; it names this run's output folders. */
const scenario = process.env["E2E_SCENARIO"] ?? "success";

/**
 * The one special case: a test tagged with this runs in the first project only. It is for
 * tests of what does not depend on width or theme and is slow, as those that restart the
 * stand-in are (e2e/stories/us7-configuration.spec.ts).
 */
const ONE_PROJECT_TAG = "@one-project";
const ONE_PROJECT = { width: 1280, theme: "dark" } as const;

/**
 * A test tagged with this runs in that project's theme only. It is for
 * tests of what depends on the width and not on the theme and is slow, as the timings of
 * e2e/stories/performance.spec.ts are.
 */
const ONE_THEME_TAG = "@one-theme";

/** The tags a project of this width and theme leaves out; null when it runs everything. */
function leftOut(width: number, theme: Theme): RegExp | null {
  const tags = [
    ...(width === ONE_PROJECT.width && theme === ONE_PROJECT.theme ? [] : [ONE_PROJECT_TAG]),
    ...(theme === ONE_PROJECT.theme ? [] : [ONE_THEME_TAG]),
  ];
  return tags.length === 0 ? null : new RegExp(tags.join("|"));
}

/** The height of the window; the width is the laptop's. */
const HEIGHT = 800;

/**
 * A project of one width and one theme. The theme is the user's remembered one: the
 * browser starts with the preference stored, as it is after the user chose that theme.
 */
function project(width: number, theme: Theme): Project {
  const remembered: Preferences = { lastModelId: null, showToolCalls: null, theme, segmentMap: null };
  const grepInvert = leftOut(width, theme);
  return {
    name: `${width}-${theme}`,
    ...(grepInvert === null ? {} : { grepInvert }),
    use: {
      ...devices["Desktop Chrome"],
      viewport: { width, height: HEIGHT },
      colorScheme: theme,
      storageState: {
        cookies: [],
        origins: [
          {
            origin: new URL(baseURL).origin,
            localStorage: [{ name: PREFERENCES_KEY, value: JSON.stringify(remembered) }],
          },
        ],
      },
    },
  };
}

export default defineConfig({
  testDir: "e2e",
  outputDir: `test-results/${scenario}`,
  // One stand-in serves every test, and some tests stop it: one test at a time.
  workers: 1,
  fullyParallel: false,
  forbidOnly: true,
  retries: 0,
  reporter: [["list"], ["html", { outputFolder: `playwright-report/${scenario}`, open: "never" }]],
  use: {
    baseURL,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [project(1280, "dark"), project(1280, "light")],
});
