// User Story 7, scenario 4, through nginx (T109): the configuration is changed and the
// stand-in restarted, and the screen follows with nothing rebuilt (FR-084, SC-004). The
// largest file size is changed in a copy of the committed configuration; the drop zone's
// text and the rejection of a file that is too large then both state the new value, and the
// frontend's container is the one that was running before, from the same image.
//
// And a configuration the stand-in cannot use stops it at startup, with a message in its
// log that names the file and the setting (FR-087).
//
// These tests recreate the stand-in, so they run one after another, and each puts back the
// configuration the runner started it with (scripts/e2e.mjs), whatever happened. What they
// show does not depend on width or theme and a restart is slow, so they are tagged to run
// in one project only, 1280 px dark (playwright.config.ts).
import { execFileSync } from "node:child_process";

import type { Page } from "@playwright/test";

import { CONFIG_COPY_VARIABLE, writeConfiguration } from "../../scripts/configuration.mjs";
import { compose, FRONTEND, recreateStandin, serviceState, STANDIN } from "../../scripts/stack.mjs";
import { formatFileSize } from "../../src/workspace/format";
import { expect, plainPng, test } from "../fixtures/images";
import { expectNoAxeViolations } from "../support/axe";
import {
  choose,
  chooseButton,
  drawing,
  dropZone,
  mapArea,
  openWorkspace,
  settingsDuring,
  type GivenFile,
} from "../support/workspace";

test.describe.configure({ mode: "serial" });

const BYTES_PER_MEGABYTE = 1_048_576;
/** Runs these in one project only: see playwright.config.ts. */
const ONE_PROJECT = { tag: "@one-project" };
/** The scenario these tests run under: they carry no tag, so it is the runner's default. */
const SCENARIO = "success";
/** Recreating the stand-in and its health check take longer than a test usually may. */
const RESTART_MS = 240_000;

/** The copy the runner started the stand-in with: what every test here puts back. */
function runnersConfiguration(): string {
  const name = process.env[CONFIG_COPY_VARIABLE] ?? "";
  if (name === "") throw new Error(`${CONFIG_COPY_VARIABLE} is not set: run these tests with "npm run e2e".`);
  return name;
}

/** A PNG image followed by nothing but length: a file of exactly this many bytes. */
function fileOf(bytes: number, name: string): GivenFile {
  const image = plainPng(8, 8);
  return { name, mimeType: "image/png", buffer: Buffer.concat([image, Buffer.alloc(bytes - image.length)]) };
}

/** The frontend's container: which one it is, the image it was made from, and when it started. */
function frontendContainer(): { id: string; image: string; startedAt: string } {
  const id = compose(["ps", "--quiet", FRONTEND]).trim();
  expect(id, "the id of the frontend's container").not.toBe("");
  const [image = "", startedAt = ""] = execFileSync(
    "docker",
    ["inspect", "--format", "{{.Image}} {{.State.StartedAt}}", id],
    { encoding: "utf8" },
  )
    .trim()
    .split(" ");
  return { id, image, startedAt };
}

const rejectionNotice = (page: Page) =>
  dropZone(page).getByRole("status").filter({ hasText: "This image was not loaded" });

