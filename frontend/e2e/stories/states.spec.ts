// The states of the screen that no scenario of the stand-in plays (T110): each is listed in
// spec.md (an acceptance scenario's "Then", an edge case) or in plan.md's table of failures,
// and had no test that reached it through the running containers. Here each is reached
// offline, by changing one answer of the backend on its way to the page, or by a file made
// for it; everything else is the real stand-in behind nginx.
//
//   - a backend whose contract version the screen does not support, and one that is newer
//     in a way it can ignore;
//   - a backend that does not say it is simulated: no marker and no sample notice;
//   - no grid proposal, and a proposal that could not be fetched;
//   - an image of a prime width, for which no size fills the image exactly;
//   - the Map, Grid and Export steps while a trace runs;
//   - a start that is refused, and one that is not answered;
//   - a cancel that is not answered, and a cancel of a trace the backend no longer has;
//   - a backend that no longer has the map, wherever it says so;
//   - an item outside the grid and an event that cannot be read;
//   - a completed trace that placed nothing;
//   - a feed that follows its lines where they wrap, and one of more than a thousand lines;
//   - the page left while a trace runs;
//   - remembered preferences that cannot be read.
import type { Page, Route } from "@playwright/test";

import { CONTRACT_VERSION } from "../../src/contract/generated/version";
import type { Problem, Settings } from "../../src/contract/generated/api";
import { PREFERENCES_KEY } from "../../src/preferences/preferences";
import { expect, plainPng, test } from "../fixtures/images";
import { expectNoAxeViolations } from "../support/axe";
import {
  choose,
  chooseButton,
  drawing,
  dropZone,
  mapHeader,
  mapOf,
  openWorkspace,
  panel,
  providerIndicators,
  settingsDuring,
  showPanel,
  simulatedMarker,
  stepHeader,
  type GivenMap,
} from "../support/workspace";

const SETTINGS_ADDRESS = "**/api/v1/settings";
const PROPOSAL_ADDRESS = "**/api/v1/maps/*/grid-proposal";
const GRID_ADDRESS = "**/api/v1/maps/*/grid";
const TRACES_ADDRESS = "**/api/v1/traces";
const EVENTS_ADDRESS = "**/api/v1/traces/*/events";
const CANCEL_ADDRESS = "**/api/v1/traces/*/cancel";
const EXPORT_ADDRESS = "**/api/v1/maps/*/export";

const MAP_GONE = "The backend no longer has this map. Load the map again.";
const CONNECTION_LOST = "The connection was lost. Everything received until then is kept.";
const SAMPLE_NOTICE = /fixed sample file/;

// ---------------------------------------------------------------------------------------
// The parts of the screen
// ---------------------------------------------------------------------------------------

const gridStep = (page: Page) => panel(page).getByRole("region", { name: "Grid" });
const modelStep = (page: Page) => panel(page).getByRole("region", { name: "Model" });
const exportStep = (page: Page) => panel(page).getByRole("region", { name: "Export" });
const columnsField = (page: Page) => gridStep(page).getByRole("textbox", { name: "Columns" });
const confirmButton = (page: Page) => gridStep(page).getByRole("button", { name: "Confirm grid" });
const startButton = (page: Page) => modelStep(page).getByRole("button", { name: "Start trace" });
const cancelButton = (page: Page) => modelStep(page).getByRole("button", { name: "Cancel trace" });
const downloadButton = (page: Page) => exportStep(page).getByRole("button", { name: "Download Universal VTT file" });
const loadAgainButton = (page: Page) => panel(page).getByRole("button", { name: "Load the map again" });
const statusArea = (page: Page) => page.getByRole("region", { name: "Trace status" });
const liveStatus = (page: Page) => statusArea(page).getByRole("status");
const feedLines = (page: Page) => statusArea(page).getByRole("region", { name: "Model thinking" }).getByRole("listitem");
const dialog = (page: Page) => page.getByRole("dialog");
const drawn = (page: Page, map: GivenMap, kind: "wall" | "portal" | "light") =>
  drawing(page, map.name).locator(`[data-layer="geometry"] [data-shape="${kind}"]`);

// ---------------------------------------------------------------------------------------
// Changing an answer on its way to the page
// ---------------------------------------------------------------------------------------

/** A refusal as the contract writes one, with a status of its family. */
function refuse(route: Route, status: number, kind: string): Promise<void> {
  const problem: Problem = { kind, message: `The backend's own words for ${kind}.` };
  return route.fulfill({ status, contentType: "application/json", body: JSON.stringify(problem) });
}

