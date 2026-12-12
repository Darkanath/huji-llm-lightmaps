// User Story 7, acceptance scenario 3, "a provider without a key" (T108): the stand-in plays
// standin/scenarios/no-key.json. The providers that file leaves without a key say "no key"
// in the top bar and the others "key set"; in the Model step their models are listed and
// cannot be selected, by the pointer or by the keyboard, and the group says why; Start trace
// waits, with its reason, for a model of a provider that has a key; and with such a model
// the whole flow goes to its end: the trace completes and the file is downloaded.
//
// Which providers have no key is read from the scenario file and compared with the Settings
// the page loaded; every provider and model name is taken from those Settings. The Simulated
// marker is checked in every state the tests pass through (SC-016). A remembered model of a
// provider without a key is User Story 6's (stories/us6-model-preferences.spec.ts).
import { readFileSync } from "node:fs";
import { join } from "node:path";

import type { Page, Request } from "@playwright/test";

import { REPO_ROOT } from "../../scripts/stack.mjs";
import type { Settings } from "../../src/contract/generated/api";
import { expect, test } from "../fixtures/images";
import { expectNoAxeViolations } from "../support/axe";
import {
  drawing,
  expectSimulatedMarker,
  loadByPicker,
  mapOf,
  openWorkspace,
  panel,
  providerIndicators,
  stepHeader,
  type GivenMap,
} from "../support/workspace";

type Provider = Settings["providers"][number];

/** The one file the simulated backend gives (FR-092), as committed. */
const SAMPLE = readFileSync(join(REPO_ROOT, "standin", "fixtures", "sample.dd2vtt"));

/** Where a trace is started, as the page requests it through its own origin. */
const TRACES_PATH = "/api/v1/traces";

/** The providers the scenario leaves without a key, by identifier, from its file. */
function providersWithoutKey(name: string): readonly string[] {
  const file: { providers_without_key: string[] } = JSON.parse(
    readFileSync(join(REPO_ROOT, "standin", "scenarios", `${name}.json`), "utf8"),
  );
  return file.providers_without_key;
}

// ---------------------------------------------------------------------------------------
// The parts of the screen
// ---------------------------------------------------------------------------------------

const gridStep = (page: Page) => panel(page).getByRole("region", { name: "Grid" });
const modelStep = (page: Page) => panel(page).getByRole("region", { name: "Model", exact: true });
const exportStep = (page: Page) => panel(page).getByRole("region", { name: "Export" });
const modelList = (page: Page) => modelStep(page).getByRole("radiogroup", { name: "Model" });
const groups = (page: Page) => modelList(page).getByRole("group");
const selected = (page: Page) => modelList(page).getByRole("radio", { checked: true });
const startButton = (page: Page) => modelStep(page).getByRole("button", { name: "Start trace" });
const cancelButton = (page: Page) => modelStep(page).getByRole("button", { name: "Cancel trace" });
const downloadButton = (page: Page) => exportStep(page).getByRole("button", { name: "Download Universal VTT file" });
const statusArea = (page: Page) => page.getByRole("region", { name: "Trace status" });
const liveStatus = (page: Page) => statusArea(page).getByRole("status");
const drawn = (page: Page, map: GivenMap) => drawing(page, map.name).locator('[data-layer="geometry"] [data-shape]');

/** Every trace the page asks the backend to start from now on, as the test goes. */
function starts(page: Page): readonly Request[] {
  const seen: Request[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST" && new URL(request.url()).pathname === TRACES_PATH) seen.push(request);
  });
  return seen;
}

/** Loads the map and confirms a grid of 10 columns: the Model step is open. */
async function withGrid(page: Page, map: GivenMap): Promise<void> {
  await loadByPicker(page, map);
  await expect(gridStep(page).getByText("Looking for a grid in the image")).toHaveCount(0);
  await gridStep(page).getByRole("textbox", { name: "Columns" }).fill("10");
  await gridStep(page).getByRole("button", { name: "Confirm grid" }).click();
  await expect(stepHeader(page, "Model")).toHaveAttribute("aria-expanded", "true");
}

/** The settings' providers in two parts: those the scenario leaves without a key, and the rest. */
function parted(settings: Settings, withoutKey: readonly string[]): { without: Provider[]; withKey: Provider[] } {
  return {
    without: settings.providers.filter((provider) => withoutKey.includes(provider.id)),
    withKey: settings.providers.filter((provider) => !withoutKey.includes(provider.id)),
  };
}

// ---------------------------------------------------------------------------------------
// The scenario
// ---------------------------------------------------------------------------------------

