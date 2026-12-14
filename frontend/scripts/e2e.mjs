// `npm run e2e`: the end-to-end tests, one scenario of the stand-in after another
// (specs/002-ui-workspace/research.md R14).
//
//   npm run e2e                      every scenario that has tests, in both projects (1280 px, dark and light)
//   npm run e2e -- --grep shell      anything after "--" goes to Playwright as it is
//   npm run e2e -- --build           builds the two images first; without it nothing is built
//
// The scenario is a setting of the shared configuration and cannot be changed from the
// screen, so for each scenario this script writes a copy of config/lightmaps.toml with that
// scenario and a short duration into config/.e2e/ (ignored by git), recreates the stand-in
// reading the copy, waits until it is healthy and runs the tests tagged for the scenario.
//
// A test names the scenario it needs with a tag, `@scenario:<name>`, in its title or in its
// `tag` option; a describe block can carry the tag for all its tests. A test with no such
// tag runs under "success". The scenarios run are the ones some test file names.
//
// A test tagged `@one-project` runs at 1280 px in the dark theme only, and one tagged
// `@one-theme` in the dark theme at both widths: playwright.config.ts leaves them out of
// the other projects, so nothing here treats them differently.
//
// One scenario is not one of the stand-in's six: "long-feed", for the performance test. Its
// file is made here (e2e/fixtures/long-feed.mjs) and mounted into the stand-in by
// compose.e2e.yaml, which is used for that scenario only (scripts/stack.mjs).
//
// The images are never built here unless `--build` is given: after a change to the screen or
// to the stand-in, pass it once (or run `docker compose build standin frontend`). The
// frontend is started if it is not running. No other service is touched. At the end, passed
// or failed, the stand-in is recreated with the committed configuration, so the containers
// are as `docker compose up` leaves them.
//
// The real backend must not be running: the tracer holds the network name "backend" together
// with the stand-in and would answer some of the tests' requests. The script checks before
// anything else, says so in one line and exits with 1; it does not stop the tracer.
//
// The stand-in holds a single map: a workspace open in a browser during a run can replace
// the map of the test that is running. The script says so when it starts (notice.mjs).
import { spawnSync } from "node:child_process";
import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

import { LONG_FEED, writeLongFeed } from "../e2e/fixtures/long-feed.mjs";
import { CONFIG_COPY_VARIABLE, writeConfiguration } from "./configuration.mjs";
import { announce, refusedBesideRealBackend } from "./notice.mjs";
import { compose, ensureFrontend, FRONTEND, recreateStandin, serviceState, STANDIN, TRACER } from "./stack.mjs";

const FRONTEND_DIR = resolve(import.meta.dirname, "..");
const TEST_DIR = join(FRONTEND_DIR, "e2e");

/** The scenario of a test that names none. */
const DEFAULT_SCENARIO = "success";

const TAG = "@scenario:";
/** What a scenario's name is made of, so that one name is never the start of another. */
const NAME_CHARACTER = "[a-z0-9-]";

/** @param {string} dir @returns {string[]} Every test file under the folder. */
function testFiles(dir) {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return testFiles(path);
    return entry.name.endsWith(".spec.ts") ? [path] : [];
  });
}

/** The scenarios the test files name, the default one first, the others in order of name. */
function scenariosInTests() {
  const found = new Set();
  const tag = new RegExp(`${TAG}(${NAME_CHARACTER}+)`, "g");
  for (const file of testFiles(TEST_DIR)) {
    for (const match of readFileSync(file, "utf8").matchAll(tag)) found.add(match[1]);
  }
  found.delete(DEFAULT_SCENARIO);
  return [DEFAULT_SCENARIO, ...[...found].sort()];
}

/**
 * Takes this script's own flag and the caller's `--grep` out of the arguments: the
 * scenario's filter and the caller's are one expression, since Playwright takes one.
 *
 * @param {readonly string[]} argv
 */
