// The containers the end-to-end tests run against (specs/002-ui-workspace/research.md R14),
// used by the runner (scripts/e2e.mjs) and by the tests that stop and start the stand-in.
//
// Only the two services of the workspace are ever named, each command names its services,
// and nothing is started through a dependency: every other service of the project is left
// exactly as it is.
import { execFileSync } from "node:child_process";
import { resolve } from "node:path";

/** The folder of compose.yaml. */
export const REPO_ROOT = resolve(import.meta.dirname, "../..");

/** The stand-in backend: the service the scenario is a setting of. */
export const STANDIN = "standin";
/**
 * The real backend. It holds the network name "backend" together with the stand-in, so the
 * end-to-end runner does not start while it runs. It is only ever asked for its state.
 */
export const TRACER = "tracer";
/** The service that serves the screen and passes /api/ on. */
export const FRONTEND = "frontend";

/** The variable of compose.yaml that names the configuration file, relative to config/. */
export const CONFIG_FILE_VARIABLE = "LIGHTMAPS_CONFIG_FILE";

/**
 * The compose file that is for the end-to-end tests only: it mounts the test-only scenario
 * of the performance test beside the six of the image. Relative to the repository root.
 */
export const E2E_COMPOSE_FILE = "compose.e2e.yaml";
/** The one scenario that needs it (e2e/fixtures/long-feed.mjs). */
const MOUNTED_SCENARIO = "long-feed";
/** Docker Compose's own variable: the compose files, in order, separated by colons. */
const COMPOSE_FILE_VARIABLE = "COMPOSE_FILE";
const DEFAULT_COMPOSE_FILE = "compose.yaml";

/**
 * The value of `COMPOSE_FILE` to start the stand-in with for a scenario. For the test-only
 * scenario, the end-to-end file after whatever the caller's environment already names (an
 * override of the caller's own stays in force); for every other, what the caller names,
 * unchanged, which is `undefined` when it names nothing.
 *
 * @param {string | undefined} scenario
 * @param {string | undefined} named The caller's `COMPOSE_FILE`.
 * @returns {string | undefined}
 */
export function composeFilesFor(scenario, named) {
  if (scenario !== MOUNTED_SCENARIO) return named;
  const files = (named ?? DEFAULT_COMPOSE_FILE).split(":");
  return files.includes(E2E_COMPOSE_FILE) ? files.join(":") : [...files, E2E_COMPOSE_FILE].join(":");
}

const sleep = (/** @type {number} */ ms) => new Promise((done) => setTimeout(done, ms));

/**
 * Runs `docker compose <args>` in the repository root and returns what it printed.
 * Throws when the command fails, with what it wrote to the error stream.
 *
 * @param {readonly string[]} args
 * @param {{ configFile?: string | undefined, scenario?: string | undefined }} [options]
 *   `configFile` names the stand-in's configuration; left out, the committed file is read
 *   whatever the caller's environment says. `scenario` is the scenario the stand-in is being
 *   started for: the test-only one adds the end-to-end compose file.
 * @returns {string}
 */
export function compose(args, options = {}) {
  const env = { ...process.env };
  delete env[CONFIG_FILE_VARIABLE];
  if (options.configFile !== undefined) env[CONFIG_FILE_VARIABLE] = options.configFile;
  const files = composeFilesFor(options.scenario, env[COMPOSE_FILE_VARIABLE]);
  if (files !== undefined) env[COMPOSE_FILE_VARIABLE] = files;
  return execFileSync("docker", ["compose", ...args], {
    cwd: REPO_ROOT,
    env,
    encoding: "utf8",
    stdio: ["ignore", "pipe", "pipe"],
  });
}

/**
 * The state of one service's container: whether it runs, and what its health check says
 * ("" when it has none or is not running).
 *
 * @param {string} service
 * @returns {{ running: boolean, health: string }}
 */
export function serviceState(service) {
  const lines = compose(["ps", "--all", "--format", "json", service]).trim();
  if (lines === "") return { running: false, health: "" };
  // One JSON object per line, or one array, depending on the version of Compose.
  const parsed = lines.startsWith("[") ? JSON.parse(lines) : lines.split("\n").map((line) => JSON.parse(line));
  const container = parsed[0];
  if (container === undefined) return { running: false, health: "" };
  return { running: container.State === "running", health: String(container.Health ?? "") };
}

/**
 * Waits until the service's health check passes. Throws after `timeoutMs`, or at once when
 * the container has stopped (a configuration the service refuses ends it).
 *
 * @param {string} service
 * @param {number} [timeoutMs]
 * @returns {Promise<void>}
 */
export async function waitHealthy(service, timeoutMs = 60_000) {
  const deadline = Date.now() + timeoutMs;
  let state = serviceState(service);
  while (state.health !== "healthy") {
    if (!state.running) {
      const logs = compose(["logs", "--no-log-prefix", "--tail", "20", service]);
      throw new Error(`The ${service} service stopped instead of becoming healthy. Its last lines:\n${logs}`);
    }
    if (Date.now() > deadline) {
      throw new Error(`The ${service} service was not healthy after ${timeoutMs / 1000} seconds.`);
    }
    await sleep(500);
    state = serviceState(service);
  }
}

/**
 * Recreates the stand-in so that it reads the configuration file named (relative to
 * config/), or the committed one when none is named, and waits until it is healthy.
 *
 * @param {string} [configFile]
 * @param {string} [scenario] The scenario of that file; the test-only one is mounted for it.
 * @returns {Promise<void>}
 */
export async function recreateStandin(configFile, scenario) {
  compose(["up", "-d", "--no-deps", "--force-recreate", STANDIN], { configFile, scenario });
  await waitHealthy(STANDIN);
}

/** Stops the stand-in's container, keeping it: the backend is then unreachable. */
export function stopStandin() {
  compose(["stop", STANDIN]);
}

/**
 * Starts the stand-in's stopped container, with the configuration it had, and waits until
 * it is healthy.
 *
 * @returns {Promise<void>}
 */
export async function startStandin() {
  compose(["start", STANDIN]);
  await waitHealthy(STANDIN);
}

/** Starts the frontend if it is not running. Running, it is left as it is. */
export function ensureFrontend() {
  compose(["up", "-d", "--no-deps", FRONTEND]);
}
