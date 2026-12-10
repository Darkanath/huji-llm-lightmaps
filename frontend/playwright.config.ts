// The end-to-end tests (specs/002-ui-workspace/research.md R14): Chromium against the
// running containers, each test at two widths and in both themes. Run them with
// `npm run e2e` (scripts/e2e.mjs), which sets the stand-in's scenario and starts what is
// needed; nothing is started from here.
import { defineConfig, devices, type Project } from "@playwright/test";

import { PREFERENCES_KEY, type Preferences, type Theme } from "./src/preferences/preferences";

/** Where the screen is served. Only this origin may be requested by a test. */
const baseURL = process.env["E2E_BASE_URL"] ?? "http://localhost:8080";

/** The scenario the runner started the stand-in with; it names this run's output folders. */
const scenario = process.env["E2E_SCENARIO"] ?? "success";

/** The height of the window; the widths are the two of the plan. */
const HEIGHT = 800;

/**
 * A project of one width and one theme. The theme is the user's remembered one: the
 * browser starts with the preference stored, as it is after the user chose that theme.
 */
function project(width: number, theme: Theme): Project {
  const remembered: Preferences = { lastModelId: null, showToolCalls: null, theme };
  return {
    name: `${width}-${theme}`,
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
  projects: [project(1280, "dark"), project(1280, "light"), project(768, "dark"), project(768, "light")],
});
