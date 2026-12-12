// The copies of the shared configuration the end-to-end tests run the stand-in with
// (specs/002-ui-workspace/research.md R14), used by the runner (scripts/e2e.mjs) and by the
// test of a changed setting (e2e/stories/us7-configuration.spec.ts).
//
// A copy is the committed config/lightmaps.toml with the scenario and a short duration,
// and for that one test another setting replaced. The text is edited, not parsed and
// written again, so everything else is exactly as committed. Copies go into config/.e2e/,
// which git ignores and which the stand-in sees as /config/.e2e/.
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";

const CONFIG_DIR = resolve(import.meta.dirname, "../../config");
const COMMITTED_CONFIG = join(CONFIG_DIR, "lightmaps.toml");
/** Where the copies go, relative to config/. */
const COPIES = ".e2e";

/** How long a scenario's events are spread over in the tests, in seconds. */
const DURATION_SECONDS = 2;

/** The variable that tells a test which copy the runner started the stand-in with. */
export const CONFIG_COPY_VARIABLE = "E2E_CONFIG_FILE";

/**
 * One setting to replace: the table it is in, without brackets; its name; and its new
 * value as it is written in TOML (`"1"` for a number, `'"dark"'` for text).
 *
 * @typedef {{ table: string, setting: string, value: string }} Change
 */

/** @param {string} text */
const escaped = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/**
 * Replaces the one line `setting = ...` of the table named, which ends at the next table.
 *
 * @param {string[]} lines
 * @param {Change} change
 */
function replace(lines, { table, setting, value }) {
  const start = lines.findIndex((line) => line.trim() === `[${table}]`);
  if (start === -1) throw new Error(`${COMMITTED_CONFIG} has no [${table}] table.`);
  const next = lines.findIndex((line, index) => index > start && /^\s*\[/.test(line));
  const end = next === -1 ? lines.length : next;

  const pattern = new RegExp(`^${escaped(setting)}\\s*=`);
  const at = [];
  for (let index = start + 1; index < end; index += 1) {
    if (pattern.test(lines[index] ?? "")) at.push(index);
  }
  const [only] = at;
  if (only === undefined || at.length !== 1) {
    throw new Error(
      `${COMMITTED_CONFIG}: expected one "${setting} = ..." line in the [${table}] table, found ${at.length}.`,
    );
  }
  lines[only] = `${setting} = ${value}`;
}

/**
 * The configuration text with the scenario and the tests' duration in its [standin] table,
 * and then each of `changes` made, in order.
 *
 * @param {string} text
 * @param {string} scenario
 * @param {readonly Change[]} [changes]
 * @returns {string}
 */
export function configurationFor(text, scenario, changes = []) {
  const lines = text.split("\n");
  replace(lines, { table: "standin", setting: "scenario", value: `"${scenario}"` });
  replace(lines, { table: "standin", setting: "duration_seconds", value: String(DURATION_SECONDS) });
  for (const change of changes) replace(lines, change);
  return lines.join("\n");
}

/**
 * Writes a copy of the committed configuration and returns its name relative to config/,
 * which is what the stand-in is recreated with.
 *
 * @param {string} scenario
 * @param {{ name?: string, changes?: readonly Change[] }} [options] `name` is the copy's
 *   file name without its ending; left out, it is the scenario's.
 * @returns {string}
 */
export function writeConfiguration(scenario, options = {}) {
  mkdirSync(join(CONFIG_DIR, COPIES), { recursive: true });
  const name = `${COPIES}/${options.name ?? scenario}.toml`;
  const committed = readFileSync(COMMITTED_CONFIG, "utf8");
  writeFileSync(join(CONFIG_DIR, name), configurationFor(committed, scenario, options.changes));
  return name;
}
