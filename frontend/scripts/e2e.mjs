// `npm run e2e`: the end-to-end tests, one scenario of the stand-in after another
// (specs/002-ui-workspace/research.md R14).
//
//   npm run e2e                      every scenario that has tests, in all four projects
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
// The images are never built here unless `--build` is given: after a change to the screen or
// to the stand-in, pass it once (or run `docker compose build standin frontend`). The
// frontend is started if it is not running. No other service is touched. At the end, passed
// or failed, the stand-in is recreated with the committed configuration, so the containers
// are as `docker compose up` leaves them.
import { spawnSync } from "node:child_process";
import { mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";

import { compose, ensureFrontend, FRONTEND, recreateStandin, REPO_ROOT, STANDIN } from "./stack.mjs";

const FRONTEND_DIR = resolve(import.meta.dirname, "..");
const TEST_DIR = join(FRONTEND_DIR, "e2e");
const CONFIG_DIR = join(REPO_ROOT, "config");
const COMMITTED_CONFIG = join(CONFIG_DIR, "lightmaps.toml");
/** Where the copies go, relative to config/: the stand-in sees config/ as /config. */
const COPIES = ".e2e";

/** The scenario of a test that names none. */
const DEFAULT_SCENARIO = "success";
/** How long a scenario's events are spread over in the tests, in seconds. */
const DURATION_SECONDS = 2;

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
 * The committed configuration with two lines of its [standin] table replaced. The text is
 * edited, not parsed and written again, so everything else is exactly as committed.
 *
 * @param {string} text
 * @param {string} scenario
 * @returns {string}
 */
export function configurationFor(text, scenario) {
  const lines = text.split("\n");
  const start = lines.findIndex((line) => line.trim() === "[standin]");
  if (start === -1) throw new Error(`${COMMITTED_CONFIG} has no [standin] table.`);
  const next = lines.findIndex((line, index) => index > start && /^\s*\[/.test(line));
  const end = next === -1 ? lines.length : next;

  /** @param {RegExp} pattern @param {string} name @param {string} replacement */
  const replace = (pattern, name, replacement) => {
    const at = [];
    for (let index = start + 1; index < end; index += 1) {
      if (pattern.test(lines[index] ?? "")) at.push(index);
    }
    const [only] = at;
    if (only === undefined || at.length !== 1) {
      throw new Error(
        `${COMMITTED_CONFIG}: expected one "${name} = ..." line in the [standin] table, found ${at.length}.`,
      );
    }
    lines[only] = replacement;
  };
  replace(/^scenario\s*=\s*"[^"]*"\s*(#.*)?$/, "scenario", `scenario = "${scenario}"`);
  replace(/^duration_seconds\s*=\s*[0-9.]+\s*(#.*)?$/, "duration_seconds", `duration_seconds = ${DURATION_SECONDS}`);
  return lines.join("\n");
}

/** Writes the scenario's copy and returns its name relative to config/. */
function writeConfiguration(/** @type {string} */ scenario) {
  mkdirSync(join(CONFIG_DIR, COPIES), { recursive: true });
  const name = `${COPIES}/${scenario}.toml`;
  writeFileSync(join(CONFIG_DIR, name), configurationFor(readFileSync(COMMITTED_CONFIG, "utf8"), scenario));
  return name;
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

/** @param {readonly string[]} args @param {"inherit" | "pipe"} output @param {string} [scenario] */
function playwright(args, output, scenario = DEFAULT_SCENARIO) {
  return spawnSync("npx", ["--no-install", "playwright", "test", ...args], {
    cwd: FRONTEND_DIR,
    // One report and one folder of traces for each scenario, so that none replaces another.
    env: { ...process.env, E2E_SCENARIO: scenario },
    stdio: ["ignore", output, "inherit"],
    encoding: "utf8",
  });
}

async function main() {
  const { build, greps, rest } = readArguments(process.argv.slice(2));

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
      await recreateStandin(writeConfiguration(scenario));
      ensureFrontend();
      ran += 1;
      if (playwright(filter, "inherit", scenario).status !== 0) {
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
