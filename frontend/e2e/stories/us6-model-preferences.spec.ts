// User Story 6, through nginx (T103): acceptance scenarios 1 to 8 of spec.md. The models are
// listed as the backend configures them; a provider without a key is listed and cannot be
// chosen (the stand-in's "provider without a key" scenario); a reload restores the model of
// the last trace, the tool-call setting and the theme, and no map, grid, trace or feed
// (SC-013); the browser asks before the page is left only while a trace runs or a result is
// not downloaded; with the browser's storage disabled the screen uses the configured
// defaults and shows no error; and nothing anywhere asks for a key or a budget.
//
// Every provider, model, name and default expected is taken from the Settings the page
// itself received. The projects start with a theme remembered (playwright.config.ts); the
// tests that are about a first visit start with nothing remembered instead.
import type { Dialog, Page } from "@playwright/test";

import type { Settings } from "../../src/contract/generated/api";
import { PREFERENCES_KEY } from "../../src/preferences/preferences";
import { expect, test } from "../fixtures/images";
import { expectNoAxeViolations } from "../support/axe";
import {
  choose,
  chooseButton,
  drawing,
  dropZone,
  mapOf,
  openWorkspace,
  panel,
  providerIndicators,
  settingsDuring,
  showPanel,
  stepHeader,
  type GivenMap,
} from "../support/workspace";

/** A browser that has never been here: nothing is remembered. */
const FIRST_VISIT = { cookies: [], origins: [] };

// ---------------------------------------------------------------------------------------
// The parts of the screen
// ---------------------------------------------------------------------------------------

const html = (page: Page) => page.locator("html");
const themeSwitch = (page: Page) => page.getByRole("switch", { name: "Dark theme" });
const gridStep = (page: Page) => panel(page).getByRole("region", { name: "Grid" });
const modelStep = (page: Page) => panel(page).getByRole("region", { name: "Model", exact: true });
const exportStep = (page: Page) => panel(page).getByRole("region", { name: "Export" });
const modelList = (page: Page) => modelStep(page).getByRole("radiogroup", { name: "Model" });
const groups = (page: Page) => modelList(page).getByRole("group");
const toolCalls = (page: Page) => modelStep(page).getByRole("checkbox", { name: /tool calls/i });
const startButton = (page: Page) => modelStep(page).getByRole("button", { name: "Start trace" });
const cancelButton = (page: Page) => modelStep(page).getByRole("button", { name: "Cancel trace" });
const downloadButton = (page: Page) => exportStep(page).getByRole("button", { name: "Download Universal VTT file" });
const statusArea = (page: Page) => page.getByRole("region", { name: "Trace status" });
const liveStatus = (page: Page) => statusArea(page).getByRole("status");
const lastUsed = (page: Page) => modelStep(page).getByText("Last used", { exact: true });
const drawn = (page: Page, map: GivenMap) => drawing(page, map.name).locator('[data-layer="geometry"] [data-shape]');

/** What the browser's storage holds for this page, parsed: every key, and the preferences. */
async function stored(page: Page): Promise<{ keys: string[]; preferences: Record<string, unknown> | null }> {
  return page.evaluate((key) => {
    const text = window.localStorage.getItem(key);
    return {
      keys: Object.keys(window.localStorage),
      preferences: text === null ? null : (JSON.parse(text) as Record<string, unknown>),
    };
  }, PREFERENCES_KEY);
}

/** The models that can be chosen, in the order listed: those of providers with a key. */
const selectable = (settings: Settings) =>
  settings.providers.filter((provider) => provider.key_present).flatMap((provider) => provider.models);

// ---------------------------------------------------------------------------------------
// Getting to the Model step, and to a result
// ---------------------------------------------------------------------------------------

/** Loads the map and confirms a grid of 10 columns: the Model step is open. */
async function withGrid(page: Page, map: GivenMap): Promise<void> {
  await choose(page, chooseButton(page), map);
  await expect(drawing(page, map.name)).toBeVisible();
  await expect(gridStep(page).getByText("Looking for a grid in the image")).toHaveCount(0);
  await gridStep(page).getByRole("textbox", { name: "Columns" }).fill("10");
  await gridStep(page).getByRole("button", { name: "Confirm grid" }).click();
  await expect(stepHeader(page, "Model")).toHaveAttribute("aria-expanded", "true");
}