test("with the largest file size changed in the configuration and the stand-in restarted, the drop zone and the size rejection both state the new value, and nothing was rebuilt", ONE_PROJECT, async ({
  page,
}) => {
  test.setTimeout(RESTART_MS);
  const before = await openWorkspace(page);
  const frontend = frontendContainer();
  const limits = dropZone(page).getByTestId("drop-zone-limits");
  await expect(limits).toContainText(formatFileSize(before.max_file_size_bytes));

  // Another value than the committed one, and a small one: the files are made to its size.
  const committedMb = before.max_file_size_bytes / BYTES_PER_MEGABYTE;
  const changedMb = committedMb === 1 ? 2 : 1;
  const changedBytes = changedMb * BYTES_PER_MEGABYTE;
  expect(formatFileSize(changedBytes)).not.toBe(formatFileSize(before.max_file_size_bytes));

  try {
    // The one setting is changed in the copy, and only the stand-in is restarted.
    const copy = writeConfiguration(SCENARIO, {
      name: "us7-max-file-size",
      changes: [{ table: "workspace", setting: "max_file_size_mb", value: String(changedMb) }],
    });
    await recreateStandin(copy);

    // A reload is enough: the screen asks for the settings again.
    const after = await settingsDuring(page, () => page.reload());
    expect(after.max_file_size_bytes).toBe(changedBytes);
    expect({ ...after, max_file_size_bytes: before.max_file_size_bytes }, "no other setting changed").toEqual(before);

    // The drop zone states the new value, and the old one nowhere.
    await expect(limits).toContainText(formatFileSize(changedBytes));
    await expect(limits).not.toContainText(formatFileSize(before.max_file_size_bytes));
    await expectNoAxeViolations(page);

    // One byte over the new limit, far under the old one: rejected, by name, with the new value.
    const tooLarge = fileOf(changedBytes + 1, "over-the-new-limit.png");
    expect(tooLarge.buffer.length).toBeLessThan(before.max_file_size_bytes);
    const answered = page.waitForResponse(
      (response) => response.request().method() === "POST" && new URL(response.url()).pathname === "/api/v1/maps",
    );
    await choose(page, chooseButton(page), tooLarge);
    expect((await answered).status(), "the backend's answer to the file").toBe(413);
    const notice = rejectionNotice(page);
    await expect(notice).toBeVisible();
    await expect(notice).toContainText(tooLarge.name);
    await expect(notice).toContainText(formatFileSize(changedBytes));
    await expect(notice).not.toContainText(formatFileSize(before.max_file_size_bytes));
    await expect(mapArea(page).getByRole("img")).toHaveCount(0);
    await expectNoAxeViolations(page);

    // Exactly the new limit: accepted. The limit moved, and is still inclusive.
    const atLimit = fileOf(changedBytes, "at-the-new-limit.png");
    await choose(page, chooseButton(page), atLimit);
    await expect(drawing(page, atLimit.name)).toBeVisible();
    await expectNoAxeViolations(page);

    // Nothing was rebuilt and the frontend was not touched: the same container, made from
    // the same image, running since before the change.
    expect(frontendContainer()).toEqual(frontend);
  } finally {
    await recreateStandin(runnersConfiguration());
  }

  // Put back, the committed value is stated again: the value on the screen is the file's.
  const restored = await settingsDuring(page, () => page.reload());
  expect(restored).toEqual(before);
  await expect(limits).toContainText(formatFileSize(before.max_file_size_bytes));
  await expectNoAxeViolations(page);
});

// Each a setting the stand-in cannot use, with what its message must name besides the file.
const UNUSABLE = [
  {
    what: "a largest file size of zero",
    change: { table: "workspace", setting: "max_file_size_mb", value: "0" },
    names: "max_file_size_mb",
  },
  {
    what: "a scenario that does not exist",
    change: { table: "standin", setting: "scenario", value: '"nope"' },
    names: "scenario",
  },
] as const;

for (const { what, change, names } of UNUSABLE) {
  test(`with ${what} in the configuration the stand-in stops at startup, and its log names the file and the setting`, ONE_PROJECT, async () => {
    test.setTimeout(RESTART_MS);
    const copy = writeConfiguration(SCENARIO, { name: "us7-unusable", changes: [change] });

    try {
      // It does not become healthy: it stops, and the wait says so.
      await expect(recreateStandin(copy)).rejects.toThrow(/stopped instead of becoming healthy/);
      expect(serviceState(STANDIN).running).toBe(false);

      const log = compose(["logs", "--no-log-prefix", STANDIN]);
      expect(log).toContain("standin: cannot start");
      // The file as the stand-in sees it, and the setting at fault.
      expect(log).toContain(`/config/${copy}`);
      expect(log).toContain(names);
    } finally {
      await recreateStandin(runnersConfiguration());
    }
    expect(serviceState(STANDIN)).toEqual({ running: true, health: "healthy" });
  });
}
