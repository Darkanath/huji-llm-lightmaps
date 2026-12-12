// What the end-to-end runner says before it starts (scripts/e2e.mjs). The same sentence is
// in the README; tests/e2e-notice.test.ts holds the two together.

/** Why nobody may use the workspace during a run: a second browser replaces the test's map. */
export const SINGLE_MAP_NOTICE =
  "The stand-in holds a single map, so the workspace must not be open in a browser while the end-to-end suite runs.";

/** @param {(line: string) => void} [log] Where the line goes. */
export function announce(log = console.log) {
  log(`e2e: ${SINGLE_MAP_NOTICE}`);
}
