// The shell, through nginx (T058): the workspace opens with the area of the drop zone, the
// Simulated marker and one indicator for each provider the settings list; with the backend
// stopped it shows the settings error with Retry, and Retry loads the workspace in place
// once the backend is back. Every state passes the axe check.
import { startStandin, stopStandin } from "../../scripts/stack.mjs";
import { expectNoAxeViolations } from "../support/axe";
import {
  expect,
  mapArea,
  openWorkspace,
  providerIndicators,
  settingsDuring,
  settingsError,
  showPanel,
  test,
} from "../support/workspace";

// The second test stops the one stand-in: nothing else may run beside it.
test.describe.configure({ mode: "serial" });

test("the workspace opens with the drop zone's area, the Simulated marker and the provider indicators", async ({
  page,
  colorScheme,
}) => {
  const settings = await openWorkspace(page);

  // The top bar: the name, the marker, and the indicators as the settings list them.
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  expect(settings.simulated, "the stand-in says it is simulated").toBe(true);
  await expect(page.getByRole("banner").getByText("Simulated", { exact: true })).toBeVisible();

  expect(settings.providers.length).toBeGreaterThan(0);
  const indicators = providerIndicators(page).getByRole("listitem");
  await expect(indicators).toHaveCount(settings.providers.length);
  for (const [index, provider] of settings.providers.entries()) {
    await expect(indicators.nth(index)).toContainText(provider.name);
    await expect(indicators.nth(index)).toBeVisible();
  }

  // The project's theme is the remembered one, and the switch agrees with what is seen.
  await expect(page.locator("html")).toHaveAttribute("data-theme", colorScheme ?? "");
  const themeSwitch = page.getByRole("switch", { name: "Dark theme" });
  await expect(themeSwitch).toBeChecked({ checked: colorScheme === "dark" });

  // The area of the drop zone: there, with neither the loading notice nor an error in it.
  await expect(mapArea(page)).toBeVisible();
  await expect(mapArea(page).getByRole("progressbar")).toHaveCount(0);
  await expect(mapArea(page).getByRole("alert")).toHaveCount(0);

  // The four steps of the panel; where it is a drawer, behind its button.
  await showPanel(page);
  await expect(page.getByRole("complementary", { name: "Steps" })).toBeVisible();

  await expectNoAxeViolations(page);
});

test("changing the theme is instant: no frame mixes the two themes", async ({ page }) => {
  await openWorkspace(page);

  for (let turn = 0; turn < 2; turn += 1) {
    // Clicked and read in the same task, before the browser can draw a frame.
    const atOnce = await page.evaluate(() => {
      const paint = () =>
        Array.from(document.querySelectorAll<HTMLElement>("body, body *"), (element) => {
          const style = getComputedStyle(element);
          return [style.backgroundColor, style.color, style.borderTopColor, style.transform].join(" ");
        });
      const control = document.querySelector<HTMLElement>('[role="switch"]');
      const before = document.documentElement.getAttribute("data-theme");
      control?.click();
      return {
        changed: document.documentElement.getAttribute("data-theme") !== before,
        marked: document.documentElement.hasAttribute("data-theme-changing"),
        transitions: document.getAnimations().length,
        paint: paint(),
      };
    });
    expect(atOnce.changed, "the theme changed with the click").toBe(true);
    expect(atOnce.marked, "the mark is gone once the theme is applied").toBe(false);
    expect(atOnce.transitions, "transitions running after the click").toBe(0);

    // Long after any transition would have ended, every colour is what it was at once.
    await page.waitForTimeout(700);
    const settled = await page.evaluate(() =>
      Array.from(document.querySelectorAll<HTMLElement>("body, body *"), (element) => {
        const style = getComputedStyle(element);
        return [style.backgroundColor, style.color, style.borderTopColor, style.transform].join(" ");
      }),
    );
    expect(atOnce.paint).toEqual(settled);
  }
  // Other changes of state keep their transitions: only the change of theme is instant.
  const button = page.getByRole("button", { name: /choose/i });
  expect(await button.evaluate((element) => getComputedStyle(element).transitionDuration)).not.toMatch(/^0s(, 0s)*$/);
});

test("with the backend stopped the settings error and Retry appear, and Retry loads the workspace in place", async ({
  page,
}) => {
  // Stopping, starting and the health check take longer than a test usually may.
  test.setTimeout(240_000);
  await openWorkspace(page);

  try {
    stopStandin();
    await page.reload();

    const error = settingsError(page);
    // nginx answers only once it has given up on the backend's address, and its waits for
    // the name and for the connection are the long ones it has by default.
    await expect(error).toBeVisible({ timeout: 100_000 });
    const retry = error.getByRole("button", { name: "Retry" });
    await expect(retry).toBeVisible();
    // No settings: no marker and no indicator.
    await expect(providerIndicators(page)).toHaveCount(0);
    await expect(page.getByRole("banner").getByText("Simulated", { exact: true })).toHaveCount(0);
    await expectNoAxeViolations(page);

    // A mark on this document: it is gone if the page is loaded again.
    await page.evaluate(() => {
      document.documentElement.setAttribute("data-e2e-same-document", "yes");
    });

    await startStandin();
    const settings = await settingsDuring(page, () => retry.click());

    await expect(error).toHaveCount(0);
    await expect(providerIndicators(page).getByRole("listitem")).toHaveCount(settings.providers.length);
    await expect(page.getByRole("banner").getByText("Simulated", { exact: true })).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("data-e2e-same-document", "yes");
    await expectNoAxeViolations(page);
  } finally {
    // Whatever happened, the backend runs again for the tests that follow.
    await startStandin();
  }
});