/** The settings as the stand-in gives them, with some of them changed for the page. */
async function withSettings(page: Page, change: (settings: Settings) => Settings): Promise<void> {
  await page.route(SETTINGS_ADDRESS, async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: change((await response.json()) as Settings) });
  });
}

type StreamedEvent = { type: string; seq: number; [field: string]: unknown };

/**
 * The trace's stream as the stand-in sends it, with its events changed for the page: each
 * is given to `change` as its data, and what comes back is written as the stream writes it.
 */
async function withEvents(page: Page, change: (events: StreamedEvent[]) => StreamedEvent[]): Promise<void> {
  await page.route(EVENTS_ADDRESS, async (route) => {
    const response = await route.fetch();
    const events = (await response.text())
      .split(/\r?\n\r?\n/)
      .map((block) => /^data:\s*(.*)$/m.exec(block)?.[1])
      .filter((data) => data !== undefined)
      .map((data) => JSON.parse(data) as StreamedEvent);
    const body = change(events)
      .map((event) => `event: ${event.type}\nid: ${event.seq}\ndata: ${JSON.stringify(event)}\n\n`)
      .join("");
    await route.fulfill({ response, body });
  });
}

// ---------------------------------------------------------------------------------------
// Getting there
// ---------------------------------------------------------------------------------------

async function load(page: Page, map: GivenMap): Promise<void> {
  await choose(page, chooseButton(page), map);
  await expect(drawing(page, map.name)).toBeVisible();
  await expect(gridStep(page).getByText("Looking for a grid in the image")).toHaveCount(0);
}

async function confirmGrid(page: Page, columns: string): Promise<void> {
  await columnsField(page).fill(columns);
  await confirmButton(page).click();
  await expect(stepHeader(page, "Model")).toHaveAttribute("aria-expanded", "true");
}

async function chooseModel(page: Page, settings: Settings): Promise<void> {
  const model = settings.providers.find((provider) => provider.key_present)?.models[0];
  if (model === undefined) throw new Error("The settings offer no model of a provider with a key.");
  await modelStep(page).getByRole("radiogroup").getByRole("radio", { name: model.name }).check();
}

/** Opens the workspace, loads the map, confirms a grid of 10 columns and chooses a model. */
async function prepare(page: Page, map: GivenMap): Promise<Settings> {
  const settings = await openWorkspace(page);
  await load(page, map);
  await confirmGrid(page, "10");
  await chooseModel(page, settings);
  return settings;
}

async function open(page: Page, step: string): Promise<void> {
  if ((await stepHeader(page, step).getAttribute("aria-expanded")) !== "true") await stepHeader(page, step).click();
  await expect(stepHeader(page, step)).toHaveAttribute("aria-expanded", "true");
}

async function completed(page: Page): Promise<void> {
  await expect(liveStatus(page)).toContainText("Trace complete", { timeout: 15_000 });
  await expect(cancelButton(page)).toHaveCount(0);
}

// ---------------------------------------------------------------------------------------
// The contract version (edge case; plan.md "Failures")
// ---------------------------------------------------------------------------------------

test("a backend of a contract version the screen does not support is refused in place of the drop zone, naming both versions, and no map can be given", async ({
  page,
}) => {
  const [major = "", ...rest] = CONTRACT_VERSION.split(".");
  const reported = [String(Number(major) + 1), ...rest].join(".");
  await withSettings(page, (settings) => ({ ...settings, contract_version: reported }));
  await page.goto("/");

  const notice = page.getByRole("alert").filter({ hasText: "This backend cannot be used with this screen" });
  await expect(notice).toBeVisible();
  await expect(notice).toContainText(`version ${CONTRACT_VERSION} of the backend contract`);
  await expect(notice).toContainText(`reports version ${reported}`);
  // It does not attempt to continue: no drop zone, no picker, nothing to retry.
  await expect(dropZone(page)).toHaveCount(0);
  await expect(page.locator("input[type=file]")).toHaveCount(0);
  await expect(notice.getByRole("button")).toHaveCount(0);
  await expect(page.getByRole("img")).toHaveCount(0);
  await showPanel(page);
  for (const title of ["Grid", "Model", "Export"]) {
    await expect(stepHeader(page, title)).toHaveAttribute("aria-disabled", "true");
  }
  await expectNoAxeViolations(page);
});