/** Runs a whole trace with that model: it is complete, and the Export step is open. */
async function trace(page: Page, modelName: string): Promise<void> {
  await modelList(page).getByRole("radio", { name: modelName }).check();
  await startButton(page).click();
  await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true", { timeout: 15_000 });
  await expect(liveStatus(page)).toContainText("Trace complete");
}

// ---------------------------------------------------------------------------------------
// Leaving the page
// ---------------------------------------------------------------------------------------

/**
 * Every question the browser asks from now on, by its type. Each is answered at once:
 * accepted, so that the page is left, unless `stay` says otherwise.
 */
function questions(page: Page, answer: "leave" | "stay" = "leave"): string[] {
  const asked: string[] = [];
  page.on("dialog", (dialog: Dialog) => {
    asked.push(dialog.type());
    void (answer === "leave" ? dialog.accept() : dialog.dismiss());
  });
  return asked;
}

/** Reloads the page, as the user would, and waits for the settings of the new page. */
function reload(page: Page): Promise<Settings> {
  return settingsDuring(page, () => page.reload());
}

// ---------------------------------------------------------------------------------------
// Scenario 1: the list as configured
// ---------------------------------------------------------------------------------------

test("the models are single-choice options grouped by provider, exactly as the backend reported them", async ({
  page,
  images,
}) => {
  const settings = await openWorkspace(page);
  await withGrid(page, mapOf(images.map1000x800));

  expect(settings.providers.length).toBeGreaterThan(1);
  await expect(groups(page)).toHaveCount(settings.providers.length);
  for (const [index, provider] of settings.providers.entries()) {
    const group = groups(page).nth(index);
    await expect(group.locator("legend")).toContainText(provider.name);
    const radios = group.getByRole("radio");
    await expect(radios).toHaveCount(provider.models.length);
    for (const [at, model] of provider.models.entries()) {
      await expect(radios.nth(at)).toHaveAccessibleName(model.name);
      await expect(radios.nth(at)).toHaveValue(model.id);
      const row = group.locator("label").nth(at);
      if (model.description !== undefined && model.description !== null) {
        await expect(row).toContainText(model.description);
      }
    }
  }
  // One list: every radio shares one name, so one choice at a time.
  const all = modelList(page).getByRole("radio");
  await expect(all).toHaveCount(settings.providers.flatMap((provider) => provider.models).length);
  const names = await all.evaluateAll((inputs) => [...new Set(inputs.map((input) => (input as HTMLInputElement).name))]);
  expect(names).toHaveLength(1);

  const [first, second] = selectable(settings);
  if (first === undefined || second === undefined) throw new Error("The settings offer fewer than two models.");
  await all.and(page.locator(`[value="${first.id}"]`)).check();
  await all.and(page.locator(`[value="${second.id}"]`)).check();
  await expect(modelList(page).getByRole("radio", { checked: true })).toHaveCount(1);
  await expect(stepHeader(page, "Model")).toContainText(second.name);
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// Scenario 2 and 4: a provider without a key
// ---------------------------------------------------------------------------------------

test.describe("with a provider that has no key", { tag: "@scenario:no-key" }, () => {
  test("its indicator says so, its models are listed and cannot be selected, and the reason is beside them", async ({
    page,
    images,
  }) => {
    const settings = await openWorkspace(page);
    const without = settings.providers.filter((provider) => !provider.key_present);
    const withKey = settings.providers.filter((provider) => provider.key_present);
    expect(without, "the scenario reports one provider without a key").toHaveLength(1);
    expect(withKey.length).toBeGreaterThan(0);

    // The top bar: in words, for each provider.
    const indicators = providerIndicators(page).getByRole("listitem");
    for (const [index, provider] of settings.providers.entries()) {
      await expect(indicators.nth(index)).toHaveText(`${provider.name} · ${provider.key_present ? "key set" : "no key"}`);
    }

    await withGrid(page, mapOf(images.map1000x800));
    for (const [index, provider] of settings.providers.entries()) {
      const group = groups(page).nth(index);
      const radios = group.getByRole("radio");
      // Listed all the same, by name and in order.
      await expect(radios).toHaveCount(provider.models.length);
      for (const [at, model] of provider.models.entries()) {
        await expect(radios.nth(at)).toHaveAccessibleName(model.name);
        await expect(radios.nth(at)).toBeEnabled({ enabled: provider.key_present });
      }
      if (provider.key_present) {
        await expect(group.locator("legend")).toHaveText(provider.name);
      } else {
        await expect(group.locator("legend")).toHaveText(`${provider.name} · no API key`);
        await expect(radios.first()).toHaveAccessibleDescription(/no API key/);
      }
    }

    // Not by pointer: a click on its row selects nothing.
    const refused = groups(page).nth(settings.providers.indexOf(without[0] as Settings["providers"][number]));
    await refused.locator("label").first().click({ force: true });
    await expect(modelList(page).getByRole("radio", { checked: true })).toHaveCount(0);
    // Not by keyboard: the arrows go round the models that can be selected, and only those.
    const offered = selectable(settings);
    await modelList(page)
      .getByRole("radio", { name: (offered[0] as (typeof offered)[number]).name })
      .focus();
    for (const expected of [...offered.slice(1), offered[0]]) {
      await page.keyboard.press("ArrowDown");
      await expect(modelList(page).getByRole("radio", { checked: true })).toHaveValue((expected as (typeof offered)[number]).id);
    }
    await expectNoAxeViolations(page);

    // A model of a provider with a key still traces.
    await startButton(page).click();
    await expect(cancelButton(page)).toBeVisible();
  });

  test("a remembered model whose provider has no key now is not selected, and Start trace waits for a choice", async ({
    page,
    images,
  }) => {
    const settings = await openWorkspace(page);
    const gone = settings.providers.find((provider) => !provider.key_present)?.models[0];
    if (gone === undefined) throw new Error("The scenario reports no provider without a key.");
    // As an earlier visit left it, when that provider still had its key.
    await page.evaluate(
      ([key, modelId]) => {
        const remembered = JSON.parse(window.localStorage.getItem(key as string) ?? "{}") as Record<string, unknown>;
        window.localStorage.setItem(key as string, JSON.stringify({ ...remembered, lastModelId: modelId }));
      },
      [PREFERENCES_KEY, gone.id],
    );
    await reload(page);
    await withGrid(page, mapOf(images.map1000x800));

    await expect(modelList(page).getByRole("radio", { checked: true })).toHaveCount(0);
    await expect(lastUsed(page)).toHaveCount(0);
    await expect(startButton(page)).toHaveAttribute("aria-disabled", "true");
    await expect(startButton(page)).toHaveAccessibleDescription(/model/i);
    await expectNoAxeViolations(page);

    const chosen = selectable(settings)[0];
    if (chosen === undefined) throw new Error("The settings offer no model that can be selected.");
    await modelList(page).getByRole("radio", { name: chosen.name }).check();
    await expect(startButton(page)).not.toHaveAttribute("aria-disabled", "true");
    await expectNoAxeViolations(page);
  });
});

test("a remembered model that is no longer offered is not selected", async ({ page, images }) => {
  await openWorkspace(page);
  await page.evaluate((key) => {
    const remembered = JSON.parse(window.localStorage.getItem(key) ?? "{}") as Record<string, unknown>;
    window.localStorage.setItem(key, JSON.stringify({ ...remembered, lastModelId: "a-model-of-last-year" }));
  }, PREFERENCES_KEY);
  await reload(page);
  await withGrid(page, mapOf(images.map1000x800));
  await expect(modelList(page).getByRole("radio", { checked: true })).toHaveCount(0);
  await expect(lastUsed(page)).toHaveCount(0);
  await expect(startButton(page)).toHaveAttribute("aria-disabled", "true");
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// Scenarios 3, 5 and 6: what a reload keeps
// ---------------------------------------------------------------------------------------

test("a reload restores the model of the last trace, the tool-call setting and the theme, and no map, grid, trace or feed", async ({
  page,
  images,
  colorScheme,
}) => {
  const map = mapOf(images.map1000x800);
  const settings = await openWorkspace(page);
  const questionsAsked = questions(page);

  // The three, each changed from what the page opened with.
  const model = selectable(settings).at(-1);
  if (model === undefined) throw new Error("The settings offer no model that can be selected.");
  const otherTheme = colorScheme === "dark" ? "light" : "dark";
  await themeSwitch(page).click();
  await expect(html(page)).toHaveAttribute("data-theme", otherTheme);
  await expectNoAxeViolations(page);
  await withGrid(page, map);
  await expect(toolCalls(page)).toBeChecked({ checked: settings.default_show_tool_calls });
  await toolCalls(page).click();

  // Selecting is not using: the model is remembered when its trace starts.
  await modelList(page).getByRole("radio", { name: model.name }).check();
  expect((await stored(page)).preferences?.["lastModelId"] ?? null).toBeNull();
  await trace(page, model.name);
  expect(await drawn(page, map).count()).toBeGreaterThan(0);
  await expect(page.getByRole("region", { name: "Model thinking" }).getByRole("listitem").first()).toBeVisible();
  await expectNoAxeViolations(page);

  // Exactly these are kept, under one key (FR-089): the three, and from feature 004 whether
  // to segment the map, which nothing here has set.
  expect(await stored(page)).toEqual({
    keys: [PREFERENCES_KEY],
    preferences: {
      lastModelId: model.id,
      showToolCalls: !settings.default_show_tool_calls,
      theme: otherTheme,
      segmentMap: null,
    },
  });
  expect(await page.evaluate(() => window.sessionStorage.length)).toBe(0);

  // The result is not downloaded, so the browser asks; the user confirms leaving.
  await reload(page);
  expect(questionsAsked).toEqual(["beforeunload"]);

  // No map, no grid, no trace, no feed (FR-090): the workspace as it first opens.
  await expect(dropZone(page)).toBeVisible();
  await expect(page.getByRole("img", { name: map.name })).toHaveCount(0);
  // The status area is as before any trace: no outcome, no counts, no model, no feed.
  await expect(statusArea(page)).toContainText("No trace yet");
  await expect(statusArea(page)).not.toContainText("Trace complete");
  await expect(statusArea(page)).not.toContainText(model.name);
  await expect(page.getByRole("region", { name: "Model thinking" }).getByRole("listitem")).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Model thinking" })).toHaveCount(0);
  await expect(page.locator('[data-layer="geometry"]')).toHaveCount(0);
  await showPanel(page);
  await expect(stepHeader(page, "Map image")).toHaveAttribute("aria-expanded", "true");
  for (const title of ["Grid", "Model", "Export"]) {
    await expect(stepHeader(page, title)).toHaveAttribute("aria-disabled", "true");
  }
  // The restored model is already named in its step's header; nothing of a grid or a result is.
  await expect(stepHeader(page, "Model")).toContainText(model.name);
  await expect(stepHeader(page, "Grid")).not.toContainText(/×|px|confirmed/);
  await expect(stepHeader(page, "Export")).not.toContainText(/Ready|Downloaded|Incomplete/);
  // The theme is as it was left, from the first moment.
  await expect(html(page)).toHaveAttribute("data-theme", otherTheme);
  await expect(themeSwitch(page)).toBeChecked({ checked: otherTheme === "dark" });
  await expectNoAxeViolations(page);
  // Nothing to lose now: leaving is not asked about.
  await reload(page);
  expect(questionsAsked).toEqual(["beforeunload"]);

  // With a map loaded again, the Model step shows the other two.
  await withGrid(page, map);
  await expect(modelList(page).getByRole("radio", { checked: true })).toHaveValue(model.id);
  await expect(modelList(page).getByRole("radio", { name: model.name })).toBeChecked();
  await expect(lastUsed(page)).toHaveCount(1);
  await expect(modelStep(page).locator("label").filter({ hasText: "Last used" })).toContainText(model.name);
  await expect(modelList(page).getByRole("radio", { name: model.name })).toHaveAccessibleDescription(/Last used/);
  await expect(toolCalls(page)).toBeChecked({ checked: !settings.default_show_tool_calls });
  await expect(startButton(page)).not.toHaveAttribute("aria-disabled", "true");
  await expect(stepHeader(page, "Export")).toContainText("Nothing to export");
  await expectNoAxeViolations(page);
});

test.describe("on a first visit", () => {
  test.use({ storageState: FIRST_VISIT });

  test("nothing is selected or marked, the configured defaults are shown, and nothing is stored until something is changed", async ({
    page,
    images,
  }) => {
    const settings = await openWorkspace(page);
    await expect(html(page)).toHaveAttribute("data-theme", settings.default_theme);
    expect(await stored(page)).toEqual({ keys: [], preferences: null });

    await withGrid(page, mapOf(images.map1000x800));
    await expect(modelList(page).getByRole("radio", { checked: true })).toHaveCount(0);
    await expect(lastUsed(page)).toHaveCount(0);
    await expect(toolCalls(page)).toBeChecked({ checked: settings.default_show_tool_calls });
    await expect(startButton(page)).toHaveAttribute("aria-disabled", "true");
    expect(await stored(page)).toEqual({ keys: [], preferences: null });
    await expectNoAxeViolations(page);

    await themeSwitch(page).click();
    const other = settings.default_theme === "dark" ? "light" : "dark";
    expect((await stored(page)).preferences).toEqual({
      lastModelId: null,
      showToolCalls: null,
      theme: other,
      segmentMap: null,
    });
    await expectNoAxeViolations(page);
  });
});

// ---------------------------------------------------------------------------------------
// Scenario 8: the leave confirmation
// ---------------------------------------------------------------------------------------

test("leaving is not asked about with nothing to lose: an empty workspace, a map, a confirmed grid, a selected model", async ({
  page,
  images,
}) => {
  const settings = await openWorkspace(page);
  const asked = questions(page);
  await themeSwitch(page).click();
  await reload(page);

  await withGrid(page, mapOf(images.map1000x800));
  await modelList(page)
    .getByRole("radio", { name: (selectable(settings)[0] as Settings["providers"][number]["models"][number]).name })
    .check();
  await reload(page);
  await expect(dropZone(page)).toBeVisible();
  expect(asked).toEqual([]);
  await expectNoAxeViolations(page);
});

test("leaving is asked about while a trace runs, and staying keeps the trace", async ({ page, images }) => {
  const map = mapOf(images.map1000x800);
  const settings = await openWorkspace(page);
  await withGrid(page, map);
  await modelList(page)
    .getByRole("radio", { name: (selectable(settings)[0] as Settings["providers"][number]["models"][number]).name })
    .check();
  const asked = questions(page, "stay");
  await startButton(page).click();
  await expect(cancelButton(page)).toBeVisible();

  // The user reloads, is asked, and stays.
  const question = page.waitForEvent("dialog");
  void page.evaluate(() => window.location.reload()).catch(() => undefined);
  expect((await question).type()).toBe("beforeunload");
  // The page was not left: the same map, and the trace goes on to its end.
  await expect(drawing(page, map.name)).toBeVisible();
  await expect(liveStatus(page)).toContainText("Trace complete", { timeout: 15_000 });
  expect(await drawn(page, map).count()).toBeGreaterThan(0);
  expect(asked).toEqual(["beforeunload"]);
  await expectNoAxeViolations(page);
});

test("leaving is asked about while a result is not downloaded, on reload and on closing, and not once it is downloaded", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  const settings = await openWorkspace(page);
  await withGrid(page, map);
  await trace(page, (selectable(settings)[0] as Settings["providers"][number]["models"][number]).name);
  const asked = questions(page, "stay");

  // Reload: asked, and the user stays.
  let question = page.waitForEvent("dialog");
  void page.evaluate(() => window.location.reload()).catch(() => undefined);
  expect((await question).type()).toBe("beforeunload");
  await expect(drawing(page, map.name)).toBeVisible();

  // Closing the page: asked the same, and the user stays.
  question = page.waitForEvent("dialog");
  void page.close({ runBeforeUnload: true });
  expect((await question).type()).toBe("beforeunload");
  await expect(drawing(page, map.name)).toBeVisible();
  expect(asked).toEqual(["beforeunload", "beforeunload"]);

  // Downloaded: nothing is left to lose, and the reload is not asked about.
  const saving = page.waitForEvent("download");
  await downloadButton(page).click();
  await saving;
  await expect(stepHeader(page, "Export")).toContainText("Downloaded");
  await reload(page);
  await expect(dropZone(page)).toBeVisible();
  expect(asked).toEqual(["beforeunload", "beforeunload"]);
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// The browser's storage is disabled
// ---------------------------------------------------------------------------------------

test.describe("with the browser's storage disabled", () => {
  test.use({ storageState: FIRST_VISIT });

  test("the screen uses the configured defaults, shows no error, and works for the visit", async ({
    page,
    context,
    images,
  }) => {
    // As a browser that blocks storage for the site does it: reading the property throws.
    await context.addInitScript(() => {
      for (const name of ["localStorage", "sessionStorage"] as const) {
        Object.defineProperty(window, name, {
          configurable: true,
          get() {
            throw new DOMException("The operation is insecure.", "SecurityError");
          },
        });
      }
    });
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("console", (message) => {
      if (message.type() === "error") errors.push(message.text());
    });

    const map = mapOf(images.map1000x800);
    const settings = await openWorkspace(page);
    expect(await page.evaluate(() => {
      try {
        return typeof window.localStorage;
      } catch {
        return "blocked";
      }
    })).toBe("blocked");

    // The configured defaults, and nothing said about the storage.
    await expect(html(page)).toHaveAttribute("data-theme", settings.default_theme);
    await expect(page.getByRole("alert")).toHaveCount(0);
    await withGrid(page, map);
    await expect(toolCalls(page)).toBeChecked({ checked: settings.default_show_tool_calls });
    await expect(modelList(page).getByRole("radio", { checked: true })).toHaveCount(0);
    await expect(lastUsed(page)).toHaveCount(0);
    await expectNoAxeViolations(page);

    // Everything works for this visit: the theme, the setting, a trace, the mark.
    const other = settings.default_theme === "dark" ? "light" : "dark";
    await themeSwitch(page).click();
    await expect(html(page)).toHaveAttribute("data-theme", other);
    await toolCalls(page).click();
    const model = selectable(settings)[0];
    if (model === undefined) throw new Error("The settings offer no model that can be selected.");
    await trace(page, model.name);
    await stepHeader(page, "Model").click();
    await expect(lastUsed(page)).toHaveCount(1);
    await expect(page.getByRole("alert")).toHaveCount(0);
    await expectNoAxeViolations(page);

    // Nothing was remembered: the next visit opens with the defaults again.
    questions(page);
    await reload(page);
    await expect(html(page)).toHaveAttribute("data-theme", settings.default_theme);
    await expect(page.getByRole("alert")).toHaveCount(0);
    await withGrid(page, map);
    await expect(toolCalls(page)).toBeChecked({ checked: settings.default_show_tool_calls });
    await expect(modelList(page).getByRole("radio", { checked: true })).toHaveCount(0);
    await expectNoAxeViolations(page);
    expect(errors).toEqual([]);
  });
});

// ---------------------------------------------------------------------------------------
// Scenario 7: nothing asks for a key or a budget
// ---------------------------------------------------------------------------------------

test("no control and no screen anywhere asks for an API key or a budget cap", async ({ page, images }) => {
  const map = mapOf(images.map1000x800);
  const settings = await openWorkspace(page);

  /** Every control on the page now, by what it is and what it is called. */
  const controls = () =>
    page
      .locator("input, select, textarea, button, a[href], [role=switch], [role=textbox], [contenteditable=true]")
      .evaluateAll((elements) =>
        elements.map((element) => {
          const input = element as HTMLInputElement;
          const labelled = input.labels?.[0]?.textContent ?? "";
          return {
            kind: element.tagName === "INPUT" ? `input:${input.type}` : element.tagName.toLowerCase(),
            name: `${element.getAttribute("aria-label") ?? ""} ${labelled} ${element.textContent ?? ""} ${input.placeholder ?? ""}`,
          };
        }),
      );
  const sensitive = /\b(api[ -]?key|key|secret|token|password|budget|cap|limit|spend|cost)\b/i;

  async function nothingAsksHere(where: string): Promise<void> {
    const found = await controls();
    expect(found.length, `controls ${where}`).toBeGreaterThan(0);
    expect(found.filter((control) => sensitive.test(control.name)), `controls ${where} that name a key or a budget`).toEqual([]);
    // No field for a secret, and no link to another screen.
    expect(found.filter((control) => control.kind === "input:password" || control.kind === "a"), `fields ${where}`).toEqual([]);
    // The only fields the user types in are the screen's own: the columns of the grid.
    const typed = found.filter((control) => ["input:text", "input:number", "input:search", "textarea", "select"].includes(control.kind));
    for (const field of typed) expect(field.name, `a field ${where}`).toMatch(/columns/i);
  }

  // The top bar states the keys in words; it is not a control.
  await expect(providerIndicators(page).locator("button, a, input, [tabindex]")).toHaveCount(0);
  await nothingAsksHere("in the empty workspace");

  await choose(page, chooseButton(page), map);
  await expect(drawing(page, map.name)).toBeVisible();
  await expect(gridStep(page).getByText("Looking for a grid in the image")).toHaveCount(0);
  await nothingAsksHere("with the Grid step open");

  await gridStep(page).getByRole("textbox", { name: "Columns" }).fill("10");
  await gridStep(page).getByRole("button", { name: "Confirm grid" }).click();
  await expect(stepHeader(page, "Model")).toHaveAttribute("aria-expanded", "true");
  await nothingAsksHere("with the Model step open");

  await trace(page, (selectable(settings)[0] as Settings["providers"][number]["models"][number]).name);
  await nothingAsksHere("with the Export step open, after a trace");
  // The cost is stated beneath the map, and that is all there is of money on the screen.
  await expect(page.getByText(/budget/i)).toHaveCount(0);
  await expectNoAxeViolations(page);
});
