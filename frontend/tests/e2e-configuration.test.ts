// The copies of the shared configuration the end-to-end runner writes (scripts/e2e.mjs,
// T057 and T109): the committed text with the scenario, a short duration and, for the test
// of a changed setting, that one setting replaced. Everything else stays as committed, to
// the letter, so that a test under a copy tests the committed configuration.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { configurationFor } from "../scripts/configuration.mjs";

const COMMITTED = readFileSync(resolve(import.meta.dirname, "../../config/lightmaps.toml"), "utf8");

const SMALL = `# A comment.
[toolbox]
max_input_image_px = 8192

[workspace]
# The largest map file.
max_file_size_mb = 25
max_columns = 60

[[workspace.providers]]
id = "one"
max_file_size_mb = "not the setting: another table"

[standin]
scenario = "success" # the default
duration_seconds = 30
`;

/** The lines of `after` that differ from the same line of `before`, in the file's order. */
function changed(before: string, after: string): string[] {
  const was = before.split("\n");
  const is = after.split("\n");
  expect(is).toHaveLength(was.length);
  return is.filter((line, index) => line !== was[index]);
}

describe("configurationFor", () => {
  it("replaces the scenario and the duration of [standin] and nothing else", () => {
    expect(changed(SMALL, configurationFor(SMALL, "failure"))).toEqual([
      'scenario = "failure"',
      "duration_seconds = 2",
    ]);
  });

  it("replaces one more setting of a table when asked, in that table only", () => {
    const copy = configurationFor(SMALL, "success", [
      { table: "workspace", setting: "max_file_size_mb", value: "1" },
    ]);

    expect(changed(SMALL, copy)).toEqual(["max_file_size_mb = 1", 'scenario = "success"', "duration_seconds = 2"]);
    expect(copy).toContain('max_file_size_mb = "not the setting: another table"');
  });

  it("replaces a setting of [standin] after the scenario's own, so a test can name a scenario that does not exist", () => {
    const copy = configurationFor(SMALL, "success", [{ table: "standin", setting: "scenario", value: '"nope"' }]);

    expect(changed(SMALL, copy)).toEqual(['scenario = "nope"', "duration_seconds = 2"]);
  });

  it("refuses a setting the table does not hold, naming both", () => {
    expect(() =>
      configurationFor(SMALL, "success", [{ table: "workspace", setting: "max_zoom", value: "1" }]),
    ).toThrow(/max_zoom.*\[workspace\]/);
  });

  it("refuses a table the file does not hold", () => {
    expect(() => configurationFor(SMALL, "success", [{ table: "nowhere", setting: "x", value: "1" }])).toThrow(
      /\[nowhere\]/,
    );
  });

  it("changes the committed configuration in exactly the lines asked for", () => {
    const copy = configurationFor(COMMITTED, "capped", [
      { table: "workspace", setting: "max_file_size_mb", value: "3" },
    ]);

    expect(changed(COMMITTED, copy)).toEqual(["max_file_size_mb = 3", 'scenario = "capped"', "duration_seconds = 2"]);
  });
});
