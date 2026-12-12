// The stand-in's "capped" scenario, through nginx (T107): User Story 7, acceptance scenarios
// 2 and 3 of spec.md. With no key and no provider, the whole flow is run as a user runs it,
// from the empty workspace to the downloaded file, and reaches the state this scenario is
// for: a stop at the budget cap. The Simulated marker is looked for in every state passed
// through (FR-011, SC-016). A reload plays the same scenario to the same end: it is a setting,
// and nothing on the screen changes it (FR-078, SC-003).
//
// The reason and the counts expected are read from standin/scenarios/capped.json, and the
// model and the limits from the Settings the page loaded; the steps of the flow are in
// flow.ts.
import { expect, test } from "../fixtures/images";
import { expectNoAxeViolations } from "../support/axe";
import { expectSimulatedMarker, mapOf, openWorkspace } from "../support/workspace";
import {
  downloadPartialResult,
  drawnCounts,
  expectEmptyWorkspace,
  expectStoppedPartway,
  liveStatus,
  openExportOfIncompleteTrace,
  reloadWorkspace,
  scenarioOf,
  startTrace,
} from "./flow";

/** What the status area calls this ending. */
const OUTCOME = "Stopped at the budget cap";

// The tag is written out in full: the runner (scripts/e2e.mjs) finds the scenarios to run by
// reading the test files for them.
test.describe("the scenario of a trace stopped at the budget cap", { tag: "@scenario:capped" }, () => {
  const played = scenarioOf("capped");

  test("the whole flow, from the empty workspace to the downloaded file, reaches a trace stopped at the cap with the Simulated marker in every state", async ({
    page,
    images,
  }) => {
    expect(played.ending).toBe("capped");
    const map = mapOf(images.map2800x2100);
    const settings = await openWorkspace(page);
    await expectEmptyWorkspace(page, settings);

    await startTrace(page, map, settings, played);

    // The trace has stopped partway: the outcome and the reason are said beneath the map,
    // what was placed stays, and Start trace is available again.
    const counts = await expectStoppedPartway(page, map, played, OUTCOME);
    // The cost of what was spent until the cap is shown.
    expect(played.reportsCost).toBe(true);
    await expect(liveStatus(page)).toContainText("$");
    await expectSimulatedMarker(page);
    await expectNoAxeViolations(page);

    // The Export step warns that the trace is incomplete, and still offers the download.
    await openExportOfIncompleteTrace(page, counts);
    await expectSimulatedMarker(page);
    await expectNoAxeViolations(page);

    // The download in hand: the sample file, marked partial.
    await downloadPartialResult(page, map, counts);
    await expect(liveStatus(page)).toContainText(OUTCOME);
    await expectSimulatedMarker(page);
    await expectNoAxeViolations(page);
  });

  test("after a reload the same flow stops again in the same way, with the same counts", async ({ page, images }) => {
    const map = mapOf(images.map2800x2100);
    await startTrace(page, map, await openWorkspace(page), played);
    const first = await expectStoppedPartway(page, map, played, OUTCOME);

    // The page is loaded anew: the workspace is empty, and still simulated.
    const settings = await reloadWorkspace(page);
    await expectEmptyWorkspace(page, settings);

    await startTrace(page, map, settings, played);
    expect(await expectStoppedPartway(page, map, played, OUTCOME)).toEqual(first);
    expect(await drawnCounts(page, map)).toEqual(first);
    await expectSimulatedMarker(page);
    await expectNoAxeViolations(page);
  });
});