test("a backend of a later minor version of the same contract is worked with as usual", async ({ page }) => {
  const [major = "", minor = ""] = CONTRACT_VERSION.split(".");
  await withSettings(page, (settings) => ({ ...settings, contract_version: `${major}.${Number(minor) + 3}.0` }));
  await page.goto("/");

  await expect(providerIndicators(page)).toBeVisible();
  await expect(dropZone(page)).toBeVisible();
  await expect(chooseButton(page)).toBeEnabled();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// User Story 7, scenario 5: a backend that does not say it is simulated
// ---------------------------------------------------------------------------------------

test("with a backend that does not report itself as simulated there is no Simulated marker in any state, and the Export step says nothing of a sample", async ({
  page,
  images,
}) => {
  await withSettings(page, (settings) => ({ ...settings, simulated: false }));
  const map = mapOf(images.map1000x800);
  // The settings as the page received them: the stand-in's, but for the one flag.
  const settings = await openWorkspace(page);
  expect(settings.simulated).toBe(false);
  await expect(simulatedMarker(page)).toHaveCount(0);
  await expect(page.getByText("Simulated")).toHaveCount(0);
  await expectNoAxeViolations(page);
  await load(page, map);
  await expect(simulatedMarker(page)).toHaveCount(0);
  await expectNoAxeViolations(page);
  await confirmGrid(page, "10");
  await chooseModel(page, settings);
  await startButton(page).click();
  await expect(cancelButton(page)).toBeVisible();
  await expect(simulatedMarker(page)).toHaveCount(0);
  await completed(page);

  await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true");
  await expect(downloadButton(page)).toBeVisible();
  await expect(exportStep(page).getByText(SAMPLE_NOTICE)).toHaveCount(0);
  await expect(page.getByText(/simulated/i)).toHaveCount(0);
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// The grid proposal fails (edge case; plan.md "Failures": no proposal)
// ---------------------------------------------------------------------------------------

test("with no proposal available the Grid step says so with the backend's reason, the field is empty with no error, and the grid is set by hand", async ({
  page,
  images,
}) => {
  const reason = "No regular lines were found in this image.";
  await page.route(PROPOSAL_ADDRESS, (route) => route.fulfill({ json: { available: false, reason } }));
  const map = mapOf(images.map1000x800);
  await openWorkspace(page);
  await load(page, map);

  await expect(gridStep(page)).toContainText("No proposal available. Enter the number of columns yourself.");
  await expect(gridStep(page)).toContainText(reason);
  await expect(gridStep(page).getByText(/^(Detected|Estimated)$/)).toHaveCount(0);
  await expect(columnsField(page)).toHaveValue("");
  await expect(columnsField(page)).not.toHaveAttribute("aria-invalid", "true");
  await expect(gridStep(page).getByRole("alert")).toHaveCount(0);
  // Nothing to draw and nothing to confirm until a value is entered.
  await expect(drawing(page, map.name).locator("pattern")).toHaveCount(0);
  await expect(confirmButton(page)).toHaveAttribute("aria-disabled", "true");
  await expectNoAxeViolations(page);

  await confirmGrid(page, "10");
  await expect(stepHeader(page, "Grid")).toContainText("10 × 8 · 100 px · confirmed");
  await expectNoAxeViolations(page);
});

test("a proposal that could not be fetched leaves the field empty and says the columns are to be entered", async ({
  page,
  images,
}) => {
  await page.route(PROPOSAL_ADDRESS, (route) => route.abort("connectionfailed"));
  const map = mapOf(images.map1000x800);
  await openWorkspace(page);
  await load(page, map);

  await expect(gridStep(page)).toContainText(
    "The grid proposal could not be fetched. Enter the number of columns yourself.",
  );
  await expect(columnsField(page)).toHaveValue("");
  await expect(loadAgainButton(page)).toHaveCount(0);
  await expectNoAxeViolations(page);

  await confirmGrid(page, "10");
  await expect(stepHeader(page, "Grid")).toContainText("· confirmed");
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// A prime width (edge case): no size fills the image exactly
// ---------------------------------------------------------------------------------------

test("on an image of a prime width no exact-fit size is offered, and the columns are still set by hand, with the crop", async ({
  page,
}) => {
  // 997 is prime: only cells of 1 px would fill the width, and that is 997 columns.
  const map: GivenMap = {
    name: "prime-width.png",
    mimeType: "image/png",
    buffer: plainPng(997, 800),
    width: 997,
    height: 800,
  };
  const settings = await openWorkspace(page);
  expect(settings.max_columns).toBeLessThan(map.width);
  await load(page, map);

  // 10 columns: 99 px cells in 8 rows; 7 px left at the right, 8 px at the bottom.
  await columnsField(page).fill("10");
  await expect(gridStep(page).getByRole("group", { name: "Sizes that fit this image exactly" })).toHaveCount(0);
  await expect(gridStep(page).getByText("Sizes that fit this image exactly")).toHaveCount(0);
  await expect(gridStep(page)).toContainText("7 pixels from the right edge and 8 pixels from the bottom edge");
  await expectNoAxeViolations(page);

  await gridStep(page).getByRole("checkbox", { name: "Crop the image to fit this grid" }).check();
  await confirmButton(page).click();
  await expect(stepHeader(page, "Grid")).toContainText("10 × 8 · 99 px · confirmed");
  await expect(mapHeader(page)).toContainText("990 × 792 px");
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// While a trace runs (edge case; FR-019, FR-034)
// ---------------------------------------------------------------------------------------

test("while a trace runs the grid and the map cannot be changed, each step saying why, and the Export step says the download comes when the trace ends", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  await prepare(page, map);
  const changing: string[] = [];
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (request.method() !== "GET" && !path.includes("/traces")) changing.push(`${request.method()} ${path}`);
  });
  await startButton(page).click();
  await showPanel(page);
  await expect(cancelButton(page)).toBeVisible();

  await stepHeader(page, "Grid").click();
  await expect(columnsField(page)).toBeDisabled();
  await expect(confirmButton(page)).toHaveCount(0);
  await expect(gridStep(page)).toContainText(
    "The grid cannot be changed while a trace is running. Cancel the trace first, or wait for it to end.",
  );

  await stepHeader(page, "Export").click();
  await expect(exportStep(page)).toContainText("A trace is running. The download appears here when the trace ends.");
  await expect(downloadButton(page)).toHaveCount(0);
  await expect(stepHeader(page, "Export")).toContainText("After the trace");

  await stepHeader(page, "Map image").click();
  const replace = panel(page).getByRole("button", { name: "Replace image" });
  await expect(replace).toHaveAttribute("aria-disabled", "true");
  await expect(panel(page)).toContainText(
    "The map cannot be replaced while a trace is running. Cancel the trace first, or wait for it to end.",
  );
  // Still running through all of that, and nothing was asked of the backend for it.
  await expect(liveStatus(page)).not.toContainText("Trace complete");

  await completed(page);
  expect(changing, "requests that would change the map or the grid").toEqual([]);
  // Unlocked again: the Export step opened, and the grid can be typed in.
  await expect(downloadButton(page)).toBeVisible();
  await stepHeader(page, "Grid").click();
  await expect(columnsField(page)).toBeEnabled();
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// A start that is refused (plan.md "Failures")
// ---------------------------------------------------------------------------------------

const START_REFUSALS = [
  { kind: "trace_running", status: 409, says: "A trace is running. Wait for it to end, or cancel it." },
  { kind: "model_unknown", status: 422, says: "The chosen model is no longer offered. Choose another model." },
  {
    kind: "provider_key_missing",
    status: 409,
    says: "The provider of the chosen model has no key configured. Choose a model of another provider.",
  },
  { kind: "grid_not_confirmed", status: 409, says: "Confirm the grid before starting a trace." },
] as const;

test("a start the backend refuses is explained beside the Start trace button, in the screen's words for each kind, and the next start runs", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  await prepare(page, map);

  for (const { kind, status, says } of START_REFUSALS) {
    await page.route(TRACES_ADDRESS, (route) => refuse(route, status, kind), { times: 1 });
    await startButton(page).click();

    const notice = modelStep(page).getByRole("alert");
    await expect(notice, kind).toContainText(says);
    await expect(notice).not.toContainText("The backend's own words");
    // Nothing started: the button is Start trace, the list is free, the status area idle.
    await expect(startButton(page)).toBeVisible();
    await expect(cancelButton(page)).toHaveCount(0);
    await expect(statusArea(page)).toContainText("No trace yet");
    await expect(loadAgainButton(page)).toHaveCount(0);
    await expectNoAxeViolations(page);
  }

  // A kind this version of the screen does not know: the backend's own message is shown.
  await page.route(TRACES_ADDRESS, (route) => refuse(route, 409, "quota_spent"), { times: 1 });
  await startButton(page).click();
  await expect(modelStep(page).getByRole("alert")).toContainText("The backend's own words for quota_spent.");
  await expectNoAxeViolations(page);

  // No answer at all.
  await page.route(TRACES_ADDRESS, (route) => route.abort("connectionfailed"), { times: 1 });
  await startButton(page).click();
  await expect(modelStep(page).getByRole("alert")).toContainText(
    "The trace could not be started: the backend did not answer.",
  );
  await expectNoAxeViolations(page);

  // In place, with no reload: the next start is taken, and the notice goes.
  await startButton(page).click();
  await expect(cancelButton(page)).toBeVisible();
  await expect(modelStep(page).getByRole("alert")).toHaveCount(0);
  await completed(page);
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// A cancel that is not accepted (plan.md "Failures")
// ---------------------------------------------------------------------------------------

test("a cancel the backend does not answer is said beside the Cancel trace button, the trace runs on, and it can be cancelled again", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  await prepare(page, map);
  await page.route(CANCEL_ADDRESS, (route) => route.abort("connectionfailed"), { times: 1 });
  await startButton(page).click();
  await expect.poll(() => drawn(page, map, "wall").count()).toBeGreaterThanOrEqual(1);

  // Start trace closed the drawer, where the panel is one: Cancel trace is reached by opening it.
  await showPanel(page);
  await cancelButton(page).click();
  const notice = modelStep(page).getByRole("alert");
  await expect(notice).toContainText("The trace was not cancelled");
  await expect(notice).toContainText("The trace could not be cancelled: the backend did not answer.");
  // The trace was not ended by it: either it still runs, or it ran to its own end.
  await expect(liveStatus(page)).not.toContainText("Trace cancelled");
  await expect(liveStatus(page)).not.toContainText("Trace failed");
  await expectNoAxeViolations(page);

  // Cancel again, if the trace is still there to cancel; whichever ending comes is the one shown.
  if ((await cancelButton(page).count()) === 1) await cancelButton(page).click({ timeout: 2_000 }).catch(() => undefined);
  await expect(liveStatus(page)).toContainText(/Trace cancelled|Trace complete/, { timeout: 15_000 });
  await expect(cancelButton(page)).toHaveCount(0);
  const outcomes = ((await liveStatus(page).textContent()) ?? "").match(/Trace cancelled|Trace complete|Trace failed/g);
  expect(outcomes, "one outcome for one trace").toHaveLength(1);
  await expectNoAxeViolations(page);
});

test("a cancel refused because the backend no longer has the trace ends the trace on the screen as connection lost, and a new trace starts", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  await prepare(page, map);
  await page.route(CANCEL_ADDRESS, (route) => refuse(route, 404, "trace_not_found"), { times: 1 });
  await startButton(page).click();
  await expect.poll(() => drawn(page, map, "wall").count()).toBeGreaterThanOrEqual(1);
  const walls = await drawn(page, map, "wall").count();

  await showPanel(page);
  await cancelButton(page).click();
  await expect(liveStatus(page)).toContainText("Trace failed");
  await expect(liveStatus(page)).toContainText(CONNECTION_LOST);
  await expect(modelStep(page)).toContainText("The backend no longer has this trace. Start a new trace.");
  // What was received is kept, and the map is not offered for loading again.
  expect(await drawn(page, map, "wall").count()).toBeGreaterThanOrEqual(walls);
  await expect(loadAgainButton(page)).toHaveCount(0);
  await expect(startButton(page)).toBeVisible();
  await expectNoAxeViolations(page);

  // The stand-in's own trace ran on behind the test's answer; once it is over, a new one starts.
  await expect(async () => {
    if ((await cancelButton(page).count()) === 0) {
      await startButton(page).click();
      if ((await dialog(page).count()) === 1) await dialog(page).getByRole("button", { name: "Start a new trace" }).click();
    }
    await expect(cancelButton(page)).toBeVisible({ timeout: 1_000 });
  }).toPass({ timeout: 15_000 });
  await completed(page);
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// The backend no longer has the map (plan.md "Failures")
// ---------------------------------------------------------------------------------------

/** "Load the map again" sends the file the screen holds, with no question, and the map is back. */
async function loadsAgain(page: Page, map: GivenMap): Promise<void> {
  const sent = page.waitForResponse(
    (response) => response.request().method() === "POST" && new URL(response.url()).pathname === "/api/v1/maps",
  );
  await expect(loadAgainButton(page)).toHaveCount(1);
  await loadAgainButton(page).click();
  expect((await sent).status()).toBe(201);
  await expect(dialog(page)).toHaveCount(0);
  await expect(loadAgainButton(page)).toHaveCount(0);
  await expect(panel(page).getByText(MAP_GONE)).toHaveCount(0);
  // The same map, new to the backend: its grid is to be confirmed again.
  await expect(drawing(page, map.name)).toBeVisible();
  await expect(stepHeader(page, "Grid")).toHaveAttribute("aria-expanded", "true");
  await expect(stepHeader(page, "Grid")).not.toContainText("· confirmed");
}

test("when the backend no longer has the map, the Grid step says so where it asked, for the proposal and for the confirmation, and one button loads the map again", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  await openWorkspace(page);

  // Asked for the proposal.
  await page.route(PROPOSAL_ADDRESS, (route) => refuse(route, 404, "map_not_found"), { times: 1 });
  await load(page, map);
  await expect(gridStep(page)).toContainText(MAP_GONE);
  await expect(gridStep(page)).not.toContainText("could not be fetched");
  await expectNoAxeViolations(page);
  await loadsAgain(page, map);
  await expect(gridStep(page).getByText("Detected", { exact: true })).toBeVisible();
  await expectNoAxeViolations(page);

  // Asked to confirm the grid.
  await page.route(GRID_ADDRESS, (route) => refuse(route, 404, "map_not_found"), { times: 1 });
  await columnsField(page).fill("10");
  await confirmButton(page).click();
  await expect(columnsField(page)).toHaveAccessibleDescription(new RegExp(MAP_GONE));
  await expect(stepHeader(page, "Grid")).not.toContainText("· confirmed");
  await expectNoAxeViolations(page);
  await loadsAgain(page, map);

  // And then it works: the grid is confirmed on the map loaded again.
  await confirmGrid(page, "10");
  await expect(stepHeader(page, "Grid")).toContainText("10 × 8 · 100 px · confirmed");
  await expectNoAxeViolations(page);
});

test("when the backend no longer has the map, Start trace says so beside the button and one button loads the map again", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  const settings = await prepare(page, map);
  await page.route(TRACES_ADDRESS, (route) => refuse(route, 404, "map_not_found"), { times: 1 });

  await startButton(page).click();
  const notice = modelStep(page).getByRole("alert");
  await expect(notice).toContainText(MAP_GONE);
  await expect(notice.getByRole("button", { name: "Load the map again" })).toBeVisible();
  await expectNoAxeViolations(page);
  await loadsAgain(page, map);
  await expectNoAxeViolations(page);

  // On from there with no reload: grid, model, and a trace that runs.
  await confirmGrid(page, "10");
  await chooseModel(page, settings);
  await startButton(page).click();
  await completed(page);
  await expectNoAxeViolations(page);
});

test("when the backend no longer has the map, the download says so in the Export step, and loading the map again asks nothing though the result was not downloaded", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  await prepare(page, map);
  await startButton(page).click();
  await completed(page);
  await page.route(EXPORT_ADDRESS, (route) => refuse(route, 404, "map_not_found"), { times: 1 });

  await downloadButton(page).click();
  await expect(exportStep(page)).toContainText("The file was not downloaded");
  await expect(exportStep(page)).toContainText(MAP_GONE);
  await expect(stepHeader(page, "Export")).toContainText("Download failed");
  await expectNoAxeViolations(page);

  // The backend can no longer give that result, so there is nothing to ask about.
  await loadsAgain(page, map);
  await expect(drawn(page, map, "wall")).toHaveCount(0);
  await expect(statusArea(page)).toContainText("No trace yet");
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// An item outside the grid, and an event that cannot be read (edge case)
// ---------------------------------------------------------------------------------------

test("an item placed outside the grid and an event that cannot be read are each recorded in the feed as ignored, nothing is drawn for them, and the trace goes on to its end", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  await prepare(page, map);
  let walls = 0;
  await withEvents(page, (events) => {
    walls = events.filter((event) => event.type === "wall_placed").length;
    const wall = events.find((event) => event.type === "wall_placed");
    const reasoning = events.find((event) => event.type === "reasoning");
    if (wall === undefined || reasoning === undefined) throw new Error("The trace holds no wall or no reasoning.");
    // Far outside a grid of 10 columns; and a reasoning line with no text.
    wall["b"] = { x: 400, y: 1 };
    delete reasoning["text"];
    return events;
  });

  await startButton(page).click();
  await completed(page);

  expect(walls).toBeGreaterThan(1);
  await expect(feedLines(page).filter({ hasText: "An item placed outside the grid was received and not drawn." })).toHaveCount(1);
  await expect(feedLines(page).filter({ hasText: "An event that could not be read was received and ignored." })).toHaveCount(1);
  await expect(feedLines(page).filter({ hasText: "Ignored" })).toHaveCount(2);
  // Every other wall is drawn; the one outside the grid is not.
  await expect(drawn(page, map, "wall")).toHaveCount(walls - 1);
  expect(await drawn(page, map, "light").count()).toBeGreaterThan(0);
  await expect(downloadButton(page)).toBeVisible();
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// A completed trace that placed nothing (edge case)
// ---------------------------------------------------------------------------------------

test("a trace that completes having placed nothing shows zero counts in the status area, and the Export step has nothing to export", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  await prepare(page, map);
  // The stand-in's trace without what it places, numbered again with no gap.
  await withEvents(page, (events) =>
    events
      .filter((event) => !event.type.endsWith("_placed"))
      .map((event, index) => ({
        ...event,
        seq: index + 1,
        ...(event.type === "completed" ? { counts: { walls: 0, portals: 0, lights: 0 } } : {}),
      })),
  );

  await startButton(page).click();
  await completed(page);

  await expect(liveStatus(page)).toContainText("0 wall segments");
  await expect(liveStatus(page)).toContainText("0 portals");
  await expect(liveStatus(page)).toContainText("0 light sources");
  await expect(drawing(page, map.name).locator('[data-layer="geometry"] [data-shape]')).toHaveCount(0);
  expect(await feedLines(page).count()).toBeGreaterThan(0);

  await open(page, "Export");
  await expect(stepHeader(page, "Export")).toContainText("Nothing to export");
  await expect(exportStep(page)).toContainText("There is nothing to export yet.");
  await expect(downloadButton(page)).toHaveCount(0);
  await expect(exportStep(page).locator('[data-tone="warning"]')).toHaveCount(0);
  await expectNoAxeViolations(page);

  // Nothing to lose: the next trace starts with no question.
  await page.unroute(EVENTS_ADDRESS);
  await open(page, "Model");
  await startButton(page).click();
  await expect(dialog(page)).toHaveCount(0);
  await completed(page);
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// A very long feed (edge case). How fast it stays is measured in performance.spec.ts (T116).
// ---------------------------------------------------------------------------------------

test("the feed follows the lines of a trace as they arrive, whether or not they wrap, and ends at its last line", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  await prepare(page, map);
  await startButton(page).click();
  const box = statusArea(page).getByRole("region", { name: "Model thinking" });
  const fromEnd = () => box.evaluate((element) => element.scrollHeight - element.scrollTop - element.clientHeight);

  // While the lines arrive, and the user leaves the feed alone, its end stays in view.
  await expect.poll(() => feedLines(page).count()).toBeGreaterThanOrEqual(5);
  await expect.poll(fromEnd).toBeLessThanOrEqual(2);
  await completed(page);
  await expect.poll(fromEnd).toBeLessThanOrEqual(2);
  expect(await box.evaluate((element) => element.scrollHeight > element.clientHeight), "more lines than fit").toBe(true);
  // The last line is inside the box's own frame, wherever the page itself is scrolled to.
  const lastLineBelowBox = await box.evaluate((element) => {
    const last = element.querySelector("li:last-child");
    return last === null ? Number.NaN : last.getBoundingClientRect().bottom - element.getBoundingClientRect().bottom;
  });
  expect(lastLineBelowBox).toBeLessThanOrEqual(2);
  await expectNoAxeViolations(page);
});

test("a feed of more than a thousand lines keeps every line, can be scrolled, and stays where the user reads unless they are at its end", async ({
  page,
  images,
}) => {
  const LONG = 1_000;
  const map = mapOf(images.map1000x800);
  await prepare(page, map);
  let own = 0;
  // The stand-in's trace with a thousand more reasoning lines after its first, numbered again.
  await withEvents(page, (events) => {
    own = events.filter((event) => event.type === "reasoning" || event.type === "tool_call").length;
    const first = events.findIndex((event) => event.type === "reasoning");
    const template = events[first];
    if (template === undefined) throw new Error("The trace holds no reasoning.");
    const added = Array.from({ length: LONG }, (_, index) => ({ ...template, text: `Added line ${index + 1} of ${LONG}.` }));
    return [...events.slice(0, first + 1), ...added, ...events.slice(first + 1)].map((event, index) => ({
      ...event,
      seq: index + 1,
    }));
  });
  await startButton(page).click();
  await completed(page);

  // Every line is kept, in the document and in order.
  await expect(feedLines(page)).toHaveCount(own + LONG);
  await expect(feedLines(page).filter({ hasText: `Added line 1 of ${LONG}.` })).toHaveCount(1);
  await expect(feedLines(page).filter({ hasText: `Added line ${LONG} of ${LONG}.` })).toHaveCount(1);

  const box = statusArea(page).getByRole("region", { name: "Model thinking" });
  const place = () =>
    box.evaluate((element) => ({
      fromEnd: element.scrollHeight - element.scrollTop - element.clientHeight,
      height: element.clientHeight,
      overflows: element.scrollHeight > element.clientHeight,
    }));
  // It followed the lines to its end, and there is far more than fits.
  expect((await place()).overflows).toBe(true);
  await expect.poll(async () => (await place()).fromEnd).toBeLessThanOrEqual(2);
  await expectNoAxeViolations(page);

  // At the end, a change to the lines keeps the end in view.
  const toolCalls = modelStep(page).getByRole("checkbox", { name: "Show tool calls in the thinking feed" });
  await open(page, "Model");
  await toolCalls.uncheck();
  await expect(feedLines(page)).not.toHaveCount(own + LONG);
  await expect.poll(async () => (await place()).fromEnd).toBeLessThanOrEqual(2);
  await expectNoAxeViolations(page);

  // Reading further up, by the keyboard: the feed is a stop of its own and scrolls.
  // Where the first lines are, give or take what they grow by as they are drawn.
  await box.focus();
  await page.keyboard.press("Home");
  const farFromEnd = async () => {
    const { fromEnd, height } = await place();
    return fromEnd / height;
  };
  await expect.poll(farFromEnd).toBeGreaterThan(LONG / 100);
  // A change to the lines does not take the reader back to the end. (Reading the feed
  // closed the drawer, where the panel is one.)
  await showPanel(page);
  await toolCalls.check();
  await expect(feedLines(page)).toHaveCount(own + LONG);
  expect(await farFromEnd()).toBeGreaterThan(LONG / 100);
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// The page is left while a trace runs (edge case; CR-010)
// ---------------------------------------------------------------------------------------

test("leaving the page while a trace runs reopens the workspace with no map, and the backend, which stopped that trace, takes a new one", async ({
  page,
  images,
}) => {
  const map = mapOf(images.map1000x800);
  await prepare(page, map);
  await startButton(page).click();
  await expect.poll(() => drawn(page, map, "wall").count()).toBeGreaterThanOrEqual(1);

  // The user reloads, is asked by the browser, and leaves.
  const asked: string[] = [];
  page.once("dialog", (question) => {
    asked.push(question.type());
    void question.accept();
  });
  const settings = await settingsDuring(page, () => page.reload());
  expect(asked).toEqual(["beforeunload"]);

  // Nothing of the visit is kept: no map, no grid, no trace.
  await expect(dropZone(page)).toBeVisible();
  await expect(page.getByRole("img")).toHaveCount(0);
  await expect(statusArea(page)).toContainText("No trace yet");
  await showPanel(page);
  for (const title of ["Grid", "Model", "Export"]) {
    await expect(stepHeader(page, title)).toHaveAttribute("aria-disabled", "true");
  }
  await expectNoAxeViolations(page);

  // The trace left behind is not in the way: a new map is taken and a new trace runs.
  await load(page, map);
  await confirmGrid(page, "10");
  await chooseModel(page, settings);
  await startButton(page).click();
  await expect(modelStep(page).getByRole("alert")).toHaveCount(0);
  await completed(page);
  await expectNoAxeViolations(page);
});

// ---------------------------------------------------------------------------------------
// Remembered preferences that cannot be read (edge case)
// ---------------------------------------------------------------------------------------

test("remembered preferences that cannot be read give the configured defaults and no error", async ({ page }) => {
  await page.addInitScript((key) => {
    // Once, before the page first reads it: what the page stores later is left alone.
    if (sessionStorage.getItem("e2e-spoiled") === null) {
      localStorage.setItem(key, "{ this is not what was stored");
      sessionStorage.setItem("e2e-spoiled", "yes");
    }
  }, PREFERENCES_KEY);
  const settings = await openWorkspace(page);

  await expect(page.locator("html")).toHaveAttribute("data-theme", settings.default_theme);
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(dropZone(page)).toBeVisible();
  await expectNoAxeViolations(page);
});
