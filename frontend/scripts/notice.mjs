// What the end-to-end runner says before it starts (scripts/e2e.mjs). The same sentence is
// in the README; tests/e2e-notice.test.ts holds the two together.

/** Why nobody may use the workspace during a run: a second browser replaces the test's map. */
export const SINGLE_MAP_NOTICE =
  "The stand-in holds a single map, so the workspace must not be open in a browser while the end-to-end suite runs.";

/** @param {(line: string) => void} [log] Where the line goes. */
export function announce(log = console.log) {
  log(`e2e: ${SINGLE_MAP_NOTICE}`);
}

/**
 * Why the runner does not start beside the real backend: the tracer and the stand-in both
 * hold the network name "backend", so the tracer would answer some of the tests' requests.
 */
export const REAL_BACKEND_RUNNING_NOTICE =
  "The real backend (the tracer container) is running and must be stopped first: run `docker compose stop tracer`, then run the end-to-end suite again.";

/**
 * Says so, in one line, when the tracer's container is running. The caller ends the run;
 * nothing here or there stops the tracer.
 *
 * @param {{ running: boolean, health: string }} tracer The state of the tracer's container.
 * @param {(line: string) => void} [log] Where the line goes.
 * @returns {boolean} Whether the run is refused.
 */
export function refusedBesideRealBackend(tracer, log = console.error) {
  if (!tracer.running) return false;
  log(`e2e: ${REAL_BACKEND_RUNNING_NOTICE}`);
  return true;
}