function readArguments(argv) {
  /** @type {string[]} */ const rest = [];
  /** @type {string[]} */ const greps = [];
  let build = false;
  for (let index = 0; index < argv.length; index += 1) {
    const argument = argv[index] ?? "";
    if (argument === "--build") build = true;
    else if (argument === "--grep" || argument === "-g") {
      const value = argv[(index += 1)];
      if (value === undefined) throw new Error(`${argument} needs a value.`);
      greps.push(value);
    } else if (argument.startsWith("--grep=")) greps.push(argument.slice("--grep=".length));
    else rest.push(argument);
  }
  return { build, greps, rest };
}

/**
 * The expression that selects a scenario's tests: those tagged with it, and for the
 * default scenario those tagged with no other; narrowed by what the caller asked for.
 *
 * @param {string} scenario
 * @param {readonly string[]} greps
 */
function grepFor(scenario, greps) {
  const named = `${scenario}(?!${NAME_CHARACTER})`;
  const own = scenario === DEFAULT_SCENARIO ? `(?!.*${TAG}(?!${named}))` : `(?=.*${TAG}${named})`;
  return `^${own}${greps.map((grep) => `(?=.*(?:${grep}))`).join("")}`;
}

/**
 * @param {readonly string[]} args @param {"inherit" | "pipe"} output
 * @param {string} [scenario] @param {string} [configFile] The copy the stand-in runs with.
 */
function playwright(args, output, scenario = DEFAULT_SCENARIO, configFile = "") {
  return spawnSync("npx", ["--no-install", "playwright", "test", ...args], {
    cwd: FRONTEND_DIR,
    // One report and one folder of traces for each scenario, so that none replaces another.
    // A test that restarts the stand-in with another configuration puts this one back.
    env: { ...process.env, E2E_SCENARIO: scenario, [CONFIG_COPY_VARIABLE]: configFile },
    stdio: ["ignore", output, "inherit"],
    encoding: "utf8",
  });
}

async function main() {
  const { build, greps, rest } = readArguments(process.argv.slice(2));
  // Before anything else: beside the real backend nothing is built, started or run.
  if (refusedBesideRealBackend(serviceState(TRACER), console.error)) process.exit(1);
  announce();

  if (build) {
    console.log("e2e: building the stand-in and the frontend images");
    compose(["build", STANDIN, FRONTEND]);
  }

  let failed = false;
  let ran = 0;
  try {
    for (const scenario of scenariosInTests()) {
      const filter = ["--grep", grepFor(scenario, greps), ...rest];
      // Asked first, so that the stand-in is not recreated for a scenario with nothing to run.
      if (playwright([...filter, "--list"], "pipe").status !== 0) {
        console.log(`e2e: scenario "${scenario}": no test selected, skipped`);
        continue;
      }
      console.log(`e2e: scenario "${scenario}": starting the stand-in`);
      const configFile = writeConfiguration(scenario);
      // The one scenario the image does not hold: made now, and mounted for this start only.
      if (scenario === LONG_FEED) writeLongFeed();
      await recreateStandin(configFile, scenario);
      ensureFrontend();
      ran += 1;
      if (playwright(filter, "inherit", scenario, configFile).status !== 0) {
        failed = true;
        console.log(`e2e: scenario "${scenario}": FAILED`);
      }
    }
  } finally {
    console.log("e2e: back to the committed configuration");
    await recreateStandin();
  }

  if (ran === 0) {
    console.error("e2e: no test was selected in any scenario.");
    process.exit(1);
  }
  process.exit(failed ? 1 : 0);
}

// Interrupted: the `finally` above does not run, so the stand-in is put back here.
for (const signal of /** @type {const} */ (["SIGINT", "SIGTERM"])) {
  process.once(signal, () => {
    recreateStandin()
      .catch((error) => console.error(error))
      .finally(() => process.exit(1));
  });
}

if (import.meta.main ?? process.argv[1] === import.meta.filename) {
  await main();
}