test.describe("the stand-in's scenario of a provider without a key", { tag: "@scenario:no-key" }, () => {
  const withoutKey = providersWithoutKey("no-key");

  test("the providers the scenario leaves without a key say so in the top bar, and their models are listed, cannot be selected, and say why", async ({
    page,
    images,
  }) => {
    const settings = await openWorkspace(page);
    const { without, withKey } = parted(settings, withoutKey);

    // The settings say of each provider what the scenario file says of it.
    expect(withoutKey.length, "the scenario leaves a provider without a key").toBeGreaterThan(0);
    expect(without.map((provider) => provider.id).sort(), "every provider the file names is configured").toEqual(
      [...withoutKey].sort(),
    );
    expect(withKey.length, "a provider with a key is left").toBeGreaterThan(0);
    for (const provider of settings.providers) {
      expect(provider.key_present, `the key of ${provider.name}`).toBe(!withoutKey.includes(provider.id));
    }

    // The top bar: in words, for each provider.
    const indicators = providerIndicators(page).getByRole("listitem");
    await expect(indicators).toHaveCount(settings.providers.length);
    for (const [index, provider] of settings.providers.entries()) {
      await expect(indicators.nth(index)).toHaveText(
        `${provider.name} · ${withoutKey.includes(provider.id) ? "no key" : "key set"}`,
      );
    }
    await expectSimulatedMarker(page);
    await expectNoAxeViolations(page);

    await withGrid(page, mapOf(images.map1000x800));
    await expectSimulatedMarker(page);

    // The Model step: every model listed by name; those of a provider without a key cannot
    // be chosen, and the group gives the reason.
    await expect(groups(page)).toHaveCount(settings.providers.length);
    for (const [index, provider] of settings.providers.entries()) {
      const group = groups(page).nth(index);
      const radios = group.getByRole("radio");
      const hasKey = !withoutKey.includes(provider.id);
      await expect(radios).toHaveCount(provider.models.length);
      for (const [at, model] of provider.models.entries()) {
        await expect(radios.nth(at)).toHaveAccessibleName(model.name);
        await expect(radios.nth(at)).toBeEnabled({ enabled: hasKey });
        if (!hasKey) await expect(radios.nth(at)).toHaveAccessibleDescription(/no API key/);
      }
      await expect(group.locator("legend")).toHaveText(hasKey ? provider.name : `${provider.name} · no API key`);
    }
    await expectNoAxeViolations(page);

    // Not by the pointer: a click on any of their rows, or on the option itself, selects nothing.
    for (const provider of without) {
      const group = groups(page).nth(settings.providers.indexOf(provider));
      for (const [at] of provider.models.entries()) {
        await group.locator("label").nth(at).click({ force: true });
        await group.getByRole("radio").nth(at).click({ force: true });
        await expect(selected(page)).toHaveCount(0);
      }
    }

    // Not by the keyboard: the arrows go round the models that can be selected, and only those.
    const offered = withKey.flatMap((provider) => provider.models);
    const [first] = offered;
    if (first === undefined) throw new Error("The settings offer no model of a provider with a key.");
    await modelList(page).getByRole("radio", { name: first.name }).focus();
    for (const expected of [...offered.slice(1), first]) {
      await page.keyboard.press("ArrowDown");
      await expect(selected(page)).toHaveValue(expected.id);
    }
    await expect(selected(page)).toHaveCount(1);
    await expectSimulatedMarker(page);
    await expectNoAxeViolations(page);
  });

  test("Start trace waits for a model of a provider with a key, and with one the trace completes and the file is downloaded", async ({
    page,
    images,
  }) => {
    const map = mapOf(images.map1000x800);
    const settings = await openWorkspace(page);
    const { without, withKey } = parted(settings, withoutKey);
    const refused = without[0]?.models[0];
    const model = withKey[0]?.models[0];
    if (refused === undefined) throw new Error("The scenario leaves no provider without a key.");
    if (model === undefined) throw new Error("The settings offer no model of a provider with a key.");
    const started = starts(page);
    await expectSimulatedMarker(page);

    await withGrid(page, map);

    // Nothing is chosen, and a model that has no key does not count as a choice: Start
    // trace is unavailable, says why, and pressing it sends nothing.
    await modelList(page).getByRole("radio", { name: refused.name }).click({ force: true });
    await expect(selected(page)).toHaveCount(0);
    await expect(startButton(page)).toHaveAttribute("aria-disabled", "true");
    await expect(startButton(page)).toHaveAccessibleDescription("Choose a model first.");
    await expect(modelStep(page).getByText("Choose a model first.", { exact: true })).toBeVisible();
    await startButton(page).click({ force: true });
    await startButton(page).press("Enter");
    await expect(cancelButton(page)).toHaveCount(0);
    expect(started, "no trace was asked for").toHaveLength(0);
    await expectSimulatedMarker(page);
    await expectNoAxeViolations(page);

    // A model of a provider with a key: the trace starts, and goes to its end.
    await modelList(page).getByRole("radio", { name: model.name }).check();
    await expect(startButton(page)).not.toHaveAttribute("aria-disabled", "true");
    await expect(stepHeader(page, "Model")).toContainText(model.name);
    await expectNoAxeViolations(page);
    await startButton(page).click();
    await expect(cancelButton(page)).toBeVisible();
    await expectSimulatedMarker(page);
    expect(started.map((request) => (request.postDataJSON() as { model_id?: unknown }).model_id)).toEqual([model.id]);

    await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true", { timeout: 15_000 });
    await expect(liveStatus(page)).toContainText("Trace complete");
    await expect(statusArea(page)).toContainText(model.name);
    expect(await drawn(page, map).count()).toBeGreaterThan(0);
    await expect(stepHeader(page, "Export")).toContainText("Ready");
    await expectSimulatedMarker(page);
    await expectNoAxeViolations(page);

    // The download: the stand-in's sample, saved under the map's name.
    const saving = page.waitForEvent("download");
    await downloadButton(page).click();
    const saved = await saving;
    expect(saved.suggestedFilename()).toBe(`${map.name.replace(/\.[^.]*$/, "")}.dd2vtt`);
    expect(readFileSync(await saved.path()).equals(SAMPLE), "the bytes saved are standin/fixtures/sample.dd2vtt").toBe(true);
    await expect(stepHeader(page, "Export")).toContainText("Downloaded");
    await expectSimulatedMarker(page);
    await expectNoAxeViolations(page);
  });
});
