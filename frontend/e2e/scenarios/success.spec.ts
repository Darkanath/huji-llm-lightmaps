// The stand-in's "success" scenario, through nginx (T107): User Story 7, acceptance scenarios
// 1 to 3 of spec.md. With no key and no provider, the whole flow is run as a user runs it,
// from the empty workspace to the downloaded file, and reaches the state this scenario is
// for: a completed trace. The Simulated marker is looked for in every state passed through
// (FR-011, SC-016). A reload plays the same scenario to the same end: it is a setting, and
// nothing on the screen changes it (FR-078, SC-003).
//
// What the trace places is read from standin/scenarios/success.json, and the model and the
// limits from the Settings the page loaded; the steps of the flow are in flow.ts.
import { expect, test } from "../fixtures/images";
import { expectNoAxeViolations } from "../support/axe";
import { expectSimulatedMarker, mapOf, openWorkspace, stepHeader } from "../support/workspace";
import {
  download,
  drawnCounts,
  expectEmptyWorkspace,
  exportNameOf,
  exportStep,
  feedLines,
  incompleteWarning,
  liveStatus,
  progress,
  reloadWorkspace,
  SAMPLE,
  SAMPLE_NOTICE,
  scenarioOf,
  startTrace,
  statedCounts,
  TRACE_ENDS_WITHIN,
} from "./flow";

// The tag is written out in full: the runner (scripts/e2e.mjs) finds the scenarios to run by
// reading the test files for them.
test.describe("the scenario of a trace that completes", { tag: "@scenario:success" }, () => {
  const played = scenarioOf("success");

  test("the whole flow, from the empty workspace to the downloaded file, reaches a completed trace with the Simulated marker in every state", async ({
    page,
    images,
  }) => {
    expect(played.ending).toBe("completed");
    const map = mapOf(images.map2800x2100);
    const settings = await openWorkspace(page);
    await expectEmptyWorkspace(page, settings);

    const model = await startTrace(page, map, settings, played);

    // The trace has ended, complete, and the Export step opened by itself.
    await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true", TRACE_ENDS_WITHIN);
    await expect(liveStatus(page)).toContainText("Trace complete");
    await expect(liveStatus(page)).toContainText(model.name);
    await expect(progress(page)).toHaveCount(0);

    // The counts stated are the items drawn, which are the ones the scenario places (SC-010).
    const counts = await drawnCounts(page, map);
    expect(counts.walls).toBeGreaterThan(0);
    expect(counts.portals).toBeGreaterThan(0);
    expect(counts.lights).toBeGreaterThan(0);
    expect(await statedCounts(page)).toEqual(counts);
    expect(counts).toEqual(played.counts);
    expect(await feedLines(page).count()).toBeGreaterThan(0);

    // The Export step: the result is ready, nothing warns of an incomplete trace, and the
    // step says that the download is a fixed sample.
    await expect(stepHeader(page, "Export")).toContainText("Ready");
    await expect(exportStep(page).getByText(/^The file will contain /)).toBeVisible();
    await expect(exportStep(page).getByText(SAMPLE_NOTICE)).toBeVisible();
    await expect(incompleteWarning(page)).toHaveCount(0);
    await expectSimulatedMarker(page);
    await expectNoAxeViolations(page);

    // The download: the sample file, byte for byte, under the map's name, marked complete.
    const { saved, bytes, response } = await download(page);
    expect(response.status()).toBe(200);
    expect(response.headers()["lightmaps-export-completeness"]).toBe("complete");
    expect(saved.suggestedFilename()).toBe(exportNameOf(map.name));
    expect(bytes.equals(SAMPLE), "the bytes saved are standin/fixtures/sample.dd2vtt").toBe(true);
    await expect(stepHeader(page, "Export")).toContainText("Downloaded");
    await expect(exportStep(page).getByRole("status")).toContainText("The file was downloaded");
    await expect(incompleteWarning(page)).toHaveCount(0);
    await expect(liveStatus(page)).toContainText("Trace complete");
    expect(await drawnCounts(page, map)).toEqual(counts);
    await expectSimulatedMarker(page);
    await expectNoAxeViolations(page);
  });

  test("after a reload the same flow completes again, with the same counts", async ({ page, images }) => {
    const map = mapOf(images.map2800x2100);
    await startTrace(page, map, await openWorkspace(page), played);
    await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true", TRACE_ENDS_WITHIN);
    await expect(liveStatus(page)).toContainText("Trace complete");
    const first = await drawnCounts(page, map);
    expect(first).toEqual(played.counts);

    // The page is loaded anew: the workspace is empty, and still simulated.
    const settings = await reloadWorkspace(page);
    await expectEmptyWorkspace(page, settings);

    await startTrace(page, map, settings, played);
    await expect(stepHeader(page, "Export")).toHaveAttribute("aria-expanded", "true", TRACE_ENDS_WITHIN);
    await expect(liveStatus(page)).toContainText("Trace complete");
    expect(await drawnCounts(page, map)).toEqual(first);
    expect(await statedCounts(page)).toEqual(first);
    await expect(incompleteWarning(page)).toHaveCount(0);
    await expectSimulatedMarker(page);
    await expectNoAxeViolations(page);
  });
});
